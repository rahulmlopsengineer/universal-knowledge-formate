from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from .models import Manifest, SectionRecord
from .packaging import _json_bytes, _jsonl_bytes, validate_package
from .reader import UKFReader


def migrate_020_to_030(source: str | Path, destination: str | Path) -> dict:
    source_path = Path(source)
    destination_path = Path(destination)
    if source_path.resolve() == destination_path.resolve():
        raise ValueError("Choose a different output path so the original package remains untouched.")
    report = validate_package(source_path)
    if not report.valid:
        raise ValueError("Cannot migrate an invalid package: " + "; ".join(item.message for item in report.errors))
    reader = UKFReader(source_path)
    if reader.manifest.specification_version != "0.2.0-draft":
        raise ValueError("Migration accepts UKF 0.2.0-draft packages only.")
    with zipfile.ZipFile(source_path, "r") as archive:
        payloads = {name: archive.read(name) for name in archive.namelist()
                    if name not in {"manifest.json", "integrity/checksums.sha256"}}
    root_sections = {}
    sections = []
    for document in reader.documents:
        section_id = document.document_id + "-legacy-root"
        root_sections[document.document_id] = section_id
        sections.append(SectionRecord(section_id=section_id, document_id=document.document_id,
                                      title=None, level=0, heading_confidence=1.0,
                                      page_start=1, page_end=document.page_count))
    chunks = [chunk.model_dump(mode="json") for chunk in reader.chunks]
    by_document = {}
    for chunk in chunks:
        by_document.setdefault(chunk["document_id"], []).append(chunk)
        chunk["parent_section_id"] = root_sections[chunk["document_id"]]
        chunk["heading_path"] = []
        chunk["chunk_index"] = chunk["position"]
        chunk["content_hash"] = hashlib.sha256(chunk["content"].encode("utf-8")).hexdigest()
        chunk["chunking_strategy"] = "migrated-from-ukf-0.2.0-draft"
        chunk["source_pages"] = list(range(chunk["page_start"], chunk["page_end"] + 1))
    for rows in by_document.values():
        rows.sort(key=lambda item: item["position"])
        for index, row in enumerate(rows):
            row["previous_chunk_id"] = rows[index - 1]["chunk_id"] if index else None
            row["next_chunk_id"] = rows[index + 1]["chunk_id"] if index + 1 < len(rows) else None
    source_metadata = [{"document_id": doc.document_id, "extraction_method": doc.extraction_method,
                        "extraction_metadata": doc.extraction_metadata, "ocr_provider": doc.ocr_provider,
                        "ocr_version": doc.ocr_version, "ocr_pages": doc.ocr_pages,
                        "checksum_sha256": doc.checksum_sha256} for doc in reader.documents]
    payloads["knowledge/chunks.jsonl"] = _jsonl_bytes(chunks)
    payloads["knowledge/sections.jsonl"] = _jsonl_bytes([item.model_dump(mode="json") for item in sections])
    payloads["sources/source-metadata.jsonl"] = _jsonl_bytes(source_metadata)
    manifest_data = reader.manifest.model_dump(mode="json")
    manifest_data.update({
        "specification_version": "0.3.0",
        "package_name": reader.manifest.title,
        "document_count": len(reader.documents),
        "page_count": len(reader.pages),
        "chunk_count": len(reader.chunks),
        "storage": {"profile": "standard", "compression": "zip-deflate",
                    "canonical_page_text": "knowledge/pages.jsonl",
                    "chunk_content_path": None, "deduplication": "none"},
        "extraction": {"migration_source": "0.2.0-draft",
                       "legacy_heading_structure": "not inferred"},
        "ocr": {"enabled": any(doc.ocr_pages for doc in reader.documents),
                "providers": sorted({doc.ocr_provider for doc in reader.documents if doc.ocr_provider})},
        "extensions": {}
    })
    manifest = Manifest.model_validate(manifest_data)
    inventory = [{"path": name, "size": len(data),
                  "checksum_sha256": hashlib.sha256(data).hexdigest()}
                 for name, data in sorted(payloads.items())]
    manifest_data = manifest.model_dump(mode="json")
    manifest_data["file_inventory"] = inventory
    manifest_data["integrity"] = {"algorithm": "sha256",
                                  "checksum_file": "integrity/checksums.sha256",
                                  "inventory_entries": len(inventory) + 1}
    payloads["manifest.json"] = _json_bytes(manifest_data)
    checksum_data = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                            for name, data in sorted(payloads.items())).encode("ascii")
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, data in payloads.items():
            archive.writestr(name, data)
        archive.writestr("integrity/checksums.sha256", checksum_data)
    migrated = validate_package(destination_path)
    if not migrated.valid:
        destination_path.unlink(missing_ok=True)
        raise RuntimeError("Migrated package failed validation: "
                           + "; ".join(item.message for item in migrated.errors))
    return {"source": str(source_path), "destination": str(destination_path),
            "specification_version": "0.3.0", "validation": migrated.model_dump(mode="json")}