#!/usr/bin/env python3
"""Build the static site (dist/) that Pagefind indexes.

Reads straight from the BKC archive wiki repo (szgrune/bkc-archive-wiki):
  - raw/archive.json                    the actual archival items (source of truth)
  - collection/txt/youtube/yt_*.txt     full YouTube transcripts
  - topics/*.md, people/*.md,
    orgs/*.md, events/*.md              the wiki's curated entity pages

The entity pages are prose written by an LLM on top of the archive — we do
NOT index or copy that prose. We only follow their `[[stub|Title]]` links
back to the item stubs they cite, to recover which topics/people/events/orgs
each archive item is filed under, and expose *that* structure as facets.

Generates one small HTML page per archive item under dist/items/, carrying
Pagefind filter/meta attributes. Pagefind itself (run separately, see
README) then crawls dist/ to produce the search index.

By default this clones/refreshes a local mirror of the wiki repo under
.cache/wiki-repo. Set WIKI_REPO_PATH to point at an existing local checkout
instead (e.g. a sibling clone) to skip that entirely.
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
WIKI_REPO_URL = "https://github.com/szgrune/bkc-archive-wiki.git"
WIKI_CACHE_DIR = ROOT / ".cache" / "wiki-repo"
WIKI_REPO_PATH = os.environ.get("WIKI_REPO_PATH")

ENTITY_DIRS = {
    "topic": "topics",
    "person": "people",
    "org": "orgs",
    "event": "events",
}

TAG_STRIP_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"[ \t]+")
BLANK_LINES_RE = re.compile(r"\n{3,}")
FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---", re.S)
TITLE_RE = re.compile(r'^title:\s*(.+)$', re.M)
WIKILINK_RE = re.compile(r"\[\[([^|\]]+)(?:\|[^\]]*)?\]\]")


def html_to_text(raw):
    if not raw:
        return ""
    text = TAG_STRIP_RE.sub(" ", raw)
    text = html.unescape(text)
    text = WS_RE.sub(" ", text)
    text = BLANK_LINES_RE.sub("\n\n", text)
    return text.strip()


def get_wiki_root():
    if WIKI_REPO_PATH:
        print(f"[build] using local wiki checkout at {WIKI_REPO_PATH}")
        return Path(WIKI_REPO_PATH)

    if WIKI_CACHE_DIR.exists():
        print(f"[build] refreshing cached wiki clone at {WIKI_CACHE_DIR}")
        subprocess.run(["git", "-C", str(WIKI_CACHE_DIR), "fetch", "--depth", "1", "origin", "main"], check=True)
        subprocess.run(["git", "-C", str(WIKI_CACHE_DIR), "reset", "--hard", "origin/main"], check=True)
    else:
        print(f"[build] cloning {WIKI_REPO_URL} to {WIKI_CACHE_DIR}")
        WIKI_CACHE_DIR.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--depth", "1", WIKI_REPO_URL, str(WIKI_CACHE_DIR)], check=True)
    return WIKI_CACHE_DIR


def item_kind(item_id):
    s = str(item_id)
    if s.startswith("yt_"):
        return "youtube"
    if s.startswith("buzz_"):
        return "buzz"
    if s.startswith("pub_"):
        return "publication"
    return "tagteam"


def domain_of(url):
    if not url:
        return ""
    netloc = urlparse(url).netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return netloc


def year_of(date_published):
    if date_published and len(date_published) >= 4 and date_published[:4].isdigit():
        return date_published[:4]
    return "unknown"


def build_stub_to_id(wiki_root, items):
    """Map item-stub basenames (as used in [[wikilinks]]) back to item ids.

    Stub filenames are `<id>-<slug>.md` (see the wiki's build.mjs). Scoping
    the match to the item's own year keeps this fast and unambiguous even
    though some ids (e.g. `pub_2019-...`) themselves contain hyphens.
    """
    ids_by_year = defaultdict(list)
    for item in items:
        ids_by_year[year_of(item.get("date_published") or "")].append(str(item["id"]))

    stub_to_id = {}
    items_dir = wiki_root / "items"
    if not items_dir.is_dir():
        return stub_to_id

    for year_dir in items_dir.iterdir():
        if not year_dir.is_dir():
            continue
        candidate_ids = ids_by_year.get(year_dir.name, [])
        for md_file in year_dir.glob("*.md"):
            stub = md_file.stem
            for item_id in candidate_ids:
                if stub.startswith(item_id + "-"):
                    stub_to_id[stub] = item_id
                    break
    return stub_to_id


def extract_title(text, fallback):
    m = FRONTMATTER_RE.search(text)
    if not m:
        return fallback
    tm = TITLE_RE.search(m.group(1))
    if not tm:
        return fallback
    val = tm.group(1).strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
        val = val[1:-1]
    return val or fallback


def build_entity_refs(wiki_root, stub_to_id):
    """item_id -> {"topic": {names}, "person": {names}, "org": {...}, "event": {...}}"""
    refs = defaultdict(lambda: defaultdict(set))
    for kind, dirname in ENTITY_DIRS.items():
        entity_dir = wiki_root / dirname
        if not entity_dir.is_dir():
            continue
        for f in entity_dir.glob("*.md"):
            text = f.read_text(encoding="utf-8", errors="replace")
            title = extract_title(text, f.stem.replace("-", " ").title())
            for m in WIKILINK_RE.finditer(text):
                target = m.group(1).strip()
                item_id = stub_to_id.get(target)
                if item_id:
                    refs[item_id][kind].add(title)
    return refs


def meta_attr(key, value):
    safe = html.escape(str(value), quote=True)
    return f'<meta data-pagefind-meta="{key}[content]" content="{safe}">'


def filter_attr(key, value):
    safe = html.escape(str(value), quote=True)
    return f'<span data-pagefind-filter="{key}[content]" content="{safe}" hidden></span>'


def render_item_page(item, transcripts_dir, entity_refs):
    item_id = str(item["id"])
    kind = item_kind(item_id)
    title = item.get("title") or "(untitled)"
    url = item.get("url") or ""
    date_published = item.get("date_published") or ""
    year = year_of(date_published)
    domain = domain_of(url)
    authors = item.get("authors") or ""
    tags = item.get("tags") or []
    refs = entity_refs.get(item_id, {})

    if kind == "youtube":
        body = html_to_text(item.get("description") or "")
        transcript_info = item.get("transcript") or {}
        if transcript_info.get("available") and transcript_info.get("path"):
            transcript_file = transcripts_dir / Path(transcript_info["path"]).name
            if transcript_file.exists():
                body = f"{body}\n\nTranscript:\n{transcript_file.read_text(encoding='utf-8', errors='replace')}"
    else:
        body = html_to_text(item.get("content") or item.get("description") or "")

    metas = [
        meta_attr("title", title),
        meta_attr("url", url),
        meta_attr("date", date_published),
        meta_attr("source", kind),
        meta_attr("domain", domain),
        meta_attr("id", item_id),
        meta_attr("authors", authors),
    ]
    filters = [
        filter_attr("type", kind),
        filter_attr("year", year),
    ]
    if domain:
        filters.append(filter_attr("domain", domain))
    for t in tags:
        filters.append(filter_attr("tag", t))
    for kind_key in ("topic", "person", "event", "org"):
        for name in sorted(refs.get(kind_key, ())):
            filters.append(filter_attr(kind_key, name))

    filed_under = ""
    if refs:
        parts = []
        labels = {"topic": "Topics", "person": "People", "event": "Events", "org": "Organizations"}
        for kind_key in ("topic", "person", "event", "org"):
            names = sorted(refs.get(kind_key, ()))
            if names:
                parts.append(f"{labels[kind_key]}: " + ", ".join(names))
        if parts:
            filed_under = f'<p class="item-filed-under">Filed under &mdash; {html.escape(" · ".join(parts))}</p>'

    esc_title = html.escape(title)
    esc_authors = html.escape(authors)
    esc_domain = html.escape(domain)
    esc_body = html.escape(body)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{esc_title}</title>
{"".join(metas)}
</head>
<body>
<main data-pagefind-body>
{"".join(filters)}
<h1>{esc_title}</h1>
<p class="item-byline">{esc_authors} &middot; {html.escape(date_published)} &middot; {esc_domain}</p>
<p><a href="{html.escape(url, quote=True)}">View original source &#8599;</a></p>
{filed_under}
<pre class="item-body">{esc_body}</pre>
</main>
</body>
</html>
"""


def main():
    wiki_root = get_wiki_root()

    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    (DIST / "items").mkdir()

    for name in ("index.html", "assets"):
        src = ROOT / name
        dst = DIST / name
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)

    archive = json.loads((wiki_root / "raw" / "archive.json").read_text())
    items = archive["items"]
    print(f"[build] {len(items)} items in archive.json")

    stub_to_id = build_stub_to_id(wiki_root, items)
    print(f"[build] resolved {len(stub_to_id)} item stubs")

    entity_refs = build_entity_refs(wiki_root, stub_to_id)
    print(f"[build] {len(entity_refs)} items cross-referenced by topic/person/event/org pages")

    transcripts_dir = wiki_root / "collection" / "txt" / "youtube"

    written = 0
    for item in items:
        page = render_item_page(item, transcripts_dir, entity_refs)
        out_path = DIST / "items" / f"{item['id']}.html"
        out_path.write_text(page, encoding="utf-8")
        written += 1

    print(f"[build] wrote {written} item pages to {DIST / 'items'}")


if __name__ == "__main__":
    sys.exit(main())
