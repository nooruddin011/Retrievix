// The question box in Chat: grows with the text, shows live how the router reads it, and can be limited to some documents.
import { api } from "../api.js";
import { debounce, h, icon, mount, plural } from "../dom.js";
import { prefs } from "../state.js";
import { createBalance } from "./balance.js";
import { toast } from "./feedback.js";
import { refract } from "./glass.js";
import { closePopover, openPopover, popoverFor } from "./popover.js";

export function createComposer(ctx, { onSubmit, onStop, placeholder = "Ask your documents" }) {
  let seq = 0, working = false, scope = [];
  const input = h("textarea", { class: "q-input", rows: 1, placeholder, "aria-label": "Your question", spellcheck: "false", autocomplete: "off" });
  const send = h("button", { type: "submit", class: "send" });
  const pick = h("button", { type: "button", class: "scope-btn", "aria-haspopup": "dialog", "aria-expanded": "false", onclick: () => (popoverFor(pick) ? closePopover() : choose()) });
  const balance = createBalance({ compact: true });
  const el = h("form", { class: "composer", onsubmit: (e) => { e.preventDefault(); working ? onStop() : submit(); } }, input, h("div", { class: "composer-row" }, pick, balance.el, send));

  const size = () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 180)}px`; };
  const hush = (v) => { balance.el.classList.toggle("quiet", v); };
  const read = debounce(async () => {
    const q = input.value.trim(), id = ++seq;
    if (q.length < 3) return hush(true);
    try { const r = await api.route(q); if (id === seq) { balance.set(r); hush(false); } } catch { /* a nicety: never nag */ }
  }, 180);
  function paintSend() { mount(send, icon(working ? "stop" : "up", 18)); send.setAttribute("aria-label", working ? "Stop" : "Ask"); send.title = working ? "Stop" : "Ask"; el.classList.toggle("busy", working); }
  function submit() {
    const q = input.value.trim(), max = ctx.health().max_query_chars || 2000;
    if (!q) return input.focus();
    if (q.length > max) return toast(`That’s longer than the ${max}-character limit.`, { kind: "error" });
    if (onSubmit(q) === false) return;
    input.value = ""; read.cancel(); seq++; hush(true); size();
  }

  // ---- which documents to look in ------------------------------------------------------------
  function paintScope() {
    mount(pick, h("span", {}, !scope.length ? "All documents" : scope.length === 1 ? `Only ${scope[0].split("/").pop()}` : plural(scope.length, "document")), icon("chevron", 13));
    pick.classList.toggle("on", scope.length > 0); pick.setAttribute("aria-label", `Look in: ${pick.textContent}`);
  }
  async function choose() {
    const filter = h("input", { class: "pop-filter", placeholder: "Find a document", "aria-label": "Find a document", spellcheck: "false" }), list = h("div", { class: "options" }, h("p", { class: "pop-note" }, "Loading…"));
    const foot = h("div", { class: "pop-foot" }, h("span", { class: "pop-note" }, "Answers will only use what you tick."), h("button", { type: "button", class: "link-btn", onclick: () => { scope = []; paint(); paintScope(); } }, "Use all"));
    openPopover(pick, [filter, list, foot], { width: 340, cls: "picker" });
    if (matchMedia("(hover: hover)").matches) filter.focus();
    let docs = [];
    const paint = () => {
      const q = filter.value.trim().toLowerCase(), shown = docs.filter((d) => `${d.title} ${d.path}`.toLowerCase().includes(q));
      mount(list, shown.length ? shown.map((d) => h("label", { class: "option" }, h("input", { type: "checkbox", checked: scope.includes(d.path), onchange: (e) => { scope = e.target.checked ? [...scope, d.path] : scope.filter((p) => p !== d.path); paintScope(); } }), h("span", {}, d.title))) : h("p", { class: "pop-note" }, docs.length ? "No document with that name." : "Your library is empty."));
    };
    filter.addEventListener("input", paint);
    filter.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
    try { docs = (await api.documents()).documents; paint(); dispatchEvent(new Event("resize")); } catch (e) { mount(list, h("p", { class: "pop-note" }, e.friendly || "Couldn’t load the documents.")); }
  }

  input.addEventListener("input", () => { size(); read(); });
  input.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.isComposing) return;
    const mod = e.ctrlKey || e.metaKey;
    if (prefs.sendKey === "mod" ? mod : !e.shiftKey) { e.preventDefault(); if (!working) submit(); }
  });
  refract(el, { radius: 28, band: 22, strength: 54 });
  paintSend(); paintScope(); hush(true);
  return {
    el, focus: () => input.focus({ preventScroll: true }), scope: () => [...scope],
    setScope(paths) { scope = [...paths]; paintScope(); },
    setText(text) { input.value = text; size(); read(); input.focus(); input.setSelectionRange(text.length, text.length); },
    busy(v) { working = v; paintSend(); },
  };
}
