from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile

import pytest

from ukf import CompatibilityError, FeatureUnavailableError, PackageError, UKFReader


def sample_package(path, version="0.3.0", corrupt=False, required_features=None):
    document = {"document_id": "doc-1", "filename": "sample.pdf", "page_count": 1}
    chunk = {"chunk_id": "chunk-1", "document_id": "doc-1", "content": "machine learning architecture",
             "source_pages": [1], "page_start": 1, "page_end": 1, "parent_section_id": "sec-1",
             "heading_path": ["Systems"]}
    records = {
        "knowledge/documents.jsonl": (json.dumps(document) + "\n").encode(),
        "knowledge/chunks.jsonl": (json.dumps(chunk) + "\n").encode(),
        "knowledge/pages.jsonl": (json.dumps({"document_id": "doc-1", "page_number": 1,
                                               "content": "machine learning architecture",
                                               "checksum_sha256": hashlib.sha256(b"machine learning architecture").hexdigest()}) + "\n").encode(),
        "knowledge/sections.jsonl": (json.dumps({"section_id": "sec-1", "document_id": "doc-1"}) + "\n").encode(),
        "sources/source-map.jsonl": (json.dumps({"document_id": "doc-1", "pages": [{"page": 1}]}) + "\n").encode(),
    }
    db_path = path.with_suffix(".db")
    db = sqlite3.connect(db_path)
    db.execute("CREATE VIRTUAL TABLE chunks_fts USING fts5(content, chunk_id UNINDEXED, document_id UNINDEXED, parent_section_id UNINDEXED, page_start UNINDEXED, page_end UNINDEXED, heading_path UNINDEXED)")
    db.execute("CREATE TABLE index_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    db.execute("INSERT INTO index_metadata VALUES ('engine', 'SQLite FTS5')")
    db.execute("INSERT INTO chunks_fts VALUES (?, ?, ?, ?, ?, ?, ?)",
                (chunk["content"], chunk["chunk_id"], "doc-1", "sec-1", 1, 1, "Systems"))
    db.commit()
    db.close()
    records["indexes/lexical.db"] = db_path.read_bytes()
    manifest = {"ukf_format": "universal-knowledge-format", "specification_version": version,
                "package_id": "package-1", "title": "Sample", "source_documents": [document],
                "processing": {}, "chunking": {}, "keyword_index": {"path": "indexes/lexical.db"},
                "required_features": required_features or [],
                "file_inventory": [{"path": name, "size": len(data),
                                     "checksum_sha256": hashlib.sha256(data).hexdigest()}
                                    for name, data in sorted(records.items())], "integrity": {}}
    if version == "0.3.0":
        records["knowledge/sections.jsonl"] = (json.dumps({"section_id": "sec-1", "document_id": "doc-1"}) + "\n").encode()
    manifest_raw = json.dumps(manifest).encode()
    records["manifest.json"] = manifest_raw
    checksums = b"".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n".encode()
                         for name, data in sorted(records.items()))
    if corrupt:
        records["knowledge/chunks.jsonl"] += b"tamper"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in records.items():
            archive.writestr(name, data)
        archive.writestr("integrity/checksums.sha256", checksums)
    db_path.unlink()
    return path


def test_reader_opens_valid_package_and_searches(tmp_path):
    path = sample_package(tmp_path / "sample.ukf")
    with UKFReader.open(path) as reader:
        assert reader.get_manifest()["specification_version"] == "0.3.0"
        assert reader.list_documents()[0]["document_id"] == "doc-1"
        assert reader.get_chunks(offset=0, limit=1)[0]["chunk_id"] == "chunk-1"
        assert reader.get_pages("doc-1")[0]["page_number"] == 1
        assert reader.get_sections("doc-1")
        assert reader.get_source_reference("doc-1")["pages"] == [{"page": 1}]
        assert reader.search("machine learning", top_k=1)[0].source_pages == (1,)
        assert reader.get_package_info().valid


def test_reader_rejects_checksum_tampering(tmp_path):
    path = sample_package(tmp_path / "bad.ukf", corrupt=True)
    with pytest.raises(PackageError, match="Checksum"):
        UKFReader.open(path)


def test_reader_rejects_unsupported_versions(tmp_path):
    path = sample_package(tmp_path / "future.ukf", version="9.0.0")
    with pytest.raises(CompatibilityError, match="Unsupported"):
        UKFReader.open(path)


def test_reader_rejects_unknown_mandatory_features_and_supports_no_embedding_packages(tmp_path):
    path = sample_package(tmp_path / "feature.ukf", required_features=["future-index-v1"])
    with pytest.raises(CompatibilityError, match="mandatory UKF feature"):
        UKFReader.open(path)
    usable = sample_package(tmp_path / "no-embeddings.ukf")
    with UKFReader.open(usable) as reader:
        assert reader.search("machine learning", mode="hybrid")
        with pytest.raises(FeatureUnavailableError, match="does not contain a semantic vector index"):
            reader.search_semantic([0.0, 1.0])


def test_reader_rejects_unsafe_archive_paths(tmp_path):
    valid = sample_package(tmp_path / "safe.ukf")
    unsafe = tmp_path / "unsafe.ukf"
    with zipfile.ZipFile(valid) as source, zipfile.ZipFile(unsafe, "w") as target:
        for name in source.namelist():
            target.writestr(name, source.read(name))
        target.writestr("../outside.txt", b"not extracted")
    with pytest.raises(PackageError, match="Unsafe"):
        UKFReader.open(unsafe)


@pytest.mark.parametrize("filename,version", [
    ("ukf-0.2-draft.ukf", "0.2.0-draft"),
    ("ukf-0.3-standard.ukf", "0.3.0"),
    ("ukf-0.3-compact.ukf", "0.3.0"),
])
def test_shared_conformance_fixtures(filename, version):
    fixture = __import__("pathlib").Path(__file__).parents[2] / "conformance" / "fixtures" / filename
    with UKFReader.open(fixture) as package:
        assert package.manifest["specification_version"] == version
        assert package.validate()["valid"]
        assert package.list_documents()
        assert package.get_chunks(limit=2)


def test_mcp_path_scope_requires_explicit_directory(monkeypatch, tmp_path):
    from ukf.mcp_server import _authorized
    root = tmp_path / "approved"
    root.mkdir()
    package = root / "sample.ukf"
    package.write_bytes(b"placeholder")
    monkeypatch.setenv("UKF_MCP_ALLOWED_DIRS", str(root))
    assert _authorized(str(package)) == package.resolve()
    outside = tmp_path / "outside.ukf"
    outside.write_bytes(b"placeholder")
    with pytest.raises(PermissionError):
        _authorized(str(outside))
    monkeypatch.delenv("UKF_MCP_ALLOWED_DIRS")
    with pytest.raises(RuntimeError, match="explicitly authorized"):
        _authorized(str(package))
