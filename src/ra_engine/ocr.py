"""Tesseract CLI adapter. No shell, language downloads or automatic revision."""

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from functools import lru_cache
from pathlib import Path

from .base import Error, array, check, integer, obj, string
from .documents import MIB, PARSERS, PDF_LOCK, check_pdf, pdf, pictures, validate

LANG = {
    "zh": "chi_sim",
    "zh-cn": "chi_sim",
    "zh-hans": "chi_sim",
    "zh-hant": "chi_tra",
    "zh-tw": "chi_tra",
    "en": "eng",
    "ja": "jpn",
    "fr": "fra",
    "de": "deu",
    "la": "lat",
    "grc": "grc",
    "he": "heb",
    "ar": "ara",
}


def config():
    return (
        shutil.which(os.getenv("RA_TESSERACT", "tesseract")),
        os.getenv("RA_TESSDATA"),
        os.getenv("RA_NO_OCR") == "1",
    )


@lru_cache(8)
def diagnose(exe, folder, disabled):
    import importlib.util

    d = dict(
        available=False,
        executable=exe,
        tessdata=folder,
        disabled=disabled,
        version=None,
        languages=[],
        pillow=importlib.util.find_spec("PIL") is not None,
    )
    if disabled or not exe:
        return d

    def read(args):
        return (
            subprocess.check_output(
                [exe] + args,
                stderr=subprocess.STDOUT,
                timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            .decode("utf8", "replace")
            .splitlines()
        )

    try:
        d["version"] = read(["--version"])[0]
        d["languages"] = read(
            (["--tessdata-dir", folder] if folder else []) + ["--list-langs"]
        )[1:]
        d["available"] = bool(d["languages"] and d["pillow"])
    except (IndexError, subprocess.SubprocessError, OSError):
        pass
    return d


def diagnostic():
    return dict(diagnose(*config()))


def render(path, n, opt):
    from PIL import Image, ImageOps

    if path.suffix.lower() == ".pdf":
        import pymupdf

        with PDF_LOCK, pymupdf.open(path) as doc:
            check_pdf(doc)
            integer(n, 1, len(doc))
            x = doc[n - 1]
            dpi = integer(opt.get("dpi", 300), 100, 500)
            check(
                x.rect.width * x.rect.height * (dpi / 72) ** 2 < 40000000,
                "PDF 渲染尺寸过大",
            )
            pix = x.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
            im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    else:
        with Image.open(path) as src:
            integer(n, 1, getattr(src, "n_frames", 1))
            src.seek(n - 1)
            check(src.width * src.height < 40000000, "图片分辨率过高")
            im = ImageOps.exif_transpose(src).convert("L")
    angle = opt.get("rotate", 0)
    check(type(angle) in (int, float) and -360 <= angle <= 360, "旋转角度不合法")
    if angle:
        im = im.rotate(
            angle, expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC
        )
    if "crop" in opt:
        a, b, c, d = map(lambda v: integer(v, 0), array(opt["crop"]))
        check(a < c <= im.width and b < d <= im.height, "裁剪区域无效")
        im = im.crop((a, b, c, d))
    return ImageOps.autocontrast(im)


def scan(ctx, path, n, lang, opt, w):
    info = diagnostic()
    check(info["available"], "请安装或启用 Tesseract、语言包及 Pillow", "UNAVAILABLE")
    languages = [LANG.get(s, s) for s in string(lang).lower().split("+")]
    check(
        all(
            re.fullmatch("[a-z_0-9]+", s) and s in info["languages"] for s in languages
        ),
        "缺少 OCR 语言包",
        "UNAVAILABLE",
        languages=languages,
    )
    code = "+".join(languages)
    if "regions" in opt:
        regions = array(opt["regions"])
        check(1 <= len(regions) <= 48 and "crop" not in opt, "分区数量应为 1 至 48")
        text = ""
        boxes = []
        reports = []
        for j, region in enumerate(regions):
            ctx.tick()
            region = obj(region)
            args = {k: v for k, v in opt.items() if k != "regions"}
            args.update(crop=region["rect"], psm=region.get("psm", args.get("psm", 6)))
            part, report = scan(ctx, path, n, region.get("lang", lang), args, w)
            if j:
                text += "\t" if region.get("same_row") is True else "\n"
            x, y = region["rect"][:2]
            for box in part["boxes"]:
                a, b, c, h = box["rect"]
                boxes.append(
                    {
                        **box,
                        "rect": [x + a, y + b, x + c, y + h],
                        "region": j + 1,
                        "start": len(text) + box["start"],
                        "end": len(text) + box["end"],
                    }
                )
            text += part["text"]
            reports.append(report)
        quality = round(sum(b["quality"] for b in boxes) / max(1, len(boxes)), 5)
        return dict(
            page=n, text=text, method="ocr", quality=quality, boxes=boxes
        ), dict(tool=info["version"], regions=reports, reviewed=False)
    im = render(path, n, opt)
    psm = integer(opt.get("psm", 5 if "_vert" in code else 3), 3, 13)
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        image = root / "scan.png"
        im.save(image)
        args = [info["executable"], str(image), str(root / "out")]
        if info["tessdata"]:
            args += ["--tessdata-dir", info["tessdata"]]
        args += ["-l", code, "--psm", str(psm), "-c", "tessedit_create_tsv=1"]
        ctx.tick()
        with subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc:
            try:
                while proc.poll() is None:
                    ctx.sleep(0.07)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        f = root / "out.tsv"
        check(
            proc.returncode == 0 and f.exists() and f.stat().st_size < 32 * MIB,
            "识别工具执行失败或输出过大",
            "UNAVAILABLE",
        )
        parts = []
        pos = 0
        boxes = []
        last = None
        scores = []
        for line in f.read_text(encoding="utf8").splitlines()[1:]:
            cols = line.split("\t", 11)
            if len(cols) != 12 or cols[0] != "5" or not cols[-1].strip():
                continue
            a, b, width, height = map(int, cols[6:10])
            s = cols[-1]
            group = cols[2:5]
            gap = "" if last is None else "\n" if group != last else " "
            if gap == " " and re.search(r"[\u3040-\u9fff]", parts[-1][-1] + s[0]):
                gap = ""
            pos += len(gap)
            last = group
            parts.extend([gap, s])
            score = round(min(1, max(0, float(cols[10]) / 100)), 5)
            scores.append(score)
            boxes.append(
                dict(
                    rect=[a, b, a + width, b + height],
                    unit="px",
                    start=pos,
                    end=pos + len(s),
                    quality=score,
                    tool=info["version"],
                )
            )
            pos += len(s)
    quality = round(sum(scores) / max(1, len(scores)), 5)
    if quality < 0.7:
        w.append(f"第 {n} 页识别质量偏低，请人工复核")
    w.append(f"第 {n} 页为 {info['version']} ({code}) 未核准候选")
    return dict(
        page=n, text="".join(parts), method="ocr", quality=quality, boxes=boxes
    ), dict(
        tool=info["version"],
        lang=code,
        psm=psm,
        pixels=list(im.size),
        settings=opt,
        reviewed=False,
    )


def recognize(ctx, p):
    try:
        path, ext = validate(p)
        check(PARSERS[ext] in (pdf, pictures), "只支持图片和 PDF OCR")
        nums = array(p["pages"])
        check(
            0 < len(nums) <= 200 and len(set(nums)) == len(nums),
            "请选择 1 至 200 个不重复的页码",
        )
        w = []
        pages = []
        reports = {}
        count = 0
        for i, n in enumerate(nums):
            ctx.tick(i, len(nums), "本地 OCR")
            result, reports[str(n)] = scan(
                ctx, path, integer(n), p["lang"], obj(p.get("options", {})), w
            )
            count += len(result["boxes"])
            check(count <= 200000, "请减少一次识别的页数")
            pages.append(result)
        ctx.tick(len(nums), len(nums), "识别完成")
        return dict(pages=pages, warnings=w, reports=reports)
    except (FileNotFoundError, PermissionError):
        raise
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        raise Error("INVALID", "无法读取影像文件") from exc
