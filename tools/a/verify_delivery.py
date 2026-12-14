"""Check package files, operation manifest and the exact RA/1.0 fixture."""

import hashlib
import json
import sys
import tempfile
from pathlib import Path


def verify(root):
    metadata = json.loads((root / "handoff/A/manifest.json").read_text(encoding="utf8"))
    files = metadata["files"]
    if metadata["component"] != "A" or metadata["contract_version"] != "RA/1.0":
        raise ValueError("错误的交付清单")
    for relative, expected in files.items():
        path = root / relative
        if (
            path.resolve() != path
            or not path.is_relative_to(root)
            or not path.is_file()
        ):
            raise ValueError("文件缺失或路径不安全 " + relative)
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != expected:
                raise ValueError("SHA-256 不符 " + relative)
    sample = root / "fixtures/a/contract_sample.txt"
    if sample.read_bytes() != "甲方与乙方\f张三查阅《公法》。".encode():
        raise ValueError("统一样本内容有误")
    sys.path.insert(0, str(root / "src"))
    from ra_core import open_core

    with tempfile.TemporaryDirectory() as folder:
        core = open_core(Path(folder))
        try:
            reply = core.call("system.info", {})
            if (
                not reply["ok"]
                or reply["data"]["features"] != metadata["implemented_operations"]
            ):
                raise ValueError("操作清单不一致")
            if (
                reply["data"]["version"] != metadata["component_version"]
                or reply["data"]["contract"] != metadata["contract_version"]
            ):
                raise ValueError("版本不一致")
        finally:
            core.close()
    print(
        f"Verified {len(files)} SHA-256 entries and {len(metadata['implemented_operations'])} operations."
    )


if __name__ == "__main__":
    verify(Path(__file__).resolve().parents[2])
