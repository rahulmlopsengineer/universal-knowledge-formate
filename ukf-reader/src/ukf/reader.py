"""Standalone ZIP/JSONL/FTS5 reader for UKF 0.2 and 0.3 archives."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import sqlite3
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from .exceptions import CompatibilityError, FeatureUnavailableError, PackageError
from .models import PackageInfo, SearchResult

SUPPORTED_VERSIONS = {"0.2.0-draft", "0.3.0"}
MAX_ENTRIES = 512
MAX_EXPANDED_BYTES = 512 * 1024 * 1024
MAX_ENTRY_BYTES = 128 * 1024 * 1024
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024


def _rows(raw: bytes, path: str) -> list[dict[str, Any]]:
    try:
        result = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PackageError(f"Malformed UTF-8 JSONL in {path}: {exc}") from exc
    if any(not isinstance(row, dict) for row in result):
        raise PackageError(f"Every non-empty line in {path} must contain a JSON object.")
    return result


class UKFReader:
    """Read and search a local `.ukf` package without the UKF service.

    The reader never extracts archive paths. `open()` validates archive paths,
    size limits, supported version, and checksums before exposing package data.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._archive: zipfile.ZipFile | None = None
        self._chunks: list[dict[str, Any]] = []
        self._pages: list[dict[str, Any]] = []
        self._sections: list[dict[str, Any]] = []
        self._documents: list[dict[str, Any]] = []
        self._sources: list[dict[str, Any]] = []
        self._manifest: dict[str, Any] = {}
        self._open()

    @classmethod
    def open(cls, path: str | Path) -> "UKFReader":
        return cls(path)

    def _open(self) -> None:
        try:
            self._archive = zipfile.ZipFile(self.path, "r")
            self.validate()
            self._manifest = json.loads(self._archive.read("manifest.json"))
            names = set(self._archive.namelist())
            self._documents = _rows(self._read("knowledge/documents.jsonl"), "knowledge/documents.jsonl")
            raw_chunks = _rows(self._read("knowledge/chunks.jsonl"), "knowledge/chunks.jsonl")
            self._pages = _rows(self._read("knowledge/pages.jsonl"), "knowledge/pages.jsonl")
            self._sections = (_rows(self._read("knowledge/sections.jsonl"), "knowledge/sections.jsonl")
                              if self._has("knowledge/sections.jsonl") else [])
            self._sources = _rows(self._read("sources/source-map.jsonl"), "sources/source-map.jsonl")
            if self._manifest.get("storage", {}).get("profile") == "compact":
                content_path = self._manifest.get("storage", {}).get("chunk_content_path")
                if not isinstance(content_path, str):
                    raise PackageError("Compact package is missing storage.chunk_content_path.")
                content_rows = _rows(self._read(content_path), content_path)
                content_store = {row.get("content_hash"): row.get("content") for row in content_rows}
                for row in raw_chunks:
                    content_hash = row.get("content_ref") or row.get("content_hash")
                    content = content_store.get(content_hash)
                    if not isinstance(content, str):
                        raise PackageError(f"Compact chunk content reference {content_hash!r} is missing.")
                    row["content"] = content
                    row.pop("content_ref", None)
            self._chunks = raw_chunks
            self._validate_records()
        except (PackageError, CompatibilityError):
            self.close()
            raise
        except (zipfile.BadZipFile, OSError, KeyError, TypeError, ValueError) as exc:
            self.close()
            if isinstance(exc, PackageError | CompatibilityError):
                raise
            raise PackageError(f"Could not open UKF package: {exc}") from exc

    def _validate_records(self) -> None:
        document_ids = [str(row.get("document_id", "")) for row in self._documents]
        if not all(document_ids) or len(document_ids) != len(set(document_ids)):
            raise PackageError("Document identifiers must be present and unique.")
        known_documents = set(document_ids)
        section_ids = [str(row.get("section_id", "")) for row in self._sections]
        if len(section_ids) != len(set(section_ids)):
            raise PackageError("Section identifiers must be unique.")
        known_sections = set(section_ids)
        for section in self._sections:
            if section.get("document_id") not in known_documents:
                raise PackageError("A section refers to a missing document.")
            parent = section.get("parent_section_id")
            if parent is not None and parent not in known_sections:
                raise PackageError("A section refers to a missing parent section.")
        chunk_ids = [str(row.get("chunk_id", "")) for row in self._chunks]
        if not all(chunk_ids) or len(chunk_ids) != len(set(chunk_ids)):
            raise PackageError("Chunk identifiers must be present and unique.")
        for chunk in self._chunks:
            document_id = chunk.get("document_id")
            doc = next((item for item in self._documents if item.get("document_id") == document_id), None)
            if doc is None:
                raise PackageError("A chunk refers to a missing document.")
            start, end = int(chunk.get("page_start", 0)), int(chunk.get("page_end", 0))
            if start < 1 or end < start or end > int(doc.get("page_count", 0)):
                raise PackageError("A chunk has an invalid source page range.")
            content = chunk.get("content")
            if not isinstance(content, str) or not content.strip():
                raise PackageError("Every chunk must have non-empty UTF-8 content.")
            expected = chunk.get("content_hash") or chunk.get("checksum_sha256")
            if expected and hashlib.sha256(content.encode("utf-8")).hexdigest() != expected:
                raise PackageError(f"Chunk content hash mismatch: {chunk.get('chunk_id')}.")
            parent = chunk.get("parent_section_id")
            if parent is not None and self._sections and parent not in known_sections:
                raise PackageError("A chunk refers to a missing section.")
        for page in self._pages:
            doc = next((item for item in self._documents if item.get("document_id") == page.get("document_id")), None)
            if doc is None or not 1 <= int(page.get("page_number", 0)) <= int(doc.get("page_count", 0)):
                raise PackageError("A page record has an invalid document or page reference.")
            digest = page.get("checksum_sha256")
            if digest and hashlib.sha256(str(page.get("content", "")).encode("utf-8")).hexdigest() != digest:
                raise PackageError("Page text checksum mismatch.")
        page_refs = {(row.get("document_id"), int(row.get("page_number", 0))) for row in self._pages}
        if len(page_refs) != len(self._pages):
            raise PackageError("Duplicate document/page records are not allowed.")
        expected_pages = {(doc.get("document_id"), page)
                          for doc in self._documents for page in range(1, int(doc.get("page_count", 0)) + 1)}
        if page_refs != expected_pages:
            raise PackageError("Page records do not cover the declared document page ranges.")
        source_map = {row.get("document_id"): row for row in self._sources}
        if set(source_map) != known_documents or len(source_map) != len(self._sources):
            raise PackageError("Source map document IDs do not match package documents.")
        for doc in self._documents:
            expected = list(range(1, int(doc.get("page_count", 0)) + 1))
            found = [item.get("page") for item in source_map[doc["document_id"]].get("pages", [])]
            if found != expected:
                raise PackageError("Source map page references do not match document page numbering.")
        manifest_ids = {str(item.get("document_id", "")) for item in self._manifest.get("source_documents", [])}
        if manifest_ids and manifest_ids != known_documents:
            raise PackageError("Manifest source document IDs do not match document records.")

    def _has(self, name: str) -> bool:
        assert self._archive is not None
        names = set(self._archive.namelist())
        return name in names or name + ".gz" in names

    def _read(self, name: str) -> bytes:
        assert self._archive is not None
        names = set(self._archive.namelist())
        stored = name if name in names else name + ".gz" if name + ".gz" in names else None
        if stored is None:
            raise PackageError(f"Required package entry is missing: {name}")
        data = self._archive.read(stored)
        if stored.endswith(".gz"):
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as stream:
                    result = stream.read(MAX_ENTRY_BYTES + 1)
            except (OSError, EOFError) as exc:
                raise PackageError(f"Invalid gzip payload {stored}: {exc}") from exc
            if len(result) > MAX_ENTRY_BYTES:
                raise PackageError(f"Expanded entry exceeds {MAX_ENTRY_BYTES} bytes: {stored}")
            return result
        return data

    def validate(self) -> dict[str, Any]:
        """Verify package structure and checksums; return a compact report."""
        try:
            with zipfile.ZipFile(self.path, "r") as archive:
                infos = archive.infolist()
                names = [item.filename for item in infos]
                if self.path.stat().st_size > MAX_ARCHIVE_BYTES:
                    raise PackageError("Package exceeds compressed archive size limit.")
                if len(infos) > MAX_ENTRIES or sum(item.file_size for item in infos) > MAX_EXPANDED_BYTES:
                    raise PackageError("Package exceeds archive resource limits.")
                if len(names) != len(set(names)):
                    raise PackageError("Archive contains duplicate paths.")
                for item in infos:
                    path = PurePosixPath(item.filename)
                    if (path.is_absolute() or ".." in path.parts or "\\" in item.filename
                            or "\x00" in item.filename or (path.parts and ":" in path.parts[0])
                            or item.file_size > MAX_ENTRY_BYTES or item.flag_bits & 1):
                        raise PackageError(f"Unsafe or oversized archive entry: {item.filename}")
                if archive.testzip() is not None:
                    raise PackageError("Archive CRC check failed.")
                if "manifest.json" not in names or "integrity/checksums.sha256" not in names:
                    raise PackageError("Package is missing manifest or checksum list.")
                manifest = json.loads(archive.read("manifest.json"))
                version = manifest.get("specification_version", "0.2.0-draft")
                if version not in SUPPORTED_VERSIONS:
                    raise CompatibilityError(f"Unsupported UKF specification version: {version}")
                required_features = manifest.get("required_features", [])
                if not isinstance(required_features, list) or any(not isinstance(item, str) for item in required_features):
                    raise PackageError("manifest.required_features must be an array of strings.")
                if required_features:
                    raise CompatibilityError("Unsupported mandatory UKF feature(s): " + ", ".join(required_features))
                if manifest.get("ukf_format") != "universal-knowledge-format":
                    raise PackageError("manifest.ukf_format is missing or invalid.")
                checksums = {}
                for line in archive.read("integrity/checksums.sha256").decode("ascii").splitlines():
                    try:
                        digest, name = line.split("  ", 1)
                    except ValueError as exc:
                        raise PackageError("Malformed integrity/checksums.sha256 entry.") from exc
                    checksums[name] = digest
                required = ["manifest.json"]
                required += [name if name in names else name + ".gz" for name in (
                    "knowledge/documents.jsonl", "knowledge/chunks.jsonl",
                    "knowledge/pages.jsonl", "sources/source-map.jsonl")]
                if version == "0.3.0":
                    section = "knowledge/sections.jsonl" if "knowledge/sections.jsonl" in names else "knowledge/sections.jsonl.gz"
                    required.append(section)
                for name in names:
                    if name in {"integrity/checksums.sha256"}:
                        continue
                    expected = checksums.get(name)
                    if not expected or hashlib.sha256(archive.read(name)).hexdigest() != expected:
                        raise PackageError(f"Checksum validation failed for {name}.")
                inventory = manifest.get("file_inventory", [])
                if isinstance(inventory, list):
                    payload_names = set(names) - {"manifest.json", "integrity/checksums.sha256"}
                    inventory_names = {str(item.get("path", "")) for item in inventory if isinstance(item, dict)}
                    if inventory_names != payload_names:
                        raise PackageError("manifest.file_inventory does not match archive entries.")
                    for item in inventory:
                        name = str(item.get("path", ""))
                        actual = archive.read(name) if name in payload_names else b""
                        if (name not in payload_names or int(item.get("size", -1)) != len(actual)
                                or item.get("checksum_sha256") != hashlib.sha256(actual).hexdigest()):
                            raise PackageError(f"Manifest inventory size does not match {name}.")
                # Some older writers exclude the checksum list from its own checksum inventory.
                for name in required:
                    if name not in names:
                        raise PackageError(f"Required package entry is missing: {name}")
                return {"valid": True, "specification_version": version,
                        "package_id": manifest.get("package_id"), "checksums_verified": len(names) - 1}
        except (zipfile.BadZipFile, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PackageError(f"Package validation failed: {exc}") from exc

    @property
    def manifest(self) -> dict[str, Any]:
        self._ensure_open()
        return self._manifest

    @property
    def documents(self) -> list[dict[str, Any]]:
        self._ensure_open()
        return list(self._documents)

    def _ensure_open(self) -> None:
        if self._archive is None:
            raise PackageError("Reader is closed.")

    def get_manifest(self) -> dict[str, Any]:
        return self.manifest

    def list_documents(self) -> list[dict[str, Any]]:
        return self.documents

    def get_document(self, document_id: str) -> dict[str, Any] | None:
        return next((doc for doc in self._documents if doc.get("document_id") == document_id), None)

    def get_pages(self, document_id: str, *, page: int | None = None) -> list[dict[str, Any]]:
        return [item for item in self._pages if item.get("document_id") == document_id
                and (page is None or item.get("page_number") == page)]

    def get_sections(self, document_id: str | None = None) -> list[dict[str, Any]]:
        return [item for item in self._sections if document_id is None or item.get("document_id") == document_id]

    def get_chunks(self, document_id: str | None = None, *, section_id: str | None = None,
                   offset: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        rows = [item for item in self._chunks
                if (document_id is None or item.get("document_id") == document_id)
                and (section_id is None or item.get("parent_section_id") == section_id)]
        return rows[max(0, offset):max(0, offset) + max(0, min(limit, 1000))]

    def get_source_reference(self, document_id: str) -> dict[str, Any] | None:
        return next((item for item in self._sources if item.get("document_id") == document_id), None)

    def get_package_info(self) -> PackageInfo:
        manifest = self.manifest
        return PackageInfo(str(self.path), manifest.get("package_id", ""),
                           manifest.get("specification_version", "0.2.0-draft"),
                           len(self._documents), len(self._pages), len(self._chunks),
                           self.path.stat().st_size, True)

    def search(self, query: str, *, mode: str = "keyword", top_k: int = 5,
               document_id: str | None = None, section_id: str | None = None,
               query_vector: list[float] | None = None) -> list[SearchResult]:
        self._ensure_open()
        if mode not in {"keyword", "semantic", "hybrid"}:
            raise ValueError("mode must be 'keyword', 'semantic', or 'hybrid'.")
        if mode == "semantic":
            if query_vector is None:
                raise ValueError("Provide query_vector for semantic search; the reader does not load models.")
            return self.search_semantic(query_vector, top_k=top_k,
                                        document_id=document_id, section_id=section_id)
        lexical = self._keyword_search(query, top_k=max(1, min(500, top_k * 5)),
                                       document_id=document_id, section_id=section_id)
        if mode == "keyword" or query_vector is None:
            return lexical[:max(1, min(top_k, 100))]
        semantic = self._vector_search(query_vector, top_k=max(1, min(500, top_k * 5)),
                                       document_id=document_id, section_id=section_id)
        ranks: dict[str, dict[str, Any]] = {}
        for rank, hit in enumerate(lexical, 1):
            ranks.setdefault(hit.chunk_id, {"hit": hit, "score": 0.0})["score"] += 1 / (60 + rank)
        for rank, hit in enumerate(semantic, 1):
            row = ranks.setdefault(hit.chunk_id, {"hit": hit, "score": 0.0})
            row["score"] += 1 / (60 + rank)
            if hit.chunk_id not in {x.chunk_id for x in lexical}:
                row["hit"] = hit
        output = []
        for row in sorted(ranks.values(), key=lambda item: item["score"], reverse=True):
            hit = row["hit"]
            output.append(SearchResult(**{**hit.__dict__, "score": row["score"], "retrieval_mode": "hybrid"}))
            if len(output) >= max(1, min(top_k, 100)):
                break
        return output

    def search_semantic(self, query_vector: list[float], *, top_k: int = 5,
                        document_id: str | None = None,
                        section_id: str | None = None) -> list[SearchResult]:
        """Search stored vectors using a caller-provided compatible query vector."""
        if not self._manifest.get("vector_index"):
            raise FeatureUnavailableError("This package does not contain a semantic vector index.")
        return self._vector_search(query_vector, top_k=max(1, min(100, top_k)),
                                   document_id=document_id, section_id=section_id)

    def _keyword_search(self, query: str, *, top_k: int, document_id: str | None,
                        section_id: str | None) -> list[SearchResult]:
        assert self._archive is not None
        index_path = self._manifest.get("keyword_index", {}).get("path", "indexes/lexical.db")
        if index_path not in self._archive.namelist():
            raise FeatureUnavailableError("This package does not contain its declared keyword index.")
        terms = [term.replace('"', '""') for term in query.split() if term.strip()]
        if not terms:
            return []
        match = " AND ".join(f'"{term}"' for term in terms)
        connection = sqlite3.connect(":memory:")
        try:
            connection.deserialize(self._archive.read(index_path))
            connection.row_factory = sqlite3.Row
            columns = {row[1] for row in connection.execute("PRAGMA table_info(chunks_fts)")}
            where = ["chunks_fts MATCH ?"]
            params: list[Any] = [match]
            if document_id:
                where.append("document_id = ?")
                params.append(document_id)
            if section_id and "parent_section_id" in columns:
                where.append("parent_section_id = ?")
                params.append(section_id)
            params.append(top_k)
            rows = connection.execute(
                "SELECT chunk_id, document_id, bm25(chunks_fts) AS rank FROM chunks_fts WHERE "
                + " AND ".join(where) + " ORDER BY rank LIMIT ?", params).fetchall()
        except (sqlite3.DatabaseError, AttributeError) as exc:
            raise FeatureUnavailableError(f"Keyword index is unavailable in this Python/SQLite build: {exc}") from exc
        finally:
            connection.close()
        docs = {doc.get("document_id"): doc for doc in self._documents}
        chunks = {chunk.get("chunk_id"): chunk for chunk in self._chunks}
        results = []
        for rank, row in enumerate(rows, 1):
            chunk = chunks.get(row["chunk_id"])
            if not chunk or (section_id and chunk.get("parent_section_id") != section_id):
                continue
            doc = docs.get(row["document_id"], {})
            results.append(SearchResult(row["chunk_id"], row["document_id"], doc.get("filename", ""),
                                        chunk.get("content", ""), tuple(chunk.get("source_pages") or
                                        range(int(chunk.get("page_start", 1)), int(chunk.get("page_end", 1)) + 1)),
                                        chunk.get("page_start", 1), chunk.get("page_end", 1),
                                        chunk.get("parent_section_id"), tuple(chunk.get("heading_path", [])),
                                        -float(row["rank"]), lexical_rank=rank))
        return results

    def _vector_search(self, vector: list[float], *, top_k: int, document_id: str | None,
                       section_id: str | None) -> list[SearchResult]:
        assert self._archive is not None
        index = self._manifest.get("vector_index")
        if not index:
            return []
        try:
            registry = json.loads(self._archive.read("embeddings/registry.json"))
            raw = self._archive.read(index.get("path", "embeddings/vectors.f32"))
            dimensions = int(registry["dimensions"])
            if len(vector) != dimensions or len(raw) != dimensions * int(registry["vector_count"]) * 4:
                raise CompatibilityError("Query vector dimensions do not match the package index.")
            import struct
            scored = []
            ids = registry["chunk_ids"]
            for row, chunk_id in enumerate(ids):
                values = struct.unpack_from(f"<{dimensions}f", raw, row * dimensions * 4)
                score = sum(float(a) * float(b) for a, b in zip(vector, values))
                scored.append((score, chunk_id))
        except (KeyError, ValueError, OSError) as exc:
            raise CompatibilityError(f"Vector index metadata is incompatible: {exc}") from exc
        chunk_map = {chunk.get("chunk_id"): chunk for chunk in self._chunks}
        doc_map = {doc.get("document_id"): doc for doc in self._documents}
        results = []
        for rank, (score, chunk_id) in enumerate(sorted(scored, reverse=True), 1):
            chunk = chunk_map.get(chunk_id)
            if not chunk or (document_id and chunk.get("document_id") != document_id):
                continue
            if section_id and chunk.get("parent_section_id") != section_id:
                continue
            doc = doc_map.get(chunk["document_id"], {})
            results.append(SearchResult(chunk_id, chunk["document_id"], doc.get("filename", ""),
                                        chunk.get("content", ""), tuple(chunk.get("source_pages") or
                                        range(int(chunk.get("page_start", 1)), int(chunk.get("page_end", 1)) + 1)),
                                        chunk.get("page_start", 1), chunk.get("page_end", 1),
                                        chunk.get("parent_section_id"), tuple(chunk.get("heading_path", [])),
                                        score, vector_rank=rank, retrieval_mode="hybrid"))
            if len(results) >= top_k:
                break
        return results

    def close(self) -> None:
        if self._archive is not None:
            self._archive.close()
            self._archive = None

    def __enter__(self) -> "UKFReader":
        self._ensure_open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
