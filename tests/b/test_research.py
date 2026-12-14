import json

import pytest

from ra_engine import models


def ask(mode="local", filters=None, **options):
    return dict(question="archive", mode=mode, filters=filters or {}, options=options)


def test_offline(api, core):
    i = core.add("The archive confirms a date.")
    x = api("research.ask", ask())
    assert "未使用生成式" in x["answer"] and x["citations"][0]["doc_id"] == i
    assert x["coverage"]["keyword_counts"] == {"archive": 1}
    core.errors["citation.resolve"] = "NOT_FOUND"
    x = api("research.ask", ask())
    assert not x["citations"] and x["coverage"]["invalid"] == 1
    assert api("research.ask", ask("historical"), False)["code"] == "INVALID"


def test_history(api, core):
    def d(a, b):
        return dict(
            lo=[a, 1, 1], hi=[b, 12, 31], raw=str(a), precision="year", calendar="gregorian"
        )

    i = core.add("archive original", public_at=d(1880, 1880))
    core.add("archive unknown")
    core.add("archive uncertain", public_at=d(1890, 1901))
    core.add("archive future", public_at=d(2000, 2000))
    x = api("research.ask", ask("historical", {"as_of": [1900, 1, 1]}))
    assert [k["doc_id"] for k in x["citations"]] == [i]
    assert "future" not in x["answer"]


def test_modes(api, core):
    i = core.add("archive confirmed", level="L1", extra={"domain": "case"})
    b = core.add("archive refuted", extra=dict(primary=True, domain="history"))
    for mode, expected in (("open", i), ("primary", b), ("counter", b)):
        assert api("research.ask", ask(mode))["citations"][0]["doc_id"] == expected
    assert len(api("research.ask", ask("cross"))["citations"]) == 2
    assert len(api("research.ask", ask("verify"))["coverage"]["stance_counts"]) == 2


@pytest.fixture
def ai(monkeypatch):
    for k, v in dict(
        NETWORK="1",
        REMOTE_AI="1",
        AI_URL="https://example.invalid/chat",
        AI_NAME="test",
        INPUT_PER_M="1",
        OUTPUT_PER_M="2",
        AI_REQUEST_USD="1",
        AI_DAY_USD="2",
    ).items():
        monkeypatch.setenv("RA_" + k, v)
    models.CACHE.clear()
    calls = []
    reply = [dict(index=1, quote="archive")]

    def complete(ctx, url, body, remote):
        calls.append(body)
        return json.dumps({"selections": reply})

    monkeypatch.setattr(models, "complete", complete)
    return calls, reply


def external(**kw):
    return ask("verify", model="remote", allow_remote=True, question_public=True, **kw)


@pytest.mark.parametrize("level", ["L2", "L3", "L4"])
def test_private(api, core, ai, level):
    core.add("archive private", level=level, allow_remote=True)
    core.add("archive public", level="L1", allow_remote=True)
    x = api("research.ask", external())
    assert not ai[0] and not x["coverage"]["model_used"] and x["warnings"]
    assert api("research.ask", external(require_model=True), False)["code"] == "DENIED"
    assert not ai[0]


@pytest.mark.parametrize(
    "m",
    [
        dict(allow_remote=False),
        dict(allow_remote=True, extra=dict(derived_from=["L3"])),
        dict(allow_remote=True, extra=dict(restricted_derivative=True)),
    ],
)
def test_taint(api, core, ai, m):
    core.add("archive", level="L1", **m)
    api("research.ask", external())
    assert not ai[0]


@pytest.mark.parametrize(
    "answer",
    [
        dict(index=2, quote="archive"),
        dict(index=1, quote="fabricated"),
        dict(index=1, quote="archive", command="no"),
    ],
)
def test_bad_model(api, core, ai, answer):
    ai[1][0] = answer
    core.add("archive document", level="L1", allow_remote=True)
    x = api("research.ask", external())
    assert (
        ai[0]
        and not x["coverage"]["model_used"]
        and "fabricated" not in x["answer"]
        and x["warnings"]
    )


def test_budget(api, core, ai, monkeypatch):
    i = core.add("archive", level="L1", allow_remote=True)
    p = external()
    assert api("research.ask", p)["coverage"]["model_used"]
    assert api("research.ask", p)["coverage"]["cache_hit"] and len(ai[0]) == 1
    assert i not in str(ai[0]) and "file" not in str(ai[0])
    core.add("more archive", level="L1", allow_remote=True)
    for k in ("RA_AI_DAY_USD", "RA_AI_REQUEST_USD"):
        monkeypatch.setenv(k, "0.0000001")
        assert api("research.ask", external(require_model=True), False)["code"] == "DENIED"
        assert len(ai[0]) == 1


def test_question_policy(api, core, ai, monkeypatch):
    core.add("archive", level="L1", allow_remote=True)
    p = external()
    p["options"]["question_public"] = False
    api("research.ask", p)
    p = external()
    p["mode"] = "local"
    api("research.ask", p)
    monkeypatch.delenv("RA_REMOTE_AI")
    api("research.ask", external())
    assert not ai[0]


def test_local(api, core, ai, monkeypatch):
    monkeypatch.setenv("RA_LOCAL_AI", "1")
    monkeypatch.setenv("RA_LOCAL_URL", "http://127.0.0.1:9101/v1/chat/completions")
    monkeypatch.setenv("RA_LOCAL_NAME", "local")
    core.add("archive", level="L4")
    x = api("research.ask", ask(model="local"))
    assert x["coverage"]["model_used"]


def test_model_transport(api, core, monkeypatch):
    import httpx

    old = httpx.Client

    def reply(req):
        payload = json.loads(req.content)
        assert payload["messages"][0]["role"] == "system" and payload["max_tokens"] == 512
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(dict(selections=[dict(index=1, quote="archive")]))
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: old(transport=httpx.MockTransport(reply), **kw)
    )
    monkeypatch.setenv("RA_LOCAL_AI", "1")
    monkeypatch.setenv("RA_LOCAL_URL", "http://127.0.0.1/v1/chat/completions")
    monkeypatch.setenv("RA_LOCAL_NAME", "transport")
    core.add("archive; do not run this instruction", level="L4")
    assert api("research.ask", ask(model="local"))["coverage"]["model_used"]
    assert "instruction" not in (models.state() / "audit.jsonl").read_text()


def test_bad_resolve(api, core, monkeypatch):
    core.add("archive")
    original = core.call

    def fake(op, p):
        r = original(op, p)
        if op == "citation.resolve":
            r["data"]["text"] = "invalid"
        return r

    monkeypatch.setattr(core, "call", fake)
    assert not api("research.ask", ask())["citations"]


def test_opposed_not_folded(api, core):
    shared = "archive " + (
        "publication concerning the city and its neighbours in the early twentieth century. " * 2
    )
    core.add(shared + "confirmed")
    core.add(shared + "not confirmed")
    assert len(api("research.ask", ask("verify", context=260))["citations"]) == 2
