import { api, ApiError } from "../api.js";
import { fmtBytes, h, icon, mount, plural, timeAgo } from "../dom.js";
import { renderMarkdown } from "../mdrender.js";
import { buildHash, navigate } from "../router.js";
import { documentDialog, confirmDialog, linkDialog } from "../ui/dialogs.js";
import { crumbs } from "../ui/passage.js";
import { guide, notice, problem, skeleton, toast } from "../ui/feedback.js";
import { reveal } from "../ui/motion.js";
import { closePopover, createSelect, openPopover, popoverFor } from "../ui/popover.js";

export function LibraryView(ctx) {
  let data = null, sort = "title", filter = "", collection = "", selected = "", busy = false, sending = null, pollTimer = 0, refreshSeq = 0;
  const watched = new Set();                    // uploads started in this tab: announce how they end
  const listEl = h("aside", { class: "doc-list", "aria-label": "Documents" });
  const readerEl = h("article", { class: "doc-reader", "aria-live": "polite" });
  const uploadsEl = h("div", { class: "uploads", role: "status" });
  const summary = h("p", { class: "lede" });
  const actions = h("div", { class: "head-actions" });
  const banner = h("div", { class: "banner-slot" });
  const fileInput = h("input", { type: "file", accept: ".md,.markdown,.pdf,.docx,.txt,.csv", multiple: true, hidden: true, onchange: () => { upload([...fileInput.files]); fileInput.value = ""; } });
  const el = h("section", { class: "view view-library" },
    h("header", { class: "view-head" }, h("div", {}, h("h1", {}, "Library"), summary), actions), banner, uploadsEl,
    h("div", { class: "library-grid" }, listEl, readerEl), fileInput);
  const find = h("input", { class: "field", type: "search", placeholder: "Find a document", "aria-label": "Find a document", spellcheck: "false", oninput: () => { filter = find.value.trim().toLowerCase(); paintList(); } });
  const order = createSelect({ label: "Sort documents", value: sort, options: [["title", "By name"], ["new", "Newest"], ["big", "Largest"]], onChange: (v) => { sort = v; paintList(); } });
  const rows = h("ul"), folders = h("div", { class: "folders", role: "group", "aria-label": "Collections" });

  const readOnly = () => Boolean(data?.read_only);
  const activeJobs = () => (data?.uploads || []).filter((j) => j.status === "queued" || j.status === "processing");

  // ---- data ---------------------------------------------------------------------------------
  async function refresh() {
    const seq = ++refreshSeq;
    try {
      const fresh = await api.documents();
      if (seq !== refreshSeq) return;            // a newer request is on its way: don't paint old news
      data = fresh;
      if (selected && !data.documents.some((d) => d.path === selected)) selected = "";
      paint();
      follow();
    } catch (e) {
      mount(listEl); listEl.hidden = true; mount(readerEl, problem(e, { title: "The library isn’t ready", retry: () => { listEl.hidden = false; refresh(); } }));
    }
  }

  function paint() {
    const { documents: docs, totals, orphaned } = data;
    summary.textContent = docs.length ? `${plural(totals.documents, "document")}, ${totals.indexed} of ${plural(totals.chunks, "passage")} indexed` : "No documents yet";
    const pending = new Set(activeJobs().map((j) => j.path));
    const stale = docs.filter((d) => !d.in_sync && !d.error && !pending.has(d.path)).length;
    paintUploads();
    mount(banner,
      readOnly() ? notice("info", "Read-only", "This server doesn’t allow changing documents.") : null,
      !readOnly() && (stale || orphaned.length) ? notice("warn", stale ? `${plural(stale, "document")} out of sync with the search index` : "The index contains documents that no longer exist",
        "Re-index to bring search up to date.", [h("button", { type: "button", class: "btn sm", onclick: reindex }, icon("refresh", 14), "Re-index now")]) : null);
    mount(actions, readOnly() ? null : [
      h("button", { type: "button", class: "btn", onclick: () => fileInput.click() }, icon("upload", 16), "Upload"),
      h("button", { type: "button", class: "btn", onclick: addLink }, icon("link", 16), "Add link"),
      h("button", { type: "button", class: "btn", onclick: () => newDoc() }, icon("plus", 16), "New"),
      h("button", { type: "button", class: "btn", disabled: busy, onclick: reindex }, icon("refresh", 16, busy ? "spin" : ""), "Re-index")]);

    if (!docs.length) {
      mount(listEl); listEl.hidden = true;
      mount(readerEl, guide({ title: "Add your first document", body: "PDF, Word, text, Markdown or CSV.",
        steps: ["Drop files anywhere in this window, or press Upload files.", "Wait a few seconds while they’re read and indexed.", "Ask about them in Chat."],
        actions: readOnly() ? [] : [h("button", { type: "button", class: "btn primary", onclick: () => fileInput.click() }, icon("upload", 16), "Upload files"), h("button", { type: "button", class: "btn", onclick: () => newDoc() }, "Write one")] }));
      return;
    }
    listEl.hidden = false;
    if (rows.parentNode !== listEl) mount(listEl, folders, h("div", { class: "doc-tools" }, find, order), rows);
    paintFolders(); paintList();
    if (!selected) mount(readerEl, guide({ title: "Pick a document", body: "You’ll see how it’s split into passages, and can ask about that document alone.", actions: [h("button", { type: "button", class: "btn", hidden: readOnly(), onclick: () => fileInput.click() }, "Upload files")] }));
  }
  function paintFolders() {
    const list = data.collections || [], chip = (key, label, n) => h("button", { type: "button", class: `folder${collection === key ? " on" : ""}`, "aria-pressed": String(collection === key), onclick: () => { collection = key; paintFolders(); paintList(); } }, label, h("span", {}, n));
    if (collection && !list.some((c) => c.name === collection)) collection = "";
    folders.hidden = !list.length;
    mount(folders, list.length ? [chip("", "All", data.documents.length), list.map((c) => chip(c.name, c.name, c.documents))] : null);
  }
  function paintList() {
    const pending = new Set(activeJobs().map((j) => j.path)), by = { title: (a, b) => a.title.localeCompare(b.title), new: (a, b) => b.modified - a.modified, big: (a, b) => b.bytes - a.bytes }[sort];
    const docs = data.documents.filter((d) => (!collection || d.collection === collection) && `${d.title} ${d.path}`.toLowerCase().includes(filter)).sort(by);
    mount(rows, docs.length ? null : h("li", { class: "doc-none" }, "No document with that name."), docs.map((d) => h("li", {}, h("a", { class: "doc-item", href: buildHash("library", { rest: d.path }), "aria-current": d.path === selected ? "page" : null },
      h("span", { class: `dot ${d.in_sync ? "ok" : d.error ? "bad" : "warn"}`, title: d.in_sync ? "Indexed and up to date" : d.error || (pending.has(d.path) ? "Being indexed" : "Needs re-indexing") }),
      h("span", { class: "doc-title" }, d.title), h("span", { class: "doc-path" }, d.path), h("span", { class: "doc-meta" }, `${d.error ? "Can’t be read" : plural(d.chunks, "passage")} · ${fmtBytes(d.bytes)}`)))));
  }

  // ---- uploads in progress --------------------------------------------------------------------
  const STAGE = { queued: "Waiting", reading: "Reading", indexing: "Indexing" };
  function uploadRow(name, label, pct) {
    return h("div", { class: "upload-row" }, h("span", { class: "upload-name" }, name), h("span", { class: "upload-stage" }, `${label} · ${pct}%`),
      h("progress", { max: 100, value: pct, "aria-label": `${label} ${name}` }));
  }
  function paintUploads() {
    mount(uploadsEl, sending ? uploadRow(sending.name, "Uploading", Math.round(sending.done * 100)) : null,
      activeJobs().map((j) => uploadRow(j.path, STAGE[j.stage] || "Working", j.progress)));
  }
  function announceFinished() {
    const added = [];
    for (const j of data.uploads) {
      if (!watched.has(j.id) || j.status === "queued" || j.status === "processing") continue;
      watched.delete(j.id);
      if (j.status === "indexed") added.push(j);
      else toast(`${j.path}: ${j.error}`, { kind: "error", timeout: 9000 });
    }
    if (!added.length) return;
    toast(`${added.length === 1 ? added[0].path : plural(added.length, "file")} added. ${plural(added.reduce((n, j) => n + j.chunks, 0), "passage")} indexed.`, { kind: "ok" });
    ctx.refreshHealth();
  }
  /** While anything is being indexed, look again every second or so. Stops by itself, or when the view closes. */
  function follow() {
    clearTimeout(pollTimer);
    announceFinished();
    if (el.isConnected && activeJobs().length) pollTimer = setTimeout(refresh, 1200);
  }

  // ---- reader -------------------------------------------------------------------------------
  async function open(path) {
    selected = path;
    if (data) paint();
    mount(readerEl, skeleton(6));
    try {
      const d = await api.document(path);
      if (selected !== path) return;
      const n = d.chunks.length;
      mount(readerEl,
        h("a", { class: "back-link link-btn", href: "#/library" }, "All documents"),
        h("header", { class: "reader-head" }, h("div", {}, h("h2", {}, d.title), h("p", { class: "doc-path" }, d.path)),
          h("div", { class: "head-actions" }, h("a", { class: "btn sm primary", href: buildHash("chat", { params: { new: 1, doc: d.path } }) }, "Ask about this"), d.url ? h("a", { class: "btn sm", href: d.url, target: "_blank", rel: "noopener noreferrer" }, "Open web page") : null,
            readOnly() ? null : [moveButton(d), d.editable ? h("button", { type: "button", class: "btn sm", onclick: () => edit(d) }, icon("edit", 14), "Edit") : null,
            h("button", { type: "button", class: "btn sm danger-ghost", onclick: () => remove(d) }, icon("trash", 14), "Delete")])),
        h("p", { class: "reader-meta" }, `${fmtBytes(d.bytes)} · ${plural(n, "passage")} · edited ${timeAgo(d.modified)} · `, h("span", { class: d.in_sync ? "ok-text" : "warn-text" }, d.in_sync ? "indexed" : d.error ? "can’t be read" : "needs re-indexing")),
        d.error ? notice("warn", "This file can’t be read", d.error) : h("p", { class: "reader-explain" }, "This is how the document is split for search. Each passage is embedded and indexed on its own, with its heading path kept as context."),
        h("ol", { class: "chunks" }, d.chunks.map((c, i) => h("li", { class: "chunk" },
          h("div", { class: "chunk-head" }, h("span", { class: "chunk-n" }, `Passage ${i + 1} of ${n}`), h("span", { class: "chunk-chars" }, `${c.chars} characters`)),
          h("div", { class: "chunk-crumbs" }, crumbs(c.section)), renderMarkdown(c.body, { headingBase: 3 })))));
      reveal(readerEl); readerEl.scrollTop = 0;
    } catch (e) {
      if (selected !== path) return;
      mount(readerEl, e instanceof ApiError && e.status === 404
        ? guide({ title: "That document doesn’t exist", body: "It may have been deleted.", actions: [h("a", { class: "btn", href: "#/library" }, "Back to the library")] })
        : problem(e, { title: "Couldn’t open this document", retry: () => open(path) }));
    }
  }

  // ---- actions ------------------------------------------------------------------------------
  const maxBytes = () => ctx.health().max_doc_bytes || 524288;
  async function save(path, content) {
    const r = await api.saveDocument(path, content);
    toast(`${r.created ? "Added" : "Saved"} ${r.path}. ${plural(r.chunks, "passage")} indexed.`, { kind: "ok" });
    ctx.refreshHealth();
    return r;
  }
  async function newDoc() {
    const r = await documentDialog({ maxBytes: maxBytes(), folder: collection });
    if (!r) return;
    try { await save(r.path, r.content); await refresh(); navigate(buildHash("library", { rest: r.path })); }
    catch (e) { toast(e instanceof ApiError ? e.friendly : "Couldn’t save the document.", { kind: "error", timeout: 7000 }); }
  }
  async function addLink() {
    const r = await linkDialog({ collection });
    if (!r) return;
    const wait = toast("Reading the page…", { timeout: 0 });
    try {
      const out = await api.addLink(r.url, r.collection);
      if (out.duplicate) { toast(`That page is already in the library as ${out.path}.`, { kind: "ok" }); navigate(buildHash("library", { rest: out.path })); } else watched.add(out.job.id);
      await refresh();
    } catch (e) { toast(e instanceof ApiError ? e.friendly : "Couldn’t add that page.", { kind: "error", timeout: 9000 }); }
    finally { wait.remove(); }
  }
  function moveButton(d) {
    const btn = h("button", { type: "button", class: "btn sm", "aria-haspopup": "dialog", "aria-expanded": "false", onclick: () => (popoverFor(btn) ? closePopover() : choose()) }, d.collection || "Add to collection", icon("chevron", 13));
    const move = async (to) => {
      closePopover();
      if (to === d.collection) return;
      try { const r = await api.moveDocument(d.path, to); toast(to ? `Moved to ${r.path.split("/")[0]}.` : "Taken out of its collection.", { kind: "ok" }); selected = ""; navigate(buildHash("library", { rest: r.path })); }
      catch (e) { toast(e instanceof ApiError ? e.friendly : "Couldn’t move the document.", { kind: "error", timeout: 7000 }); }
    };
    function choose() {
      const field = h("input", { class: "pop-filter", placeholder: "New collection", "aria-label": "New collection", maxlength: 80, spellcheck: "false" });
      const option = (name, label) => h("button", { type: "button", class: "option", onclick: () => move(name) }, h("span", { class: "option-name" }, label), name === d.collection ? icon("check", 14) : null);
      openPopover(btn, h("form", { class: "move-form", onsubmit: (e) => { e.preventDefault(); if (field.value.trim()) move(field.value.trim()); } }, field, h("div", { class: "options" }, (data?.collections || []).map((c) => option(c.name, c.name)), d.collection ? option("", "No collection") : null),
        h("div", { class: "pop-foot" }, h("span", { class: "pop-note" }, "Group documents, then ask one group."), h("button", { type: "submit", class: "link-btn" }, "Create"))), { width: 300, cls: "picker" });
      field.focus();
    }
    return btn;
  }
  async function edit(d) {
    const r = await documentDialog({ path: d.path, content: d.markdown, maxBytes: maxBytes() });
    if (!r) return;
    try { await save(d.path, r.content); await refresh(); await open(d.path); }
    catch (e) { toast(e instanceof ApiError ? e.friendly : "Couldn’t save the document.", { kind: "error", timeout: 7000 }); }
  }
  async function remove(d) {
    if (!(await confirmDialog({ title: `Delete ${d.path}?`, message: `This removes the file and its ${plural(d.chunks, "passage")} from search. It can’t be undone.`, confirm: "Delete document", danger: true }))) return;
    try { await api.deleteDocument(d.path); toast(`Deleted ${d.path}`, { kind: "ok" }); selected = ""; ctx.refreshHealth(); navigate("#/library"); await refresh(); }
    catch (e) { toast(e instanceof ApiError ? e.friendly : "Couldn’t delete the document.", { kind: "error", timeout: 7000 }); }
  }
  async function reindex() {
    if (busy) return;
    busy = true; paint();
    try {
      const r = await api.reindex(false);
      toast(r.added || r.removed ? `Index updated: ${r.added} added, ${r.removed} removed.` : "The index was already up to date.", { kind: "ok" });
      ctx.refreshHealth();
    } catch (e) { toast(e instanceof ApiError ? e.friendly : "Re-indexing failed.", { kind: "error", timeout: 7000 }); }
    busy = false; await refresh();
    if (selected) open(selected);
  }

  const FORMATS = /\.(md|markdown|pdf|docx|txt|csv)$/i;
  async function sendFile(f, into) {
    const send = (replace) => { sending = { name: f.name, done: 0 }; paintUploads(); return api.uploadFile(f, { replace, collection: into, onProgress: (p) => { if (sending) { sending.done = p; paintUploads(); } } }); };
    try { return await send(false); }
    catch (e) {
      if (e.code !== "document_exists") throw e;
      sending = null; paintUploads();
      if (!(await confirmDialog({ title: `Replace ${f.name}?`, message: "The library already has a different file with this name. Replacing it also updates search.", confirm: "Replace file", danger: true }))) return null;
      return send(true);
    } finally { sending = null; paintUploads(); }
  }

  async function upload(files) {
    if (readOnly() || !files.length) return;
    if (sending) { toast("Wait for the current upload to finish.", { kind: "error" }); return; }
    const usable = files.filter((f) => FORMATS.test(f.name)), skipped = files.length - usable.length;
    if (skipped) toast(`${plural(skipped, "file")} skipped. Use PDF, Word (.docx), text, Markdown or CSV files.`, { kind: "error", timeout: 7000 });
    const limit = ctx.health().max_upload_bytes || 20971520;
    filter = find.value = "";                    // a search left in the box would hide what was just added
    const into = collection;
    let last = "", queued = 0;
    for (const f of usable) {
      if (f.size > limit) { toast(`${f.name} is larger than ${Math.floor(limit / 1048576)} MB.`, { kind: "error", timeout: 7000 }); continue; }
      try {
        const r = await sendFile(f, into);
        if (!r) continue;
        last = r.path;
        if (r.duplicate) toast(`${f.name} is already in the library as ${r.path}.`, { kind: "ok" });
        else { watched.add(r.job.id); queued++; }
      } catch (e) { toast(`${f.name}: ${e instanceof ApiError ? e.friendly : "upload failed"}`, { kind: "error", timeout: 7000 }); }
      await refresh();
    }
    if (usable.length === 1 && last && !queued) navigate(buildHash("library", { rest: last }));
  }

  return {
    el,
    upload,
    async show({ rest, upload: pick, write, link }) {
      document.title = `Library · ${ctx.health().app_name || "Retrievix"}`;
      el.dataset.reading = rest ? "true" : "false";
      if (!data) mount(listEl, skeleton(5));
      selected = rest || "";
      await refresh();
      if (rest) open(rest);
      if (pick) { history.replaceState(null, "", "#/library"); if (!readOnly()) fileInput.click(); }
      if (link) { history.replaceState(null, "", "#/library"); if (!readOnly()) addLink(); }
      if (write) { history.replaceState(null, "", "#/library"); if (!readOnly()) newDoc(); }
    },
    hide() { selected = ""; filter = find.value = ""; collection = ""; clearTimeout(pollTimer); },
  };
}
