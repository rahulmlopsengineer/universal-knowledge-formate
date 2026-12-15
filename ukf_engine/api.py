from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import tempfile
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from . import __version__
from .chunking import PageText
from .converter import (CONVERSIONS, FORMATS, MAX_CONVERSION_BYTES, ConversionCancelled, compare_files,
                        compare_formats, convert_document, supported_conversions)
from .embeddings import MODEL_ID, MODEL_REVISION, QUERY_INSTRUCTION, delete_cached_model, load_model, semantic_available
from .extract import MAX_FILE_BYTES, extract_pdf, validate_pdf
from .models import ChunkingConfig, ProcessingConfig
from .packaging import create_package, validate_package
from .reader import UKFReader

MAX_FILES = 3
MAX_ACTIVE_JOBS = 1
MAX_RETAINED_JOBS = 50
MAX_PACKAGE_STORAGE = 1024 * 1024 * 1024
MAX_COMPARISON_FILE_BYTES = 20 * 1024 * 1024
CONVERSION_TTL_SECONDS = int(os.environ.get("UKF_CONVERSION_TTL_SECONDS", "3600"))
DATA_DIR = Path(os.environ.get("UKF_DATA_DIR", Path(tempfile.gettempdir()) / "ukf-local-packages"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONVERSION_DIR = DATA_DIR / "conversion-results"
CONVERSION_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="UKF Local Processing Engine", version=__version__, docs_url="/api/docs")
origins = [item.strip() for item in os.environ.get("UKF_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if item.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"],
                   allow_private_network=True)
_jobs: dict[str, dict] = {}
_conversion_jobs: dict[str, dict] = {}
_comparisons: dict[str, dict] = {}
_analytics_counts: dict[str, int] = defaultdict(int)
_v1_requests: dict[str, deque[float]] = defaultdict(deque)
_v1_rate_lock = __import__("threading").Lock()


class V1SearchRequest(BaseModel):
    package_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    query: str = Field(min_length=1, max_length=4096)
    mode: Literal["keyword", "semantic", "hybrid"] = "keyword"
    top_k: int = Field(default=10, ge=1, le=100)
    document_id: str | None = None
    section_id: str | None = None
    phrase: bool = False
    query_vector: list[float] | None = Field(default=None, max_length=4096)


class FormatComparisonRequest(BaseModel):
    formats: list[str] = Field(min_length=2, max_length=7)
    audience: Literal["general", "students", "developers", "researchers", "businesses", "ai_developers"] = "general"


class V1AnalyticsEvent(BaseModel):
    event: Literal["page_view", "tool_start", "conversion_complete", "conversion_failure", "format_comparison", "file_comparison"]
    attributes: dict[str, str] = Field(default_factory=dict, max_length=2)


class V1Error(BaseModel):
    code: str
    message: str


class V1PageResponse(BaseModel):
    items: list[dict]
    offset: int
    limit: int
    total: int


class V1SearchResponse(BaseModel):
    query: str
    mode: str
    results: list[dict]
    retrieval_config: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


@app.middleware("http")
async def api_request_limits(request, call_next):
    if request.url.path.startswith("/api/"):
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > 100 * 1024 * 1024:
            return JSONResponse(status_code=413, content={"detail": {
                "code": "request_too_large", "message": "API request bodies are limited to 100 MiB."}})
        # Only trust the socket peer. Forwarding headers are untrusted unless an
        # explicitly configured proxy is present; this local service has none.
        client_id = request.client.host if request.client else "unknown"
        bucket_id = client_id if request.url.path.startswith("/api/v1/") else f"legacy:{client_id}"
        now = time.monotonic()
        with _v1_rate_lock:
            if bucket_id not in _v1_requests and len(_v1_requests) >= 4096:
                for stale_id, stale in list(_v1_requests.items()):
                    while stale and now - stale[0] > 60:
                        stale.popleft()
                    if not stale:
                        _v1_requests.pop(stale_id, None)
                if len(_v1_requests) >= 4096:
                    return JSONResponse(status_code=429, content={"detail": {
                        "code": "rate_limit_capacity", "message": "The local API rate limiter is at capacity."}})
            bucket = _v1_requests[bucket_id]
            while bucket and now - bucket[0] > 60:
                bucket.popleft()
            if len(bucket) >= 120:
                return JSONResponse(status_code=429, content={"detail": {
                    "code": "rate_limited", "message": "Local API limit is 120 requests per minute."}})
            bucket.append(now)
    return await call_next(request)


def _package_path(package_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", package_id):
        raise HTTPException(400, "Invalid package identifier.")
    path = DATA_DIR / f"{package_id}.ukf"
    if not path.is_file():
        raise HTTPException(404, "Package was not found in this local engine.")
    return path


@app.get("/api/health")
def health():
    ocr_installed = bool(importlib.util.find_spec("paddleocr") and importlib.util.find_spec("paddle"))
    semantic_installed = bool(importlib.util.find_spec("sentence_transformers"))
    semantic_cached, semantic_message = semantic_available() if semantic_installed else (False, "Install optional semantic dependencies with pip install -e '.[semantic]'.")
    return {"status": "ready", "engine_version": __version__, "max_files": MAX_FILES,
            "max_file_bytes": MAX_FILE_BYTES, "pdf_extraction": "PyMuPDF",
            "keyword_index": "SQLite FTS5", "ocr": {"installed": ocr_installed, "provider": "PaddleOCR", "available": ocr_installed},
            "semantic": {"installed": semantic_installed, "model_id": MODEL_ID,
                         "revision": MODEL_REVISION, "license": "Apache-2.0", "download_bytes": 1_191_586_416,
                         "cached": semantic_cached, "available": semantic_installed,
                         "message": semantic_message},
            "storage": "local temporary package folder; delete from package controls"}


@app.delete("/api/model")
def remove_semantic_model():
    if any(job.get("status") in {"queued", "processing"} for job in _jobs.values()):
        raise HTTPException(409, "Wait for the active processing job to finish before removing the model.")
    if any(job.get("status") in {"queued", "processing"} and job.get("_options", {}).get("mode") == "semantic"
           for job in _conversion_jobs.values()):
        raise HTTPException(409, "Wait for semantic conversion to finish before removing the model.")
    try:
        return {"deleted": True, "reclaimed_bytes": delete_cached_model()}
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


def _job_stage(job_id: str, stage: str, status: str = "processing", **details):
    job = _jobs.get(job_id)
    if not job:
        return
    previous = job.get("stage")
    if previous and previous != stage and job.get("status") == "processing":
        job["events"].append({"stage": previous, "status": "completed"})
    job.update(stage=stage, status=status, **details)
    if (job["events"] and job["events"][-1].get("stage") == stage
            and job["events"][-1].get("status") == status):
        job["events"][-1].update(details)
    else:
        job["events"].append({"stage": stage, "status": status, **details})


async def _run_job(job_id: str, uploads: list[tuple[str, bytes]], config: ProcessingConfig, title: str | None):
    job = _jobs[job_id]
    extracted = []
    try:
        _job_stage(job_id, "extracting_text", completed_documents=0, total_documents=len(uploads))
        for index, (filename, data) in enumerate(uploads, start=1):
            if job.get("cancel_requested"):
                _job_stage(job_id, "cancelled", "cancelled")
                return
            _job_stage(job_id, "extracting_text", current_document=filename,
                       completed_documents=index - 1, total_documents=len(uploads))
            item = await run_in_threadpool(extract_pdf, filename, data, config.chunking, config.ocr,
                                           lambda stage: _job_stage(job_id, stage, current_document=filename,
                                                                    completed_documents=index - 1,
                                                                    total_documents=len(uploads)))
            extracted.append(item)
            _job_stage(job_id, "extracting_text", current_document=filename,
                       completed_documents=index, total_documents=len(uploads))
        if job.get("cancel_requested"):
            _job_stage(job_id, "cancelled", "cancelled")
            return
        if sum(path.stat().st_size for path in DATA_DIR.glob("*.ukf") if path.is_file()) > MAX_PACKAGE_STORAGE:
            raise RuntimeError("The local package folder reached its 1 GiB limit. Delete older packages and retry.")
        def on_stage(stage: str, **details):
            _job_stage(job_id, stage, **details)
        package_id, path, metadata = await run_in_threadpool(create_package, extracted, config, DATA_DIR, title, on_stage)
        if not metadata["validation"]["valid"]:
            raise RuntimeError("Validation did not pass.")
        _job_stage(job_id, "completed", "completed", result={"package_id": package_id,
                   "title": metadata["title"], "package_size": metadata["package_size"],
                   "document_count": metadata["document_count"], "chunk_count": metadata["chunk_count"],
                   "processing_mode": config.mode, "created_at": metadata["created_at"],
                   "warnings": metadata["warnings"], "validation": metadata["validation"],
                   "download_url": f"/api/packages/{package_id}/download",
                   "preview_url": f"/api/packages/{package_id}/preview"})
    except Exception as exc:
        _job_stage(job_id, "failed", "failed", error=str(exc))

@app.post("/api/jobs", status_code=202)
async def start_job(background: BackgroundTasks, files: list[UploadFile] = File(...),
                    mode: str = Form("lightweight"), ocr: bool = Form(False),
                    chunk_size: int = Form(350), chunk_overlap: int = Form(50), title: str = Form(""), storage_profile: str = Form("standard"),
                    semantic_consent: bool = Form(False)):
    for old_id in [key for key, job in _jobs.items() if job["status"] in {"completed", "failed", "cancelled"}]:
        if len(_jobs) < MAX_RETAINED_JOBS:
            break
        _jobs.pop(old_id, None)
    if len(_jobs) >= MAX_RETAINED_JOBS or sum(job["status"] in {"queued", "processing"} for job in _jobs.values()) >= MAX_ACTIVE_JOBS:
        raise HTTPException(429, "The local engine is busy or has reached its retained-job limit. Wait for the current job or restart the local engine.")
    if not 1 <= len(files) <= MAX_FILES:
        raise HTTPException(422, f"Select between 1 and {MAX_FILES} PDF files.")
    if mode not in {"lightweight", "semantic"}:
        raise HTTPException(422, "Processing mode must be lightweight or semantic.")
    if mode == "semantic" and not semantic_consent:
        raise HTTPException(422, "Explicit consent is required to download/use the local semantic model and allocate its device resources.")
    try:
        config = ProcessingConfig(mode=mode, ocr=ocr,
                                  chunking=ChunkingConfig(target_tokens=chunk_size, overlap_tokens=chunk_overlap), storage_profile=storage_profile)
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc
    collected: list[tuple[str, bytes]] = []
    seen: set[str] = set()
    for upload in files:
        filename = Path(upload.filename or "document.pdf").name
        if filename.casefold() in seen:
            raise HTTPException(422, f"Duplicate filename: {filename}")
        seen.add(filename.casefold())
        if upload.content_type not in {"application/pdf", "application/octet-stream", None}:
            raise HTTPException(415, f"{filename}: MIME type must be application/pdf.")
        data = await upload.read(MAX_FILE_BYTES + 1)
        await upload.close()
        try:
            validate_pdf(filename, data)
        except ValueError as exc:
            raise HTTPException(422, f"{filename}: {exc}") from exc
        collected.append((filename, data))
    job_id = uuid.uuid4().hex
    _jobs[job_id] = {"job_id": job_id, "status": "queued", "stage": "queued", "events": [{"stage": "queued", "status": "queued"}],
                     "completed_documents": 0, "total_documents": len(collected), "current_document": None,
                     "result": None, "error": None, "cancel_requested": False}
    background.add_task(_run_job, job_id, collected, config, title.strip() or None)
    return {"job_id": job_id, "status_url": f"/api/jobs/{job_id}"}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id) or job_id not in _jobs:
        raise HTTPException(404, "Processing job was not found in this local engine.")
    return {key: value for key, value in _jobs[job_id].items() if key not in {"cancel_requested"}}


@app.delete("/api/jobs/{job_id}")
def cancel_job(job_id: str):
    if not re.fullmatch(r"[a-f0-9]{32}", job_id) or job_id not in _jobs:
        raise HTTPException(404, "Processing job was not found in this local engine.")
    job = _jobs[job_id]
    if job["status"] in {"completed", "failed", "cancelled"}:
        raise HTTPException(409, "This job has already finished.")
    if job.get("stage") in {"generating_embeddings", "indexing", "packaging", "validating"}:
        raise HTTPException(409, "Cancellation is only supported before package generation starts.")
    job["cancel_requested"] = True
    return {"cancel_requested": True}


@app.post("/api/packages")
async def process_package(files: list[UploadFile] = File(...), mode: str = Form("lightweight"),
                          ocr: bool = Form(False), chunk_size: int = Form(350),
                          chunk_overlap: int = Form(50), title: str = Form(""), storage_profile: str = Form("standard"),
                          semantic_consent: bool = Form(False)):
    if not 1 <= len(files) <= MAX_FILES:
        raise HTTPException(422, f"Select between 1 and {MAX_FILES} PDF files.")
    if mode not in {"lightweight", "semantic"}:
        raise HTTPException(422, "Processing mode must be lightweight or semantic.")
    if mode == "semantic" and not semantic_consent:
        raise HTTPException(422, "Explicit consent is required to download/use the local semantic model and allocate its device resources.")
    try:
        config = ProcessingConfig(mode=mode, ocr=ocr,
                                  chunking=ChunkingConfig(target_tokens=chunk_size, overlap_tokens=chunk_overlap), storage_profile=storage_profile)
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc
    extracted = []
    seen: set[str] = set()
    for upload in files:
        filename = Path(upload.filename or "document.pdf").name
        if filename.casefold() in seen:
            raise HTTPException(422, f"Duplicate filename: {filename}")
        seen.add(filename.casefold())
        if upload.content_type not in {"application/pdf", "application/octet-stream", None}:
            raise HTTPException(415, f"{filename}: MIME type must be application/pdf.")
        data = await upload.read(MAX_FILE_BYTES + 1)
        try:
            validate_pdf(filename, data)
            item = await run_in_threadpool(extract_pdf, filename, data, config.chunking, ocr)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(422, f"{filename}: {exc}") from exc
        finally:
            await upload.close()
        extracted.append(item)
    try:
        package_id, path, metadata = await run_in_threadpool(create_package, extracted, config, DATA_DIR, title.strip() or None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"Package generation failed: {exc}") from exc
    return {"package_id": package_id, "title": metadata["title"], "package_size": metadata["package_size"],
            "document_count": metadata["document_count"], "chunk_count": metadata["chunk_count"],
            "processing_mode": mode, "created_at": metadata["created_at"],
            "warnings": metadata["warnings"], "validation": metadata["validation"],
            "download_url": f"/api/packages/{package_id}/download",
            "preview_url": f"/api/packages/{package_id}/preview"}


@app.get("/api/packages/{package_id}/preview")
def package_preview(package_id: str):
    path = _package_path(package_id)
    reader = UKFReader(path)
    return {"manifest": reader.manifest.model_dump(mode="json"),
            "documents": [item.model_dump(mode="json") for item in reader.documents],
            "pages": [item.model_dump(mode="json") for item in reader.pages],
            "chunks": [item.model_dump(mode="json") for item in reader.chunks],
            "package_size": path.stat().st_size}


@app.get("/api/packages/{package_id}/search")
def package_search(package_id: str, q: str, limit: int = 20, document_id: str | None = None, phrase: bool = False, section_id: str | None = None):
    if len(q) > 500:
        raise HTTPException(422, "Search query is limited to 500 characters.")
    reader = UKFReader(_package_path(package_id))
    try:
        hits = reader.search(q, limit=limit, document_id=document_id, phrase=phrase, section_id=section_id)
    except Exception as exc:
        raise HTTPException(422, f"Search query failed: {exc}") from exc
    return {"query": q, "mode": "keyword", "results": [hit.model_dump() for hit in hits]}


@app.get("/api/packages/{package_id}/search/semantic")
def package_semantic_search(package_id: str, q: str, limit: int = 10):
    reader = UKFReader(_package_path(package_id))
    if not reader._registry:
        raise HTTPException(409, "This package has no semantic index.")
    if reader._registry.get("model_id") != MODEL_ID:
        raise HTTPException(409, "This engine version does not include a compatible adapter for the package embedding model.")
    try:
        model = load_model(reader._registry["revision"])
        if reader._registry.get("query_prompt") == "query" and "query" in getattr(model, "prompts", {}):
            encoded = model.encode([q], prompt_name="query", convert_to_numpy=True,
                                   normalize_embeddings=True, show_progress_bar=False)
        else:
            instruction = reader._registry.get("query_prompt") or QUERY_INSTRUCTION
            encoded = model.encode([instruction + q], convert_to_numpy=True,
                                   normalize_embeddings=True, show_progress_bar=False)
        query_vector = encoded[0].tolist()
        results = reader.semantic_search(query_vector, limit=limit)
    except ImportError as exc:
        raise HTTPException(503, "Semantic search dependencies are not installed on this computer.") from exc
    except Exception as exc:
        raise HTTPException(422, f"Semantic search failed: {exc}") from exc
    return {"query": q, "mode": "semantic", "results": results}


@app.get("/api/packages/{package_id}/search/hybrid")
def package_hybrid_search(package_id: str, q: str, limit: int = 10,
                          document_id: str | None = None, section_id: str | None = None,
                          phrase: bool = False):
    if len(q) > 500:
        raise HTTPException(422, "Search query is limited to 500 characters.")
    reader = UKFReader(_package_path(package_id))
    query_vector = None
    warnings = []
    if q.strip() and reader._registry and reader._registry.get("model_id") == MODEL_ID:
        try:
            model = load_model(reader._registry["revision"])
            if reader._registry.get("query_prompt") == "query" and "query" in getattr(model, "prompts", {}):
                encoded = model.encode([q], prompt_name="query", convert_to_numpy=True,
                                       normalize_embeddings=True, show_progress_bar=False)
            else:
                instruction = reader._registry.get("query_prompt") or QUERY_INSTRUCTION
                encoded = model.encode([instruction + q], convert_to_numpy=True,
                                       normalize_embeddings=True, show_progress_bar=False)
            query_vector = encoded[0].tolist()
        except Exception as exc:
            warnings.append("Vector retrieval was unavailable; lexical results are shown: " + str(exc))
    elif reader._registry:
        warnings.append("This package uses an unsupported embedding model; lexical results are shown.")
    results = reader.hybrid_search(q, query_vector, limit, document_id, section_id, phrase)
    vector_used = bool(results and results[0].retrieval_config.get("vector_used"))
    return {"query": q, "mode": "hybrid" if vector_used else "lexical_fallback",
            "results": [hit.model_dump(mode="json") for hit in results],
            "retrieval_config": results[0].retrieval_config if results else
                                {"method": "reciprocal-rank-fusion", "vector_used": False},
            "warnings": warnings}

@app.get("/api/packages/{package_id}/validate")
def package_validate(package_id: str):
    return validate_package(_package_path(package_id)).model_dump()


@app.get("/api/packages/{package_id}/download")
def package_download(package_id: str):
    path = _package_path(package_id)
    report = validate_package(path)
    if not report.valid:
        raise HTTPException(409, "Package validation failed; download is disabled.")
    return FileResponse(path, filename=f"{report.package_id}.ukf", media_type="application/zip")


@app.delete("/api/packages/{package_id}")
def package_delete(package_id: str):
    path = _package_path(package_id)
    path.unlink()
    return {"deleted": True, "package_id": package_id}


# Versioned local developer API. It reads only package IDs from DATA_DIR and
# stays behind the same loopback-only listener as the UI API.
@app.get("/api/v1/packages/{package_id}")
def v1_package_info(package_id: str):
    try:
        reader = UKFReader(_package_path(package_id))
        return reader.get_package_info()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, {"code": "invalid_package", "message": str(exc)}) from exc


