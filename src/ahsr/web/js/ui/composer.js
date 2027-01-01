// The question box in Chat: grows with the text, shows live how the router reads it, and can be limited to some documents.
import { api } from "../api.js";
import { debounce, h, icon, mount } from "../dom.js";
import { prefs } from "../state.js";
import { createBalance } from "./balance.js";
import { openDocPicker, scopeLabel } from "./docpicker.js";
import { toast } from "./feedback.js";
import { refract } from "./glass.js";
import { closePopover, popoverFor } from "./popover.js";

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
    mount(pick, h("span", {}, scope.length ? `Only ${scopeLabel(scope)}` : "All documents"), icon("chevron", 13));
    pick.classList.toggle("on", scope.length > 0); pick.setAttribute("aria-label", `Look in: ${pick.textContent}`);
  }
  const choose = () => openDocPicker(pick, { value: scope, collections: true, note: "Answers will only use what you tick.", onChange: (v) => { scope = v; paintScope(); },
    action: { label: "Use all", run: (_, set) => { scope = []; set([]); paintScope(); } } });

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
