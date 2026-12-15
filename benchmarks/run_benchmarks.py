from __future__ import annotations

import json
import re
import statistics
import tempfile
import time
import textwrap
from pathlib import Path

import pymupdf as fitz
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from ukf_engine.chunking import TOKEN_RE, PageText, token_count
from ukf_engine.extract import extract_pdf
from ukf_engine.indexing import build_fts_index, search_fts
from ukf_engine.models import ChunkRecord, ChunkingConfig, ProcessingConfig
from ukf_engine.packaging import create_package
from ukf_engine.reader import UKFReader


SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "PHASE3_COMPARISON_REPORT.md"


def write_pdf(path: Path, draw):
    pdf = canvas.Canvas(str(path), pagesize=letter)
    draw(pdf)
    pdf.save()


def draw_document(title: str, body: str, pages: int = 1):
    def draw(pdf):
        for page_number in range(pages):
            pdf.setFont("Helvetica-Bold", 16)
            pdf.drawString(56, 740, f"{page_number + 1} {title}")
            pdf.setFont("Helvetica", 10)
            text = pdf.beginText(56, 710)
            text.setLeading(14)
            for line in textwrap.wrap(body, width=82):
                text.textLine(line)
            text.textLine(f"Additional page context {page_number + 1}.")
            pdf.drawText(text)
            pdf.showPage()
    return draw


def create_fixtures(directory: Path) -> tuple[list[Path], dict[str, dict]]:
    fixtures = []
    labels = {}
    gold_markers = {"technical": "GOLD_QUANTUM", "large": "GOLD_NEUTRINO", "poor": "GOLD_HELIUM", "tables": "GOLD_COPPER"}
    data = [
        ("technical", "stabilizer measurements lattice surgery",
         "Quantum error correction relies on stabilizer measurements and lattice surgery. "
         "The unique retrieval marker is GOLD_QUANTUM."),
        ("large", "photomultiplier timing background rejection",
         "Neutrino detector calibration tracks photomultiplier timing and background rejection. "
         "The unique retrieval marker is GOLD_NEUTRINO."),
        ("poor", "temperature polymer thickness",
         "Helium membrane permeability changes with temperature and polymer thickness. "
         "The unique retrieval marker is GOLD_HELIUM."),
        ("tables", "watts per meter kelvin",
         "Copper thermal conductivity is measured in watts per meter kelvin. "
         "The unique retrieval marker is GOLD_COPPER."),
    ]
    for name, title, paragraph in data:
        path = directory / (name + ".pdf")
        pages = 12 if name == "large" else 2 if name == "technical" else 1
        write_pdf(path, draw_document(title, paragraph, pages))
        fixtures.append(path)
        labels[name] = {"query": title.replace(" anchor", ""), "marker": gold_markers[name]}

    two_column = directory / "two-column.pdf"
    def draw_columns(pdf):
        pdf.setFont("Helvetica", 10)
        for text, x, y in [
            ("LEFT_TOP_MARKER", 56, 700), ("LEFT_BOTTOM_MARKER", 56, 540),
            ("LEFT_FINAL_MARKER", 56, 380), ("RIGHT_TOP_MARKER", 330, 700),
            ("RIGHT_BOTTOM_MARKER", 330, 540), ("RIGHT_FINAL_MARKER", 330, 380),
        ]:
            pdf.drawString(x, y, text)
        pdf.showPage()
    write_pdf(two_column, draw_columns)
    fixtures.append(two_column)
    labels["layout"] = {"expected_order": [
        "LEFT_TOP_MARKER", "LEFT_BOTTOM_MARKER", "LEFT_FINAL_MARKER",
        "RIGHT_TOP_MARKER", "RIGHT_BOTTOM_MARKER", "RIGHT_FINAL_MARKER"
    ]}

    scan_source = directory / "scan-source.pdf"
    write_pdf(scan_source, draw_document("Scanned page marker", "Scanned page OCR coverage anchor."))
    scan = fitz.open()
    source_pdf = fitz.open(scan_source)
    page = scan.new_page(width=letter[0], height=letter[1])
    pix = source_pdf[0].get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
    page.insert_image(page.rect, stream=pix.tobytes("png"))
    scan_path = directory / "scanned.pdf"
    scan.save(scan_path)
    source_pdf.close()
    scan.close()
    fixtures.append(scan_path)
    labels["scan"] = {"expected_scanned_pages": 1}
    return fixtures, labels