@app.post("/api/v1/packages/validate")
async def v1_validate_upload(package: UploadFile = File(...)):
    if not package.filename or not package.filename.lower().endswith(".ukf"):
        raise HTTPException(422, {"code": "invalid_file_type", "message": "Upload a .ukf archive."})
    data = await package.read(100 * 1024 * 1024 + 1)
    await package.close()
    if len(data) > 100 * 1024 * 1024:
        raise HTTPException(413, {"code": "request_too_large", "message": "Package uploads are limited to 100 MiB."})
    try:
        with tempfile.TemporaryDirectory(prefix="ukf-v1-validate-") as directory:
            path = Path(directory) / "upload.ukf"
            path.write_bytes(data)
            return validate_package(path).model_dump(mode="json")
    except Exception as exc:
        raise HTTPException(422, {"code": "invalid_package", "message": str(exc)}) from exc


@app.get("/api/v1/packages/{package_id}/manifest")
def v1_manifest(package_id: str):
    return UKFReader(_package_path(package_id)).manifest.model_dump(mode="json")


@app.get("/api/v1/packages/{package_id}/documents", response_model=V1PageResponse)
def v1_documents(package_id: str, offset: int = 0, limit: int = 100):
    reader = UKFReader(_package_path(package_id))
    limit = max(1, min(limit, 500))
    rows = reader.documents[max(0, offset):max(0, offset) + limit]
    return {"items": [row.model_dump(mode="json") for row in rows],
            "offset": max(0, offset), "limit": limit, "total": len(reader.documents)}


