import { api, ApiError } from "../api.js";
import { copyText, fmtMs, h, icon, mount, plural } from "../dom.js";
import { renderMarkdown } from "../mdrender.js";
import { buildHash } from "../router.js";
import { prefs } from "../state.js";
import { queryTerms } from "../terms.js";
import { writerLabel } from "../writer.js";
import { createComposer } from "../ui/composer.js";
import { openDocPicker, scopeLabel } from "../ui/docpicker.js";
import { closePopover } from "../ui/popover.js";
import { confirmDialog } from "../ui/dialogs.js";
import { announce, errorBlock, notice, problem, skeleton, toast } from "../ui/feedback.js";
import { motion, reveal } from "../ui/motion.js";
import { createSources } from "../ui/sources.js";
import { createWorklog } from "../ui/worklog.js";

const LOCATION = /^(page|rows?) \d/i;

/** Headings of the other cited passages make good next questions: they are known to have an answer. */
export function nextTopics(citations, asked) {
  const stem = (w) => w.slice(0, 4), words = (s) => s.toLowerCase().match(/[a-z0-9_]{3,}/g) || [], seen = new Set(words(asked).map(stem)), out = new Set();
  for (const c of citations) {
    const last = String(c.section || "").split(" > ").filter((p) => p && !LOCATION.test(p)).pop();
    if (last && !c.low_confidence && words(last).some((w) => !seen.has(stem(w)))) out.add(last);
  }
  return [...out].slice(0, 3);
}

/** A quoted answer titles each part with its question. With one part that only repeats what was just asked. */
export const withoutEcho = (answer, research) => (research.length === 1 && answer.startsWith(`### ${research[0].sub_query}\n`) ? answer.slice(answer.indexOf("\n") + 1) : answer);

/** A chat as a Markdown file: questions, answers and where each answer came from. */
export function toMarkdown(chat) {
  const src = (t) => t.citations.map((c) => `${c.n}. ${c.source}${c.section ? ` (${c.section})` : ""}`).join("\n");
  return `# ${chat.title}\n\n${chat.turns.map((t) => `## ${t.question}\n\n${withoutEcho(t.answer, t.research).trim()}${t.citations.length ? `\n\nSources:\n\n${src(t)}` : ""}`).join("\n\n")}\n`;
}

