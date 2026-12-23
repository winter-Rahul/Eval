"""PostgreSQL persistence and recent-request views for live query monitoring."""

from __future__ import annotations

import json

from .prequery import access_events_to_history


def ensure_schema(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS query_monitor_events (
            query_id text PRIMARY KEY,
            load_id text NOT NULL,
            requested_at timestamptz NOT NULL,
            actor_id text NOT NULL,
            actor_type text NOT NULL,
            end_user_id text,
            collection_id text NOT NULL,
            verdict text NOT NULL CHECK (verdict IN ('CLEAR','REVIEW','INSUFFICIENT_HISTORY')),
            labels jsonb NOT NULL,
            reasons jsonb NOT NULL,
            rules jsonb NOT NULL,
            baseline_status text NOT NULL,
            classification_ms double precision NOT NULL,
            search_status text NOT NULL DEFAULT 'pending'
                CHECK (search_status IN ('pending','success','error')),
            search_ms double precision,
            total_ms double precision,
            result_count integer,
            result_ids jsonb,
            search_error text
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS query_monitor_recent_idx ON query_monitor_events (requested_at DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS query_monitor_actor_idx ON query_monitor_events (actor_id, requested_at DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS query_monitor_collection_idx ON query_monitor_events (collection_id, requested_at DESC)")


def load_history(conn, load_id: str, before):
    """Return causally earlier access and monitored query events, without query text."""
    rows = conn.execute(
        """SELECT event_id, occurred_at, actor_id, collection_id, end_user_id, actor_type
           FROM access_events
           WHERE load_id = %s AND operation = 'query' AND occurred_at < %s
           UNION ALL
           SELECT query_id, requested_at, actor_id, collection_id, end_user_id, actor_type
           FROM query_monitor_events
           WHERE load_id = %s AND requested_at < %s
           ORDER BY 2, 1""",
        (load_id, before, load_id, before),
    ).fetchall()
    return access_events_to_history(rows)


def save_decision(conn, decision, load_id, classification_ms):
    """Persist the redacted decision before retrieval; duplicate IDs fail safely."""
    conn.execute(
        """INSERT INTO query_monitor_events
           (query_id, load_id, requested_at, actor_id, actor_type, end_user_id,
            collection_id, verdict, labels, reasons, rules, baseline_status, classification_ms)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s)""",
        (decision["query_id"], load_id, decision["timestamp"], decision["actor"],
         decision["actor_type"], decision["on_behalf_of"], decision["collection"],
         decision["verdict"], json.dumps(decision["labels"]), json.dumps(decision["reasons"]),
         json.dumps(decision["rules"]), decision["baseline_status"], classification_ms),
    )


def save_search_result(conn, query_id, *, status, search_ms, total_ms, matches=(), error=None):
    """Attach the search outcome to the previously persisted review decision."""
    result_ids = [match["record_id"] for match in matches]
    conn.execute(
        """UPDATE query_monitor_events
           SET search_status=%s, search_ms=%s, total_ms=%s, result_count=%s,
               result_ids=%s::jsonb, search_error=%s
           WHERE query_id=%s""",
        (status, search_ms, total_ms, len(result_ids), json.dumps(result_ids), error, query_id),
    )


def recent_events(conn, limit=200):
    return conn.execute(
        """SELECT query_id, requested_at, actor_id, actor_type, end_user_id,
                  collection_id, verdict, labels, reasons, baseline_status,
                  classification_ms, search_status, search_ms, total_ms,
                  result_count, result_ids, search_error
           FROM query_monitor_events ORDER BY requested_at DESC LIMIT %s""",
        (limit,),
    ).fetchall()
