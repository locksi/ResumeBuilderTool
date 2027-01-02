"""Order vacancies by how closely they read like the candidate's record.

This is retrieval, not a judgement of the person: it says which advertisements to look at first. Eligibility, suitability
and resume compatibility are assessed separately and none of them is a chance of being hired.
"""

import math
from collections import Counter

from apps.ats_engine.nlp import onnx_text
from apps.ats_engine.similarity import tokens
from apps.resumes.builder import from_profile

K1, B = 1.5, 0.75
RRF_K = 60


def bm25(query: str, documents: list[str]) -> list[float]:
    docs = [Counter(tokens(d)) for d in documents]
    average = sum(sum(d.values()) for d in docs) / len(docs) if docs else 0.0
    frequency: Counter = Counter()
    for doc in docs:
        frequency.update(doc.keys())
    terms = set(tokens(query))
    scores = []
    for doc in docs:
        length = sum(doc.values())
        total = 0.0
        for term in terms & doc.keys():
            rarity = math.log(1 + (len(docs) - frequency[term] + 0.5) / (frequency[term] + 0.5))
            total += rarity * doc[term] * (K1 + 1) / (doc[term] + K1 * (1 - B + B * length / (average or 1)))
        scores.append(total)
    return scores


def dense(query: str, documents: list[str]) -> list[float] | None:
    """Cosine similarity of sentence embeddings; None without the model."""
    vectors = onnx_text.encode([query[:2000], *[d[:2000] for d in documents]])
    return None if vectors is None else [float(x) for x in vectors[1:] @ vectors[0]]


def positions(scores: list[float]) -> list[int]:
    """0 for the best item, 1 for the next; ties keep their given order."""
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    ranks = [0] * len(scores)
    for position, index in enumerate(order):
        ranks[index] = position
    return ranks


def fuse(*score_lists: list[float] | None) -> list[float]:
    """Reciprocal rank fusion: agreement between methods counts, their different scales do not."""
    usable = [positions(s) for s in score_lists if s]
    if not usable:
        return []
    return [sum(1 / (RRF_K + ranks[i]) for ranks in usable) for i in range(len(usable[0]))]


def rerank(query: str, documents: list[str], scores: list[float], top: int = 30) -> list[float]:
    """Reorder the best `top` items with a cross-encoder; the rest keep their order below them."""
    best = sorted(range(len(scores)), key=lambda i: -scores[i])[:top]
    precise = onnx_text.rerank(query[:1200], [documents[i][:1500] for i in best])
    if precise is None:
        return scores
    out = [s - max(scores, default=0) - 1_000 for s in scores]
    for index, value in zip(best, precise, strict=True):
        out[index] = value
    return out


def metrics(ranked_relevance: list[bool], total_relevant: int) -> dict:
    """Precision@5 and @10, recall@10, reciprocal rank and NDCG@10 for one ordered result list."""
    ideal = sum(1 / math.log2(i + 2) for i in range(min(total_relevant, 10)))
    return {
        "precision_at_5": sum(ranked_relevance[:5]) / 5,
        "precision_at_10": sum(ranked_relevance[:10]) / 10,
        "recall_at_10": sum(ranked_relevance[:10]) / total_relevant if total_relevant else 0.0,
        "mrr": 1 / (ranked_relevance.index(True) + 1) if True in ranked_relevance else 0.0,
        "ndcg_at_10": sum(1 / math.log2(i + 2) for i, ok in enumerate(ranked_relevance[:10]) if ok) / ideal if ideal else 0.0,
    }


def shared_words(query: str, documents: list[str], limit: int = 6) -> list[list[str]]:
    """For each document, the distinctive words it shares with the query, rarest first."""
    docs = [set(tokens(d)) for d in documents]
    frequency: Counter = Counter()
    for doc in docs:
        frequency.update(doc)
    wanted = set(tokens(query))
    return [sorted((w for w in wanted & doc if not w.isdigit()), key=lambda w: (frequency[w], w))[:limit] for doc in docs]


def order_matches(candidate, matches: list) -> list:
    """Sort one candidate's matches: ineligible last, then by fused BM25 and embedding rank.

    This order was chosen on the development split (fixtures/ats_eval/ranking.json). Each match gains `.why`.
    """
    if not matches:
        return []
    query = from_profile(candidate).plain_text()
    documents = [f"{m.job.title}\n{m.job.description}" for m in matches]
    scores = fuse(bm25(query, documents), dense(query, documents))
    for match, score, words in zip(matches, scores, shared_words(query, documents), strict=True):
        match.relevance, match.why = score, words
    return sorted(matches, key=lambda m: (m.eligibility == "INELIGIBLE", -m.relevance))