@app.get("/api/v1/packages/{package_id}/documents/{document_id}")
def v1_document(package_id: str, document_id: str):
    reader = UKFReader(_package_path(package_id))
    document = next((item for item in reader.documents if item.document_id == document_id), None)
    if document is None:
        raise HTTPException(404, {"code": "document_not_found", "message": "Document not found."})
    return {"document": document.model_dump(mode="json"),
            "source_reference": next((row for row in reader.manifest.source_documents
                                      if row.document_id == document_id), None)}


@app.get("/api/v1/packages/{package_id}/chunks", response_model=V1PageResponse)
def v1_chunks(package_id: str, offset: int = 0, limit: int = 100,
              document_id: str | None = None, section_id: str | None = None):
    reader = UKFReader(_package_path(package_id))
    rows = [item for item in reader.chunks
            if (not document_id or item.document_id == document_id)
            and (not section_id or item.parent_section_id == section_id)]
    offset = max(0, offset)
    limit = max(1, min(limit, 500))
    return {"items": [row.model_dump(mode="json") for row in rows[offset:offset + limit]],
            "offset": offset, "limit": limit, "total": len(rows)}


def _v1_search(request: V1SearchRequest, mode: str):
    reader = UKFReader(_package_path(request.package_id))
    try:
        if mode == "keyword":
            hits = reader.search(request.query, request.top_k, request.document_id,
                                 request.phrase, request.section_id)
            actual_mode = "keyword"
        elif mode == "semantic":
            if request.query_vector is None:
                raise HTTPException(422, {"code": "query_vector_required",
                                          "message": "Provide query_vector for semantic search; the API does not download models."})
            hits = [hit for hit in reader.semantic_search(request.query_vector, request.top_k)
                    if (not request.document_id or hit.document_id == request.document_id)
                    and (not request.section_id or hit.section_id == request.section_id)]
            actual_mode = "semantic"
        else:
            hits = reader.hybrid_search(request.query, request.query_vector, request.top_k,
                                        request.document_id, request.section_id, request.phrase)
            actual_mode = "hybrid" if hits and hits[0].retrieval_config.get("vector_used") else "lexical_fallback"
        return {"query": request.query, "mode": actual_mode,
                "results": [hit.model_dump(mode="json") for hit in hits],
                "retrieval_config": hits[0].retrieval_config if mode == "hybrid" and hits else {},
                "warnings": (["No compatible vector index/query vector; returned lexical results."]
                             if mode == "hybrid" and (not hits or not hits[0].retrieval_config.get("vector_used")) else [])}
    except HTTPException:
        raise
    except RuntimeError as exc:
        if mode == "semantic":
            raise HTTPException(409, {"code": "semantic_index_unavailable", "message": str(exc)}) from exc
        raise HTTPException(422, {"code": "search_failed", "message": str(exc)}) from exc
    except Exception as exc:
        raise HTTPException(422, {"code": "search_failed", "message": str(exc)}) from exc


