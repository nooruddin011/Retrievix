// Ctrl/Cmd+K: one box that reaches every page, document, chat and action.
import { api } from "../api.js";
import { h, icon } from "../dom.js";
import { buildHash } from "../router.js";

/** Rank: word starts beat mid-word matches; every typed word must appear. Returns 0 for no match. */
export function score(text, query) {
  const t = text.toLowerCase(); let total = 0;
  for (const w of query.toLowerCase().split(/\s+/).filter(Boolean)) {
    const at = t.indexOf(w);
    if (at < 0) return 0;
    total += at === 0 ? 3 : /[^a-z0-9]/.test(t[at - 1]) ? 2 : 1;
  }
  return total;
}

let open = null;
export function openPalette({ pages, actions, chats }) {
  if (open) return;
  let items = [], active = 0, documents = [];
  const input = h("input", { class: "pal-input", placeholder: "Search pages, documents, chats…", role: "combobox", "aria-expanded": "true", "aria-controls": "pal-list", "aria-label": "Command palette", autocomplete: "off", spellcheck: "false" });
  const list = h("div", { class: "pal-list", id: "pal-list", role: "listbox" });
  const dlg = open = h("dialog", { class: "dialog palette", "aria-label": "Command palette" }, h("div", { class: "pal-top" }, icon("search", 18), input, h("kbd", {}, "Esc")), list);
  const go = (hash) => () => { location.hash = hash; };

  function paint() {
    const q = input.value.trim();
    const groups = [["Go to", pages], ["Actions", actions],
      ["Documents", documents.map((d) => ({ label: d.title, note: d.path, icon: "file", run: go(buildHash("library", { rest: d.path })) }))],
      ["Chats", chats.map((c) => ({ label: c.title, icon: "chat", run: go(buildHash("chat", { rest: c.id })) }))]];
    items = [];
    const rows = [];
    const add = (title, entries) => {
      if (!entries.length) return;
      rows.push(h("div", { class: "pal-group" }, title));
      for (const e of entries) { const i = items.push(e) - 1; rows.push(h("button", { type: "button", class: "pal-item", role: "option", id: `pal-${i}`, tabindex: "-1", onclick: () => run(i), onmousemove: () => { if (active !== i) mark(i); } }, icon(e.icon, 16), h("span", { class: "pal-label" }, e.label), e.note ? h("span", { class: "pal-note" }, e.note) : null)); }
    };
    if (q) add("Ask", [{ label: `Ask “${q}”`, icon: "ask", run: go(buildHash("chat", { params: { q } })) }, { label: `Find passages for “${q}”`, icon: "search", run: go(buildHash("search", { params: { q } })) }]);
    for (const [title, all] of groups) add(title, q ? all.map((e) => [score(`${e.label} ${e.note || ""}`, q), e]).filter(([s]) => s).sort((a, b) => b[0] - a[0]).slice(0, 5).map(([, e]) => e) : all.slice(0, title === "Go to" ? 9 : 4));
    list.replaceChildren(...rows); mark(0);
  }
  function mark(i) {
    active = Math.max(0, Math.min(items.length - 1, i));
    list.querySelectorAll(".pal-item").forEach((n, k) => n.setAttribute("aria-selected", String(k === active)));
    input.setAttribute("aria-activedescendant", `pal-${active}`);
  }
  function run(i) { const item = items[i]; dlg.close(); item?.run(); }
  input.addEventListener("input", paint);
  dlg.addEventListener("keydown", (e) => {
    const d = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (d) { e.preventDefault(); mark((active + d + items.length) % items.length); list.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" }); }
    else if (e.key === "Enter") { e.preventDefault(); run(active); }
  });
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  dlg.addEventListener("close", () => { dlg.remove(); open = null; }, { once: true });
  document.body.append(dlg); paint(); dlg.showModal(); input.focus();
  api.documents().then((r) => { documents = r.documents; if (open === dlg) paint(); }).catch(() => {});
}
