"""Sentence embeddings and passage reranking with small pretrained ONNX models, on the CPU.

Files come from scripts/fetch_models.py (pinned revisions and checksums). If they are absent, callers get None and use
the lexical methods.
"""

import logging
import threading
from collections import OrderedDict
from functools import cache
from pathlib import Path

from django.conf import settings

log = logging.getLogger(__name__)
EMBEDDER = "all-MiniLM-L6-v2"
RERANKER = "ms-marco-MiniLM-L6-v2"
DIMENSIONS = 384
BATCH = 32
CACHE_SIZE = 20_000


class Model:
    def __init__(self, directory: Path, max_length: int):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        options = ort.SessionOptions()
        options.intra_op_num_threads = settings.NLP_THREADS
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(str(directory / "model.onnx"), options, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length)
        self.tokenizer.enable_padding()

    def run(self, items: list):
        encoded = self.tokenizer.encode_batch(items)
        feed = {
            "input_ids": self.np.array([e.ids for e in encoded], dtype="int64"),
            "attention_mask": self.np.array([e.attention_mask for e in encoded], dtype="int64"),
            "token_type_ids": self.np.array([e.type_ids for e in encoded], dtype="int64"),
        }
        return self.session.run(None, {k: v for k, v in feed.items() if k in self.inputs})[0], feed["attention_mask"]


_lock = threading.Lock()
_cache: OrderedDict = OrderedDict()


@cache
def _load(name: str, max_length: int) -> Model | None:
    if not settings.NLP_EMBEDDINGS:
        return None
    try:
        return Model(Path(settings.NLP_MODEL_DIR) / name, max_length)
    except Exception as exc:
        log.warning("%s not available: %s", name, exc)
        return None


def available() -> bool:
    with _lock:
        return _load(EMBEDDER, 256) is not None


def encode(texts: list[str]):
    """Unit-length vectors, one row per text; None when the model is not installed."""
    with _lock:
        model = _load(EMBEDDER, 256)
        if model is None:
            return None
        np = model.np
        missing = sorted({t for t in texts if t not in _cache}, key=len)
        for i in range(0, len(missing), BATCH):
            group = missing[i : i + BATCH]
            hidden, mask = model.run(group)
            weights = mask[:, :, None].astype("float32")
            pooled = (hidden * weights).sum(1) / np.maximum(weights.sum(1), 1e-9)
            pooled /= np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)
            _cache.update(zip(group, pooled, strict=True))
        rows = np.stack([_cache[t] for t in texts]) if texts else np.zeros((0, DIMENSIONS), dtype="float32")
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
        return rows


def rerank(query: str, passages: list[str]) -> list[float] | None:
    """Relevance of each passage to the query, higher is better. Not a probability."""
    with _lock:
        model = _load(RERANKER, 384)
        if model is None:
            return None
        scores: list[float] = []
        for i in range(0, len(passages), 16):
            output, _ = model.run([(query, p) for p in passages[i : i + 16]])
            scores += [float(row[0]) for row in output]
        return scores
