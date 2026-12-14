from importlib.metadata import distribution, PackageNotFoundError
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
dest = root / "licenses"
dest.mkdir(exist_ok=True)
lines = [
    "Research Atlas 1.0.0b1   第三方依赖及许可索引",
    "此源码包只分发项目源码、模板及许可说明。依赖通过锁文件安装，平台特有文件以安装介质为准。",
    "PyMuPDF / MuPDF 采用 AGPL 或商业许可。对外分发前应核实整个组合软件的许可兼容性、对应源码提供及所需授权。",
    "PySide6 / Qt 动态库按模块核查 LGPL / GPL / 商业许可，保留替换能力、声明和适用源码获取方式。",
    "CPython 为 PSF License，SQLite 核心为公有领域。Inno Setup、Tesseract 及语言包另行安装，适用各自许可。",
    "https://www.python.org/psf/license/  https://sqlite.org/copyright.html  https://www.qt.io/licensing/",
    "https://pymupdf.readthedocs.io/en/latest/about.html  https://jrsoftware.org/isinfo.php",
    "用户提供 A/B/C 源码。本次仅按授权私下交付，未获公开再许可。",
    "",
]
for line in (root / "requirements.lock").read_text().splitlines():
    if not re.match(r"^[a-zA-Z]", line):
        continue
    name = line.split("==")[0]
    try:
        d = distribution(name)
    except PackageNotFoundError:
        lines.append(
            line + "   平台依赖，安装前检查 https://pypi.org/project/" + name + "/"
        )
        continue
    m = d.metadata
    info = (
        m.get("License-Expression")
        or m.get("License")
        or ", ".join(c for c in m.get_all("Classifier", []) if c.startswith("License"))
        or "参见上游许可"
    )
    lines.append(
        f"{name} {d.version}    {info.splitlines()[0][:180]}    https://pypi.org/project/{name}/{d.version}/"
    )
    for f in d.files or []:
        if ".dist-info/" not in str(f) and str(f) != "opencc/NOTICE.txt":
            continue
        if not re.search("licen[cs]e|notice|copying", f.name, re.I):
            continue
        try:
            content = Path(d.locate_file(f)).read_text(encoding="utf8")
        except (OSError, UnicodeError):
            continue
        (dest / (name + "-" + f.name + ".txt")).write_text(content, encoding="utf8")
(root / "THIRD_PARTY_LICENSES.txt").write_text("\n".join(lines) + "\n", encoding="utf8")
