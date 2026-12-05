"""Publish the collector's public v1 snapshot to a GitHub Pages repository."""
import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote
from zoneinfo import ZoneInfo

SOURCE = Path(__file__).resolve().parent
SUPPORT = Path.home() / "Library/Application Support/SECEventResearch"
RUNTIME = SUPPORT / "publisher"
DATABASE = SUPPORT / "data/filings.sqlite3"
PUBLIC_FILE = "docs/data/v1/snapshot.json"
DIRECTORY_FILE = "docs/data/v1/stocks.json"
RANKINGS_FILE = "docs/data/v1/rankings.json"
BACKTEST_FILE = "docs/data/v1/backtest.json"
LABEL = "local.sec-event-research.publisher"
PLIST = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
DOMAIN = f"gui/{os.getuid()}"
TARGET = f"{DOMAIN}/{LABEL}"
INTERVAL = 900


class PublishError(RuntimeError):
    pass


def timestamp(value):
    if not isinstance(value, str):
        raise PublishError("Missing snapshot timestamp.")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise PublishError("Invalid snapshot timestamp.") from error
    if result.tzinfo is None:
        raise PublishError("Snapshot timestamps must include a timezone.")
    return result


def should_publish(remote, local):
    """Ignore heartbeat-only changes and ensure the collected feed never goes backwards."""
    for snap in (remote, local):
        if type(snap.get("schema_version")) is not int or snap["schema_version"] != 1:
            raise PublishError("Publisher expects v1 snapshots.")
        if not all(isinstance(snap.get(k), list) for k in ("filings", "guidance", "examples")):
            raise PublishError("Invalid v1 snapshot collections.")
        if not isinstance(snap.get("validation"), dict):
            raise PublishError("Invalid validation metrics.")
    if all(local[k] == remote[k] for k in ("filings", "guidance", "examples", "validation")):
        return False
    if not local["filings"]:
        raise PublishError("The local collector has no filings to publish.")
    if timestamp(local["generated_at"]) < timestamp(remote["generated_at"]):
        raise PublishError("The candidate was exported before the public snapshot.")
    if timestamp(local["latest_poll_at"]) < timestamp(remote["latest_poll_at"]):
        raise PublishError("The remote snapshot has a newer successful collection.")
    newest_local = max((timestamp(r["accepted_at"]) for r in local["filings"] if r.get("accepted_at")), default=None)
    newest_remote = max((timestamp(r["accepted_at"]) for r in remote["filings"] if r.get("accepted_at")), default=None)
    if newest_remote and (not newest_local or newest_local < newest_remote):
        raise PublishError("The local latest accepted filing predates the published one.")
    return True


def gh_api(gh, endpoint, body=None, jq=None):
    args = [str(gh), "api", "--hostname", "github.com", endpoint]
    if jq:
        args.extend(["--jq", jq])
    if body is not None:
        args.extend(["--method", "PUT", "--input", "-"])
    env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1")
    result = subprocess.run(
        args, text=True, capture_output=True, timeout=60, env=env,
        input=json.dumps(body) if body is not None else None,
    )
    if result.returncode:
        # Do not print API response bodies or command input in unattended logs.
        status = re.search(r"\bHTTP (\d{3})\b", result.stderr)
        detail = "HTTP " + status[1] if status else f"gh exit {result.returncode}"
        raise PublishError(f"GitHub API failed ({detail}).")
    return json.loads(result.stdout)


def check_repository(repo, branch, gh):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise PublishError("Expected GitHub owner/repository.")
    info = gh_api(gh, f"repos/{repo}", jq="{full_name,default_branch,private,archived}")
    if info["full_name"].casefold() != repo.casefold() or info["default_branch"] != branch or info["private"] or info["archived"]:
        raise PublishError("Expected the configured active public repository and default branch.")


def write_asset(gh, endpoint, branch, sha, content, message):
    actor = gh_api(gh, "user", jq="{login,id}")
    identity = {"name": actor["login"], "email": f"{actor['id']}+{actor['login']}@users.noreply.github.com"}
    result = gh_api(gh, endpoint, {
        "message": message, "branch": branch, "sha": sha,
        "content": base64.b64encode(content).decode("ascii"),
        "author": identity, "committer": identity,
    })
    return result["commit"]["sha"][:12]


