from __future__ import annotations

import json
import math
import struct
import tempfile
import zipfile
from pathlib import Path

from .indexing import search_fts
from .models import ChunkRecord, DocumentRecord, ExtractedPageRecord, Manifest, SearchHit, SectionRecord, ValidationReport
from .packaging import _jsonl_rows, _read_jsonl_payload, validate_package


class UKFReader:
    """Independent reader for supported UKF archives; never extracts archive paths."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.validation: ValidationReport = validate_package(self.path)
        if not self.validation.valid:
            raise ValueError("Invalid UKF package: " + "; ".join(item.message for item in self.validation.errors))
        with zipfile.ZipFile(self.path) as archive:
            self.manifest = Manifest.model_validate_json(archive.read("manifest.json"))
            self.documents = [DocumentRecord.model_validate(row)
                              for row in _jsonl_rows(_read_jsonl_payload(archive, "knowledge/documents.jsonl"))]
            chunk_rows = _jsonl_rows(_read_jsonl_payload(archive, "knowledge/chunks.jsonl"))
            self.pages = [ExtractedPageRecord.model_validate(row)
                          for row in _jsonl_rows(_read_jsonl_payload(archive, "knowledge/pages.jsonl"))]
            self.sections = ([SectionRecord.model_validate(row)
                              for row in _jsonl_rows(_read_jsonl_payload(archive, "knowledge/sections.jsonl"))]
                             if "knowledge/sections.jsonl" in archive.namelist()
                             or "knowledge/sections.jsonl.gz" in archive.namelist() else [])
            if self.manifest.storage.get("profile") == "compact":
                content_path = self.manifest.storage.get("chunk_content_path")
                content_store = {row["content_hash"]: row["content"]
                                 for row in _jsonl_rows(_read_jsonl_payload(archive, content_path))}
                for row in chunk_rows:
                    if "content" not in row:
                        row["content"] = content_store[row.get("content_ref") or row["content_hash"]]
                    row.pop("content_ref", None)
            self.chunks = [ChunkRecord.model_validate(row) for row in chunk_rows]
            lexical_path = self.manifest.keyword_index.get("path", "indexes/lexical.db")
            self._lexical = archive.read(lexical_path) if lexical_path in archive.namelist() else None
            self._registry = None
            self._vectors = None
            registry_path = "embeddings/registry.json"
            vector_path = self.manifest.vector_index.get("path", "embeddings/vectors.f32") if self.manifest.vector_index else "embeddings/vectors.f32"
            if (registry_path in archive.namelist() and vector_path in archive.namelist()
                    and not any(issue.code == "incompatible_embedding_index"
                                for issue in self.validation.warnings)):
                try:
                    registry = json.loads(archive.read(registry_path))
                    vectors = archive.read(vector_path)
                    if len(vectors) == int(registry["dimensions"]) * int(registry["vector_count"]) * 4:
                        self._registry, self._vectors = registry, vectors
                except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                    pass
        self._docs = {doc.document_id: doc for doc in self.documents}
        self._chunks = {chunk.chunk_id: chunk for chunk in self.chunks}
        self._sections = {section.section_id: section for section in self.sections}

    def _lexical_search(self, query: str, limit: int, document_id: str | None,
                        phrase: bool, section_id: str | None) -> list[SearchHit]:
        if not self._lexical:
            return []
        with tempfile.TemporaryDirectory(prefix="ukf-reader-") as directory:
            index_path = Path(directory) / "lexical.db"
            index_path.write_bytes(self._lexical)
            hits = search_fts(index_path, query, self._docs, limit, document_id, phrase, section_id)
        columns_have_section = bool(hits and hits[0].section_id is not None)
        if section_id and not columns_have_section:
            hits = [hit for hit in hits
                    if self._chunks.get(hit.chunk_id)
                    and self._chunks[hit.chunk_id].parent_section_id == section_id]
        for hit in hits:
            chunk = self._chunks.get(hit.chunk_id)
            if chunk:
                hit.content = chunk.content
                hit.heading_path = chunk.heading_path or chunk.headings
                hit.section_id = chunk.parent_section_id or hit.section_id
        return hits

    def search(self, query: str, limit: int = 20, document_id: str | None = None,
               phrase: bool = False, section_id: str | None = None) -> list[SearchHit]:
        candidates = min(500, max(limit, 100)) if section_id else limit
        return self._lexical_search(query, candidates, document_id, phrase, section_id)[:max(1, min(limit, 100))]

    def semantic_search(self, vector: list[float], limit: int = 10) -> list[SearchHit]:
        if not self._registry or self._vectors is None:
            raise RuntimeError("This package has no compatible semantic index.")
        dimensions = int(self._registry["dimensions"])
        count = int(self._registry["vector_count"])
        if len(vector) != dimensions or len(self._vectors) != dimensions * count * 4:
            raise ValueError("Query or stored vector dimensions do not match package metadata.")
        chunk_ids = self._registry["chunk_ids"]
        ranked = []
        for position in range(count):
            stored = struct.unpack_from(f"<{dimensions}f", self._vectors, position * dimensions * 4)
            dot = sum(float(a) * float(b) for a, b in zip(vector, stored))
            ranked.append((dot, chunk_ids[position]))
        output = []
        for rank, (score, chunk_id) in enumerate(sorted(ranked, reverse=True)[:max(1, min(limit, 100))], start=1):
            chunk = self._chunks.get(chunk_id)
            if chunk:
                document = self._docs[chunk.document_id]
                output.append(SearchHit(
                    chunk_id=chunk_id, document_id=document.document_id, document_name=document.filename,
                    page_start=chunk.page_start, page_end=chunk.page_end, snippet=chunk.content[:240],
                    content=chunk.content, score=score, section_id=chunk.parent_section_id,
                    heading_path=chunk.heading_path or chunk.headings, vector_rank=rank, vector_score=score))
        return output

    def get_package_info(self) -> dict:
        """Return a small stable summary suitable for integrations."""
        return {
            "package_id": self.manifest.package_id,
            "specification_version": self.manifest.specification_version,
            "title": self.manifest.title,
            "document_count": len(self.documents),
            "page_count": len(self.pages),
            "chunk_count": len(self.chunks),
            "package_size": self.path.stat().st_size,
            "valid": self.validation.valid,
        }

    def close(self) -> None:
        """Release any reader-owned resources; current package records are in memory."""

    def __enter__(self) -> "UKFReader":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @staticmethod
    def _near_duplicate(left: SearchHit, right: SearchHit) -> bool:
        if left.document_id != right.document_id:
            return False
        a = " ".join((left.content or left.snippet).casefold().split())
        b = " ".join((right.content or right.snippet).casefold().split())
        if a == b:
            return True
        if max(left.page_start, right.page_start) > min(left.page_end, right.page_end) + 1:
            return False
        words_a, words_b = set(a.split()), set(b.split())
        return bool(words_a and words_b and len(words_a & words_b) / len(words_a | words_b) >= 0.92)

    def hybrid_search(self, query: str, vector: list[float] | None = None, limit: int = 10,
                      document_id: str | None = None, section_id: str | None = None,
                      phrase: bool = False) -> list[SearchHit]:
        limit = max(1, min(limit, 100))
        candidate_limit = min(500, max(50, limit * 5))
        lexical = self._lexical_search(query, candidate_limit, document_id, phrase, section_id)
        semantic = []
        if vector is not None and self._registry is not None:
            semantic = [hit for hit in self.semantic_search(vector, candidate_limit)
                        if (document_id is None or hit.document_id == document_id)
                        and (section_id is None or hit.section_id == section_id)]
        rrf_k = 60
        combined: dict[str, dict] = {}
        for rank, hit in enumerate(lexical, start=1):
            item = combined.setdefault(hit.chunk_id, {"hit": hit, "rrf": 0.0})
            item["rrf"] += 1.0 / (rrf_k + rank)
            item["lexical_rank"] = rank
            item["lexical_score"] = hit.lexical_score if hit.lexical_score is not None else hit.score
        for rank, hit in enumerate(semantic, start=1):
            item = combined.setdefault(hit.chunk_id, {"hit": hit, "rrf": 0.0})
            item["rrf"] += 1.0 / (rrf_k + rank)
            item["vector_rank"] = rank
            item["vector_score"] = hit.vector_score if hit.vector_score is not None else hit.score
        result: list[SearchHit] = []
        config = {"method": "reciprocal-rank-fusion", "rrf_k": rrf_k,
                  "lexical_candidates": len(lexical), "vector_candidates": len(semantic),
                  "vector_used": bool(semantic)}
        for item in sorted(combined.values(), key=lambda value: value["rrf"], reverse=True):
            hit = item["hit"]
            if any(self._near_duplicate(hit, old) for old in result):
                continue
            hit.lexical_rank = item.get("lexical_rank")
            hit.lexical_score = item.get("lexical_score")
            hit.vector_rank = item.get("vector_rank")
            hit.vector_score = item.get("vector_score")
            hit.final_score = item["rrf"]
            hit.score = item["rrf"]
            hit.retrieval_config = config
            result.append(hit)
            if len(result) >= limit:
                break
        return result
