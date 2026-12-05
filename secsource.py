"""SEC Latest Filings discovery, daily index reconciliation and exhibit retrieval."""
from __future__ import annotations

import datetime as dt
import email.utils
from html import unescape
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import ssl
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

SEC = "https://www.sec.gov"
DEFAULT_UA = "SECEventResearch/0.1 (independent equity research; SEC filing monitor)"
ATOM = "{http://www.w3.org/2005/Atom}"
ACCESSION = re.compile(r"\d{10}-\d{2}-\d{6}")
EASTERN = ZoneInfo("America/New_York")
MAX_BYTES = 64 * 1024 * 1024
BASE_FORMS = ("8-K","6-K","10-K","10-Q","20-F")
FORMS = set(BASE_FORMS) | {form + "/A" for form in BASE_FORMS}


def utc_stamp(value: dt.datetime | None = None) -> str:
    value = value or dt.datetime.now(dt.timezone.utc)
    return value.astimezone(dt.timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def source_time(value: str, default_zone=None) -> str | None:
    if not value:
        return None
    value = dt.datetime.fromisoformat(value)
    if value.tzinfo is None:
        if default_zone is None:
            raise ValueError("SEC timestamp missing timezone")
        value = value.replace(tzinfo=default_zone)
    return utc_stamp(value)


def parse_atom(data: bytes, observed_at: str, form: str) -> tuple[list[dict], int]:
    root = ET.fromstring(data)
    if root.tag != ATOM + "feed":
        raise ValueError("SEC Latest Filings returned an unexpected response")
    entries = root.findall(ATOM + "entry")
    records = []
    for entry in entries:
        category = entry.find(ATOM + "category")
        form_type = category.get("term", "") if category is not None else ""
        if form_type not in (form, form + "/A"):
            continue
        link = entry.find(ATOM + "link[@rel='alternate']")
        if link is None:
            raise ValueError("SEC Atom filing missing alternate link")
        index_url = urljoin(SEC, link.attrib["href"])
        path = re.search(r"/Archives/edgar/data/(\d+)/\d+/(\d{10}-\d{2}-\d{6})-index\.html?$", urlsplit(index_url).path, re.I)
        if not path:
            raise ValueError(f"Unrecognized SEC filing link: {index_url}")
        cik, accession = path.groups()
        title = entry.findtext(ATOM + "title", "")
        company = re.sub(r"\s*\(\d{1,10}\)\s*\([^)]+\)\s*$", "", title.partition(" - ")[2])
        summary = re.sub(r"<[^>]*>", "", unescape(entry.findtext(ATOM + "summary", "")))
        filed = re.search(r"Filed:\s*(\d{4}-\d{2}-\d{2})", summary)
        records.append(dict(accession=accession, cik=cik, company=company, form=form_type,
                            index_url=index_url, filed_date=filed.group(1) if filed else None,
                            source_updated_at=source_time(entry.findtext(ATOM + "updated", "")),
                            observed_at=observed_at, discovery_source="sec_atom"))
    return records, len(entries)


def parse_daily_index(data: bytes, observed_at: str) -> list[dict]:
    lines = data.decode("latin-1").splitlines()
    if not any(line.startswith("CIK|Company Name|Form Type|Date Filed|File Name") for line in lines[:40]):
        raise ValueError("SEC daily master index lacks expected header")
    records = []
    for line in lines:
        fields = line.split("|")
        if len(fields) != 5 or fields[2] not in FORMS:
            continue
        cik, company, form, filed, filename = fields
        accession = filename.rsplit("/", 1)[-1].removesuffix(".txt")
        if not ACCESSION.fullmatch(accession) or not cik.isdigit():
            raise ValueError("Malformed SEC master index record")
        index_url = f"{SEC}/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{accession}-index.htm"
        filed_date = dt.date.fromisoformat(filed) if "-" in filed else dt.datetime.strptime(filed, "%Y%m%d").date()
        records.append(dict(accession=accession, cik=str(int(cik)), company=company, form=form,
                            index_url=index_url, filed_date=filed_date.isoformat(), source_updated_at=None,
                            observed_at=observed_at, discovery_source="sec_daily_index"))
    return records


class _DocumentTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_table = False
        self.row = []
        self.cell = None
        self.doc_href = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self.in_table = attrs.get("summary", "").lower() == "document format files"
        if not self.in_table:
            return
        if tag == "tr":
            self.row = []
            self.doc_href = None
        elif tag == "td":
            self.cell = []
        elif tag == "a" and self.cell is not None and len(self.row) == 2:
            self.doc_href = attrs.get("href")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if not self.in_table:
            return
        if tag == "td" and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row and self.doc_href:
            self.rows.append((self.row, self.doc_href))
        elif tag == "table":
            self.in_table = False


def parse_filing_index(data: bytes, index_url: str, form: str) -> tuple[str | None, list[dict]]:
    html = data.decode("utf-8", errors="replace")
    match = re.search(r">\s*Accepted\s*</div>\s*<div\b[^>]*>\s*([0-9-]{10} [0-9:]{8})", html, re.I)
    accepted = source_time(match.group(1), EASTERN) if match else None
    table = _DocumentTable()
    table.feed(html)
    documents = []
    for row, href in table.rows:
        if len(row) < 4:
            continue
        doc_type = row[3].strip().upper()
        if doc_type != form.upper() and not re.match(r"^EX[-. ]?99(?:\D|$)", doc_type):
            continue
        url = urljoin(index_url, href)
        parts = urlsplit(url)
        if "doc" in parse_qs(parts.query):
            url = urljoin(index_url, parse_qs(parts.query)["doc"][0])
        parts = urlsplit(url)
        if parts.hostname != "www.sec.gov" or not parts.path.startswith("/Archives/edgar/data/"):
            raise ValueError("Unexpected document link in SEC index")
        documents.append(dict(url=url, type=doc_type, description=row[1], filename=parts.path.rsplit("/", 1)[-1]))
    if not any(doc["type"] == form.upper() for doc in documents):
        raise ValueError(f"No {form} primary document found in SEC index {index_url}")
    return accepted, documents


class SecClient:
    """Shared SEC client. Rate limit includes both polling and document retries."""
    def __init__(self, user_agent: str | None = None, timeout: float = 20):
        self.user_agent = user_agent or os.environ.get("SEC_USER_AGENT") or DEFAULT_UA
        self.timeout = timeout
        self.context = ssl.create_default_context()
        if not self.context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
            self.context.load_verify_locations("/etc/ssl/cert.pem")
        self._last_request = 0.0
        self._cooldown_until = 0.0
        self._lock = threading.Lock()

    @property
    def cooldown_remaining(self) -> float:
        return max(0.0,self._cooldown_until - time.monotonic())

    def get(self, url: str) -> bytes:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in {"www.sec.gov", "data.sec.gov", "efts.sec.gov"}:
            raise ValueError("Only HTTPS SEC sources are supported")
        for attempt in range(3):
            with self._lock:
                if self._cooldown_until > time.monotonic():
                    raise RuntimeError("SEC rate-limit cooldown is active")
                time.sleep(max(0, self._last_request + 0.55 - time.monotonic()))
                self._last_request = time.monotonic()
            req = Request(url, headers={"User-Agent": self.user_agent, "Accept-Encoding": "identity"})
            try:
                with urlopen(req, context=self.context, timeout=self.timeout) as response:
                    body = response.read(MAX_BYTES + 1)
                    if len(body) > MAX_BYTES:
                        raise ValueError(f"SEC document exceeds {MAX_BYTES} byte collector limit: {url}")
                    return body
            except HTTPError as exc:
                if exc.code in (403, 429):
                    retry = exc.headers.get("Retry-After", "")
                    try:
                        delay = int(retry) if retry.isdigit() else email.utils.parsedate_to_datetime(retry).timestamp() - time.time()
                    except (TypeError, ValueError):
                        delay = 60
                    self._cooldown_until = time.monotonic() + max(1, delay)
                    raise
                if exc.code not in (500, 502, 503, 504) or attempt == 2:
                    raise
            except (URLError, TimeoutError):
                if attempt == 2:
                    raise
            time.sleep(2 ** (attempt + 1))
        raise AssertionError("unreachable")

    def discover(self, form: str, known_accessions: set[str] | None = None, max_pages: int = 5) -> list[dict]:
        """Read latest pages; stop at a full page of already-known filings."""
        if form not in FORMS or max_pages < 1:
            raise ValueError("Expected a supported SEC form and positive page limit")
        results = {}
        for page in range(max_pages):
            params = {"action": "getcurrent", "type": form, "owner": "exclude",
                      "count": "100", "output": "atom", "start": page * 100}
            payload = self.get(f"{SEC}/cgi-bin/browse-edgar?{urlencode(params)}")
            records, page_size = parse_atom(payload, utc_stamp(), form)
            for row in records:
                results.setdefault(row["accession"], row)
            if page_size < 100 or (records and known_accessions and all(row["accession"] in known_accessions for row in records)):
                break
        return list(results.values())

    def filing_documents(self, index_url: str, form: str) -> dict:
        raw = self.get(index_url)
        observed = utc_stamp()
        accepted, documents = parse_filing_index(raw, index_url, form)
        return dict(accepted_at=accepted, accepted_source="sec_filing_index" if accepted else None,
                    index_observed_at=observed, documents=documents, index_bytes=raw)

    def daily_index(self, date: dt.date) -> list[dict]:
        quarter = (date.month - 1) // 3 + 1
        path = f"/Archives/edgar/daily-index/{date.year}/QTR{quarter}/master.{date:%Y%m%d}.idx"
        raw = self.get(SEC + path)
        return parse_daily_index(raw, utc_stamp())
