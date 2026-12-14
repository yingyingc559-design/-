"""Bounded parsers. A parser yields each page once and may enrich the metadata."""

import csv
import hashlib
import io
import json
import posixpath
import re
import threading
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

from .base import (
    LEVELS,
    Error,
    check,
    encode,
    integer,
    interval,
    obj,
    string,
    uid,
)

PARSERS = {}
PDF_LOCK = threading.RLock()
MIB = 1024**2


def parser(*suffixes):
    def install(fn):
        for suffix in suffixes:
            PARSERS[suffix] = fn
        return fn

    return install


def page(n, text, boxes=None):
    return dict(page=n, text=text, method="native", quality=None, boxes=boxes or [])


def validate(p):
    path = Path(string(p["path"])).resolve(strict=True)
    check(path.is_file() and path.stat().st_size > 0, "文件为空或不是普通文件")
    ext = path.suffix.lower()[1:]
    check(ext in PARSERS, "不支持此格式", extension=ext)
    check(
        path.stat().st_size <= (512 if ext in ("pdf", "tif", "tiff") else 48) * MIB,
        "文件超过安全读取上限，请分卷",
    )
    if ext in ("epub", "docx", "xlsx"):
        with zipfile.ZipFile(path) as z:
            check(
                len(z.filelist) < 10000
                and sum(f.file_size for f in z.filelist) < 96 * MIB,
                "压缩内容过大",
            )
            check(
                not any(f.flag_bits & 1 for f in z.filelist),
                "加密文件需先授权解密",
                "DENIED",
            )
    return path, ext


def decode(b):
    if b.startswith((b"\xff\xfe", b"\xfe\xff")):
        return b.decode("utf-16"), "utf-16"
    check(b"\0" not in b, "文本中含 NUL，请检查文件格式")
    try:
        return b.decode("utf-8-sig"), "utf-8-sig" if b.startswith(
            b"\xef\xbb\xbf"
        ) else "utf-8"
    except UnicodeDecodeError:
        pass
    from charset_normalizer import from_bytes

    best = from_bytes(b, cp_isolation=["gb18030", "big5", "cp950"]).best()
    # Very short samples can decode cleanly in both GB and Big5.
    common = set(
        "一是在了不和有这這人中大为為上个個國国我以要他时時来來用们們生到作地于出就分对對成会會可主发發年動动同工也能下过過子说說多经經地法甲乙方文書书资料資歷歷史研究你好測試测试中國漢汉字简簡体體繁學学社会會與与的"
    )
    choices = []
    for enc in dict.fromkeys([best.encoding if best else "gb18030", "gb18030", "big5"]):
        try:
            text = b.decode(enc)
            score = sum((c in common) - 3 * ("\ue000" <= c <= "\uf8ff") for c in text)
            choices.append((score, text, enc))
        except UnicodeDecodeError:
            continue
    if choices:
        return max(choices, key=lambda x: x[0])[1:]
    raise Error("INVALID", "无法识别文字编码，请指定编码")


def read(path, m, w):
    b = path.read_bytes()
    code = m["extra"].get("encoding")
    if code:
        check(
            code.lower()
            in (
                "utf-8",
                "utf-8-sig",
                "utf-16",
                "gbk",
                "gb18030",
                "big5",
                "cp950",
                "shift_jis",
                "cp1252",
            ),
            "不支持指定编码",
        )
        return b.decode(code)
    t, c = decode(b)
    m["extra"]["encoding"] = c
    if c not in ("utf-8", "utf-8-sig", "utf-16"):
        w.append(f"推测编码 {c}，请核对原文")
    return t


@parser("txt", "md", "markdown", "csv", "json", "xml")
def plain(ctx, path, m, w):
    t = read(path, m, w)
    ext = path.suffix.lower()
    if ext == ".json":
        json.loads(t)
    if ext == ".xml":
        from defusedxml.ElementTree import fromstring

        fromstring(t, forbid_dtd=True)
    if ext == ".csv":
        rows = csv.reader(io.StringIO(t, newline=""), strict=True)
        m["extra"]["columns"] = next(rows, [])
        for j, _ in enumerate(rows):
            if j % 1000 == 0:
                ctx.tick()
    if ext in (".md", ".markdown"):
        a = re.search(r"^#\s+(.+)", t, re.M)
        if a:
            m.setdefault("title", a[1].strip())
    for n, v in enumerate(t.split("\f"), 1):
        yield page(n, v)