@app.post("/api/v1/search", response_model=V1SearchResponse)
def v1_search(request: V1SearchRequest):
    return _v1_search(request, request.mode)


@app.post("/api/v1/search/keyword", response_model=V1SearchResponse)
def v1_search_keyword(request: V1SearchRequest):
    return _v1_search(request, "keyword")


@app.post("/api/v1/search/semantic", response_model=V1SearchResponse)
def v1_search_semantic(request: V1SearchRequest):
    return _v1_search(request, "semantic")


@app.post("/api/v1/search/hybrid", response_model=V1SearchResponse)
def v1_search_hybrid(request: V1SearchRequest):
    return _v1_search(request, "hybrid")


def _prune_conversion_data() -> None:
    expires_before = datetime.now(timezone.utc) - timedelta(seconds=CONVERSION_TTL_SECONDS)
    for table in (_conversion_jobs, _comparisons):
        for key, item in list(table.items()):
            if datetime.fromisoformat(item["created_at"]) < expires_before:
                if table is _conversion_jobs:
                    folder = (CONVERSION_DIR / key).resolve()
                    if folder.parent == CONVERSION_DIR.resolve() and folder.exists():
                        shutil.rmtree(folder, ignore_errors=True)
                table.pop(key, None)


async def _run_conversion(job_id: str, filename: str, data: bytes, target_format: str, options: dict) -> None:
    job = _conversion_jobs.get(job_id)
    if not job or job["status"] == "cancelled":
        return
    job.update(status="processing", stage="validating", events=[])
    def on_stage(stage: str) -> None:
        current = _conversion_jobs.get(job_id)
        if current is not None:
            if current.get("cancel_requested"):
                raise ConversionCancelled("Conversion cancellation requested.")
            current.update(status="processing", stage=stage)
            current["events"].append({"stage": stage, "at": datetime.now(timezone.utc).isoformat()})
    output_dir = CONVERSION_DIR / job_id
    try:
        result = await run_in_threadpool(convert_document, filename, data, target_format, output_dir, options, on_stage)
        job.update(status="completed", stage="ready", result={
            "original_filename": Path(filename).name, "original_size": len(data),
            "output_filename": result["output_filename"],
            "output_size": Path(result["output_path"]).stat().st_size,
            "content_type": result["content_type"], "warnings": result["warnings"],
            "metrics": result["metrics"], "source_format": result["source_format"],
            "target_format": result["target_format"], "download_url": f"/api/v1/conversions/{job_id}/download"},
            _output_path=result["output_path"])
    except ConversionCancelled:
        if output_dir.exists() and output_dir.parent.resolve() == CONVERSION_DIR.resolve():
            shutil.rmtree(output_dir, ignore_errors=True)
        job.update(status="cancelled", stage="cancelled", error=None)
    except ValueError as exc:
        if output_dir.exists() and output_dir.parent.resolve() == CONVERSION_DIR.resolve():
            shutil.rmtree(output_dir, ignore_errors=True)
        job.update(status="failed", stage="failed", error={"code": "conversion_invalid", "message": str(exc)})
    except Exception as exc:
        if output_dir.exists() and output_dir.parent.resolve() == CONVERSION_DIR.resolve():
            shutil.rmtree(output_dir, ignore_errors=True)
        job.update(status="failed", stage="failed", error={"code": "conversion_failed", "message": str(exc)})


