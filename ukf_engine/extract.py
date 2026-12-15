from __future__ import annotations

import hashlib
import importlib.metadata
import re
import tempfile
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import PurePath

from .chunking import LayoutBlock, PageText, make_structure
from .models import ChunkingConfig, DocumentRecord


MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PAGES = 2000


@dataclass
class ExtractedDocument:
    document: DocumentRecord
    pages: list[PageText]
    chunks: list
    sections: list


def validate_pdf(filename: str, data: bytes) -> None:
    if not filename.lower().endswith(".pdf"):
        raise ValueError("Only .pdf files are accepted.")
    if len(data) == 0:
        raise ValueError("The selected file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("The file exceeds the 10 MB per-file limit.")
    if b"%PDF-" not in data[:1024]:
        raise ValueError("The file does not have a valid PDF header.")


def _ordered_blocks(page):
    raw = page.get_text("dict", sort=False).get("blocks", [])
    blocks = []
    for item in raw:
        if item.get("type") != 0:
            continue
        lines = []
        sizes = []
        bold = False
        for line in item.get("lines", []):
            text_parts = []
            for span in line.get("spans", []):
                value = span.get("text", "")
                if value:
                    text_parts.append(value)
                    sizes.append(float(span.get("size", 0)))
                    bold = bold or bool(int(span.get("flags", 0)) & 16)
            if text_parts:
                lines.append("".join(text_parts))
        text = "\n".join(lines).strip()
        if not text:
            continue
        bbox = item.get("bbox", (0, 0, 0, 0))
        blocks.append(LayoutBlock(text=text, font_size=max(sizes, default=0.0),
                                  bold=bold, x0=float(bbox[0]), y0=float(bbox[1]),
                                  x1=float(bbox[2]), y1=float(bbox[3])))
    width = float(page.rect.width)
    left = [b for b in blocks if b.x1 <= width * 0.55]
    right = [b for b in blocks if b.x0 >= width * 0.45]
    wide = [b for b in blocks if b.x0 <= width * 0.12 and b.x1 >= width * 0.88]
    is_two_column = len(blocks) >= 4 and len(left) >= 2 and len(right) >= 2
    if is_two_column:
        # A full-width block divides the page into vertical bands. Within each band,
        # read the left column top-to-bottom and then the right column.
        ordered = []
        consumed = set()
        for separator in sorted(wide, key=lambda b: b.y0):
            band = [b for b in blocks if id(b) not in consumed and b is not separator
                    and b.y0 < separator.y0]
            ordered.extend(sorted([b for b in band if b.x0 < width * 0.5], key=lambda b: b.y0))
            ordered.extend(sorted([b for b in band if b.x0 >= width * 0.5], key=lambda b: b.y0))
            consumed.update(id(b) for b in band)
            ordered.append(separator)
            consumed.add(id(separator))
        remaining = [b for b in blocks if id(b) not in consumed]
        ordered.extend(sorted([b for b in remaining if b.x0 < width * 0.5], key=lambda b: b.y0))
        ordered.extend(sorted([b for b in remaining if b.x0 >= width * 0.5], key=lambda b: b.y0))
        return ordered, True
    return sorted(blocks, key=lambda b: (round(b.y0, 1), b.x0)), False


def _image_coverage(page) -> float:
    area = max(float(page.rect.width) * float(page.rect.height), 1.0)
    boxes = []
    try:
        boxes = [info.get("bbox") for info in page.get_image_info(xrefs=True) if info.get("bbox")]
    except Exception:
        return 0.0
    covered = 0.0
    for box in boxes:
        x0, y0, x1, y1 = box
        covered += max(0.0, x1 - x0) * max(0.0, y1 - y0)
    return min(covered / area, 1.0)


def _merge_ocr(native: str, ocr_text: str) -> str:
    existing = {" ".join(line.split()).casefold() for line in native.splitlines() if line.strip()}
    extra = [line.strip() for line in ocr_text.splitlines()
             if line.strip() and " ".join(line.split()).casefold() not in existing]
    return "\n".join(part for part in (native.strip(), "\n".join(extra)) if part)


def extract_pdf(filename: str, data: bytes, chunking: ChunkingConfig, run_ocr: bool = False,
                on_stage=None) -> ExtractedDocument:
    validate_pdf(filename, data)
    try:
        import pymupdf as fitz
    except ImportError as exc:
        raise RuntimeError("PyMuPDF is not installed. Install the engine requirements first.") from exc
    try:
        pdf = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ValueError("The PDF is malformed or cannot be opened.") from exc
    with pdf:
        if pdf.is_encrypted:
            raise ValueError("Password-protected PDFs are not supported. Remove the password locally and retry.")
        if pdf.page_count < 1:
            raise ValueError("The PDF contains no pages.")
        if pdf.page_count > MAX_PAGES:
            raise ValueError(f"The PDF exceeds the {MAX_PAGES}-page safety limit.")
        outline_by_page = {}
        for item in pdf.get_toc():
            if len(item) >= 3 and item[2] > 0:
                outline_by_page.setdefault(int(item[2]), set()).add(" ".join(str(item[1]).split()).casefold())
        page_text: list[PageText] = []
        scanned: list[int] = []
        image_heavy: list[int] = []
        warnings: list[str] = []
        ocr_pages: list[int] = []
        ocr_provider = None
        ocr_version = None
        if on_stage:
            on_stage("extracting_text")
        for number, page in enumerate(pdf, start=1):
            ordered, columns = _ordered_blocks(page)
            plain = page.get_text("text", sort=True)
            text = "\n".join(block.text for block in ordered) if ordered else plain
            text = re.sub(r"\n{3,}", "\n\n", text).strip()
            text_chars = len(re.sub(r"\s", "", text))
            coverage = _image_coverage(page)
            if text_chars < 30:
                scanned.append(number)
            if coverage >= 0.35:
                image_heavy.append(number)
            if columns:
                warnings.append(f"Page {number}: two-column reading order was applied heuristically.")
            page_warnings = []
            if columns:
                page_warnings.append("Two-column reading order was applied heuristically.")
            if text_chars < 30 or coverage >= 0.35:
                page_warnings.append("Page has low native text or substantial image coverage.")
            for block in ordered:
                normalized = " ".join(block.text.split()).casefold()
                block.outline = normalized in outline_by_page.get(number, set())
            page_text.append(PageText(page=number, text=text, blocks=ordered, warnings=page_warnings))
        margin_occurrences = Counter()
        for item in page_text:
            page = pdf[item.page - 1]
            height = float(page.rect.height)
            for block in item.blocks:
                key = " ".join(block.text.split()).casefold()
                if len(key) <= 120 and (block.y0 <= height * 0.07 or block.y1 >= height * 0.93):
                    margin_occurrences[key] += 1
        repeated_margin = {key for key, count in margin_occurrences.items() if count >= 2}
        for item in page_text:
            page = pdf[item.page - 1]
            height = float(page.rect.height)
            for block in item.blocks:
                key = " ".join(block.text.split()).casefold()
                block.excluded_from_chunking = (key in repeated_margin
                                                and (block.y0 <= height * 0.07 or block.y1 >= height * 0.93))
            if any(block.excluded_from_chunking for block in item.blocks):
                item.warnings.append("Repeated header or footer omitted from knowledge chunks.")
        needs_ocr = sorted(set(scanned) | set(image_heavy))
        if needs_ocr and run_ocr:
            if on_stage:
                on_stage("ocr")
            ocr_result = _ocr_pages(pdf, needs_ocr)
            ocr_pages = sorted(ocr_result)
            ocr_provider = "PaddleOCR"
            try:
                ocr_version = importlib.metadata.version("paddleocr")
            except importlib.metadata.PackageNotFoundError:
                ocr_version = "unavailable"
            for item in page_text:
                if item.page not in ocr_result:
                    continue
                recognized, confidence = ocr_result[item.page]
                if recognized.strip():
                    item.text = _merge_ocr(item.text, recognized)
                    item.text_source = "mixed" if len(re.sub(r"\s", "", item.text)) > len(re.sub(r"\s", "", recognized)) else "ocr"
                    item.ocr_confidence = confidence
                    if confidence is not None and confidence < 0.5:
                        message = f"OCR confidence was low on page {item.page}."
                        item.warnings.append(message)
                        warnings.append(message)
                else:
                    message = f"OCR produced no text on page {item.page}."
                    item.warnings.append(message)
                    warnings.append(message)
        elif needs_ocr:
            warnings.append(f"{len(needs_ocr)} scanned or image-heavy page(s) were detected; OCR was not run.")
        if image_heavy:
            warnings.append(f"{len(image_heavy)} image-heavy page(s) were detected.")
        if on_stage:
            on_stage("normalizing_text")
            on_stage("chunking_knowledge")
        checksum = hashlib.sha256(data).hexdigest()
        document_id = str(uuid.uuid4())
        info = pdf.metadata or {}
        raw_title = (info.get("title") or "").strip()
        title = raw_title or PurePath(filename).stem
        extraction_confidence = None
        doc = DocumentRecord(
            document_id=document_id, filename=PurePath(filename).name,
            checksum_sha256=checksum, file_size=len(data), page_count=pdf.page_count,
            extraction_method="PyMuPDF block/layout extraction" + (" + PaddleOCR" if ocr_provider else ""),
            processing_date=datetime.now(timezone.utc), title=title, language="und",
            scanned_pages=scanned, ocr_pages=ocr_pages, ocr_provider=ocr_provider,
            ocr_version=ocr_version, warnings=warnings,
            extraction_confidence=extraction_confidence,
            extraction_metadata={"engine": "PyMuPDF", "reading_order": "block-layout-heuristic-v1",
                                 "outline_pages": sorted(outline_by_page),
                                 "image_heavy_pages": image_heavy})
    for item in page_text:
        item.text = re.sub(r"[ \t]+\n", "\n", item.text).strip()
    sections, chunks, section_warnings = make_structure(doc.document_id, page_text, chunking)
    doc.warnings.extend(section_warnings)
    return ExtractedDocument(document=doc, pages=page_text, chunks=chunks, sections=sections)


def _ocr_pages(pdf, page_numbers: list[int]) -> dict[int, tuple[str, float | None]]:
    try:
        from paddleocr import PaddleOCR
    except ImportError as exc:
        raise RuntimeError("OCR was requested but PaddleOCR is not installed. Install with: pip install -e '.[ocr]'") from exc
    try:
        engine = PaddleOCR(use_doc_orientation_classify=False, use_doc_unwarping=False,
                           use_textline_orientation=False, engine="paddle")
    except TypeError:
        try:
            engine = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
        except TypeError:
            engine = PaddleOCR(lang="en")
    output: dict[int, tuple[str, float | None]] = {}
    for number in page_numbers:
        page = pdf[number - 1]
        pix = page.get_pixmap(matrix=__import__("pymupdf").Matrix(2, 2), alpha=False)
        import numpy as np
        image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        if hasattr(engine, "predict"):
            with tempfile.TemporaryDirectory(prefix="ukf-ocr-") as directory:
                image_path = __import__("pathlib").Path(directory) / "page.png"
                image_path.write_bytes(pix.tobytes("png"))
                result = engine.predict(str(image_path))
        else:
            try:
                result = engine.ocr(image, cls=True)
            except TypeError:
                result = engine.ocr(image)
        lines: list[str] = []
        confidences: list[float] = []
        for group in result or []:
            if hasattr(group, "json"):
                group = group.json
            if isinstance(group, dict):
                payload = group.get("res", group)
                recognized = payload.get("rec_texts", [])
                scores = payload.get("rec_scores", [])
                lines.extend(str(value) for value in recognized if value)
                confidences.extend(float(score) for score in scores if score is not None)
                continue
            for item in group or []:
                if item and len(item) > 1 and isinstance(item[1], (list, tuple)):
                    lines.append(str(item[1][0]))
                    if len(item[1]) > 1:
                        try:
                            confidences.append(float(item[1][1]))
                        except (TypeError, ValueError):
                            pass
        confidence = sum(confidences) / len(confidences) if confidences else None
        output[number] = ("\n".join(lines), confidence)
    return output