def html_body(t, m):
    from lxml import html

    root = html.document_fromstring(t, parser=html.HTMLParser(no_network=True))
    for node in root.xpath(
        "//script|//style|//nav|//aside|//noscript|//iframe|//form|//template|//footer|//*[@hidden]"
    ):
        node.drop_tree()
    for node in root.xpath("//*[@class or @id]"):
        if re.search(
            r"(?:^|[\s_-])(ads?|advertisement|banner|sponsor|popup)(?:$|[\s_-])",
            node.get("class", "") + " " + node.get("id", ""),
            re.I,
        ):
            if node.getparent() is not None:
                node.drop_tree()
    for key, xpath in [
        ("title", "//title/text()|//h1/text()"),
        ("author", '//meta[@name="author"]/@content'),
        (
            "source",
            '//link[@rel="canonical"]/@href|//meta[@property="og:url"]/@content',
        ),
    ]:
        values = root.xpath(xpath)
        if values:
            m.setdefault(key, values[0].strip())
    dates = root.xpath(
        '//meta[@name="date" or @property="article:published_time"]/@content|//time/@datetime'
    )
    if dates:
        m["extra"]["date_raw"] = dates[0]
    m["extra"]["links"] = [
        dict(text=a.text_content().strip()[:200], url=a.get("href"))
        for a in root.xpath("//a[@href]")[:500]
    ]
    body = (
        root.xpath("//article")
        or root.xpath("//main")
        or root.xpath("//body")
        or [root]
    )[0]
    for e in body.xpath(".//br|.//p|.//div|.//li|.//h1|.//h2|.//tr"):
        e.tail = "\n" + (e.tail or "")
    return "\n".join(s.strip() for s in body.text_content().splitlines() if s.strip())


@parser("htm", "html")
def web(ctx, path, m, w):
    m["extra"]["pagination"] = "logical"
    yield page(1, html_body(read(path, m, w), m))


@parser("docx")
def word(ctx, path, m, w):
    from docx import Document
    from docx.table import Table

    doc = Document(path)
    for k in ("title", "author"):
        val = getattr(doc.core_properties, k)
        if val:
            m.setdefault(k, val)
    lines = []
    headings = []
    for x in doc.iter_inner_content():
        ctx.tick()
        if isinstance(x, Table):
            lines.extend("\t".join(c.text for c in row.cells) for row in x.rows)
        else:
            if x.style and x.style.name.startswith(("Heading", "Title")):
                headings.append(len(lines) + 1)
                if x.text.strip():
                    m.setdefault("title", x.text.strip())
            lines.append(x.text)
    m["extra"].update(pagination="logical", heading_lines=headings)
    w.append("DOCX 为单个逻辑单元，无法确定排版页码")
    yield page(1, "\n".join(lines))


@parser("xlsx")
def sheets(ctx, path, m, w):
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        m["extra"].update(pagination="sheet", sheets=wb.sheetnames)
        for i, s in enumerate(wb.worksheets, 1):
            check((s.max_column or 1) * (s.max_row or 1) <= 1000000, "工作表过大")
            lines = []
            size = 0
            for row in s.values:
                ctx.tick()
                line = "\t".join("" if v is None else str(v) for v in row)
                size += len(line) + 1
                check(size <= 6000000, "工作表过大")
                lines.append(line)
            yield page(i, "\n".join(lines))
    finally:
        wb.close()


@parser("epub")
def epub(ctx, path, m, w):
    from defusedxml.ElementTree import fromstring

    with zipfile.ZipFile(path) as z:
        container = fromstring(z.read("META-INF/container.xml"), forbid_dtd=True)
        opf = container.find(".//{*}rootfile").attrib["full-path"]
        book = fromstring(z.read(opf), forbid_dtd=True)
        for k, tag in [("title", "title"), ("author", "creator"), ("lang", "language")]:
            val = book.findtext(".//{*}" + tag)
            if val:
                m.setdefault(k, val)
        files = {
            a.get("id"): a.get("href") for a in book.findall(".//{*}manifest/{*}item")
        }
        m["extra"]["pagination"] = "spine"
        for i, x in enumerate(book.findall(".//{*}spine/{*}itemref"), 1):
            f = posixpath.normpath(
                posixpath.join(
                    posixpath.dirname(opf), unquote(files[x.get("idref")].split("#")[0])
                )
            )
            t, _ = decode(z.read(f))
            yield page(i, html_body(t, {"extra": {}}))


