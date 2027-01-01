// Home's picture: the passages of the library as a loose net that leans towards the pointer.
import { h } from "../dom.js";
import { buildHash, navigate } from "../router.js";
import { motion, onPointer } from "./motion.js";

const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function createConstellation() {
  const canvas = h("canvas", { class: "net", "aria-hidden": "true" }), tip = h("span", { class: "net-tip", hidden: true });
  const el = h("div", { class: "net-wrap" }, canvas, tip);
  let map = null, nodes = [], spots = [], px = null, py = null, start = 0, raf = 0, hot = -1, colors = null;

  const readColors = () => { colors = { a: css("--accent-viz"), b: css("--accent-2"), line: css("--ink"), paper: css("--solid") }; };
  function layout() {
    const w = canvas.clientWidth, hgt = canvas.clientHeight, pad = 34;
    nodes = map.points.map((p, i) => ({ x: w / 2 + p.x * (w / 2 - pad), y: hgt / 2 - p.y * (hgt / 2 - pad), depth: .5 + ((i * 37) % 50) / 50 }));
  }
  function draw(now) {
    raf = 0;
    if (!map || !el.isConnected || !canvas.clientWidth) return;
    const w = canvas.clientWidth, hgt = canvas.clientHeight, ratio = Math.min(devicePixelRatio || 1, 2), g = canvas.getContext("2d");
    if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(hgt * ratio)) { canvas.width = Math.round(w * ratio); canvas.height = Math.round(hgt * ratio); layout(); }
    if (!colors) readColors();
    const k = motion() === "off" ? 1 : Math.min(1, (now - start) / 1100), grow = 1 - (1 - k) ** 4;
    const inside = px !== null, lx = inside ? px - w / 2 : 0, ly = inside ? py - hgt / 2 : 0;
    const at = nodes.map((n) => {
      let x = w / 2 + (n.x - w / 2) * grow + lx * .035 * n.depth, y = hgt / 2 + (n.y - hgt / 2) * grow + ly * .035 * n.depth;
      if (inside) { const dx = px - x, dy = py - y, d = Math.hypot(dx, dy); if (d < 130 && d > 1) { const pull = (1 - d / 130) * 10; x += (dx / d) * pull; y += (dy / d) * pull; } }
      return [x, y];
    });
    spots = at; hot = -1; let best = 26;
    if (inside) at.forEach(([x, y], i) => { const d = Math.hypot(px - x, py - y); if (d < best) { best = d; hot = i; } });
    g.setTransform(ratio, 0, 0, ratio, 0, 0); g.clearRect(0, 0, w, hgt);
    for (const [a, b] of map.links) {
      const near = inside ? Math.max(0, 1 - Math.hypot((at[a][0] + at[b][0]) / 2 - px, (at[a][1] + at[b][1]) / 2 - py) / 190) : 0, lit = a === hot || b === hot;
      g.strokeStyle = lit ? colors.b : near ? colors.a : colors.line; g.globalAlpha = (lit ? .9 : .13 + near * .5) * grow; g.lineWidth = lit ? 1.6 : 1;
      g.beginPath(); g.moveTo(...at[a]); g.lineTo(...at[b]); g.stroke();
    }
    at.forEach(([x, y], i) => {
      const r = (i === hot ? 7.5 : 3.6 + nodes[i].depth * 1.8) * grow, color = i === hot ? colors.b : colors.a;
      g.fillStyle = color; g.globalAlpha = .16; g.beginPath(); g.arc(x, y, r * 2.4, 0, 7); g.fill();
      g.globalAlpha = 1; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill();
    });
    g.globalAlpha = 1;
    tip.hidden = hot < 0; canvas.classList.toggle("over", hot >= 0);
    if (hot >= 0) {
      const p = map.points[hot];
      tip.textContent = (p.section || p.source).split(" > ").pop();
      tip.style.left = `${Math.min(w - 90, Math.max(90, at[hot][0]))}px`; tip.style.top = `${at[hot][1] < 50 ? at[hot][1] + 34 : at[hot][1] - 16}px`;
    }
    if (k < 1) raf = requestAnimationFrame(draw);
  }
  const kick = () => { raf ||= requestAnimationFrame(draw); };
  onPointer((x, y) => {                                          // one listener for the life of the app: Home is built once
    if (!el.isConnected || !map) return;
    const r = canvas.getBoundingClientRect(), on = x > r.left && x < r.right && y > r.top && y < r.bottom;
    if (!on && px === null) return;
    px = on ? x - r.left : null; py = on ? y - r.top : null; kick();
  });
  canvas.addEventListener("click", (e) => {                       // worked out from the click itself, so a tap works without a pointer
    const r = canvas.getBoundingClientRect(); let pick = -1, best = 28;
    spots.forEach(([x, y], i) => { const d = Math.hypot(e.clientX - r.left - x, e.clientY - r.top - y); if (d < best) { best = d; pick = i; } });
    if (pick >= 0) navigate(buildHash("library", { rest: map.points[pick].source }));
  });
  new ResizeObserver(() => { if (map) { layout(); kick(); } }).observe(canvas);
  new MutationObserver(() => { colors = null; kick(); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-accent"] });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { colors = null; kick(); });
  return { el, set(m) { map = m?.points.length ? m : null; el.hidden = !map; if (!map) return; start = performance.now(); layout(); kick(); } };
}
