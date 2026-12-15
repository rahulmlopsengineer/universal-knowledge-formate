from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChunkingConfig(StrictModel):
    target_tokens: int = Field(default=350, ge=100, le=2000)
    overlap_tokens: int = Field(default=50, ge=0, le=400)
    tokenizer: Literal["ukf-regex-v1"] = "ukf-regex-v1"

    @model_validator(mode="after")
    def overlap_must_be_smaller_than_target(self):
        if self.overlap_tokens >= self.target_tokens:
            raise ValueError("Chunk overlap must be smaller than chunk size.")
        return self


class ProcessingConfig(StrictModel):
    mode: Literal["lightweight", "semantic"] = "lightweight"
    ocr: bool = False
    chunking: ChunkingConfig = Field(default_factory=ChunkingConfig)
    storage_profile: Literal["standard", "compact"] = "standard"


class PageReference(StrictModel):
    page: int = Field(ge=1)


class ExtractedPageRecord(StrictModel):
    document_id: str
    page_number: int = Field(ge=1)
    content: str
    checksum_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    text_source: Literal["native", "ocr", "mixed"] | None = None
    ocr_confidence: float | None = Field(default=None, ge=0, le=1)
    warnings: list[str] = Field(default_factory=list)


class DocumentRecord(StrictModel):
    document_id: str
    filename: str
    checksum_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    file_size: int = Field(ge=1)
    page_count: int = Field(ge=1)
    extraction_method: str
    processing_date: datetime
    title: str
    language: str = "und"
    scanned_pages: list[int] = Field(default_factory=list)
    ocr_pages: list[int] = Field(default_factory=list)
    ocr_provider: str | None = None
    ocr_version: str | None = None
    warnings: list[str] = Field(default_factory=list)
    extraction_confidence: float | None = Field(default=None, ge=0, le=1)
    extraction_metadata: dict = Field(default_factory=dict)


class SectionRecord(StrictModel):
    section_id: str
    document_id: str
    parent_section_id: str | None = None
    title: str | None = None
    level: int = Field(ge=0)
    heading_confidence: float = Field(default=1.0, ge=0, le=1)
    uncertain: bool = False
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)


class ChunkRecord(StrictModel):
    chunk_id: str
    document_id: str
    content: str = Field(min_length=1)
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    headings: list[str] = Field(default_factory=list)
    token_count: int = Field(ge=1)
    position: int = Field(ge=0)
    checksum_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    parent_section_id: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    chunk_index: int | None = Field(default=None, ge=0)
    content_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    previous_chunk_id: str | None = None
    next_chunk_id: str | None = None
    chunking_strategy: str = "ukf-regex-v1"
    source_pages: list[int] = Field(default_factory=list)


class InventoryEntry(StrictModel):
    path: str
    size: int = Field(ge=0)
    checksum_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Manifest(StrictModel):
    ukf_format: Literal["universal-knowledge-format"] = "universal-knowledge-format"
    specification_version: str = "0.3.0"
    package_id: str
    created_at: datetime
    title: str
    source_documents: list[DocumentRecord]
    processing: ProcessingConfig
    chunking: ChunkingConfig
    keyword_index: dict
    embeddings: list[dict] = Field(default_factory=list)
    vector_index: dict | None = None
    file_inventory: list[InventoryEntry]
    integrity: dict
    package_name: str | None = None
    document_count: int | None = Field(default=None, ge=0)
    page_count: int | None = Field(default=None, ge=0)
    chunk_count: int | None = Field(default=None, ge=0)
    storage: dict = Field(default_factory=dict)
    extraction: dict = Field(default_factory=dict)
    ocr: dict = Field(default_factory=dict)
    extensions: dict = Field(default_factory=dict)
    required_features: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def supported_specification_version(self):
        if self.specification_version not in {"0.2.0-draft", "0.3.0"}:
            raise ValueError(f"Unsupported UKF specification version: {self.specification_version}")
        return self


class ValidationIssue(StrictModel):
    code: str
    message: str
    path: str | None = None
    severity: Literal["error", "warning"] = "error"


class ValidationReport(StrictModel):
    valid: bool
    package_id: str | None = None
    checks: dict[str, bool]
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)


class SearchHit(StrictModel):
    chunk_id: str
    document_id: str
    document_name: str
    page_start: int
    page_end: int
    snippet: str
    score: float | None = None
    content: str | None = None
    section_id: str | None = None
    heading_path: list[str] = Field(default_factory=list)
    lexical_rank: int | None = None
    lexical_score: float | None = None
    vector_rank: int | None = None
    vector_score: float | None = None
    final_score: float | None = None
    retrieval_config: dict = Field(default_factory=dict)
