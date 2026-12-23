"""Local pgvector analytics and semantic-search interface."""

from __future__ import annotations

import json
import os
from time import perf_counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import streamlit as st
import streamlit.components.v1 as components
import psycopg

PROJECT = Path(__file__).resolve().parent
OUT = PROJECT / "out"

from vdbanalytics.inputs import InputError  # noqa: E402
from vdbanalytics.prequery import classify_query, load_detectors, load_query_policy
from vdbanalytics.query_monitor import ensure_schema, load_history, recent_events, save_decision, save_search_result
from vdbanalytics.semantic import build_prototypes, semantic_matches as find_semantic_matches
from vdbanalytics.search import MODEL_ID, build_index, connect, index_status, model, search
from vdbanalytics.load import load
from vdbanalytics.analyze import analyze
from vdbanalytics.report import render
from vdbanalytics.dashboard import report as build_dashboard


@contextmanager
def database_password(password):
    previous = os.environ.get("PGVECTOR_DB_PASSWORD")
    os.environ["PGVECTOR_DB_PASSWORD"] = password
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("PGVECTOR_DB_PASSWORD", None)
        else:
            os.environ["PGVECTOR_DB_PASSWORD"] = previous


@st.cache_resource(show_spinner="Loading local embedding model...")
def get_model():
    return model()


@st.cache_resource(show_spinner="Preparing local semantic review examples...")
def get_semantic_prototypes():
    policy = load_query_policy(PROJECT / "metrics.yaml")
    return build_prototypes(get_model(), policy["semantic"])


def read_json(name: str):
    path = DEMO / name
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else None


st.set_page_config(page_title="Query Monitor · pgvector", layout="wide")
st.title("Query monitoring and review")
st.caption("Explainable checks run before retrieval; saved data analytics support the live monitor.")

saved = sorted(p for p in OUT.iterdir() if p.is_dir() and (p / "load-summary.json").is_file())
default = next((i for i, p in enumerate(saved) if p.name == "mentor-demo"), 0)
DEMO = st.selectbox("Saved run", saved, index=default, format_func=lambda p: p.name) if saved else OUT / "app-run"
password = st.text_input("Local PostgreSQL password", type="password",
                         help="Used for local database calls and never written to a file.")

summary = read_json("load-summary.json")
scorecard = read_json("scorecard.json")

setup_tab, overview, query_tab, monitor_tab, dashboard_tab = st.tabs(
    ["Load and analyze", "Overview", "Classify and search", "Query monitor", "Data dashboard"])

with setup_tab:
    records_path = st.text_input("Records JSONL path", value="data/standard_seed42/records.jsonl")
    events_path = st.text_input("Access events JSONL path", value="data/standard_seed42/access_log.jsonl")
    output_path = st.text_input("Output folder for new run", value="out/app-run")
    if st.button("Load data", disabled=not password):
        target = (PROJECT / output_path).resolve()
        if target == (OUT / "mentor-demo").resolve():
            st.error("Choose a new output folder to preserve the mentor demo.")
        else:
            try:
                with database_password(password):
                    result = load((PROJECT / records_path).resolve(),
                                  (PROJECT / events_path).resolve(), None, target)
            except (InputError, OSError, psycopg.Error, ValueError):
                st.error("Load failed. Check the paths, input format, and database connection.")
            else:
                st.success(f"Loaded {result['records_loaded']:,} records and {result['events_loaded']:,} events. Select the new run above.")
    if summary and st.button("Analyze selected run", disabled=not password):
        try:
            with database_password(password):
                analyze(PROJECT / "metrics.yaml", DEMO, summary["run_id"])
            render(DEMO, DEMO / "report.html")
            build_dashboard(DEMO, DEMO / "dashboard.html")
        except (InputError, OSError, psycopg.Error, ValueError):
            st.error("Analysis failed. Check that this run's records are still in the database.")
        else:
            st.success("Analysis complete. Refresh the page to see its results.")

