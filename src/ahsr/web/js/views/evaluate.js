import { api, ApiError } from "../api.js";
import { fmtMs, h, icon, mount, plural } from "../dom.js";
import { openDocPicker, scopeLabel } from "../ui/docpicker.js";
import { guide, notice, problem, skeleton, toast } from "../ui/feedback.js";
import { slidingPill } from "../ui/glass.js";
import { reveal } from "../ui/motion.js";
import { createSelect } from "../ui/popover.js";

const MODES = [["dense", "Meaning only", "m"], ["sparse", "Exact only", "e"], ["hybrid_flat", "Fused, equal weights", "f"], ["hybrid", "Fused, routed", "r"]];
const TYPES = [["identifier", "Exact identifiers"], ["concept", "Plain language"], ["multi", "Multi-part"], ["overall", "Overall"]];
const f2 = (x) => x.toFixed(2);
const runs = { samples: null, mine: null };                        // keep the latest run of each set while navigating around

export function EvaluateView(ctx) {
  let running = false, onlyMisses = false, set = "samples", mine = null, wanted = [], last = null;
  const body = h("div", { class: "eval-body" });
  const runBtn = h("button", { type: "button", class: "btn primary", onclick: run });
  const kSel = createSelect({ label: "Top results to consider", value: 5, options: [3, 5, 10].map((k) => [k, `Top ${k}`]) });
  const seg = slidingPill(h("div", { class: "seg", role: "radiogroup", "aria-label": "Questions to use" }, [["samples", "Sample questions"], ["mine", "My questions"]].map(([v, label]) => h("button", { type: "button", role: "radio", class: "seg-btn", dataset: { v }, onclick: () => choose(v) }, label))), ".on");
  const own = h("section", { class: "own", hidden: true, "aria-label": "My questions" });
  const ask = h("input", { class: "field", maxlength: 500, placeholder: "A question you would really ask", "aria-label": "Test question" });
  const docBtn = h("button", { type: "button", class: "btn", "aria-haspopup": "dialog", "aria-expanded": "false", onclick: () => openDocPicker(docBtn, { value: wanted, note: "Where is the answer?", onChange: (v) => { wanted = v; paintWanted(); }, action: { label: "Clear", run: (_, put) => { wanted = []; put([]); paintWanted(); } } }) });
  const form = h("form", { class: "own-add", onsubmit: add }, ask, docBtn, h("button", { type: "submit", class: "btn primary" }, "Add"));
  const paintWanted = () => mount(docBtn, wanted.length ? scopeLabel(wanted) : "Choose the document", icon("chevron", 13));
  paintWanted();
  const el = h("section", { class: "view view-eval" },
    h("header", { class: "view-head" }, h("div", {}, h("h1", {}, "Evaluate retrieval"),
      h("p", { class: "lede" }, "Ask questions whose right document is known, and see which search method finds it.")),
      h("div", { class: "head-actions" }, kSel, runBtn)), h("div", { class: "own-bar" }, seg), own, body);

  function choose(v) {
    if (running) return;
    set = v; last = runs[v];
    for (const b of seg.children) { const on = b.dataset.v === v; b.classList.toggle("on", on); b.setAttribute("aria-checked", String(on)); }
    own.hidden = v !== "mine";
    setRunning(false);
    v === "mine" ? loadMine() : last ? paint() : intro();
  }
  async function loadMine() {
    if (!mine) mount(own, skeleton(3));
    try { mine = (await api.tests()).tests; }
    catch (e) { if (set === "mine") { mount(body); runBtn.disabled = true; mount(own, e.code === "history_disabled" ? guide({ title: "Your own questions need saved chats", body: "This server is set not to keep chats. Set HISTORY_PATH in .env to turn them on." }) : problem(e, { title: "Couldn’t load your questions", retry: loadMine })); } return; }
    if (set !== "mine") return;
    paintMine(); last ? paint() : intro();
  }
  function paintMine() {
    runBtn.disabled = running || !mine.length;
    mount(own, h("h2", { class: "block-title" }, mine.length ? plural(mine.length, "question") : "Add your first question"), form,
      mine.length ? h("ul", { class: "own-list" }, mine.map((t) => h("li", {}, h("div", {}, h("span", { class: "q-text" }, t.question), h("span", { class: "q-want" }, t.relevant.join(", ")), t.missing.length ? h("span", { class: "chip warn" }, t.missing.length === t.relevant.length ? "Document deleted, so this is skipped" : "One of its documents was deleted") : null),
        h("button", { type: "button", class: "icon-btn sm", "aria-label": `Remove “${t.question}”`, onclick: () => remove(t) }, icon("x", 15))))) : null);
  }
  async function add(e) {
    e.preventDefault();
    const q = ask.value.trim();
    if (!q) return ask.focus();
    if (!wanted.length) return docBtn.click();
    try { await api.saveTest(q, wanted); ask.value = ""; wanted = []; paintWanted(); await loadMine(); ask.focus(); }
    catch (err) { toast(err.friendly || "Couldn’t save the question.", { kind: "error" }); }
  }
  async function remove(t) {
    try { await api.deleteTest(t.id); await loadMine(); toast("Question removed.", { kind: "ok", timeout: 2000 }); }
    catch (err) { toast(err.friendly || "Couldn’t remove the question.", { kind: "error" }); }
  }
  function intro() {
    reveal(mount(body, set === "mine"
      ? guide({ title: "Is search good at your questions?", body: "Your own questions are the only fair test for your own documents. Ten or more make the score worth trusting.",
        steps: ["Rate an answer in Chat with a thumb up or down, then keep the question. Or add one above.", "Include questions that went wrong, not only the good ones.", "Press Run evaluation."] })
      : guide({ title: "How good is search, really?", body: "This asks every test question with each search method and checks whether the right document came first. It usually takes a few seconds.",
        steps: ["Press Run evaluation.", "Compare the bars: longer means the right document was ranked higher.", "Open Query by query to see exactly what was missed."] })));
  }

  function setRunning(v) { running = v; runBtn.disabled = v || (set === "mine" && !mine?.length); for (const b of seg.children) b.disabled = v; runBtn.replaceChildren(icon(v ? "refresh" : "chart", 16, v ? "spin" : ""), v ? "Running…" : last ? "Run again" : "Run evaluation"); }

  async function run() {
    if (running) return;
    setRunning(true); mount(body, skeleton(6));
    try { last = runs[set] = await api.evaluate(Number(kSel.value), set); paint(); }
    catch (e) { mount(body, e instanceof ApiError && ["eval_set_missing", "eval_set_empty"].includes(e.code)
      ? guide({ title: "Add some test questions first", body: set === "mine" ? "None of your questions has a document that is still in the library." : "This server has no sample questions. Use My questions instead." })
      : problem(e, { title: "The evaluation didn’t run", retry: run })); }
    setRunning(false);
  }

  function paint() {
    const { modes, queries, k } = last;
    setRunning(false);
    const types = TYPES.filter(([t]) => modes.hybrid[t]);
    const matrix = h("div", { class: "table-wrap", tabindex: "0" }, h("table", { class: "matrix" },
      h("caption", {}, `Mean reciprocal rank (bar) and recall at ${k}, by type of query`),
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Method"), types.map(([t, label]) => h("th", { scope: "col" }, label, h("span", { class: "th-n" }, `${plural(modes.hybrid[t].n, "query", "queries")}`))))),
      h("tbody", {}, MODES.map(([key, label, tone]) => h("tr", { class: key === "hybrid" ? "ours" : "" }, h("th", { scope: "row" }, h("span", { class: `swatch ${tone}` }), label),
        types.map(([t]) => { const c = modes[key][t]; return h("td", {}, h("div", { class: `mrr ${tone}` }, h("i", { style: { width: `${Math.max(2, c.mrr * 100)}%` } })), h("span", { class: "mrr-v" }, f2(c.mrr)), h("span", { class: "rec-v" }, `R@${k} ${f2(c.recall)}`)); }))))));

    const best = Math.max(modes.dense.overall.mrr, modes.sparse.overall.mrr), routed = modes.hybrid.overall.mrr;
    const insight = routed >= best - 1e-9
      ? `Routed fusion reaches ${f2(routed)} MRR overall${routed > best + 1e-9 ? `, ahead of the better single engine (${f2(best)})` : ", matching the better single engine"}. It doesn’t have to be told which kind of query it’s facing.`
      : `Routed fusion scored ${f2(routed)} MRR overall; the better single engine scored ${f2(best)}. Check the misses below.`;

    const rows = queries.filter((q) => !onlyMisses || MODES.some(([m]) => q.modes[m].rank !== 1));
    const cell = (c) => c.rank === null ? h("span", { class: "rank miss" }, "miss") : h("span", { class: `rank ${c.rank === 1 ? "top" : "low"}` }, `#${c.rank}`);
    mount(body,
      last.demo_mode ? notice("warn", "These numbers aren’t representative", "The offline stand-in encoders are active, so this only proves the pipeline works. Switch to the real models to judge quality.") : null,
      set === "mine" && last.n < 10 ? notice("info", "A small test", `With ${plural(last.n, "question")}, one lucky or unlucky result changes the score a lot. Aim for ten or more.`) : null,
      last.skipped ? notice("info", `${plural(last.skipped, "question")} skipped`, "The right document is no longer in the library.") : null,
      h("p", { class: "insight" }, insight), matrix,
      h("p", { class: "meta-line" }, `${plural(last.n, "query", "queries")} · top ${k} · ${fmtMs(last.took_ms)}. MRR rewards putting the right document first; recall asks whether it appeared at all.`),
      h("div", { class: "block-head spaced" }, h("h2", { class: "block-title" }, "Query by query"),
        h("label", { class: "check" }, h("input", { type: "checkbox", checked: onlyMisses, onchange: (e) => { onlyMisses = e.target.checked; paint(); } }), "Only queries where a method didn’t rank the right document first")),
      rows.length ? h("div", { class: "table-wrap", tabindex: "0" }, h("table", { class: "queries" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Query"), MODES.map(([, label]) => h("th", { scope: "col" }, label)))),
        h("tbody", {}, rows.map((q) => h("tr", {}, h("th", { scope: "row" }, h("span", { class: "q-text" }, q.query), h("span", { class: "q-type" }, q.type), h("span", { class: "q-want" }, `expects ${q.relevant.join(", ")}`)),
          MODES.map(([m]) => h("td", {}, cell(q.modes[m]))))))))
        : h("p", { class: "meta-line" }, "Every method ranked the right document first for every query."));
    reveal(body);
  }

  return {
    el,
    show() {
      document.title = `Evaluate · ${ctx.health().app_name || "Retrievix"}`;
      if (!running) choose(set);
    },
    hide() {},
  };
}
