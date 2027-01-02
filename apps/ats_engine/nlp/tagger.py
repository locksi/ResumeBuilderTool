"""Runs the small token classifier that marks skills, knowledge, qualifications and job titles in a sentence.

The model is trained by scripts/train_skill_tagger.py on the training splits of SkillSpan and GREEN (both CC BY 4.0).
It runs on the CPU through ONNX Runtime. Without the model files the other extraction steps still work.
"""

import json
import logging
import re
import threading
from functools import cache
from pathlib import Path
from typing import NamedTuple

from django.conf import settings

log = logging.getLogger(__name__)
DIRECTORY = Path(__file__).parent / "data" / "skill-tagger"
# The corpora separate punctuation from words; C++, .NET, CI/CD and e-commerce stay whole.
TOKEN = re.compile(r"\.?[^\W_](?:[\w.+#/&'’-]*[\w+#])?|[^\w\s]|_")
CHUNK = 110
BATCH = 32


class Entity(NamedTuple):
    start: int
    end: int
    label: str  # SKILL / KNOWLEDGE / QUALIFICATION / EXPERIENCE / OCCUPATION / DOMAIN
    score: float


class Tagger:
    def __init__(self, directory: Path):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        options = ort.SessionOptions()
        options.intra_op_num_threads = settings.NLP_THREADS
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(str(directory / "model.onnx"), options, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(256)
        self.tokenizer.enable_padding()
        self.config = json.loads((directory / "config.json").read_text())

    def _decode(self, logits, labels: list[str], bias: float, words: list[tuple[int, int]], first: dict[int, int], default: str):
        """BIO tags to spans. `bias` is taken off the "outside" score: higher finds more and is less precise."""
        scores = self.np.array(logits, dtype="float32")
        scores[:, 0] -= bias
        exp = self.np.exp(scores - scores.max(axis=-1, keepdims=True))
        chosen, prob = scores.argmax(-1), (exp / exp.sum(-1, keepdims=True)).max(-1)
        open_: list | None = None
        for index, (start, end) in enumerate(words):
            tag = labels[chosen[first[index]]] if index in first else "O"
            kind = tag[2:]
            if open_ and (tag == "O" or tag[0] == "B" or kind != open_[2]):
                yield Entity(open_[0], open_[1], default if open_[2] == "X" else open_[2], float(open_[3] / open_[4]))
                open_ = None
            if tag != "O":
                p = prob[first[index]]
                open_ = [open_[0], end, kind, open_[3] + p, open_[4] + 1] if open_ else [start, end, kind, p, 1]
        if open_:
            yield Entity(open_[0], open_[1], default if open_[2] == "X" else open_[2], float(open_[3] / open_[4]))

    def tag(self, texts: list[str]) -> list[list[Entity]]:
        pieces = []  # (text index, word spans)
        for index, text in enumerate(texts):
            words = [m.span() for m in TOKEN.finditer(text)]
            pieces += [(index, words[i : i + CHUNK]) for i in range(0, len(words), CHUNK)]
        out: list[list[Entity]] = [[] for _ in texts]
        pieces.sort(key=lambda p: len(p[1]))  # similar lengths together, so little padding
        for i in range(0, len(pieces), BATCH):
            group = pieces[i : i + BATCH]
            encoded = self.tokenizer.encode_batch([[texts[t][a:b] for a, b in words] for t, words in group], is_pretokenized=True)
            feed = {
                "input_ids": self.np.array([e.ids for e in encoded], dtype="int64"),
                "attention_mask": self.np.array([e.attention_mask for e in encoded], dtype="int64"),
            }
            outputs = dict(zip([o.name for o in self.session.get_outputs()], self.session.run(None, feed), strict=True))
            for row, (number, words) in enumerate(group):
                first: dict[int, int] = {}
                for position, word in enumerate(encoded[row].word_ids):
                    if word is not None:
                        first.setdefault(word, position)
                for head, spec in self.config["heads"].items():
                    out[number] += self._decode(outputs[head][row], spec["labels"], spec["bias"], words, first, spec["name"])
        return [sorted(entities) for entities in out]


_lock = threading.Lock()


@cache
def _load() -> Tagger | None:
    if not settings.NLP_TAGGER:
        return None
    try:
        return Tagger(DIRECTORY)
    except Exception as exc:  # missing files or runtime: extraction continues without the model
        log.warning("skill tagger not available: %s", exc)
        return None


def get() -> Tagger | None:
    with _lock:
        return _load()
