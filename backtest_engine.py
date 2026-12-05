"""Evaluate equal-weight top-ten cohorts from timestamped, publicly released rankings."""

from datetime import date, datetime, time, timedelta, timezone
import math
from statistics import fmean
from zoneinfo import ZoneInfo


EASTERN = ZoneInfo("America/New_York")
HORIZONS = (1, 5, 20)
CUTOFF = time(9, 15)
ONE_DAY = timedelta(days=1)
MODEL = "event-score-v1"

# NYSE Group's dated equity calendars, including the 2025 national day of mourning.
# https://ir.theice.com/press/news-details/2021/NYSE-Group-Announces-2022-2023-and-2024-Holiday-and-Early-Closings-Calendar/default.aspx
# https://ir.theice.com/press/news-details/2022/NYSE-Group-Announces-2023-2024-and-2025-Holiday-and-Early-Closings-Calendar/default.aspx
# https://ir.theice.com/press/news-details/2025/NYSE-Group-Announces-2026-2027-and-2028-Holiday-and-Early-Closings-Calendar/
# https://www.nyse.com/publicdocs/nyse/markets/american-options/rule-interpretations/2025/National_Day_of_Mourning_20250102.pdf
CLOSURES = {
    2022: "01-17 02-21 04-15 05-30 06-20 07-04 09-05 11-24 12-26",
    2023: "01-02 01-16 02-20 04-07 05-29 06-19 07-04 09-04 11-23 12-25",
    2024: "01-01 01-15 02-19 03-29 05-27 06-19 07-04 09-02 11-28 12-25",
    2025: "01-01 01-09 01-20 02-17 04-18 05-26 06-19 07-04 09-01 11-27 12-25",
    2026: "01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25",
    2027: "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 11-25 12-24",
    2028: "01-17 02-21 04-14 05-29 06-19 07-04 09-04 11-23 12-25",
}
EARLY_CLOSES = {
    2022: "11-25", 2023: "07-03 11-24", 2024: "07-03 11-29 12-24",
    2025: "07-03 11-28 12-24", 2026: "11-27 12-24", 2027: "11-26", 2028: "07-03 11-24",
}


def dated_set(years):
    return {date.fromisoformat(f"{year}-{day}") for year, days in years.items() for day in days.split()}


CLOSED = dated_set(CLOSURES)
EARLY = dated_set(EARLY_CLOSES)


def instant(value):
    when = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(when, datetime) or when.utcoffset() is None:
        raise ValueError("A timezone-aware timestamp is required.")
    return when.astimezone(timezone.utc)


def utc_text(when):
    return instant(when).isoformat().replace("+00:00", "Z")


def is_session(day):
    if day.year not in CLOSURES:
        raise ValueError(f"NYSE calendar does not cover {day.year}.")
    return day.weekday() < 5 and day not in CLOSED


def cutoff_at(day):
    return datetime.combine(day, CUTOFF, EASTERN)


def close_at(day):
    if not is_session(day):
        raise ValueError("Requested a closing time on a nontrading day.")
    return datetime.combine(day, time(13 if day in EARLY else 16), EASTERN)


def next_session(day):
    day += ONE_DAY
    while not is_session(day):
        day += ONE_DAY
    return day


def first_cutoff_on_or_after(when):
    day = when.astimezone(EASTERN).date()
    if is_session(day) and when <= cutoff_at(day):
        return day
    return next_session(day)


def snapshot_holdings(snapshot, scored_at):
    # Reject damaged or forward-dated inputs as a unit; re-sorting the survivors
    # would retroactively change the public top ten.
    if snapshot["model_version"] != MODEL:
        raise ValueError("Unexpected ranking model version.")
    evidence_clocks = [snapshot[key] for key in ("latest_evidence_at", "listings_as_of") if snapshot.get(key)]
    holdings = []
    symbols = set()
    for rank, row in enumerate(snapshot["rows"], start=1):
        symbol = row["symbol"]
        if not isinstance(symbol, str) or not symbol.strip() or symbol in symbols or row["rank"] != rank:
            raise ValueError("Public snapshot has a repeated ticker or an inconsistent rank.")
        symbols.add(symbol)
        for event in row.get("events", []):
            for report in [event, *event.get("corroboration", [])]:
                evidence_clocks.extend((report["available_at"], report["published_at"]))
        if rank <= 10:
            holding = {"rank": rank, "symbol": symbol}
            if "score" in row:
                holding["score"] = row["score"]
            holdings.append(holding)
    if any(instant(clock) > scored_at for clock in evidence_clocks):
        raise ValueError("A contributing source became available after the ranking decision.")
    return holdings


