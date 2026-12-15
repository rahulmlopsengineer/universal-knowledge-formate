"""Typed public result objects for the UKF reader."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SearchResult:
    chunk_id: str
    document_id: str
    document_name: str
    content: str
    source_pages: tuple[int, ...]
    page_start: int
    page_end: int
    section_id: str | None = None
    heading_path: tuple[str, ...] = ()
    score: float | None = None
    lexical_rank: int | None = None
    vector_rank: int | None = None
    retrieval_mode: str = "keyword"


@dataclass(frozen=True)
class PackageInfo:
    path: str
    package_id: str
    specification_version: str
    document_count: int
    page_count: int
    chunk_count: int
    byte_size: int
    valid: bool


JSONRecord = dict[str, Any]
