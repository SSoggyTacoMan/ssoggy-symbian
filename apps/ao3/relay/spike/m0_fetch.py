"""M0 spike: can a plain HTTP client read AO3 work + tag pages?

Fetches one tag listing and the first work in it, with an honest User-Agent and a
fixed delay between requests, and saves the raw HTML as test fixtures.
Only uses paths that robots.txt does not disallow. Stdlib only.

Usage: python m0_fetch.py [tag]   (default tag: "Original Work")
"""
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://archiveofourown.org"
UA = "Symao3-relay-spike/0.1 (personal use, single user; ao3@ssoggy.com)"
DELAY = 5.0  # seconds between requests
OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def fetch(path, label):
    url = BASE + path
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    print(f"GET {url}")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            print(f"  -> {r.status} {r.headers.get('Content-Type')} {len(body)} bytes")
            for h in ("Server", "CF-RAY", "Retry-After", "Set-Cookie", "Cache-Control"):
                if r.headers.get(h):
                    print(f"  {h}: {r.headers.get(h)[:120]}")
    except urllib.error.HTTPError as e:
        body = e.read()
        print(f"  -> HTTP {e.code}; Retry-After={e.headers.get('Retry-After')}; {len(body)} bytes")
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / f"{label}.error.html").write_bytes(body)
        return None
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{label}.html").write_bytes(body)
    return body.decode("utf-8", "replace")


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else "Original Work"
    tag_path = "/tags/" + urllib.parse.quote(tag, safe="") + "/works"
    html = fetch(tag_path, "tag_works")
    if html is None:
        return 1
    ids = re.findall(r'href="/works/(\d+)"', html)
    print(f"work links on tag page: {len(ids)}; first: {ids[:3]}")
    if not ids:
        print("no work links found: challenge page or selector drift")
        return 2
    time.sleep(DELAY)
    html = fetch(f"/works/{ids[0]}?view_full_work=true&view_adult=true", "work")
    if html is None:
        return 1
    print("has userstuff:", 'class="userstuff' in html)
    print("adult gate shown:", "This work could have adult content" in html)
    print("has chapters div:", 'id="chapters"' in html)
    return 0


if __name__ == "__main__":
    sys.exit(main())