def select_cohorts(public_snapshots, now, *, first_session=None, last_session=None):
    """Assign a release to one session only. A newer incomplete ranking supersedes an older full one."""
    now = instant(now)
    first_session = date.fromisoformat(first_session) if isinstance(first_session, str) else first_session
    last_session = date.fromisoformat(last_session) if isinstance(last_session, str) else last_session
    if first_session and last_session and first_session > last_session:
        raise ValueError("First entry session must precede or equal the last entry session.")
    by_entry = {}
    first_possible = None
    for snap in public_snapshots:
        released = instant(snap["published_at"])
        if released > now:
            continue
        scored = instant(snap["as_of"])
        if scored > released:
            raise ValueError("Ranking decision is later than the recorded public release.")
        day = first_cutoff_on_or_after(released)
        if (first_session and day < first_session) or (last_session and day > last_session):
            continue
        first_possible = day if first_possible is None else min(first_possible, day)
        # A deployment of an old score after the previous cutoff cannot refresh it.
        if first_cutoff_on_or_after(scored) != day:
            continue
        holdings = snapshot_holdings(snap, scored)
        key = (released, scored)
        previous = by_entry.get(day)
        if previous and key == previous[0] and previous[2] != holdings:
            raise ValueError("Conflicting rankings share a release and decision timestamp.")
        if previous is None or key > previous[0]:
            by_entry[day] = (key, snap, holdings)

    cohorts = []
    day = first_session or first_possible
    if day is None:
        return cohorts
    last = max([now.astimezone(EASTERN).date(), *by_entry])
    if last_session:
        last = min(last, last_session)
    while day <= last:
        if is_session(day) and (cutoff_at(day) <= now or day in by_entry):
            record = by_entry.get(day)
            cohort = {"entry_date": day.isoformat(), "cutoff_at": utc_text(cutoff_at(day)),
                      "status": "no_snapshot", "holdings": [], "published_at": None,
                      "ranking_as_of": None, "source_url": None}
            if record:
                _, snapshot, holdings = record
                status = "formed" if len(holdings) == 10 else "insufficient_names"
                if cutoff_at(day) > now:
                    status = "provisional"
                cohort.update(status=status, holdings=holdings, published_at=snapshot["published_at"],
                              ranking_as_of=snapshot["as_of"], source_url=snapshot["source_url"])
            cohorts.append(cohort)
        day += ONE_DAY
    return cohorts


def price(bars, symbol, day, field):
    value = bars.get(symbol, {}).get(day, {}).get(field)
    if type(value) in (float, int) and math.isfinite(value) and value > 0:
        return value
    return None


def outcome(cohort, exit_day, bars, now, net_factor):
    exit_date = exit_day.isoformat() if exit_day else None
    result = {"status": "pending", "exit_date": exit_date, "net_return": None,
              "spy_return": None, "spy_net_return": None, "excess": None, "missing_symbols": []}
    if cohort["status"] in ("no_snapshot", "insufficient_names"):
        result["status"] = "ineligible"
        return result
    if cohort["status"] == "provisional" or exit_day is None or now < close_at(exit_day):
        return result

    relatives = {}
    for symbol in [holding["symbol"] for holding in cohort["holdings"]] + ["SPY"]:
        start = price(bars, symbol, cohort["entry_date"], "open")
        end = price(bars, symbol, result["exit_date"], "close")
        if start is None or end is None:
            result["missing_symbols"].append(symbol)
        else:
            relatives[symbol] = end / start
    if result["missing_symbols"]:
        result["status"] = "missing_prices"
        return result
    gross = fmean(relatives[h["symbol"]] for h in cohort["holdings"])
    net = gross * net_factor - 1
    benchmark = relatives["SPY"] - 1
    result.update(status="complete", net_return=net, spy_return=benchmark,
                  spy_net_return=relatives["SPY"] * net_factor - 1, excess=net - benchmark)
    return result


def summarize(cohorts, horizon):
    outcomes = [cohort["outcomes"][str(horizon)] for cohort in cohorts]
    complete = [r for r in outcomes if r["status"] == "complete"]
    summary = {"sessions": horizon, "completed": len(complete)}
    for state in ("pending", "missing_prices", "ineligible"):
        summary[state] = sum(r["status"] == state for r in outcomes)
    for key in ("net_return", "spy_return", "spy_net_return", "excess"):
        summary["mean_" + key] = fmean(r[key] for r in complete) if complete else None
    summary["win_rate"] = fmean(r["excess"] > 1e-12 for r in complete) if complete else None
    return summary


def evaluate(public_snapshots, bars, now, *, cost_bps=10.0, first_session=None, last_session=None):
    """Top-10 net vs SPY gross for separate daily cohorts. Return fractions, unannualized."""
    now = instant(now)
    if not math.isfinite(cost_bps) or not 0 <= cost_bps < 10000:
        raise ValueError("Per-side cost must be in [0, 10000) basis points.")
    snapshots = [s for s in public_snapshots if instant(s["published_at"]) <= now]
    cohorts = select_cohorts(snapshots, now, first_session=first_session, last_session=last_session)
    cost = cost_bps / 10000
    net_factor = (1 - cost) / (1 + cost)
    for cohort in cohorts:
        exit_day = date.fromisoformat(cohort["entry_date"])
        outcomes = {}
        for h in range(1, max(HORIZONS) + 1):
            if h in HORIZONS:
                outcomes[str(h)] = outcome(cohort, exit_day, bars, now, net_factor)
            if h < max(HORIZONS) and exit_day is not None:
                following = exit_day + ONE_DAY
                while following.year in CLOSURES and not is_session(following):
                    following += ONE_DAY
                # Retain shorter completed windows at the edge of the announced calendar.
                exit_day = following if following.year in CLOSURES else None
        cohort["outcomes"] = outcomes
    first = min((instant(s["published_at"]) for s in snapshots), default=None)
    return {"as_of": utc_text(now), "first_public_at": utc_text(first) if first else None,
            "snapshots_used": sum(c["published_at"] is not None for c in cohorts),
            "method": {"model_version": MODEL, "cost_bps_per_side": cost_bps,
                       "cutoff_et": "09:15", "entry_et": "09:30", "benchmark": "SPY",
                       "basket_size": 10, "horizons": list(HORIZONS),
                       "calendar_url": "https://www.nyse.com/trade/hours-calendars"},
            "horizons": [summarize(cohorts, h) for h in HORIZONS], "cohorts": cohorts}
