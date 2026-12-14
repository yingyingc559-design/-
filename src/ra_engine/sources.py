"""Opt-in, read-only public discovery adapters. No web actions or document commits."""

import email.utils
import ipaddress
import json
import os
import re
import socket
import threading
import time
from datetime import UTC
from pathlib import Path
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from defusedxml.ElementTree import fromstring

from .base import Error, array, atomic, check, integer, key, now, obj, state, string

PROVIDERS = {
    "gutenberg": "https://gutendex.com/books/",
    "openalex": "https://api.openalex.org/works",
    "crossref": "https://api.crossref.org/works",
    "wikidata": "https://www.wikidata.org/w/api.php",
    "sec": "https://data.sec.gov/submissions/",
    "rss": None,
    "atom": None,
    "custom": None,
    "archive": "https://archive.org/advancedsearch.php",
    "loc": "https://www.loc.gov/search/",
    "worldbank": "https://api.worldbank.org/v2/country/",
    "arxiv": "https://export.arxiv.org/api/query",
    "artic": "https://api.artic.edu/api/v1/artworks/search",
    "met": "https://collectionapi.metmuseum.org/public/collection/v1/search",
    "europeana": "https://api.europeana.eu/record/v2/search.json",
    "courtlistener": "https://www.courtlistener.com/api/rest/v4/search/",
}
ALIASES = {
    "project_gutenberg": "gutenberg",
    "sec_edgar": "sec",
    "internet_archive": "archive",
    "library_of_congress": "loc",
    "world_bank": "worldbank",
    "edgar": "sec",
}
LAST = {}
LOCK = threading.Lock()


def address(url):
    u = urlsplit(string(url))
    check(
        u.scheme == "https"
        and u.hostname
        and not u.username
        and not u.password
        and u.port in (None, 443),
        "仅允许公开 HTTPS 地址",
        "DENIED",
    )
    try:
        addresses = socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise Error("UNAVAILABLE", "域名解析失败") from exc
    check(
        addresses and all(ipaddress.ip_address(a[4][0]).is_global for a in addresses),
        "禁止访问私网或保留地址",
        "DENIED",
    )
    return u


def custom_config():
    file = os.getenv("RA_SOURCE_CONFIG")
    check(
        file and Path(file).is_file(),
        "请设置本地公开来源配置 RA_SOURCE_CONFIG",
        "UNAVAILABLE",
    )
    cfg = obj(json.loads(Path(file).read_text(encoding="utf-8-sig")))
    u = urlsplit(string(cfg["endpoint"]))
    check(
        u.scheme == "https"
        and u.hostname
        and not u.query
        and not u.fragment
        and not u.username
        and not u.password,
        "仅接受无凭据的 HTTPS 公共接口",
        "DENIED",
    )
    return cfg


def dig(node, path):
    for name in path.split(".") if path else []:
        if isinstance(node, list):
            node = node[int(name)]
        elif isinstance(node, dict):
            node = node.get(name)
        else:
            return None
    return node


def prepare(name, q, o, page, n):
    link = PROVIDERS[name]
    params = {}
    headers = {}
    offset = (page - 1) * n
    if name in ("rss", "atom"):
        link = o.get("url", q)
        u = urlsplit(link)
        check(
            u.scheme == "https" and u.hostname and not u.username and not u.password,
            "订阅源需公开 HTTPS 地址",
            "DENIED",
        )
    elif name == "custom":
        cfg = custom_config()
        link = cfg["endpoint"]
        params = {
            cfg.get("query", "q"): q,
            cfg.get("page", "page"): page,
            cfg.get("limit", "limit"): n,
        }
    elif name == "sec":
        check(re.fullmatch(r"\d{1,10}", q), "SEC 使用数字 CIK")
        check(
            "@" in os.getenv("RA_CONTACT", ""),
            "SEC 需要配置真实联系邮箱 RA_CONTACT",
            "UNAVAILABLE",
        )
        link += f"CIK{int(q):010d}.json"
    elif name == "gutenberg":
        params = dict(search=q, page=page)
    elif name == "openalex":
        params = {"search": q, "page": page, "per-page": n}
        if os.getenv("RA_OPENALEX_KEY"):
            params["api_key"] = os.environ["RA_OPENALEX_KEY"]
    elif name == "crossref":
        params = dict(query=q, rows=n, offset=offset)
    elif name == "wikidata":
        params = dict(
            action="wbsearchentities",
            search=q,
            format="json",
            language=o.get("lang", "zh"),
            limit=n,
            **{"continue": offset},
        )
    elif name == "archive":
        params = {
            "q": q,
            "rows": n,
            "page": page,
            "output": "json",
            "fl[]": ["identifier", "title", "date", "language", "licenseurl"],
        }
    elif name == "loc":
        params = dict(q=q, fo="json", c=n, sp=page)
    elif name == "worldbank":
        country = o.get("country", "all")
        check(
            re.fullmatch("[A-Za-z]{2,3}", country)
            and re.fullmatch("[A-Za-z0-9_.-]+", q),
            "请提供国家代码及指标编号",
        )
        link += country + "/indicator/" + q
        params = dict(format="json", page=page, per_page=n)
    elif name == "arxiv":
        params = dict(search_query="all:" + q, start=offset, max_results=n)
    elif name == "artic":
        params = dict(
            q=q, page=page, limit=n, fields="id,title,date_display,is_public_domain"
        )
    elif name == "met":
        params = dict(q=q)
    elif name == "europeana":
        check(os.getenv("RA_EUROPEANA_KEY"), "请配置 RA_EUROPEANA_KEY", "UNAVAILABLE")
        params = dict(
            query=q, wskey=os.environ["RA_EUROPEANA_KEY"], rows=n, start=offset + 1
        )
    elif name == "courtlistener":
        check(
            os.getenv("RA_COURTLISTENER_TOKEN"),
            "请配置 RA_COURTLISTENER_TOKEN",
            "UNAVAILABLE",
        )
        params = dict(q=q, page=page, type="o")
        headers["Authorization"] = "Token " + os.environ["RA_COURTLISTENER_TOKEN"]
    return link + ("?" + urlencode(params, doseq=True) if params else ""), headers


