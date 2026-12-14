"""Offline SHA-256 verification of every tracked component B file after extraction."""

import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[2]
index = json.loads((root / "handoff/B/manifest.json").read_text(encoding="utf8"))
failures = []
for entry in index["files"]:
    name = entry["path"]
    p = (root / name).resolve()
    if (
        not p.is_relative_to(root)
        or not p.is_file()
        or hashlib.sha256(p.read_bytes()).hexdigest() != entry["sha256"]
    ):
        failures.append(name)
if failures:
    raise SystemExit("缺失或变动文件\n" + "\n".join(failures))
print(index["contract_version"], index["component"], len(index["files"]), "SHA-256 OK")