def garbled(t):
    return bool(t) and (
        sum(ch == "\ufffd" or "\ue000" <= ch <= "\uf8ff" for ch in t) / len(t) > 0.03
        or t.count("(cid:") >= 3
    )


def check_pdf(doc):
    check(doc.is_pdf, "格式不是 PDF")
    check(not doc.needs_pass, "PDF 已加密，请先在获得授权后解密", "DENIED")
    check(0 < len(doc) <= 20000, "PDF 页数无效")


@parser("pdf")
def pdf(ctx, path, m, w):
    import pymupdf

    edges = Counter()
    with PDF_LOCK, pymupdf.open(path) as doc:
        check_pdf(doc)
        for k in ("title", "author"):
            if doc.metadata.get(k):
                m.setdefault(k, doc.metadata[k])
        for n, x in enumerate(doc, 1):
            ctx.tick(n - 1, len(doc), "提取 PDF 文字")
            blocks = [
                b for b in x.get_text("blocks", sort=True) if b[6] == 0 and b[4].strip()
            ]
            width = x.cropbox.width
            left = [b for b in blocks if b[2] <= width * 0.52]
            right = [b for b in blocks if b[0] >= width * 0.48 and b[2] > width * 0.52]
            middle = [b for b in blocks if b[0] < width * 0.48 and b[2] > width * 0.52]
            if left and right:
                top = min(b[1] for b in left + right)
                bottom = max(b[3] for b in left + right)
                if all(b[3] <= top or b[1] >= bottom for b in middle) and min(
                    max(b[3] for b in col) for col in (left, right)
                ) > max(min(b[1] for b in col) for col in (left, right)):
                    blocks = (
                        [b for b in middle if b[3] <= top]
                        + left
                        + right
                        + [b for b in middle if b[1] >= bottom]
                    )
                    w.append(f"第 {n} 页按双栏推测阅读顺序")
            boxes = []
            parts = []
            pos = 0
            for b in blocks:
                t = b[4]
                parts.append(t)
                role = (
                    "header"
                    if b[3] < 0.12 * x.cropbox.height
                    else "footer"
                    if b[1] > 0.88 * x.cropbox.height
                    else "body"
                )
                if role != "body":
                    edges[(role, re.sub(r"\d+", "#", t.strip())[:120])] += 1
                boxes.append(
                    dict(
                        rect=list(b[:4]),
                        unit="pt",
                        start=pos,
                        end=pos + len(t),
                        role=role,
                    )
                )
                pos += len(t)
            if not blocks:
                w.append(
                    f"第 {n} 页"
                    + (
                        "含图像，无文字层，可能为扫描件"
                        if x.get_images()
                        else "空白或无可提取文字"
                    )
                )
            yield page(n, "".join(parts), boxes)
    m["extra"]["repeated_edges"] = [
        dict(role=r, pattern=t, count=c) for (r, t), c in edges.items() if c >= 2
    ]


@parser("png", "jpg", "jpeg", "tif", "tiff")
def pictures(ctx, path, m, w):
    from PIL import Image

    with Image.open(path) as im:
        check(im.format in ("JPEG", "PNG", "TIFF"), "不支持的图片格式")
        for n in range(integer(im.n_frames if hasattr(im, "n_frames") else 1, 1, 5000)):
            im.seek(n)
            check(im.width * im.height <= 40000000, "图片分辨率过高")
            im.load()
            yield page(n + 1, "")


