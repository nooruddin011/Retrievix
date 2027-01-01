// The question box used on Home and in Chat: grows with the text and shows, live, how the router reads it.
import { api } from "../api.js";
import { debounce, h, icon } from "../dom.js";
import { createBalance } from "./balance.js";
import { toast } from "./feedback.js";
import { refract } from "./glass.js";

export function createComposer(ctx, { onSubmit, placeholder = "Ask your documents", lens = false }) {
  let seq = 0;
  const input = h("textarea", { class: "q-input", rows: 1, placeholder, "aria-label": "Your question", spellcheck: "false", autocomplete: "off" });
  const send = h("button", { type: "submit", class: "send", "aria-label": "Ask" }, icon("up", 18));
  const balance = createBalance({ compact: true });
  const el = h("form", { class: "composer", onsubmit: (e) => { e.preventDefault(); submit(); } }, h("div", { class: "composer-row" }, input, send), balance.el);
  balance.el.hidden = true;

  const size = () => { input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 180)}px`; };
  const read = debounce(async () => {
    const q = input.value.trim(), id = ++seq;
    balance.el.hidden = q.length < 3;
    if (q.length < 3) return;
    try { const r = await api.route(q); if (id === seq) balance.set(r); } catch { /* a nicety: never nag */ }
  }, 180);
  function submit() {
    const q = input.value.trim(), max = ctx.health().max_query_chars || 2000;
    if (!q) return input.focus();
    if (q.length > max) return toast(`That’s longer than the ${max}-character limit.`, { kind: "error" });
    if (onSubmit(q) === false) return;
    input.value = ""; read.cancel(); seq++; balance.el.hidden = true; size();
  }
  input.addEventListener("input", () => { size(); read(); });
  input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); } });
  if (lens) refract(el, { radius: 28, band: 22, strength: 54 });
  return { el, focus: () => input.focus({ preventScroll: true }), busy(v) { send.disabled = v; el.classList.toggle("busy", v); } };
}
