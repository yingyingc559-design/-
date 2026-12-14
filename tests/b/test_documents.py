import hashlib
import os
import zipfile
from pathlib import Path

import pymupdf
import pytest
from conftest import new

from ra_engine.ocr import diagnostic

sample = Path(__file__).resolve().parents[2] / "fixtures/b/contract_sample.txt"


def params(path, ocr="never", **meta):
    return dict(request_id=new(), path=str(path), meta=meta, ocr=ocr)


def commit(core):
    return [p for op, p in core.calls if op == "document.commit"][-1]


def test_contract(api, core):
    assert sample.read_bytes() == "甲方与乙方\f张三查阅《公法》。".encode()
    d = api("document.ingest", params(sample, labels={"2": "十二"}))
    assert not d["duplicate"]
    assert hashlib.sha256(sample.read_bytes()).hexdigest() == commit(core)["sha256"]
    result = core.call("search", dict(q="公法", mode="exact", filters={}, offset=0, limit=50))[
        "data"
    ]
    assert result["total"] == 1
    k = result["items"][0]["anchor"]
    assert k == dict(doc_id=d["doc_id"], page=2, start=5, end=7, text_rev=1)
    assert core.call("citation.resolve", k)["data"]["label"] == "十二"
    assert core.call("citation.resolve", k)["data"]["text"] == "公法"
    p = dict(
        doc_id=d["doc_id"], page=2, request_id=new(), expected_rev=1, text="修订", confirmed=True
    )
    assert api("document.correct", p)["text_rev"] == 2
    assert api("document.correct", dict(p, request_id=new()), False)["code"] == "CONFLICT"
    assert core.call("citation.resolve", k)["data"]["text"] == "公法"
    assert api("document.ingest", params(sample))["duplicate"]


@pytest.mark.parametrize("enc", ["utf-8-sig", "utf-8", "gb18030", "big5"])
def test_enc(api, core, tmp_path, enc):
    p = tmp_path / "书.txt"
    t = (
        "歷史研究文獻資料與文化傳統的關係\r\n中國文化"
        if enc == "big5"
        else "这是中文资料\r\n中国历史研究与文献"
    )
    p.write_bytes(t.encode(enc))
    api("document.ingest", params(p))
    assert commit(core)["pages"][0]["text"] == t


@pytest.mark.parametrize(
    "ext,t",
    [
        ("md", "# Title\n**bold**"),
        ("csv", "A,B\r\n1,2"),
        ("json", '{"a": 42}'),
        ("xml", "<a>史</a>"),
    ],
)
def test_plain(api, core, tmp_path, ext, t):
    p = tmp_path / ("file." + ext)
    p.write_bytes(t.encode())
    api("document.ingest", params(p))
    assert commit(core)["pages"][0]["text"] == t


def test_html(api, core, tmp_path):
    p = tmp_path / "x.html"
    p.write_text(
        '<html><title>标题</title><meta name="author" content="作者"><meta name="date" content="1911"><link rel="canonical" href="https://example.org"><article>正文<script>执行</script><div class="ad">广告</div><a href="foo">引</a></article></html>',
        encoding="utf8",
    )
    api("document.ingest", params(p))
    c = commit(core)
    m = c["meta"]
    assert (m["author"], m["source"], m["title"], m["extra"]["date_raw"]) == (
        "作者",
        "https://example.org",
        "标题",
        "1911",
    )
    assert c["pages"][0]["text"] == "正文引"
    assert m["extra"]["links"][0]["url"] == "foo"


def test_office(api, core, tmp_path):
    from docx import Document
    from openpyxl import Workbook

    p = tmp_path / "a.docx"
    d = Document()
    d.add_heading("Title", 0)
    d.add_paragraph("正文")
    d.add_table(1, 1).cell(0, 0).text = "表格"
    d.save(p)
    api("document.ingest", params(p))
    c = commit(core)
    assert (
        c["pages"][0]["text"] == "Title\n正文\n表格"
        and c["meta"]["extra"]["pagination"] == "logical"
    )
    p = tmp_path / "a.xlsx"
    book = Workbook()
    book.active.append(["=1+1", 42])
    book.save(p)
    api("document.ingest", params(p))
    assert commit(core)["pages"][0]["text"] == "=1+1\t42"


