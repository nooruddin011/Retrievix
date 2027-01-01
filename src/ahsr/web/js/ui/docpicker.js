// Choose documents (and collections) from a small panel. Used for the chat scope and for test questions.
import { api } from "../api.js";
import { h, mount, plural } from "../dom.js";
import { openPopover } from "./popover.js";

const isFolder = (p) => p.endsWith("/");
/** What a selection is called: "billing.md", "Physics", or "3 documents". */
export function scopeLabel(list) {
  if (list.length === 1) return isFolder(list[0]) ? list[0].slice(0, -1) : list[0].split("/").pop();
  return list.length > 1 ? plural(list.length, list.some(isFolder) ? "choice" : "document") : "";
}

export async function openDocPicker(anchor, { value = [], collections = false, note = "", action, onChange }) {
  let picked = [...value], docs = [], folders = [];
  const filter = h("input", { class: "pop-filter", placeholder: collections ? "Find a document or collection" : "Find a document", "aria-label": "Find a document", spellcheck: "false" }), list = h("div", { class: "options" }, h("p", { class: "pop-note" }, "Loading…"));
  const button = h("button", { type: "button", class: "link-btn", onclick: () => action.run(picked, (next) => { picked = next; paint(); }) }, action.label);
  openPopover(anchor, [filter, list, h("div", { class: "pop-foot" }, h("span", { class: "pop-note" }, note), button)], { width: 340, cls: "picker" });
  if (matchMedia("(hover: hover)").matches) filter.focus();
  const row = (key, label, tag) => h("label", { class: "option" }, h("input", { type: "checkbox", checked: picked.includes(key), onchange: (e) => { picked = e.target.checked ? [...picked, key] : picked.filter((p) => p !== key); onChange?.([...picked]); } }),
    h("span", { class: "option-name" }, label), tag ? h("span", { class: "option-tag" }, tag) : null);
  function paint() {
    const q = filter.value.trim().toLowerCase(), has = (text) => text.toLowerCase().includes(q);
    const f = collections ? folders.filter((c) => has(c.name)) : [], d = docs.filter((x) => has(`${x.title} ${x.path}`));
    mount(list, f.map((c) => row(`${c.name}/`, c.name, plural(c.documents, "document"))), d.map((x) => row(x.path, x.title, x.collection)),
      f.length + d.length ? null : h("p", { class: "pop-note" }, docs.length ? "Nothing with that name." : "Your library is empty."));
  }
  filter.addEventListener("input", paint);
  filter.addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
  try { ({ documents: docs, collections: folders = [] } = await api.documents()); paint(); dispatchEvent(new Event("resize")); } catch (e) { mount(list, h("p", { class: "pop-note" }, e.friendly || "Couldn’t load the documents.")); }
}
