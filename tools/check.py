"""One version source, RA contracts, operation registry and packager inputs."""

import sys, json, ast
from pathlib import Path
import yaml
from ra_core.api import OPS, WRITES
from ra_engine import OPS as B
from ra_engine.analysis import TYPES
from research_atlas import __version__

root = Path(__file__).resolve().parents[1]
assert sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32
assert __version__ == (root / "VERSION").read_text().strip()
for p in (root / "src").rglob("*.py"):
    for n in ast.walk(ast.parse(p.read_bytes())):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            modules = (
                [n.module or ""]
                if isinstance(n, ast.ImportFrom)
                else [a.name for a in n.names]
            )
            assert all(
                m.split(".")[0] not in ("tests", "fakes", "pytest", "pytestqt")
                for m in modules
            )
for y in (root / ".github/workflows").glob("*.yml"):
    assert yaml.safe_load(y.read_bytes())["jobs"]
index = {
    "version": __version__,
    "contract": "RA/1.0",
    "core": {
        k: {"request_id": k in WRITES, "handler": f.__module__ + "." + f.__name__}
        for k, f in sorted(OPS.items())
    },
    "engine": {k: v or "info" for k, v in sorted(B.items())},
    "analysis": sorted(TYPES),
}
registry = root / "docs" / "operations.json"
if "--update" in sys.argv:
    registry.write_text(
        json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
assert json.loads(registry.read_bytes()) == index
print(__version__, len(OPS), len(B), len(TYPES))
