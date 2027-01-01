import { api, ApiError } from "../api.js";
import { copyText, fmtMs, h, icon, mount, plural } from "../dom.js";
import { renderMarkdown } from "../mdrender.js";
import { buildHash } from "../router.js";
import { queryTerms } from "../terms.js";
import { writerLabel } from "../writer.js";
import { createComposer } from "../ui/composer.js";
import { confirmDialog } from "../ui/dialogs.js";
import { announce, errorBlock, notice, skeleton, toast } from "../ui/feedback.js";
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

export function ChatView(ctx) {
  let id = "", run = 0, abort = null, suggestions = null;
  const thread = h("div", { class: "thread" }), title = h("h1", { class: "chat-title" }), tools = h("div", { class: "head-actions" });
  const composer = createComposer(ctx, { onSubmit: (q) => (abort ? (toast("One moment, still answering."), false) : ask(q)), placeholder: "Ask a question, then follow up", lens: true });
  const head = h("header", { class: "chat-head" }, title, tools);
  const el = h("section", { class: "view view-chat" }, head, thread, h("div", { class: "composer-dock" }, composer.el));
  const bottom = (smooth = true) => scrollTo({ top: document.documentElement.scrollHeight, behavior: smooth && !matchMedia("(prefers-reduced-motion: reduce)").matches ? "smooth" : "auto" });

  function stop() { abort?.abort(); abort = null; run++; composer.busy(false); }
  function reset() { stop(); id = ""; paintHead(""); welcome(); }

  function paintHead(text) {
    title.textContent = text; head.hidden = !text;
    document.title = `${text || "New chat"} · ${ctx.health().app_name || "Retrievix"}`;
    mount(tools, id ? [h("button", { type: "button", class: "icon-btn", "aria-label": "Rename chat", title: "Rename", onclick: rename }, icon("edit", 16)),
      h("button", { type: "button", class: "icon-btn", "aria-label": "Delete chat", title: "Delete", onclick: remove }, icon("trash", 16))] : null);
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
    mount(thread, h("div", { class: "welcome" }, h("span", { class: "orb", "aria-hidden": "true" }, icon("ask", 26)), h("h1", {}, "What would you like to know?"),
      h("p", { class: "lede" }, "Answers come from your documents, with sources. Ask a follow-up and it remembers what you were talking about."), slot));
    const paint = () => mount(slot, (suggestions || []).slice(0, 4).map((s) => h("button", { type: "button", class: "starter", onclick: () => ask(s.query) }, h("span", {}, s.query), icon("arrow", 15))));
    paint();
    if (!suggestions) api.suggestions().then((r) => { suggestions = r.suggestions; paint(); }).catch(() => {});
  }

  /** One question and its answer. Used both live and when reopening a saved chat. */
  function turn(q) {
    const worklog = createWorklog(), sources = createSources(queryTerms(q)), body = h("div", { class: "answer-body" }, skeleton(3));
    const drawer = h("details", { class: "src-drawer", hidden: true }, h("summary", {}, h("span", {}, ""), icon("chevron", 15)), sources.el);
    const node = h("article", { class: "turn" }, h("div", { class: "asked" }, h("p", {}, q)), worklog.el, body, drawer);
    const cite = (n) => { const b = sources.cite(n); b?.addEventListener("click", () => { drawer.open = true; }, { capture: true }); return b; };
    function finish(f) {
      worklog.synthesize(f); sources.set(f.citations);
      drawer.hidden = !f.citations.length; drawer.querySelector("summary span").textContent = plural(f.citations.length, "source");
      const states = f.research.map((r) => r.status), writer = writerLabel(f.llm_mode, Boolean(ctx.health().llm_targets?.length));
      let rating = f.rating || 0;
      const thumbs = [[1, "thumbUp", "Helpful"], [-1, "thumbDown", "Not helpful"]].map(([v, ic, label]) => h("button", { type: "button", class: "icon-btn sm thumb", "aria-label": label, title: label, "aria-pressed": String(rating === v), onclick: async () => {
        const next = rating === v ? 0 : v;
        try { await api.rate(f.turn_id, next); rating = next; thumbs.forEach((b, i) => b.setAttribute("aria-pressed", String(rating === (i ? -1 : 1)))); if (next) toast(next > 0 ? "Thanks. Marked as helpful." : "Noted. It’s listed under Insights.", { kind: "ok", timeout: 2200 }); }
        catch (e) { toast(e.friendly || "Couldn’t save your rating.", { kind: "error" }); }
      } }, icon(ic, 15)));
      const topics = nextTopics(f.citations, q);
      mount(body,
        states.every((s) => s === "none") ? notice("warn", "Nothing relevant found", "Try different words, or add the missing information to your library.")
          : states.includes("weak") ? notice("warn", "Some of this is unconfirmed", "The closest matches are shown because nothing was confirmed as relevant.") : null,
        renderMarkdown(withoutEcho(f.answer, f.research), { cite }),
        h("div", { class: "answer-foot" }, h("span", { class: `chip ${writer.hosted ? "" : "muted"}`, title: writer.title }, writer.text),
          h("span", { class: "foot-meta" }, f.cached ? "Saved answer" : fmtMs(f.took_ms)), h("span", { class: "grow" }), f.turn_id ? thumbs : null,
          h("button", { type: "button", class: "icon-btn sm", "aria-label": "Copy answer", title: "Copy", onclick: async () => toast((await copyText(f.answer)) ? "Answer copied" : "Couldn’t copy", { kind: "ok", timeout: 1800 }) }, icon("copy", 15)),
          f.cached ? h("button", { type: "button", class: "icon-btn sm", "aria-label": "Write a new answer", title: "Write a new answer", onclick: () => !abort && ask(q, true) }, icon("refresh", 15)) : null));
      node.querySelector(".next")?.remove();
      if (topics.length) node.append(h("div", { class: "next" }, h("span", {}, "Ask next"), topics.map((t) => h("button", { type: "button", class: "next-chip", onclick: () => { if (!abort) ask(t); } }, t))));
    }
    return { node, worklog, body, finish };
  }

  async function ask(q, fresh = false) {
    if (!id) mount(thread);
    thread.querySelectorAll(".next").forEach((n) => n.remove());
    const mine = ++run, ctl = (abort = new AbortController()), t = turn(q);
    composer.busy(true); thread.append(t.node); t.worklog.start(); bottom();
    if (!id) paintHead(q.length > 70 ? `${q.slice(0, 69)}…` : q);
    const live = (fn) => (d) => { if (mine === run) fn(d); };
    const fail = (message) => { t.worklog.fail(); mount(t.body, errorBlock({ title: "Couldn’t finish this answer", message, onRetry: () => { t.node.remove(); ask(q, fresh); } })); announce("The answer could not be completed."); };
    try {
      await api.askStream({ question: q, fresh, ...(ctx.health().history === false ? {} : { conversation_id: id || "new" }) }, {
        decompose: live(t.worklog.decompose), research: live(t.worklog.research), error: live((e) => fail(e.message || "The agent stopped unexpectedly.")),
        synthesize: live((f) => {
          t.finish(f); announce(`Answer ready with ${plural(f.citations.length, "source")}.`);
          if (f.turn_id && started) { id = started; if (el.isConnected) history.replaceState(null, "", buildHash("chat", { rest: id })); paintHead(title.textContent); ctx.chats.refresh(); }
          t.node.scrollIntoView({ block: "start", behavior: "smooth" });
        }),
        start: live((d) => { started = d.conversation_id; }),
      }, ctl.signal);
    } catch (e) { if (mine === run) fail(e instanceof ApiError ? e.friendly : "Something unexpected happened."); }
    if (mine === run) { abort = null; composer.busy(false); composer.focus(); }
  }
  let started = "";

  async function load(chatId) {
    stop(); id = chatId; const mine = ++run;
    paintHead("Opening…"); mount(thread, skeleton(6));
    try {
      const c = await api.chat(chatId);
      if (mine !== run) return;
      paintHead(c.title); mount(thread);
      for (const s of c.turns) {
        const t = turn(s.question); thread.append(t.node);
        t.worklog.decompose({ sub_queries: s.sub_queries }); s.research.forEach(t.worklog.research);
        t.finish({ ...s, turn_id: s.id, llm_mode: s.writer });
      }
      thread.querySelectorAll(".turn:not(:last-child) .next").forEach((n) => n.remove());
      bottom(false);
    } catch (e) { if (mine === run) { id = ""; paintHead(""); mount(thread, errorBlock({ title: "Couldn’t open this chat", message: e instanceof ApiError ? e.friendly : "Something unexpected happened." })); } }
  }

  reset();
  return { el, keepsScroll: true, show({ rest, q, new: startNew }) {
    if (startNew) { history.replaceState(null, "", "#/chat"); reset(); scrollTo(0, 0); composer.focus(); }
    else if (q) { reset(); history.replaceState(null, "", "#/chat"); ask(q); }
    else if (!rest && abort) bottom(false);                     // still answering: show it, don't throw it away
    else if (!rest) { if (id || !thread.querySelector(".welcome")) reset(); scrollTo(0, 0); composer.focus(); }
    else if (rest !== id) load(rest);
    else { paintHead(title.textContent); bottom(false); }
  } };
}
