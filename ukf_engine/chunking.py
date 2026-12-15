from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field

from .models import ChunkRecord, ChunkingConfig, SectionRecord


TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)
NUMBERED_HEADING_RE = re.compile(r"^\s*(\d+(?:\.\d+)*[.)]?)\s+(.{2,140})$")
SENTENCE_END_RE = re.compile(r"[.!?][\"”’']?$")


@dataclass
class LayoutBlock:
    text: str
    font_size: float = 0.0
    bold: bool = False
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 0.0
    y1: float = 0.0
    outline: bool = False


@dataclass
class PageText:
    page: int
    text: str
    blocks: list[LayoutBlock] = field(default_factory=list)
    text_source: str = "native"
    ocr_confidence: float | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class _Unit:
    page: int
    text: str
    section_id: str
    heading_path: list[str]
    parent_section_id: str | None


def token_count(text: str) -> int:
    return len(TOKEN_RE.findall(text))


def _heading_confidence(text: str, block: LayoutBlock | None, median_size: float) -> tuple[float, int]:
    clean = " ".join(text.split())
    numbered = NUMBERED_HEADING_RE.match(clean)
    if numbered:
        level = numbered.group(1).rstrip(".)").count(".") + 1
        score = 0.60
    else:
        level = 1
        score = 0.0
    if block and block.outline:
        score = max(score, 0.99)
    if block and median_size > 0 and block.font_size >= median_size * 1.18:
        score += 0.36
    if block and block.bold:
        score += 0.22
    if len(clean) <= 110 and not SENTENCE_END_RE.search(clean):
        score += 0.14
    if clean.endswith(":"):
        score -= 0.2
    styled = bool(block and (block.outline or block.bold
                   or (median_size > 0 and block.font_size >= median_size * 1.18)))
    if len(clean.split()) == 1 and not numbered and not styled:
        score -= 0.18
    if len(clean) > 140:
        score = 0.0
    return min(score, 1.0), level


def _blocks_for_page(page: PageText) -> list[LayoutBlock]:
    if page.blocks:
        return [block for block in page.blocks if block.text.strip()]
    blocks = []
    for paragraph in re.split(r"\n\s*\n", page.text):
        paragraph = " ".join(line.strip() for line in paragraph.splitlines() if line.strip())
        if paragraph:
            blocks.append(LayoutBlock(text=paragraph))
    return blocks


def _split_token_boundaries(text: str, maximum: int) -> list[str]:
    matches = list(TOKEN_RE.finditer(text))
    if len(matches) <= maximum:
        return [text.strip()]
    parts = []
    for offset in range(0, len(matches), maximum):
        first = matches[offset]
        last = matches[min(offset + maximum, len(matches)) - 1]
        part = text[first.start():last.end()].strip()
        if part:
            parts.append(part)
    return parts


