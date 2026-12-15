from __future__ import annotations

import importlib.util
import hashlib
import json
import sys
import types
import zipfile
import pytest
from fastapi.testclient import TestClient

from ukf_engine.chunking import LayoutBlock, PageText, make_chunks, make_structure, token_count
from ukf_engine.extract import extract_pdf, validate_pdf
from ukf_engine.indexing import build_fts_index, search_fts
from ukf_engine.models import ChunkingConfig, ChunkRecord, DocumentRecord, ProcessingConfig
from ukf_engine.normalize import normalize_text
from ukf_engine.packaging import create_package, validate_package
from ukf_engine.reader import UKFReader
from ukf_engine.converter import compare_files, compare_formats, convert_document, supported_conversions


def pdf_bytes(texts: list[str], password: str | None = None) -> bytes:
    fitz = pytest.importorskip("pymupdf")
    pdf = fitz.open()
    for text in texts:
        page = pdf.new_page()
        if text:
            page.insert_text((72, 72), text)
    options = {"encryption": fitz.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": "owner"} if password else {}
    return pdf.tobytes(**options)


def make_extracted_document(filename="notes.pdf", body="The river flows east. The river is clear."):
    data = pdf_bytes([body])
    item = extract_pdf(filename, data, ChunkingConfig())
    return item


def test_text_normalization_preserves_lines_and_repeated_content():
    value = normalize_text("TITLE\r\n  meaningful   text\r\n\r\n\r\nTITLE")
    assert value == "TITLE\nmeaningful text\n\nTITLE"


def test_chunking_keeps_pages_and_provenance_and_overlap():
    text = "\n\n".join(f"Section {i}: A useful sentence with enough words to create a small chunk number {i}." for i in range(24))
    chunks = make_chunks("doc-1", [PageText(1, text[:len(text)//2]), PageText(2, text[len(text)//2:])],
                         ChunkingConfig(target_tokens=100, overlap_tokens=20))
    assert len(chunks) > 1
    assert all(chunk.document_id == "doc-1" and chunk.page_start <= chunk.page_end for chunk in chunks)
    assert all(chunk.chunk_id and len(chunk.checksum_sha256) == 64 for chunk in chunks)
    assert all(chunk.token_count == token_count(chunk.content) for chunk in chunks)
    joined = " ".join(chunk.content for chunk in chunks)
    assert "Section 0" in joined and "Section 23" in joined


def test_pdf_validation_rejects_wrong_extension_and_bad_header():
    with pytest.raises(ValueError, match=r"\.pdf"):
        validate_pdf("notes.txt", b"not a PDF")
    with pytest.raises(ValueError, match="header"):
        validate_pdf("notes.pdf", b"not a PDF")


def test_pdf_openability_rejects_malformed_body():
    with pytest.raises(ValueError, match="malformed"):
        extract_pdf("malformed.pdf", b"%PDF-1.7\nnot an actual PDF object tree", ChunkingConfig())


def test_pdf_extraction_records_page_numbers_and_metadata():
    data = pdf_bytes(["A title\n\nA sufficiently long paragraph about local knowledge extraction and source references.",
                      "Second page contains another sufficiently long paragraph for testing page references."])
    result = extract_pdf("research.pdf", data, ChunkingConfig())
    assert result.document.filename == "research.pdf"
    assert result.document.page_count == 2
    assert result.pages[0].page == 1 and result.pages[1].page == 2
    assert result.chunks and all(1 <= chunk.page_start <= chunk.page_end <= 2 for chunk in result.chunks)
    assert result.document.checksum_sha256 == hashlib.sha256(data).hexdigest()


def test_password_protected_pdf_is_rejected():
    with pytest.raises(ValueError, match="Password-protected"):
        extract_pdf("locked.pdf", pdf_bytes(["secret text"], password="pass"), ChunkingConfig())


def test_scanned_page_is_detected_without_ocr():
    result = extract_pdf("scan.pdf", pdf_bytes([""]), ChunkingConfig())
    assert result.document.scanned_pages == [1]
    assert result.document.ocr_pages == []
    assert result.document.warnings


def test_ocr_request_without_optional_dependency_fails_clearly():
    if importlib.util.find_spec("paddleocr"):
        pytest.skip("PaddleOCR is installed in this environment.")
    with pytest.raises(RuntimeError, match="PaddleOCR is not installed"):
        extract_pdf("scan.pdf", pdf_bytes([""]), ChunkingConfig(), run_ocr=True)


def test_conditional_ocr_adapter_records_page_and_provider(monkeypatch):
    class FakeOCR:
        def __init__(self, **kwargs):
            self.options = kwargs

        def predict(self, image_path):
            assert __import__("pathlib").Path(image_path).is_file()
            return [types.SimpleNamespace(json={"res": {"rec_texts": ["Recognized scanned page content with PaddleOCR."], "rec_scores": [0.95]}})]

    fake_module = types.ModuleType("paddleocr")
    fake_module.PaddleOCR = FakeOCR
    monkeypatch.setitem(sys.modules, "paddleocr", fake_module)
    result = extract_pdf("scan.pdf", pdf_bytes([""]), ChunkingConfig(), run_ocr=True)
    assert result.document.scanned_pages == [1]
    assert result.document.ocr_pages == [1]
    assert result.document.ocr_provider == "PaddleOCR"
    assert "Recognized scanned page content" in result.pages[0].text
    assert result.pages[0].ocr_confidence == 0.95


def test_semantic_request_without_optional_dependency_fails_clearly(tmp_path):
    if importlib.util.find_spec("sentence_transformers"):
        pytest.skip("Semantic dependencies are installed; avoid triggering a multi-gigabyte model download in this test.")
    from ukf_engine.embeddings import build_embeddings
    with pytest.raises(RuntimeError, match="Semantic mode dependencies are missing"):
        build_embeddings(["content"], ["chunk-id"], tmp_path)


def test_fts5_keyword_search_and_document_filter(tmp_path):
    document = make_extracted_document()
    index = tmp_path / "lexical.db"
    build_fts_index(index, document.chunks, {document.document.document_id: document.document})
    hits = search_fts(index, "river clear", {document.document.document_id: document.document})
    assert hits and hits[0].document_name == "notes.pdf" and hits[0].page_start == 1
    assert search_fts(index, "absentword", {document.document.document_id: document.document}) == []


def test_package_roundtrip_reader_search_and_validation(tmp_path):
    document = make_extracted_document()
    package_id, path, metadata = create_package([document], ProcessingConfig(), tmp_path)
    assert path.suffix == ".ukf" and metadata["validation"]["valid"]
    reader = UKFReader(path)
    assert reader.manifest.package_id == package_id
    assert len(reader.documents) == 1 and len(reader.chunks) == len(document.chunks)
    assert len(reader.pages) == document.document.page_count and "river" in reader.pages[0].content
    assert reader.search("river")
    report = validate_package(path)
    assert report.valid and all(report.checks.values())
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
    assert "knowledge/documents.jsonl" in names and "knowledge/pages.jsonl" in names and "indexes/lexical.db" in names
    assert "knowledge/summaries.jsonl" not in names and "knowledge/relationships.jsonl" not in names


def test_package_tampering_fails_integrity_validation(tmp_path):
    document = make_extracted_document()
    _, original, _ = create_package([document], ProcessingConfig(), tmp_path)
    tampered = tmp_path / "tampered.ukf"
    with zipfile.ZipFile(original) as src, zipfile.ZipFile(tampered, "w", zipfile.ZIP_DEFLATED) as dst:
        for name in src.namelist():
            content = src.read(name)
            if name == "knowledge/chunks.jsonl":
                content += b"{}\n"
            dst.writestr(name, content)
    report = validate_package(tampered)
    assert not report.valid and not report.checks["checksums"]
    with pytest.raises(ValueError, match="Invalid UKF package"):
        UKFReader(tampered)


def test_package_omits_fake_optional_content(tmp_path):
    document = make_extracted_document()
    _, path, _ = create_package([document], ProcessingConfig(), tmp_path)
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["embeddings"] == [] and manifest["vector_index"] is None


def test_empty_extract_cannot_create_successful_package(tmp_path):
    document = extract_pdf("blank.pdf", pdf_bytes([""]), ChunkingConfig())
    with pytest.raises(ValueError, match="No extractable text"):
        create_package([document], ProcessingConfig(), tmp_path)


def test_structural_chunking_records_confident_sections_and_chunk_links():
    doc_id = "structural-doc"
    body_a = " ".join(f"alpha{i}" for i in range(60))
    body_b = " ".join(f"beta{i}" for i in range(60))
    page = PageText(1, "", blocks=[
        LayoutBlock("1 Introduction", font_size=18, bold=True),
        LayoutBlock(body_a, font_size=10),
        LayoutBlock(body_b, font_size=10),
        LayoutBlock("This ordinary sentence fragment is not a heading", font_size=10),
    ])
    sections, chunks, warnings = make_structure(
        doc_id, [page], ChunkingConfig(target_tokens=100, overlap_tokens=10))
    assert any(section.title == "1 Introduction" and section.heading_confidence >= 0.72 for section in sections)
    assert all(chunk.parent_section_id for chunk in chunks)
    assert all(chunk.content_hash == chunk.checksum_sha256 for chunk in chunks)
    assert all(chunk.chunk_index == chunk.position for chunk in chunks)
    assert all(chunk.chunking_strategy == "ukf-structural-v2" for chunk in chunks)
    assert all(chunk.previous_chunk_id == (chunks[i - 1].chunk_id if i else None)
               for i, chunk in enumerate(chunks))
    assert all(chunk.next_chunk_id == (chunks[i + 1].chunk_id if i + 1 < len(chunks) else None)
               for i, chunk in enumerate(chunks))
    assert not any(section.title == "This ordinary sentence fragment is not a heading" for section in sections)


def test_compact_package_roundtrip_and_hybrid_lexical_fallback(tmp_path):
    document = make_extracted_document()
    _, path, metadata = create_package(
        [document], ProcessingConfig(storage_profile="compact"), tmp_path)
    assert metadata["validation"]["valid"]
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["specification_version"] == "0.3.0"
        assert manifest["storage"]["profile"] == "compact"
        assert "knowledge/chunks.jsonl.gz" in names
        assert "knowledge/chunk-content.jsonl.gz" in names
        assert "knowledge/pages.jsonl.gz" in names
    reader = UKFReader(path)
    assert reader.chunks[0].content == document.chunks[0].content
    assert reader.pages[0].content == document.pages[0].text
    hits = reader.hybrid_search("river clear", vector=None, limit=5)
    assert hits and hits[0].retrieval_config["vector_used"] is False
    assert hits[0].lexical_rank == 1


def _make_020_fixture(source: Path, legacy: Path):
    with zipfile.ZipFile(source) as archive:
        payloads = {name: archive.read(name) for name in archive.namelist()
                    if name not in {"manifest.json", "integrity/checksums.sha256"}}
        manifest = json.loads(archive.read("manifest.json"))
    manifest["specification_version"] = "0.2.0-draft"
    for key in ("package_name", "document_count", "page_count", "chunk_count",
                "storage", "extraction", "ocr", "extensions"):
        manifest.pop(key, None)
    manifest["processing"].pop("storage_profile", None)
    for index, document in enumerate(manifest["source_documents"]):
        document.pop("extraction_confidence", None)
        document.pop("extraction_metadata", None)
    for name in ("knowledge/sections.jsonl", "sources/source-metadata.jsonl"):
        payloads.pop(name, None)
    chunks = [json.loads(line) for line in payloads["knowledge/chunks.jsonl"].decode().splitlines() if line]
    for chunk in chunks:
        for key in ("parent_section_id", "heading_path", "chunk_index", "content_hash",
                    "previous_chunk_id", "next_chunk_id", "chunking_strategy", "source_pages"):
            chunk.pop(key, None)
    payloads["knowledge/chunks.jsonl"] = b"".join(
        (json.dumps(row, sort_keys=True) + "\n").encode() for row in chunks)
    pages = [json.loads(line) for line in payloads["knowledge/pages.jsonl"].decode().splitlines() if line]
    for page in pages:
        for key in ("text_source", "ocr_confidence", "warnings"):
            page.pop(key, None)
    payloads["knowledge/pages.jsonl"] = b"".join(
        (json.dumps(row, sort_keys=True) + "\n").encode() for row in pages)
    manifest["file_inventory"] = [
        {"path": name, "size": len(data), "checksum_sha256": hashlib.sha256(data).hexdigest()}
        for name, data in sorted(payloads.items())
    ]
    manifest["integrity"]["inventory_entries"] = len(payloads) + 1
    payloads["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    checksum_data = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(payloads.items())
    ).encode("ascii")
    with zipfile.ZipFile(legacy, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in payloads.items():
            archive.writestr(name, data)
        archive.writestr("integrity/checksums.sha256", checksum_data)


def test_020_package_migration_is_explicit_and_readable(tmp_path):
    document = make_extracted_document()
    _, current, _ = create_package([document], ProcessingConfig(), tmp_path)
    legacy = tmp_path / "legacy-020.ukf"
    migrated = tmp_path / "migrated-030.ukf"
    _make_020_fixture(current, legacy)
    assert validate_package(legacy).valid
    from ukf_engine.migration import migrate_020_to_030
    result = migrate_020_to_030(legacy, migrated)
    assert result["validation"]["valid"]
    reader = UKFReader(migrated)
    assert reader.manifest.specification_version == "0.3.0"
    assert reader.chunks[0].content == document.chunks[0].content
    assert reader.sections and all(section.title is None for section in reader.sections)


def test_local_api_job_generates_downloadable_package_and_search(monkeypatch, tmp_path):
    from ukf_engine import api
    monkeypatch.setattr(api, "DATA_DIR", tmp_path)
    client = TestClient(api.app)
    response = client.post("/api/jobs", files=[("files", ("source.pdf", pdf_bytes(["Local knowledge package test. This is a real text extraction integration test."],), "application/pdf"))])
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    status = client.get(f"/api/jobs/{job_id}").json()
    assert status["status"] == "completed", status
    package_id = status["result"]["package_id"]
    assert status["result"]["validation"]["valid"]
    preview = client.get(f"/api/packages/{package_id}/preview")
    assert preview.status_code == 200 and preview.json()["documents"][0]["filename"] == "source.pdf"
    hits = client.get(f"/api/packages/{package_id}/search", params={"q": "knowledge package"})
    assert hits.status_code == 200 and hits.json()["results"]
    download = client.get(f"/api/packages/{package_id}/download")
    assert download.status_code == 200 and download.content[:2] == b"PK"
    stages = [event["stage"] for event in status["events"]]
    assert "extracting_text" in stages and "chunking_knowledge" in stages and "indexing" in stages
    assert "validating" in stages and "completed" in [event["status"] for event in status["events"]]


def test_local_api_rejects_corrupt_pdf(monkeypatch, tmp_path):
    from ukf_engine import api
    monkeypatch.setattr(api, "DATA_DIR", tmp_path)
    client = TestClient(api.app)
    response = client.post("/api/jobs", files=[("files", ("broken.pdf", b"not pdf data", "application/pdf"))])
    assert response.status_code == 422
    assert not list(tmp_path.glob("*.ukf"))


def test_versioned_developer_api_reads_and_validates_package(monkeypatch, tmp_path):
    from ukf_engine import api
    fixture = __import__("pathlib").Path(__file__).parents[2] / "conformance" / "fixtures" / "ukf-0.3-standard.ukf"
    with zipfile.ZipFile(fixture) as archive:
        package_id = json.loads(archive.read("manifest.json"))["package_id"]
    monkeypatch.setattr(api, "DATA_DIR", tmp_path)
    (tmp_path / f"{package_id}.ukf").write_bytes(fixture.read_bytes())
    client = TestClient(api.app)
    assert client.get(f"/api/v1/packages/{package_id}").json()["valid"] is True
    assert client.get(f"/api/v1/packages/{package_id}/manifest").json()["specification_version"] == "0.3.0"
    documents = client.get(f"/api/v1/packages/{package_id}/documents", params={"limit": 1}).json()
    assert documents["total"] == 1 and documents["items"][0]["document_id"]
    chunks = client.get(f"/api/v1/packages/{package_id}/chunks", params={"limit": 1}).json()
    assert chunks["total"] == 1 and chunks["items"][0]["source_pages"] == [1]
    search = client.post("/api/v1/search/keyword", json={"package_id": package_id,
                               "query": "machine learning", "mode": "keyword", "top_k": 3})
    assert search.status_code == 200 and search.json()["results"]
    validation = client.post("/api/v1/packages/validate", files={
        "package": ("fixture.ukf", fixture.read_bytes(), "application/zip")})
    assert validation.status_code == 200 and validation.json()["valid"] is True


def test_versioned_api_rate_limit(monkeypatch):
    from ukf_engine import api
    client_id = "test-rate-limit-client"
    api._v1_requests.pop(client_id, None)
    client = TestClient(api.app, client=(client_id, 12345))
    last = None
    for _ in range(121):
        last = client.get("/api/v1/packages/not-a-package")
    assert last is not None and last.status_code == 429
    assert last.json()["detail"]["code"] == "rate_limited"
    api._v1_requests.pop(client_id, None)


def test_legacy_api_is_rate_limited_and_ignores_forged_forwarding_headers():
    from ukf_engine import api

    peer = "test-local-socket-peer"
    bucket_id = f"legacy:{peer}"
    api._v1_requests.pop(bucket_id, None)
    client = TestClient(api.app, client=(peer, 12345))
    last = None
    for index in range(121):
        last = client.get("/api/health", headers={"X-Forwarded-For": f"198.51.100.{index % 250 + 1}"})
    assert last is not None and last.status_code == 429
    assert bucket_id in api._v1_requests
    assert "198.51.100." not in " ".join(api._v1_requests.keys())
    api._v1_requests.pop(bucket_id, None)


def test_private_network_preflight_requires_allowlisted_ui_origin():
    from ukf_engine.api import app

    client = TestClient(app)
    headers = {
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Private-Network": "true",
    }
    allowed = client.options("/api/health", headers=headers)
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert allowed.headers.get("access-control-allow-private-network") == "true"

    headers["Origin"] = "https://untrusted.example"
    denied = client.options("/api/health", headers=headers)
    assert denied.status_code == 400
    assert denied.headers.get("access-control-allow-origin") is None


def test_semantic_job_requires_explicit_model_consent():
    from ukf_engine.api import app

    response = TestClient(app).post(
        "/api/jobs",
        data={"mode": "semantic"},
        files=[("files", ("source.pdf", b"not reached", "application/pdf"))],
    )
    assert response.status_code == 422
    assert "Explicit consent" in response.json()["detail"]


@pytest.mark.parametrize("target", ["txt", "md", "html", "docx", "ukf"])
def test_pdf_conversion_adapters_roundtrip_and_validation(tmp_path, target):
    result = convert_document("unicode-source.pdf", pdf_bytes(["Research findings. Café 東京."]),
                              target, tmp_path / target)
    output = __import__("pathlib").Path(result["output_path"])
    assert output.is_file() and output.stat().st_size > 0
    assert result["output_filename"].endswith("." + target)
    if target == "docx":
        from ukf_engine.converter import _docx_text
        assert "Café" in _docx_text(output.read_bytes())[0]
    if target == "ukf":
        assert validate_package(output).valid


@pytest.mark.parametrize("target", ["txt", "md", "html", "json", "pdf"])
def test_ukf_export_adapters_preserve_content_or_records(tmp_path, target):
    package_id, package_path, _ = create_package(
        [make_extracted_document(body="Knowledge retrieval with source pages.")], ProcessingConfig(), tmp_path / "package")
    result = convert_document(package_path.name, package_path.read_bytes(), target, tmp_path / target)
    payload = __import__("pathlib").Path(result["output_path"]).read_bytes()
    assert payload
    if target == "json":
        exported = json.loads(payload)
        assert exported["manifest"]["package_id"] == package_id
        assert exported["chunks"]
    elif target in {"txt", "md", "html"}:
        assert b"Knowledge retrieval" in payload


def test_conversion_registry_rejects_unsupported_and_comparison_reports_actual_differences(tmp_path):
    assert len(supported_conversions()) >= 15
    with pytest.raises(ValueError, match="unavailable"):
        convert_document("note.txt", b"hello", "docx", tmp_path)
    report = compare_files("before.txt", b"Alpha paragraph.\n\nRemoved paragraph.",
                           "after.txt", b"Alpha paragraph.\n\nAdded paragraph.")
    assert report["text"]["changed"] == [{"original": "Removed paragraph.", "converted": "Added paragraph."}]
    assert "visual" in report["warnings"][0]
    matrix = compare_formats(["pdf", "ukf"], "developers")
    assert matrix["matrix"]["ukf"]["references"] == "Native page references"
    assert "compression" in matrix["features"] and "ai_interoperability" in matrix["features"]
    assert "application_compatibility" in matrix["audience_focus"]


def test_html_markdown_sanitization_docx_tables_and_page_separator_option(tmp_path):
    from ukf_engine.converter import _docx_from_text, _docx_text
    html_result = convert_document("source.html", b"<h1>Heading</h1><ul><li>Item</li></ul><script>alert(1)</script>", "md", tmp_path / "html")
    markup = __import__("pathlib").Path(html_result["output_path"]).read_text("utf-8")
    assert "# Heading" in markup and "- Item" in markup and "alert(1)" not in markup
    docx = _docx_from_text("Before table")
    with zipfile.ZipFile(__import__("io").BytesIO(docx)) as source:
        files = {name: source.read(name) for name in source.namelist()}
    import xml.etree.ElementTree as ET
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    ET.register_namespace("w", ns)
    root = ET.fromstring(files["word/document.xml"])
    body = root.find(f"{{{ns}}}body")
    table = ET.SubElement(body, f"{{{ns}}}tbl")
    for row_values in (("Name", "Value"), ("Alpha", "42")):
        row = ET.SubElement(table, f"{{{ns}}}tr")
        for value in row_values:
            cell = ET.SubElement(row, f"{{{ns}}}tc")
            paragraph = ET.SubElement(cell, f"{{{ns}}}p")
            run = ET.SubElement(paragraph, f"{{{ns}}}r")
            ET.SubElement(run, f"{{{ns}}}t").text = value
    files["word/document.xml"] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    package = __import__("io").BytesIO()
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as output:
        for name, payload in files.items(): output.writestr(name, payload)
    extracted, table_count, _ = _docx_text(package.getvalue())
    assert table_count == 1 and "| Name | Value |" in extracted and "| Alpha | 42 |" in extracted
    pages = convert_document("two.pdf", pdf_bytes(["Page one", "Page two"]), "txt", tmp_path / "page-refs",
                             {"include_page_separators": False})
    text = __import__("pathlib").Path(pages["output_path"]).read_text("utf-8")
    assert "[Page" not in text and "Page one" in text and "Page two" in text
    landscape_pdf = convert_document("plain.txt", b"Page layout", "pdf", tmp_path / "landscape",
                                     {"page_size": "Letter", "orientation": "landscape"})
    rendered = __import__("pymupdf").open(landscape_pdf["output_path"])
    assert rendered[0].rect.width > rendered[0].rect.height
    rendered.close()
    with pytest.raises(ValueError, match="page size"):
        convert_document("plain.txt", b"text", "pdf", tmp_path / "bad-size", {"page_size": "A0"})


def test_versioned_conversion_and_actual_comparison_api(monkeypatch, tmp_path):
    from ukf_engine import api
    monkeypatch.setattr(api, "CONVERSION_DIR", tmp_path / "conversion-results")
    api.CONVERSION_DIR.mkdir(parents=True, exist_ok=True)
    client = TestClient(api.app)
    started = client.post("/api/v1/conversions", files={
        "file": ("input.pdf", pdf_bytes(["API conversion content."]), "application/pdf")},
        data={"target_format": "txt"})
    assert started.status_code == 202, started.text
    job_id = started.json()["job_id"]
    status = client.get(f"/api/v1/conversions/{job_id}")
    assert status.status_code == 200 and status.json()["status"] == "completed", status.text
    assert {event["stage"] for event in status.json()["events"]} >= {"validating", "reading_source", "extracting_content", "generating_output", "validating_output"}
    downloaded = client.get(f"/api/v1/conversions/{job_id}/download")
    assert downloaded.status_code == 200 and b"API conversion content" in downloaded.content
    compared = client.post("/api/v1/comparisons/files", files={
        "left_file": ("a.txt", b"same text", "text/plain"),
        "right_file": ("b.txt", b"same text plus", "text/plain")})
    assert compared.status_code == 201, compared.text
    comparison_id = compared.json()["comparison_id"]
    assert client.get(f"/api/v1/comparisons/{comparison_id}/report").json()["files"]
    assert client.get("/api/v1/formats/pdf/conversions").json()["items"]
    supported = client.get("/api/v1/conversions/supported").json()["items"]
    assert all(item["status"] == "supported" and isinstance(item["required_dependencies"], list) and item["max_file_bytes"] for item in supported)
    assert client.post("/api/v1/analytics/events", json={"event": "page_view", "attributes": {}}).status_code == 202
    assert client.post("/api/v1/analytics/events", json={"event": "conversion_complete", "attributes": {"format": "secret-filename"}}).status_code == 202
