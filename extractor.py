"""Conservative parser for full-year consolidated revenue guidance in USD.

A missing prior is an observation, not a revision. Ambiguous or conflicting
ranges are omitted. Evidence retains the source's wording and numbers.
"""
from __future__ import annotations

from collections import defaultdict
from html.parser import HTMLParser
import re


class _DocumentText(HTMLParser):
    """Keep paragraphs and complete table rows together, including inline XBRL."""

    boundaries = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6",
                  "section", "article", "tr", "br", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = []
        self.table_row = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "head", "ix:hidden", "ix:header"}:
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag == "tr":
            self.table_row = True
        if tag in {"td", "th"}:
            self.parts.append(" | ")
        elif tag in self.boundaries:
            self.parts.append(" " if self.table_row and tag not in {"tr", "table"} else "\n")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag == "tr":
            self.table_row = False
        if tag in self.boundaries:
            self.parts.append(" " if self.table_row else "\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data.replace("\n", " ").replace("\r", " "))


_YEAR = r"(?:20\d{2}|(?<=FY)\d{2})"
_ANNUAL = r"(?:full[ -]year|fiscal(?:[ -]year)?|annual(?:[ -]year)?|calendar[ -]year|FY)"
_SCOPE = re.compile(
    rf"\b{_ANNUAL}\s*(?:(?:guidance|outlook|forecast|ending|ending on|ended|for|of|the)\s+)*"
    rf"(?:[A-Z][a-z]{{2,8}}\.?\s+\d{{1,2}},?\s+)?(?P<after>{_YEAR})\b|"
    rf"\b(?P<before>20\d{{2}})\s+(?:{_ANNUAL}|financial\s+(?:guidance|outlook)|"
    r"(?:revenue|sales)\s+(?:guidance|outlook))\b", re.I)
_ANNUAL_TERM = re.compile(r"\b(?:full[ -]year|fiscal[ -]year|annual|calendar[ -]year|FY\s*\d)", re.I)
_QUARTER = re.compile(r"\b(?:quarters?|Q[1-4]|[1-4]Q)\b", re.I)
_GUIDE = re.compile(r"\b(?:guidance|outlook|forecast[\w]*|expect(?:s|ed)?|project(?:s|ed)?|anticipate(?:s|d)?|"
                    r"updat(?:e[sd]?|ing)|rais(?:e[sd]?|ing)|reaffirms?|reiterates?|maintains?|target(?:ing|s)?)\b", re.I)
_METRIC = re.compile(r"\b(?:revenues?|sales)\b", re.I)
_SCOPE_EXCLUDED = re.compile(
    r"\b(?:subscription|product|segment|organic|adjusted|international|domestic|digital|service[s]?|"
    r"consumer|software|hardware|recurring|same.store|comparable|advertising|license|licen[cs]ing|"
    r"commercial|partner|cloud|U\.S\.|US|non[- ]GAAP|constant[- ]currency)"
    r"(?:\s+(?:net|total))?\s+(?:revenues?|sales)\b|"
    r"\b(?:revenues?|sales)\s+(?:growth|for (?:the |our )?(?:segment|[A-Z][\w-]+ product)|from(?!\s*(?:US\$|USD|\$|[0-9]))|excluding)\b", re.I)
_OTHER = re.compile(r"\b(?:EPS|EBITDA|income|margin|cash flow|capital expenditure|operating expense|"
                    r"bookings|earnings per share|profit|gross profit|dividend|share repurchases?)\b", re.I)
_UNSAFE = re.compile(r"\b(?:withdraw(?:n|s|ing)?|suspend(?:ed|s|ing)?|discontinu(?:e[ds]?|ing)|"
                     r"pro[ -]?forma|constant[- ]currency|exclud(?:es?|ing) (?:the )?(?:acquisition|divestiture)|"
                     r"continuing operations only)\b", re.I)
_SCOPE_CHANGE = re.compile(
    r"\b(?:guidance|outlook|forecast)\b.{0,120}\b(?:to reflect|reflecting|adjusted for)\b.{0,90}"
    r"\b(?:divestiture|divestment|disposition|acquisition|removal of|sale of)\b|"
    r"\b(?:due to|in connection with|following) (?:the |its |our )?(?:divestiture|divestment|sale|acquisition)"
    r"\b.{0,130}\b(?:revis\w*|updat\w*|adjust\w*)\b.{0,40}\b(?:guidance|outlook|forecast)\b",
    re.I)
_FOREIGN_DEFAULT = re.compile(r"(?:amounts|figures|financial (?:data|information|statements)).{0,45}"
                              r"(?:Canadian|Australian|Hong Kong|Singapore|New Zealand) dollars", re.I)
_AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_UNIT = r"(?:billion[s]?|million[s]?|thousand[s]?|bn|mm|[bmk])(?![a-z])"
_PAIR = re.compile(
    rf"(?P<currency>US\s*\$|USD\s*\$?|\$)?\s*(?P<lo>{_AMOUNT})\s*(?P<u1>{_UNIT})?\s*"
    rf"(?:[-–—]|\bto\b|\band\b)\s*(?:US\s*\$|USD\s*\$?|\$)?\s*"
    rf"(?P<hi>{_AMOUNT})\s*(?P<u2>{_UNIT})?(?!\d|\.\d)", re.I)
_MAG = {"b": 10**9, "m": 10**6, "t": 10**3, "k": 10**3}
_HEADER_UNIT = re.compile(r"(?:\$|USD|dollars?)\s*(?:amounts?\s+)?(?:in\s+)?(billions|millions|thousands)\b|"
                          r"in\s+(billions|millions|thousands)\s+(?:of\s+)?(?:US\s*)?dollars\b", re.I)
_SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-Z‘“\-•]|\d{1,3}\s+[A-Z])")
_PREVIOUS = re.compile(r"\b(?:prior|previous(?:ly)?|earlier|former|formerly|original)\b", re.I)
_CURRENT = re.compile(r"\b(?:now|current|updated|revised|new|raising|raised|lowered|reaffirmed|reaffirms)\b", re.I)
_FOREIGN_CURRENCY = re.compile(r"(?:\b(?:CAD|AUD|HKD|SGD|NZD|CNY|RMB|EUR|GBP|JPY)\b|€|£|¥|"
                               r"(?:C|CA|AU|A|HK|SG|NZ)\$)", re.I)
