import { api } from "../api.js";
import { fmtMs, h, mount, plural, timeAgo } from "../dom.js";
import { buildHash, navigate } from "../router.js";
import { dayChart, perDay, ring } from "../ui/charts.js";
import { guide, problem, skeleton } from "../ui/feedback.js";
import { countUp, reveal } from "../ui/motion.js";
import { slidingPill } from "../ui/glass.js";

const WRITER = { groq: "Groq", gemini: "Gemini", offline: "Quoted from sources" };
const pct = (a, b) => (b ? Math.round((a / b) * 100) : "–");

export function InsightsView(ctx) {
  let days = 30, seq = 0;
  const body = h("div", { class: "insights" });
  const seg = slidingPill(h("div", { class: "seg", role: "radiogroup", "aria-label": "Period" }, [7, 30, 90].map((d) => h("button", { type: "button", role: "radio", class: "seg-btn", dataset: { d }, onclick: () => { days = d; load(true); } }, `${d} days`))), ".on");
  const el = h("section", { class: "view view-insights" }, h("header", { class: "view-head" }, h("div", {}, h("h1", {}, "Insights"), h("p", { class: "lede" }, "How well your documents answer your questions, and what to add next. Based on chats from this browser.")), seg), body);

  const tile = (label, value, note, art, suffix) => h("div", { class: "tile" }, h("span", { class: "tile-text" }, h("span", { class: "tile-label" }, label), countUp(h("span", { class: "tile-value" }), value, suffix), h("span", { class: "tile-note" }, note)), art);
  const card = (title, link, ...kids) => h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, title), link), kids);
  const sizes = (docs) => card("What’s in your library", h("a", { href: "#/library" }, "Library"), docs?.length ? bars([...docs].sort((a, b) => b.chunks - a.chunks).slice(0, 8).map((d) => [d.title, d.chunks, buildHash("library", { rest: d.path })])) : h("p", { class: "card-empty" }, "No documents yet."), docs?.length ? h("p", { class: "card-foot" }, "Searchable passages in each document.") : null);
  const bars = (rows) => { const max = Math.max(...rows.map((r) => r[1])); return h("ul", { class: "hbars" }, rows.map(([name, n, href]) => h("li", {}, href ? h("a", { href }, name) : h("span", {}, name), h("span", { class: "hbar" }, h("i", { style: { width: `${(n / max) * 100}%` } })), h("b", {}, n)))); };

  async function load(keep = false) {
    seg.querySelectorAll("button").forEach((b) => { const on = Number(b.dataset.d) === days; b.classList.toggle("on", on); b.setAttribute("aria-checked", String(on)); });
    if (keep) body.classList.add("stale"); else mount(body, skeleton(6));
    const id = ++seq; let d, docs, tips;
    try { [d, docs, tips] = await Promise.all([api.insights(days), api.documents().then((r) => r.documents).catch(() => null), api.suggestions().then((r) => r.suggestions).catch(() => [])]); }
    catch (e) { if (id === seq) { body.classList.remove("stale"); seg.hidden = true; mount(body, e.code === "history_disabled" ? guide({ title: "Insights need saved chats", body: "This server is set not to keep chats. Set HISTORY_PATH in .env to turn them on." }) : problem(e, { title: "Insights aren’t ready", retry: load })); } return; }
    if (id !== seq) return;
    body.classList.remove("stale");
    seg.hidden = !d.questions && !ctx.chats.list().length;
    if (!d.questions) return reveal(mount(body, guide({ title: ctx.chats.list().length ? `No questions in the last ${days} days` : "Ask one question to switch this on", body: "Insights come from your own chats: what gets answered, what doesn’t, and which documents do the work.",
      steps: ["Ask something. Any of these will do:"] }, h("div", { class: "try left" }, tips.slice(0, 4).map((s) => h("button", { type: "button", class: "next-chip", onclick: () => navigate(buildHash("chat", { params: { q: s.query } })) }, s.query))),
      h("ol", { class: "guide-steps", start: 2 }, ["Rate the answer with thumbs up or down.", "Come back to see what your documents are missing."].map((s, i) => h("li", {}, h("span", { class: "guide-n", "aria-hidden": "true" }, i + 2), h("span", {}, s))))), sizes(docs)));
    const rated = d.helpful + d.unhelpful, unused = (docs || []).filter((x) => !d.cited.includes(x.path));
    mount(body,
      h("div", { class: "tiles" }, tile("Questions", d.questions, `in the last ${days} days`), tile("Answered", pct(d.answered, d.questions), `${d.answered} of ${d.questions} from your files`, ring(d.answered / d.questions), "%"),
        tile("Marked helpful", pct(d.helpful, rated), rated ? `${d.helpful} of ${rated} rated` : "Rate answers in Chat", rated ? ring(d.helpful / rated) : null, rated ? "%" : ""), tile("Typical answer time", d.median_ms === null ? "–" : fmtMs(d.median_ms), d.saved ? `${d.saved} reused from saved answers` : "median")),
      h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, "Questions per day")), dayChart(perDay(d.asked_at, days))),
      h("div", { class: "cards two" },
        h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, "Most used documents")), d.sources.length ? bars(d.sources.map((s) => [s.source, s.count, /^https?:/.test(s.source) ? null : buildHash("library", { rest: s.source })])) : h("p", { class: "card-empty" }, "No document has been cited yet.")),
        h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, "Who wrote the answers")), Object.keys(d.writers).length === 1 ? h("p", { class: "card-empty" }, `All ${d.questions}: ${WRITER[Object.keys(d.writers)[0]] || Object.keys(d.writers)[0]}.`) : bars(Object.entries(d.writers).sort((a, b) => b[1] - a[1]).map(([w, n]) => [WRITER[w] || w, n])))),
      h("div", { class: "cards" }, card("Not used yet", null, !docs ? h("p", { class: "card-empty" }, "The library can’t be read right now.") : unused.length ? [h("ul", { class: "rows" }, unused.slice(0, 5).map((x) => h("li", {}, h("a", { href: buildHash("library", { rest: x.path }) }, h("span", { class: "row-main" }, x.title), h("span", { class: "row-note" }, plural(x.chunks, "passage")))))), unused.length > 5 ? h("p", { class: "card-foot" }, `and ${unused.length - 5} more`) : null] : h("p", { class: "card-empty" }, "Every document has helped answer something.")), sizes(docs)),
      h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, "What’s missing from your documents"), h("a", { href: "#/library" }, "Add documents")),
        d.gaps.length ? h("ul", { class: "rows" }, d.gaps.map((g) => h("li", {}, h("a", { href: buildHash("chat", { rest: g.conversation_id }) }, h("span", { class: `chip ${g.reason === "not_found" ? "warn" : ""}` }, g.reason === "not_found" ? "Not found" : "Unhelpful"), h("span", { class: "row-main" }, g.question), h("span", { class: "row-note" }, timeAgo(g.created))))))
          : h("p", { class: "card-empty" }, "Nothing so far. Questions without a good answer are collected here.")));
    if (!keep) reveal(body);
  }
  return { el, show() { document.title = `Insights · ${ctx.health().app_name || "Retrievix"}`; load(); } };
}
