"""Print engine capabilities. No core or network calls, no model secrets."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ra_engine import info

print(json.dumps(info(), indent=2, ensure_ascii=False))
