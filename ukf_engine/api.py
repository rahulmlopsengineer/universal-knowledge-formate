from __future__ import annotations

import importlib.util
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from . import __version__
from .chunking import PageText
from .embeddings import MODEL_ID, QUERY_INSTRUCTION, load_model, semantic_available
from .extract import MAX_FILE_BYTES, extract_pdf, validate_pdf
from .models import ChunkingConfig, ProcessingConfig
from .packaging import create_package, validate_package
from .reader import UKFReader

MAX_FILES = 3
MAX_ACTIVE_JOBS = 1
MAX_RETAINED_JOBS = 50
MAX_PACKAGE_STORAGE = 1024 * 1024 * 1024
DATA_DIR = Path(os.environ.get("UKF_DATA_DIR", Path(tempfile.gettempdir()) / "ukf-local-packages"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="UKF Local Processing Engine", version=__version__, docs_url="/api/docs")
origins = [item.strip() for item in os.environ.get("UKF_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if item.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"])
_jobs: dict[str, dict] = {}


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
                         "cached": semantic_cached, "available": semantic_installed,
                         "message": semantic_message},
            "storage": "local temporary package folder; delete from package controls"}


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
                    chunk_size: int = Form(350), chunk_overlap: int = Form(50), title: str = Form(""), storage_profile: str = Form("standard")):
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
                          chunk_overlap: int = Form(50), title: str = Form(""), storage_profile: str = Form("standard")):
    if not 1 <= len(files) <= MAX_FILES:
        raise HTTPException(422, f"Select between 1 and {MAX_FILES} PDF files.")
    if mode not in {"lightweight", "semantic"}:
        raise HTTPException(422, "Processing mode must be lightweight or semantic.")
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
