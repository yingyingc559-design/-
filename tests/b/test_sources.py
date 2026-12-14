import json
import os

import httpx
import pytest

from ra_engine import sources as s
from ra_engine.base import Error


@pytest.fixture
def net(monkeypatch):
    monkeypatch.setenv("RA_NETWORK", "1")
    monkeypatch.setenv("RA_CONTACT", "tests@example.invalid")
    monkeypatch.setenv("RA_EUROPEANA_KEY", "fixture")
    monkeypatch.setenv("RA_COURTLISTENER_TOKEN", "fixture")
    calls = []

    def download(ctx, url, h, o, robots=False):
        calls.append(url)
        if robots:
            return b"User-agent: *\nDisallow: /forbidden"
        return json.dumps(result[0]).encode() if not isinstance(result[0], bytes) else result[0]

    result = [None]
    monkeypatch.setattr(s, "download", download)
    return calls, result


def request(provider="crossref", q="atlas", **options):
    return dict(provider=provider, query=q, options=dict(network=True, **options))


cross = dict(DOI="10.1/abc", title=["Title"], published={"date-parts": [[2021, 1, 2]]})


@pytest.mark.parametrize(
    "name,q,data",
    [
        ("gutenberg", "law", {"results": [dict(id=1, title="Law", languages=["en"])]}),
        ("crossref", "law", {"message": {"items": [cross, cross]}}),
        (
            "openalex",
            "law",
            {"results": [{"id": "https://openalex.org/W1", "display_name": "Law"}]},
        ),
        (
            "wikidata",
            "law",
            {"search": [dict(id="Q1", label="law", url="//www.wikidata.org/wiki/Q1")]},
        ),
        (
            "sec",
            "123",
            {
                "name": "Corp",
                "filings": {
                    "recent": {
                        "accessionNumber": ["1-2"],
                        "form": ["10-K"],
                        "primaryDocument": ["a.htm"],
                        "filingDate": ["2000-01-01"],
                    }
                },
            },
        ),
        (
            "rss",
            "https://example.org/news",
            b"<rss><channel><item><title>Story</title><link>https://example.org/x</link></item></channel></rss>",
        ),
        (
            "atom",
            "https://example.org/news",
            b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Entry</title><id>A</id><link href="/article"/></entry></feed>',
        ),
        (
            "arxiv",
            "law",
            b'<feed><entry><id>A</id><title>Paper</title><link href="https://arxiv.org/abs/123"/></entry></feed>',
        ),
        ("loc", "law", dict(results=[dict(title="Law", url="https://www.loc.gov/item/x/")])),
        ("archive", "law", dict(response=dict(docs=[dict(identifier="X")]))),
        (
            "worldbank",
            "ABC",
            [
                {},
                [
                    dict(
                        country=dict(id="US", value="US"),
                        date="2000",
                        indicator=dict(value="A"),
                        value=10,
                    )
                ],
            ],
        ),
        ("met", "painting", {"objectIDs": [42]}),
        ("europeana", "law", dict(items=[dict(id="1", title=["Law"], guid="https://example.org")])),
        (
            "courtlistener",
            "law",
            dict(results=[dict(id=42, caseName="Case", absolute_url="/case")]),
        ),
    ],
)
def test_fixed(api, net, name, q, data):
    calls, result = net
    result[0] = data
    p = request(name, q)
    d = api("source.fetch", p)
    assert len(d["items"]) == 1
    x = d["items"][0]
    assert x["meta"]["retrieved_at"].endswith("Z") and x["title"] and x["url"]
    assert api("source.fetch", p)["items"] == [x] and len(calls) == 2
    assert api("source.fetch", request(name, q, seen=[x["source_id"]]))["items"] == []


def test_off(api):
    assert api("source.fetch", request(), False)["code"] == "UNAVAILABLE"


def test_robots(api, net):
    assert (
        api("source.fetch", request("rss", "https://example.org/forbidden"), False)["code"]
        == "DENIED"
    )


def test_failed(api, net, monkeypatch):
    def fail(*a):
        raise Error("UNAVAILABLE", "断网")

    monkeypatch.setattr(s, "download", fail)
    assert api("source.fetch", request(), False)["code"] == "UNAVAILABLE"
    assert (s.state() / "source-errors.jsonl").exists()


def test_limit():
    class Timer:
        def sleep(self, x):
            self.delay = x

    t = Timer()
    s.throttle(t, "test", 1)
    s.throttle(t, "test", 1)
    assert 0.8 < t.delay <= 1


def test_reject_private():
    with pytest.raises(Error):
        s.address("https://127.0.0.1/feed")


def test_http_failure(api, monkeypatch):
    monkeypatch.setattr(s, "address", lambda x: s.urlsplit(x))
    monkeypatch.setenv("RA_NETWORK", "1")
    monkeypatch.setattr(s, "robots_check", lambda *args: 0)
    monkeypatch.setattr(s, "throttle", lambda *a: None)

    def fail(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "stream", fail)
    assert api("source.fetch", request(retries=0), False)["details"]["reason"] == "ConnectError"


@pytest.mark.skipif(os.getenv("RA_LIVE_TEST") != "1", reason="真实联网须显式启用")
def test_live(api, monkeypatch):
    monkeypatch.setenv("RA_NETWORK", "1")
    assert api("source.fetch", request("crossref", "history", limit=1, retries=0))["items"]


def test_custom(api, net, tmp_path, monkeypatch):
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            dict(
                endpoint="https://example.org/search",
                items="results.books",
                fields=dict(id="identifier", title="labels.0", url="link"),
            )
        )
    )
    monkeypatch.setenv("RA_SOURCE_CONFIG", str(config))
    net[1][0] = dict(
        results=dict(books=[dict(identifier="classics", labels=["Book"], link="/book")])
    )
    row = api("source.fetch", request("custom"))["items"][0]
    assert row["url"] == "https://example.org/book" and row["title"] == "Book"
    net[1][0] = dict(data=[dict(title="Art", id=9, is_public_domain=True)])
    assert api("source.fetch", request("artic"))["items"][0]["source_id"] == "9"


def test_429(api, monkeypatch):
    from contextlib import contextmanager

    monkeypatch.setattr(s, "address", lambda x: s.urlsplit(x))
    monkeypatch.setenv("RA_NETWORK", "1")
    monkeypatch.setattr(s, "LAST", {})
    monkeypatch.setattr(s, "robots_check", lambda *args: 0)
    calls = []

    @contextmanager
    def limited(*a, **k):
        calls.append(a)
        yield httpx.Response(429, headers={"Retry-After": "120"})

    monkeypatch.setattr(httpx, "stream", limited)
    for i in range(2):
        err = api("source.fetch", request(), False)
        assert err["details"]["retry_after"] >= 119
    assert len(calls) == 1


def test_increment(api, net):
    net[1][0] = {"message": {"items": [cross]}}
    assert not api("source.fetch", request(page=2, since="2022-01-01"))["items"]
    assert "offset=10" in net[0][-1]
