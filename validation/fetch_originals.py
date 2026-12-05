"""Restore the public SEC originals from each frozen validation manifest."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from secsource import SecClient

CORPORA = ("development", "extended_a", "extended_b", "stream_controls")


def restore(folder, client, verify_only=False):
    entries = json.loads((folder / "sources.json").read_bytes())
    for item in entries.values():
        relative = Path(item["file"])
        if relative.is_absolute() or relative.parent != Path("raw"):
            raise ValueError(f"Unexpected manifest path: {relative}")
        url = item["sec_url"]
        u = urlparse(url)
        if u.scheme != "https" or u.netloc != "www.sec.gov" or not u.path.startswith("/Archives/edgar/data/"):
            raise ValueError("Unexpected SEC archive link")
        dest = folder / relative
        if dest.exists():
            if sha256(dest.read_bytes()).hexdigest() != item["sha256"]:
                raise ValueError(f"Local original differs from frozen manifest: {dest.name}")
            continue
        if verify_only:
            raise FileNotFoundError(dest)
        body = client.get(url)
        if sha256(body).hexdigest() != item["sha256"]:
            raise ValueError(f"SEC original differs from frozen manifest: {url}")
        dest.parent.mkdir(exist_ok=True)
        with NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
            tmp.write(body)
        Path(tmp.name).replace(dest)
    return len(entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", choices=CORPORA)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    client = None if args.verify_only else SecClient()
    for name in (args.corpus,) if args.corpus else CORPORA:
        folder = HERE if name == "development" else HERE / name
        count = restore(folder, client, args.verify_only)
        print(f"{name}: verified {count} original filings")


if __name__ == "__main__":
    main()