@app.get("/api/v1/conversions/supported")
def v1_supported_conversions():
    return {"items": supported_conversions(), "maximum_input_bytes": MAX_CONVERSION_BYTES,
            "temporary_retention_seconds": CONVERSION_TTL_SECONDS}


@app.post("/api/v1/conversions", status_code=202)
async def v1_create_conversion(background: BackgroundTasks, file: UploadFile = File(...),
                               target_format: str = Form(...), settings: str = Form("{}"),
                               semantic_consent: bool = Form(False)):
    _prune_conversion_data()
    filename = Path(file.filename or "").name
    if not filename:
        raise HTTPException(422, {"code": "filename_required", "message": "A filename with a supported extension is required."})
    data = await file.read(MAX_CONVERSION_BYTES + 1)
    await file.close()
    if len(data) > MAX_CONVERSION_BYTES:
        raise HTTPException(413, {"code": "input_too_large", "message": "Conversion inputs are limited to 20 MiB."})
    if len(_conversion_jobs) >= 100:
        raise HTTPException(429, {"code": "job_limit", "message": "The local conversion queue is full; retry later."})
    try:
        options = json.loads(settings)
        if not isinstance(options, dict):
            raise ValueError("settings must be a JSON object")
        if len(settings) > 16_384:
            raise ValueError("settings JSON is too large")
        is_semantic_ukf = target_format.lower().lstrip(".") == "ukf" and options.get("mode") == "semantic"
        if is_semantic_ukf and not semantic_consent:
            raise HTTPException(422, {"code": "semantic_consent_required", "message": "Explicit consent is required to download/use the local semantic model and allocate its device resources."})
        source = Path(filename).suffix.lower().lstrip(".")
        source = {"markdown": "md", "jpeg": "jpg"}.get(source, source)
        if (source, target_format.lower().lstrip(".")) not in CONVERSIONS:
            raise ValueError(f"Conversion {source.upper()} → {target_format.upper()} is unavailable.")
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(422, {"code": "unsupported_conversion", "message": str(exc)}) from exc
    job_id = uuid.uuid4().hex
    _conversion_jobs[job_id] = {"job_id": job_id, "status": "queued", "stage": "queued",
                                "created_at": datetime.now(timezone.utc).isoformat(),
                                "result": None, "error": None, "_options": options,
                                "target_format": target_format.lower().lstrip(".")}
    background.add_task(_run_conversion, job_id, filename, data, target_format, options)
    return {"job_id": job_id, "status": "queued", "status_url": f"/api/v1/conversions/{job_id}"}


