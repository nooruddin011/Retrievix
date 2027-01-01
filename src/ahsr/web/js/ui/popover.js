// A small glass panel attached to a button, and the dropdown built on it.
import { h, icon } from "../dom.js";

let current = null;
export const closePopover = () => current?.close();

export function openPopover(anchor, content, { onClose, cls = "", width } = {}) {
  closePopover();
  const el = h("div", { class: `popover ${cls}` }, content);
  const host = anchor.closest("dialog") || document.body;
  host.append(el);
  const place = () => {
    const a = anchor.getBoundingClientRect(), gap = 8, w = Math.min(Math.max(width || 0, a.width), innerWidth - 24);
    el.style.width = `${w}px`;
    const below = innerHeight - a.bottom - gap - 12, above = a.top - gap - 12, up = below < Math.min(el.scrollHeight, 260) && above > below;
    el.style.maxHeight = `${Math.min(360, up ? above : below)}px`;
    el.style.left = `${Math.max(12, Math.min(a.left, innerWidth - w - 12))}px`;
    el.style.top = up ? "auto" : `${a.bottom + gap}px`; el.style.bottom = up ? `${innerHeight - a.top + gap}px` : "auto";
    el.classList.toggle("up", up);
  };
  const outside = (e) => { if (!el.contains(e.target) && !anchor.contains(e.target)) close(); };
  const keys = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); anchor.focus(); } };
  function close() {
    if (current?.el !== el) return;
    current = null; el.remove(); anchor.setAttribute("aria-expanded", "false");
    removeEventListener("pointerdown", outside, true); removeEventListener("resize", place); removeEventListener("scroll", place, true); removeEventListener("hashchange", close);
    onClose?.();
  }
  el.addEventListener("keydown", keys); addEventListener("pointerdown", outside, true); addEventListener("resize", place); addEventListener("scroll", place, true); addEventListener("hashchange", close);
  anchor.setAttribute("aria-expanded", "true");
  current = { el, close, anchor }; place();
  return current;
}
export const popoverFor = (anchor) => (current?.anchor === anchor ? current : null);

/** A dropdown. options: [[value, label]]. The element has a `value`; `onChange(value)` runs when the person picks. */
export function createSelect({ label, options, value, onChange }) {
  const text = h("span"), id = `sel-${Math.random().toString(36).slice(2, 8)}`;
  const el = h("button", { type: "button", class: "btn select", role: "combobox", "aria-haspopup": "listbox", "aria-expanded": "false", "aria-label": label }, text, icon("chevron", 14));
  let active = 0;
  const paint = () => { text.textContent = options.find(([v]) => v === value)?.[1] ?? ""; };
  const set = (v, tell = false) => { value = v; paint(); if (tell) onChange?.(v); };
  function open() {
    active = Math.max(0, options.findIndex(([v]) => v === value));
    const list = h("div", { role: "listbox", id, "aria-label": label, class: "options" }, options.map(([v, name], i) => h("button", { type: "button", role: "option", id: `${id}-${i}`, tabindex: "-1", class: "option", "aria-selected": String(v === value), onclick: () => pick(i), onpointermove: () => mark(i) }, h("span", {}, name), v === value ? icon("check", 14) : null)));
    openPopover(el, list, { width: 150, onClose: () => el.removeAttribute("aria-activedescendant") });
    el.setAttribute("aria-controls", id); mark(active);
  }
  function mark(i) {
    active = (i + options.length) % options.length;
    document.getElementById(id)?.querySelectorAll(".option").forEach((n, k) => { n.classList.toggle("active", k === active); if (k === active) n.scrollIntoView({ block: "nearest" }); });
    el.setAttribute("aria-activedescendant", `${id}-${active}`);
  }
  function pick(i) { set(options[i][0], true); closePopover(); el.focus(); }
  el.addEventListener("click", () => (popoverFor(el) ? closePopover() : open()));
  el.addEventListener("keydown", (e) => {
    const isOpen = popoverFor(el);
    if (e.key === "Escape" && isOpen) { e.preventDefault(); return closePopover(); }
    if (e.key === "Tab") return closePopover();
    if (["ArrowDown", "ArrowUp"].includes(e.key)) { e.preventDefault(); return isOpen ? mark(active + (e.key === "ArrowDown" ? 1 : -1)) : open(); }
    if (isOpen && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); return pick(active); }
    if (isOpen && e.key.length === 1) { const i = options.findIndex(([, n]) => n.toLowerCase().startsWith(e.key.toLowerCase())); if (i >= 0) mark(i); }
  });
  paint();
  Object.defineProperty(el, "value", { get: () => value, set: (v) => set(v) });
  return el;
}
