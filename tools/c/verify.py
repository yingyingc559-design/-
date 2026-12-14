"""Verify all bytes, extract in isolation and run pytest-qt and real Qt rendering."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("archive",type=Path)
    p.add_argument("--out",type=Path,default=Path("qa-c"))
    p.add_argument("--all-dpi",action="store_true")
    args = p.parse_args()
    archive = args.archive.resolve()
    expected = Path(str(archive)+".sha256").read_text(encoding="ascii").split()[0]
    if sha(archive)!=expected:
        raise ValueError("ZIP SHA-256 不匹配")
    out = args.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with zipfile.ZipFile(archive) as z:
            if z.testzip() or len(set(z.namelist()))!=len(z.namelist()):
                raise ValueError("ZIP 损坏或包含重复项")
            for file in z.namelist():
                if not (root/file).resolve().is_relative_to(root.resolve()):
                    raise ValueError("非法路径")
            z.extractall(root)
        mp = root/"handoff"/"C"/"manifest.json"
        manifest = json.loads(mp.read_text(encoding="utf-8"))
        actual = {f.relative_to(root).as_posix():sha(f) for f in root.rglob("*") if f.is_file() and f!=mp}
        if actual!=manifest["files"]:
            raise ValueError("清单校验失败")
        env = dict(os.environ,QT_QPA_PLATFORM="offscreen",QT_API="pyside6",PYTHONDONTWRITEBYTECODE="1",PYTHONPATH="")
        def run(cmd,env):
            return subprocess.run([sys.executable,*cmd],env=env,cwd=root,timeout=240,check=False).returncode
        code = run(["-m","pytest","tests/c","-q","--junitxml",str(out/"results.xml")],env)
        matrix = [(1366,768,"1")]
        if args.all_dpi:
            matrix = [(w,h,scale) for w,h in [(1366,768),(1920,1080),(2560,1440)] for scale in ["1","1.25","1.5","2"]]
        for w,h,scale in matrix:
            dest = out/f"{w}x{h}-{scale}"
            code |= run(["tools/c/preview.py","--shots",str(dest),"--width",str(round(w/float(scale))),
                         "--height",str(round(h/float(scale)))],dict(env,QT_SCALE_FACTOR=scale))
        code |= run(["tools/c/preview.py","--shots",str(out/"dark"),"--dark"],env)
        return code


if __name__=="__main__":
    raise SystemExit(main())