_METRIC_PREFIXES = {
    "a", "and", "annual", "anticipate", "anticipates", "company", "company's", "consolidated",
    "current", "expects", "expect", "expected", "expecting", "fiscal", "forecast", "forecasts",
    "for", "fy", "gaap", "guidance", "in", "its", "new", "of", "on", "our", "outlook",
    "prior", "project", "projected", "projects", "raise", "raised", "raises", "raising",
    "reaffirm", "reaffirmed", "reaffirms", "reported", "revised", "sees", "the", "to",
    "updated", "with", "year",
}


def _year(text):
    match = _SCOPE.search(text)
    if not match:
        # A separate paragraph beginning "For 2025, the company expects ..."
        # specifies the whole year, even after a paragraph about the next quarter.
        block = re.match(r"(?:[•–-]\s*)?For\s+(20\d{2})\s*,", text, re.I)
        return int(block[1]) if block else None
    number = int(match.group("after") or match.group("before"))
    return number if number >= 2000 else number + 2000


def _amounts(match, unit_hint):
    u1, u2 = match.group("u1", "u2")
    u1, u2 = u1 or u2 or unit_hint, u2 or u1 or unit_hint
    if not u1 or not u2 or (not match.group("currency") and not unit_hint):
        return None
    lo = float(match["lo"].replace(",", "")) * _MAG[u1[0].lower()]
    hi = float(match["hi"].replace(",", "")) * _MAG[u2[0].lower()]
    return (lo, hi) if 0 < lo <= hi else None


def _lines(raw):
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raw = raw.decode("cp1252", errors="replace")
    if re.search(r"<(?:html|body|p|div|td|tr|span|h[1-6])\b", raw, re.I):
        parser = _DocumentText()
        parser.feed(raw)
        parser.close()
        raw = "".join(parser.parts)
    return [line for chunk in raw.splitlines()
            if (line := " ".join(chunk.replace("\u00ad", "").split()).strip(" |"))]