def publish(repo, branch, gh, database, check_only):
    check_repository(repo, branch, gh)
    endpoint = f"repos/{repo}/contents/{PUBLIC_FILE}"
    file = gh_api(gh, f"{endpoint}?ref={quote(branch, safe='')}")
    if file.get("type") != "file" or file.get("path") != PUBLIC_FILE or file.get("encoding") != "base64":
        raise PublishError("The public snapshot must already exist on the selected branch.")
    remote_bytes = base64.b64decode("".join(file["content"].split()), validate=True)
    remote = json.loads(remote_bytes)
    with tempfile.TemporaryDirectory(prefix="sec-public-snapshot-", dir=RUNTIME if SOURCE == RUNTIME else None) as temporary:
        reference = Path(temporary) / "reference.json"
        output = Path(temporary) / "candidate.json"
        reference.write_bytes(remote_bytes)
        # Preserve the current public examples and metrics even if someone updated the site.
        subprocess.run([sys.executable, str(SOURCE / "public_snapshot.py"), "--db", str(database),
                        "--reference-snapshot", str(reference), "--output", str(output)],
                       check=True, stdout=subprocess.DEVNULL, timeout=90)
        content = output.read_bytes()
    local = json.loads(content)
    if not should_publish(remote, local):
        return "Public snapshot is current."
    if check_only:
        return "A newer snapshot is available (checked without writing)."
    return "Published snapshot: " + write_asset(
        gh, endpoint, branch, file["sha"], content, "Update public SEC filing snapshot")


def directory_metadata(content):
    data = json.loads(content)
    if not isinstance(data, dict) or not isinstance(data.get("stocks"), list) or not data["stocks"]:
        raise PublishError("Expected a nonempty stock directory.")
    if data.get("source") != "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt":
        raise PublishError("Unexpected stock directory source.")
    symbols = set()
    mapped = 0
    for row in data["stocks"]:
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                for k in ("symbol", "name", "exchange")) or not {"cik", "tv_symbol"} <= row.keys():
            raise PublishError("Invalid stock directory entry.")
        chart = row["tv_symbol"]
        if chart is not None and (not isinstance(chart, str) or not re.fullmatch(r"[A-Z0-9_]+:[A-Z0-9][A-Z0-9._-]*", chart)):
            raise PublishError("Invalid stock directory chart symbol.")
        if row["symbol"] in symbols:
            raise PublishError("Duplicate symbol in stock directory.")
        symbols.add(row["symbol"])
        if row["cik"] is not None:
            if not isinstance(row["cik"], str) or not re.fullmatch(r"[0-9]{10}", row["cik"]):
                raise PublishError("Invalid stock directory CIK.")
            mapped += 1
    return timestamp(data.get("as_of")), len(symbols), mapped


def asset_bytes(repo, gh, file):
    # Above 1 MB GitHub's contents API omits the body but still supplies the Git blob SHA.
    body = file if file.get("encoding") == "base64" else gh_api(gh, f"repos/{repo}/git/blobs/{file['sha']}")
    if body.get("encoding") != "base64" or not isinstance(body.get("content"), str):
        raise PublishError("Could not read the published JSON file.")
    return base64.b64decode("".join(body["content"].split()), validate=True)


def ranking_inputs(payload):
    snapshot = []
    for row in payload["rows"]:
        events = [{k:v for k,v in event.items() if k != "points"} for event in row["events"]]
        snapshot.append((row["symbol"], row["name"], row["exchange"], row["other_symbols"],
                         sorted(events, key=lambda e: (e["category"], e["url"]))))
    return sorted(snapshot, key=lambda row: row[0])


def should_publish_rankings(remote, candidate):
    for item in (remote, candidate):
        if (item.get("schema_version") != 1 or item.get("model_version") != "event-score-v1"
                or not isinstance(item.get("rows"), list)):
            raise PublishError("Incompatible stock rankings snapshot.")
    previous, current = timestamp(remote["as_of"]), timestamp(candidate["as_of"])
    if current < previous:
        raise PublishError("The public rankings have a newer decision time.")
    for section, clock in (("coverage", "latest_sec_poll_at"), ("news", "last_success_at")):
        before, after = remote[section][clock], candidate[section][clock]
        if before and (not after or timestamp(after) < timestamp(before)):
            raise PublishError("An evidence source predates the existing public rankings.")
    if (remote["news"]["status"], remote["news"]["truncated"]) != (candidate["news"]["status"], candidate["news"]["truncated"]):
        return True
    return (current - previous >= timedelta(hours=1) or
            remote["listings_as_of"] != candidate["listings_as_of"] or
            ranking_inputs(remote) != ranking_inputs(candidate))