def throttle(ctx, host, delay):
    with LOCK:
        ctx.sleep(max(0, LAST.get(host, 0) + delay - time.monotonic()))
        LAST[host] = time.monotonic()


def download(ctx, url, headers, o, robots=False):
    u = address(url)
    embargo = state() / ("retry-" + key(u.hostname) + ".json")
    if embargo.exists():
        wait = json.loads(embargo.read_bytes()) - time.time()
        check(wait <= 0, "来源处于限流等待期", "UNAVAILABLE", retry_after=int(wait) + 1)
    delay = max(
        3 if u.hostname == "export.arxiv.org" else 1, float(o.get("interval_s", 1))
    )
    timeout = integer(o.get("timeout_s", 12), 1, 60)
    retries = integer(o.get("retries", 1), 0, 3)
    cap = 512000 if robots else 8000000
    for attempt in range(retries + 1):
        ctx.tick()
        throttle(ctx, u.hostname, delay)
        try:
            with httpx.stream(
                "GET",
                url,
                headers=headers,
                timeout=max(0.1, min(timeout, ctx.deadline - time.monotonic())),
                follow_redirects=False,
            ) as r:
                if robots and r.status_code in (404, 410):
                    return b""
                if r.status_code == 200:
                    buf = bytearray()
                    for chunk in r.iter_bytes(65536):
                        ctx.tick()
                        check(
                            len(buf) + len(chunk) <= cap,
                            "公开接口响应过大",
                            "UNAVAILABLE",
                        )
                        buf.extend(chunk)
                    return bytes(buf)
                status = r.status_code
                if status in (401, 403, 451):
                    raise Error("DENIED", "数据源拒绝访问", status=status)
                if status == 429:
                    wait = r.headers.get("Retry-After", "60")
                    try:
                        sec = max(1, int(wait))
                    except ValueError:
                        try:
                            sec = max(
                                1,
                                int(
                                    email.utils.parsedate_to_datetime(wait).timestamp()
                                    - time.time()
                                )
                                + 1,
                            )
                        except (TypeError, ValueError):
                            sec = 60
                    atomic(embargo, time.time() + sec)
                    with LOCK:
                        LAST[u.hostname] = time.monotonic() + sec
                    raise Error(
                        "UNAVAILABLE",
                        "服务正在限流，请稍后再试",
                        status=429,
                        retry_after=sec,
                    )
                if status < 500 or attempt == retries:
                    raise Error("UNAVAILABLE", "数据源 HTTP 请求失败", status=status)
        except httpx.HTTPError as exc:
            if attempt == retries:
                raise Error(
                    "UNAVAILABLE", "网络或 TLS 连接失败", reason=type(exc).__name__
                ) from exc
        ctx.sleep(2**attempt)
    raise Error("UNAVAILABLE", "重试次数用尽")


def robots_check(ctx, url, headers, o):
    u = urlsplit(url)
    base = f"{u.scheme}://{u.netloc}/robots.txt"
    path = state() / ("robots-" + key(base) + ".json")
    if not path.exists() or time.time() - path.stat().st_mtime > 3600:
        raw = download(
            ctx, base, {"User-Agent": headers["User-Agent"]}, o, True
        ).decode("utf8", "replace")
        atomic(path, raw)
    rp = RobotFileParser()
    rp.parse(json.loads(path.read_bytes()).splitlines())
    check(rp.can_fetch("ResearchAtlas", url), "robots.txt 禁止此路径", "DENIED")
    wait = rp.crawl_delay("ResearchAtlas") or 0
    rate = rp.request_rate("ResearchAtlas")
    return max(wait, rate.seconds / rate.requests if rate and rate.requests else 0)


