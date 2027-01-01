// Everything that answers the pointer: the light on glass edges, the colour drifting behind the page, and the small
// tilt of cards. Work only happens while the pointer moves and a moment after, so an idle page costs nothing.
import { h } from "../dom.js";
import { prefs } from "../state.js";

const LIT = ".side, .hero-panel, .card, .tile, .starter, .finder-box, .composer, .answer-body, .worklog, .passages, .src-list, .doc-list ul, .chunk, .suggest-list, .map-stage, .popover, .btn, .next-chip, .seg, .theme-card, .guide";
const REACH = 150, MOST = 4;             // only the few closest edges light up

/** "full" follows the pointer, "calm" keeps only page transitions, "off" keeps nothing. The system setting wins. */
export const motion = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "off" : prefs.motion);

let aura, aimX = 0, aimY = 0, x = 0, y = 0, frame = 0, lit = new Set();
const listeners = new Set();

/** Calls fn(x, y) on every animated frame while the pointer is settling. Returns a function that stops it. */
export function onPointer(fn) { listeners.add(fn); return () => listeners.delete(fn); }

function light() {
  const near = [];
  for (const el of document.querySelectorAll(LIT)) {                       // measure first, write after: one layout per frame
    const r = el.getBoundingClientRect();
    if (!r.width || r.bottom < 0 || r.top > innerHeight) continue;
    const d = Math.hypot(Math.max(r.left - x, 0, x - r.right), Math.max(r.top - y, 0, y - r.bottom));
    if (d < REACH) near.push([el, r, d]);
  }
  near.sort((a, b) => a[2] - b[2] || a[1].width * a[1].height - b[1].width * b[1].height); near.length = Math.min(near.length, MOST);
  const now = new Set();
  for (const [el, r, d] of near) {
    now.add(el);
    el.style.setProperty("--mx", `${x - r.left}px`); el.style.setProperty("--my", `${y - r.top}px`); el.style.setProperty("--lit", (1 - d / REACH).toFixed(3));
    if (el.dataset.tilt !== undefined) {
      const inside = d === 0, px = (x - r.left) / r.width - .5, py = (y - r.top) / r.height - .5;
      el.style.setProperty("--rx", inside ? `${(-py * 5).toFixed(2)}deg` : "0deg"); el.style.setProperty("--ry", inside ? `${(px * 5).toFixed(2)}deg` : "0deg");
    }
  }
  for (const el of lit) if (!now.has(el)) { el.style.setProperty("--lit", "0"); el.style.setProperty("--rx", "0deg"); el.style.setProperty("--ry", "0deg"); }
  lit = now;
}

function step() {
  x += (aimX - x) * .16; y += (aimY - y) * .16;
  const dx = x / innerWidth - .5, dy = y / innerHeight - .5;
  const [a, b, c, follow] = aura.children;
  a.style.transform = `translate3d(${dx * -70}px, ${dy * -50}px, 0)`;
  b.style.transform = `translate3d(${dx * 90}px, ${dy * 60}px, 0)`;
  c.style.transform = `translate3d(${dx * -40}px, ${dy * 80}px, 0)`;
  follow.style.transform = `translate3d(${x}px, ${y}px, 0)`;
  light();
  for (const fn of listeners) fn(x, y);
  frame = Math.hypot(aimX - x, aimY - y) > .4 ? requestAnimationFrame(step) : 0;
}
const kick = () => { frame ||= requestAnimationFrame(step); };

function clearLight() { for (const el of lit) { el.style.setProperty("--lit", "0"); el.style.setProperty("--rx", "0deg"); el.style.setProperty("--ry", "0deg"); } lit = new Set(); }

export function startMotion() {
  aura = h("div", { id: "aura", "aria-hidden": "true" }, h("i"), h("i"), h("i"), h("i", { class: "follow" }));
  x = aimX = innerWidth * .7; y = aimY = innerHeight * .2;
  document.body.prepend(aura);
  addEventListener("pointermove", (e) => { if (e.pointerType === "touch" || motion() !== "full") return; aimX = e.clientX; aimY = e.clientY; kick(); }, { passive: true });
  document.documentElement.addEventListener("pointerleave", clearLight);
  addEventListener("scroll", () => { if (lit.size) kick(); }, { passive: true });
  kick();
}

/** Bring in a container's children one after another. */
export function reveal(el) {
  if (motion() === "off" || !el) return el;
  [...el.children].forEach((kid, i) => kid.style.setProperty("--i", Math.min(i, 9)));
  el.classList.remove("reveal"); void el.offsetWidth; el.classList.add("reveal");
  return el;
}

/** Count a figure up to its value. Text such as "–" is simply shown. */
export function countUp(node, value, suffix = "") {
  if (typeof value !== "number" || motion() === "off" || value === 0) { node.textContent = `${typeof value === "number" ? value.toLocaleString() : value}${suffix}`; return node; }
  const t0 = performance.now();
  const tick = (t) => {
    const k = Math.min(1, Math.max(0, (t - t0) / 700));
    node.textContent = `${Math.round(value * (1 - (1 - k) ** 3)).toLocaleString()}${suffix}`;
    if (k < 1) requestAnimationFrame(tick);
  };
  node.textContent = `0${suffix}`; requestAnimationFrame(tick);
  return node;
}
