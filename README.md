# BKC Corpus Search

A static, client-side search interface over the **actual archival items** in the
[BKC Archive Wiki](https://github.com/szgrune/bkc-archive-wiki) — BKC Community
Posts (curated via Harvard TagTeam), Berkman Buzz newsletters, YouTube videos
(+ full transcripts), and BKC publications. It indexes the raw archive data itself, not the wiki's
LLM-written synthesis prose (`topics/`, `people/`, `orgs/`, `events/`) — though
it does reuse the *structure* of those pages (see below).

This is step one of a three-mode search tool. Only **Traditional Search** is
built so far; the mode toggle at the top of the page has two more slots —
**Berkie Historian** (an LLM-backed Q&A mode against the
[`llm_engine`](https://github.com/berkmancenter/llm_engine) RAG framework) and
**Socratic Council** (a panel of differently-persona'd agents exploring the
archive) — both currently disabled placeholders.

## How search works

- **[Pagefind](https://pagefind.app)** does the indexing and querying — a
  static-site search library that builds a chunked index at build time and
  runs entirely in the browser (WASM), no server or database required. It's
  also why faceted filtering works well here: Pagefind natively tracks
  `data-pagefind-filter` values and returns live counts per facet.
- `scripts/build_index.py` generates one small HTML page per archive item
  under `dist/items/`, each carrying:
  - the item's title, byline, a link to the original source, and its full
    text (description/content for most items, description **+ full
    transcript** for YouTube videos) — this is what gets keyword-indexed.
  - facet metadata: `type` (tagteam/buzz/youtube/publication), `year`,
    `domain`, and the archive's own feed-section `tag` (note: these tags —
    `community`, `orbit`, `buzz`, etc. — are newsletter/workflow labels, not
    topics; see the wiki's `AGENTS.md` §1).
  - **`topic` / `person` / `event` / `org` facets**, recovered by parsing the
    wiki's `topics/*.md`, `people/*.md`, `events/*.md`, `orgs/*.md` pages for
    their `[[stub|Title]]` links back to item stubs. We only follow the
    *link graph* those pages define (i.e., "this item is filed under AI
    Governance & Regulation") — none of their prose is indexed or copied.
    Coverage is partial: only ~500 of 7,884 items are currently cross-filed
    this way (the wiki's synthesis layer is a curated sample, not
    exhaustive), so most items just won't carry these facets yet.
- Pagefind then crawls `dist/` and produces `dist/pagefind/`, the actual
  search index + runtime, which `assets/app.js` loads and queries client-side.

## Data freshness

`scripts/build_index.py` clones/refreshes a mirror of
`szgrune/bkc-archive-wiki` (public repo, no credentials needed) into
`.cache/wiki-repo` and reads `raw/archive.json`,
`collection/txt/youtube/*.txt`, and the entity pages straight from it. The
GitHub Actions workflow (`.github/workflows/deploy.yml`) runs this daily at
08:30 UTC — after that repo's own fetch automation (YouTube ~06:17, TagTeam
~06:47, publications ~07:05 UTC) — plus on every push and via manual dispatch,
so the deployed site tracks the archive with about a day's lag, no manual
step required.

## Local development

```bash
npm install                              # installs the pagefind CLI
npm run build                            # build:data + build:index → dist/
npx http-server dist -p 8080             # or any static file server
```

To skip re-cloning the wiki repo on every run, point at an existing local
checkout instead:

```bash
WIKI_REPO_PATH=../bkc-archive-wiki npm run build:data
npm run build:index
```

## Deploying

1. Create the GitHub repo, push this code.
2. In the repo's Settings → Pages, set Source to **GitHub Actions**.
3. Push to `main` (or run the workflow manually) — it builds and deploys.

## Layout

```
index.html            search page shell (search box, facets, results, mode toggle)
assets/
  app.js               Pagefind-driven search + facets logic
  style.css
scripts/
  build_index.py       generates dist/items/*.html from the wiki repo
.github/workflows/
  deploy.yml           daily rebuild + GitHub Pages deploy
```
