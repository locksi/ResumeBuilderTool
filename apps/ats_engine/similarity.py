"""Lexical-semantic similarity that runs offline and deterministically.

This is a bag-of-stems model with a small action-verb synonym map, not a neural embedding.
"""

import hashlib
import math
import re
from collections import Counter

DIMENSIONS = 256
STOP = set(
    "a an and are as at be by for from has have in is it of on or that the to was we with you your our will this their they within across using use".split()
)
SYNONYMS = {
    "administer": "manage",
    "administration": "manage",
    "administrator": "manage",
    "oversee": "manage",
    "oversaw": "manage",
    "supervise": "manage",
    "lead": "manage",
    "led": "manage",
    "maintain": "support",
    "maintenance": "support",
    "troubleshoot": "support",
    "resolve": "support",
    "build": "create",
    "develop": "create",
    "design": "create",
    "implement": "create",
    "deploy": "create",
    "purchase": "procure",
    "stock": "inventory",
    "train": "instruct",
    "coordinate": "organise",
    "schedule": "organise",
}


def stem(word: str) -> str:
    for suffix in ("ational", "ations", "ation", "ments", "ment", "ings", "ing", "ers", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            word = word[: -len(suffix)]
            break
    return word.rstrip("e") or word


_SYNONYM_STEMS = {stem(k): stem(v) for k, v in SYNONYMS.items()}


def tokens(text: str) -> list[str]:
    out = []
    for word in re.findall(r"[a-z][a-z+#]{1,}", text.lower()):
        if word not in STOP:
            root = stem(word)
            out.append(_SYNONYM_STEMS.get(root, root))
    return out


def cosine(a: str, b: str) -> float:
    x, y = Counter(tokens(a)), Counter(tokens(b))
    dot = sum(x[t] * y[t] for t in x.keys() & y.keys())
    norm = math.sqrt(sum(v * v for v in x.values())) * math.sqrt(sum(v * v for v in y.values()))
    return dot / norm if norm else 0.0


def embed(text: str) -> list[float]:
    """Hashed term vector for pgvector 'similar jobs' queries."""
    vector = [0.0] * DIMENSIONS
    for token, count in Counter(tokens(text)).items():
        digest = hashlib.sha256(token.encode()).digest()
        vector[digest[0]] += (1 if digest[1] % 2 else -1) * (1 + math.log(count))
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]