def make_structure(document_id: str, pages: list[PageText], config: ChunkingConfig) -> tuple[list[SectionRecord], list[ChunkRecord], list[str]]:
    warnings: list[str] = []
    page_blocks = [(page, _blocks_for_page(page)) for page in pages]
    all_sizes = [block.font_size for _, blocks in page_blocks for block in blocks if block.font_size > 0]
    median_size = sorted(all_sizes)[len(all_sizes) // 2] if all_sizes else 0.0
    sections: list[SectionRecord] = []
    root_id = str(uuid.uuid5(uuid.NAMESPACE_URL, document_id + ":root"))
    root_section = SectionRecord(section_id=root_id, document_id=document_id, title=None, level=0,
                                 heading_confidence=1.0, page_start=1,
                                 page_end=max((page.page for page in pages), default=1))
    sections.append(root_section)
    hierarchy: list[SectionRecord] = [root_section]
    units: list[_Unit] = []
    seen_page_heads: set[tuple[int, str]] = set()

    for page, blocks in page_blocks:
        for block in blocks:
            text = " ".join(block.text.split())
            if not text:
                continue
            confidence, level = _heading_confidence(text, block, median_size)
            if confidence >= 0.72:
                key = (page.page, text.casefold())
                if key in seen_page_heads:
                    warnings.append(f"Repeated heading-like text on page {page.page}: {text[:80]}")
                    confidence = 0.55
                else:
                    seen_page_heads.add(key)
            if confidence >= 0.72:
                while len(hierarchy) > 1 and hierarchy[-1].level >= level:
                    hierarchy.pop()
                parent = hierarchy[-1]
                section_id = str(uuid.uuid5(uuid.NAMESPACE_URL, document_id + ":" + str(page.page) + ":" + text))
                section = SectionRecord(section_id=section_id, document_id=document_id,
                                        parent_section_id=parent.section_id, title=text, level=level,
                                        heading_confidence=confidence, page_start=page.page, page_end=page.page)
                sections.append(section)
                hierarchy.append(section)
                continue
            if 0.4 <= confidence < 0.72:
                warnings.append(f"Uncertain heading candidate on page {page.page}: {text[:80]}")
                parent = hierarchy[-1]
                sections.append(SectionRecord(
                    section_id=str(uuid.uuid5(uuid.NAMESPACE_URL, document_id + ":uncertain:" + str(page.page) + ":" + str(len(sections)) + ":" + text)),
                    document_id=document_id, parent_section_id=parent.section_id,
                    title=text, level=level, heading_confidence=confidence, uncertain=True,
                    page_start=page.page, page_end=page.page))
            active = hierarchy[-1]
            active.page_end = max(active.page_end, page.page)
            heading_path = [section.title for section in hierarchy[1:] if section.title]
            for piece in _split_token_boundaries(block.text, config.target_tokens):
                units.append(_Unit(page=page.page, text=piece, section_id=active.section_id,
                                   heading_path=heading_path.copy(),
                                   parent_section_id=active.section_id if active.level else None))

    chunks: list[ChunkRecord] = []
    groups: dict[str, list[_Unit]] = {}
    for unit in units:
        groups.setdefault(unit.section_id, []).append(unit)

    for section_id, section_units in groups.items():
        current: list[_Unit] = []
        current_size = 0

        def emit(items: list[_Unit]) -> None:
            body = "\n\n".join(unit.text for unit in items).strip()
            if not body:
                return
            heading_path = items[0].heading_path
            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
            index = len(chunks)
            chunk_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
                                      document_id + ":" + section_id + ":" + str(index) + ":" + digest))
            chunks.append(ChunkRecord(
                chunk_id=chunk_id, document_id=document_id, content=body,
                page_start=min(unit.page for unit in items), page_end=max(unit.page for unit in items),
                headings=heading_path, heading_path=heading_path, parent_section_id=section_id,
                token_count=token_count(body), position=index, chunk_index=index,
                checksum_sha256=digest, content_hash=digest, chunking_strategy="ukf-structural-v2",
                source_pages=sorted({unit.page for unit in items})
            ))

        for unit in section_units:
            count = token_count(unit.text)
            if current and current_size + count > config.target_tokens:
                emit(current)
                overlap_units: list[_Unit] = []
                overlap_size = 0
                if config.overlap_tokens:
                    overlap_text = "\n\n".join(item.text for item in current)
                    matches = list(TOKEN_RE.finditer(overlap_text))
                    if matches:
                        start = max(0, len(matches) - config.overlap_tokens)
                        tail = overlap_text[matches[start].start():].strip()
                        previous = current[-1]
                        overlap_units = [_Unit(page=previous.page, text=tail, section_id=section_id,
                                               heading_path=previous.heading_path.copy(),
                                               parent_section_id=previous.parent_section_id)]
                        overlap_size = token_count(tail)
                current, current_size = overlap_units, overlap_size
            current.append(unit)
            current_size += count
        emit(current)

    for index, chunk in enumerate(chunks):
        chunk.position = index
        chunk.chunk_index = index
        chunk.previous_chunk_id = chunks[index - 1].chunk_id if index else None
        chunk.next_chunk_id = chunks[index + 1].chunk_id if index + 1 < len(chunks) else None
    return sections, chunks, warnings


def make_chunks(document_id: str, pages: list[PageText], config: ChunkingConfig) -> list[ChunkRecord]:
    """Compatibility wrapper; new code should call make_structure for sections too."""
    return make_structure(document_id, pages, config)[1]