def publish_rankings(repo, branch, gh, database, check_only):
    from stock_rankings import NEWS_CACHE, build_rankings, encode
    check_repository(repo, branch, gh)
    def load(path):
        endpoint = f"repos/{repo}/contents/{path}"
        file = gh_api(gh, f"{endpoint}?ref={quote(branch, safe='')}")
        if (file.get("type") != "file" or file.get("path") != path
                or not re.fullmatch(r"[a-f0-9]{40}", file.get("sha", ""))):
            raise PublishError("Expected the configured public asset at " + path)
        return file["sha"], json.loads(asset_bytes(repo, gh, file))
    sha, remote = load(RANKINGS_FILE)
    _, directory = load(DIRECTORY_FILE)
    candidate = build_rankings(database, directory, NEWS_CACHE)
    if not should_publish_rankings(remote, candidate):
        return "Rankings are current."
    if check_only:
        return "Ranking update available (checked without publishing)."
    commit = write_asset(gh, f"repos/{repo}/contents/{RANKINGS_FILE}", branch, sha, encode(candidate),
                         "Refresh stocks ranked by recent filings and news")
    return "Published stock rankings: " + commit


def publish_directory(repo, branch, gh, check_only):
    check_repository(repo, branch, gh)
    endpoint = f"repos/{repo}/contents/{DIRECTORY_FILE}"
    file = gh_api(gh, f"{endpoint}?ref={quote(branch, safe='')}")
    if file.get("type") != "file" or file.get("path") != DIRECTORY_FILE or not re.fullmatch(r"[a-f0-9]{40}", file.get("sha", "")):
        raise PublishError("Expected the existing public stock directory.")
    with tempfile.TemporaryDirectory(prefix="sec-stock-directory-") as temporary:
        output = Path(temporary) / "stocks.json"
        result = subprocess.run([sys.executable, str(SOURCE / "stock_directory.py"), "--output", str(output)],
                                capture_output=True, timeout=120)
        if result.returncode:
            raise PublishError("The stock directory source refresh failed.")
        content = output.read_bytes()
    as_of, size, mapped = directory_metadata(content)
    # GitHub's contents API returns the SHA-1 of the Git blob, including its header.
    blob_sha = hashlib.sha1(f"blob {len(content)}\0".encode("ascii") + content).hexdigest()
    if blob_sha == file["sha"]:
        return f"Stock directory is current ({size:,} listings)."
    public_date, public_size, public_mapped = directory_metadata(asset_bytes(repo, gh, file))
    if as_of < public_date:
        raise PublishError("Source listing date predates the public directory.")
    if size < public_size * 0.8 or mapped < public_mapped * 0.8:
        raise PublishError("Directory refresh lost over 20% of listings or SEC mappings.")
    if check_only:
        return f"Stock directory update available ({size:,} listings, checked without writing)."
    commit = write_asset(gh, endpoint, branch, file["sha"], content, "Update public stock directory")
    return f"Published stock directory ({size:,} listings): {commit}"


def scheduled_directory(repo, branch, gh, check_only=False, *, state_dir=RUNTIME, now=None):
    if check_only:
        return publish_directory(repo, branch, gh, True)
    now = now or datetime.now(timezone.utc)
    # Start the daily cycle at 5 a.m. Eastern, after overnight listing updates.
    cycle = (now.astimezone(ZoneInfo("America/New_York")) - timedelta(hours=5)).date()
    key = hashlib.sha256(f"{repo.casefold()}\n{branch}".encode()).hexdigest()[:16]
    state_dir.mkdir(parents=True, exist_ok=True)
    marker = state_dir / f"directory-{key}.state"
    try:
        state = marker.read_text().splitlines()
    except FileNotFoundError:
        state = []
    if state == ["done", str(cycle)]:
        return None
    if len(state) == 2 and state[0] == "attempt":
        if now < timestamp(state[1]) + timedelta(hours=1):
            return None
    def save(status, value):
        with tempfile.NamedTemporaryFile(mode="w", dir=state_dir, delete=False) as f:
            f.write(f"{status}\n{value}\n")
        Path(f.name).replace(marker)
    save("attempt", now.isoformat())
    message = publish_directory(repo, branch, gh, False)
    save("done", cycle)
    return message


def publish_backtest(repo, branch, gh, check_only):
    from backtest_report import CACHE, build_report, changed, encode
    check_repository(repo, branch, gh)
    endpoint = f"repos/{repo}/contents/{BACKTEST_FILE}"
    file = gh_api(gh, f"{endpoint}?ref={quote(branch, safe='')}")
    if file.get("type") != "file" or file.get("path") != BACKTEST_FILE:
        raise PublishError("Expected the existing public backtest report.")
    old = json.loads(asset_bytes(repo, gh, file))
    if old.get("schema_version") != 1 or old["live"]["method"]["model_version"] != "event-score-v1":
        raise PublishError("Incompatible public backtest.")
    report = build_report(repo, gh, CACHE, previous=old)
    if timestamp(report["as_of"]) < timestamp(old["as_of"]):
        raise PublishError("A newer public backtest exists.")
    if not changed(old, report):
        return "Backtest is current."
    if check_only:
        return "Backtest update available (checked without publishing)."
    sha = write_asset(gh, endpoint, branch, file["sha"], encode(report),
                      "Update top-ten backtest using public ranking releases")
    return f"Published backtest {sha}."