def test_epub(api, core, tmp_path):
    p = tmp_path / "a.epub"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr(
            "META-INF/container.xml", '<container><rootfile full-path="O/book.opf"/></container>'
        )
        z.writestr(
            "O/book.opf",
            '<package><metadata><title>Book</title></metadata><manifest><item id="x" href="c.html"/></manifest><spine><itemref idref="x"/></spine></package>',
        )
        z.writestr("O/c.html", "<p>Hello</p>")
    api("document.ingest", params(p))
    assert commit(core)["pages"][0]["text"] == "Hello"


@pytest.mark.parametrize("suffix", ["pdf", "docx", "json", "xlsx", "xml", "epub"])
def test_broken(api, core, tmp_path, suffix):
    p = tmp_path / ("bad." + suffix)
    p.write_bytes(b"bad data")
    assert api("document.ingest", params(p), False)["code"] == "INVALID"
    assert not core.docs


def test_cancellation(api, core):
    log = []
    assert (
        api(
            "document.ingest",
            params(sample),
            False,
            progress=log.append,
            cancelled=lambda: len(log) > 2,
        )["code"]
        == "CANCELLED"
    )
    assert not core.docs and not core.calls
    core.errors["document.commit"] = "CONFLICT"
    assert api("document.ingest", params(sample), False)["code"] == "CONFLICT"


def test_pdf(api, core, tmp_path, monkeypatch):
    monkeypatch.setenv("RA_NO_OCR", "1")
    p = tmp_path / "n.pdf"
    d = pymupdf.open()
    for n in range(2):
        pg = d.new_page()
        pg.insert_text((72, 45), f"Header {n}")
        pg.insert_text((72, 150), "Archive")
    d.new_page()
    d.save(p)
    data = api("document.ingest", params(p, "auto"))
    c = commit(core)
    assert data["warnings"] and len(c["pages"]) == 3 and c["meta"]["extra"]["repeated_edges"]
    page = c["pages"][1]
    b = page["boxes"][-1]
    assert page["text"][b["start"] : b["end"]].strip() == "Archive"
    assert (
        api("document.ocr", dict(path=str(p), lang="eng", pages=[2]), False)["code"]
        == "UNAVAILABLE"
    )
    q = tmp_path / "e.pdf"
    d.save(q, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="test")
    assert api("document.ingest", params(q), False)["code"] == "DENIED"
    d.close()


def make_image(tmp_path, t, suffix="png"):
    Image = pytest.importorskip("PIL.Image")
    from PIL import ImageDraw, ImageFont

    font = next(
        (
            Path(f)
            for f in [
                os.getenv("RA_TEST_FONT", ""),
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "C:/Windows/Fonts/msyh.ttc",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf" if t.isascii() else "",
            ]
            if Path(f).is_file()
        ),
        None,
    )
    if not font:
        pytest.skip("缺少测试字体")
    im = Image.new("RGB", (880, 150), "white")
    ImageDraw.Draw(im).text((30, 8), t, font=ImageFont.truetype(str(font), 68), fill="black")
    path = tmp_path / ("scan." + suffix)
    if suffix == "tiff":
        im.save(path, save_all=True, append_images=[im])
    else:
        im.save(path)
    return path


@pytest.mark.parametrize(
    "lang,t,suffix",
    [
        ("eng", "Atlas 1900", "png"),
        ("chi_sim", "中国历史资料", "jpeg"),
        ("chi_tra", "歷史研究資料", "tiff"),
        ("jpn", "日本文化研究", "png"),
    ],
)
def test_real_ocr(api, core, tmp_path, lang, t, suffix):
    if lang not in diagnostic()["languages"]:
        pytest.skip("语言包不可用")
    p = make_image(tmp_path, t, suffix)
    n = 2 if suffix == "tiff" else 1
    data = api("document.ocr", dict(path=str(p), lang=lang, pages=[n], options={"psm": 6}))
    x = data["pages"][0]
    assert (
        x["method"] == "ocr"
        and x["page"] == n
        and x["boxes"]
        and 0 <= x["quality"] <= 1
        and data["reports"][str(n)]["tool"]
    )
    assert sum(c in x["text"] for c in t) >= len(t) * 0.65, x
    assert not core.docs


