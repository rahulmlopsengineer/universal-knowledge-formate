"""Optional MCP server. Access is restricted to configured package directories."""

from __future__ import annotations

import os
from pathlib import Path

from . import UKFReader


def _allowed_roots() -> list[Path]:
    values = [item for item in os.environ.get("UKF_MCP_ALLOWED_DIRS", "").split(os.pathsep) if item.strip()]
    if not values:
        raise RuntimeError("Set UKF_MCP_ALLOWED_DIRS to one or more explicitly authorized package directories.")
    roots = [Path(value).expanduser().resolve(strict=True) for value in values]
    if any(not root.is_dir() for root in roots):
        raise RuntimeError("Every UKF_MCP_ALLOWED_DIRS entry must be an existing directory.")
    return roots


def _authorized(path_text: str) -> Path:
    requested = Path(path_text).expanduser().resolve(strict=True)
    if requested.suffix.lower() != ".ukf" or not requested.is_file():
        raise ValueError("Package must be an existing .ukf file.")
    if not any(requested.is_relative_to(root) for root in _allowed_roots()):
        raise PermissionError("Package is outside UKF_MCP_ALLOWED_DIRS.")
    return requested


def create_server():
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError("Install the optional MCP SDK with: pip install 'ukf-reader[mcp]'") from exc
    server = FastMCP("UKF local package reader")

    @server.tool(name="ukf_open_package")
    def ukf_open_package(path: str) -> dict:
        """Validate an authorized local UKF file and return package summary."""
        with UKFReader.open(_authorized(path)) as reader:
            info = reader.get_package_info()
            return {"package_id": info.package_id, "specification_version": info.specification_version,
                    "document_count": info.document_count, "page_count": info.page_count,
                    "chunk_count": info.chunk_count, "byte_size": info.byte_size, "valid": info.valid}

    @server.tool(name="ukf_get_manifest")
    def ukf_get_manifest(path: str) -> dict:
        """Return manifest metadata from an authorized package."""
        with UKFReader.open(_authorized(path)) as reader:
            return reader.get_manifest()

    @server.tool(name="ukf_list_documents")
    def ukf_list_documents(path: str) -> list[dict]:
        """List source documents and their metadata."""
        with UKFReader.open(_authorized(path)) as reader:
            return reader.list_documents()

    @server.tool(name="ukf_get_document")
    def ukf_get_document(path: str, document_id: str) -> dict | None:
        """Get one document record by identifier."""
        with UKFReader.open(_authorized(path)) as reader:
            return reader.get_document(document_id)

    @server.tool(name="ukf_get_chunks")
    def ukf_get_chunks(path: str, document_id: str | None = None,
                       offset: int = 0, limit: int = 50) -> list[dict]:
        """Get a page of chunks; limit is capped at 100."""
        with UKFReader.open(_authorized(path)) as reader:
            return reader.get_chunks(document_id, offset=max(0, offset), limit=min(100, max(1, limit)))

    @server.tool(name="ukf_search_keyword")
    def ukf_search_keyword(path: str, query: str, top_k: int = 5) -> list[dict]:
        """Search text in an authorized package and return source-page references."""
        with UKFReader.open(_authorized(path)) as reader:
            return [result.__dict__ for result in reader.search(query, top_k=min(20, max(1, top_k)))]

    @server.tool(name="ukf_search_semantic")
    def ukf_search_semantic(path: str, query_vector: list[float], top_k: int = 5) -> list[dict]:
        """Search the stored vector index with a caller-provided query vector."""
        with UKFReader.open(_authorized(path)) as reader:
            return [result.__dict__ for result in reader.search_semantic(
                query_vector, top_k=min(20, max(1, top_k)))]

    @server.tool(name="ukf_search_hybrid")
    def ukf_search_hybrid(path: str, query: str, query_vector: list[float] | None = None,
                          top_k: int = 5) -> list[dict]:
        """Fuse keyword and caller-provided compatible vector retrieval."""
        with UKFReader.open(_authorized(path)) as reader:
            return [result.__dict__ for result in reader.search(
                query, mode="hybrid", query_vector=query_vector, top_k=min(20, max(1, top_k)))]

    @server.tool(name="ukf_validate_package")
    def ukf_validate_package(path: str) -> dict:
        """Run archive, path, and checksum validation."""
        with UKFReader.open(_authorized(path)) as reader:
            return reader.validate()

    return server


def main() -> None:
    create_server().run()


if __name__ == "__main__":
    main()