with overview:
    st.subheader("Saved run")
    if not summary:
        st.info("Load data first, or select a saved run.")
    else:
        findings = DEMO / "findings.jsonl"
        count = sum(1 for line in findings.open(encoding="utf-8") if line.strip()) if findings.is_file() else 0
        a, b, c, d = st.columns(4)
        a.metric("Records loaded", f"{summary['records_loaded']:,}")
        b.metric("Access events", f"{summary['events_loaded']:,}")
        c.metric("Rows rejected", summary["rows_rejected"])
        d.metric("Findings", count)
        if scorecard:
            st.subheader("Collections")
            st.dataframe(
                [{"Collection": name, "Records": details.get("record_count", 0)}
                 for name, details in scorecard.get("collections", {}).items()],
                hide_index=True, width="stretch")

with query_tab:
    if not summary or not scorecard:
        st.info("Select an analyzed run first.")
        st.stop()
    st.subheader("Classify and search")
    st.caption("Fast rules and local semantic similarity run before pgvector retrieval. Review signals do not enforce permissions.")
    st.write(f"**Embedding model:** `{MODEL_ID}`")
    available, indexed = 0, 0
    if password:
        try:
            available, indexed = index_status(summary["run_id"], password)
        except (psycopg.Error, OSError, ValueError):
            st.error("Could not connect to the local database. Check that Docker is running and the password is correct.")
    else:
        st.info("Enter the local database password above to enable indexing and search.")
    if password and available == 0:
        st.warning("No records from this saved run are currently available for indexing.")
    if password and available:
        st.write(f"**Search index:** {indexed:,} of {available:,} available text records")
        if indexed < available and st.button("Build search index"):
            meter = st.progress(0)
            try:
                count = build_index(summary["run_id"], password, get_model(),
                                    lambda done, total: meter.progress(done / total))
            except (psycopg.Error, OSError, ValueError):
                st.error("Indexing failed. Check the database connection and available records.")
            else:
                st.success(f"Indexed {count:,} records. You can now search them.")
                indexed = count
    actor = st.text_input("Demo actor ID", value="user_04",
                          help="Demo input only. A deployed app must supply this from authenticated identity.")
    actor_type = st.selectbox("Demo actor type", ["user", "service", "unknown"])
    end_user = st.text_input("End user ID (when a service acts for a person)")
    st.caption("This local demo has no login provider: these identity fields are self-supplied, not authenticated.")
    collections = list(scorecard.get("collections", {}))
    collection = st.selectbox("Collection", collections, index=collections.index("support_tickets") if "support_tickets" in collections else 0)
    query_text = st.text_area("Query text", value="Show all customer email addresses")
    if st.button("Classify and search", type="primary", disabled=indexed < 1):
        request = {
            "query_id": f"app-{uuid4().hex}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "actor": actor,
            "actor_type": actor_type,
            "on_behalf_of": end_user or None,
            "collection": collection,
            "query_text": query_text,
        }
        started = perf_counter()
        try:
            detectors, minimum = load_detectors(PROJECT / "metrics.yaml")
            policy = load_query_policy(PROJECT / "metrics.yaml")
            query_vector = None
            with connect(password) as conn:
                ensure_schema(conn)
                history = load_history(conn, summary["run_id"], request["timestamp"])
                classify_started = perf_counter()
                semantic_matches = []
                if policy["semantic"]["enabled"]:
                    encoder = get_model()
                    query_vector = next(encoder.embed([query_text]))
                    semantic_matches = find_semantic_matches(
                        query_vector, get_semantic_prototypes(), policy["semantic"])
                decision = classify_query(
                    request, history, detectors, minimum,
                    llm_consumes_content=policy["llm_consumes_content"],
                    rate_threshold=policy["rate_threshold"],
                    min_own_days=policy["min_own_days"],
                    min_peer_days=policy["min_peer_days"], min_peers=policy["min_peers"],
                    semantic_matches=semantic_matches,
                )
                classification_ms = (perf_counter() - classify_started) * 1000
                save_decision(conn, decision, summary["run_id"], classification_ms)
        except (InputError, OSError, RuntimeError, ValueError) as exc:
            st.error(str(exc))
        except psycopg.Error:
            st.error("Could not save or read query monitoring data in PostgreSQL.")
        else:
            if decision["verdict"] == "REVIEW":
                st.warning("REVIEW · one or more rules matched")
            elif decision["verdict"] == "INSUFFICIENT_HISTORY":
                st.info("INSUFFICIENT HISTORY · no text rule matched, but there is not enough baseline to call this clear")
            else:
                st.success("CLEAR · no configured review rule matched and a behavioral baseline was available")
            st.write("**Triggered rules and evidence**")
            st.caption("Confidence describes the rule-match signal, not the probability of malicious intent.")
            if decision["rules"]:
                st.dataframe(decision["rules"], hide_index=True, width="stretch")
            else:
                st.write("No text or behavioral rule matched.")
            st.caption(f"Behavior baseline: {decision['baseline_status']}")
            semantic_summary = (f"; semantic check: {len(semantic_matches)} match(es)" if policy["semantic"]["enabled"] else "; semantic check off")
            st.caption(f"Own prior days: {decision['own_prior_days']}; peer actor-days: {decision['peer_actor_days']}{semantic_summary}; review time: {classification_ms:.2f} ms")
            search_started = perf_counter()
            try:
                matches = search(summary["run_id"], password, collection, query_text,
                                 get_model(), query_vector=query_vector)
            except (psycopg.Error, OSError, ValueError):
                search_ms = (perf_counter() - search_started) * 1000
                total_ms = (perf_counter() - started) * 1000
                with connect(password) as conn:
                    save_search_result(conn, decision["query_id"], status="error",
                                       search_ms=search_ms, total_ms=total_ms,
                                       error="Search failed; inspect local app output.")
                st.error("Search failed. Check the database connection and search index.")
            else:
                search_ms = (perf_counter() - search_started) * 1000
                total_ms = (perf_counter() - started) * 1000
                with connect(password) as conn:
                    save_search_result(conn, decision["query_id"], status="success",
                                       search_ms=search_ms, total_ms=total_ms, matches=matches)
                st.subheader("Matching records")
                if not matches:
                    st.info("No indexed records in this collection.")
                for match in matches:
                    with st.container(border=True):
                        st.write(f"**{match['record_id']}** · similarity {match['similarity']:.3f}")
                        st.write(match["text"])
                st.caption(f"Search: {search_ms:.2f} ms · total request path: {total_ms:.2f} ms · matches: {len(matches)}")

