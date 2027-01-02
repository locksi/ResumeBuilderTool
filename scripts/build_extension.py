#!/usr/bin/env python
"""Package extension/ as dist/careerpilot-assistant-<version>.zip. The same sources give the same bytes."""

import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE, DIST = ROOT / "extension", ROOT / "dist"


def build(out: Path = DIST) -> Path:
    version = json.loads((SOURCE / "manifest.json").read_text())["version"]
    out.mkdir(exist_ok=True)
    target = out / f"careerpilot-assistant-{version}.zip"
    with zipfile.ZipFile(target, "w") as archive:
        for path in sorted(p for p in SOURCE.rglob("*") if p.is_file()):
            info = zipfile.ZipInfo(path.relative_to(SOURCE).as_posix(), date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            archive.writestr(info, path.read_bytes())
    return target


if __name__ == "__main__":
    built = build()
    print(built, hashlib.sha256(built.read_bytes()).hexdigest())
