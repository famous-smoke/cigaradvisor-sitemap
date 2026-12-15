#!/usr/bin/env python3
"""Rebuild cigaradvisor/sitemap.xml from the live Webflow CMS (LSD-6534).

Runs daily in GitHub Actions (.github/workflows/sitemap.yml) and can be run by hand:

    WEBFLOW_API_TOKEN=... python3 scripts/build_sitemap.py            # rebuild the file
    WEBFLOW_API_TOKEN=... python3 scripts/build_sitemap.py --check    # also HEAD new URLs

Lists only *live* (published) items from the 9 category collections and the authors
collection, so drafts and archived items never get in. <lastmod> is each article's own
`last-updated` when set, else its `published-date` (LSD-6638), the same date the byline shows.
Not Webflow's lastPublished: a bulk publish on 2026-11-24 set lastPublished on every item,
which would tell search engines everything changed that day.

It writes the file and stops. The workflow commits only when the file changed. Standard
library only. The token needs CMS read access and nothing else.

Exit codes: 0 ok; 1 a new URL is not 200 (--check), or the URL count fell by more than
MAX_DROP against the current file; 2 an API or configuration error.
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from xml.sax.saxutils import escape

API = os.environ.get("WEBFLOW_API_BASE", "https://api.webflow.com/v2")
HOST = "https://www.famous-smoke.com"
MOUNT = "/cigaradvisor"
# New URLs are checked on the origin domain that Fastly pulls /cigaradvisor from (LSD-5670,
# LSD-6548), so a URL is only listed once the published site www serves has it. Not on
# cigar-advisor.webflow.io, which is the editors' staging preview and can differ from it.
CHECK_BASE = os.environ.get("CHECK_BASE", "https://cigaradvisor-origin.famous-smoke.com")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "cigaradvisor", "sitemap.xml")
MAX_DROP = 0.05   # refuse to shrink the sitemap by more than 5% in one run

# URL segment -> Webflow collection ID. The collection is the category. Same IDs as
# cms_import.py in cigaradvisor-webflow-migration.
CATEGORY_COLLECTIONS = {
    "buying-guides":        "6acf822bbee9b01f50342fce",
    "cigars-101":           "6acf822afc03a84f67512d10",
    "cigar-lifestyle":      "6acf822b8af326713b7d2a85",
    "cigar-humidification": "6acf822c94e1b15ef934f701",
    "cigar-makers":         "6acf822d6db5f1a445c6d7c2",
    "cuban-cigar-guides":   "6acf822d94e1b15ef934f78d",
    "cigar-reviews":        "6ad908d3503bfee4bd60d851",
    "industry-news":        "6ad908d410ea100993f9f227",
    "cocktail":             "6ad908d5a856a007ce9d383c",
}
AUTHORS_COLLECTION = "6aabe7f7d54acd2d180df329"

# Pages that are not CMS items: Home, the author index, the 9 category pages and the 5
# rebuilt AEM site pages. Add a page here when one is added in the Designer.
SITE_PAGES = ("about-us", "cigar-contest", "official-contest-rules", "videos", "cigar-guides")
STATIC_PAGES = ([MOUNT, f"{MOUNT}/author"] + [f"{MOUNT}/{c}" for c in CATEGORY_COLLECTIONS]
                + [f"{MOUNT}/{p}" for p in SITE_PAGES])


class ApiError(Exception):
    pass


def api_get(path, token):
    """GET a Webflow API path, retrying on 429 (honouring Retry-After) and 5xx."""
    for attempt in range(6):
        req = urllib.request.Request(API + path, headers={
            "Authorization": f"Bearer {token}", "accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                wait = int(e.headers.get("Retry-After") or 0) or 5 * (attempt + 1)
                print(f"  {e.code} on {path}, retrying in {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            raise ApiError(f"{e.code} on GET {path}: {e.read()[:300].decode('utf-8', 'replace')}")
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"  {e} on {path}, retrying", file=sys.stderr)
            time.sleep(5 * (attempt + 1))
    raise ApiError(f"gave up on GET {path}")


def live_items(collection, token):
    """Every live item in a collection, following offset pagination."""
    items, offset = [], 0
    while True:
        page = api_get(f"/collections/{collection}/items/live?limit=100&offset={offset}", token)
        batch = page.get("items") or []
        items += batch
        total = (page.get("pagination") or {}).get("total", 0)
        offset += len(batch)
        if not batch or offset >= total:
            return items


def collect(token):
    """[(path, lastmod or None)]: static pages, then authors, then articles, each sorted."""
    rows = [(p, None) for p in STATIC_PAGES]
    authors = live_items(AUTHORS_COLLECTION, token)
    if not authors:
        raise ApiError("the authors collection returned no live items")
    rows += [(f"{MOUNT}/author/{s}", None)
             for s in sorted(i["fieldData"]["slug"] for i in authors)]
    for category, collection in CATEGORY_COLLECTIONS.items():
        items = live_items(collection, token)
        if not items:
            raise ApiError(f"{category} returned no live items")
        for i in sorted(items, key=lambda i: i["fieldData"]["slug"]):
            fd = i["fieldData"]
            lastmod = (fd.get("last-updated") or fd.get("published-date") or "")[:10] or None
            rows.append((f"{MOUNT}/{category}/{fd['slug']}", lastmod))
    seen, out = set(), []
    for path, lastmod in rows:
        if path not in seen:
            seen.add(path)
            out.append((path, lastmod))
    return out


def render(rows):
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, lastmod in rows:
        lines.append("  <url><loc>%s</loc>%s</url>" % (
            escape(HOST + path), f"<lastmod>{lastmod}</lastmod>" if lastmod else ""))
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def current_paths():
    """Paths in the sitemap as it is now, so only new ones are checked."""
    try:
        with open(OUT) as f:
            text = f.read()
    except FileNotFoundError:
        return set()
    return {loc[len(HOST):] for loc in re.findall(r"<loc>([^<]+)</loc>", text)
            if loc.startswith(HOST)}


def status(path):
    url = CHECK_BASE + (path[len(MOUNT):] or "/")
    for i in range(4):
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "sitemap-check"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return path, r.status
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                return path, e.code
        except Exception:                                          # noqa: BLE001
            pass
        time.sleep(3 * (i + 1))
    return path, 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true",
                    help=f"HEAD every URL not already in the sitemap on {CHECK_BASE}")
    args = ap.parse_args()

    token = os.environ.get("WEBFLOW_API_TOKEN")
    if not token:
        sys.exit("WEBFLOW_API_TOKEN is not set")   # exit code 1 from sys.exit(str)

    before = current_paths()
    try:
        rows = collect(token)
    except ApiError as e:
        print(f"Webflow API: {e}", file=sys.stderr)
        sys.exit(2)

    paths = [p for p, _ in rows]
    new = [p for p in paths if p not in before]
    gone = sorted(before - set(paths))
    print(f"{len(rows)} URLs ({len(rows) - len(STATIC_PAGES)} CMS items); "
          f"{len(new)} new, {len(gone)} removed since the current file")
    for p in new[:50]:
        print(f"  + {p}")
    for p in gone[:50]:
        print(f"  - {p}")

    if before and len(rows) < len(before) * (1 - MAX_DROP):
        print(f"refusing to write: {len(rows)} URLs is more than {MAX_DROP:.0%} below the "
              f"current {len(before)}. Check the Webflow collections, or edit the file by hand "
              f"if the drop is intended.", file=sys.stderr)
        sys.exit(1)
    if len(rows) > 50000:
        print("over the 50,000-URL sitemap limit: split it", file=sys.stderr)
        sys.exit(1)

    if args.check and new:
        with cf.ThreadPoolExecutor(3) as ex:
            bad = [(p, c) for p, c in ex.map(status, new) if c != 200]
        if bad:
            for p, c in bad:
                print(f"  {c} {p}", file=sys.stderr)
            print(f"not writing: {len(bad)} of {len(new)} new URLs are not 200 on {CHECK_BASE}",
                  file=sys.stderr)
            sys.exit(1)
        print(f"check: all {len(new)} new URLs return 200 on {CHECK_BASE}")

    with open(OUT, "w") as f:
        f.write(render(rows))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