def test_scan(api, core, tmp_path, monkeypatch):
    p = make_image(tmp_path, "Archive 1900")
    q = tmp_path / "s.pdf"
    d = pymupdf.open()
    pg = d.new_page(width=440, height=75)
    pg.insert_image(pg.rect, filename=str(p))
    d.save(q)
    d.close()
    if "eng" in diagnostic()["languages"]:
        api("document.ingest", dict(params(q, "auto", lang="en"), ocr_options=dict(psm=6)))
        x = commit(core)["pages"][0]
        assert x["method"] == "ocr" and "1900" in x["text"]
    monkeypatch.setenv("RA_NO_OCR", "1")
    assert api("document.ingest", params(q, "auto"), False)["code"] == "UNAVAILABLE"


def test_ocr_regions(api, tmp_path):
    if "eng" not in diagnostic()["languages"]:
        pytest.skip("需要英语 OCR")
    p = make_image(tmp_path, "Atlas      1900")
    result = api(
        "document.ocr",
        dict(
            path=str(p),
            lang="eng",
            pages=[1],
            options={
                "regions": [
                    {"rect": [0, 0, 215, 150]},
                    {"rect": [215, 0, 880, 150], "same_row": True},
                ]
            },
        ),
    )
    page = result["pages"][0]
    assert "Atlas" in page["text"] and "\t" in page["text"] and "1900" in page["text"]
    assert {b["region"] for b in page["boxes"]} == {1, 2}
    assert all(page["text"][b["start"] : b["end"]] for b in page["boxes"])


def test_ocr_vertical(api, tmp_path):
    if "chi_tra_vert" not in diagnostic()["languages"]:
        pytest.skip("需要繁体竖排语言包")
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw, ImageFont

    f = Path(os.getenv("RA_TEST_FONT", "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"))
    if not f.is_file():
        pytest.skip("需要 CJK 字体")
    im = Image.new("L", (155, 650), 255)
    draw = ImageDraw.Draw(im)
    for i, c in enumerate("中國歷史研究"):
        draw.text((25, i * 94 + 15), c, font=ImageFont.truetype(str(f), 80), fill=0)
    p = tmp_path / "vertical.png"
    im.save(p)
    x = api("document.ocr", dict(path=str(p), lang="chi_tra_vert", pages=[1]))
    assert x["reports"]["1"]["psm"] == 5 and len(x["pages"][0]["boxes"]) >= 2, x


def test_ocr_cancel(api, core, tmp_path, monkeypatch):
    if "eng" not in diagnostic()["languages"]:
        pytest.skip("需要英语 OCR")
    from ra_engine import ocr

    p = make_image(tmp_path, "Atlas 1900")
    started = []
    fn = ocr.subprocess.Popen

    def launch(*a, **k):
        proc = fn(*a, **k)
        started.append(proc)
        return proc

    monkeypatch.setattr(ocr.subprocess, "Popen", launch)
    e = api(
        "document.ingest", params(p, "always", lang="eng"), False, cancelled=lambda: bool(started)
    )
    assert e["code"] == "CANCELLED" and not core.docs and started[0].poll() is not None


@pytest.mark.parametrize("s,enc", [("你好", "gbk"), ("中国", "gbk"), ("中國", "big5")])
def test_short(api, core, tmp_path, s, enc):
    p = tmp_path / "t.txt"
    p.write_bytes(s.encode(enc))
    api("document.ingest", params(p))
    assert commit(core)["pages"][0]["text"] == s


def test_xml_no_entities(api, core, tmp_path):
    p = tmp_path / "a.xml"
    p.write_bytes(b'<!DOCTYPE x [<!ENTITY t "abc">]><x>&t;</x>')
    assert api("document.ingest", params(p), False)["code"] == "INVALID" and not core.docs


def test_changed_file(api, core, tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes(b"a")

    def change(e):
        if "准备提交" in e["message"]:
            p.write_bytes(b"b")

    assert api("document.ingest", params(p), False, progress=change)["code"] == "CONFLICT"
    assert not core.docs


def test_blank_warning(api, tmp_path):
    if "eng" not in diagnostic()["languages"]:
        pytest.skip("需要英语 OCR")
    p = make_image(tmp_path, "")
    result = api("document.ocr", dict(path=str(p), lang="eng", pages=[1]))
    assert result["pages"][0]["quality"] == 0 and any("质量偏低" in w for w in result["warnings"])
