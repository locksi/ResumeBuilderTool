#!/usr/bin/env python
"""Download the public annotated datasets used by scripts/evaluate_ats.py into eval_data/ (not committed).

SkillSpan (Zhang et al., NAACL 2022) and GREEN (Green et al., LREC 2022), both CC BY 4.0.
Revisions and checksums are pinned so the evaluation is repeatable.
"""

import argparse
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


# Development splits are for tuning; test splits are for reporting only.
DEV = {
    "skillspan": "3732937c6869fe191c749b4efe7ffd597ce84eea1192f09b7fe3bd1eb459e2b4",
    "green": "fdb6eff1a70c9d85a616380956030d2d7676e2098179c8204ea32dfefcd70f0f",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, default=ROOT / "eval_data")
    args = parser.parse_args()
    for name, (revision, digest) in FILES.items():
        for split, expected in (("test", digest), ("dev", DEV[name])):
            url = f"https://huggingface.co/datasets/jjzha/{name}/resolve/{revision}/{split}.json"
            data = httpx.get(url, follow_redirects=True, timeout=60).raise_for_status().content
            if hashlib.sha256(data).hexdigest() != expected:
                raise SystemExit(f"{name} {split}: checksum mismatch")
            # eval_data/<name>/test.json is what evaluate_ats.py reads; the flat names are for the extraction benchmark.
            for target in (args.dir / name / f"{split}.json", args.dir / f"{name}-{split}.json"):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            print(args.dir / f"{name}-{split}.json")


if __name__ == "__main__":
    main()