def first(x):
    return x[0] if isinstance(x, list) and x else None if isinstance(x, list) else x


def date_text(x):
    if not x:
        return None
    s = str(x)
    if re.match(r"^\d{4}(?:-\d{2})?(?:-\d{2})?($|T)", s):
        return s
    try:
        return (
            email.utils.parsedate_to_datetime(s)
            .astimezone(UTC)
            .isoformat()
            .replace("+00:00", "Z")
        )
    except (ValueError, TypeError, OverflowError):
        return s


def parse(name, raw, q, o, page, n):
    stamp = now()
    out = []
    offset = (page - 1) * n

    def add(i, title, url, date=None, lang=None, license=None, **extra):
        if i is None or not url:
            return
        url = str(url)
        if url.startswith("//"):
            url = "https:" + url
        if urlsplit(url).scheme not in ("https", "http"):
            return
        d = date_text(date)
        out.append(
            dict(
                source_id=str(i),
                title=str(first(title) or i),
                url=url,
                meta=dict(
                    provider=name,
                    retrieved_at=stamp,
                    coverage=d,
                    lang=first(lang),
                    license=license,
                    access="https",
                    **extra,
                ),
            )
        )

    if name in ("rss", "atom", "arxiv"):
        root = fromstring(raw, forbid_dtd=True)
        check(
            root.tag.split("}")[-1].lower() in ("rss", "feed", "rdf"),
            "非 RSS 或 Atom 响应",
            "UNAVAILABLE",
        )
        entries = root.findall(".//{*}item") + root.findall(".//{*}entry")
        for e in entries if name == "arxiv" else entries[offset : offset + n]:

            def get(tag):
                return e.findtext("{*}" + tag)

            url = next(
                (
                    v.get("href") or v.text
                    for v in e.findall("{*}link")
                    if v.get("rel", "alternate") == "alternate"
                ),
                None,
            )
            if url:
                url = urljoin(o.get("url", q), url)
            add(
                get("id") or get("guid") or url,
                get("title"),
                url,
                get("published") or get("pubDate") or get("updated"),
                root.findtext(".//{*}language")
                or root.get("{http://www.w3.org/XML/1998/namespace}lang"),
                get("rights") or root.findtext(".//{*}copyright"),
            )
        return out
    data = json.loads(raw)
    if name == "custom":
        cfg = custom_config()
        for x in array(dig(data, cfg.get("items", "items"))):
            values = {
                field: dig(x, cfg.get("fields", {}).get(field, field))
                for field in ("id", "title", "url", "date", "lang", "license")
            }
            add(
                values["id"],
                values["title"],
                urljoin(cfg["endpoint"], string(values["url"])),
                values["date"],
                values["lang"],
                values["license"],
                catalog=cfg.get("name"),
            )
    elif name == "sec":
        r = data["filings"]["recent"]
        cik = int(q)
        for j, accession in enumerate(
            r["accessionNumber"][offset : offset + n], offset
        ):
            add(
                accession,
                data["name"] + " " + r["form"][j],
                f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/"
                + quote(r["primaryDocument"][j]),
                r["filingDate"][j],
                "en",
                form=r["form"][j],
                cik=str(cik),
            )
    elif name == "gutenberg":
        for x in data["results"]:
            add(
                x["id"],
                x["title"],
                f"https://www.gutenberg.org/ebooks/{x['id']}",
                lang=x.get("languages"),
                license="US public domain declared; check jurisdiction"
                if x.get("copyright") is False
                else None,
                authors=[a["name"] for a in x.get("authors", [])],
            )
    elif name == "openalex":
        for x in data["results"]:
            add(
                x["id"],
                x.get("display_name"),
                x.get("doi") or x["id"],
                x.get("publication_date"),
                x.get("language"),
                (x.get("primary_location") or {}).get("license"),
            )
    elif name == "crossref":
        for x in data["message"]["items"]:
            parts = first(x.get("published", {}).get("date-parts", []))
            add(
                x["DOI"],
                x.get("title"),
                x.get("URL") or "https://doi.org/" + x["DOI"],
                "-".join(f"{i:02d}" for i in parts) if parts else None,
                x.get("language"),
                (first(x.get("license")) or {}).get("URL"),
            )
    elif name == "wikidata":
        for x in data["search"]:
            add(
                x["id"],
                x.get("label"),
                x.get("concepturi") or x.get("url"),
                lang=o.get("lang", "zh"),
                license="CC0 (structured data)",
            )
    elif name == "archive":
        for x in data["response"]["docs"]:
            add(
                x["identifier"],
                x.get("title"),
                "https://archive.org/details/" + quote(x["identifier"]),
                x.get("date"),
                x.get("language"),
                x.get("licenseurl"),
            )
    elif name == "loc":
        for x in data["results"]:
            add(
                x.get("id") or x["url"],
                x["title"],
                x["url"],
                x.get("date"),
                x.get("language"),
                x.get("rights"),
            )
    elif name == "worldbank":
        for x in data[1] or []:
            add(
                q + ":" + x["country"]["id"] + ":" + x["date"],
                x["indicator"]["value"] + " · " + x["country"]["value"],
                "https://data.worldbank.org/indicator/" + q,
                x["date"],
                value=str(x["value"]) if x["value"] is not None else None,
                unit=x.get("unit"),
            )
    elif name == "artic":
        for x in data["data"]:
            add(
                x["id"],
                x.get("title"),
                "https://www.artic.edu/artworks/" + str(x["id"]),
                x.get("date_display"),
                license="public domain (catalog flag)"
                if x.get("is_public_domain") is True
                else None,
            )
    elif name == "met":
        for i in (data.get("objectIDs") or [])[offset : offset + n]:
            add(
                i,
                f"The Met #{i}",
                "https://www.metmuseum.org/art/collection/search/" + str(i),
            )
    elif name == "europeana":
        for x in data["items"]:
            add(
                x["id"],
                x.get("title"),
                x.get("guid"),
                first(x.get("year")),
                x.get("language"),
                first(x.get("rights")),
            )
    elif name == "courtlistener":
        for x in data["results"]:
            add(
                x.get("cluster_id") or x.get("id"),
                x.get("caseName"),
                urljoin("https://www.courtlistener.com", x["absolute_url"]),
                x.get("dateFiled"),
                "en",
            )
    return out


