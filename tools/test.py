import subprocess, sys, os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.chdir(root)
os.environ["PYTHONPATH"] = str(root / "src")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
out = root / "reports"
out.mkdir(exist_ok=True)
if __name__ == "__main__":
    failed = []
    for group in ("a", "b", "c", "contract", "integration", "e2e"):
        r = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-rs",
                f"tests/{group}",
                f"--junitxml={out / group}.xml",
                "--tb=short",
            ],
            timeout=600,
        )
        if r.returncode:
            failed.append(group)
    if failed:
        raise SystemExit("失败 " + str(failed))
