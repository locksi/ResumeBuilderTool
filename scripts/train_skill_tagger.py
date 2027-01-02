#!/usr/bin/env python
"""Train the skill tagger and export it for apps/ats_engine/nlp/tagger.py.

One small encoder with three BIO heads: SkillSpan skills, SkillSpan knowledge (both CC BY 4.0, Zhang et al. 2022) and
GREEN entities (CC BY 4.0, Green et al. 2022). Training data: the *train* splits. Epoch and decoding bias are chosen on
the *dev* splits. Test splits are never read here.

    pip install torch transformers onnx onnxruntime onnxscript sentencepiece   # training only, not needed to run the app
    python scripts/train_skill_tagger.py --data DIR --fetch
    python scripts/train_skill_tagger.py --data DIR --encoder sentence-transformers/all-MiniLM-L12-v2 --checkpoint tagger.pt
    python scripts/train_skill_tagger.py --data DIR --encoder ... --checkpoint tagger.pt --export
"""

import argparse
import hashlib
import json
import random
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import torch  # noqa: E402
from torch import nn  # noqa: E402
from transformers import AutoModel, AutoTokenizer, get_linear_schedule_with_warmup  # noqa: E402

from scripts.spans import GREEN, gold_spans, prf_report, rows, score, spans  # noqa: E402

HEADS = {"skill": ["O", "B-X", "I-X"], "knowledge": ["O", "B-X", "I-X"], "green": ["O"] + [f"{p}-{k}" for k in GREEN for p in "BI"]}
DEFAULT_KIND = {"skill": "SKILL", "knowledge": "KNOWLEDGE", "green": "SKILL"}
OUTPUT = ROOT / "apps" / "ats_engine" / "nlp" / "data" / "skill-tagger"


class Tagger(nn.Module):
    def __init__(self, name):
        super().__init__()
        self.enc = AutoModel.from_pretrained(name)
        h = self.enc.config.hidden_size
        self.drop = nn.Dropout(0.1)
        self.heads = nn.ModuleDict({k: nn.Linear(h, len(v)) for k, v in HEADS.items()})

    def forward(self, ids, mask):
        x = self.drop(self.enc(input_ids=ids, attention_mask=mask).last_hidden_state)
        return {k: f(x) for k, f in self.heads.items()}


def example(r):
    if r["set"] == "green":
        return r["tokens"], {"green": r["tags_skill"]}
    return r["tokens"], {k: [t if t == "O" else t[0] + "-X" for t in r["tags_" + k]] for k in ("skill", "knowledge")}


def chunks(ex, n=110):
    toks, tags = ex
    for i in range(0, len(toks), n):
        yield toks[i : i + n], {k: v[i : i + n] for k, v in tags.items()}


def batchify(tok, exs, maxlen=192):
    e = tok([x[0] for x in exs], is_split_into_words=True, truncation=True, max_length=maxlen, padding=True, return_tensors="pt")
    lab = {k: torch.full(e["input_ids"].shape, -100) for k in HEADS}
    for j, (_, tags) in enumerate(exs):
        last = None
        for i, w in enumerate(e.word_ids(j)):
            if w is not None and w != last:
                for k, t in tags.items():
                    lab[k][j, i] = HEADS[k].index(t[w])
            last = w
    return e, lab


def predict(model, tok, rs, bs=48):
    """Word-level tags per head. bias is subtracted from the O logit before argmax."""
    model.eval()
    order = sorted(range(len(rs)), key=lambda i: len(rs[i]["tokens"]))
    pieces = [(i, c[0]) for i in order for c in chunks((rs[i]["tokens"], {}))]
    logits = {i: {k: [] for k in HEADS} for i in order}
    for s in range(0, len(pieces), bs):
        b = pieces[s : s + bs]
        e = tok([t for _, t in b], is_split_into_words=True, truncation=True, max_length=256, padding=True, return_tensors="pt")
        with torch.no_grad():
            lg = model(e["input_ids"], e["attention_mask"])
        for j, (i, toks) in enumerate(b):
            first = {}
            for p, w in enumerate(e.word_ids(j)):
                if w is not None and w not in first:
                    first[w] = p
            for k in HEADS:
                for w in range(len(toks)):
                    logits[i][k].append(lg[k][j, first[w]] if w in first else None)
    return [logits[i] for i in range(len(rs))]


def decode(lg, bias):
    out = {}
    for k, seq in lg.items():
        tags = []
        for v in seq:
            if v is None:
                tags.append("O")
                continue
            v = v.clone()
            v[0] -= bias
            t = HEADS[k][int(v.argmax())]
            if t[0] == "I" and (not tags or tags[-1] == "O" or tags[-1][2:] != t[2:]):
                t = "B" + t[1:]
            tags.append(t)
        out[k] = spans(tags)
    return out


def evaluate(model, tok, data, biases=(0, 0.5, 1, 1.5, 2), split="dev"):
    best = {}
    for name in ("skillspan", "green"):
        examples = rows(data, name, split)
        logits = predict(model, tok, examples)
        gold = [gold_spans(r) for r in examples]
        for bias in biases:
            decoded = [decode(x, bias) for x in logits]
            if name == "skillspan":
                found = [sorted({s[:2] for k in ("skill", "knowledge") for s in x[k]}) for x in decoded]
            else:
                found = [[s[:2] for s in x["green"] if s[2] in ("SKILL", "QUALIFICATION")] for x in decoded]
            best[name, bias] = score(gold, found)
            prf_report(f"{name} bias {bias}", best[name, bias])
    return best