export function ChatView(ctx) {
  let id = "", pinned = false, run = 0, abort = null, suggestions = null;
  const thread = h("div", { class: "thread" }), title = h("h1", { class: "chat-title" }), tools = h("div", { class: "head-actions" });
  const composer = createComposer(ctx, { onSubmit: (q) => { ask(q); }, onStop: halt, placeholder: "Ask a question, then follow up" });
  const head = h("header", { class: "chat-head" }, title, tools);
  const el = h("section", { class: "view view-chat" }, head, thread, h("div", { class: "composer-dock" }, composer.el));
  const bottom = (smooth = true) => scrollTo({ top: document.documentElement.scrollHeight, behavior: smooth && motion() !== "off" ? "smooth" : "auto" });

  function stop() { abort?.abort(); abort = null; run++; composer.busy(false); }
  function halt() {
    const t = live; stop();
    if (!t) return;
    t.worklog.fail("Stopped"); mount(t.body, h("p", { class: "stopped" }, "Stopped."), h("button", { type: "button", class: "btn sm", onclick: () => { t.node.remove(); ask(t.q); } }, "Ask again")); composer.focus();
  }
  function reset() { stop(); id = ""; pinned = false; paintHead(""); welcome(); }

  function paintHead(text) {
    title.textContent = text; head.hidden = !text;
    document.title = `${text || "New chat"} · ${ctx.health().app_name || "Retrievix"}`;
    mount(tools, id ? [h("button", { type: "button", class: `icon-btn${pinned ? " on" : ""}`, "aria-pressed": String(pinned), "aria-label": "Pin chat", title: pinned ? "Unpin" : "Pin to the top", onclick: pin }, icon("pin", 16)),
      h("button", { type: "button", class: "icon-btn", "aria-label": "Download chat", title: "Download", onclick: download }, icon("download", 16)),
      h("button", { type: "button", class: "icon-btn", "aria-label": "Rename chat", title: "Rename", onclick: rename }, icon("edit", 16)),
      h("button", { type: "button", class: "icon-btn", "aria-label": "Delete chat", title: "Delete", onclick: remove }, icon("trash", 16))] : null);
  }
  async function pin() {
    try { pinned = (await api.pinChat(id, !pinned)).pinned; paintHead(title.textContent); ctx.chats.refresh(); } catch (e) { toast(e.friendly || "Couldn’t pin the chat.", { kind: "error" }); }
  }
  async function download() {
    try {
      const chat = await api.chat(id), url = URL.createObjectURL(new Blob([toMarkdown(chat)], { type: "text/markdown" }));
      h("a", { href: url, download: `${chat.title.replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "").slice(0, 60) || "chat"}.md` }).click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) { toast(e.friendly || "Couldn’t download the chat.", { kind: "error" }); }
  }
  function rename() {
    const field = h("input", { class: "field chat-rename", value: title.textContent, maxlength: 120, "aria-label": "Chat title" });
    let done = false;
    const finish = async (save) => {
      if (done) return; done = true;
      const text = field.value.trim(); field.replaceWith(title);
      if (!save || !text || text === title.textContent) return;
      try { const r = await api.renameChat(id, text); paintHead(r.title); ctx.chats.refresh(); } catch (e) { toast(e.friendly || "Couldn’t rename the chat.", { kind: "error" }); }
    };
    field.addEventListener("keydown", (e) => { if (e.key === "Enter") finish(true); else if (e.key === "Escape") finish(false); });
    field.addEventListener("blur", () => finish(true));
    title.replaceWith(field); field.select();
  }
  async function remove() {
    if (!(await confirmDialog({ title: "Delete this chat?", message: "Its questions, answers and ratings are removed for good.", confirm: "Delete", danger: true }))) return;
    try { await api.deleteChat(id); toast("Chat deleted", { kind: "ok", timeout: 2000 }); ctx.chats.refresh(); location.hash = "#/chat"; } catch (e) { toast(e.friendly || "Couldn’t delete the chat.", { kind: "error" }); }
  }

  function welcome() {
    const slot = h("div", { class: "starters" });
    mount(thread, h("div", { class: "welcome" }, h("h1", {}, "What would you like to know?"),
      h("p", { class: "lede" }, "Answers come from your documents, with sources. Ask a follow-up and it remembers what you were talking about."), slot));
    const paint = () => mount(slot, (suggestions || []).slice(0, 4).map((s) => h("button", { type: "button", class: "starter", dataset: { tilt: "" }, onclick: () => ask(s.query) }, h("span", {}, s.query), icon("arrow", 15))));
    paint(); reveal(thread.firstChild);
    if (!suggestions) api.suggestions().then((r) => { suggestions = r.suggestions; paint(); reveal(slot); }).catch(() => {});
  }

  /** One question and its answer. Used both live and when reopening a saved chat. */
  function turn(q, docs = []) {
    const worklog = createWorklog(), sources = createSources(queryTerms(q)), body = h("div", { class: "answer-body" }, skeleton(3));
    const drawer = h("details", { class: "src-drawer", hidden: true }, h("summary", {}, h("span", {}, ""), icon("chevron", 15)), sources.el);
    const node = h("article", { class: "turn" }, h("div", { class: "asked-row" }, h("button", { type: "button", class: "icon-btn sm edit-q", "aria-label": "Edit and ask again", title: "Edit and ask again", onclick: () => composer.setText(q) }, icon("edit", 14)),
      h("div", { class: "asked" }, h("p", {}, q), docs.length ? h("p", { class: "asked-in" }, `In ${scopeLabel(docs)}`) : null)), prefs.steps ? worklog.el : null, body, drawer);
    const cite = (n) => { const b = sources.cite(n); b?.addEventListener("click", () => { drawer.open = true; }, { capture: true }); return b; };
    function finish(f) {
      worklog.synthesize(f); sources.set(f.citations);
      drawer.hidden = !f.citations.length; drawer.querySelector("summary span").textContent = plural(f.citations.length, "source");
      const states = f.research.map((r) => r.status), writer = writerLabel(f.llm_mode, Boolean(ctx.health().llm_targets?.length));
      let rating = f.rating || 0;
      const thumbs = [[1, "thumbUp", "Helpful"], [-1, "thumbDown", "Not helpful"]].map(([v, ic, label]) => h("button", { type: "button", class: "icon-btn sm thumb", "aria-label": label, title: label, "aria-pressed": String(rating === v), onclick: async () => {
        const next = rating === v ? 0 : v;
        try { await api.rate(f.turn_id, next); rating = next; thumbs.forEach((b, i) => b.setAttribute("aria-pressed", String(rating === (i ? -1 : 1)))); keep(next); }
        catch (e) { toast(e.friendly || "Couldn’t save your rating.", { kind: "error" }); }
      } }, icon(ic, 15)));
      const kept = h("div", { class: "keep", hidden: true });
      /** A rating is also a chance to record which documents hold the answer. Good and bad answers both count: only good ones would flatter search. */
      function keep(v) {
        const cited = [...new Set(f.citations.filter((c) => !c.low_confidence && c.id && !["code", "github"].includes(c.origin)).map((c) => c.source))];
        kept.hidden = !v; if (!v) return;
        const save = async (docs) => {
          if (!docs.length) return toast("Tick at least one document.", { kind: "error" });
          try { await api.saveTest(q, docs); closePopover(); mount(kept, h("span", {}, "Saved to your test questions."), h("a", { href: "#/evaluate" }, "Open Evaluate")); } catch (e) { toast(e.friendly || "Couldn’t save the question.", { kind: "error" }); }
        };
        const choose = h("button", { type: "button", class: "btn sm", "aria-haspopup": "dialog", onclick: () => openDocPicker(choose, { value: v > 0 ? cited : [], note: "Where is the answer?", action: { label: "Save", run: save } }) }, v > 0 ? "Choose documents" : "Choose the right document");
        mount(kept, h("span", {}, v > 0 ? "Keep this as a test question?" : "Thanks. Is the answer in your library?"), v > 0 && cited.length ? h("button", { type: "button", class: "btn sm", onclick: () => save(cited) }, "Keep") : null, choose, h("button", { type: "button", class: "link-btn", onclick: () => { kept.hidden = true; } }, "No"));
      }
      const topics = nextTopics(f.citations, q);
      mount(body,
        states.every((s) => s === "none") ? notice("warn", "Nothing relevant found", "Try different words, or add the missing information to your library.")
          : states.includes("weak") ? notice("warn", "Some of this is unconfirmed", "The closest matches are shown because nothing was confirmed as relevant.") : null,
        reveal(renderMarkdown(withoutEcho(f.answer, f.research), { cite })),
        h("div", { class: "answer-foot" }, h("span", { class: `chip ${writer.hosted ? "" : "muted"}`, title: writer.title }, writer.text),
          h("span", { class: "foot-meta" }, f.cached ? "Saved answer" : fmtMs(f.took_ms)), h("span", { class: "grow" }), f.turn_id ? thumbs : null,
          h("button", { type: "button", class: "icon-btn sm", "aria-label": "Copy answer", title: "Copy", onclick: async () => toast((await copyText(f.answer)) ? "Answer copied" : "Couldn’t copy", { kind: "ok", timeout: 1800 }) }, icon("copy", 15)),
          f.cached ? h("button", { type: "button", class: "icon-btn sm", "aria-label": "Write a new answer", title: "Write a new answer", onclick: () => !abort && ask(q, true) }, icon("refresh", 15)) : null), kept);
      node.querySelector(".next")?.remove();
      if (topics.length && prefs.nextUp) node.append(h("div", { class: "next" }, h("span", {}, "Ask next"), topics.map((t) => h("button", { type: "button", class: "next-chip", onclick: () => { if (!abort) ask(t); } }, t))));
    }
    return { q, node, worklog, body, finish };
  }

  async function ask(q, fresh = false) {
    if (!id) mount(thread);
    thread.querySelectorAll(".next").forEach((n) => n.remove());
    const mine = ++run, ctl = (abort = new AbortController()), docs = composer.scope(), t = (live = turn(q, docs));
    composer.busy(true); thread.append(t.node); t.worklog.start(); bottom();
    setTimeout(async () => {                                     // a long wait with no reason given looks broken
      const r = await api.warmUp().catch(() => null), wait = t.body.querySelector(".skeleton");
      if (r && !r.ready && wait) wait.after(h("p", { class: "stopped" }, "Starting the search models. The first question after a restart can take up to a minute."));
    }, 3000);
    if (!id) paintHead(q.length > 70 ? `${q.slice(0, 69)}…` : q);
    const mineOnly = (fn) => (d) => { if (mine === run) fn(d); };
    const fail = (message) => { t.worklog.fail(); mount(t.body, errorBlock({ title: "Couldn’t finish this answer", message, onRetry: () => { t.node.remove(); ask(q, fresh); } })); announce("The answer could not be completed."); };
    try {
      await api.askStream({ question: q, fresh, length: prefs.length, sources: docs, ...(ctx.health().history === false ? {} : { conversation_id: id || "new" }) }, {
        decompose: mineOnly(t.worklog.decompose), research: mineOnly(t.worklog.research), error: mineOnly((e) => fail(e.message || "The agent stopped unexpectedly.")),
        synthesize: mineOnly((f) => {
          t.finish(f); announce(`Answer ready with ${plural(f.citations.length, "source")}.`);
          if (f.turn_id && started) { id = started; if (el.isConnected) history.replaceState(null, "", buildHash("chat", { rest: id })); paintHead(title.textContent); ctx.chats.refresh(); }
          t.node.scrollIntoView({ block: "start", behavior: motion() === "off" ? "auto" : "smooth" });
        }),
        start: mineOnly((d) => { started = d.conversation_id; }),
      }, ctl.signal);
    } catch (e) { if (mine === run) fail(e instanceof ApiError ? e.friendly : "Something unexpected happened."); }
    if (mine === run) { abort = null; live = null; composer.busy(false); composer.focus(); }
  }
  let started = "", live = null;

  async function load(chatId) {
    stop(); id = chatId; const mine = ++run;
    paintHead("Opening…"); mount(thread, skeleton(6));
    try {
      const c = await api.chat(chatId);
      if (mine !== run) return;
      pinned = Boolean(c.pinned); paintHead(c.title); mount(thread); composer.setScope(c.turns.at(-1)?.sources || []);
      for (const s of c.turns) {
        const t = turn(s.question, s.sources || []); thread.append(t.node);
        t.worklog.decompose({ sub_queries: s.sub_queries }); s.research.forEach(t.worklog.research);
        t.finish({ ...s, turn_id: s.id, llm_mode: s.writer });
      }
      thread.querySelectorAll(".turn:not(:last-child) .next").forEach((n) => n.remove());
      bottom(false);
    } catch (e) { if (mine === run) { id = ""; paintHead(""); mount(thread, problem(e, { title: "Couldn’t open this chat", retry: () => load(chatId) })); } }
  }

  reset();
  return { el, keepsScroll: true, show({ rest, q, new: startNew, doc }) {
    api.warmUp().catch(() => {});                                // load the models while the question is being typed
    if (startNew) { history.replaceState(null, "", "#/chat"); reset(); composer.setScope(doc ? [doc] : []); scrollTo(0, 0); composer.focus(); }
    else if (q) { reset(); composer.setScope([]); history.replaceState(null, "", "#/chat"); ask(q); }
    else if (!rest && abort) bottom(false);                     // still answering: show it, don't throw it away
    else if (!rest) { if (id || !thread.querySelector(".welcome")) reset(); scrollTo(0, 0); composer.focus(); }
    else if (rest !== id) load(rest);
    else { paintHead(title.textContent); bottom(false); }
  } };
}
