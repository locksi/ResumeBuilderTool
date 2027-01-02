#!/usr/bin/env python
"""Download the two small pretrained models used for meaning-based matching (47 MB, Apache-2.0).

    uv run python scripts/fetch_models.py [--dir models]

Revisions and checksums are pinned. The skill tagger is trained here and ships with the source, so it is not fetched.
"""

import argparse
import hashlib
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
MODELS = {
    "all-MiniLM-L6-v2": (
        "sentence-transformers/all-MiniLM-L6-v2",
        "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        {
            "onnx/model_quint8_avx2.onnx": "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21",
            "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
        },
    ),
    "ms-marco-MiniLM-L6-v2": (
        "cross-encoder/ms-marco-MiniLM-L6-v2",
        "233902d25c440f23af6f7d6e94d2946bac0bee0a",
        {
            "onnx/model_quint8_avx2.onnx": "c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9",
            "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
        },
    ),
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, default=ROOT / "models")
    args = parser.parse_args()
    for name, (repository, revision, files) in MODELS.items():
        for remote, digest in files.items():
            target = args.dir / name / ("model.onnx" if remote.endswith(".onnx") else remote)
            if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == digest:
                print(f"{target}: already present")
                continue
            url = f"https://huggingface.co/{repository}/resolve/{revision}/{remote}"
            data = httpx.get(url, follow_redirects=True, timeout=120).raise_for_status().content
            if hashlib.sha256(data).hexdigest() != digest:
                raise SystemExit(f"{url}: checksum mismatch")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            print(target)


if __name__ == "__main__":
    main()
