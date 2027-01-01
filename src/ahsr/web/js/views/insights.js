import { api, ApiError } from "../api.js";
import { fmtMs, h, icon, mount, timeAgo } from "../dom.js";
import { buildHash } from "../router.js";
import { dayChart, perDay } from "../ui/charts.js";
import { emptyState, errorBlock, skeleton } from "../ui/feedback.js";
import { slidingPill } from "../ui/glass.js";

const WRITER = { groq: "Groq", gemini: "Gemini", offline: "Quoted from sources" };
const pct = (a, b) => (b ? `${Math.round((a / b) * 100)}%` : "–");

export function InsightsView(ctx) {
  let days = 30;
  const body = h("div", { class: "insights" });
  const seg = slidingPill(h("div", { class: "seg", role: "radiogroup", "aria-label": "Period" }, [7, 30, 90].map((d) => h("button", { type: "button", role: "radio", class: "seg-btn", dataset: { d }, onclick: () => { days = d; load(true); } }, `${d} days`))), ".on");
  const el = h("section", { class: "view view-insights" }, h("header", { class: "view-head" }, h("div", {}, h("h1", {}, "Insights"), h("p", { class: "lede" }, "How well your documents answer your questions, and what to add next. Based on chats from this browser.")), seg), body);

  const tile = (label, value, note) => h("div", { class: "tile" }, h("span", { class: "tile-label" }, label), h("span", { class: "tile-value" }, value), h("span", { class: "tile-note" }, note));
  const bars = (rows) => { const max = Math.max(...rows.map((r) => r[1])); return h("ul", { class: "hbars" }, rows.map(([name, n, href]) => h("li", {}, href ? h("a", { href }, name) : h("span", {}, name), h("span", { class: "hbar" }, h("i", { style: { width: `${(n / max) * 100}%` } })), h("b", {}, n)))); };

  async function load(keep = false) {
    seg.querySelectorAll("button").forEach((b) => { const on = Number(b.dataset.d) === days; b.classList.toggle("on", on); b.setAttribute("aria-checked", String(on)); });
    if (keep) body.classList.add("stale"); else mount(body, skeleton(6));
    let d;
    try { d = await api.insights(days); } catch (e) { body.classList.remove("stale"); return mount(body, errorBlock({ title: "Couldn’t load insights", message: e instanceof ApiError ? e.friendly : "Something unexpected happened.", onRetry: load })); }
    body.classList.remove("stale");
    if (!d.questions) return mount(body, emptyState({ title: "No questions in this period", body: "Ask something in Chat and you’ll see what gets answered and what’s missing.", actions: [h("a", { class: "btn primary", href: "#/chat" }, icon("ask", 16), "Start a chat")] }));
    const rated = d.helpful + d.unhelpful;
    mount(body,
      h("div", { class: "tiles" }, tile("Questions", d.questions, `in the last ${days} days`), tile("Answered from your files", pct(d.answered, d.questions), `${d.answered} of ${d.questions}`),
        tile("Marked helpful", pct(d.helpful, rated), rated ? `${d.helpful} of ${rated} rated` : "Rate answers in Chat"), tile("Typical answer time", d.median_ms === null ? "–" : fmtMs(d.median_ms), d.saved ? `${d.saved} reused from saved answers` : "median")),
      h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, "Questions per day")), dayChart(perDay(d.asked_at, days))),
      h("div", { class: "cards two" },
        h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, "Most used documents")), d.sources.length ? bars(d.sources.map((s) => [s.source, s.count, /^https?:/.test(s.source) ? null : buildHash("library", { rest: s.source })])) : h("p", { class: "card-empty" }, "No document has been cited yet.")),
        h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, "Who wrote the answers")), Object.keys(d.writers).length === 1 ? h("p", { class: "card-empty" }, `All ${d.questions}: ${WRITER[Object.keys(d.writers)[0]] || Object.keys(d.writers)[0]}.`) : bars(Object.entries(d.writers).sort((a, b) => b[1] - a[1]).map(([w, n]) => [WRITER[w] || w, n])))),
      h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, "What’s missing from your documents"), h("a", { href: "#/library" }, "Add documents")),
        d.gaps.length ? h("ul", { class: "rows" }, d.gaps.map((g) => h("li", {}, h("a", { href: buildHash("chat", { rest: g.conversation_id }) }, h("span", { class: `chip ${g.reason === "not_found" ? "warn" : ""}` }, g.reason === "not_found" ? "Not found" : "Unhelpful"), h("span", { class: "row-main" }, g.question), h("span", { class: "row-note" }, timeAgo(g.created))))))
          : h("p", { class: "card-empty" }, "Nothing so far. Questions without a good answer are collected here.")));
  }
  return { el, show() { document.title = `Insights · ${ctx.health().app_name || "Retrievix"}`; load(); } };
}