def legacy_chunks(pages: list[PageText], target: int = 500, overlap: int = 60) -> list[str]:
    heading_re = __import__("re").compile(r"^(?:\d+(?:\.\d+)*[.)]?\s+)?[A-Z][^.!?]{0,100}$")
    rows = []
    for page in pages:
        heading = None
        lines = []
        def emit_paragraph():
            nonlocal lines
            paragraph = " ".join(line.strip() for line in lines if line.strip()).strip()
            lines = []
            if paragraph:
                rows.extend((page.page, heading, sentence.strip())
                            for sentence in SENTENCE_RE.split(paragraph) if sentence.strip())
        for line in page.text.splitlines():
            line = line.strip()
            if not line:
                emit_paragraph()
            elif len(line) <= 120 and (heading_re.match(line) or line.endswith(":")):
                emit_paragraph()
                heading = line.rstrip(":")
            else:
                lines.append(line)
        emit_paragraph()
    buckets = []
    current = []
    size = 0
    last_emitted_row = -1
    def emit(items):
        nonlocal last_emitted_row
        if not items or max(item[0] for item in items) <= last_emitted_row:
            return
        buckets.append(items.copy())
        last_emitted_row = max(item[0] for item in items)
    for index, row in enumerate(rows):
        count = len(TOKEN_RE.findall(row[2]))
        if current and size + count > target:
            emit(current)
            tail = []
            tail_size = 0
            for previous in reversed(current):
                amount = len(TOKEN_RE.findall(previous[3]))
                if tail_size + amount > overlap:
                    break
                tail.insert(0, previous)
                tail_size += amount
            current, size = tail, tail_size
        current.append((index, *row))
        size += count
    emit(current)
    output = []
    for bucket in buckets:
        heading_path = list(dict.fromkeys(row[2] for row in bucket if row[2]))
        body = "\n\n".join(row[3] for row in bucket)
        output.append("\n".join(f"# {heading}" for heading in heading_path)
                      + ("\n\n" if heading_path else "") + body)
    return output

def metrics(hits, relevant: set[str], k: int = 5) -> dict:
    ranked = [hit.chunk_id for hit in hits[:k]]
    relevant_ranks = [index + 1 for index, chunk_id in enumerate(ranked) if chunk_id in relevant]
    return {
        "precision_at_5": len(relevant_ranks) / k,
        "recall_at_5": 1.0 if relevant_ranks else 0.0,
        "mrr": 1.0 / min(relevant_ranks) if relevant_ranks else 0.0,
    }


