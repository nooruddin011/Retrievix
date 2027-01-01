// Opens the place a citation comes from: the PDF page with the passage marked, or the passage between its neighbours.
import { api } from "../api.js";
import { h, icon, mount } from "../dom.js";
import { renderMarkdown } from "../mdrender.js";
import { buildHash } from "../router.js";
import { markTerms } from "../terms.js";
import { notice, problem, skeleton } from "./feedback.js";
import { crumbs } from "./passage.js";

/** Chats saved before 0.7.0 have no passage id, but their label still names the page. */
export const pageOf = (section) => Number(/> Page (\d+)$/.exec(section || "")?.[1]) || null;

export function openSource({ path, id = "", section = "" }, terms = []) {
  let seq = 0;
  const title = h("h2", { id: "src-title" }, path.split("/").pop()), sub = h("p", { class: "sv-sub" }, crumbs(section)), body = h("div", { class: "sv-body", tabindex: "-1" }), pager = h("div", { class: "sv-pager" });
  const links = h("div", { class: "head-actions" });
  const dlg = h("dialog", { class: "dialog source-view", "aria-labelledby": "src-title" },
    h("header", { class: "sv-head" }, h("div", {}, title, sub), h("button", { type: "button", class: "icon-btn", "aria-label": "Close", onclick: () => dlg.close() }, icon("x", 18))),
    body, h("footer", { class: "sv-foot" }, pager, links));
  const close = () => dlg.close();
  dlg.addEventListener("click", (e) => { if (e.target === dlg || e.target.closest("a[href^='#']")) close(); });
  dlg.addEventListener("close", () => { removeEventListener("hashchange", close); dlg.remove(); });
  addEventListener("hashchange", close);
  dlg.addEventListener("keydown", (e) => { const b = e.key === "ArrowLeft" ? 0 : e.key === "ArrowRight" ? 1 : -1; if (b >= 0) pager.querySelectorAll("button")[b]?.click(); });

  async function load(page) {
    const mine = ++seq;
    if (!body.firstChild) mount(body, skeleton(6));
    body.classList.add("loading");
    try {
      const s = await api.source(path, { passage: id, page });
      if (mine !== seq) return;
      title.textContent = s.title; if (s.section) mount(sub, crumbs(s.section));
      mount(links, s.url ? h("a", { class: "btn sm", href: s.url, target: "_blank", rel: "noopener noreferrer" }, "Open web page") : null, h("a", { class: "btn sm", href: buildHash("library", { rest: s.path }) }, "Open document"));
      s.page ? paintPage(s) : paintText(s);
    } catch (e) {
      if (mine !== seq) return;
      mount(pager); mount(body, e.status === 404 ? notice("warn", "This document has been moved or deleted", "Its text was saved with the answer, so you can still read it there.") : problem(e, { title: "Couldn’t open this source", retry: () => load(page) }));
    } finally { if (mine === seq) body.classList.remove("loading"); }
  }
  const changed = () => notice("info", "The document changed since this answer", "The exact passage isn’t there any more.");
  function paintPage(s) {
    const p = s.page, marks = p.boxes.map(([x, y, w, hh]) => h("i", { class: "sv-mark", style: { left: `${x * 100}%`, top: `${y * 100}%`, width: `${w * 100}%`, height: `${hh * 100}%` } }));
    const sheet = h("div", { class: "sv-page", style: { aspectRatio: `${p.width} / ${p.height}` } }, h("img", { src: p.image, alt: `Page ${p.number} of ${s.title}`, width: p.width, height: p.height }), marks);
    mount(body, id && !s.found ? changed() : null, sheet);
    const turn = (to, ic, label) => h("button", { type: "button", class: `icon-btn turn-${ic}`, "aria-label": label, disabled: to < 1 || to > p.count, onclick: () => load(to) }, icon("chevron", 18));
    mount(pager, turn(p.number - 1, "back", "Previous page"), h("span", {}, `Page ${p.number} of ${p.count}`), turn(p.number + 1, "next", "Next page"),
      p.home && p.home !== p.number ? h("button", { type: "button", class: "link-btn", onclick: () => load(p.home) }, `Back to page ${p.home}`) : null);
    const top = p.boxes.length ? Math.min(...p.boxes.map((b) => b[1])) * sheet.offsetHeight - 70 : 0;
    body.scrollTop = Math.max(0, top);
  }
  function paintText(s) {
    mount(pager);
    const rows = s.passages.map((p) => h("section", { class: `sv-passage${p.hit ? " hit" : ""}` }, h("h3", {}, crumbs(p.section)), renderMarkdown(p.body, { headingBase: 3 })));
    mount(body, id && !s.found ? changed() : null, rows);
    const hit = body.querySelector(".hit");
    if (hit) { markTerms(hit, terms); body.scrollTop = hit.offsetTop - body.offsetTop - 60; }
  }
  document.body.append(dlg); dlg.showModal(); load(id ? undefined : pageOf(section) || undefined);
}
