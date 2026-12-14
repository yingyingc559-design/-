"""Synthetic sample only. Keep demo resources independent of the test suite."""

import json
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL
from ra_ui.schema import PROFILES

assets = Path(__file__).parent / "assets"


def samples():
    return json.loads((assets / "domains.json").read_bytes())


def seed(service):
    def key(name):
        return str(uuid5(NAMESPACE_URL, "atlas:demo:v1:" + name))

    doc = service.call(
        "document.ingest",
        request_id=key("sample"),
        path=str(assets / "示例资料.txt"),
        meta=dict(
            title="合成示例 · 公法",
            labels={"2": "十二"},
            level="L2",
            allow_remote=False,
        ),
        ocr="never",
    )["doc_id"]
    for domain, rows in samples().items():
        for i, attrs in enumerate(rows):
            title = "合成示例 · " + str(
                attrs.get("category")
                or attrs.get("witness")
                or attrs.get("term")
                or attrs.get("name")
                or "同名甲"
            )
            service.call(
                "record.save",
                request_id=key(domain + str(i)),
                kind=PROFILES[domain][0],
                id=None,
                expected_rev=None,
                fields=dict(
                    domain=domain,
                    status="verified" if attrs.get("effect") == "生效" else "pending",
                    links=[],
                    title=title,
                    attrs=dict(attrs, doc_id=doc),
                ),
            )
