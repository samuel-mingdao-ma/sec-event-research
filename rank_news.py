"""Ticker-attributed headline evidence from the Press Release Feed public metadata API."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import fcntl
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import ssl
import tempfile
import unicodedata
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from rank_rules import RULES as WEIGHTS

API = "https://pressreleasefeed.org/api/v1/releases"
PAGE_SIZE = 100
PAGE_CAP = 20
POLL_GAP = timedelta(minutes=5)
OVERLAP = timedelta(hours=12)
FULL_SCAN_INTERVAL = timedelta(days=1)

# Run these expressions against the clause immediately following the named issuer.
# A routine dividend or a report of trades under an old buyback gets no points.
DIVIDEND = r"(?:its |the )?(?:(?:quarterly|annual|regular|common stock|cash) )*dividend(?! (?:reinvestment|forecast|outlook|guidance|target|estimate|yield|tax|coverage|payout ratio))"
AMOUNT = r"(?:\d+(?: \d+)? (?:million|billion) )?"
BUYBACK = r"(?:stock|share) (?:repurchase|buyback) (?:program(?:me)?|authorization|plan)"
FY = r"(?:full year|fiscal (?:year(?: \d{4})?|20\d\d)|fy ?20\d\d|20\d\d full year)"
GUIDANCE = rf"(?:{FY} (?:total |net )?revenue (?:guidance|outlook|forecast)|(?:total |net )?revenue (?:guidance|outlook|forecast) for (?:the )?{FY})"
RULES = (
    ("guidance_up", "The issuer raised full-year revenue guidance.",
     rf"(?:raises|increases|lifts) (?:its )?{GUIDANCE}\b"),
    ("guidance_down", "The issuer lowered full-year revenue guidance.",
     rf"(?:lowers|reduces|cuts) (?:its )?{GUIDANCE}\b"),
    ("dividend_up", "The issuer announced an increase to its dividend.",
     rf"(?:(?:increases|raises|boosts) {DIVIDEND}|announces (?:an? )?(?:(?:\d+(?: \d+)? (?:percent )?)?{DIVIDEND} increase|increase (?:in|to) {DIVIDEND}))\b"),
    ("dividend_down", "The issuer announced a dividend cut or suspension.",
     rf"(?:(?:reduces|cuts|suspends|eliminates) {DIVIDEND}|announces (?:the )?suspension of {DIVIDEND})\b"),
    ("buyback", "The issuer announced a new or expanded share repurchase authorization.",
     rf"(?:(?:authorizes|approves|adopts) (?:a |an )?(?:new |additional )?{AMOUNT}{BUYBACK}|"
     rf"announces (?:a |an )?(?:(?:authorization of |expansion of (?:its )?)?(?:new |additional |existing ){AMOUNT}{BUYBACK}|"
     rf"{AMOUNT}increase (?:in|to) (?:its )?{BUYBACK})|(?:increases|expands) (?:its )?(?:existing )?{BUYBACK})\b"),
    ("contract_award", "The issuer reported winning a customer contract.",
     r"(?:wins|is awarded|secures) (?:a |an )?(?:(?:new|multi year|multi million dollar|[0-9]+(?: million| billion)?|u s|uk|government|federal|defense|army|navy|air force) ){0,7}contract\b"),
    ("fda_approval", "The issuer reported FDA product approval.",
     r"(?:receives|secures|announces) (?:expanded |u s |us )*(?:fda|food and drug administration) approval (?:of|for)\b"),
    ("fda_rejection", "The issuer reported receiving an FDA complete response letter.",
     r"(?:receives|announces receipt of) (?:a |an )?(?:(?:u s |us )?fda complete response letter|complete response letter from (?:the )?(?:u s |us )?fda)\b"),
    ("bankruptcy", "The issuer reported filing for Chapter 11 bankruptcy protection.",
     r"(?:files|has filed) (?:a voluntary (?:petition|case) (?:for relief )?under |for (?:voluntary )?)chapter 11\b"),
)
RULES = [(name, reason, re.compile(expression)) for name, reason, expression in RULES]
# Exclude subsidiary/partner actions, expectations, proposals and preferred distributions.
UNRESOLVED = re.compile(r"\b(?:propos(?:es|ed|al)|considers|considering|expects|intends|may|could|would|potential|subject to|conditioned on|previously announced|preferred|on behalf of|class action|investigation into|lawsuit)\b")
LEGAL_END = re.compile(r"\b(?:incorporated|inc|corporation|corp|co|company|limited|ltd|plc|holdings|holding co|class [a-z])$")
SUBJECT_WORDS = re.compile(r"^(?:(?:incorporated|inc|corp|corporation|co|company|limited|ltd|plc|holdings|board of directors|board) )*")
GENERIC = {"american", "first", "united", "international", "global", "group", "capital", "national", "the", "new", "us"}
UTC = timezone.utc


def stamp(date):
    return date.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def instant(text):
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Expected a time zone")
    return value


def normalized(text):
    value = unicodedata.normalize("NFKD", text or "")
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", value.lower().replace("&", " and ")))


def issuer_name(text):
    text = normalized(re.sub(r"\([^)]*\)", "", text or ""))
    while trimmed := LEGAL_END.sub("", text).strip():
        if trimmed == text:
            break
        text = trimmed
    return text


def identities(directory):
    """Require unique name prefixes among directory issuers, including multiple share classes."""
    owners = defaultdict(set)
    by_symbol = {}
    for stock in directory:
        symbol = stock["symbol"].replace("-", ".")
        identity = stock.get("cik") or symbol
        words = issuer_name(stock["name"]).split()
        keys = [" ".join(words[:n]) for n in range(len(words), 0, -1)]
        for key in keys:
            owners[key].add(identity)
        by_symbol[symbol] = stock, keys
    return {symbol: (stock, [k for k in keys if len(owners[k]) == 1 and k not in GENERIC and
                             (len(k) >= 4 or k == keys[0])])
            for symbol, (stock, keys) in by_symbol.items()}


def evidence(row, issuers):
    if len(row["tickers"]) != 1:
        return []
    match = issuers.get(row["tickers"][0].upper().replace("-", "."))
    if not match:
        return []
    stock, aliases = match
    # A publisher's ticker tag can describe a customer or adviser. Require the
    # headline subject to match the listing; a conflicting wire issuer vetoes it.
    named = (row.get("company") or "").partition(" Featured Image:")[0]
    named = re.sub(r"^the board of directors of ", "", named, flags=re.I)
    if named and issuer_name(named) not in aliases:
        return []
    title = normalized(row["title"])
    if UNRESOLVED.search(title):
        return []
    subject = next((a for a in aliases if title.startswith(a + " ")), None)
    if not subject:
        return []
    main_clause = SUBJECT_WORDS.sub("", title[len(subject) + 1:])
    # Headline conjunctions with a new subject must never inherit the first one.
    # An explicit coordinated verb can refer back to the same issuer.
    clauses = [main_clause]
    parts = re.split(r"\band (?=(?:raises|lowers|announces|authorizes|approves|declares) )", main_clause)
    if len(parts) > 1 and (re.fullmatch(r"(?:announces|reports) [a-z0-9 ]{0,65}(?:earnings|results) ", parts[0]) or
                           re.match(r"(?:declares|increases|raises) (?:its )?(?:quarterly |regular |cash )*dividends?\b", parts[0])):
        clauses.extend(parts[1:])
    events = []
    for category, reason, pattern in RULES:
        if not any(pattern.match(clause) for clause in clauses):
            continue
        if category == "fda_approval" and re.search(r"\b(?:trial|investigational|submission|tentative|review|application to begin)\b", title):
            continue
        events.append(dict(kind="news", symbol=stock["symbol"], cik=stock.get("cik"), category=category,
                           title=row["title"], reason=reason, publisher=row["publisher"],
                           url=row["page_url"], original_url=row.get("original_url"),
                           published_at=row["published_at"], available_at=row["first_seen_at"],
                           base_points=WEIGHTS[category][1], event_id="prf:" + row["id"] + ":" + category))
    return events


def fetch_page(page, since, until):
    # The API accepts whole-second (or millisecond) ISO filters. Widen to
    # enclosing seconds here and enforce the exact microsecond window locally.
    lower = since.astimezone(UTC).replace(microsecond=0)
    upper = until.astimezone(UTC).replace(microsecond=0)
    if upper < until:
        upper += timedelta(seconds=1)
    query = urlencode(dict(companies="listed", language="en", per_page=PAGE_SIZE, page=page,
                           since=lower.strftime("%Y-%m-%dT%H:%M:%SZ"), until=upper.strftime("%Y-%m-%dT%H:%M:%SZ")))
    req = Request(API + "?" + query, headers={"User-Agent": "FilingDesk/1.0 (public issuer news research)"})
    # Python.org's macOS distribution may need the native CA bundle.
    context = ssl.create_default_context()
    if not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations("/etc/ssl/cert.pem")
    with urlopen(req, context=context, timeout=15) as response:
        raw = response.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError("Oversized news page")
    return json.loads(raw)


def headline(raw):
    """Store only public headline metadata, provenance and the issuer fields used for matching."""
    if (not isinstance(raw, dict) or not isinstance(raw.get("title"), str) or not isinstance(raw.get("page_url"), str)
            or not isinstance(raw.get("published_at"), str) or not isinstance(raw.get("publisher"), dict)
            or not isinstance(raw["publisher"].get("name"), str) or not raw["publisher"]["name"].strip()
            or not isinstance(raw.get("company"), (str, type(None)))):
        raise ValueError("Invalid release fields")
    pk = raw["id"]
    page = urlsplit(raw["page_url"])
    if (not isinstance(pk, str) or not pk or page.scheme != "https" or page.netloc != "pressreleasefeed.org"
            or not page.path.startswith("/releases/") or not raw["title"].strip()):
        raise ValueError("Malformed release metadata")
    if raw.get("language") != "en":
        return None
    tickers = raw["tickers"]
    if not isinstance(tickers, list) or not all(isinstance(t, str) for t in tickers):
        raise ValueError("Malformed ticker list")
    original = raw.get("url")
    if original:
        parsed = urlsplit(original)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            original = None
    return dict(id=pk, page_url=raw["page_url"], original_url=original, published_at=stamp(instant(raw["published_at"])),
                tickers=tickers, title=raw["title"].strip(), company=raw.get("company"), publisher=raw["publisher"]["name"])


def save_cache(path, state):
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as out:
            temp = Path(out.name)
            json.dump(state, out, ensure_ascii=False, separators=(",", ":"))
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def refresh(state, since, as_of):
    last = instant(state["scan_to"]) if state.get("scan_to") else None
    full = not last or not state.get("last_full_at") or as_of - instant(state["last_full_at"]) >= FULL_SCAN_INTERVAL
    lower = since if full else max(since, last - OVERLAP)
    fetched = {}
    truncated = False
    for page in range(1, PAGE_CAP + 1):
        envelope = fetch_page(page, lower, as_of)
        received = stamp(datetime.now(UTC))
        items, meta = envelope["data"], envelope["meta"]
        if (not isinstance(items, list) or meta["page"] != page or type(meta["total"]) is not int or meta["total"] < 0
                or len(items) != min(PAGE_SIZE, max(0, meta["total"] - (page - 1) * PAGE_SIZE))):
            raise ValueError("Unexpected release pagination")
        for item in items:
            record = headline(item)
            if not record or not lower <= instant(record["published_at"]) <= as_of:
                continue
            old = state["releases"].get(record["id"])
            if old and all(old.get(k) == v for k, v in record.items()):
                record["first_seen_at"] = old["first_seen_at"]
            else:
                record["first_seen_at"] = received
            fetched.setdefault(record["id"], record)
        if len(items) < PAGE_SIZE or page * PAGE_SIZE >= meta["total"]:
            break
        truncated = page == PAGE_CAP
    # If the cap was hit, retain older cached evidence in the unscanned interval.
    # For a complete interval, remove records that the provider has withdrawn.
    retained = {key: row for key, row in state["releases"].items()
                if since <= instant(row["published_at"]) and (truncated or not lower <= instant(row["published_at"]) <= as_of)}
    retained.update(fetched)
    oldest = min((r["published_at"] for r in fetched.values()), default=stamp(as_of))
    covered = oldest if truncated else stamp(lower)
    if not full and state.get("covered_from") and covered <= state["scan_to"]:
        covered = min(covered, state["covered_from"])
    return {"version": 1, "releases": retained, "scan_to": stamp(as_of), "last_success_at": received,
            "last_full_at": stamp(as_of) if full else state["last_full_at"], "covered_from": covered}


def news_events(directory, as_of, since, cache_path):
    """Scan an English, exchange-tagged release window and preserve observed version times.

    New events become usable at actual response receipt, possibly a few seconds
    after the requested publication cutoff. The caller finalizes the scoring
    timestamp after this call. Check and publish processes share the same lock.
    """
    if since.tzinfo is None or as_of.tzinfo is None or since > as_of:
        raise ValueError("Expected an ordered, timezone-aware news window")
    cache_path = Path(cache_path)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with cache_path.with_name(cache_path.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = {"version": 1, "releases": {}}
        if cache_path.exists():
            state = json.loads(cache_path.read_text())
            if state.get("version") != 1 or not isinstance(state.get("releases"), dict):
                raise ValueError("Invalid news cache")
        status = "ok"
        if not state.get("scan_to") or as_of - instant(state["scan_to"]) >= POLL_GAP:
            try:
                state = refresh(state, since, as_of)
            except (OSError, URLError, HTTPException, ValueError, TypeError, KeyError):
                status = "cached" if state.get("last_success_at") else "unavailable"
            else:
                save_cache(cache_path, state)
    issuers = identities(directory)
    rows = [r for r in state["releases"].values() if since <= instant(r["published_at"]) <= as_of]
    events = [ev for row in rows for ev in evidence(row, issuers)]
    return events, dict(status=status, last_success_at=state.get("last_success_at"),
                        truncated=bool(state.get("covered_from") and instant(state["covered_from"]) > since),
                        covered_from=state.get("covered_from"), releases_seen=len(rows),
                        source="Press Release Feed", page_limit=PAGE_CAP, page_size=PAGE_SIZE)