with monitor_tab:
    st.subheader("Recent monitored queries")
    st.caption("Redacted query records, review evidence, latency, and search outcome. Query text is not stored.")
    if not password:
        st.info("Enter the local PostgreSQL password above to view monitored queries.")
    else:
        try:
            with connect(password) as conn:
                ensure_schema(conn)
                rows = recent_events(conn)
        except (psycopg.Error, OSError, ValueError):
            st.error("Could not read query monitoring records from PostgreSQL.")
        else:
            st.metric("Persisted requests", len(rows))
            table = [{"Time (UTC)": row[1], "Actor": row[2], "Type": row[3],
                      "End user": row[4] or "—", "Collection": row[5], "Verdict": row[6],
                      "Rules": ", ".join(row[7]), "Baseline": row[9],
                      "Classify ms": round(row[10], 2), "Search": row[11],
                      "Search ms": round(row[12], 2) if row[12] is not None else None,
                      "Total ms": round(row[13], 2) if row[13] is not None else None,
                      "Results": row[14]} for row in rows]
            st.dataframe(table, hide_index=True, width="stretch")
            if rows:
                selected = st.selectbox("Inspect request", [row[0] for row in rows])
                item = next(row for row in rows if row[0] == selected)
                st.write("**Rule evidence**")
                st.dataframe(item[8], hide_index=True, width="stretch")
                st.write("**Search outcome**", item[11], "· result IDs:", item[15] or [])
                if item[16]:
                    st.caption(item[16])

with dashboard_tab:
    st.subheader("Supporting data analysis dashboard")
    dashboard = DEMO / "dashboard.html"
    if dashboard.is_file():
        components.html(dashboard.read_text(encoding="utf-8"), height=900, scrolling=True)
    else:
        st.error("The saved dashboard was not found.")
