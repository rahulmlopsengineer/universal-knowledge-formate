from __future__ import annotations

import json
import hashlib
import gc
import importlib.util
import struct
from collections.abc import Callable
from threading import RLock
from pathlib import Path

MODEL_ID = "Qwen/Qwen3-Embedding-0.6B"
MODEL_REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
MODEL_SHA256 = {
    "model.safetensors": "0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd",
    "tokenizer.json": "def76fb086971c7867b829c23a26261e38d9d74e02139253b38aeb9df8b4b50a",
}
QUERY_INSTRUCTION = "Instruct: Given a search query, retrieve relevant passages that answer the query\nQuery: "
_model_instance = None
_model_revision: str | None = None
_model_lock = RLock()


def load_model(revision: str | None = None):
    global _model_instance, _model_revision
    with _model_lock:
        if _model_instance is not None and (revision is None or revision == _model_revision):
            return _model_instance
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError("Semantic mode dependencies are missing. Install with: pip install -e '.[semantic]'") from exc
        from huggingface_hub import snapshot_download

        if revision not in (None, MODEL_REVISION):
            raise RuntimeError("This UKF engine only loads its pinned, verified Qwen model revision.")
        snapshot_path = snapshot_download(MODEL_ID, revision=MODEL_REVISION)
        resolved_revision = Path(snapshot_path).name
        if resolved_revision != MODEL_REVISION:
            raise RuntimeError("The model cache resolved to an unexpected revision; refusing to load it.")
        for filename, expected in MODEL_SHA256.items():
            path = Path(snapshot_path) / filename
            if not path.is_file():
                raise RuntimeError(f"Pinned model file is missing: {filename}")
            checksum = hashlib.sha256()
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    checksum.update(block)
            digest = checksum.hexdigest()
            if digest != expected:
                raise RuntimeError(f"Pinned model file failed SHA-256 validation: {filename}")
        model = SentenceTransformer(snapshot_path, trust_remote_code=False)
        _model_instance, _model_revision = model, resolved_revision
        return model


def semantic_available() -> tuple[bool, str | None]:
    try:
        import sentence_transformers  # noqa: F401
    except ImportError:
        return False, "Optional semantic dependencies are not installed. Install with: pip install -e '.[semantic]'"
    try:
        from huggingface_hub import try_to_load_from_cache
        config = try_to_load_from_cache(MODEL_ID, "config.json")
        weights = try_to_load_from_cache(MODEL_ID, "model.safetensors")
        cached = bool(config and isinstance(config, str) and weights and isinstance(weights, str))
        return cached, None if cached else "The model is not fully cached; first semantic processing downloads its model files from Hugging Face."
    except Exception:
        return False, "Model cache status could not be determined."


def delete_cached_model() -> int:
    """Remove only the pinned model snapshot from the current Hugging Face cache."""
    global _model_instance, _model_revision
    with _model_lock:
        _model_instance = None
        _model_revision = None
        gc.collect()
        try:
            from huggingface_hub import scan_cache_dir
        except ImportError as exc:
            raise RuntimeError("Install the semantic dependencies before managing the model cache.") from exc
        info = scan_cache_dir()
        matching = [revision.commit_hash for repo in info.repos if repo.repo_id == MODEL_ID
                    for revision in repo.revisions if revision.commit_hash == MODEL_REVISION]
        if not matching:
            return 0
        strategy = info.delete_revisions(*matching)
        reclaimed = strategy.expected_freed_size
        strategy.execute()
        return reclaimed


def build_embeddings(texts: list[str], chunk_ids: list[str], output_dir: Path,
                     on_model_state: Callable[..., None] | None = None) -> dict:
    if on_model_state:
        on_model_state("checking_model")
    if not importlib.util.find_spec("sentence_transformers"):
        if on_model_state:
            on_model_state("model_dependencies_missing")
        load_model()
    cached, _ = semantic_available()
    if on_model_state:
        on_model_state("loading_model" if cached else "downloading_model")
    model = load_model()
    if on_model_state:
        on_model_state("model_ready")
        on_model_state("encoding_embeddings", completed_chunks=0, total_chunks=len(texts))
    batch_size = 16
    vector_batches = []
    for start in range(0, len(texts), batch_size):
        end = min(start + batch_size, len(texts))
        vector_batches.append(model.encode(texts[start:end], batch_size=batch_size,
                                           convert_to_numpy=True, normalize_embeddings=True,
                                           show_progress_bar=False))
        if on_model_state:
            on_model_state("encoding_embeddings", completed_chunks=end, total_chunks=len(texts))
    import numpy as np
    vectors = np.concatenate(vector_batches, axis=0)
    if vectors.ndim != 2 or vectors.shape[0] != len(texts) or vectors.shape[1] < 1:
        raise RuntimeError("The embedding model returned an unexpected vector shape.")
    revision = _model_revision
    if not revision:
        raise RuntimeError("The model loaded, but its immutable revision could not be resolved; refusing to write incomplete model metadata.")
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "vectors.f32"
    with path.open("wb") as stream:
        for vector in vectors:
            stream.write(struct.pack(f"<{len(vector)}f", *[float(v) for v in vector]))
    if len(chunk_ids) != len(texts):
        raise ValueError("Every vector must have exactly one chunk ID.")
    registry = {"model_id": MODEL_ID, "revision": revision, "dimensions": int(vectors.shape[1]),
                "normalized": True, "similarity_metric": "cosine", "dtype": "float32-le",
                "vector_file": "embeddings/vectors.f32", "vector_count": len(texts), "chunk_ids": chunk_ids,
                "document_prompt": None, "query_prompt": "query" if "query" in getattr(model, "prompts", {}) else QUERY_INSTRUCTION}
    (output_dir / "registry.json").write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    return registry
