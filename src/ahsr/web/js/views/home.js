import { api } from "../api.js";
import { h, icon, mount, plural, timeAgo } from "../dom.js";
import { buildHash, navigate } from "../router.js";
import { llmName } from "../writer.js";
import { perDay, ring, spark } from "../ui/charts.js";
import { createConstellation } from "../ui/constellation.js";
import { countUp, reveal } from "../ui/motion.js";

const greeting = (hour) => (hour < 5 ? "Working late" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening");
const SAMPLES = new Set(["api_reference.md", "auth.md", "billing.md", "cli.md", "errors.md"]);

/** What deserves attention, most useful first. Pure, so it can be tested. */
export function todo({ docs, stats, health }) {
  const out = [], list = docs?.documents || [], editable = docs && !docs.read_only;
  const unread = list.filter((d) => d.error).length, stale = list.filter((d) => !d.in_sync && !d.error).length;
  if (unread) out.push([`${plural(unread, "document")} can’t be read`, "Open to see why", "#/library"]);
  if (stale && editable && !docs.uploads?.length) out.push([`${plural(stale, "document")} changed since the last index`, "Re-index so search is up to date", "#/library"]);
  if (docs && !list.length) out.push(["Your library is empty", "Add a document to start asking", "#/library"]);
  else if (docs && editable && list.every((d) => SAMPLES.has(d.path))) out.push(["Add your own documents", "You’re looking at the sample files", "#/library"]);
  const gaps = stats?.gaps?.length || 0;
  if (gaps) out.push([`${plural(gaps, "question")} had no good answer`, "See what’s missing from your documents", "#/insights"]);
  if (health.reachable && !health.llm_targets?.length) out.push(["Get written answers, free", "Add a Groq or Gemini key", "#/settings/answers"]);
  return out.slice(0, 4);
}

export function HomeView(ctx) {
  const net = createConstellation();
  const date = h("p", { class: "hero-date" }), hello = h("h1", { class: "hello" }), line = h("p", { class: "lede" });
  const hero = h("div", { class: "hero-panel" }, net.el, h("div", { class: "hero-text" }, date, hello, line,
    h("div", { class: "hero-actions" }, h("a", { class: "btn primary big", href: "#/chat?new=1" }, "Ask a question"), h("a", { class: "btn big", href: "#/library?upload=1" }, "Add files"), h("a", { class: "btn big", href: "#/library?write=1" }, "Write a note"))));
  const tiles = h("div", { class: "tiles" }), cards = h("div", { class: "cards" });
  const el = h("section", { class: "view view-home" }, hero, tiles, cards);

  const tile = (label, value, note, href, art, suffix) => h("a", { class: "tile", href, dataset: { tilt: "" } }, h("span", { class: "tile-text" }, h("span", { class: "tile-label" }, label), countUp(h("span", { class: "tile-value" }), value, suffix), h("span", { class: "tile-note" }, note)), art);
  const card = (title, href, link, ...kids) => h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, title), href ? h("a", { href }, link) : null), kids);
  const row = (href, main, note) => h("li", {}, h("a", { href }, h("span", { class: "row-main" }, main), h("span", { class: "row-note" }, note)));
  let seq = 0;

  async function paint() {
    const hs = ctx.health(), id = ++seq, safe = (p) => p.catch(() => null);
    const [docs, chats, stats, map, tips] = await Promise.all([safe(api.documents()), ctx.chats.refresh(), hs.history ? safe(api.insights(30)) : null, safe(api.map()), safe(api.suggestions())]);
    if (id !== seq) return;
    net.set(map); hero.classList.toggle("plain", !map?.points.length);
    const n = docs?.totals.documents ?? 0;
    const how = !map?.points.length ? "" : matchMedia("(hover: hover)").matches ? " Each dot is a passage: point at one to read its name, click to open it." : " Each dot is a passage: tap one to open its document.";
    line.textContent = !docs ? "Your library can’t be reached right now." : n ? `${plural(n, "document")} ready to answer from.${how}` : "Add a document and ask it anything.";

    const asked = stats?.questions || 0, writer = hs.llm_targets?.find((t) => t.available);
    mount(tiles,
      tile("Documents", docs ? n : "–", docs ? plural(docs.totals.indexed, "searchable passage") : "Unavailable", "#/library"),
      tile("Questions", asked, asked ? "in the last 30 days" : "Ask your first one", asked ? "#/insights" : "#/chat?new=1", asked ? spark(perDay(stats.asked_at, 7)) : null),
      tile("Answered", asked ? Math.round((stats.answered / asked) * 100) : "–", asked ? `${stats.answered} of ${asked} from your files` : "Shows once you’ve asked", "#/insights", asked ? ring(stats.answered / asked) : null, asked ? "%" : ""),
      tile("Answers", writer ? llmName(writer.provider) : "Quotes", writer ? "Written for you, free tier" : "Exact passages from your files", "#/settings/answers"));
    reveal(tiles);

    const jobs = todo({ docs, stats, health: hs }), tryThese = (tips?.suggestions || []).slice(0, 4), latest = [...(docs?.documents || [])].sort((a, b) => b.modified - a.modified).slice(0, 4);
    mount(cards,
      card("Next steps", "", "", jobs.length ? h("ul", { class: "jobs" }, jobs.map(([what, why, href]) => h("li", {}, h("a", { href }, h("span", { class: "job-text" }, h("strong", {}, what), h("span", {}, why)), icon("arrow", 16))))) : h("p", { class: "card-empty" }, "All done. Everything is indexed and your questions are being answered.")),
      chats.length ? card("Continue", "#/chat?new=1", "New chat", h("ul", { class: "rows" }, chats.slice(0, 4).map((c) => row(buildHash("chat", { rest: c.id }), c.title, timeAgo(c.updated)))))
        : card("Try asking", "", "", h("div", { class: "try" }, tryThese.map((s) => h("button", { type: "button", class: "next-chip", onclick: () => navigate(buildHash("chat", { params: { q: s.query } })) }, s.query)))),
      latest.length ? card("Recently changed", "#/library", "Library", h("ul", { class: "rows" }, latest.map((d) => row(buildHash("library", { rest: d.path }), d.title, timeAgo(d.modified))))) : null,
      chats.length && tryThese.length ? card("Try asking", "", "", h("div", { class: "try" }, tryThese.map((s) => h("button", { type: "button", class: "next-chip", onclick: () => navigate(buildHash("chat", { params: { q: s.query } })) }, s.query)))) : null);
    reveal(cards);
  }
  return { el, show() {
    const now = new Date();
    hello.textContent = greeting(now.getHours()); date.textContent = now.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
    document.title = ctx.health().app_name || "Retrievix"; paint();
  } };
}