def fetch(ctx, p):
    name = string(p["provider"]).lower()
    name = ALIASES.get(name, name)
    check(name in PROVIDERS, "来源适配器不可用", "UNAVAILABLE")
    o = obj(p["options"])
    q = string(p["query"])
    check(len(q) <= 1000, "查询过长")
    page = integer(o.get("page", 1), 1, 10000)
    n = integer(o.get("limit", 10), 1, 50)
    url, headers = prepare(name, q, o, page, n)
    headers["User-Agent"] = "ResearchAtlas/1.0 " + os.getenv("RA_CONTACT", "")
    headers["User-Agent"] = headers["User-Agent"].strip()
    cached = state() / (
        "source-"
        + key([url, headers, n, page, custom_config() if name == "custom" else None])
        + ".json"
    )
    w = []
    ttl = integer(o.get("cache_s", 3600), 0, 604800)
    if cached.exists() and time.time() - cached.stat().st_mtime < ttl:
        items = json.loads(cached.read_bytes())
        w.append("使用本地缓存，获取时间为首次请求时间")
    else:
        check(
            os.getenv("RA_NETWORK") == "1" and o.get("network") is True,
            "网络未授权或已禁用，且未命中有效缓存",
            "UNAVAILABLE",
        )
        try:
            delay = robots_check(ctx, url, headers, o)
            ctx.tick(0, 1, "读取公开接口")
            raw = download(
                ctx,
                url,
                headers,
                {**o, "interval_s": max(delay, float(o.get("interval_s", 1)))},
            )
            items = parse(name, raw, q, o, page, n)
            if ttl:
                atomic(cached, items)
        except Exception as e:
            if isinstance(e, Error):
                err = e
            else:
                err = Error(
                    "UNAVAILABLE", "无法解析数据源响应", reason=type(e).__name__
                )
            with (state() / "source-errors.jsonl").open("a", encoding="utf8") as f:
                f.write(
                    json.dumps(
                        dict(
                            time=now(),
                            provider=name,
                            code=err.error["code"],
                            reason=err.error["details"],
                        )
                    )
                    + "\n"
                )
            raise err
    seen = set(array(o.get("seen", [])))
    out = []
    for x in items:
        if x["source_id"] in seen:
            continue
        seen.add(x["source_id"])
        if "since" in o and (x["meta"]["coverage"] or "")[:10] < string(o["since"]):
            continue
        out.append(x)
        if len(out) == n:
            break
    if any(x["meta"]["license"] is None for x in out):
        w.append("部分授权信息未知，使用前核验许可")
    if name in ("gutenberg", "courtlistener"):
        w.append("页码按提供方原生页，limit 可能截断此页")
    ctx.tick(1, 1, "预览完成")
    return dict(items=out, warnings=w)
