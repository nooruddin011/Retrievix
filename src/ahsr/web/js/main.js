import { api } from "./api.js";
import { $, h, icon, mount, plural } from "./dom.js";
import { onRoute, buildHash } from "./router.js";
import { applyTheme, prefs } from "./state.js";
import { keyDialog } from "./ui/dialogs.js";
import { toast } from "./ui/feedback.js";
import { refract, slidingPill } from "./ui/glass.js";
import { openPalette } from "./ui/palette.js";
import { ChatView } from "./views/chat.js";
import { EvaluateView } from "./views/evaluate.js";
import { HomeView } from "./views/home.js";
import { InsightsView } from "./views/insights.js";
import { LibraryView } from "./views/library.js";
import { MapView } from "./views/map.js";
import { SearchView } from "./views/search.js";
import { SettingsView } from "./views/settings.js";

let health = { reachable: false, app_name: "Retrievix", max_query_chars: 2000 };
const PAGES = [["home", "Home", "home"], ["chat", "Chat", "chat"], ["search", "Search", "search"], ["library", "Library", "library"],
  ["map", "Knowledge map", "map"], ["insights", "Insights", "chart"], ["evaluate", "Evaluate", "check"], ["settings", "Settings", "gear"]];
const factories = { home: HomeView, chat: ChatView, search: SearchView, library: LibraryView, map: MapView, insights: InsightsView, evaluate: EvaluateView, settings: SettingsView };
const views = {};
let current = null, currentName = "", route = { view: "home", rest: "" };

// ---- chats: one list, shared by the sidebar, Home, Settings and the palette ----------------------
const chats = {
  items: [],
  list: () => chats.items,
  async refresh() {
    if (health.history) try { chats.items = (await api.chats()).conversations; } catch { /* keep the last list */ }
    paintRecent();
    return chats.items;
  },
};
const ctx = { health: () => health, refreshHealth, chats, askKey, repaintTheme: paintTheme };

// ---- shell ---------------------------------------------------------------------------------------
const link = ([key, label, ic]) => h("a", { href: buildHash(key), dataset: { nav: key } }, icon(ic, 18), h("span", {}, label));
const mark = () => h("svg", { viewBox: "0 0 32 32", width: 26, height: 26, class: "mark", "aria-hidden": "true" },
  h("rect", { class: "mk-m", x: 6, y: 5, width: 8, height: 22, rx: 4 }), h("rect", { class: "mk-e", x: 17, y: 11, width: 8, height: 16, rx: 4 }));
const themeButton = () => h("button", { type: "button", class: "icon-btn theme-btn", onclick: toggleTheme });
const statusLink = () => h("a", { class: "status-btn", href: "#/settings" }, h("span", { class: "dot" }), h("span", { class: "status-text" }));
const brand = () => h("a", { class: "brand", href: "#/home" }, mark(), h("span", { class: "brand-name" }));
const recent = h("div", { class: "recent-chats" });
const sideNav = slidingPill(h("nav", { class: "nav", "aria-label": "Primary" }, PAGES.slice(0, 7).map(link)), '[aria-current="page"]');
const TABS = ["home", "chat", "search", "library"];
const tabs = h("nav", { class: "tabs nav", "aria-label": "Primary" }, PAGES.filter(([k]) => TABS.includes(k)).map(link), h("button", { type: "button", class: "tab-more", onclick: openMore }, icon("menu", 18), h("span", {}, "More")));

function buildShell() {
  mount($("#side"), h("div", { class: "side-in" }, h("div", { class: "side-top" }, brand(), themeButton()),
    h("button", { type: "button", class: "palette-btn", onclick: showPalette }, icon("search", 16), h("span", {}, "Jump to…"), h("kbd", {}, navigator.platform?.startsWith("Mac") ? "⌘K" : "Ctrl K")),
    sideNav, h("a", { class: "btn new-chat", href: "#/chat?new=1" }, icon("plus", 16), "New chat"), recent,
    h("div", { class: "side-foot" }, statusLink(), h("a", { class: "icon-btn", href: "#/settings", "aria-label": "Settings", title: "Settings", dataset: { nav: "settings" } }, icon("gear", 18)))));
  mount($("#top"), brand(), h("div", { class: "grow" }), h("button", { type: "button", class: "icon-btn", "aria-label": "Search or jump to", onclick: showPalette }, icon("search", 18)), themeButton(), statusLink());
  mount($("#tabs"), slidingPill(tabs, '[aria-current="page"]'));
  refract(tabs, { radius: 32, band: 20, strength: 46 });
  paintTheme();
}
function paintRecent() {
  const items = chats.items.slice(0, 12);
  mount(recent, items.length ? [h("h2", { class: "side-label" }, "Recent chats"), h("ul", {}, items.map((c) => h("li", {}, h("a", { href: buildHash("chat", { rest: c.id }), title: c.title, "aria-current": route.view === "chat" && route.rest === c.id ? "true" : null }, c.title))))] : null);
}
function openMore() {
  const sheet = h("dialog", { class: "dialog sheet", "aria-label": "More pages", onclick: (e) => { if (e.target === sheet || e.target.closest("a")) sheet.close(); } }, h("nav", {}, PAGES.filter(([k]) => !TABS.includes(k)).map(link)));
  sheet.addEventListener("close", () => sheet.remove());
  document.body.append(sheet); sheet.showModal();
}
function showPalette() {
  openPalette({ chats: chats.items, pages: PAGES.map(([key, label, ic]) => ({ label, icon: ic, run: () => { location.hash = buildHash(key); } })),
    actions: [{ label: "New chat", icon: "plus", run: () => { location.hash = "#/chat?new=1"; } }, { label: "Upload documents", icon: "upload", run: () => { location.hash = "#/library?upload=1"; } },
      { label: resolvedTheme() === "dark" ? "Use the beige theme" : "Use the matte black theme", icon: "moon", run: toggleTheme }, { label: "Run an evaluation", icon: "check", run: () => { location.hash = "#/evaluate"; } }] });
}