def run():
    with tempfile.TemporaryDirectory(prefix="ukf-phase3-bench-") as work:
        workdir = Path(work)
        paths, labels = create_fixtures(workdir)
        extracted = []
        for path in paths:
            extracted.append(extract_pdf(path.name, path.read_bytes(), ChunkingConfig(), run_ocr=False))

        all_chunks = [chunk for item in extracted for chunk in item.chunks]
        all_documents = {item.document.document_id: item.document for item in extracted}
        baseline_texts = []
        for item in extracted:
            baseline_texts.extend(legacy_chunks(item.pages))
        old_sizes = [token_count(text) for text in baseline_texts]
        new_sizes = [chunk.token_count for chunk in all_chunks]
        duplicates = len(all_chunks) - len({chunk.content_hash for chunk in all_chunks})

        # Compare a real FTS index built from the old chunk segmentation with the
        # new structural chunks. Both use the same FTS5 engine and tokenizer.
        old_records = []
        for doc in extracted:
            for position, content in enumerate(legacy_chunks(doc.pages)):
                digest = __import__("hashlib").sha256(content.encode()).hexdigest()
                old_records.append(ChunkRecord(
                    chunk_id=f"legacy-{doc.document.document_id}-{position}",
                    document_id=doc.document.document_id, content=content,
                    page_start=1, page_end=doc.document.page_count, token_count=token_count(content),
                    position=position, checksum_sha256=digest))
        old_db = workdir / "legacy-lexical.db"
        new_db = workdir / "structural-lexical.db"
        build_fts_index(old_db, old_records, all_documents)
        build_fts_index(new_db, all_chunks, all_documents)
        new_by_name = {item.document.filename.rsplit(".", 1)[0]: item for item in extracted}
        label_to_doc = {
            "technical": "technical", "large": "large", "poor": "poor", "tables": "tables"
        }
        retrieval = {}
        latency = []
        for label, data in labels.items():
            if label == "layout" or label == "scan":
                continue
            doc_id = new_by_name[label_to_doc[label]].document.document_id
            relevant_new = {chunk.chunk_id for chunk in all_chunks
                            if chunk.document_id == doc_id and data["marker"] in chunk.content}
            relevant_old = {record.chunk_id for record in old_records
                            if record.document_id == doc_id and data["marker"] in record.content}
            start = time.perf_counter()
            current_hits = search_fts(new_db, data["query"], all_documents, 5)
            latency.append(time.perf_counter() - start)
            old_hits = search_fts(old_db, data["query"], all_documents, 5)
            retrieval[label] = {
                "old_chunking": metrics(old_hits, relevant_old),
                "structural_chunking": metrics(current_hits, relevant_new),
                "relevant_chunks": len(relevant_new),
            }

        layout_doc = next(item for item in extracted if item.document.filename == "two-column.pdf")
        layout_text = layout_doc.pages[0].text
        order = labels["layout"]["expected_order"]
        positions = [layout_text.find(marker) for marker in order]
        layout_order_ok = all(position >= 0 for position in positions) and positions == sorted(positions)
        scanned = next(item for item in extracted if item.document.filename == "scanned.pdf")
        scan_detection = scanned.document.scanned_pages == [1]

        standard_dir = workdir / "standard"
        compact_dir = workdir / "compact"
        start = time.perf_counter()
        _, standard_path, _ = create_package(extracted, ProcessingConfig(), standard_dir, "Phase 3 benchmark")
        standard_seconds = time.perf_counter() - start
        start = time.perf_counter()
        _, compact_path, _ = create_package(
            extracted, ProcessingConfig(storage_profile="compact"), compact_dir, "Phase 3 benchmark")
        compact_seconds = time.perf_counter() - start
        standard_reader = UKFReader(standard_path)
        compact_reader = UKFReader(compact_path)
        compact_roundtrip = (
            len(standard_reader.chunks) == len(compact_reader.chunks)
            and [item.content_hash for item in standard_reader.chunks]
            == [item.content_hash for item in compact_reader.chunks]
        )
        report = {
            "environment": {"python": __import__("sys").version.split()[0],
                            "platform": __import__("platform").platform()},
            "fixture_pages": sum(item.document.page_count for item in extracted),
            "extraction_coverage": {
                "pages_with_text": sum(bool(page.text.strip()) for item in extracted for page in item.pages),
                "total_pages": sum(item.document.page_count for item in extracted),
                "scanned_page_detected": scan_detection,
                "ocr_run": False,
            },
            "layout": {"two_column_reading_order_correct": layout_order_ok,
                       "expected_markers": order, "positions": positions},
            "headings": {
                "detected_titles": [section.title for item in extracted for section in item.sections
                                    if section.title and not section.uncertain],
                "uncertain_count": sum(section.uncertain for item in extracted for section in item.sections),
            },
            "chunk_size_tokens": {
                "legacy_count": len(old_sizes), "legacy_median": statistics.median(old_sizes) if old_sizes else 0,
                "legacy_max": max(old_sizes, default=0), "structural_count": len(new_sizes),
                "structural_median": statistics.median(new_sizes) if new_sizes else 0,
                "structural_max": max(new_sizes, default=0),
                "structural_over_500": sum(value > 500 for value in new_sizes),
                "duplicate_content_percent": 100.0 * duplicates / max(1, len(all_chunks)),
            },
            "retrieval": retrieval,
            "search_latency_seconds": {
                "lexical_median": statistics.median(latency) if latency else 0,
                "query_count": len(latency),
                "hybrid_vector_benchmark": "not run; no embedding vectors generated",
            },
            "storage": {
                "standard_bytes": standard_path.stat().st_size,
                "compact_bytes": compact_path.stat().st_size,
                "compact_smaller": compact_path.stat().st_size < standard_path.stat().st_size,
                "standard_generation_seconds": standard_seconds,
                "compact_generation_seconds": compact_seconds,
                "compact_roundtrip_preserved_chunks": compact_roundtrip,
            },
        }
        return report