def _conversion_job(job_id: str) -> dict:
    _prune_conversion_data()
    if not re.fullmatch(r"[a-f0-9]{32}", job_id) or job_id not in _conversion_jobs:
        raise HTTPException(404, {"code": "conversion_not_found", "message": "Conversion job was not found or has expired."})
    return _conversion_jobs[job_id]


@app.get("/api/v1/conversions/{job_id}")
def v1_conversion_status(job_id: str):
    job = _conversion_job(job_id)
    return {key: value for key, value in job.items() if not key.startswith("_")}


@app.get("/api/v1/conversions/{job_id}/download")
def v1_conversion_download(job_id: str):
    job = _conversion_job(job_id)
    if job["status"] != "completed" or not job.get("_output_path"):
        raise HTTPException(409, {"code": "conversion_not_ready", "message": "The conversion is not ready to download."})
    output = Path(job["_output_path"]).resolve()
    if output.parent != (CONVERSION_DIR / job_id).resolve() or not output.is_file():
        raise HTTPException(410, {"code": "conversion_expired", "message": "The conversion output is no longer available."})
    return FileResponse(output, filename=job["result"]["output_filename"],
                        media_type=job["result"]["content_type"])


@app.delete("/api/v1/conversions/{job_id}")
def v1_delete_conversion(job_id: str):
    job = _conversion_job(job_id)
    if job["status"] == "queued":
        job.update(status="cancelled", stage="cancelled", error=None)
        return {"deleted": False, "cancel_requested": True, "job_id": job_id}
    if job["status"] == "processing":
        job["cancel_requested"] = True
        return {"deleted": False, "cancel_requested": True, "job_id": job_id}
    folder = (CONVERSION_DIR / job_id).resolve()
    if folder.parent == CONVERSION_DIR.resolve() and folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    _conversion_jobs.pop(job_id, None)
    return {"deleted": True, "job_id": job_id}


