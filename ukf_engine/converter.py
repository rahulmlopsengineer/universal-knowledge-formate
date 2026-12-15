"""Honest local document conversion adapters and format registry."""

from __future__ import annotations

import difflib
import html
import io
import json
import re
import tempfile
import zipfile
from dataclasses import dataclass
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable
from xml.etree import ElementTree as ET

import pymupdf
from reportlab.lib.pagesizes import A4, LETTER, landscape
from reportlab.pdfgen import canvas

from .extract import MAX_FILE_BYTES, MAX_PAGES, extract_pdf, validate_pdf
from .models import ChunkingConfig, ProcessingConfig
from .packaging import create_package, validate_package
from .reader import UKFReader

MAX_CONVERSION_BYTES = 20 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 256
MAX_ARCHIVE_EXPANDED = 128 * 1024 * 1024


class ConversionCancelled(Exception):
    """Raised when a conversion is cancelled at a processing-stage boundary."""


@dataclass(frozen=True)
class Adapter:
    source: str
    target: str
    label: str
    limitations: tuple[str, ...]
    required_dependencies: tuple[str, ...] = ()
    resource_requirements: str = "CPU and memory use depend on file size and complexity."


def _registry() -> dict[tuple[str, str], Adapter]:
    rows = [
        ("pdf", "txt", "Extract readable text", ("Complex reading order may differ; images and visual layout are not represented.",)),
        ("pdf", "md", "Extract Markdown", ("Only obvious heading lines are inferred; lists, code, page layout and images are not reconstructed.",)),
        ("pdf", "html", "Extract semantic HTML", ("Only extracted text and detected headings are emitted; original images/layout are omitted.",)),
        ("pdf", "docx", "Create editable DOCX", ("Text and basic heading/paragraph structure are reconstructed; original layout, tables and images may change or be omitted.",)),
        ("pdf", "png", "Render pages as PNG", ("Each page is rasterized; text is not editable. Output is a ZIP of page images.",)),
        ("pdf", "jpg", "Render pages as JPEG", ("Each page is rasterized; text is not editable. Output is a ZIP of page images.",)),
        ("pdf", "ukf", "Create a UKF package", ("UKF stores extracted text and source references, not the original PDF page design.",)),
        ("ukf", "txt", "Export plain text", ("Chunk order and source page labels are retained; original PDF layout is not reconstructed.",)),
        ("ukf", "md", "Export Markdown", ("Package content is reconstructed from stored sections/chunks; original formatting may be unavailable.",)),
        ("ukf", "html", "Export semantic HTML", ("Package content is reconstructed; original PDF layout and embedded assets are unavailable.",)),
        ("ukf", "json", "Export package records", ("Binary indexes are represented by metadata; archive bytes are not embedded in JSON.",)),
        ("ukf", "pdf", "Create readable PDF", ("This is a reconstructed text PDF, not a visual reproduction of source PDFs.",)),
        ("docx", "txt", "Extract DOCX text", ("Paragraph text is preserved; page layout, styles and embedded images are omitted.",)),
        ("docx", "md", "Extract DOCX Markdown", ("Headings and paragraphs are reconstructed; complex formatting and embedded images are omitted.",)),
        ("docx", "pdf", "Create readable PDF", ("Text and basic headings are reconstructed; original DOCX pagination and visual fidelity are not preserved.",)),
        ("txt", "pdf", "Create readable PDF", ("Plain text is paginated; styling and source layout are not available.",)),
        ("md", "html", "Render Markdown as HTML", ("Raw HTML is escaped; images and external resources are not loaded.",)),
        ("html", "md", "Extract Markdown", ("Scripts/styles are discarded; tables and layout are simplified, and link targets or images are not preserved.",)),
    ]
    adapters = {}
    for source, target, label, limitations in rows:
        dependencies = set()
        if source == "pdf": dependencies.add("PyMuPDF")
        if target == "pdf": dependencies.add("ReportLab")
        if source == "ukf": dependencies.add("UKF package reader")
        resources = "PDF input is capped at 10 MiB; processing uses CPU and memory proportional to page count."
        if target in {"png", "jpg"}: resources += " Raster output is capped at 120 million planned pixels."
        adapters[(source, target)] = Adapter(source, target, label, limitations, tuple(sorted(dependencies)), resources)
    return adapters