function resolvedTheme() { return prefs.theme === "system" ? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light") : prefs.theme; }
function paintTheme() {
  const dark = resolvedTheme() === "dark";
  for (const b of document.querySelectorAll(".theme-btn")) { b.replaceChildren(icon(dark ? "sun" : "moon", 18)); b.setAttribute("aria-label", dark ? "Use the beige theme" : "Use the matte black theme"); b.title = b.getAttribute("aria-label"); }
}
function toggleTheme() { prefs.theme = resolvedTheme() === "dark" ? "light" : "dark"; applyTheme(); paintTheme(); }
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", paintTheme);

// ---- status and banners --------------------------------------------------------------------------
function paintStatus() {
  const ok = health.reachable && health.status === "ok";
  const text = !health.reachable ? "Offline" : !ok ? "Degraded" : `${plural(health.documents ?? 0, "document")} ready`;
  for (const b of document.querySelectorAll(".status-btn")) { b.firstChild.className = `dot ${ok ? "ok" : health.reachable ? "warn" : "bad"}`; b.lastChild.textContent = text; b.setAttribute("aria-label", `System status: ${text}`); }
  document.querySelectorAll(".brand-name").forEach((n) => { n.textContent = health.app_name || "Retrievix"; });
  const items = [];
  if (!health.reachable) items.push(h("div", { class: "banner bad", role: "alert" }, icon("alert", 16), h("span", {}, "Can’t reach the server. Nothing will work until it’s back."), h("button", { type: "button", class: "btn sm", onclick: refreshHealth }, "Retry")));
  else if (!ok) items.push(h("div", { class: "banner bad", role: "alert" }, icon("alert", 16), h("span", {}, "The vector store isn’t responding. Search is unavailable until it recovers.")));
  else if (health.demo_mode && !prefs.demoDismissed) items.push(h("div", { class: "banner" }, icon("info", 16), h("span", {}, h("strong", {}, "Demo mode. "), "Results only preview the real thing. Set ", h("code", { class: "inline" }, "ENCODER_BACKEND=hf"), " for the real models."),
    h("button", { type: "button", class: "icon-btn sm", "aria-label": "Dismiss", onclick: () => { prefs.demoDismissed = true; paintStatus(); } }, icon("x", 14))));
  mount($("#banners"), items);
}

// ---- auth ----------------------------------------------------------------------------------------
let asking = false;
async function askKey() {
  if (asking) return;
  asking = true;
  const key = await keyDialog(prefs.apiKey);
  asking = false;
  if (key === null) return;
  prefs.apiKey = key;
  await refreshHealth(); chats.refresh();
  dispatchEvent(new HashChangeEvent("hashchange"));
}
addEventListener("hs:auth", () => { if (!asking) { toast(prefs.apiKey ? "That API key was rejected." : "This server needs an API key.", { kind: "error" }); askKey(); } });

async function refreshHealth() {
  health = await api.health();
  paintStatus();
  return health;
}

// ---- routing -------------------------------------------------------------------------------------
function go({ view, rest, params }) {
  if (view === "search" && params.mode === "ask") { location.replace(buildHash("chat", { params: { q: params.q } })); return; }   // links from before Chat existed
  const name = factories[view] ? view : "home", first = !views[name];
  route = { view: name, rest };
  views[name] ||= factories[name](ctx);
  if (first) views[name].el.classList.add("arrive");
  if (current && currentName !== name) current.hide?.();
  if (currentName !== name) { mount($("#main"), views[name].el); current = views[name]; currentName = name; scrollTo(0, 0); }
  else if (!current.keepsScroll) scrollTo(0, 0);
  document.body.dataset.view = name;
  for (const a of document.querySelectorAll("[data-nav]")) a.dataset.nav === name ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  paintRecent();
  views[name].show({ rest, ...params });
}

// ---- keyboard ------------------------------------------------------------------------------------
addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); return showPalette(); }
  const typing = e.target.matches?.("input, textarea, select, [contenteditable]");
  if (e.key === "/" && !typing && !e.metaKey && !e.ctrlKey && !e.altKey && !document.querySelector("dialog[open]")) {
    e.preventDefault();
    const box = document.querySelector("#main .q-input");
    box ? box.focus() : (location.hash = "#/chat");
  }
});
$("#skip").addEventListener("click", (e) => { e.preventDefault(); $("#main").focus(); });

// ---- boot ----------------------------------------------------------------------------------------
applyTheme();
buildShell();
await refreshHealth();
setInterval(refreshHealth, 30000);
chats.refresh();
if (health.auth_required && !prefs.apiKey) askKey();
onRoute(go);