@app.post("/api/v1/comparisons/formats")
def v1_compare_formats(request: FormatComparisonRequest):
    try:
        return compare_formats(request.formats, request.audience)
    except ValueError as exc:
        raise HTTPException(422, {"code": "invalid_format_selection", "message": str(exc)}) from exc


@app.post("/api/v1/comparisons/files", status_code=201)
async def v1_compare_files(left_file: UploadFile = File(...), right_file: UploadFile = File(...)):
    _prune_conversion_data()
    left_name, right_name = Path(left_file.filename or "left").name, Path(right_file.filename or "right").name
    left = await left_file.read(MAX_COMPARISON_FILE_BYTES + 1)
    right = await right_file.read(MAX_COMPARISON_FILE_BYTES + 1)
    await left_file.close(); await right_file.close()
    if len(left) > MAX_COMPARISON_FILE_BYTES or len(right) > MAX_COMPARISON_FILE_BYTES:
        raise HTTPException(413, {"code": "comparison_input_too_large", "message": "Each file is limited to 20 MiB."})
    try:
        report = await run_in_threadpool(compare_files, left_name, left, right_name, right)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(422, {"code": "comparison_failed", "message": str(exc)}) from exc
    comparison_id = uuid.uuid4().hex
    record = {"comparison_id": comparison_id, "status": "completed",
              "created_at": datetime.now(timezone.utc).isoformat(), "report": report}
    _comparisons[comparison_id] = record
    return {"comparison_id": comparison_id, "status": "completed", "report": report}


