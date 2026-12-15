from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import sqlite3
import struct
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from collections.abc import Callable


MAX_EXPANDED_PAYLOAD_BYTES = 128 * 1024 * 1024

from .extract import ExtractedDocument
from .chunking import token_count
from .indexing import build_fts_index
from .models import ChunkRecord, DocumentRecord, ExtractedPageRecord, InventoryEntry, Manifest, ProcessingConfig, SectionRecord, ValidationIssue, ValidationReport
from .embeddings import build_embeddings


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _jsonl_bytes(rows) -> bytes:
    return b"".join((json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8") for row in rows)


def _stored_jsonl(files: dict[str, bytes], name: str, value: bytes, compact: bool) -> str:
    stored_name = name + ".gz" if compact else name
    files[stored_name] = gzip.compress(value, mtime=0) if compact else value
    return stored_name


def _read_jsonl_payload(archive: zipfile.ZipFile, name: str) -> bytes:
    names = set(archive.namelist())
    if name in names:
        data = archive.read(name)
        return _bounded_gzip(data) if name.endswith(".gz") else data
    if name + ".gz" in names:
        return _bounded_gzip(archive.read(name + ".gz"))
    raise ValueError(f"Missing JSONL payload: {name}")


def _bounded_gzip(data: bytes) -> bytes:
    # Limit decompression so a small gzip member cannot expand without bound.
    with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as stream:
        payload = stream.read(MAX_EXPANDED_PAYLOAD_BYTES + 1)
    if len(payload) > MAX_EXPANDED_PAYLOAD_BYTES:
        raise ValueError("A gzip JSONL payload exceeds the 128 MiB expanded-size limit.")
    return payload


def _jsonl_rows(data: bytes) -> list[dict]:
    return [json.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]


def create_package(documents: list[ExtractedDocument], config: ProcessingConfig, output_dir: Path,
                   title: str | None = None, on_stage: Callable[..., None] | None = None) -> tuple[str, Path, dict]:
    if not documents:
        raise ValueError("At least one document is required.")
    if config.chunking.target_tokens > 500 or config.chunking.overlap_tokens > 100:
        raise ValueError("UKF 0.3 chunking settings support a 100–500 token target and 0–100 token overlap.")
    package_id = __import__("uuid").uuid4().hex
    compact = config.storage_profile == "compact"
    with tempfile.TemporaryDirectory(prefix="ukf-build-") as scratch:
        root = Path(scratch)
        all_chunks = [chunk for extracted in documents for chunk in extracted.chunks]
        all_sections = [section for extracted in documents for section in extracted.sections]
        if not all_chunks:
            raise ValueError("No extractable text was found. For scanned PDFs, install OCR or continue with a text-based PDF.")
        doc_models = [item.document for item in documents]
        docs_jsonl = _jsonl_bytes([item.model_dump(mode="json") for item in doc_models])
        chunk_rows = [item.model_dump(mode="json") for item in all_chunks]
        content_rows = []
        if compact:
            unique_content: dict[str, str] = {}
            for row in chunk_rows:
                content = row.pop("content")
                content_hash = row.get("content_hash") or hashlib.sha256(content.encode("utf-8")).hexdigest()
                row["content_ref"] = content_hash
                unique_content.setdefault(content_hash, content)
            content_rows = [{"content_hash": key, "content": value}
                            for key, value in sorted(unique_content.items())]
        chunks_jsonl = _jsonl_bytes(chunk_rows)
        sections_jsonl = _jsonl_bytes([item.model_dump(mode="json") for item in all_sections])
        source_jsonl = _jsonl_bytes([{"document_id": d.document_id, "filename": d.filename,
                                      "checksum_sha256": d.checksum_sha256,
                                      "pages": [{"page": n} for n in range(1, d.page_count + 1)]}
                                     for d in doc_models])
        source_metadata_jsonl = _jsonl_bytes([{"document_id": d.document_id,
                                               "extraction_method": d.extraction_method,
                                               "extraction_metadata": d.extraction_metadata,
                                               "ocr_provider": d.ocr_provider,
                                               "ocr_version": d.ocr_version,
                                               "ocr_pages": d.ocr_pages,
                                               "checksum_sha256": d.checksum_sha256}
                                              for d in doc_models])
        page_records = [ExtractedPageRecord(
                            document_id=extracted.document.document_id, page_number=page.page,
                            content=page.text,
                            checksum_sha256=hashlib.sha256(page.text.encode("utf-8")).hexdigest(),
                            text_source=page.text_source, ocr_confidence=page.ocr_confidence,
                            warnings=page.warnings).model_dump(mode="json")
                        for extracted in documents for page in extracted.pages]
        pages_jsonl = _jsonl_bytes(page_records)
        files: dict[str, bytes] = {}
        storage_paths = {
            "documents": _stored_jsonl(files, "knowledge/documents.jsonl", docs_jsonl, compact),
            "chunks": _stored_jsonl(files, "knowledge/chunks.jsonl", chunks_jsonl, compact),
            "pages": _stored_jsonl(files, "knowledge/pages.jsonl", pages_jsonl, compact),
            "sections": _stored_jsonl(files, "knowledge/sections.jsonl", sections_jsonl, compact),
            "source_map": _stored_jsonl(files, "sources/source-map.jsonl", source_jsonl, compact),
            "source_metadata": _stored_jsonl(files, "sources/source-metadata.jsonl", source_metadata_jsonl, compact),
        }
        if compact:
            storage_paths["chunk_content"] = _stored_jsonl(
                files, "knowledge/chunk-content.jsonl", _jsonl_bytes(content_rows), True)
        if on_stage:
            on_stage("indexing")
        embedding_registry = []
        vector_index = None
        if config.mode == "semantic":
            if on_stage:
                on_stage("generating_embeddings")
            embedding_dir = root / "embeddings"
            registry = build_embeddings([chunk.content for chunk in all_chunks],
                                        [chunk.chunk_id for chunk in all_chunks],
                                        embedding_dir, on_stage)
            embedding_registry = [registry]
            files["embeddings/registry.json"] = (embedding_dir / "registry.json").read_bytes()
            files["embeddings/vectors.f32"] = (embedding_dir / "vectors.f32").read_bytes()
            vector_index = {"path": "embeddings/vectors.f32", "count": registry["vector_count"],
                            "dimensions": registry["dimensions"], "similarity_metric": "cosine"}
        lexical_path = root / "lexical.db"
        build_fts_index(lexical_path, all_chunks, {d.document_id: d for d in doc_models})
        files["indexes/lexical.db"] = lexical_path.read_bytes()
        inventory = [InventoryEntry(path=path, size=len(data), checksum_sha256=hashlib.sha256(data).hexdigest())
                     for path, data in sorted(files.items())]
        package_title = title or (doc_models[0].title if len(doc_models) == 1 else "Knowledge package")
        page_count = sum(doc.page_count for doc in doc_models)
        manifest = Manifest(
            package_id=package_id, specification_version="0.3.0", created_at=datetime.now(timezone.utc), title=package_title,
            package_name=package_title, document_count=len(doc_models), page_count=page_count,
            chunk_count=len(all_chunks), source_documents=doc_models, processing=config,
            chunking=config.chunking,
            keyword_index={"path": "indexes/lexical.db", "engine": "SQLite FTS5",
                           "documents": len(doc_models), "chunks": len(all_chunks),
                           "ranking": "SQLite FTS5 BM25"},
            embeddings=embedding_registry, vector_index=vector_index, file_inventory=inventory,
            storage={"profile": config.storage_profile, "compression": "gzip" if compact else "zip-deflate",
                     "canonical_page_text": storage_paths["pages"],
                     "chunk_content_path": storage_paths.get("chunk_content"),
                     "deduplication": "sha256-content-addressed" if compact else "none"},
            extraction={"engine": "PyMuPDF", "reading_order": "block-layout-heuristic-v1"},
            ocr={"enabled": config.ocr, "providers": sorted({doc.ocr_provider for doc in doc_models if doc.ocr_provider})},
            extensions={},
            integrity={"algorithm": "sha256", "checksum_file": "integrity/checksums.sha256",
                       "inventory_entries": len(inventory) + 1})
        files["manifest.json"] = _json_bytes(manifest.model_dump(mode="json"))
        checksums = "".join(f"{hashlib.sha256(data).hexdigest()}  {path}\n"
                            for path, data in sorted(files.items()))
        files["integrity/checksums.sha256"] = checksums.encode("ascii")
        output_dir.mkdir(parents=True, exist_ok=True)
        package_path = output_dir / f"{package_id}.ukf"
        if on_stage:
            on_stage("packaging")
        with zipfile.ZipFile(package_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path, data in files.items():
                archive.writestr(path, data)
    if on_stage:
        on_stage("validating")
    report = validate_package(package_path)
    if not report.valid:
        package_path.unlink(missing_ok=True)
        raise RuntimeError("Generated package failed integrity validation: "
                           + "; ".join(error.message for error in report.errors))
    metadata = {"package_id": package_id, "title": manifest.title,
                "package_size": package_path.stat().st_size, "document_count": len(doc_models),
                "chunk_count": len(all_chunks), "processing_mode": config.mode,
                "created_at": manifest.created_at.isoformat(),
                "documents": [d.model_dump(mode="json") for d in doc_models],
                "chunks": [chunk.model_dump(mode="json") for chunk in all_chunks],
                "validation": report.model_dump(mode="json"),
                "warnings": [warning for d in doc_models for warning in d.warnings]
                            + [warning.message for warning in report.warnings]}
    return package_id, package_path, metadata

def _safe_names(archive: zipfile.ZipFile) -> bool:
    names = archive.namelist()
    if len(names) != len(set(names)):
        return False
    for name in names:
        path = PurePosixPath(name)
        if (path.is_absolute() or ".." in path.parts or "\\" in name or "\x00" in name
                or (path.parts and ":" in path.parts[0])):
            return False
    return True


def _has_payload(names: set[str], name: str) -> bool:
    return name in names or name + ".gz" in names


def validate_package(path: Path) -> ValidationReport:
    checks = {key: False for key in (
        "archive", "safe_paths", "manifest_schema", "required_files", "jsonl",
        "page_text", "ids_and_sources", "sections", "fts5_index",
        "embedding_index", "checksums"
    )}
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []
    package_id = None
    try:
        with zipfile.ZipFile(path, "r") as archive:
            infos = archive.infolist()
            if len(infos) > 512 or sum(info.file_size for info in infos) > 512 * 1024 * 1024:
                raise ValueError("The package exceeds the reader's entry or expanded-size safety limit.")
            if any(info.file_size > 128 * 1024 * 1024 for info in infos):
                raise ValueError("A package entry exceeds the per-file expanded-size safety limit.")
            if archive.testzip() is not None:
                raise ValueError("ZIP CRC validation failed.")
            checks["archive"] = True
            checks["safe_paths"] = _safe_names(archive)
            if not checks["safe_paths"]:
                raise ValueError("The archive contains duplicate or unsafe paths.")
            names = set(archive.namelist())
            if "manifest.json" not in names:
                raise ValueError("The package is missing manifest.json.")
            manifest_data = json.loads(archive.read("manifest.json"))
            if "specification_version" not in manifest_data:
                manifest_data["specification_version"] = "0.2.0-draft"
            manifest = Manifest.model_validate(manifest_data)
            package_id = manifest.package_id
            version = manifest.specification_version
            checks["manifest_schema"] = True
            if version == "0.3.0" and (manifest.chunking.target_tokens > 500 or manifest.chunking.overlap_tokens > 100):
                raise ValueError("UKF 0.3 chunking configuration exceeds the documented limits.")
            required_stems = ("knowledge/documents.jsonl", "knowledge/chunks.jsonl",
                              "knowledge/pages.jsonl", "sources/source-map.jsonl")
            required_ok = all(_has_payload(names, item) for item in required_stems)
            required_ok = required_ok and "integrity/checksums.sha256" in names
            if version == "0.3.0":
                required_ok = required_ok and _has_payload(names, "knowledge/sections.jsonl")
            if manifest.keyword_index.get("path") and manifest.keyword_index.get("path") not in names:
                required_ok = required_ok and not manifest.keyword_index.get("required", False)
            checks["required_files"] = required_ok
            if not required_ok:
                raise ValueError("One or more required package files are missing.")

            docs = _jsonl_rows(_read_jsonl_payload(archive, "knowledge/documents.jsonl"))
            chunks = _jsonl_rows(_read_jsonl_payload(archive, "knowledge/chunks.jsonl"))
            pages = _jsonl_rows(_read_jsonl_payload(archive, "knowledge/pages.jsonl"))
            sources = _jsonl_rows(_read_jsonl_payload(archive, "sources/source-map.jsonl"))
            if _has_payload(names, "knowledge/sections.jsonl"):
                sections = _jsonl_rows(_read_jsonl_payload(archive, "knowledge/sections.jsonl"))
            else:
                sections = []
            if manifest.storage.get("profile") == "compact":
                content_path = manifest.storage.get("chunk_content_path")
                if not content_path:
                    raise ValueError("Compact package manifest does not identify its chunk content store.")
                content_rows = _jsonl_rows(_read_jsonl_payload(archive, content_path))
                content_store = {row["content_hash"]: row["content"] for row in content_rows}
                for chunk in chunks:
                    if "content" not in chunk:
                        key = chunk.get("content_ref") or chunk.get("content_hash")
                        if key not in content_store:
                            raise ValueError("Compact chunk references missing canonical content.")
                        chunk["content"] = content_store[key]
                    chunk.pop("content_ref", None)
            doc_models = [DocumentRecord.model_validate(doc) for doc in docs]
            chunk_models = [ChunkRecord.model_validate(chunk) for chunk in chunks]
            page_models = [ExtractedPageRecord.model_validate(page) for page in pages]
            section_models = [SectionRecord.model_validate(section) for section in sections]
            checks["jsonl"] = True

            doc_ids = {doc["document_id"] for doc in docs}
            chunk_ids = {chunk["chunk_id"] for chunk in chunks}
            source_ids = {source["document_id"] for source in sources}
            source_by_id = {source["document_id"]: source for source in sources}
            page_refs = {(page.document_id, page.page_number) for page in page_models}
            expected_page_refs = {(doc["document_id"], number) for doc in docs
                                  for number in range(1, doc["page_count"] + 1)}
            page_integrity = (page_refs == expected_page_refs and all(
                hashlib.sha256(page.content.encode("utf-8")).hexdigest() == page.checksum_sha256
                for page in page_models))
            checks["page_text"] = page_integrity
            chunks_by_document: dict[str, list[dict]] = {}
            for chunk in chunks:
                chunks_by_document.setdefault(chunk["document_id"], []).append(chunk)
            refs_ok = (len(doc_ids) == len(docs) and len(chunk_ids) == len(chunks)
                       and all(chunk["document_id"] in doc_ids for chunk in chunks)
                       and source_ids == doc_ids
                       and all(chunk["page_start"] <= chunk["page_end"] for chunk in chunks)
                       and all(chunk["page_end"] <= next(d["page_count"] for d in docs
                                                         if d["document_id"] == chunk["document_id"])
                               for chunk in chunks)
                       and all(source_by_id[doc["document_id"]].get("checksum_sha256") == doc["checksum_sha256"]
                               and [item.get("page") for item in source_by_id[doc["document_id"]].get("pages", [])]
                               == list(range(1, doc["page_count"] + 1)) for doc in docs)
                       and page_integrity
                       and all(hashlib.sha256(chunk["content"].encode("utf-8")).hexdigest()
                               == chunk.get("content_hash", chunk["checksum_sha256"])
                               and token_count(chunk["content"]) == chunk["token_count"] for chunk in chunks)
                       and all(sorted(chunk["position"] for chunk in rows) == list(range(len(rows)))
                               for rows in chunks_by_document.values()))
            manifest_docs = {doc.document_id: doc.model_dump(mode="json")
                             for doc in manifest.source_documents}
            refs_ok = refs_ok and set(manifest_docs) == doc_ids and all(
                manifest_docs[doc["document_id"]]["checksum_sha256"] == doc["checksum_sha256"]
                and manifest_docs[doc["document_id"]]["filename"] == doc["filename"] for doc in docs)
            if manifest.document_count is not None:
                refs_ok = refs_ok and manifest.document_count == len(docs)
            if manifest.page_count is not None:
                refs_ok = refs_ok and manifest.page_count == len(pages)
            if manifest.chunk_count is not None:
                refs_ok = refs_ok and manifest.chunk_count == len(chunks)
            checks["ids_and_sources"] = refs_ok
            if not refs_ok:
                raise ValueError("Document, chunk, or source-reference IDs, counts, or checksums are inconsistent.")

            if version == "0.3.0":
                section_ids = {section.section_id for section in section_models}
                section_map = {section.section_id: section for section in section_models}
                section_ok = bool(sections) and len(section_ids) == len(sections)
                section_ok = section_ok and all(
                    section.document_id in doc_ids
                    and (section.parent_section_id is None
                         or section.parent_section_id in section_ids
                         and section_map[section.parent_section_id].document_id == section.document_id)
                    for section in section_models)
                section_ok = section_ok and all(
                    chunk.get("parent_section_id") in section_ids
                    and chunk.get("chunk_index") == chunk["position"]
                    and chunk.get("content_hash") == hashlib.sha256(chunk["content"].encode("utf-8")).hexdigest()
                    for chunk in chunks)
                for rows in chunks_by_document.values():
                    ordered_rows = sorted(rows, key=lambda item: item["position"])
                    for index, chunk in enumerate(ordered_rows):
                        expected_previous = ordered_rows[index - 1]["chunk_id"] if index else None
                        expected_next = ordered_rows[index + 1]["chunk_id"] if index + 1 < len(ordered_rows) else None
                        section_ok = section_ok and chunk.get("previous_chunk_id") == expected_previous
                        section_ok = section_ok and chunk.get("next_chunk_id") == expected_next
                checks["sections"] = section_ok
                if not section_ok:
                    raise ValueError("Section hierarchy or chunk parent, content hash, index, or neighbor references are inconsistent.")
            else:
                checks["sections"] = True

            lexical_path = manifest.keyword_index.get("path", "indexes/lexical.db")
            lexical_available = lexical_path in names
            if lexical_available:
                with tempfile.TemporaryDirectory(prefix="ukf-verify-") as directory:
                    db_path = Path(directory) / "lexical.db"
                    db_path.write_bytes(archive.read(lexical_path))
                    with closing(sqlite3.connect(db_path)) as db:
                        integrity_row = db.execute("PRAGMA integrity_check").fetchone()
                        if not integrity_row or integrity_row[0] != "ok":
                            raise ValueError("SQLite keyword index integrity check failed.")
                        indexed_rows = db.execute(
                            "SELECT content, chunk_id, document_id, page_start, page_end FROM chunks_fts").fetchall()
                        engine_row = db.execute(
                            "SELECT value FROM index_metadata WHERE key='engine'").fetchone()
                        if not engine_row or engine_row[0] != "SQLite FTS5":
                            raise ValueError("The packaged keyword index does not identify itself as SQLite FTS5.")
                        expected_index = {chunk["chunk_id"]: (
                            chunk["content"], chunk["document_id"], str(chunk["page_start"]),
                            str(chunk["page_end"])) for chunk in chunks}
                        actual_index = {row[1]: (row[0], row[2], str(row[3]), str(row[4]))
                                        for row in indexed_rows}
                        if actual_index != expected_index:
                            raise ValueError("FTS5 index rows do not match the chunk list.")
                checks["fts5_index"] = True
                if manifest.keyword_index.get("chunks") != len(chunks) or manifest.keyword_index.get("documents") != len(docs):
                    raise ValueError("Manifest keyword-index counts do not match package contents.")
            else:
                checks["fts5_index"] = True
                warnings.append(ValidationIssue(code="missing_lexical_index",
                                                message="Optional lexical index is missing; keyword search is unavailable.",
                                                path=lexical_path, severity="warning"))

            registry_path = "embeddings/registry.json"
            vector_path = manifest.vector_index.get("path", "embeddings/vectors.f32") if manifest.vector_index else "embeddings/vectors.f32"
            has_registry = registry_path in names
            has_vectors = vector_path in names
            embedding_ok = True
            if has_registry and has_vectors:
                try:
                    registry = json.loads(archive.read(registry_path))
                    vector_bytes = archive.read(vector_path)
                    dimensions, count = int(registry["dimensions"]), int(registry["vector_count"])
                    embedding_ok = (dimensions > 0 and len(vector_bytes) == dimensions * count * 4
                                    and count == len(chunks)
                                    and registry.get("chunk_ids") == [chunk["chunk_id"] for chunk in chunks]
                                    and registry.get("normalized") is True
                                    and registry.get("similarity_metric") == "cosine"
                                    and bool(manifest.embeddings)
                                    and registry == manifest.embeddings[0]
                                    and manifest.vector_index
                                    and manifest.vector_index.get("dimensions") == dimensions
                                    and manifest.vector_index.get("count") == count
                                    and manifest.vector_index.get("path") == vector_path)
                    if embedding_ok:
                        values = [item[0] for item in struct.iter_unpack("<f", vector_bytes)]
                        embedding_ok = all(math.isfinite(value) for value in values)
                        if embedding_ok:
                            for offset in range(0, len(values), dimensions):
                                norm = math.sqrt(sum(value * value for value in values[offset:offset + dimensions]))
                                if not 0.998 <= norm <= 1.002:
                                    embedding_ok = False
                                    break
                except Exception:
                    embedding_ok = False
            elif has_registry or has_vectors or manifest.embeddings or manifest.vector_index:
                embedding_ok = False
            checks["embedding_index"] = True
            if not embedding_ok:
                warnings.append(ValidationIssue(code="incompatible_embedding_index",
                                                message="Semantic index is missing or incompatible; use lexical search.",
                                                path="embeddings/", severity="warning"))

            checksum_lines = archive.read("integrity/checksums.sha256").decode("ascii").splitlines()
            expected: dict[str, str] = {}
            for line in checksum_lines:
                digest, _, filename = line.partition("  ")
                if len(digest) != 64 or filename in expected or not filename:
                    raise ValueError("The checksum list has an invalid or duplicate entry.")
                expected[filename] = digest
            checksums_ok = set(expected) == names - {"integrity/checksums.sha256"}
            checksums_ok = checksums_ok and all(
                hashlib.sha256(archive.read(name)).hexdigest() == digest
                for name, digest in expected.items())
            inventory = {entry.path: entry.checksum_sha256 for entry in manifest.file_inventory}
            inventory_sizes = {entry.path: entry.size for entry in manifest.file_inventory}
            payload_hashes = {name: digest for name, digest in expected.items() if name != "manifest.json"}
            checksums_ok = checksums_ok and inventory == payload_hashes
            checksums_ok = checksums_ok and all(
                inventory_sizes.get(name) == len(archive.read(name)) for name in payload_hashes)
            checksums_ok = checksums_ok and manifest.integrity.get("inventory_entries") == len(expected)
            checks["checksums"] = checksums_ok
            if not checksums_ok:
                raise ValueError("Package checksum verification failed.")
            for doc in doc_models:
                for warning in doc.warnings:
                    warnings.append(ValidationIssue(code="document_warning", message=warning,
                                                    path=doc.filename, severity="warning"))
                if doc.extraction_confidence is not None and doc.extraction_confidence < 0.5:
                    warnings.append(ValidationIssue(code="low_extraction_confidence",
                                                    message="Document extraction confidence is low.",
                                                    path=doc.filename, severity="warning"))
            for page in page_models:
                if not page.content.strip():
                    warnings.append(ValidationIssue(code="empty_page", message="Page has no extracted text.",
                                                    path=f"{page.document_id}:{page.page_number}",
                                                    severity="warning"))
                for warning in page.warnings:
                    warnings.append(ValidationIssue(code="page_warning", message=warning,
                                                    path=f"{page.document_id}:{page.page_number}",
                                                    severity="warning"))
            if not manifest.embeddings:
                warnings.append(ValidationIssue(code="semantic_index_unavailable",
                                                message="This package has no semantic index; lexical retrieval remains available.",
                                                path="embeddings/", severity="warning"))
    except Exception as exc:
        errors.append(ValidationIssue(code="validation_failed", message=str(exc), severity="error"))
    return ValidationReport(valid=not errors and all(checks.values()), package_id=package_id,
                            checks=checks, errors=errors, warnings=warnings)
