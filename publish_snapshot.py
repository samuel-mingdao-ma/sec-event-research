"""Publish the collector's public v1 snapshot to a GitHub Pages repository."""
import argparse
import base64
from datetime import datetime
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

SOURCE = Path(__file__).resolve().parent
SUPPORT = Path.home() / "Library/Application Support/SECEventResearch"
RUNTIME = SUPPORT / "publisher"
DATABASE = SUPPORT / "data/filings.sqlite3"
PUBLIC_FILE = "docs/data/v1/snapshot.json"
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


def publish(repo, branch, gh, database, check_only):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise PublishError("Expected GitHub owner/repository.")
    info = gh_api(gh, f"repos/{repo}", jq="{full_name,default_branch,private,archived}")
    if info["full_name"].casefold() != repo.casefold() or info["default_branch"] != branch or info["private"] or info["archived"]:
        raise PublishError("Expected the configured active public repository and default branch.")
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
    actor = gh_api(gh, "user", jq="{login,id}")
    identity = {"name": actor["login"], "email": f"{actor['id']}+{actor['login']}@users.noreply.github.com"}
    result = gh_api(gh, endpoint, {
        "message": "Update public SEC filing snapshot",
        "branch": branch,
        "sha": file["sha"],
        "content": base64.b64encode(content).decode("ascii"),
        "author": identity,
        "committer": identity,
    })
    return "Published snapshot: " + result["commit"]["sha"][:12]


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
    for filename in ("publish_snapshot.py", "public_snapshot.py", "store.py"):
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
    db = args.db.expanduser().resolve(strict=True)
    if args.action == "install":
        print(install(args.repo, args.branch, gh, db))
    else:
        print(publish(args.repo, args.branch, gh, db, check_only=args.action == "check"))


if __name__ == "__main__":
    try:
        main()
    except (PublishError, OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error)) from None
