import csv
import html
import json
import os
from pathlib import Path
from uuid import uuid4
from PySide6.QtGui import QTextDocument, QPdfWriter
from .jobs import failure, success


def table_data(headers, rows):
    def cell(v):
        v = str(v)
        return "'" + v if v.lstrip().startswith(("=", "-", "+", "@")) else v

    return [[cell(v) for v in r] for r in [headers] + rows]


def write_export(path, body=None, table=None):
    def work(progress, cancelled):
        p = Path(path)
        tmp = p.with_name("." + uuid4().hex + p.suffix)
        ext = p.suffix.lower()
        try:
            if table:
                headers, rows = table
                if ext == ".json":
                    tmp.write_text(
                        json.dumps(
                            dict(columns=headers, rows=rows),
                            ensure_ascii=False,
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                elif ext == ".csv":
                    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
                        csv.writer(f).writerows(table_data(headers, rows))
                elif ext == ".xlsx":
                    try:
                        import openpyxl
                    except ImportError:
                        return failure("UNAVAILABLE", "Excel 导出需要 openpyxl")
                    wb = openpyxl.Workbook(write_only=True)
                    ws = wb.create_sheet("Atlas")
                    for r in table_data(headers, rows):
                        ws.append(r)
                    wb.save(tmp)
                else:
                    return failure("INVALID", "请选择 CSV、JSON 或 XLSX")
            elif ext == ".html":
                tmp.write_text(
                    "<!doctype html><meta charset=utf-8><pre style='white-space:pre-wrap'>"
                    + html.escape(body)
                    + "</pre>",
                    encoding="utf-8",
                )
            elif ext == ".pdf":
                doc = QTextDocument()
                doc.setPlainText(body)
                writer = QPdfWriter(str(tmp))
                doc.print_(writer)
                del writer
            elif ext in (".json", ".md", ".txt"):
                tmp.write_text(body, encoding="utf-8")
            else:
                return failure("INVALID", "文件扩展名不正确")
            if cancelled():
                return failure("CANCELLED", "已取消导出")
            if not tmp.stat().st_size:
                return failure("INTERNAL", "没有生成内容")
            os.replace(tmp, p)
            return success(name=p.name)
        except OSError:
            return failure("DENIED", "无法写入目标文件，请检查路径、权限与占用")
        finally:
            if tmp.exists():
                tmp.unlink()

    return work