def fetch(data: Path) -> None:
    pins = {"skillspan": "33062e6bd0e03a5e01ae299ce0518f4613ef4298", "green": "a3500da00e98b04ba7af65a230586f6432755bb7"}
    data.mkdir(parents=True, exist_ok=True)
    for name, revision in pins.items():
        for split in ("train", "dev"):
            url = f"https://huggingface.co/datasets/jjzha/{name}/resolve/{revision}/{split}.json"
            urllib.request.urlretrieve(url, data / f"{name}-{split}.json")  # noqa: S310 - fixed https address
            print(f"{name}-{split}.json", hashlib.sha256((data / f"{name}-{split}.json").read_bytes()).hexdigest()[:16])


def train(args, tok) -> None:
    model = Tagger(args.encoder)
    examples = [c for name in ("skillspan", "green") for r in rows(args.data, name, "train") for c in chunks(example(r))]
    steps = args.epochs * (len(examples) // args.batch + 1)
    optimiser = torch.optim.AdamW(
        [{"params": model.enc.parameters(), "lr": args.lr}, {"params": model.heads.parameters(), "lr": args.lr * 10}], weight_decay=0.01
    )
    schedule = get_linear_schedule_with_warmup(optimiser, steps // 10, steps)
    loss_of = nn.CrossEntropyLoss(ignore_index=-100)
    print(len(examples), "examples", steps, "steps", flush=True)
    for epoch in range(args.epochs):
        model.train()
        started, total = time.time(), 0.0
        pool = examples[:]
        random.shuffle(pool)
        size = args.batch
        grouped = [sorted(pool[i : i + size * 40], key=lambda x: len(x[0])) for i in range(0, len(pool), size * 40)]
        batches = [g[i : i + size] for g in grouped for i in range(0, len(g), size)]
        random.shuffle(batches)
        for number, batch in enumerate(batches):
            encoded, labels = batchify(tok, batch)
            logits = model(encoded["input_ids"], encoded["attention_mask"])
            loss = sum(loss_of(logits[k].flatten(0, 1), labels[k].flatten()) for k in HEADS if (labels[k] != -100).any())
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimiser.step()
            schedule.step()
            optimiser.zero_grad()
            total += float(loss.detach())
            if number % 200 == 0:
                print(f"epoch {epoch} {number}/{len(batches)} loss {total / (number + 1):.3f} {time.time() - started:.0f}s", flush=True)
        torch.save(model.state_dict(), args.checkpoint)
        evaluate(model, tok, args.data)


def export(args, tok) -> None:
    from onnxruntime.quantization import QuantType, quantize_dynamic

    model = Tagger(args.encoder)
    model.load_state_dict(torch.load(args.checkpoint, weights_only=True))
    model.eval()

    class Flat(nn.Module):
        def __init__(self):
            super().__init__()
            self.inner = model

        def forward(self, input_ids, attention_mask):
            out = self.inner(input_ids, attention_mask)
            return tuple(out[k] for k in HEADS)

    args.out.mkdir(parents=True, exist_ok=True)
    sample = tok(["export sample sentence"], return_tensors="pt")
    full = args.out / "full.onnx"
    axes = {name: {0: "batch", 1: "length"} for name in ("input_ids", "attention_mask", *HEADS)}
    torch.onnx.export(
        Flat(),
        (sample["input_ids"], sample["attention_mask"]),
        str(full),
        input_names=["input_ids", "attention_mask"],
        output_names=list(HEADS),
        dynamic_axes=axes,
        opset_version=17,
        dynamo=False,
    )
    quantize_dynamic(full, args.out / "model.onnx", weight_type=QuantType.QInt8)
    full.unlink()
    tok.backend_tokenizer.save(str(args.out / "tokenizer.json"))
    bias = dict(zip(("skill", "knowledge", "green"), args.bias, strict=True))
    config = {
        "encoder": args.encoder,
        "heads": {k: {"labels": v, "bias": bias[k], "name": DEFAULT_KIND[k]} for k, v in HEADS.items()},
    }
    (args.out / "config.json").write_text(json.dumps(config, indent=1) + "\n")
    print(f"{args.out / 'model.onnx'}: {(args.out / 'model.onnx').stat().st_size / 1e6:.1f} MB")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--encoder", default="sentence-transformers/all-MiniLM-L12-v2")
    parser.add_argument("--checkpoint", type=Path, default=Path("tagger.pt"))
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--lr", type=float, default=8e-5)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--export", action="store_true")
    parser.add_argument("--bias", type=float, nargs=3, default=(1.0, 1.0, 0.5), help="skill, knowledge, green (chosen on dev)")
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.fetch:
        return fetch(args.data)
    torch.set_num_threads(args.threads)
    random.seed(7)
    torch.manual_seed(7)
    tok = AutoTokenizer.from_pretrained(args.encoder, **({"add_prefix_space": True} if "roberta" in args.encoder else {}))
    return export(args, tok) if args.export else train(args, tok)


if __name__ == "__main__":
    main()