CONVERSIONS = _registry()
FORMATS = {
    "pdf": {"name": "PDF", "purpose": "Fixed-layout sharing and printing.", "readable": "Yes", "editable": "Limited", "layout": "Strong", "references": "Possible", "indexing": "External", "semantic": "External", "offline": "Yes", "machine_readable": "With extraction", "portability": "Broad", "limitations": ["Text extraction can be uncertain for scans and complex layouts."]},
    "docx": {"name": "DOCX", "purpose": "Editable word-processing documents.", "readable": "Yes", "editable": "Yes", "layout": "Strong, application-dependent", "references": "Possible", "indexing": "External", "semantic": "External", "offline": "Yes", "machine_readable": "Structured XML", "portability": "Broad with office software", "limitations": ["Rendering varies between applications."]},
    "md": {"name": "Markdown", "purpose": "Plain-text authoring with lightweight structure.", "readable": "Yes", "editable": "Yes", "layout": "Limited", "references": "Possible", "indexing": "Text tools", "semantic": "External", "offline": "Yes", "machine_readable": "Yes", "portability": "Broad", "limitations": ["No universal representation of page layout or rich media."]},
    "txt": {"name": "TXT", "purpose": "Plain text with minimal formatting assumptions.", "readable": "Yes", "editable": "Yes", "layout": "None", "references": "Possible", "indexing": "Text tools", "semantic": "External", "offline": "Yes", "machine_readable": "Yes", "portability": "Very broad", "limitations": ["Headings, tables and rich formatting have no standard encoding."]},
    "html": {"name": "HTML", "purpose": "Structured content for browsers and web applications.", "readable": "Yes", "editable": "Yes", "layout": "CSS-dependent", "references": "Possible", "indexing": "Web/search tools", "semantic": "External", "offline": "Yes, when saved", "machine_readable": "DOM structure", "portability": "Broad with browser", "limitations": ["Rendering and external resources can vary."]},
    "json": {"name": "JSON", "purpose": "Machine-readable data interchange.", "readable": "Partially", "editable": "Structured data", "layout": "None", "references": "Possible", "indexing": "External", "semantic": "External", "offline": "Yes", "machine_readable": "Yes", "portability": "Broad", "limitations": ["JSON alone does not define document or retrieval semantics."]},
    "ukf": {"name": "UKF", "purpose": "Portable extracted knowledge with document/page provenance and optional indexes.", "readable": "Partially", "editable": "Structured records", "layout": "Not its purpose", "references": "Native page references", "indexing": "Optional FTS5", "semantic": "Optional vector index", "offline": "Yes", "machine_readable": "Structured package", "portability": "Reader-dependent", "limitations": ["It is not a visual document format and compatibility depends on reader support."]},
}

_FORMAT_COMPARISON_DETAILS = {
    "pdf": ("Producer-defined streams; varies", "Standard metadata dictionaries", "Fixed pages and drawing objects", "No standard chunk model", "Via extractors and compatible tools", "Broad across PDF-capable apps"),
    "docx": ("ZIP package with XML and media", "Office core properties and custom metadata", "Paragraphs, styles, tables and media", "No standard retrieval chunks", "Via document parsers and compatible tools", "Broad across office suites; rendering varies"),
    "md": ("Plain text; optional external compression", "Usually filename or front matter", "Headings, lists and code fences by convention", "No standard chunk model", "Via text-based tools", "Broad; syntax extensions vary"),
    "txt": ("Plain text; optional external compression", "Usually filename or external metadata", "Lines and text only", "No standard chunk model", "Via text-based tools", "Very broad"),
    "html": ("Text plus linked or embedded resources", "Document metadata elements", "DOM elements and attributes", "No standard retrieval chunks", "Via HTML-aware tools", "Broad across browsers; rendering varies"),
    "json": ("Text; optional external compression", "Application-defined fields", "Nested objects and arrays", "Application-defined", "Via JSON-aware tools", "Broad where schema is known"),
    "ukf": ("ZIP archive; storage profile dependent", "Manifest and provenance records", "Documents, sections, chunks and page references", "Native chunk records", "Via compatible UKF readers and optional indexes", "Reader-dependent; versioned package specification"),
}
for _format_id, _details in _FORMAT_COMPARISON_DETAILS.items():
    FORMATS[_format_id].update(dict(zip(("compression", "metadata_support", "structure", "structured_chunks", "ai_interoperability", "application_compatibility"), _details)))


@contextmanager
def _temporary_ukf(data: bytes):
    with tempfile.TemporaryDirectory(prefix="ukf-convert-") as directory:
        path = Path(directory) / "source.ukf"
        path.write_bytes(data)
        report = validate_package(path)
        if not report.valid:
            raise ValueError("UKF package validation failed: " + "; ".join(issue.message for issue in report.errors))
        yield path


def supported_conversions() -> list[dict]:
    items = []
    for row in CONVERSIONS.values():
        items.append({"source": row.source, "target": row.target, "label": row.label,
                      "limitations": list(row.limitations), "status": "supported",
                      "required_dependencies": list(row.required_dependencies),
                      "resource_requirements": row.resource_requirements,
                      "max_file_bytes": MAX_FILE_BYTES if row.source == "pdf" else MAX_CONVERSION_BYTES})
    return items


def _pdf_pages(data: bytes, filename: str, *, markdown: bool = False) -> tuple[list[str], int]:
    validate_pdf(filename if filename.lower().endswith(".pdf") else filename + ".pdf", data)
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        if doc.needs_pass:
            raise ValueError("Password-protected PDFs are not supported.")
        if not 1 <= len(doc) <= MAX_PAGES:
            raise ValueError(f"PDF page count must be between 1 and {MAX_PAGES}.")
        pages = [page.get_text("text", sort=True).strip() for page in doc]
        return pages, len(doc)
    finally:
        doc.close()


def _markdown_pages(pages: list[str]) -> str:
    rendered = []
    for number, text in enumerate(pages, 1):
        if not text:
            rendered.append(f"<!-- Page {number}: no extractable text -->")
            continue
        lines = text.splitlines()
        # Keep existing line breaks and recognize only obvious short title lines.
        output = []
        for line in lines:
            clean = line.strip()
            if clean and len(clean) < 100 and (clean.isupper() or re.match(r"^\d+(?:\.\d+)*\s+\S", clean)):
                output.append("## " + clean)
            else:
                output.append(clean)
        rendered.append(f"<!-- Page {number} -->\n\n" + "\n".join(output))
    return "\n\n---\n\n".join(rendered).strip() + "\n"