def run(repo, branch, gh, db, check_only):
    errors = []
    try:
        print(publish(repo, branch, gh, db.resolve(strict=True), check_only))
    except (PublishError, OSError, ValueError, subprocess.SubprocessError) as error:
        errors.append(f"Filing snapshot: {error}")
    try:
        status = scheduled_directory(repo, branch, gh, check_only)
        if status:
            print(status)
    except (PublishError, OSError, ValueError, subprocess.SubprocessError) as error:
        errors.append(f"Stock directory: {error}")
    try:
        print(publish_rankings(repo, branch, gh, db, check_only))
    except (PublishError, OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
        errors.append(f"Stock rankings: {error}")
    try:
        print(publish_backtest(repo, branch, gh, check_only))
    except (PublishError, OSError, ValueError, sqlite3.Error, subprocess.SubprocessError, RuntimeError) as error:
        errors.append(f"Backtest: {error}")
    if errors:
        raise PublishError("\n".join(errors))


def loaded():
    return subprocess.run(["launchctl", "print", TARGET], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def stop_service():
    if not loaded():
        return
    subprocess.run(["launchctl", "bootout", TARGET], check=True)
    deadline = time.monotonic() + 45
    while loaded():
        if time.monotonic() >= deadline:
            raise PublishError("Timed out waiting for publisher to stop.")
        time.sleep(0.25)


def install(repo, branch, gh, database):
    # Verify access, source schema and export before enabling unattended writes.
    publish(repo, branch, gh, database, check_only=True)
    stop_service()
    RUNTIME.mkdir(parents=True, exist_ok=True)
    logs = SUPPORT / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    for filename in ("publish_snapshot.py", "public_snapshot.py", "store.py", "stock_directory.py", "secsource.py",
                     "stock_rankings.py", "rank_rules.py", "rank_sec.py", "rank_news.py", "extractor.py",
                     "backtest_engine.py", "backtest_report.py", "backtest_prices.py"):
        destination = RUNTIME / filename
        temporary = destination.with_suffix(".tmp")
        shutil.copyfile(SOURCE / filename, temporary)
        temporary.replace(destination)
    config = {
        "Label": LABEL,
        "ProgramArguments": [
            sys.executable, "-u", str(RUNTIME / "publish_snapshot.py"), "run",
            "--repo", repo, "--branch", branch, "--gh", str(gh), "--db", str(database)
        ],
        "StartInterval": INTERVAL, "RunAtLoad": True, "WorkingDirectory": str(RUNTIME),
        "StandardOutPath": str(logs / "publisher.log"),
        "StandardErrorPath": str(logs / "publisher-error.log"),
    }
    temporary = PLIST.with_suffix(".tmp")
    temporary.write_bytes(plistlib.dumps(config))
    temporary.replace(PLIST)
    subprocess.run(["launchctl", "bootstrap", DOMAIN, str(PLIST)], check=True)
    return f"Installed {LABEL}; checks every {INTERVAL // 60} minutes."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "run", "install", "stop", "status"])
    parser.add_argument("--repo", help="Target public GitHub repository, as owner/repository")
    parser.add_argument("--branch", default="main")
    parser.add_argument("--db", type=Path, default=DATABASE)
    parser.add_argument("--gh", type=Path, default=Path(shutil.which("gh") or "/opt/homebrew/bin/gh"))
    args = parser.parse_args()
    if args.action == "stop":
        stop_service()
        PLIST.unlink(missing_ok=True)
        return
    if args.action == "status":
        print("Publisher is loaded." if loaded() else "Publisher is stopped.")
        return
    if not args.repo:
        parser.error("--repo is required for check, run and install")
    gh = args.gh.expanduser().absolute()
    if not os.access(gh, os.X_OK):
        raise PublishError("GitHub CLI executable is unavailable.")
    db = args.db.expanduser()
    if args.action == "install":
        print(install(args.repo, args.branch, gh, db.resolve(strict=True)))
    else:
        run(args.repo, args.branch, gh, db, check_only=args.action == "check")


if __name__ == "__main__":
    try:
        main()
    except (PublishError, OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from None
