// Two things CSS can't do alone: bend what is behind a floating bar near its edge, and slide the selected pill.

const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs) => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };

/** Red/green encode how far each pixel looks inwards: nothing in the middle, more towards the rounded edge. */
function lensMap(w, h, radius, band) {
  const canvas = Object.assign(document.createElement("canvas"), { width: w, height: h }), g = canvas.getContext("2d");
  const img = g.createImageData(w, h), r = Math.min(radius, w / 2, h / 2);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const px = x + .5 - w / 2, py = y + .5 - h / 2;
    const dx = Math.abs(px) - (w / 2 - r), dy = Math.abs(py) - (h / 2 - r);
    const ox = Math.max(dx, 0), oy = Math.max(dy, 0), len = Math.hypot(ox, oy);
    const inside = r - len - Math.min(Math.max(dx, dy), 0);              // distance to the edge
    const t = Math.max(0, 1 - inside / band), pull = t * t;
    const nx = len ? ox / len : dx > dy ? 1 : 0, ny = len ? oy / len : dx > dy ? 0 : 1;
    const i = (y * w + x) * 4;
    img.data[i] = 128 - 127 * pull * nx * Math.sign(px);
    img.data[i + 1] = 128 - 127 * pull * ny * Math.sign(py);
    img.data[i + 2] = 128; img.data[i + 3] = 255;
  }
  g.putImageData(img, 0, 0);
  return canvas.toDataURL();
}

/** Only Chromium applies SVG filters to a backdrop. Elsewhere the plain blur in glass.css stays in place. */
const canRefract = () => Boolean(navigator.userAgentData?.brands?.some((b) => b.brand === "Chromium"))
  && !matchMedia("(prefers-reduced-transparency: reduce)").matches;

let lenses = 0;
export function refract(el, { radius = 30, band = 20, strength = 46 } = {}) {
  if (!canRefract()) return;
  const id = `glass-lens-${++lenses}`;
  const image = svg("feImage", { x: 0, y: 0, preserveAspectRatio: "none", result: "lens" });
  const filter = svg("filter", { id, x: 0, y: 0, filterUnits: "userSpaceOnUse", primitiveUnits: "userSpaceOnUse", "color-interpolation-filters": "sRGB" });
  filter.append(image, svg("feGaussianBlur", { in: "SourceGraphic", stdDeviation: 11, result: "soft" }),
    svg("feDisplacementMap", { in: "soft", in2: "lens", scale: strength, xChannelSelector: "R", yChannelSelector: "G", result: "bent" }),
    svg("feColorMatrix", { in: "bent", type: "saturate", values: 1.6 }));
  const host = svg("svg", { width: 0, height: 0, class: "lens-defs", "aria-hidden": "true" });
  host.append(filter);
  document.body.append(host);
  let size = "";
  new ResizeObserver(() => {
    const w = Math.round(el.offsetWidth), h = Math.round(el.offsetHeight);
    if (!w || !h || size === `${w}x${h}`) return;
    size = `${w}x${h}`;
    for (const n of [filter, image]) { n.setAttribute("width", w); n.setAttribute("height", h); }
    image.setAttribute("href", lensMap(w, h, radius, band));
    el.style.setProperty("--lens", `url(#${id})`);
  }).observe(el);
}

/** Keeps a pill (the container's ::before) behind whichever child matches `selected`. */
export function slidingPill(container, selected) {
  const place = () => {
    const on = container.querySelector(selected);
    container.toggleAttribute("data-pill", Boolean(on?.offsetWidth));
    if (!on?.offsetWidth) return;
    for (const [k, v] of [["x", on.offsetLeft], ["y", on.offsetTop], ["w", on.offsetWidth], ["h", on.offsetHeight]]) container.style.setProperty(`--pill-${k}`, `${v}px`);
  };
  new ResizeObserver(place).observe(container);
  new MutationObserver(place).observe(container, { subtree: true, attributes: true, attributeFilter: ["class", "aria-current"] });
  addEventListener("resize", place);
  document.fonts?.ready.then(place);
  return container;
}