@app.get("/api/v1/comparisons/{comparison_id}")
def v1_comparison_status(comparison_id: str):
    _prune_conversion_data()
    if not re.fullmatch(r"[a-f0-9]{32}", comparison_id) or comparison_id not in _comparisons:
        raise HTTPException(404, {"code": "comparison_not_found", "message": "Comparison was not found or has expired."})
    item = _comparisons[comparison_id]
    return {key: value for key, value in item.items() if key != "report"}


@app.get("/api/v1/comparisons/{comparison_id}/report")
def v1_comparison_report(comparison_id: str):
    _prune_conversion_data()
    if not re.fullmatch(r"[a-f0-9]{32}", comparison_id) or comparison_id not in _comparisons:
        raise HTTPException(404, {"code": "comparison_not_found", "message": "Comparison was not found or has expired."})
    return _comparisons[comparison_id]["report"]


@app.get("/api/v1/formats")
def v1_formats():
    return {"items": [{"id": key, **value,
                        "conversions": [row.target for row in CONVERSIONS.values() if row.source == key]}
                       for key, value in FORMATS.items()]}


@app.get("/api/v1/formats/{format_id}")
def v1_format(format_id: str):
    key = format_id.lower().lstrip(".")
    if key not in FORMATS:
        raise HTTPException(404, {"code": "format_not_found", "message": "Unknown format identifier."})
    return {"id": key, **FORMATS[key], "conversions": [row.target for row in CONVERSIONS.values() if row.source == key]}


@app.get("/api/v1/formats/{format_id}/conversions")
def v1_format_conversions(format_id: str):
    key = format_id.lower().lstrip(".")
    if key not in FORMATS:
        raise HTTPException(404, {"code": "format_not_found", "message": "Unknown format identifier."})
    return {"format": key, "items": [row for row in supported_conversions() if row["source"] == key]}


@app.post("/api/v1/analytics/events", status_code=202)
def v1_analytics_event(event: V1AnalyticsEvent):
    # Aggregate only allowlisted event and format labels in memory. No filenames,
    # paths, document text, IP address or persistent identifier is retained.
    allowed_formats = set(FORMATS) | {"png", "jpg"}
    normalized = {}
    for key, value in event.attributes.items():
        if key not in {"format", "formats"}:
            continue
        identifiers = re.findall(r"[a-z0-9]+", value.lower())
        if identifiers and len(identifiers) <= 7 and all(item in allowed_formats for item in identifiers):
            normalized[key] = "-".join(identifiers)
    detail = normalized.get("format", normalized.get("formats", ""))
    key = event.event + (":" + detail if detail else "")
    _analytics_counts[key] += 1
    return {"accepted": True}
