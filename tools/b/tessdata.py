"""Verify or explicitly fetch pinned Tesseract data. Never called by the engine."""

import argparse
import hashlib
import tempfile
from pathlib import Path

ROOT = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/"
HASH = {
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "chi_sim": "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730",
    "chi_tra": "529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b",
    "chi_tra_vert": "1df02a4b210e5c217b783819538b63e9dfe6904e2b5e53b62664f1b9f7a989d0",
    "jpn": "1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d",
}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dest", type=Path)
    ap.add_argument("languages", nargs="+", choices=sorted(HASH))
    ap.add_argument("--download", action="store_true", help="fetch missing files via HTTPS")
    args = ap.parse_args()
    for code in args.languages:
        f = args.dest / (code + ".traineddata")
        if not f.exists() and args.download:
            import httpx

            args.dest.mkdir(parents=True, exist_ok=True)
            r = httpx.get(ROOT + f.name, timeout=60, follow_redirects=False)
            r.raise_for_status()
            if hashlib.sha256(r.content).hexdigest() != HASH[code]:
                raise SystemExit("校验失败，已放弃下载 " + code)
            with tempfile.NamedTemporaryFile(dir=args.dest, delete=False) as tmp:
                tmp.write(r.content)
            Path(tmp.name).replace(f)
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != HASH[code]:
            raise SystemExit(f"文件缺失或摘要不符，未覆盖原文件 {f}")
        print(code, "OK", HASH[code])


if __name__ == "__main__":
    main()
