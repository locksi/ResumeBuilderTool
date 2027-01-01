#!/usr/bin/env python
"""Download the public annotated datasets used by scripts/evaluate_ats.py into eval_data/ (not committed).

SkillSpan (Zhang et al., NAACL 2022) and GREEN (Green et al., LREC 2022), both CC BY 4.0.
Revisions and checksums are pinned so the evaluation is repeatable.
"""

import hashlib
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
FILES = {
    "skillspan": (
        "33062e6bd0e03a5e01ae299ce0518f4613ef4298",
        "8438eda34939a5877b984ea5daf9e6ff39b2d5c7e3d73cca0499d3de3784d24a",
    ),
    "green": ("a3500da00e98b04ba7af65a230586f6432755bb7", "9fbb0da5e6c3da2c66d76de9f3e568c2489c2ac9e233c079659b97396ea7c5fc"),
}


def main() -> None:
    for name, (revision, digest) in FILES.items():
        url = f"https://huggingface.co/datasets/jjzha/{name}/resolve/{revision}/test.json"
        data = httpx.get(url, follow_redirects=True, timeout=60).raise_for_status().content
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"{name}: checksum mismatch")
        target = ROOT / "eval_data" / name / "test.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        print(target)


if __name__ == "__main__":
    main()
