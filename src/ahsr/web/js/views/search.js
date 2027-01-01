import { api } from "../api.js";
import { fmtMs, h, icon, mount, plural, debounce } from "../dom.js";
import { buildHash, navigate } from "../router.js";
import { prefs, remember } from "../state.js";
import { queryTerms } from "../terms.js";
import { createBalance } from "../ui/balance.js";
import { announce, guide, problem, skeleton, toast } from "../ui/feedback.js";
import { reveal } from "../ui/motion.js";
import { slidingPill } from "../ui/glass.js";
import { passageRow } from "../ui/passage.js";

const KIND = { identifier: ["Exact", "e"], concept: ["Plain language", "m"], multi: ["Two questions in one", "both"] };
export function SearchView(ctx) {
  let runId = 0, abort = null, routeSeq = 0, suggestionsCache = null;

  const input = h("textarea", { class: "q-input", rows: 1, placeholder: "Search by meaning or exact text", "aria-label": "Search", spellcheck: "false", autocomplete: "off", autocapitalize: "off" });
  const goBtn = h("button", { type: "submit", class: "btn primary go" }, icon("search", 16), "Search");
  const balance = createBalance();
  const intro = h("div", { class: "intro" }, h("h1", {}, "Search"),
    h("p", {}, "See the passages themselves. Two engines work side by side: one matches meaning, the other exact text."));
  const stage = h("div", { class: "stage" });

  const form = h("form", { class: "finder", role: "search", onsubmit: (e) => { e.preventDefault(); submit(); } },
    h("div", { class: "finder-box" }, h("div", { class: "finder-top" }, input), h("div", { class: "finder-bar" }, h("span", { class: "kbd-hint" }, h("kbd", {}, "Enter"), " to run, ", h("kbd", {}, "Shift"), "+", h("kbd", {}, "Enter"), " for a new line"), goBtn)),
    balance.el);
  const el = h("section", { class: "view view-search" }, intro, form, stage);

  // ---- finder behaviour ----------------------------------------------------------------------
  const autosize = () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 168)}px`; };
  const liveRoute = debounce(async () => {
    const q = input.value.trim(), seq = ++routeSeq;
    if (q.length < 2) return balance.idle();
    try { const r = await api.route(q); if (seq === routeSeq) balance.set(r); } catch { /* the readout is a nicety; never nag */ }
  }, 160);
  input.addEventListener("input", () => { autosize(); liveRoute(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); }
    else if (e.key === "Escape") input.blur();
  });

  function submit(q = input.value.trim()) {
    if (!q) { input.focus(); return; }
    if (q.length > ctx.health().max_query_chars) { toast(`That’s longer than the ${ctx.health().max_query_chars}-character limit.`, { kind: "error" }); return; }
    navigate(buildHash("search", { params: { q, view: stage.dataset.view === "compare" ? "compare" : "" } }));
  }

  // ---- route entry ---------------------------------------------------------------------------
  function show(params) {
    const q = (params.q || "").trim();
    input.value = q; autosize(); liveRoute.cancel();
    el.dataset.hasQuery = q ? "true" : "false";
    stage.dataset.view = params.view === "compare" ? "compare" : "fused";
    api.warmUp().catch(() => {});
    if (!q) { cancel(); balance.idle(); home(); input.focus(); document.title = `Search · ${ctx.health().app_name || "Retrievix"}`; return; }
    document.title = `${q} · ${ctx.health().app_name || "Retrievix"}`;
    runSearch(q);
    api.route(q).then((r) => { if (input.value.trim() === q) balance.set(r); }).catch(() => {});
  }
  function cancel() { abort?.abort(); abort = null; runId++; }

  // ---- home ----------------------------------------------------------------------------------
  function suggestionList(items) {
    return h("ul", { class: "suggest-list" }, items.map((s) => {
      const [label, tone] = KIND[s.kind] || ["Try", "m"];
      return h("li", {}, h("button", { type: "button", class: "suggest", onclick: () => submit(s.query) },
        h("span", { class: `tag ${tone}` }, label), h("span", { class: "suggest-q" }, s.query)));
    }));
  }

  function home() {
    const health = ctx.health();
    const blocks = [];
    if (health.chunks === 0) {
      blocks.push(guide({ title: "There’s nothing to search yet", body: "Add a document and it can be found within seconds.",
        actions: [h("a", { class: "btn primary", href: "#/library" }, "Add documents")] }));
    } else {
      const recent = h("div", { class: "home-block" }), paintRecent = () => mount(recent, prefs.searches.length ? [h("div", { class: "block-head" }, h("h2", { class: "block-title" }, "Recent searches"), h("button", { type: "button", class: "link-btn", onclick: () => { prefs.searches = []; paintRecent(); } }, "Clear")),
        h("div", { class: "try left" }, prefs.searches.map((q) => h("button", { type: "button", class: "next-chip", onclick: () => submit(q) }, q)))] : null);
      paintRecent(); if (prefs.searches.length) blocks.push(recent);
      const slot = h("div", { class: "home-block" });
      const paint = (items) => { mount(slot, items.length ? [h("h2", { class: "block-title" }, "Try one of these"), suggestionList(items)] : null); };
      if (suggestionsCache) paint(suggestionsCache);
      api.suggestions().then((r) => { suggestionsCache = r.suggestions; paint(suggestionsCache); }).catch(() => {});
      blocks.push(slot);
    }
    mount(stage, reveal(h("div", { class: "home" }, blocks)));
  }

  // ---- search --------------------------------------------------------------------------------
  async function runSearch(q) {
    cancel();
    const id = runId, ctl = (abort = new AbortController()), compare = stage.dataset.view === "compare", terms = queryTerms(q);
    mount(stage, h("div", { class: "results" }, skeleton(5)));
    try {
      const [fused, dense, sparse] = await Promise.all([
        api.search(q, "hybrid", compare ? 5 : 6, { signal: ctl.signal }),
        compare ? api.search(q, "dense", 5, { signal: ctl.signal }) : null,
        compare ? api.search(q, "sparse", 5, { signal: ctl.signal }) : null]);
      if (id !== runId) return;
      balance.set(fused.route); prefs.searches = remember(prefs.searches, q);
      mount(stage, h("div", { class: "results" }, resultsHead(q, fused, compare), fused.hits.length === 0
        ? guide({ title: "No passages matched", body: "Try different words, or add a document that covers this.", actions: [h("a", { class: "btn", href: "#/library" }, "Open library")] })
        : compare ? compareGrid(fused, dense, sparse, terms) : reveal(h("ol", { class: "passages" }, fused.hits.map((hit, i) => passageRow(hit, i, terms))))));
      announce(`${plural(fused.hits.length, "passage")} found.`);
    } catch (e) {
      if (id !== runId || ctl.signal.aborted) return;
      mount(stage, problem(e, { title: "Search didn’t work", retry: () => runSearch(q) }));
    }
  }

  function resultsHead(q, res, compare) {
    const toggle = (view, label, ic) => h("button", { type: "button", role: "radio", "aria-checked": String((view === "compare") === compare), class: `seg-btn${(view === "compare") === compare ? " on" : ""}`,
      onclick: () => navigate(buildHash("search", { params: { q, view: view === "compare" ? "compare" : "" } })) }, icon(ic, 15), label);
    return h("div", { class: "results-head" },
      h("p", { class: "results-meta" }, h("strong", {}, q.length > 60 ? q.slice(0, 59) + "…" : q), ` · ${plural(res.hits.length, "passage")} in ${fmtMs(res.took_ms)}`),
      h("div", { class: "results-tools" }, h("a", { class: "btn sm", href: buildHash("chat", { params: { q } }) }, "Ask this in Chat"), slidingPill(h("div", { class: "seg", role: "radiogroup", "aria-label": "Layout" }, toggle("fused", "Ranked", "list"), toggle("compare", "Side by side", "columns")), ".on")));
  }

  function compareGrid(fused, dense, sparse, terms) {
    const col = (title, sub, tone, res) => h("section", { class: `col ${tone}` }, h("header", { class: "col-head" }, h("h3", {}, title), h("p", {}, sub)),
      res.hits.length ? h("ol", { class: "passages" }, res.hits.map((hit, i) => passageRow(hit, i, terms, { compact: true }))) : h("p", { class: "col-empty" }, "No matches from this engine."));
    const grid = h("div", { class: "compare" },
      col("Meaning only", "Finds passages about the same idea", "m", dense),
      col("Exact only", "Finds passages containing the same terms", "e", sparse),
      col("Fused", `Both, weighted ${fused.route.dense_weight.toFixed(1)} : ${fused.route.sparse_weight.toFixed(1)}`, "f", fused));
    grid.addEventListener("mouseover", (e) => { const li = e.target.closest?.(".passage"); grid.querySelectorAll(".passage.linked").forEach((n) => n.classList.remove("linked")); if (li) grid.querySelectorAll(`.passage[data-id="${li.dataset.id}"]`).forEach((n) => n.classList.add("linked")); });
    grid.addEventListener("mouseleave", () => grid.querySelectorAll(".passage.linked").forEach((n) => n.classList.remove("linked")));
    return h("div", { class: "compare-wrap" }, h("p", { class: "compare-note" }, "The same passage is linked across columns when you hover it. Fusion rewards passages both engines agree on."), grid);
  }

  balance.idle();
  return { el, show, hide: cancel, focus: () => { input.focus(); input.select(); } };
}
