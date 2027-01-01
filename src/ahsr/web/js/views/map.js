import { api } from "../api.js";
import { h, icon, mount, plural } from "../dom.js";
import { buildHash } from "../router.js";
import { crumbs } from "../ui/passage.js";
import { guide, problem, skeleton, toast } from "../ui/feedback.js";
import { drawMap, project } from "../ui/mapcanvas.js";
import { motion, reveal } from "../ui/motion.js";

const shorten = (t, n = 220) => (t.length <= n ? t : `${t.slice(0, t.lastIndexOf(" ", n))}…`);

export function MapView(ctx) {
  let map = null, growing = false, docs = [], hover = -1, selected = -1, focus = "", spot = null, frame = 0, grow = 1, view = { zoom: 1, dx: 0, dy: 0 }, seq = 0;
  const canvas = h("canvas", { class: "map-canvas", role: "img", "aria-label": "Map of passages by meaning. The same documents are listed below." });
  const input = h("input", { class: "field", placeholder: "See where a question lands", "aria-label": "Question to place on the map", spellcheck: "false" });
  const clearBtn = h("button", { type: "button", class: "icon-btn sm", "aria-label": "Clear question", hidden: true, onclick: () => { spot = null; input.value = ""; clearBtn.hidden = true; selected = -1; card(); draw(); } }, icon("x", 14));
  const form = h("form", { class: "map-ask", onsubmit: (e) => { e.preventDefault(); locate(input.value.trim()); } }, icon("search", 16), input, clearBtn);
  const zoomBy = (f, x = canvas.clientWidth / 2, y = canvas.clientHeight / 2) => {
    const z = Math.min(8, Math.max(.6, view.zoom * f)), k = z / view.zoom, cx = x - canvas.clientWidth / 2, cy = y - canvas.clientHeight / 2;
    view = { zoom: z, dx: cx - (cx - view.dx) * k, dy: cy - (cy - view.dy) * k }; draw();
  };
  const btn = (ic, label, fn) => h("button", { type: "button", class: "icon-btn", "aria-label": label, title: label, onclick: fn }, icon(ic, 16));
  const zoom = h("div", { class: "map-zoom" }, btn("plus", "Zoom in", () => zoomBy(1.4)), btn("minus", "Zoom out", () => zoomBy(1 / 1.4)), btn("refresh", "Reset view", () => { view = { zoom: 1, dx: 0, dy: 0 }; draw(); }));
  const info = h("aside", { class: "map-info", hidden: true, "aria-live": "polite" }), stage = h("div", { class: "map-stage" }, canvas, form, zoom, info), summary = h("p", { class: "lede" }), list = h("div", { class: "map-docs" }), body = h("div", {}, stage, list);
  const el = h("section", { class: "view view-map" }, h("header", { class: "view-head" }, h("div", {}, h("h1", {}, "Knowledge map"), summary)), body);

  function draw() { if (growing) return; cancelAnimationFrame(frame); frame = requestAnimationFrame(() => map && drawMap(canvas, map, { view, grow, hover, selected, focus, spot, docs })); }
  function enter() {
    if (motion() === "off") { grow = 1; return draw(); }
    const t0 = performance.now(), step = (t) => { const k = Math.min(1, (t - t0) / 700); grow = 1 - (1 - k) ** 3; drawMap(canvas, map, { view, grow, docs }); if (k < 1) frame = requestAnimationFrame(step); else { growing = false; draw(); } };
    growing = true; cancelAnimationFrame(frame); frame = requestAnimationFrame(step);          // a resize must not cut this short
  }
  const nearest = (e) => {
    const r = canvas.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top; let best = -1, d = 20;
    map?.points.forEach((p, i) => { const [px, py] = project(p.x, p.y, canvas.clientWidth, canvas.clientHeight, view), k = Math.hypot(px - x, py - y); if (k < d) { d = k; best = i; } });
    return best;
  };
  function card() {
    const p = map?.points[selected >= 0 ? selected : hover];
    info.hidden = !p; if (!p) return;
    mount(info, h("span", { class: "src-file" }, p.source), h("h3", {}, crumbs(p.section || p.source)), h("p", {}, shorten(p.text.replace(p.section, "").trim())), h("div", { class: "head-actions" }, h("a", { class: "btn sm", href: buildHash("library", { rest: p.source }) }, "Open document"), h("a", { class: "btn sm", href: buildHash("chat", { params: { new: 1, doc: p.source } }) }, "Ask about it")));
  }
  let drag = null;
  canvas.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, dx: view.dx, dy: view.dy, moved: false }; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener("pointermove", (e) => {
    if (drag) { const x = e.clientX - drag.x, y = e.clientY - drag.y; if (Math.hypot(x, y) > 4) drag.moved = true; if (drag.moved) { view = { ...view, dx: drag.dx + x, dy: drag.dy + y }; draw(); } return; }
    const i = nearest(e); if (i !== hover) { hover = i; canvas.classList.toggle("over", i >= 0); card(); draw(); }
  });
  canvas.addEventListener("pointerup", (e) => { if (drag && !drag.moved) { selected = nearest(e); card(); draw(); } drag = null; });
  canvas.addEventListener("pointercancel", () => { drag = null; });
  canvas.addEventListener("pointerleave", () => { if (hover >= 0) { hover = -1; card(); draw(); } });
  canvas.addEventListener("wheel", (e) => { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); const r = canvas.getBoundingClientRect(); zoomBy(Math.exp(-e.deltaY / 300), e.clientX - r.left, e.clientY - r.top); }, { passive: false });
  new ResizeObserver(draw).observe(canvas);
  new MutationObserver(draw).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "data-accent"] });

  async function locate(q) {
    if (!q) return;
    try { spot = await api.locate(q); } catch (e) { return toast(e.friendly || "Couldn’t place that question.", { kind: "error" }); }
    clearBtn.hidden = false; focus = ""; view = { zoom: 1, dx: 0, dy: 0 }; selected = map.points.findIndex((p) => p.id === spot.hits[0]?.id); card(); draw();
  }
  async function load() {
    const id = ++seq;
    if (!map) mount(body, skeleton(6));
    try { const [m, d] = await Promise.all([api.map(), api.documents()]); if (id !== seq) return; map = m; const names = new Map(d.documents.map((x) => [x.path, x.title])); const count = new Map(); map.points.forEach((p) => count.set(p.source, (count.get(p.source) || 0) + 1)); docs = [...count].map(([source, n]) => ({ source, n, title: names.get(source) || source })).sort((a, b) => b.n - a.n); }
    catch (e) { if (id === seq) { map = null; summary.textContent = ""; mount(body, problem(e, { title: "The map isn’t ready", retry: load })); } return; }
    hover = selected = -1; spot = null; input.value = ""; clearBtn.hidden = true; card();
    summary.textContent = map.points.length ? "Each dot is a passage. Passages about similar things sit near each other, and lines join the closest matches." : "";
    if (!map.points.length) return reveal(mount(body, guide({ title: "See how your documents connect", body: "The map places every passage by what it’s about, so related topics end up close together.",
      steps: ["Add a few documents to the library.", "Come back here: each passage becomes a dot.", "Type a question to see which passages sit closest to it."], actions: [h("a", { class: "btn primary", href: "#/library" }, "Add documents")] })));
    mount(body, stage, list);
    mount(list, h("h2", { class: "block-title" }, `${plural(docs.length, "document")} on the map${map.shown < map.total ? `, showing ${map.shown} of ${map.total} passages` : ""}`),
      h("ul", { class: "rows card" }, docs.map((d) => h("li", { onmouseenter: () => { focus = d.source; draw(); }, onmouseleave: () => { focus = ""; draw(); } }, h("a", { href: buildHash("library", { rest: d.source }), onfocus: () => { focus = d.source; draw(); }, onblur: () => { focus = ""; draw(); } }, h("span", { class: "row-main" }, d.title), h("span", { class: "row-note" }, plural(d.n, "passage")))))));
    enter();
  }
  return { el, async show({ q }) { document.title = `Knowledge map · ${ctx.health().app_name || "Retrievix"}`; await load(); if (q && map) { input.value = q; locate(q); } } };
}
