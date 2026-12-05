"""Point-in-time SEC evidence for the public stock ranking."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import gzip
from pathlib import Path
import re
import sqlite3

from extractor import _lines
from public_snapshot import SEC_DOCUMENT
from rank_rules import RULES as WEIGHTS


LIKELY_TEXT = re.compile(rb"repurchas|dividend|delist|bankrupt|petition", re.I)
ARCHIVE_TEXT = re.compile(r"\.(?:html?|txt)$", re.I)
HISTORICAL = re.compile(r"\b(?:previously (?:reported|disclosed|announced|approved|authorized)|"
                        r"as (?:earlier|previously)\b|last (?:year|quarter)|"
                        r"if|could|would|propos(?:al|ed)|subject to shareholder approval)\b", re.I)
DATE_LEAD = re.compile(r"\b(?:on|dated)\s+([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),?\s+(20\d\d)\b", re.I)
# Match the exchange's decision about the registrant's own security.
DELISTING = re.compile(
    r"\b(?:the (?:staff|panel)|nasdaq|NYSE(?: American)?) (?:has |had )?determined "
    r"(?:to delist (?:the )?(?:Company|Registrant)[’']s (?:common (?:stock|shares)|securities)"
    r"|that (?:the )?(?:Company|Registrant)[’']s (?:common stock|shares|securities)"
    r"(?:[^;!?]{0,115}?) will be delisted)", re.I)
DELISTING_CONDITION = re.compile(r"\b(?:if|unless|should the (?:company|registrant)|"
                                  r"in the event (?:that|of)|condition(?:al|ed) (?:on|upon)|"
                                  r"contingent (?:on|upon)|subject to (?:a|the) failure)\b", re.I)
DECISION_REVERSED = re.compile(
    r"\b(?:the |that |this |its )?(?:delisting )?(?:determination|decision|notice) "
    r"(?:has (?:since )?been|was) (?:subsequently |later |formally )?(?:withdrawn|rescinded|reversed|vacated)"
    r"|\b(?:nasdaq|nyse|the (?:staff|exchange|panel)) (?:has |subsequently |later )*"
    r"(?:withdrew|withdrawn|rescinded|reversed|vacated) (?:its|the|that|this) "
    r"(?:delisting )?(?:determination|decision|notice)\b", re.I)
DOLLARS = r"\$\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s+(?:billion|million|thousand)\b)?"
AUTHORIZATION_AMOUNT = re.compile(rf"\b(?:from {DOLLARS} to {DOLLARS}|up to {DOLLARS})", re.I)
AMOUNT = r"(?:\$[\d.,]+|\d+(?:\.\d+)?\s*(?:cents?|percent|%))"


def clock(value):
    stamp = datetime.fromisoformat(value) if isinstance(value, str) else value
    if stamp.tzinfo is None:
        raise ValueError("A timezone-aware SEC timestamp is required")
    return stamp.astimezone(timezone.utc)


def iso(stamp):
    return stamp.isoformat(timespec="microseconds").replace("+00:00", "Z")


def issuer_patterns(company, primary):
    name = r"\s+".join(re.escape(word) for word in company.rstrip(". ").split()) + r"\.?"
    subject = rf"(?:{name}|the (?:company|registrant))" if primary else name
    board = rf"(?:{subject})[’']s board(?: of directors)?"
    buyback = re.compile(
        rf"\b{board} (?:has )?(?:also )?(?:approved|authorized) "
        r"(?:an? (?:new |additional )?(?:(?:one|two|three|four|five|\d+)[- ]year )?"
        r"(?:stock|share) repurchase (?:program|plan)"
        r"|an (?:increase|expansion) (?:to|of|in) (?:its |the )?(?:existing )?"
        r"(?:share|stock) repurchase (?:program|authorization|plan))\b", re.I)
    dividend = re.compile(
        rf"\b(?:{subject}|{board}) (?:has )?(?P<action>increas(?:ed|es)|rais(?:ed|es)|"
        rf"cut(?:s)?|reduc(?:ed|es)|lower(?:ed|s)) (?:its |the )?"
        rf"(?:(?:regular|annual|quarterly|monthly|cash|common) ){{0,3}}dividend "
        rf"(?:to|by|from) {AMOUNT}(?: per (?:common )?share)?", re.I)
    bankruptcy = re.compile(
        rf"\b{subject}(?: \(the [\"“](?:company|registrant)[\"”]\))? (?:has )?filed "
        r"(?:a )?voluntary petitions? (?:for (?:relief|reorganization) )?under "
        r"chapter (?:7|11)\b", re.I)
    return buyback, dividend, bankruptcy


def recent_statement(line, start, published):
    # A filing often repeats an old event to give background to a new one.
    prefix = line[:start]
    sentence = re.split(r"(?<=[.!?])\s+(?=[A-Z])", re.sub(r"\b(Inc|Corp|Co|Ltd)\.", r"\1", prefix))[-1]
    if HISTORICAL.search(sentence):
        return False
    dates = list(DATE_LEAD.finditer(prefix[-380:]))
    if dates:
        month, day, year = dates[-1].groups()
        try:
            action_date = datetime.strptime(f"{month[:3]} {day} {year}", "%b %d %Y").date()
        except ValueError:
            return False
        if not timedelta(0) <= published.date() - action_date <= timedelta(days=7):
            return False
    return True


def outstanding_delisting(line, match, next_line):
    tail = line[match.end():]
    clause = re.split(r"[.!?;]|,?\s+(?:but|although|whereas)\b|,\s+and\b|"
                      r"\band the (?:company|registrant) (?:can|may|will|expects to) appeal\b",
                      tail, maxsplit=1, flags=re.I)[0]
    condition = DELISTING_CONDITION.search(clause)
    if condition:
        # An appeal can stay enforcement of a decision already issued.
        if not re.match(r"\s+(?:(?:the (?:company|registrant)|it) )?(?:timely )?"
                        r"(?:appeals?|requests? a hearing|seeks? review)\b", clause[condition.end():], re.I):
            return False
    context = tail + " " + next_line
    return not DECISION_REVERSED.search(context[:700])


def excerpt(line, match, extend=False):
    phrases = [match.group()]
    if extend:
        # Quote the authorization limit separately. Cutting an arbitrary number
        # of characters can turn "$150 million" into "$150".
        tail = re.split(r"\.(?:\s|$)|[;!?]", line[match.end():], maxsplit=1)[0]
        amount = AUTHORIZATION_AMOUNT.search(tail)
        if amount and amount.start() < 280:
            phrases.append(amount.group())
    return " · ".join("“" + phrase + "”" for phrase in phrases)


def text_events(raw, company, primary, published):
    if not company or not LIKELY_TEXT.search(raw):
        return
    buyback, dividend, bankruptcy = issuer_patterns(company, primary)
    lines = _lines(raw)
    for index, line in enumerate(lines):
        for rule, category, title, extend in (
            (buyback, "buyback", "Board approved a share repurchase authorization", True),
            (dividend, "dividend", "", False),
            (bankruptcy, "bankruptcy", "Issuer filed a voluntary bankruptcy petition", False),
            (DELISTING, "delisting", "Exchange issued a delisting determination", False),
        ):
            # Only a primary current report may describe the registrant generically.
            if category == "delisting" and not primary:
                continue
            for match in rule.finditer(line):
                if not recent_statement(line, match.start(), published):
                    continue
                if category == "delisting":
                    next_line = lines[index + 1] if index + 1 < len(lines) else ""
                    if not outstanding_delisting(line, match, next_line):
                        continue
                key, heading = category, title
                if category == "dividend":
                    raised = match["action"].lower().startswith(("increas", "rais"))
                    key = "dividend_up" if raised else "dividend_down"
                    heading = "Issuer raised its dividend" if raised else "Issuer cut its dividend"
                yield key, heading, excerpt(line, match, extend)


def issuer_release(raw, company):
    # A company can attach a merger target's earnings release to its own 8-K.
    # Anchor the exhibit's announcement to this issuer before scoring its guidance.
    name = re.sub(r"[,\s]+(?:inc(?:orporated)?|corp(?:oration)?|ltd|plc)\.?$", "", company.strip(), flags=re.I)
    if not name:
        return False
    issuer = r"[\s.,]+".join(re.escape(w) for w in re.findall(r"[\w&'-]+", name))
    if not issuer:
        return False
    report = (rf"(?<!\w){issuer}\b(?:[, ]+(?:inc(?:orporated)?|corp(?:oration)?|ltd|plc)\.?)?"
              r"(?:\s*\([^)]{1,85}\))?[, ]+(?:(?:today|also) )?"
              r"(?:reports?|reported|announces?|announced|issues?|issued|updates?|updated)\b")
    header = " ".join(_lines(raw))[:2600]
    return bool(re.search(report, header, re.I))


def guidance_events(db, doc_id, available, as_of):
    # A later reparse can withdraw a previous result. Select the last completed
    # parser run by the cutoff, including runs that produced no observations.
    runs = [(clock(r["completed_at"]), r["parser_version"]) for r in db.execute(
        "SELECT completed_at,parser_version FROM parse_runs WHERE document_id=?", (doc_id,))]
    last_run = max((r for r in runs if r[0] <= as_of), default=None)
    if not last_run:
        return
    for g in db.execute("""SELECT * FROM guidance WHERE document_id=? AND parser_version=?
                           AND prior_low_usd IS NOT NULL AND prior_high_usd IS NOT NULL""",
                        (doc_id, last_run[1])):
        old_lo, old_hi, lo, hi = (g[k] for k in ("prior_low_usd", "prior_high_usd", "low_usd", "high_usd"))
        observed = max(available, clock(g["ready_at"]), last_run[0])
        if observed > as_of or not (0 < old_lo <= old_hi and 0 < lo <= hi) or lo + hi == old_lo + old_hi:
            continue
        raised = lo + hi > old_lo + old_hi
        fy = g["fiscal_year"]
        change = (lo + hi) / (old_lo + old_hi) - 1
        reason = (f"The filing compares its FY{fy} revenue outlook of ${lo:,.0f}–${hi:,.0f} with "
                  f"${old_lo:,.0f}–${old_hi:,.0f} previously. The midpoint changed {change:+.2%}.")
        yield ("guidance_up" if raised else "guidance_down", f"FY{fy} revenue guidance midpoint "
               + ("increased" if raised else "decreased"), reason, observed, str(fy))


def sec_events(db_path, as_of, since):
    """Read an atomic journal view; only disclosures accepted within the supplied window qualify."""
    as_of, since = clock(as_of), clock(since)
    selected = {}
    address = Path(db_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(address, uri=True, timeout=15)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        # Avoid scoring a joint filing on behalf of the wrong issuer or treating
        # the quoted historical disclosures in an amendment as a new event.
        docs = db.execute("""SELECT f.accession, f.cik, f.company, f.form, f.accepted_at, f.first_seen_at,
                                    d.id,d.type,d.url,d.received_at
                             FROM filings f JOIN documents d USING(accession)
                             WHERE f.form IN ('8-K','6-K')
                               AND (d.type=f.form OR d.type LIKE 'EX-99%')
                               AND julianday(f.accepted_at) BETWEEN julianday(?) AND julianday(?)
                               AND NOT EXISTS (SELECT 1 FROM filing_issuers i WHERE i.accession=f.accession
                                               AND i.cik!=f.cik)""", (iso(since), iso(as_of)))
        latest = {}
        for row in docs:
            published = clock(row["accepted_at"])
            available = max(published, clock(row["first_seen_at"]), clock(row["received_at"]))
            if available > as_of or not since <= published <= as_of or not SEC_DOCUMENT.fullmatch(row["url"]):
                continue
            key = row["accession"], row["url"]
            version = (clock(row["received_at"]), row["id"])
            if key not in latest or version > latest[key][0]:
                latest[key] = (version, row, published, available)
        for _, row, published, available in latest.values():
            if not ARCHIVE_TEXT.search(row["url"]):
                continue
            raw = db.execute("SELECT raw_gzip FROM documents WHERE id=?", (row["id"],)).fetchone()[0]
            primary = row["type"] == row["form"]
            raw = gzip.decompress(raw)
            company = row["company"] or ""
            events = [(k, t, r, available, "") for k, t, r in text_events(raw, company, primary, published)]
            guidance = list(guidance_events(db, row["id"], available, as_of))
            if guidance and (primary or issuer_release(raw, company)):
                events.extend(guidance)
            for category, title, reason, observed, year in events:
                event_id = ":".join(filter(None, ("sec", row["accession"], category, year)))
                candidate = {"kind": "sec", "cik": str(row["cik"]).zfill(10), "symbol": None,
                             "category": category, "title": title, "reason": reason, "url": row["url"],
                             "prior_url": row["url"] if year else None, "published_at": iso(published),
                             "available_at": iso(observed), "publisher": "SEC EDGAR", "event_id": event_id,
                             "base_points": WEIGHTS[category][1]}
                # An 8-K and its accompanying release often report the same action.
                # Use the first available evidence with the primary report as a tie-break.
                order = (observed, not primary, row["url"])
                if event_id not in selected or order < selected[event_id][0]:
                    selected[event_id] = order, candidate
    return [selected[key][1] for key in sorted(selected)]
