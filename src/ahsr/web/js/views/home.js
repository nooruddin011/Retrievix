import { api } from "../api.js";
import { h, icon, mount, plural, timeAgo } from "../dom.js";
import { buildHash, navigate } from "../router.js";
import { createComposer } from "../ui/composer.js";
import { drawMap } from "../ui/mapcanvas.js";

const greeting = (hour) => (hour < 5 ? "Working late" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening");
const SAMPLES = new Set(["api_reference.md", "auth.md", "billing.md", "cli.md", "errors.md"]);

export function HomeView(ctx) {
  const composer = createComposer(ctx, { onSubmit: (q) => navigate(buildHash("chat", { params: { q } })) });
  const hello = h("h1", { class: "hello" }), tiles = h("div", { class: "tiles" }), chips = h("div", { class: "try" }), cards = h("div", { class: "cards" });
  const el = h("section", { class: "view view-home" }, h("div", { class: "hero" }, hello, h("p", { class: "lede" }, "Ask in plain words or paste an exact code. Every answer shows where it came from."), composer.el, chips), tiles, cards);

  const tile = (label, value, note, href) => h("a", { class: "tile", href }, h("span", { class: "tile-label" }, label), h("span", { class: "tile-value" }, value), h("span", { class: "tile-note" }, note));
  const card = (cls, title, href, link, ...kids) => h("section", { class: `card ${cls}` }, h("header", { class: "card-head" }, h("h2", {}, title), href ? h("a", { href }, link) : null), kids);

  async function paint() {
    const hs = ctx.health();
    const safe = (p) => p.catch(() => null);
    const [docs, chats, stats, map, tips] = await Promise.all([safe(api.documents()), ctx.chats.refresh(), hs.history ? safe(api.insights(30)) : null, safe(api.map()), safe(api.suggestions())]);
    mount(chips, (tips?.suggestions || []).slice(0, 3).map((s) => h("button", { type: "button", class: "next-chip", onclick: () => navigate(buildHash("chat", { params: { q: s.query } })) }, s.query)));
    const asked = stats?.questions || 0;
    mount(tiles,
      tile("Documents", docs?.totals.documents ?? "–", docs ? `${docs.totals.indexed} of ${docs.totals.chunks} passages ready` : "Unavailable", "#/library"),
      tile("Questions", asked, "in the last 30 days", "#/insights"),
      tile("Answered from your files", asked ? `${Math.round((stats.answered / asked) * 100)}%` : "–", asked ? `${stats.answered} of ${asked}` : "Ask something to start", "#/insights"),
      tile("Writing answers", hs.llm_targets?.find((t) => t.available) ? { groq: "Groq", gemini: "Gemini" }[hs.llm_targets.find((t) => t.available).provider] : "Quotes", hs.llm_targets?.length ? "Free tier" : "No AI key added yet", "#/settings"));

    const onlySamples = docs && docs.documents.length > 0 && docs.documents.every((d) => SAMPLES.has(d.path));
    const steps = [["Ask your first question", asked > 0 || chats.length > 0, "#/chat"], ["Add your own documents", Boolean(docs?.documents.length) && !onlySamples, "#/library"], ["Add a free AI key for written answers", Boolean(hs.llm_targets?.length), "#/settings"]];
    const setup = steps.some(([, done]) => !done);
    mount(cards,
      setup ? card("setup", "Get set up", "", "", h("ol", { class: "steps" }, steps.map(([text, done, href]) => h("li", { class: done ? "done" : "" }, h("span", { class: "step-dot" }, done ? icon("check", 13) : null), done ? h("span", {}, text) : h("a", { href }, text))))) : null,
      card("recent-card", "Pick up where you left off", "#/chat", "New chat", chats.length ? h("ul", { class: "rows" }, chats.slice(0, 4).map((c) => h("li", {}, h("a", { href: buildHash("chat", { rest: c.id }) }, icon("chat", 16), h("span", { class: "row-main" }, c.title), h("span", { class: "row-note" }, timeAgo(c.updated)))))) : h("p", { class: "card-empty" }, "Your chats will appear here.")),
      map?.points.length ? card("map-card", "Knowledge map", "#/map", "Explore", h("a", { class: "map-mini", href: "#/map", "aria-label": `Open the map of ${plural(map.total, "passage")}` }, miniMap(map))) : null);
  }
  function miniMap(map) {
    const canvas = h("canvas", { "aria-hidden": "true" });
    new ResizeObserver(() => canvas.isConnected && drawMap(canvas, map, { mini: true })).observe(canvas);
    return canvas;
  }
  return { el, show() { hello.textContent = `${greeting(new Date().getHours())}.`; document.title = ctx.health().app_name || "Retrievix"; paint(); if (matchMedia("(hover: hover)").matches) composer.focus(); }, repaint: () => el.isConnected && paint() };
}
