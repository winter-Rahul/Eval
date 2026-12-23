"""Local semantic search index, isolated from the analytics embeddings."""

from __future__ import annotations

import json
import os
from pathlib import Path

import psycopg
from fastembed import TextEmbedding

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
DIMENSIONS = 384


def connect(password: str) -> psycopg.Connection:
    if not password:
        raise ValueError("Database password is required")
    return psycopg.connect(
        host=os.environ.get("PGVECTOR_DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("PGVECTOR_DB_PORT", "5432")),
        dbname=os.environ.get("PGVECTOR_DB_NAME", "vector_analytics"),
        user=os.environ.get("PGVECTOR_DB_USER", "vector_analytics"),
        password=password,
        connect_timeout=10,
    )


def model() -> TextEmbedding:
    return TextEmbedding(model_name=MODEL_ID,
                         cache_dir=str(Path(__file__).resolve().parents[1] / "out" / "model-cache"))


def index_status(run_id: str, password: str) -> tuple[int, int]:
    with connect(password) as conn, conn.cursor() as cur:
        total = cur.execute(
            "SELECT count(*) FROM records WHERE load_id = %s AND nullif(btrim(content), '') IS NOT NULL",
            (run_id,),
        ).fetchone()[0]
        exists = cur.execute("SELECT to_regclass('public.preview_search_embeddings')").fetchone()[0]
        indexed = 0
        if exists:
            indexed = cur.execute(
                "SELECT count(*) FROM preview_search_embeddings WHERE load_id = %s AND model_id = %s",
                (run_id, MODEL_ID),
            ).fetchone()[0]
        return total, indexed


def build_index(run_id: str, password: str, encoder: TextEmbedding, progress=None) -> int:
    with connect(password) as conn, conn.cursor() as cur:
        cur.execute(
            """CREATE TABLE IF NOT EXISTS preview_search_embeddings (
                load_id text NOT NULL,
                model_id text NOT NULL,
                collection_id text NOT NULL,
                record_id text NOT NULL,
                embedding vector(384) NOT NULL,
                PRIMARY KEY (load_id, model_id, collection_id, record_id)
            )"""
        )
        rows = cur.execute(
            """SELECT collection_id, record_id, content FROM records
               WHERE load_id = %s AND nullif(btrim(content), '') IS NOT NULL
               ORDER BY collection_id, record_id""",
            (run_id,),
        ).fetchall()
        if not rows:
            raise ValueError("No text records from the saved run remain in this database")
        for start in range(0, len(rows), 64):
            batch = rows[start:start + 64]
            vectors = list(encoder.embed([row[2] for row in batch]))
            cur.executemany(
                """INSERT INTO preview_search_embeddings
                   (load_id, model_id, collection_id, record_id, embedding)
                   VALUES (%s, %s, %s, %s, %s::vector)
                   ON CONFLICT (load_id, model_id, collection_id, record_id)
                   DO UPDATE SET embedding = EXCLUDED.embedding""",
                [(run_id, MODEL_ID, row[0], row[1], json.dumps(vector.tolist()))
                 for row, vector in zip(batch, vectors)],
            )
            if progress:
                progress(min(start + len(batch), len(rows)), len(rows))
        conn.commit()
        return len(rows)


def search(run_id: str, password: str, collection: str, text: str,
           encoder: TextEmbedding, limit=5, query_vector=None) -> list[dict]:
    vector = next(encoder.embed([text])) if query_vector is None else query_vector
    with connect(password) as conn, conn.cursor() as cur:
        rows = cur.execute(
            """SELECT r.record_id, r.content,
                      1 - (s.embedding <=> %s::vector) AS similarity
               FROM preview_search_embeddings s
               JOIN records r ON r.collection_id = s.collection_id
                             AND r.record_id = s.record_id AND r.load_id = s.load_id
               WHERE s.load_id = %s AND s.model_id = %s AND s.collection_id = %s
               ORDER BY s.embedding <=> %s::vector
               LIMIT %s""",
            (json.dumps(vector.tolist()), run_id, MODEL_ID, collection,
             json.dumps(vector.tolist()), limit),
        ).fetchall()
    return [{"record_id": row[0], "text": row[1], "similarity": round(float(row[2]), 3)}
            for row in rows]
