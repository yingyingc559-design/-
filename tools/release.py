"""Allow-list only tracked source areas and new binary artifacts. Never publish."""

import hashlib, subprocess, zipfile
from pathlib import Path
from datetime import datetime, timezone


def source_zip(root, out):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root)
            if (
                not p.is_file()
                or p.is_symlink()
                or any(
                    x in rel.parts
                    for x in (
                        "__pycache__",
                        ".pytest_cache",
                        ".ruff_cache",
                        "build",
                        "dist",
                        ".venv",
                        ".git",
                    )
                )
                or any(x.endswith(".egg-info") for x in rel.parts)
            ):
                continue
            if rel.parts[0] not in (
                "src",
                "docs",
                "scripts",
                "fixtures",
                "tools",
                ".github",
                "packaging",
                "tests",
                "handoff",
                "Templates",
                "licenses",
                "VERSION",
                "pyproject.toml",
                "requirements.in",
                "requirements.lock",
                "dev.in",
                "README.md",
                "AGENTS.md",
                "CHANGELOG.md",
                "THIRD_PARTY_LICENSES.txt",
                ".gitignore",
                ".gitattributes",
            ):
                continue
            if p.suffix not in (
                ".py",
                ".md",
                ".in",
                ".qss",
                ".svg",
                ".sql",
                ".iss",
                ".spec",
                ".ps1",
                ".yml",
                ".ico",
                ".txt",
                ".toml",
                ".lock",
                ".json",
                ".xlsx",
                ".pdf",
            ) and p.name not in ("VERSION", ".gitignore", ".gitattributes"):
                continue
            z.write(p, rel.as_posix())
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None and "src/research_atlas/bootstrap.py" in z.namelist()


def sums(out):
    with (out / "SHA256SUMS.txt").open("w", encoding="utf8") as f:
        for p in sorted(out.rglob("*")):
            if p.is_file() and p != out / "SHA256SUMS.txt":
                with p.open("rb") as inp:
                    f.write(
                        hashlib.file_digest(inp, "sha256").hexdigest()
                        + "  "
                        + p.relative_to(out).as_posix()
                        + "\n"
                    )


if __name__ == "__main__":
    from shutil import copy2

    root = Path(__file__).resolve().parents[1]
    out = root / "release"
    dist = root / "dist/ResearchAtlas"
    assert (dist / "ResearchAtlas.exe").read_bytes()[:2] == b"MZ"
    with zipfile.ZipFile(
        out / "ResearchAtlas-Portable.zip", "w", zipfile.ZIP_DEFLATED
    ) as z:
        for p in sorted(dist.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(dist).as_posix())
        z.writestr("portable.flag", "AtlasData\n")
    source_zip(root, out / "ResearchAtlas-Source.zip")
    history = (
        subprocess.run(
            ["git", "log", "-20", "--format=%h %s"],
            capture_output=True,
            encoding="utf8",
            errors="replace",
        )
        if (root / ".git").exists()
        else None
    )
    (out / "CHANGELOG.md").write_text(
        (root / "CHANGELOG.md").read_text(encoding="utf8")
        + "\n\n"
        + (history.stdout if history else ""),
        encoding="utf8",
    )
    from shutil import copytree

    for folder in ("docs", "Templates", "licenses"):
        copytree(root / folder, out / folder)
    for name in ["THIRD_PARTY_LICENSES.txt", "VERSION"]:
        copy2(root / name, out / name)
    copy2(root / "scripts/smoke-test.ps1", out / "smoke-test.ps1")
    (out / "UNSIGNED.txt").write_text(
        "预发布版本。安装程序与主程序未数字签名。", encoding="utf8"
    )
    sums(out)
