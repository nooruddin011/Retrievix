import { api } from "../api.js";
import { fmtBytes, h, icon, mount, plural } from "../dom.js";
import { applyTheme, prefs } from "../state.js";
import { answerStatus, llmName } from "../writer.js";
import { confirmDialog } from "../ui/dialogs.js";
import { toast } from "../ui/feedback.js";
import { slidingPill } from "../ui/glass.js";

const KEYS = [["Ctrl K", "Open the command palette"], ["/", "Ask a question"], ["Enter", "Send"], ["Shift Enter", "New line"], ["Esc", "Close a window"]];

export function SettingsView(ctx) {
  const body = h("div", { class: "settings" });
  const el = h("section", { class: "view view-settings" }, h("header", { class: "view-head" }, h("div", {}, h("h1", {}, "Settings"), h("p", { class: "lede" }, "Appearance is remembered by this browser. Everything about the server is set in its .env file."))), body);
  const row = (label, note, control) => h("div", { class: "set-row" }, h("div", {}, h("strong", {}, label), note ? h("p", {}, note) : null), control);
  const group = (title, ...rows) => h("section", { class: "card" }, h("header", { class: "card-head" }, h("h2", {}, title)), rows);
  function choice(label, options, current, set) {
    const seg = h("div", { class: "seg", role: "radiogroup", "aria-label": label }, options.map(([v, text]) => h("button", { type: "button", role: "radio", class: `seg-btn${v === current ? " on" : ""}`, "aria-checked": String(v === current), onclick: (e) => { set(v); applyTheme(); ctx.repaintTheme(); for (const b of seg.children) { const on = b === e.currentTarget; b.classList.toggle("on", on); b.setAttribute("aria-checked", String(on)); } } }, text)));
    return slidingPill(seg, ".on");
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
  function paint() {
    const hs = ctx.health(), [writer, note] = answerStatus(hs.llm_targets), n = ctx.chats.list().length;
    mount(body,
      group("Appearance", row("Theme", "", choice("Theme", [["system", "System"], ["light", "Beige"], ["dark", "Matte black"]], prefs.theme, (v) => { prefs.theme = v; })),
        row("Glass", "Solid is easiest to read and lightest on older computers.", choice("Glass", [["clear", "Clear"], ["frosted", "Frosted"], ["solid", "Solid"]], prefs.glass, (v) => { prefs.glass = v; }))),
      group("Answers", row(writer, note, h("span", { class: `chip ${hs.llm_targets?.length ? "" : "warn"}` }, hs.llm_targets?.length ? "Connected" : "Quotes only")),
        hs.llm_targets?.length ? h("ul", { class: "rows" }, hs.llm_targets.map((t) => h("li", {}, h("div", {}, h("span", { class: `dot ${t.available ? "ok" : "warn"}` }), h("span", { class: "row-main" }, `${llmName(t.provider)} · ${t.model}`), h("span", { class: "row-note" }, t.available ? "Ready" : "Resting")))))
          : h("p", { class: "set-help" }, "Groq and Gemini both have free plans. Put a key in .env as ", h("code", { class: "inline" }, "GROQ_API_KEY"), " or ", h("code", { class: "inline" }, "GEMINI_API_KEY"), ", then restart. Get one from ", h("a", { href: "https://console.groq.com/keys", target: "_blank", rel: "noopener noreferrer" }, "Groq"), " or ", h("a", { href: "https://aistudio.google.com/apikey", target: "_blank", rel: "noopener noreferrer" }, "Google AI Studio"), ".")),
      hs.history ? group("Your chats", h("p", { class: "set-help" }, "Saved on this server, and only reachable from this browser. Clearing the browser’s site data loses access to them."), row("Export", `${plural(n, "chat")}, with answers and sources, as a JSON file.`, h("button", { type: "button", class: "btn", disabled: !n, onclick: exportChats }, icon("download", 16), "Export")), row("Delete", "Also clears your insights.", h("button", { type: "button", class: "btn danger-ghost", disabled: !n, onclick: wipe }, icon("trash", 16), "Delete all"))) : null,
      group("System", h("dl", { class: "facts" }, [["Status", hs.status === "ok" ? "Running" : "Having trouble"], ["Version", hs.version], ["Search models", hs.demo_mode ? "Offline stand-ins (demo quality)" : "Running on this server"], ["Index", `${plural(hs.chunks ?? 0, "passage")} in ${plural(hs.documents ?? 0, "document")}`], ["Extra tools", hs.tools?.length ? hs.tools.join(", ").replace(/_/g, " ") : "None"], ["Uploads", hs.read_only ? "Turned off (read-only)" : `Up to ${fmtBytes(hs.max_upload_bytes || 0)} per file`]].map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v)))),
        hs.auth_required ? row("Access key", "Kept for this tab only.", h("button", { type: "button", class: "btn", onclick: ctx.askKey }, icon("key", 16), prefs.apiKey ? "Change" : "Add")) : null,
        row("API reference", "For developers.", h("a", { class: "btn", href: "/docs", target: "_blank", rel: "noopener" }, icon("code", 16), "Open"))),
      group("Keyboard", h("dl", { class: "facts" }, KEYS.map(([k, v]) => h("div", {}, h("dt", {}, k.split(" ").map((x) => h("kbd", {}, x))), h("dd", {}, v))))));
  }
  return { el, show() { document.title = `Settings · ${ctx.health().app_name || "Retrievix"}`; paint(); ctx.chats.refresh().then(paint); }, repaint: () => {} };
}
