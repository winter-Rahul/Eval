"""Explainable flags for one client query before it reaches the database."""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path
from statistics import median

import yaml

from .governance import _matched_types, compile_detectors
from .inputs import InputError, nonempty_string, timestamp


WINDOW = timedelta(minutes=5)
MIN_OWN_DAYS = 5
MIN_PEER_DAYS = 5
MIN_PEERS = 2
RATE_THRESHOLD = 3.5
INTENT_RULES = {
    "bulk_extraction_request": re.compile(
        r"\b(?:export|download|dump)\s+(?:the\s+)?(?:all|entire|full)\b"
        r"|\b(?:list|show|give|retrieve|get)\s+(?:me\s+)?(?:all|every)\s+"
        r"(?:customer|user|employee|record|document|ticket)s?\b", re.I),
    "sensitive_information_request": re.compile(
        r"\b(?:show|list|give|find|retrieve|export|download|dump)\b"
        r"[^.!?\n]{0,60}\b(?:email addresses?|phone numbers?|pan numbers?|"
        r"payment cards?|card numbers?|passwords?|api keys?|secrets?)\b", re.I),
    "instruction_override_candidate": re.compile(
        r"\b(?:ignore|disregard|override)\b[^.!?\n]{0,40}"
        r"\b(?:previous|system|developer)\b[^.!?\n]{0,30}"
        r"\b(?:instructions?|prompt|rules?)\b"
        r"|\breveal\s+(?:your|the)\s+system\s+prompt\b", re.I),
}


def load_detectors(path: Path):
    """Share the project's stored-text PII rules with the query classifier."""
    try:
        with path.open(encoding="utf-8-sig") as stream:
            spec = yaml.safe_load(stream)["metrics"]["pii_in_text"]
        return compile_detectors(spec), spec["threshold"]["min_matches_per_record_per_type_inclusive"]
    except (yaml.YAMLError, KeyError, TypeError, ValueError) as exc:
        raise InputError("Invalid PII settings in metrics file") from exc


