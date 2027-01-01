// Draws the knowledge map. Shared by the full map and the preview on Home.
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** Map coordinates (-1..1) to canvas pixels for a given view. */
export function project(x, y, w, h, view = {}) {
  const { zoom = 1, dx = 0, dy = 0, pad = 64 } = view;
  return [w / 2 + x * (w / 2 - pad) * zoom + dx, h / 2 - y * (h / 2 - pad) * zoom + dy];
}

export function drawMap(canvas, map, { mini = false, view = {}, grow = 1, hover = -1, selected = -1, focus = "", spot = null, docs = [] } = {}) {
  const w = canvas.clientWidth, h = canvas.clientHeight, ratio = Math.min(devicePixelRatio || 1, 2);
  if (!w || !h) return;
  if (canvas.width !== Math.round(w * ratio)) canvas.width = Math.round(w * ratio);
  if (canvas.height !== Math.round(h * ratio)) canvas.height = Math.round(h * ratio);
  const g = canvas.getContext("2d"), v = mini ? { pad: 22 } : view, ink = css("--ink"), paper = css("--solid"), tint = css("--accent-viz"), amber = css("--accent-2");
  g.setTransform(ratio, 0, 0, ratio, 0, 0); g.clearRect(0, 0, w, h);
  const at = map.points.map((p) => project(p.x * grow, p.y * grow, w, h, v)), hits = new Set(spot?.hits.map((x) => x.id));
  const dim = (p) => (focus && p.source !== focus) || (spot && !hits.has(p.id));

  g.lineWidth = 1; g.strokeStyle = ink;
  for (const [a, b, s] of map.links) {
    const lit = hover === a || hover === b || selected === a || selected === b;
    g.globalAlpha = lit ? .6 : (dim(map.points[a]) || dim(map.points[b]) ? .05 : .08 + .2 * Math.max(0, s));
    g.beginPath(); g.moveTo(...at[a]); g.lineTo(...at[b]); g.stroke();
  }
  if (spot) {
    const [sx, sy] = project(spot.x * grow, spot.y * grow, w, h, v);
    g.strokeStyle = amber; g.globalAlpha = .85; g.lineWidth = 1.5;
    map.points.forEach((p, i) => { if (hits.has(p.id)) { g.beginPath(); g.moveTo(sx, sy); g.lineTo(...at[i]); g.stroke(); } });
  }
  map.points.forEach((p, i) => {
    const big = i === hover || i === selected;
    if (!dim(p) && !mini) { g.globalAlpha = .15; g.fillStyle = tint; g.beginPath(); g.arc(...at[i], big ? 20 : 13, 0, 7); g.fill(); }
    const r = mini ? 3.5 : big ? 9 : hits.has(p.id) ? 7.5 : 6;
    g.globalAlpha = 1; g.fillStyle = paper; g.beginPath(); g.arc(...at[i], r + 2, 0, 7); g.fill();
    g.globalAlpha = dim(p) && !big ? .25 : 1; g.fillStyle = tint; g.beginPath(); g.arc(...at[i], r, 0, 7); g.fill();
  });
  if (spot) {
    const [sx, sy] = project(spot.x * grow, spot.y * grow, w, h, v);
    g.globalAlpha = .22; g.fillStyle = amber; g.beginPath(); g.arc(sx, sy, 20, 0, 7); g.fill();
    g.globalAlpha = 1; g.fillStyle = paper; g.beginPath(); g.arc(sx, sy, 10, 0, 7); g.fill(); g.fillStyle = amber; g.beginPath(); g.arc(sx, sy, 7, 0, 7); g.fill();
  }
  if (mini || grow < 1) { g.globalAlpha = 1; return; }
  // document names beside their most central passage; one that would cover another is left to hover
  g.font = `600 13px ${css("--font-ui")}`; g.textAlign = "center"; g.textBaseline = "middle";
  const placed = [];
  for (const d of docs) {
    const mine = at.filter((_, i) => map.points[i].source === d.source), mid = [0, 1].map((k) => mine.reduce((a, p) => a + p[k], 0) / mine.length);
    const [cx, cy] = mine.reduce((a, p) => (Math.hypot(p[0] - mid[0], p[1] - mid[1]) < Math.hypot(a[0] - mid[0], a[1] - mid[1]) ? p : a));       // beside a real dot
    const tw = g.measureText(d.title).width, xAt = (y) => Math.max(tw / 2 + 10, Math.min(w - tw / 2 - (y < 150 ? 72 : 10), cx));       // clear of the zoom buttons
    const y = [cy - 20, cy + 22, cy - 40, cy + 42].find((c) => c > 74 && c < h - 12 && !placed.some((o) => Math.abs(o[0] - xAt(c)) < (o[2] + tw) / 2 + 10 && Math.abs(o[1] - c) < 20));
    if (y === undefined) continue;
    const x = xAt(y); placed.push([x, y, tw]);
    g.globalAlpha = focus && focus !== d.source ? .3 : 1; g.lineWidth = 4; g.lineJoin = "round"; g.strokeStyle = paper; g.strokeText(d.title, x, y); g.fillStyle = ink; g.fillText(d.title, x, y);
  }
  g.globalAlpha = 1;
}