def _text_html(text: str, title: str = "Converted document") -> str:
    blocks = []
    for line in text.splitlines():
        line = line.rstrip()
        if not line:
            continue
        if line.startswith("### "):
            blocks.append(f"<h3>{html.escape(line[4:])}</h3>")
        elif line.startswith("## "):
            blocks.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("# "):
            blocks.append(f"<h1>{html.escape(line[2:])}</h1>")
        else:
            blocks.append(f"<p>{html.escape(line)}</p>")
    return "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>" + html.escape(title) + "</title></head><body>" + "\n".join(blocks) + "</body></html>\n"


def _docx_from_text(text: str) -> bytes:
    namespace = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    ET.register_namespace("w", namespace)
    document = ET.Element(f"{{{namespace}}}document")
    body = ET.SubElement(document, f"{{{namespace}}}body")
    for line in text.splitlines() or [""]:
        paragraph = ET.SubElement(body, f"{{{namespace}}}p")
        style = "Heading1" if line.startswith("# ") else "Heading2" if line.startswith("## ") else None
        if style:
            ppr = ET.SubElement(paragraph, f"{{{namespace}}}pPr")
            ET.SubElement(ppr, f"{{{namespace}}}pStyle", {f"{{{namespace}}}val": style})
            line = line.lstrip("# ")
        run = ET.SubElement(paragraph, f"{{{namespace}}}r")
        node = ET.SubElement(run, f"{{{namespace}}}t")
        node.text = line
    ET.SubElement(body, f"{{{namespace}}}sectPr")
    content_types = b'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
    relationships = b'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", relationships)
        archive.writestr("word/document.xml", ET.tostring(document, encoding="utf-8", xml_declaration=True))
    return output.getvalue()


