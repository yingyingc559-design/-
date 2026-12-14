import pytest
from ra_a_helpers import add, call, edit, fail, fields, request, save


def evidence(core, target, doc, role):
    return save(
        core,
        "evidence",
        "证据",
        role=role,
        target_id=target["id"],
        anchor={"doc_id": doc, "page": 1, "text_rev": 1, "start": 0, "end": 2},
    )


def test_counter_and_impact(core, sample):
    claim = save(core, "claim", "说法", statement="待考", origin="factual_claim")
    support = evidence(core, claim, sample, "direct_support")
    hypothesis = save(
        core, "hypothesis", "推测", depends_on=[claim["id"]], origin="hypothesis"
    )
    conclusion = save(
        core,
        "conclusion",
        "原结论",
        status="verified",
        links=[hypothesis["id"]],
        origin="reviewed_conclusion",
    )
    assert call(core, "review.list")["total"] == 0
    against = evidence(core, claim, sample, "indirect_refute")
    summary = call(core, "evidence.summary", target_id=claim["id"])
    assert (
        summary["roles"] == {"direct_support": 1, "indirect_refute": 1}
        and summary["document_count"] == 1
    )
    assert call(core, "evidence.impact", id=support["id"])["items"] == [conclusion]
    (alert,) = call(core, "review.list", target_id=conclusion["id"])["items"]
    assert alert["reason"] == "counterevidence" and alert["trigger_id"] == against["id"]
    call(core, "review.resolve", **request(id=alert["id"], comment="已核"))
    edit(core, support, status="rejected")
    (alert,) = call(core, "review.list", target_id=conclusion["id"])["items"]
    assert alert["reason"] == "evidence_withdrawn"
    assert (
        call(core, "record.get", kind="conclusion", id=conclusion["id"])["record"]
        == conclusion
    )
    assert call(core, "evidence.summary", target_id=claim["id"])["roles"] == {
        "indirect_refute": 1
    }
    call(
        core,
        "document.revise",
        **request(doc_id=sample, page=1, expected_rev=1, text="修订"),
    )
    trace = call(core, "evidence.trace", id=support["id"], rev=1)
    assert trace["citation"]["text"] == "甲方" and trace["paragraphs"] == [
        {"paragraph": 1, "start": 0, "end": 5}
    ]
    assert trace["author"] == "作者" and trace["edition"] == "初版"
    assert (
        trace["citation"]["sha256"]
        == call(core, "document.get", doc_id=sample)["sha256"]
    )


def test_provenance(core, tmp_path):
    claim = save(core, "claim", "同源辨析")
    a, b, c, d = [add(core, tmp_path, "版本" + k, source=k) for k in "甲乙丙丁"]
    for doc in (a, b, c, d):
        evidence(core, claim, doc, "direct_support")
    for child, parent, relation in [
        (a, None, "original"),
        (b, a, "reprint"),
        (c, b, "translation"),
        (d, None, "unknown"),
    ]:
        call(
            core,
            "source.link",
            **request(doc_id=child, parent_id=parent, relation=relation),
        )
    s = call(core, "evidence.summary", target_id=claim["id"])
    assert (
        s["document_count"],
        s["source_count"],
        s["same_source_count"],
        s["independent_count"],
        s["unconfirmed_count"],
    ) == (4, 4, 2, 1, 1)
    assert len(call(core, "source.list", doc_id=b)["items"]) == 2


@pytest.mark.parametrize(
    "role",
    [
        "direct_support",
        "indirect_support",
        "direct_refute",
        "indirect_refute",
        "partial",
        "background",
        "dependent",
        "uncertain",
    ],
)
def test_roles(core, sample, role):
    claim = save(core, "claim", "研究主张")
    assert evidence(core, claim, sample, role)["fields"]["attrs"]["role"] == role
    fail(
        core,
        "record.save",
        "INVALID",
        **request(
            id=None,
            expected_rev=None,
            kind="evidence",
            fields=fields(
                "伪引",
                target_id=claim["id"],
                role=role,
                anchor={
                    "doc_id": sample,
                    "page": 2,
                    "text_rev": 1,
                    "start": 0,
                    "end": 100,
                },
            ),
        ),
    )


def test_retract_origin(core, sample):
    claim = save(core, "claim", "来源状态变化")
    evidence(core, claim, sample, "direct_support")
    old = call(core, "source.link", **request(doc_id=sample, relation="unknown"))
    call(core, "source.link", **request(doc_id=sample, relation="original"))
    assert (
        call(core, "evidence.summary", target_id=claim["id"])["unconfirmed_count"] == 1
    )
    call(core, "source.unlink", **request(id=old["id"], reason="已核原件"))
    assert (
        call(core, "evidence.summary", target_id=claim["id"])["independent_count"] == 1
    )
    assert (
        call(core, "source.list", doc_id=sample, include_retracted=True)["items"][1][
            "reason"
        ]
        == "已核原件"
    )