def _company_metric(prefix):
    # "Cloud net revenue" is a different measure even when the paragraph is
    # headed "company outlook". Require neutral wording before the measure.
    prefix = re.sub(r"(?:\b(?:consolidated|net|total|company|reported)\s+)+$", "", prefix, flags=re.I)
    word = re.search(r"([A-Za-z]+(?:['’]s)?)\s+$", prefix)
    return not word or word.group(1).lower().replace("’", "'") in _METRIC_PREFIXES


def _ranges(sentence, unit_hint=None):
    """Find only dollar intervals referring to revenue, stopping at other metrics."""
    matches = []
    metrics = list(_METRIC.finditer(sentence))
    if not metrics or _UNSAFE.search(sentence):
        return matches
    for pair in _PAIR.finditer(sentence):
        before = sentence[:pair.start()]
        anchors = [anchor for anchor in metrics if anchor.start() < pair.start()]
        if not anchors:
            continue
        anchor = anchors[-1]
        context = sentence[max(0, anchor.start() - 40):pair.start() + 8]
        gap = sentence[anchor.end():pair.start()]
        if not _company_metric(sentence[:anchor.start()]) or _SCOPE_EXCLUDED.search(context) or _OTHER.search(gap):
            continue
        if len(gap) > 220 or re.search(r"\b(?:of which|including|incremental|contribution from|totaled|came in at)\b",
                                        gap, re.I):
            continue
        if re.search(r"(?:C|CA|AU|A|HK|SG|S|NZ)\s*$", before[-3:]) and pair.group("currency") == "$":
            continue
        if sentence[pair.end():].lstrip().startswith("%"):
            continue
        amounts = _amounts(pair, unit_hint)
        if amounts:
            matches.append((pair, amounts))
    return matches


def _observation(year, band, prior, evidence):
    return dict(year=year, low=band[0], high=band[1], prior_low=prior[0] if prior else None,
                prior_high=prior[1] if prior else None, evidence=evidence)


def _parse_statement(statement, year, scope_context):
    if _QUARTER.search(statement) and not _ANNUAL_TERM.search(statement):
        return None
    # Avoid assigning the quarter's band to a mixed annual + quarterly sentence or table.
    if _QUARTER.search(statement) and _ANNUAL_TERM.search(statement):
        return None
    if _FOREIGN_CURRENCY.search(statement):
        return None
    hint = _HEADER_UNIT.search(statement)
    bands = _ranges(statement, next((g for g in hint.groups() if g), None) if hint else None)
    if len(bands) not in {1, 2}:
        return None
    context = scope_context + " " + statement
    if not _GUIDE.search(context):
        return None
    first, first_band = bands[0]
    prefix = statement[:first.start()]
    if (len(bands) == 1 and _PREVIOUS.search(prefix) and not _CURRENT.search(prefix)
            and not re.search(r"(?:we|now) expect", prefix, re.I)):
        return None
    if len(bands) == 1 and re.search(r"\b(?:rais\w*|lower\w*|increas\w*|decreas\w*|revis\w*)\b.{0,75}\bfrom\s*$", prefix, re.I):
        return None  # two single-point estimates connected by "from ... to ..."
    if len(bands) == 1:
        current, prior = first_band, None
    else:
        other, second_band = bands[1]
        bridge = statement[first.end():other.start()]
        if _PREVIOUS.search(bridge) or re.search(r"\bfrom\b", bridge, re.I) or _PREVIOUS.search(statement[other.end():other.end()+21]):
            current, prior = first_band, second_band
        elif _PREVIOUS.search(prefix) or re.search(r"\bfrom\s*$", prefix, re.I):
            current, prior = second_band, first_band
        else:
            return None
    evidence = statement if _year(statement) else (scope_context + " | " + statement).strip(" |")
    return _observation(year, current, prior, evidence)


