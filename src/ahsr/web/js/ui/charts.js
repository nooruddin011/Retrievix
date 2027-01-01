// One small column chart, drawn as SVG, with a tooltip for pointer and keyboard and a table twin.
import { h, plural } from "../dom.js";

const DAY = 86400000;
const midnight = (t) => { const d = new Date(t); d.setHours(0, 0, 0, 0); return d.getTime(); };

/** Count timestamps (seconds) per local day, oldest first, including empty days. */
export function perDay(seconds, days, now = Date.now()) {
  const out = [], index = new Map(), today = new Date(midnight(now));
  for (let i = days - 1; i >= 0; i--) {
    const t = new Date(today.getFullYear(), today.getMonth(), today.getDate() - i).getTime();     // safe across clock changes
    index.set(t, out.length); out.push({ t, n: 0 });
  }
  for (const s of seconds) { const i = index.get(midnight(s * 1000)); if (i !== undefined) out[i].n++; }
  return out;
}

/** A round axis maximum and its step, so there are at most four gridlines. */
export function niceMax(max) {
  for (let p = 1; ; p *= 10) for (const m of [1, 2, 5]) if (m * p * 4 >= max) return { step: m * p, max: Math.max(1, Math.ceil(max / (m * p))) * m * p };
}

/** A share as a ring, for a tile that already says the number. */
export function ring(share, size = 56) {
  const r = 24, c = 2 * Math.PI * r;
  const arc = h("circle", { class: "ring-arc", cx: 28, cy: 28, r, "stroke-dasharray": `${Math.max(0, Math.min(1, share)) * c} ${c}`, transform: "rotate(-90 28 28)" });
  arc.style.setProperty("--len", c);
  return h("svg", { class: "ring", viewBox: "0 0 56 56", width: size, height: size, "aria-hidden": "true" }, h("circle", { class: "ring-track", cx: 28, cy: 28, r }), share > 0 ? arc : null);
}

/** Seven small columns beside a figure. The exact numbers are on Insights. */
export function spark(data) {
  const max = Math.max(...data.map((d) => d.n), 1);
  return h("svg", { class: "spark", viewBox: `0 0 ${data.length * 10 - 4} 36`, width: data.length * 10 - 4, height: 36, "aria-hidden": "true" },
    data.map((d, i) => { const hgt = d.n ? Math.max(4, (d.n / max) * 34) : 2; return h("rect", { class: d.n ? "on" : "", x: i * 10, y: 36 - hgt, width: 6, height: hgt, rx: d.n ? 2 : 1 }); }));
}

const label = (t) => new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });

export function dayChart(data, unit = "question") {
  const W = 760, H = 220, L = 34, B = 26, TOP = 12, { max, step } = niceMax(Math.max(...data.map((d) => d.n), 1));
  const band = (W - L) / data.length, bar = Math.min(24, Math.max(2, band - 2)), y = (n) => TOP + (H - TOP - B) * (1 - n / max);
  const tip = h("div", { class: "chart-tip", hidden: true });
  const grid = [];
  for (let n = 0; n <= max; n += step) grid.push(h("line", { class: "grid", x1: L, x2: W, y1: y(n), y2: y(n) }), h("text", { class: "tick", x: L - 8, y: y(n) + 4, "text-anchor": "end" }, n));
  const every = Math.ceil(data.length / 7);
  const ticks = data.map((d, i) => ((data.length - 1 - i) % every ? null : h("text", { class: "tick", x: L + band * (i + .5), y: H - 6, "text-anchor": i === data.length - 1 ? "end" : "middle", dx: i === data.length - 1 ? band / 2 : 0 }, label(d.t))));
  const show = (d, i) => { tip.hidden = false; tip.replaceChildren(h("strong", {}, plural(d.n, unit)), h("span", {}, label(d.t))); tip.style.left = `${Math.min(94, Math.max(8, ((L + band * (i + .5)) / W) * 100))}%`; tip.style.top = `${(y(d.n) / H) * 100}%`; };
  const hide = () => { tip.hidden = true; };
  const cols = data.map((d, i) => {
    const x = L + band * i + (band - bar) / 2, top = y(d.n), base = y(0), r = Math.min(4, bar / 2, base - top);
    return h("g", { class: "col-hit", tabindex: d.n ? 0 : null, role: "img", "aria-label": `${label(d.t)}: ${plural(d.n, unit)}`, onmouseenter: () => show(d, i), onmouseleave: hide, onfocus: () => show(d, i), onblur: hide },
      h("rect", { x: L + band * i, y: TOP, width: band, height: H - TOP - B, fill: "transparent" }),
      d.n ? h("path", { class: "col-bar", style: { "--i": Math.min(i, 30) }, d: `M${x} ${base}V${top + r}Q${x} ${top} ${x + r} ${top}H${x + bar - r}Q${x + bar} ${top} ${x + bar} ${top + r}V${base}Z` }) : null);
  });
  return h("div", { class: "chart" }, h("div", { class: "chart-plot" }, h("svg", { viewBox: `0 0 ${W} ${H}`, role: "group", "aria-label": `${unit}s per day` }, grid, ticks, cols), tip),
    h("details", { class: "as-table" }, h("summary", {}, "Show as table"), h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Day"), h("th", {}, "Questions"))),
      h("tbody", {}, data.filter((d) => d.n).map((d) => h("tr", {}, h("td", {}, label(d.t)), h("td", {}, d.n)))))));
}
