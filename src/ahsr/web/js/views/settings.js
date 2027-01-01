import { api } from "../api.js";
import { fmtBytes, h, icon, mount, plural } from "../dom.js";
import { buildHash } from "../router.js";
import { applyTheme, prefs } from "../state.js";
import { answerStatus, llmName } from "../writer.js";
import { confirmDialog } from "../ui/dialogs.js";
import { toast } from "../ui/feedback.js";
import { slidingPill } from "../ui/glass.js";
import { reveal } from "../ui/motion.js";
import { createSelect } from "../ui/popover.js";

const TABS = [["look", "Appearance"], ["answers", "Answers"], ["data", "Your data"], ["about", "About"]];
export const ACCENTS = [["retrievix", "Retrievix"], ["ocean", "Ocean"], ["forest", "Forest"], ["plum", "Plum"], ["clay", "Clay"], ["graphite", "Graphite"]];
const THEMES = [["system", "Match system"], ["light", "Beige"], ["dark", "Matte black"]];

export function SettingsView(ctx) {
  let tab = "look";
  const body = h("div", { class: "settings" });
  const tabs = slidingPill(h("nav", { class: "seg tabs-row", "aria-label": "Settings" }, TABS.map(([k, name]) => h("a", { class: "seg-btn", href: buildHash("settings", { rest: k === "look" ? "" : k }), dataset: { tab: k } }, name))), ".on");
  const el = h("section", { class: "view view-settings" }, h("header", { class: "view-head" }, h("h1", {}, "Settings")), tabs, body);

  const row = (label, note, control) => h("div", { class: "set-row" }, h("div", {}, h("strong", {}, label), note ? h("p", {}, note) : null), control);
  const group = (title, ...rows) => h("section", { class: "card" }, title ? h("header", { class: "card-head" }, h("h2", {}, title)) : null, rows);
  const apply = () => { applyTheme(); ctx.repaintTheme(); };
  function choice(label, options, current, set) {
    const seg = h("div", { class: "seg", role: "radiogroup", "aria-label": label }, options.map(([v, text]) => h("button", { type: "button", role: "radio", class: `seg-btn${v === current ? " on" : ""}`, "aria-checked": String(v === current), onclick: (e) => { set(v); apply(); for (const b of seg.children) { const on = b === e.currentTarget; b.classList.toggle("on", on); b.setAttribute("aria-checked", String(on)); } } }, text)));
    return slidingPill(seg, ".on");
  }
  function toggle(label, current, set) {
    const b = h("button", { type: "button", class: "switch", role: "switch", "aria-checked": String(current), "aria-label": label, onclick: () => { current = !current; b.setAttribute("aria-checked", String(current)); set(current); } }, h("i"));
    return b;
  }
  /** Cards or dots where the choice is something to look at. */
  function pictures(label, options, current, set, draw) {
    const wrap = h("div", { class: "pictures", role: "radiogroup", "aria-label": label }, options.map(([v, text]) => h("button", { type: "button", role: "radio", "aria-checked": String(v === current), onclick: (e) => { set(v); apply(); for (const b of wrap.children) b.setAttribute("aria-checked", String(b === e.currentTarget)); }, ...draw(v).props }, draw(v).kids, h("span", {}, text))));
    return wrap;
  }

  async function exportChats() {
    try {
      const all = await Promise.all((await ctx.chats.refresh()).map((c) => api.chat(c.id)));
      const url = URL.createObjectURL(new Blob([JSON.stringify(all, null, 2)], { type: "application/json" }));
      h("a", { href: url, download: "retrievix-chats.json" }).click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) { toast(e.friendly || "Couldn’t export the chats.", { kind: "error" }); }
  }
  async function wipe() {
    if (!(await confirmDialog({ title: "Delete all chats?", message: "Every chat, rating and insight from this browser is removed for good. Your documents stay.", confirm: "Delete all", danger: true }))) return;
    try { const r = await api.deleteChats(); toast(`${plural(r.deleted, "chat")} deleted`, { kind: "ok" }); await ctx.chats.refresh(); paint(); } catch (e) { toast(e.friendly || "Couldn’t delete the chats.", { kind: "error" }); }
  }
  async function reindex(e) {
    const b = e.currentTarget; b.disabled = true; b.textContent = "Checking…";
    try { const r = await api.reindex(false); toast(r.added || r.removed ? `Index updated: ${r.added} added, ${r.removed} removed.` : "Everything was already up to date.", { kind: "ok" }); await ctx.refreshHealth(); }
    catch (err) { toast(err.friendly || "Re-indexing failed.", { kind: "error" }); }
    b.disabled = false; b.textContent = "Re-index";
  }

  const pages = {
    look: () => [
      group("Theme", pictures("Theme", THEMES, prefs.theme, (v) => { prefs.theme = v; }, (v) => ({ props: { class: "theme-card" }, kids: h("span", { class: `swatch-page ${v}`, "aria-hidden": "true" }, h("i"), h("i"), h("i")) }))),
      group("Accent colour", pictures("Accent colour", ACCENTS, prefs.accent, (v) => { prefs.accent = v; }, (v) => ({ props: { class: "accent-dot", dataset: { accent: v } }, kids: h("i", { "aria-hidden": "true" }) }))),
      group("Feel",
        row("Glass", "Solid is the easiest to read and the lightest to draw.", choice("Glass", [["clear", "Clear"], ["frosted", "Frosted"], ["solid", "Solid"]], prefs.glass, (v) => { prefs.glass = v; })),
        row("Movement", "Full follows your cursor. Calm only animates pages.", choice("Movement", [["full", "Full"], ["calm", "Calm"], ["off", "Off"]], prefs.motion, (v) => { prefs.motion = v; })),
        row("Text size", "", choice("Text size", [["small", "Small"], ["normal", "Normal"], ["large", "Large"]], prefs.text, (v) => { prefs.text = v; })),
        row("Open Retrievix on", "", createSelect({ label: "Start page", value: prefs.start, options: [["home", "Home"], ["chat", "Chat"], ["search", "Search"], ["library", "Library"]], onChange: (v) => { prefs.start = v; } })))],
    answers: () => {
      const hs = ctx.health(), [writer, note] = answerStatus(hs.llm_targets), on = hs.llm_targets?.length, site = (href, text) => h("a", { href, target: "_blank", rel: "noopener noreferrer" }, text), code = (t) => h("code", { class: "inline" }, t);
      return [
        group("Who writes the answers", row(writer, note, h("span", { class: `chip ${on ? "" : "warn"}` }, on ? "Connected" : "Quotes only")),
          on ? h("ul", { class: "rows" }, hs.llm_targets.map((t) => h("li", {}, h("div", {}, h("span", { class: `dot ${t.available ? "ok" : "warn"}` }), h("span", { class: "row-main" }, `${llmName(t.provider)} · ${t.model}`), h("span", { class: "row-note" }, t.available ? "Ready" : "Resting")))))
            : h("div", { class: "how" }, h("p", {}, "Right now you get exact quotes from your files. To get answers written for you, add a free key:"),
              h("ol", { class: "guide-steps" }, [["Get a key from ", site("https://console.groq.com/keys", "Groq"), " or ", site("https://aistudio.google.com/apikey", "Google AI Studio"), "."], ["Open the ", code(".env"), " file in the project folder and paste it after ", code("GROQ_API_KEY="), " or ", code("GEMINI_API_KEY="), "."], ["Restart Retrievix. With Docker, run ", code("docker compose up -d"), "."]].map((s, i) => h("li", {}, h("span", { class: "guide-n", "aria-hidden": "true" }, i + 1), h("span", {}, s)))))),
        group("How answers look",
          row("Length", "How much to write, or how many passages to quote.", choice("Answer length", [["short", "Short"], ["normal", "Balanced"], ["detailed", "Detailed"]], prefs.length, (v) => { prefs.length = v; })),
          row("Show the search steps", "How each question was split, searched and checked.", toggle("Show the search steps", prefs.steps, (v) => { prefs.steps = v; })),
          row("Suggest what to ask next", "", toggle("Suggest what to ask next", prefs.nextUp, (v) => { prefs.nextUp = v; }))),
        group("Typing", row("Send with", "The other combination adds a new line.", choice("Send with", [["enter", "Enter"], ["mod", "Ctrl + Enter"]], prefs.sendKey, (v) => { prefs.sendKey = v; })))];
    },
    data: () => {
      const hs = ctx.health(), n = ctx.chats.list().length;
      return [
        group("Library", row(plural(hs.documents ?? 0, "document"), `${plural(hs.chunks ?? 0, "searchable passage")}. Files up to ${fmtBytes(hs.max_upload_bytes || 0)}.`, h("a", { class: "btn", href: "#/library" }, "Open library")),
          hs.read_only ? null : row("Re-index", "Checks the folder for new, changed and removed files.", h("button", { type: "button", class: "btn", onclick: reindex }, "Re-index"))),
        hs.history ? group("Chats", h("p", { class: "set-help" }, "Saved on this server and only reachable from this browser. Clearing the browser’s site data loses access to them."),
          row("Export", `${plural(n, "chat")} with answers and sources, as a JSON file.`, h("button", { type: "button", class: "btn", disabled: !n, onclick: exportChats }, "Export")),
          row("Delete all chats", "Also clears your insights.", h("button", { type: "button", class: "btn danger-ghost", disabled: !n, onclick: wipe }, "Delete all"))) : null,
        group("This browser", row("Recent searches", prefs.searches.length ? `${prefs.searches.length} remembered.` : "None remembered.", h("button", { type: "button", class: "btn", disabled: !prefs.searches.length, onclick: () => { prefs.searches = []; paint(); } }, "Clear")),
          hs.auth_required ? row("Access key", "Kept for this tab only.", h("button", { type: "button", class: "btn", onclick: ctx.askKey }, prefs.apiKey ? "Change" : "Add")) : null)];
    },
    about: () => {
      const hs = ctx.health(), mod = navigator.platform?.startsWith("Mac") ? "⌘" : "Ctrl", enter = prefs.sendKey === "enter";
      const keys = [[[mod, "K"], "Jump to anything"], [["/"], "Ask a question"], [enter ? ["Enter"] : [mod, "Enter"], "Send"], [enter ? ["Shift", "Enter"] : ["Enter"], "New line"], [["Esc"], "Close a window"]];
      const facts = [["Status", hs.status === "ok" ? "Running" : "Having trouble"], ["Version", hs.version], ["Search models", hs.demo_mode ? "Offline stand-ins (demo quality)" : "Running on this server"], ["Extra tools", hs.tools?.length ? hs.tools.join(", ").replace(/_/g, " ") : "None"]];
      const list = (items) => h("dl", { class: "facts" }, items.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v))));
      return [group("Retrievix", list(facts), row("API reference", "For developers.", h("a", { class: "btn", href: "/docs", target: "_blank", rel: "noopener" }, "Open"))),
        group("Keyboard", list(keys.map(([k, v]) => [k.map((x) => h("kbd", {}, x)), v])))];
    },
  };
  function paint() { mount(body, pages[tab]()); }
  return { el, show({ rest }) {
    tab = pages[rest] ? rest : "look"; document.title = `Settings · ${ctx.health().app_name || "Retrievix"}`;
    for (const a of tabs.children) { const on = a.dataset.tab === tab; a.classList.toggle("on", on); on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); }
    paint(); reveal(body);
    if (tab === "data") ctx.chats.refresh().then(() => tab === "data" && paint());
  } };
}