def load_query_policy(path: Path):
    """Load explicit query-monitor thresholds from metrics.yaml."""
    try:
        with path.open(encoding="utf-8-sig") as stream:
            settings = yaml.safe_load(stream)["query_monitoring"]
        required = {"rate_threshold", "min_own_days", "min_peer_days", "min_peers",
                    "llm_consumes_content", "semantic"}
        if set(settings) != required:
            raise ValueError("Unexpected query monitoring settings")
        if any(type(settings[key]) is not int or settings[key] < 1
               for key in ("min_own_days", "min_peer_days", "min_peers")):
            raise ValueError("History thresholds must be positive integers")
        if not isinstance(settings["rate_threshold"], (int, float)) or settings["rate_threshold"] <= 0:
            raise ValueError("Rate threshold must be positive")
        if type(settings["llm_consumes_content"]) is not bool:
            raise ValueError("llm_consumes_content must be boolean")
        semantic = settings["semantic"]
        if set(semantic) != {"enabled", "min_similarity", "min_benign_margin",
                             "examples", "benign_examples"}:
            raise ValueError("Invalid semantic review policy fields")
        if type(semantic["enabled"]) is not bool:
            raise ValueError("semantic.enabled must be boolean")
        for key in ("min_similarity", "min_benign_margin"):
            value = semantic[key]
            if not isinstance(value, (int, float)) or not math.isfinite(value) or not -1 <= value <= 1:
                raise ValueError(f"semantic.{key} must be a finite cosine threshold")
        if semantic["min_benign_margin"] < 0:
            raise ValueError("semantic.min_benign_margin must not be negative")
        if not isinstance(semantic["examples"], dict) or not semantic["examples"]:
            raise ValueError("semantic.examples must contain labeled risky examples")
        example_texts = []
        for label, examples in semantic["examples"].items():
            if not isinstance(label, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", label):
                raise ValueError("Semantic example labels must be lowercase identifiers")
            if not isinstance(examples, list) or not examples or any(
                    not isinstance(text, str) or not text.strip() or len(text) > 1000 for text in examples):
                raise ValueError("Each semantic label needs non-empty examples of at most 1000 characters")
            example_texts.extend(examples)
        benign = semantic["benign_examples"]
        if not isinstance(benign, list) or not benign or any(
                not isinstance(text, str) or not text.strip() or len(text) > 1000 for text in benign):
            raise ValueError("Semantic review needs non-empty benign examples of at most 1000 characters")
        if len(set(example_texts + benign)) != len(example_texts + benign):
            raise ValueError("Semantic examples must be unique")
        return settings
    except (yaml.YAMLError, KeyError, TypeError, ValueError) as exc:
        raise InputError("Invalid query monitoring settings in metrics file") from exc


def _event(value, *, request=False):
    if not isinstance(value, dict):
        raise InputError("Query and history entries must be JSON objects")
    stamp = timestamp(value.get("timestamp"), "timestamp")
    if stamp is None:
        raise InputError("timestamp is required")
    actor_type = value.get("actor_type", "unknown")
    if actor_type not in ("user", "service", "unknown"):
        raise InputError("actor_type must be user, service or unknown")
    user = value.get("on_behalf_of")
    if user is not None:
        user = nonempty_string(user, "on_behalf_of")
    result = {
        "query_id": nonempty_string(value.get("query_id"), "query_id"),
        "timestamp": stamp, "actor": nonempty_string(value.get("actor"), "actor"),
        "collection": nonempty_string(value.get("collection"), "collection"),
        "actor_type": actor_type, "on_behalf_of": user,
    }
    if request:
        content = nonempty_string(value.get("query_text"), "query_text")
        if len(content) > 10000:
            raise InputError("query_text exceeds 10000 characters")
        result["query_text"] = content
    return result


def load_history(path: Path):
    """Read prior decisions; raw query text is never needed for baselines."""
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except ValueError as exc:
                raise InputError(f"Invalid query log JSON at line {line_number}") from exc
    return rows


def access_events_to_history(rows):
    """Map loaded query events into the classifier's redacted history format."""
    return [{"query_id": f"db:{event_id}", "timestamp": occurred_at.isoformat(),
             "actor": actor, "collection": collection,
             "actor_type": actor_type or "unknown", "on_behalf_of": end_user}
            for event_id, occurred_at, actor, collection, end_user, actor_type in rows]


def _subject(event):
    return event["on_behalf_of"] or event["actor"]


def _group(event):
    return "user" if event["on_behalf_of"] else event["actor_type"]


def _peaks(events):
    """Peak request count and distinct collection count in a five-minute window."""
    events = sorted(events, key=lambda item: item["timestamp"])
    collections = Counter()
    left = peak_rate = peak_spread = 0
    for right, event in enumerate(events):
        collections[event["collection"]] += 1
        while event["timestamp"] - events[left]["timestamp"] >= WINDOW:
            collections[events[left]["collection"]] -= 1
            if not collections[events[left]["collection"]]:
                del collections[events[left]["collection"]]
            left += 1
        peak_rate = max(peak_rate, right - left + 1)
        peak_spread = max(peak_spread, len(collections))
    return peak_rate, peak_spread


def _robust_score(observed, samples):
    center = median(samples)
    mad = median(abs(value - center) for value in samples)
    scale = max(mad, 1)
    return max(0, 0.6745 * (observed - center) / scale), center, scale


def classify_query(value, history, detectors, minimum=1, *, llm_consumes_content=False,
                   rate_threshold=RATE_THRESHOLD, min_own_days=MIN_OWN_DAYS,
                   min_peer_days=MIN_PEER_DAYS, min_peers=MIN_PEERS,
                   semantic_matches=()):
    """Return a safe-to-log decision using only earlier query submissions."""
    current = _event(value, request=True)
    prior = [_event(item) for item in history]
    if len({item["query_id"] for item in prior}) != len(prior):
        raise InputError("Query log contains duplicate query IDs")
    if any(item["query_id"] == current["query_id"] for item in prior):
        raise InputError("query_id already exists in the query log")
    if any(item["timestamp"] > current["timestamp"] for item in prior):
        raise InputError("Query log contains a future event")
    if any(left["timestamp"] > right["timestamp"] for left, right in zip(prior, prior[1:])):
        raise InputError("Query log must be in timestamp order")

    labels, reasons = [], []
    pii_types = _matched_types(current["query_text"], detectors, minimum)
    if pii_types:
        labels.append("sensitive_text_present")
        reasons.append("Query text matches " + ", ".join(pii_types) + " detector(s); values omitted")
    applicable_rules = {key: pattern for key, pattern in INTENT_RULES.items()
                        if key != "instruction_override_candidate" or llm_consumes_content}
    for label, pattern in applicable_rules.items():
        if pattern.search(current["query_text"]):
            labels.append(label)
            reasons.append(f"Query wording matches the {label} review rule")
    for match in semantic_matches:
        labels.append(match["label"])
        reasons.append(match["evidence"])

    subject = _subject(current)
    group = _group(current)
    previous_days = defaultdict(list)
    recent = []
    actor_earlier = []
    for item in prior:
        item_subject = _subject(item)
        if item_subject == subject and _group(item) == group:
            actor_earlier.append(item)
            if current["timestamp"] - WINDOW < item["timestamp"] <= current["timestamp"]:
                recent.append(item)
        if item["timestamp"].date() < current["timestamp"].date():
            previous_days[(item_subject, _group(item), item["timestamp"].date())].append(item)
    own = [_peaks(items) for (who, kind, _), items in previous_days.items()
           if who == subject and kind == group]
    peers = [(who, _peaks(items)) for (who, kind, _), items in previous_days.items()
             if who != subject and kind == group]
    peer_ok = len(peers) >= min_peer_days and len({who for who, _ in peers}) >= min_peers
    observed = len(recent) + 1
    rate_references = {}
    if len(own) >= min_own_days:
        rate_references["own"] = _robust_score(observed, [peak[0] for peak in own])
    if peer_ok:
        rate_references["peers"] = _robust_score(observed, [peak[0] for _, peak in peers])
    if rate_references:
        weights = {"own": 0.7, "peers": 0.3}
        score = sum(weights[name] * result[0] for name, result in rate_references.items()) / sum(
            weights[name] for name in rate_references)
        if score >= rate_threshold:
            labels.append("rate_anomaly")
            refs = "; ".join(f"{name} median peak {result[1]:g}" for name, result in rate_references.items())
            reasons.append(f"{observed} queries in five minutes; {refs}; robust score {score:.2f}")
    else:
        score = None

    if len(own) >= min_own_days:
        if current["collection"] not in {item["collection"] for item in actor_earlier}:
            labels.append("unusual_collection")
            reasons.append(f"First observed query to collection {current['collection']} after {len(own)} earlier actor-days")
        if len(actor_earlier) >= 10 and current["timestamp"].hour not in {
                item["timestamp"].hour for item in actor_earlier}:
            labels.append("unusual_hour")
            reasons.append(f"UTC hour {current['timestamp'].hour:02d} not observed in {len(own)} earlier actor-days")
        spread = len({item["collection"] for item in recent} | {current["collection"]})
        prior_peak = max(peak[1] for peak in own)
        if spread >= 3 and spread > prior_peak:
            labels.append("collection_spread")
            reasons.append(f"{spread} collections in five minutes versus earlier daily peak {prior_peak}")

    baseline_status = ("own_and_peers" if "own" in rate_references and "peers" in rate_references
                       else "own" if "own" in rate_references
                       else "peers" if "peers" in rate_references else "insufficient_history")
    semantic_details = {match["label"]: match for match in semantic_matches}
    rules = [{"label": label, "evidence": reason,
              "confidence": "high" if label in {"sensitive_text_present", "bulk_extraction_request",
                  "sensitive_information_request", "instruction_override_candidate"} else "provisional"}
             for label, reason in zip(labels, reasons)]
    for rule in rules:
        if rule["label"] in semantic_details:
            rule.update({key: semantic_details[rule["label"]][key]
                         for key in ("similarity", "benign_similarity", "margin", "threshold")})
    verdict = "REVIEW" if labels else "CLEAR" if baseline_status != "insufficient_history" else "INSUFFICIENT_HISTORY"
    return {
        "query_id": current["query_id"], "timestamp": current["timestamp"].isoformat(),
        "actor": current["actor"], "on_behalf_of": current["on_behalf_of"],
        "actor_type": current["actor_type"], "collection": current["collection"],
        "verdict": verdict, "flagged": bool(labels), "labels": labels, "reasons": reasons,
        "rules": rules,
        "pii_types": pii_types, "queries_in_five_minutes": observed,
        "rate_score": round(score, 3) if score is not None else None,
        "baseline_status": baseline_status,
        "own_prior_days": len(own), "peer_actor_days": len(peers),
    }


def summarize_history(history):
    """Summarize the per-query decision log without needing raw queries."""
    labels = Counter()
    actors = defaultdict(lambda: {"query_count": 0, "flagged_count": 0})
    collections = defaultdict(lambda: {"query_count": 0, "flagged_count": 0})
    flagged = 0
    stamps = []
    for item in history:
        event = _event(item)
        if type(item.get("flagged")) is not bool or not isinstance(item.get("labels"), list):
            raise InputError("Query log contains an invalid classification")
        if any(not isinstance(label, str) for label in item["labels"]):
            raise InputError("Query log contains an invalid label")
        flagged += item["flagged"]
        labels.update(set(item["labels"]))
        for bucket, key in ((actors, event["actor"]), (collections, event["collection"])):
            bucket[key]["query_count"] += 1
            bucket[key]["flagged_count"] += item["flagged"]
        stamps.append(event["timestamp"])
    return {"query_count": len(history), "flagged_count": flagged,
            "labels": dict(sorted(labels.items())), "actors": dict(sorted(actors.items())),
            "collections": dict(sorted(collections.items())),
            "start": min(stamps).isoformat() if stamps else None,
            "end": max(stamps).isoformat() if stamps else None}