def _docx_text(data: bytes) -> tuple[str, int, int]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ARCHIVE_ENTRIES or sum(item.file_size for item in infos) > MAX_ARCHIVE_EXPANDED:
                raise ValueError("DOCX archive exceeds processing limits.")
            names = [item.filename for item in infos]
            if len(names) != len(set(names)) or any(".." in Path(name).parts or "\\" in name for name in names):
                raise ValueError("DOCX archive contains duplicate or unsafe paths.")
            if "word/document.xml" not in names:
                raise ValueError("The DOCX file does not contain word/document.xml.")
            root = ET.fromstring(archive.read("word/document.xml"))
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            paras = []
            headings = []
            table_count = len(root.findall(".//w:tbl", ns))
            body = root.find("./w:body", ns)
            for child in list(body) if body is not None else []:
                if child.tag == f"{{{ns['w']}}}p":
                    text = "".join(item.text or "" for item in child.findall(".//w:t", ns)).strip()
                    if not text:
                        continue
                    style = child.find("./w:pPr/w:pStyle", ns)
                    if style is not None and style.attrib.get(f"{{{ns['w']}}}val", "").lower().startswith("heading"):
                        headings.append(text)
                        level = re.search(r"\d+", style.attrib.get(f"{{{ns['w']}}}val", ""))
                        text = "#" * min(int(level.group()) if level else 1, 6) + " " + text
                    paras.append(text)
                elif child.tag == f"{{{ns['w']}}}tbl":
                    rows = []
                    for row in child.findall("./w:tr", ns):
                        cells = [" ".join("".join(node.text or "" for node in p.findall(".//w:t", ns)) for p in cell.findall("./w:p", ns)).strip()
                                 for cell in row.findall("./w:tc", ns)]
                        cells = [cell.replace("|", "\\|") for cell in cells]
                        if cells:
                            rows.append(cells)
                    if rows:
                        width = max(map(len, rows))
                        rows = [row + [""] * (width - len(row)) for row in rows]
                        paras.append("\n".join(["| " + " | ".join(row) + " |" for row in rows[:1]] +
                                                  ["| " + " | ".join(["---"] * width) + " |"] +
                                                  ["| " + " | ".join(row) + " |" for row in rows[1:]]))
            return "\n\n".join(paras), table_count, len(headings)
    except (zipfile.BadZipFile, ET.ParseError, KeyError) as exc:
        raise ValueError(f"Invalid DOCX file: {exc}") from exc


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.tables = 0
        self.images = 0
        self.headings = 0
        self.skip = 0
        self._heading: list[str] | None = None
        self.heading_texts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"head", "script", "style", "noscript"}:
            self.skip += 1
        if tag == "table": self.tables += 1
        if tag == "img": self.images += 1
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.headings += 1
            self._heading = []
        if tag in {"p", "div", "section", "article", "li", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"head", "script", "style", "noscript"} and self.skip:
            self.skip -= 1
        if tag in {"p", "div", "section", "article", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n")
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and self._heading is not None:
            self.heading_texts.append(" ".join(self._heading).strip())
            self._heading = None

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.parts.append(data.strip())
            if self._heading is not None:
                self._heading.append(data.strip())


def _html_text(value: str) -> tuple[str, dict]:
    parser = _HTMLText()
    parser.feed(value)
    text = re.sub(r"\n[ \t]*\n+", "\n\n", " ".join(parser.parts)).strip()
    text = re.sub(r" +", " ", text)
    return text, {"tables": parser.tables, "images": parser.images, "headings": parser.headings,
                  "heading_texts": parser.heading_texts}


class _HTMLMarkdown(HTMLParser):
    """Convert a conservative HTML subset to Markdown while dropping active content."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.ordered: list[bool] = []
        self.list_counts: list[int] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"head", "script", "style", "noscript", "svg", "iframe"}:
            self.skip += 1
        elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag in {"p", "div", "section", "article", "br"}:
            self.parts.append("\n\n")
        elif tag in {"ul", "ol"}:
            self.ordered.append(tag == "ol"); self.list_counts.append(0)
        elif tag == "li":
            if self.list_counts:
                self.list_counts[-1] += 1
                prefix = f"{self.list_counts[-1]}. " if self.ordered[-1] else "- "
                self.parts.append("\n" + prefix)
        elif tag in {"strong", "b"}:
            self.parts.append("**")
        elif tag in {"em", "i"}:
            self.parts.append("*")

    def handle_endtag(self, tag):
        if tag in {"head", "script", "style", "noscript", "svg", "iframe"} and self.skip:
            self.skip -= 1
        elif tag in {"ul", "ol"} and self.ordered:
            self.ordered.pop(); self.list_counts.pop()
        elif tag in {"strong", "b"}:
            self.parts.append("**")
        elif tag in {"em", "i"}:
            self.parts.append("*")
        elif tag in {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(re.sub(r"([\\`*_{}\[\]()#+.!|>])", lambda match: "\\" + match.group(1), data))


def _html_to_markdown(value: str) -> str:
    parser = _HTMLMarkdown()
    parser.feed(value)
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", "".join(parser.parts))).strip() + "\n"


def _markdown_to_html(markdown: str) -> str:
    # Small safe subset: headings, paragraphs, lists. Raw HTML is never passed through.
    output = []
    paragraph: list[str] = []
    in_list = False
    def flush():
        nonlocal paragraph
        if paragraph:
            output.append("<p>" + " ".join(html.escape(line) for line in paragraph) + "</p>")
            paragraph = []
    for line in markdown.splitlines():
        line = line.rstrip()
        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        bullet = re.match(r"^\s*[-*+]\s+(.+)$", line)
        if heading:
            flush()
            if in_list: output.append("</ul>"); in_list = False
            level = len(heading.group(1))
            output.append(f"<h{level}>{html.escape(heading.group(2))}</h{level}>")
        elif bullet:
            flush()
            if not in_list: output.append("<ul>"); in_list = True
            output.append("<li>" + html.escape(bullet.group(1)) + "</li>")
        elif not line.strip():
            flush()
            if in_list: output.append("</ul>"); in_list = False
        else:
            if in_list: output.append("</ul>"); in_list = False
            paragraph.append(line)
    flush()
    if in_list: output.append("</ul>")
    return "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>Converted Markdown</title></head><body>" + "\n".join(output) + "</body></html>\n"


def _pdf_from_text(text: str, title: str = "UKF reconstructed export", *,
                   page_size: str = "A4", orientation: str = "portrait",
                   landscape_mode: bool | None = None) -> bytes:
    output = io.BytesIO()
    sizes = {"A4": A4, "Letter": LETTER}
    if page_size not in sizes or orientation not in {"portrait", "landscape"}:
        raise ValueError("PDF export page size must be A4 or Letter, with portrait or landscape orientation.")
    if landscape_mode is not None:
        orientation = "landscape" if landscape_mode else "portrait"
    dimensions = sizes[page_size]
    dimensions = landscape(dimensions) if orientation == "landscape" else dimensions
    pdf = canvas.Canvas(output, pagesize=dimensions, pageCompression=1)
    pdf.setTitle(title[:200])
    width, height = dimensions
    left, top, bottom = 48, height - 50, 48
    y = top
    pdf.setFont("Helvetica", 10)
    for raw in text.splitlines() or [""]:
        line = raw.encode("latin-1", "replace").decode("latin-1")
        wrapped = [line[i:i + 105] for i in range(0, len(line), 105)] or [""]
        for item in wrapped:
            if y < bottom:
                pdf.showPage(); y = top; pdf.setFont("Helvetica", 10)
            pdf.drawString(left, y, item[:150]); y -= 14
    pdf.save()
    return output.getvalue()


def _extract_source(filename: str, data: bytes, source: str) -> tuple[str, dict]:
    if source == "pdf":
        pages, count = _pdf_pages(data, filename)
        if not any(page.strip() for page in pages):
            raise ValueError("No extractable PDF text was found. Use OCR or another source format before exporting text.")
        doc = pymupdf.open(stream=data, filetype="pdf")
        try:
            image_refs = sum(len(page.get_images(full=True)) for page in doc)
            metadata = {key: (doc.metadata or {}).get(key) for key in ("title", "author", "subject", "keywords", "creationDate", "modDate") if (doc.metadata or {}).get(key)}
        finally:
            doc.close()
        return "\n\n".join(f"[Page {i}]\n{page}" for i, page in enumerate(pages, 1)), {"page_count": count, "tables": None, "images": image_refs, "headings": 0, "extraction_method": "pymupdf-text", "metadata": metadata, "warnings": ["PDF table counts and heading hierarchy are not inferred by this adapter; image count is a count of page image references."]}
    if source == "docx":
        text, tables, headings = _docx_text(data)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            image_count = sum(1 for name in archive.namelist() if name.startswith("word/media/"))
        return text, {"page_count": None, "tables": tables, "images": image_count, "headings": headings,
                      "heading_texts": re.findall(r"(?m)^#{1,6} (.+)$", text), "extraction_method": "docx-xml",
                      "warnings": ["DOCX page count is unavailable; image count is embedded media files and does not verify rendering fidelity."]}
    if source == "ukf":
        with _temporary_ukf(data) as temp_path:
            with UKFReader(temp_path) as reader:
                text = "\n\n".join(f"# {doc.title or doc.filename}\n\n" + "\n\n".join(
                    f"[Pages {chunk.page_start}-{chunk.page_end}]\n{chunk.content}"
                    for chunk in reader.chunks if chunk.document_id == doc.document_id)
                    for doc in reader.documents)
                return text, {"page_count": len(reader.pages), "tables": None, "images": None,
                              "headings": len(reader.sections), "heading_texts": [section.title for section in reader.sections if section.title],
                              "chunk_count": len(reader.chunks), "extraction_method": "ukf-reader",
                              "warnings": ["UKF export reconstructs stored text and references; original layout/assets are unavailable."]}
    decoded = data.decode("utf-8-sig", errors="strict")
    if source == "html":
        text, counts = _html_text(decoded)
        return text, {"page_count": None, **counts, "extraction_method": "html-text", "warnings": ["Scripts and styles are excluded from HTML text comparison."]}
    if source == "md":
        return decoded, {"page_count": None, "tables": len(re.findall(r"(?m)^\|.*\|$", decoded)),
                         "images": len(re.findall(r"!\[[^]]*\]\([^)]*\)", decoded)),
                         "headings": len(re.findall(r"(?m)^#{1,6}\s", decoded)), "heading_texts": re.findall(r"(?m)^#{1,6}\s+(.+)$", decoded), "extraction_method": "markdown-text", "warnings": []}
    return decoded, {"page_count": None, "tables": 0, "images": 0, "headings": 0, "extraction_method": "utf8-text", "warnings": []}


def _ukf_export(filename: str, data: bytes, target: str, options: dict | None = None) -> tuple[bytes, str, list[str], dict]:
    with _temporary_ukf(data) as temp_path:
        with UKFReader(temp_path) as reader:
            manifest = reader.manifest.model_dump(mode="json")
            docs = [item.model_dump(mode="json") for item in reader.documents]
            chunks = [item.model_dump(mode="json") for item in reader.chunks]
            pages = [item.model_dump(mode="json") for item in reader.pages]
            sections = [item.model_dump(mode="json") for item in reader.sections]
            sources = []
            for doc in docs:
                with zipfile.ZipFile(temp_path) as archive:
                    from .packaging import _jsonl_rows, _read_jsonl_payload
                    source = next((row for row in _jsonl_rows(_read_jsonl_payload(archive, "sources/source-map.jsonl")) if row.get("document_id") == doc["document_id"]), None)
                if source: sources.append(source)
            export_warnings = ["Export reconstructs package text; original document layout and embedded assets are not recreated."]
            if target == "json":
                payload = json.dumps({"manifest": manifest, "documents": docs, "pages": pages,
                                      "sections": sections, "chunks": chunks, "source_references": sources,
                                      "embeddings": manifest.get("embeddings", [])}, ensure_ascii=False, indent=2).encode("utf-8")
                return payload, "application/json", export_warnings, {"chunks": len(chunks), "sections": len(sections)}
            blocks = []
            plain = []
            for doc in docs:
                heading = doc.get("title") or doc.get("filename")
                blocks.append(f"# {heading}"); plain.append(str(heading))
                for section in sections:
                    if section.get("document_id") == doc["document_id"] and section.get("title"):
                        level = min(max(2, int(section.get("level", 1)) + 1), 6)
                        blocks.append("#" * level + " " + str(section["title"]))
                for chunk in chunks:
                    if chunk.get("document_id") == doc["document_id"]:
                        source_pages = chunk.get("source_pages") or list(range(chunk["page_start"], chunk["page_end"] + 1))
                        blocks.append(f"<!-- Source pages: {', '.join(map(str, source_pages))} -->\n\n{chunk['content']}")
                        plain.append(f"[Pages {chunk['page_start']}-{chunk['page_end']}]\n{chunk['content']}")
            if target == "md": return ("\n\n".join(blocks) + "\n").encode(), "text/markdown; charset=utf-8", export_warnings, {"chunks": len(chunks), "sections": len(sections)}
            if target == "txt": return ("\n\n".join(plain) + "\n").encode(), "text/plain; charset=utf-8", export_warnings, {"chunks": len(chunks), "sections": len(sections)}
            if target == "html": return _text_html("\n\n".join(blocks), filename).encode("utf-8"), "text/html; charset=utf-8", export_warnings, {"chunks": len(chunks), "sections": len(sections)}
            if target == "pdf": return _pdf_from_text("\n\n".join(plain), str(manifest.get("title", filename)), page_size=(options or {}).get("page_size", "A4"), orientation=(options or {}).get("orientation", "portrait")), "application/pdf", export_warnings, {"chunks": len(chunks), "sections": len(sections)}
    raise ValueError(f"UKF to {target} is not supported.")


def convert_document(filename: str, data: bytes, target: str, output_dir: Path,
                     options: dict | None = None, on_stage: Callable[[str], None] | None = None) -> dict:
    report_stage = on_stage or (lambda _stage: None)
    report_stage("validating")
    if not filename or len(data) > MAX_CONVERSION_BYTES:
        raise ValueError(f"Input filename is required and file size must not exceed {MAX_CONVERSION_BYTES // (1024 * 1024)} MiB.")
    source = Path(filename).suffix.lower().lstrip(".")
    source = {"markdown": "md", "jpeg": "jpg"}.get(source, source)
    if source not in {"pdf", "ukf", "docx", "txt", "md", "html"}:
        raise ValueError(f"Unsupported input format: .{source or '(none)'}")
    target = target.lower().lstrip(".")
    adapter = CONVERSIONS.get((source, target))
    if not adapter:
        raise ValueError(f"Conversion {source.upper()} → {target.upper()} is unavailable.")
    if source == "pdf" and len(data) > MAX_FILE_BYTES:
        raise ValueError(f"PDF input is limited to {MAX_FILE_BYTES // (1024 * 1024)} MiB.")
    options = options or {}
    output_dir.mkdir(parents=True, exist_ok=True)
    warnings = list(adapter.limitations)
    metrics: dict = {}
    content_type = "application/octet-stream"
    if source == "pdf" and target == "ukf":
        report_stage("reading_source")
        report_stage("extracting_content")
        extracted = extract_pdf(Path(filename).name, data,
                                ChunkingConfig(target_tokens=int(options.get("chunk_size", 350)),
                                               overlap_tokens=int(options.get("chunk_overlap", 50))),
                                bool(options.get("ocr", False)))
        chunking = ChunkingConfig(target_tokens=int(options.get("chunk_size", 350)),
                                  overlap_tokens=int(options.get("chunk_overlap", 50)))
        report_stage("converting_structure")
        report_stage("generating_output")
        package_id, result, metadata = create_package([extracted], ProcessingConfig(
            mode=options.get("mode", "lightweight"), ocr=bool(options.get("ocr", False)),
            chunking=chunking,
            storage_profile=options.get("storage_profile", "standard")), output_dir, options.get("title"))
        report_stage("validating_output")
        report_stage("ready")
        return {"output_path": str(result), "output_filename": result.name,
                "content_type": "application/zip", "warnings": warnings + metadata.get("warnings", []),
                "metrics": {"package_id": package_id, "chunk_count": metadata["chunk_count"],
                            "document_count": metadata["document_count"], "validation": metadata["validation"]},
                "source_format": source, "target_format": target}
    if source == "ukf":
        report_stage("reading_source")
        report_stage("extracting_content")
        report_stage("converting_structure")
        payload, content_type, export_warnings, metrics = _ukf_export(filename, data, target, options)
        warnings.extend(export_warnings)
    elif source == "pdf" and target in {"png", "jpg"}:
        report_stage("reading_source")
        report_stage("converting_structure")
        report_stage("generating_output")
        validate_pdf(filename, data)
        doc = pymupdf.open(stream=data, filetype="pdf")
        quality = max(72, min(int(options.get("dpi", 144)), 300))
        output = io.BytesIO()
        try:
            if not 1 <= len(doc) <= MAX_PAGES:
                raise ValueError(f"PDF page count must be between 1 and {MAX_PAGES}.")
            pixel_budget = 120_000_000
            planned_pixels = sum(int(page.rect.width * quality / 72) * int(page.rect.height * quality / 72) for page in doc)
            if planned_pixels > pixel_budget:
                raise ValueError("PDF page-image export exceeds the 120-million-pixel safety limit. Lower the DPI or split the document.")
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
                for index, page in enumerate(doc, 1):
                    pix = page.get_pixmap(dpi=quality, alpha=False)
                    extension = "png" if target == "png" else "jpg"
                    archive.writestr(f"page-{index:04d}.{extension}", pix.tobytes(extension))
            page_count = len(doc)
        finally:
            doc.close()
        payload, content_type = output.getvalue(), "application/zip"
        metrics = {"page_count": page_count, "dpi": quality, "image_format": target}
        warnings = ["Each page is a raster image in a ZIP archive; text and vectors are not editable."]
    elif source == "pdf":
        report_stage("reading_source")
        report_stage("extracting_content")
        pages, page_count = _pdf_pages(data, filename)
        if not any(page.strip() for page in pages):
            raise ValueError("No extractable PDF text was found. Use the OCR option or choose a text-based document.")
        text = _markdown_pages(pages)
        report_stage("converting_structure")
        metrics = {"page_count": page_count, "extracted_characters": sum(map(len, pages))}
        if target == "txt":
            with_refs = bool(options.get("include_page_separators", True))
            separator = "\n\n" if with_refs else "\n"
            content = separator.join((f"[Page {i}]\n" if with_refs else "") + p for i, p in enumerate(pages, 1))
            payload, content_type = content.encode("utf-8"), "text/plain; charset=utf-8"
        elif target == "md": payload, content_type = text.encode("utf-8"), "text/markdown; charset=utf-8"
        elif target == "html": payload, content_type = _text_html(text, filename).encode("utf-8"), "text/html; charset=utf-8"
        elif target == "docx": payload, content_type = _docx_from_text(text), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif source == "docx":
        report_stage("reading_source")
        report_stage("extracting_content")
        text, tables, headings = _docx_text(data)
        report_stage("converting_structure")
        metrics = {"table_count": tables, "heading_count": headings}
        if target == "txt": payload, content_type = text.encode("utf-8"), "text/plain; charset=utf-8"
        elif target == "md": payload, content_type = text.encode("utf-8"), "text/markdown; charset=utf-8"
        elif target == "pdf": payload, content_type = _pdf_from_text(text, filename, page_size=options.get("page_size", "A4"), orientation=options.get("orientation", "portrait")), "application/pdf"
    elif source == "txt":
        report_stage("reading_source")
        report_stage("extracting_content")
        text = data.decode("utf-8-sig", errors="strict")
        report_stage("converting_structure")
        payload, content_type = _pdf_from_text(text, filename, page_size=options.get("page_size", "A4"), orientation=options.get("orientation", "portrait")), "application/pdf"
        metrics = {"characters": len(text)}
    elif source == "md":
        report_stage("reading_source")
        report_stage("extracting_content")
        text = data.decode("utf-8-sig", errors="strict")
        report_stage("converting_structure")
        payload, content_type = _markdown_to_html(text).encode("utf-8"), "text/html; charset=utf-8"
        metrics = {"heading_count": len(re.findall(r"(?m)^#{1,6}\s", text)),
                   "list_item_count": len(re.findall(r"(?m)^\s*[-*+]\s", text))}
    elif source == "html":
        report_stage("reading_source")
        report_stage("extracting_content")
        markup = data.decode("utf-8-sig", errors="strict")
        text, counts = _html_text(markup)
        report_stage("converting_structure")
        payload = _html_to_markdown(markup).encode("utf-8"); content_type = "text/markdown; charset=utf-8"
        metrics = counts
    else:
        raise ValueError("Conversion adapter is not implemented.")
    extension = "zip" if target in {"png", "jpg"} else target
    output_name = Path(filename).stem[:100] + "." + extension
    path = output_dir / ("result-" + __import__("uuid").uuid4().hex + "." + extension)
    report_stage("generating_output")
    path.write_bytes(payload)
    # Validate generated formats before exposing downloads.
    report_stage("validating_output")
    if target == "pdf":
        check = pymupdf.open(stream=payload, filetype="pdf")
        check.close()
    elif target == "docx":
        _docx_text(payload)
    elif target in {"html", "md", "txt"}:
        payload.decode("utf-8")
    elif target in {"png", "jpg"}:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            if not archive.namelist() or archive.testzip() is not None:
                raise ValueError("Generated page-image archive failed validation.")
    report_stage("ready")
    return {"output_path": str(path), "output_filename": output_name, "content_type": content_type,
            "warnings": warnings, "metrics": metrics, "source_format": source, "target_format": target}


def compare_formats(format_ids: list[str], audience: str = "general") -> dict:
    ids = list(dict.fromkeys(item.lower().lstrip(".") for item in format_ids))
    if len(ids) < 2 or any(item not in FORMATS for item in ids):
        raise ValueError("Choose at least two supported format IDs: pdf, docx, md, txt, html, json, ukf.")
    focus = {"students": ["readable", "editable", "offline", "portability"],
             "developers": ["machine_readable", "structure", "metadata_support", "application_compatibility"],
             "researchers": ["references", "metadata_support", "indexing", "semantic"],
             "businesses": ["application_compatibility", "portability", "metadata_support", "offline"],
             "ai_developers": ["structured_chunks", "ai_interoperability", "indexing", "semantic"],
             "general": ["purpose", "editable", "layout", "offline", "portability"]}
    return {"formats": ids, "audience": audience, "audience_focus": focus[audience],
            "features": ["purpose", "readable", "editable", "layout", "compression", "metadata_support", "structure", "references", "indexing", "semantic", "structured_chunks", "ai_interoperability", "offline", "machine_readable", "portability", "application_compatibility"],
            "matrix": {key: FORMATS[key] for key in ids},
            "note": "Capabilities depend on the specific application, package content, and installed indexes. No format is universally best."}


def compare_files(left_name: str, left: bytes, right_name: str, right: bytes) -> dict:
    if not left or not right:
        raise ValueError("Both comparison files must be non-empty.")
    if len(left) > MAX_CONVERSION_BYTES or len(right) > MAX_CONVERSION_BYTES:
        raise ValueError("Each comparison file is limited to 20 MiB.")
    left_fmt = Path(left_name).suffix.lower().lstrip(".")
    right_fmt = Path(right_name).suffix.lower().lstrip(".")
    aliases = {"markdown": "md", "jpeg": "jpg"}
    left_fmt, right_fmt = aliases.get(left_fmt, left_fmt), aliases.get(right_fmt, right_fmt)
    allowed = {"pdf", "docx", "ukf", "txt", "md", "html"}
    if left_fmt not in allowed or right_fmt not in allowed:
        raise ValueError("File comparison supports PDF, DOCX, UKF, TXT, Markdown and HTML.")
    left_text, left_metrics = _extract_source(left_name, left, left_fmt)
    right_text, right_metrics = _extract_source(right_name, right, right_fmt)
    normalize = lambda value: re.sub(r"\s+", " ", value).strip()
    left_paras = [normalize(p) for p in re.split(r"\n\s*\n", left_text) if normalize(p)]
    right_paras = [normalize(p) for p in re.split(r"\n\s*\n", right_text) if normalize(p)]
    matcher = difflib.SequenceMatcher(a=left_paras, b=right_paras, autojunk=True)
    missing, added, changed = [], [], []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "delete": missing.extend(left_paras[i1:i2])
        elif tag == "insert": added.extend(right_paras[j1:j2])
        elif tag == "replace":
            before, after = left_paras[i1:i2], right_paras[j1:j2]
            paired = min(len(before), len(after))
            changed.extend({"original": a, "converted": b} for a, b in zip(before[:paired], after[:paired]))
            missing.extend(before[paired:])
            added.extend(after[paired:])
    left_headings, right_headings = left_metrics.get("heading_texts", []), right_metrics.get("heading_texts", [])
    heading_matcher = difflib.SequenceMatcher(a=left_headings, b=right_headings, autojunk=True)
    headings = {"missing": [], "added": [], "changed": []}
    for tag, i1, i2, j1, j2 in heading_matcher.get_opcodes():
        if tag == "delete": headings["missing"].extend(left_headings[i1:i2])
        elif tag == "insert": headings["added"].extend(right_headings[j1:j2])
        elif tag == "replace":
            before, after = left_headings[i1:i2], right_headings[j1:j2]
            paired = min(len(before), len(after))
            headings["changed"].extend({"original": a, "converted": b} for a, b in zip(before[:paired], after[:paired]))
            headings["missing"].extend(before[paired:]); headings["added"].extend(after[paired:])
    left_size, right_size = len(left), len(right)
    left_hash, right_hash = __import__("hashlib").sha256(left).hexdigest(), __import__("hashlib").sha256(right).hexdigest()
    files = [{"filename": Path(left_name).name, "format": left_fmt, "file_size": left_size,
                        "checksum_sha256": left_hash, "extraction_method": left_metrics.get("extraction_method"),
                        "metadata": left_metrics.get("metadata", {}), "chunk_count": left_metrics.get("chunk_count"),
                        "page_count": left_metrics.get("page_count"), "heading_count": left_metrics.get("headings"),
                        "table_count": left_metrics.get("tables"), "image_count": left_metrics.get("images"),
                        "paragraph_count": len(left_paras), "character_count": len(left_text)},
                       {"filename": Path(right_name).name, "format": right_fmt, "file_size": right_size,
                        "checksum_sha256": right_hash, "extraction_method": right_metrics.get("extraction_method"),
                        "metadata": right_metrics.get("metadata", {}), "chunk_count": right_metrics.get("chunk_count"),
                        "page_count": right_metrics.get("page_count"), "heading_count": right_metrics.get("headings"),
                        "table_count": right_metrics.get("tables"), "image_count": right_metrics.get("images"),
                        "paragraph_count": len(right_paras), "character_count": len(right_text)}]
    metadata_keys = set(left_metrics.get("metadata", {})) | set(right_metrics.get("metadata", {}))
    metadata_differences = {key: {"original": left_metrics.get("metadata", {}).get(key), "converted": right_metrics.get("metadata", {}).get(key)}
                            for key in metadata_keys if left_metrics.get("metadata", {}).get(key) != right_metrics.get("metadata", {}).get(key)}
    preview = lambda value: value[:2_000]
    matched_characters = sum(sum(map(len, left_paras[i1:i2])) for op, i1, i2, _, _ in matcher.get_opcodes() if op == "equal")
    return {"files": files,
            "text": {"matched_paragraphs": sum(n for op, i1, i2, _, _ in matcher.get_opcodes() if op == "equal" for n in [i2-i1]),
                     "matched_characters": matched_characters,
                     "missing": [preview(item) for item in missing[:100]], "added": [preview(item) for item in added[:100]],
                     "changed": [{"original": preview(item["original"]), "converted": preview(item["converted"])} for item in changed[:100]],
                     "diff_truncated": len(missing) > 100 or len(added) > 100 or len(changed) > 100 or any(len(item) > 2_000 for item in missing + added) or any(len(item["original"]) > 2_000 or len(item["converted"]) > 2_000 for item in changed)},
            "headings": {key: ([preview(item) if isinstance(item, str) else {"original": preview(item["original"]), "converted": preview(item["converted"])} for item in value[:100]]) for key, value in headings.items()},
            "structure": {"paragraph_delta": len(right_paras)-len(left_paras),
                          "page_count_delta": None if left_metrics.get("page_count") is None or right_metrics.get("page_count") is None else right_metrics["page_count"]-left_metrics["page_count"],
                          "heading_count_delta": None if left_metrics.get("headings") is None or right_metrics.get("headings") is None else right_metrics["headings"]-left_metrics["headings"],
                          "table_count_delta": None if left_metrics.get("tables") is None or right_metrics.get("tables") is None else right_metrics["tables"]-left_metrics["tables"],
                          "image_count_delta": None if left_metrics.get("images") is None or right_metrics.get("images") is None else right_metrics["images"]-left_metrics["images"],
                          "chunk_count_delta": None if left_metrics.get("chunk_count") is None or right_metrics.get("chunk_count") is None else right_metrics["chunk_count"]-left_metrics["chunk_count"]},
            "metadata": {"filename_changed": Path(left_name).name != Path(right_name).name,
                         "format_changed": left_fmt != right_fmt, "checksum_equal": left_hash == right_hash,
                         "file_size_delta": right_size-left_size, "field_differences": metadata_differences},
            "extracted_text": {"original": left_text[:20_000], "converted": right_text[:20_000],
                               "original_truncated": len(left_text) > 20_000,
                               "converted_truncated": len(right_text) > 20_000},
            "warnings": list(dict.fromkeys(left_metrics.get("warnings", []) + right_metrics.get("warnings", [])
                                            + ["Text similarity does not establish visual or semantic equivalence.",
                                               "Table/image deltas compare detectable counts only; preservation fidelity is not inferred."])),
            "summary": f"Compared {len(left_paras)} and {len(right_paras)} normalized paragraphs. {sum(1 for x in matcher.get_opcodes() if x[0] == 'equal')} matching paragraph run(s); see explicit added, missing and changed text above."}
