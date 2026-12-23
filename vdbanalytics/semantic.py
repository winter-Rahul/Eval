"""Local semantic similarity checks against small, labeled query examples."""

from __future__ import annotations

from math import sqrt


def build_prototypes(encoder, settings):
    """Embed the configured risky and benign examples once per app process."""
    labels = settings["examples"]
    texts = [text for values in labels.values() for text in values] + settings["benign_examples"]
    vectors = list(encoder.embed(texts))
    if len(vectors) != len(texts):
        raise ValueError("Embedding model returned an incomplete example set")
    groups = {}
    offset = 0
    for label, values in labels.items():
        groups[label] = [_normalize(vector) for vector in vectors[offset:offset + len(values)]]
        offset += len(values)
    groups["__benign__"] = [_normalize(vector) for vector in vectors[offset:]]
    return groups


def _normalize(vector):
    values = [float(value) for value in vector]
    norm = sqrt(sum(value * value for value in values))
    return [value / norm for value in values] if norm else [0.0] * len(values)


def _dot(left, right):
    return sum(a * b for a, b in zip(left, right))


def semantic_matches(query_vector, prototypes, settings):
    """Return only risk categories above threshold and separated from benign examples."""
    query_vector = _normalize(query_vector)
    benign_similarity = max((_dot(query_vector, vector)
                             for vector in prototypes["__benign__"]), default=0.0)
    matches = []
    for category, vectors in prototypes.items():
        if category == "__benign__":
            continue
        similarity = max((_dot(query_vector, vector) for vector in vectors), default=0.0)
        margin = similarity - benign_similarity
        if similarity >= settings["min_similarity"] and margin >= settings["min_benign_margin"]:
            matches.append({
                "label": f"semantic_{category}",
                "similarity": round(similarity, 4),
                "benign_similarity": round(benign_similarity, 4),
                "margin": round(margin, 4),
                "threshold": settings["min_similarity"],
                "evidence": (f"Query is semantically close to a labeled {category} example "
                             f"(cosine {similarity:.3f}; nearest benign {benign_similarity:.3f}; "
                             f"margin {margin:.3f})"),
            })
    return matches