def _table_observation(line, nearby):
    """Align intervals with labeled columns, including adjacent quarter columns."""
    cells = [s.strip() for s in line.split("|") if s.strip()]
    if len(cells) < 2 or not re.match(r"^(?:(?:consolidated|net|total|company)\s+)*(?:revenues?|sales)\b",
                                     cells[0], re.I):
        return None
    if _SCOPE_EXCLUDED.search(cells[0]) or _UNSAFE.search(line) or _FOREIGN_CURRENCY.search(line):
        return None
    for header in reversed(nearby):
        if "|" not in header or not _GUIDE.search(header):
            continue
        columns = [s.strip() for s in header.split("|") if s.strip()]
        # The header may contain a currency-unit cell over the metric column.
        if len(columns) == len(cells):
            columns = columns[1:]
        if len(columns) != len(cells) - 1:
            continue
        hint = _HEADER_UNIT.search(cells[0] + " " + header)
        unit = next((g for g in hint.groups() if g), None) if hint else None
        current, previous = {}, {}
        for label, cell in zip(columns, cells[1:]):
            year = _year(label)
            if not year or _QUARTER.search(label) or not _GUIDE.search(label):
                continue
            pairs = list(_PAIR.finditer(cell))
            if len(pairs) != 1 or not (band := _amounts(pairs[0], unit)):
                continue
            target = previous if _PREVIOUS.search(label) else current
            if year in target:
                return None
            target[year] = band
        if len(current) == 1:
            year, band = next(iter(current.items()))
            return _observation(year, band, previous.get(year), header + " | " + line)
    return None


def extract(html: str | bytes) -> list[dict]:
    """Return one unambiguous annual USD revenue range per fiscal year."""
    lines = _lines(html)
    if _FOREIGN_DEFAULT.search(" ".join(lines)) and not any("US$" in l or "USD" in l for l in lines):
        return []
    # Only invalidate when management explicitly links this guidance to a
    # changed consolidation perimeter. General M&A boilerplate is common.
    excluded_years = set()
    for line in lines:
        for clause in _SENTENCES.split(line):
            if _SCOPE_CHANGE.search(clause) and (changed_year := _year(clause)):
                excluded_years.add(changed_year)
    candidates = defaultdict(list)
    for i, line in enumerate(lines):
        if not _METRIC.search(line) or not re.search(r"\d", line):
            continue
        # Some issuers put the parenthetical old range on a separate HTML row.
        if i + 1 < len(lines) and re.fullmatch(
                r"\(?\s*(?:previously|prior(?: guidance)?[: ]|previous guidance[: ]).{1,110}\)?", lines[i+1], re.I):
            if _PAIR.search(lines[i+1]) and not _OTHER.search(lines[i+1]) and not _METRIC.search(lines[i+1]):
                line += " " + lines[i+1]
        if "|" in line and (table := _table_observation(line, lines[max(i-3, 0):i])):
            candidates[table["year"]].append(table)
            continue
        # Heading lookback is bounded and terminates at quarterly/historical sections.
        neighborhood = []
        for earlier in reversed(lines[max(i-4, 0):i]):
            if len(earlier) > 700:
                break
            if _QUARTER.search(earlier) and not _ANNUAL_TERM.search(earlier):
                break
            neighborhood.insert(0, earlier)
            if _year(earlier):
                break
        heading = " ".join(neighborhood)
        inherited_year = _year(heading)
        for sentence in _SENTENCES.split(line):
            statement_year = _year(sentence)
            year = statement_year or inherited_year
            if not year:
                continue
            if not statement_year and not _ANNUAL_TERM.search(sentence):
                # A dated heading scopes its own metric rows. It cannot turn
                # a nearby discussion of past sales or multiyear targets
                # into another annual forecast.
                starts_metric = re.match(r"^[^\w]*(?:(?:total|net|GAAP|consolidated|company)\s+)*"
                                         r"(?:revenues?|sales)\b", sentence, re.I)
                if not (_GUIDE.search(sentence) or starts_metric):
                    continue
                if not ((_GUIDE.search(heading) or _GUIDE.search(sentence))
                        and (_ANNUAL_TERM.search(heading) or _year(heading))):
                    continue
                if _QUARTER.search(heading):
                    continue
            if not statement_year and _SCOPE_EXCLUDED.search(heading[-65:]):
                continue
            result = _parse_statement(sentence, year, heading)
            if result:
                candidates[year].append(result)
    accepted = []
    for year, observations in sorted(candidates.items()):
        if year in excluded_years:
            continue
        current = {(r["low"], r["high"]) for r in observations}
        priors = {(r["prior_low"], r["prior_high"]) for r in observations if r["prior_low"] is not None}
        if len(current) == 1 and len(priors) <= 1:
            accepted.append(max(observations, key=lambda r: r["prior_low"] is not None))
    return accepted