def hash_file(ctx, path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(MIB):
            ctx.tick()
            h.update(chunk)
    return h.hexdigest()


def ingest(ctx, p):
    from .ocr import scan

    request_id = uid(p["request_id"])
    mode = p["ocr"]
    check(mode in ("auto", "always", "never"), "OCR 策略无效")
    m = {**obj(p["meta"])}
    m["extra"] = {**obj(m.get("extra", {}))}
    m.setdefault("level", "L2")
    m.setdefault("allow_remote", False)
    check(m["level"] in LEVELS and type(m["allow_remote"]) is bool, "隐私设置无效")
    check(m["level"] == "L1" or not m["allow_remote"], "非公开资料禁止外发", "DENIED")
    for field in ("title", "author", "lang", "edition", "source"):
        if m.get(field) is not None:
            string(m[field])
        elif field in m:
            del m[field]
    interval(m.get("public_at"))
    for field in (
        "parse_warnings",
        "ocr_reports",
        "repeated_edges",
        "heading_lines",
        "pagination",
    ):
        m["extra"].pop(field, None)
    w = []
    pages = []
    size = 0
    box_count = 0
    try:
        path, ext = validate(p)
        digest = hash_file(ctx, path)
        can_scan = PARSERS[ext] in (pictures, pdf)
        check(can_scan or mode != "always", "此格式不支持 OCR")
        for x in PARSERS[ext](ctx, path, m, w):
            n = x["page"]
            ctx.tick(n - 1, None, f"检查第 {n} 页")
            bad = garbled(x["text"])
            if bad:
                w.append(f"第 {n} 页疑似乱码")
            if (
                can_scan
                and mode != "never"
                and (mode == "always" or bad or not x["text"].strip())
            ):
                try:
                    scanned, report = scan(
                        ctx,
                        path,
                        n,
                        m.get("lang") or "eng",
                        obj(p.get("ocr_options", {})),
                        w,
                    )
                    m["extra"].setdefault("ocr_reports", {})[str(n)] = report
                    if scanned["text"] or mode == "always":
                        x = scanned
                except Error as err:
                    if (
                        mode != "auto"
                        or err.error["code"] != "UNAVAILABLE"
                        or err.error["details"].get("reason") == "timeout"
                    ):
                        raise
                    w.append(f"第 {n} 页 OCR 不可用，保留原文字层")
            if not x["text"].strip():
                w.append(f"第 {n} 页无文字")
            size += len(x["text"])
            box_count += len(x["boxes"])
            check(
                size <= 12000000 and n <= 20000 and box_count <= 200000,
                "内容超出单次提交限制，请分卷",
            )
            pages.append(x)
    except (Error, ImportError, FileNotFoundError, PermissionError):
        raise
    except Exception as e:
        raise Error(
            "INVALID", "文件损坏、编码不正确或格式不受支持", reason=type(e).__name__
        ) from e
    check(pages, "文件无页面")
    check(
        any(x["text"].strip() for x in pages),
        "未提取到文字，未提交，请核对源文件和 OCR 配置",
        "UNAVAILABLE",
        warnings=w,
    )
    for k, v in dict(
        title=path.stem,
        author=None,
        edition=None,
        source=None,
        lang=None,
        public_at=None,
        labels={},
    ).items():
        m.setdefault(k, v)
    string(m["title"])
    for k, v in obj(m["labels"]).items():
        check(
            str(integer(int(k), 1, len(pages))) == k and isinstance(v, str),
            "印刷页码映射错误",
        )
    m["extra"]["parse_warnings"] = w
    check(len(encode(m)) < 4 * MIB, "元数据过大")
    ctx.tick(len(pages), len(pages), "核对文件并准备提交")
    check(hash_file(ctx, path) == digest, "处理中源文件已改变", "CONFLICT")
    data = ctx.call(
        "document.commit",
        request_id=request_id,
        path=str(path),
        sha256=digest,
        meta=m,
        pages=pages,
    )
    return dict(doc_id=data["doc_id"], duplicate=data["duplicate"], warnings=w)


def correct(ctx, p):
    check(
        isinstance(p["text"], str) and p.get("confirmed") is True, "人工校订需明确确认"
    )
    return ctx.call(
        "document.revise",
        request_id=uid(p["request_id"]),
        doc_id=uid(p["doc_id"]),
        page=integer(p["page"]),
        expected_rev=integer(p["expected_rev"]),
        text=p["text"],
    )
