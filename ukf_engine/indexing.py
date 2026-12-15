from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Iterable

from .models import ChunkRecord, DocumentRecord, SearchHit


def build_fts_index(path: Path, chunks: Iterable[ChunkRecord], documents: dict[str, DocumentRecord]) -> None:
    with closing(sqlite3.connect(path)) as db:
        with db:
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("CREATE VIRTUAL TABLE chunks_fts USING fts5(content, chunk_id UNINDEXED, document_id UNINDEXED, parent_section_id UNINDEXED, page_start UNINDEXED, page_end UNINDEXED, heading_path UNINDEXED, tokenize='unicode61 remove_diacritics 2')")
            db.execute("CREATE TABLE index_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("INSERT INTO index_metadata VALUES ('engine', 'SQLite FTS5')")
            db.execute("INSERT INTO index_metadata VALUES ('schema', 'ukf-fts-v2')")
            for chunk in chunks:
                db.execute("INSERT INTO chunks_fts(content, chunk_id, document_id, parent_section_id, page_start, page_end, heading_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (chunk.content, chunk.chunk_id, chunk.document_id, chunk.parent_section_id or "",
                            chunk.page_start, chunk.page_end, " / ".join(chunk.heading_path)))
            db.commit()


def search_fts(path: Path, query: str, documents: dict[str, DocumentRecord], limit: int = 20,
               document_id: str | None = None, phrase: bool = False,
               section_id: str | None = None) -> list[SearchHit]:
    terms = [part.replace('"', '""') for part in query.strip().split() if part]
    if not terms:
        return []
    fts_query = '"' + " ".join(terms) + '"' if phrase else " AND ".join(f'"{term}"' for term in terms)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        columns = {row["name"] for row in db.execute("PRAGMA table_info(chunks_fts)")}
        section_expression = "parent_section_id" if "parent_section_id" in columns else "'' AS parent_section_id"
        sql = ("SELECT chunk_id, document_id, " + section_expression
               + ", page_start, page_end, snippet(chunks_fts, 0, '<mark>', '</mark>', ' … ', 18) AS excerpt, "
               + "bm25(chunks_fts) AS rank FROM chunks_fts WHERE chunks_fts MATCH ?")
        params: list[object] = [fts_query]
        if document_id:
            sql += " AND document_id = ?"
            params.append(document_id)
        if section_id and "parent_section_id" in columns:
            sql += " AND parent_section_id = ?"
            params.append(section_id)
        sql += " ORDER BY rank LIMIT ?"
        params.append(max(1, min(limit, 500)))
        try:
            rows = db.execute(sql, params).fetchall()
        except sqlite3.OperationalError as exc:
            if "fts5" in str(exc).lower() or "syntax" in str(exc).lower():
                return []
            raise
    result = []
    for rank, row in enumerate(rows, start=1):
        doc = documents.get(row["document_id"])
        result.append(SearchHit(chunk_id=row["chunk_id"], document_id=row["document_id"],
                                document_name=doc.filename if doc else "Unknown document",
                                page_start=int(row["page_start"]), page_end=int(row["page_end"]),
                                snippet=row["excerpt"], score=-float(row["rank"]),
                                section_id=row["parent_section_id"] or None,
                                lexical_rank=rank, lexical_score=-float(row["rank"])))
    return result