def main():
    report = run()
    (ROOT / "benchmarks" / "latest-results.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    retrieval_rows = []
    for label, values in report["retrieval"].items():
        old = values["old_chunking"]
        new = values["structural_chunking"]
        retrieval_rows.append(
            f"| {label} | {old['precision_at_5']:.2f} / {old['recall_at_5']:.2f} / {old['mrr']:.2f} "
            f"| {new['precision_at_5']:.2f} / {new['recall_at_5']:.2f} / {new['mrr']:.2f} |")
    text = f"""# Phase 3 Technical Comparison Report

Generated from the synthetic benchmark corpus on {report['environment']['platform']} with Python {report['environment']['python']}.

This is a reproducible smoke benchmark, not a representative production corpus. It contains {report['fixture_pages']} generated pages. OCR was not run and no semantic vectors were created, so the hybrid-vector quality comparison is intentionally omitted.

## Chunking and retrieval

| Query set | Legacy chunking P@5 / R@5 / MRR | Structural chunking P@5 / R@5 / MRR |
| --- | --- | --- |
{chr(10).join(retrieval_rows)}

Legacy chunk count/median/max tokens: {report['chunk_size_tokens']['legacy_count']} / {report['chunk_size_tokens']['legacy_median']} / {report['chunk_size_tokens']['legacy_max']}. Structural chunk count/median/max: {report['chunk_size_tokens']['structural_count']} / {report['chunk_size_tokens']['structural_median']} / {report['chunk_size_tokens']['structural_max']}. Structural chunks over 500 tokens: {report['chunk_size_tokens']['structural_over_500']}. Duplicate-content share: {report['chunk_size_tokens']['duplicate_content_percent']:.2f}%.

Median FTS query latency: {report['search_latency_seconds']['lexical_median']:.6f} seconds over {report['search_latency_seconds']['query_count']} labeled queries.

## Extraction and storage

Two-column reading order passed: {report['layout']['two_column_reading_order_correct']}. Scanned page detected: {report['extraction_coverage']['scanned_page_detected']}; OCR run: {report['extraction_coverage']['ocr_run']}. Text coverage: {report['extraction_coverage']['pages_with_text']} / {report['extraction_coverage']['total_pages']} pages.

Standard archive size: {report['storage']['standard_bytes']} bytes. Compact archive size: {report['storage']['compact_bytes']} bytes. Compact profile smaller: {report['storage']['compact_smaller']}. Chunk round trip preserved: {report['storage']['compact_roundtrip_preserved_chunks']}. Generation time, standard/compact: {report['storage']['standard_generation_seconds']:.3f} / {report['storage']['compact_generation_seconds']:.3f} seconds.

## Limits

The fixtures are generated and labeled by construction. Scores measure only these synthetic queries. The benchmark does not establish performance on real multi-column PDFs, OCR quality, tables/figures, calibrated heading precision, or semantic retrieval. Use the harness with a representative, permission-cleared corpus and relevance labels before making general quality claims. Raw measurements are in benchmarks/latest-results.json.
"""
    OUTPUT.write_text(text, encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
