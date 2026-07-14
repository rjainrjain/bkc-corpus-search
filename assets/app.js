// Traditional search: Pagefind-powered keyword search + faceted filters.
// The Berkie Historian / Socratic Council modes are placeholders for now
// (see index.html's mode-toggle) — this file only drives #traditional-panel.

const SOURCE_LABELS = {
  tagteam: "BKC Community Posts",
  buzz: "Berkman Buzz",
  youtube: "YouTube video",
  publication: "Publication",
};

const FACET_LABELS = {
  type: "Source",
  year: "Year",
  topic: "Topic",
  person: "Person",
  event: "Event",
  org: "Organization",
  domain: "Domain",
  tag: "Feed section",
};

// "topic"/"person"/"event"/"org" come from the wiki's own curated pages
// (topics/, people/, events/, orgs/) via their [[stub]] links to items —
// the hierarchy, not the prose. "tag" is the archive's raw feed-section
// tags (community/orbit/buzz/...), which are NOT topical (see AGENTS.md).
const FACET_ORDER = ["type", "year", "topic", "person", "event", "org", "domain", "tag"];
const FACET_INITIAL_VISIBLE = 10;

const state = {
  filters: Object.fromEntries(FACET_ORDER.map((k) => [k, new Set()])),
  facetExpanded: new Set(),
};

let pagefind = null;
let searchToken = 0;

const els = {
  form: document.getElementById("search-form"),
  input: document.getElementById("search-input"),
  facets: document.getElementById("facets"),
  summary: document.getElementById("results-summary"),
  results: document.getElementById("results"),
};

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function activeFilterPayload() {
  const payload = {};
  for (const key of FACET_ORDER) {
    if (state.filters[key].size > 0) {
      payload[key] = [...state.filters[key]];
    }
  }
  return payload;
}

async function init() {
  pagefind = await import(new URL("../pagefind/pagefind.js", import.meta.url));
  await pagefind.init();

  await renderFacets();
  wireEvents();
  els.summary.textContent = "Enter a search term or choose a filter to browse the archive.";
}

function wireEvents() {
  els.form.addEventListener("submit", (e) => {
    e.preventDefault();
    runSearch();
  });

  let debounceTimer = null;
  els.input.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(runSearch, 250);
  });
}

async function renderFacets() {
  const filters = await pagefind.filters();
  els.facets.innerHTML = "";

  for (const key of FACET_ORDER) {
    const values = filters[key];
    if (!values || Object.keys(values).length === 0) continue;

    let entries = Object.entries(values);
    if (key === "year") {
      entries.sort((a, b) => b[0].localeCompare(a[0]));
    } else {
      entries.sort((a, b) => b[1] - a[1]);
    }

    const group = document.createElement("div");
    group.className = "facet-group";

    const heading = document.createElement("h3");
    heading.textContent = FACET_LABELS[key] || key;
    group.appendChild(heading);

    const expanded = state.facetExpanded.has(key);
    const visible = expanded ? entries : entries.slice(0, FACET_INITIAL_VISIBLE);

    const optionsBox = document.createElement("div");
    optionsBox.className = "facet-options";
    if (expanded) optionsBox.classList.add("is-scrollable");
    for (const [value, count] of visible) {
      optionsBox.appendChild(renderFacetOption(key, value, count));
    }
    group.appendChild(optionsBox);

    if (entries.length > FACET_INITIAL_VISIBLE) {
      const toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "facet-more";
      toggle.textContent = expanded ? "Show fewer" : `Show ${entries.length - FACET_INITIAL_VISIBLE} more`;
      toggle.addEventListener("click", () => {
        if (expanded) state.facetExpanded.delete(key);
        else state.facetExpanded.add(key);
        renderFacets();
      });
      group.appendChild(toggle);
    }

    els.facets.appendChild(group);
  }
}

function renderFacetOption(key, value, count) {
  const row = document.createElement("div");
  row.className = "facet-option";

  const id = `facet-${key}-${value}`.replace(/[^a-zA-Z0-9_-]/g, "_");
  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.id = id;
  checkbox.checked = state.filters[key].has(value);
  checkbox.addEventListener("change", () => {
    if (checkbox.checked) state.filters[key].add(value);
    else state.filters[key].delete(value);
    runSearch();
  });

  const label = document.createElement("label");
  label.htmlFor = id;
  label.textContent = key === "type" ? (SOURCE_LABELS[value] || value) : value;
  label.title = label.textContent;

  const count_el = document.createElement("span");
  count_el.className = "count";
  count_el.textContent = count;

  row.append(checkbox, label, count_el);
  return row;
}

async function runSearch() {
  const term = els.input.value.trim();
  const filters = activeFilterPayload();
  const hasFilters = Object.keys(filters).length > 0;

  if (!term && !hasFilters) {
    els.results.innerHTML = "";
    els.summary.textContent = "Enter a search term or choose a filter to browse the archive.";
    return;
  }

  const token = ++searchToken;
  els.summary.textContent = "Searching…";

  const search = await pagefind.search(term || null, { filters });
  if (token !== searchToken) return; // a newer search superseded this one

  const results = await Promise.all(search.results.slice(0, 40).map((r) => r.data()));
  if (token !== searchToken) return;

  renderResults(results, search.results.length);
}

function renderResults(results, totalCount) {
  els.summary.textContent = results.length === 0
    ? "No results found."
    : `${totalCount} result${totalCount === 1 ? "" : "s"}${totalCount > results.length ? ` (showing first ${results.length})` : ""}`;

  els.results.innerHTML = "";
  for (const r of results) {
    els.results.appendChild(renderResultCard(r));
  }
}

function renderResultCard(r) {
  const li = document.createElement("li");
  li.className = "result-card";

  const meta = r.meta || {};
  const sourceType = (r.filters && r.filters.type && r.filters.type[0]) || "";
  const title = meta.title || "(untitled)";
  const date = (meta.date || "").slice(0, 10);
  const domain = meta.domain || "";

  li.innerHTML = `
    <h3 class="result-title"><a href="${escapeHtml(r.url)}">${escapeHtml(title)}</a></h3>
    <div class="result-meta">
      ${sourceType ? `<span class="source-badge">${escapeHtml(SOURCE_LABELS[sourceType] || sourceType)}</span>` : ""}
      ${date ? `<span>${escapeHtml(date)}</span>` : ""}
      ${domain ? `<span>${escapeHtml(domain)}</span>` : ""}
    </div>
    <div class="result-excerpt">${r.excerpt}</div>
  `;
  return li;
}

init();
