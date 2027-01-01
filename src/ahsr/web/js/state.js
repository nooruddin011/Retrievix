// Preferences. localStorage may be unavailable (private mode, blocked): fall back to memory.
const mem = new Map();
const backend = (kind) => { try { const s = window[kind]; s.setItem("_t", "1"); s.removeItem("_t"); return s; } catch { return null; } };
const local = backend("localStorage"), session = backend("sessionStorage");

function read(store, key, fallback) {
  try { const raw = store ? store.getItem(key) : mem.get(key); return raw == null ? fallback : JSON.parse(raw); } catch { return fallback; }
}
function write(store, key, value) {
  const raw = JSON.stringify(value);
  try { store ? store.setItem(key, raw) : mem.set(key, raw); } catch { mem.set(key, raw); }
}

export const prefs = {
  get theme() { return read(local, "hs.theme", "system"); },
  set theme(v) { write(local, "hs.theme", v); },
  get glass() { return read(local, "hs.glass", "frosted"); },
  set glass(v) { write(local, "hs.glass", v); },
  get accent() { return read(local, "hs.accent", "retrievix"); },
  set accent(v) { write(local, "hs.accent", v); },
  get motion() { return read(local, "hs.motion", "full"); },
  set motion(v) { write(local, "hs.motion", v); },
  get text() { return read(local, "hs.text", "normal"); },
  set text(v) { write(local, "hs.text", v); },
  get length() { return read(local, "hs.length", "normal"); },
  set length(v) { write(local, "hs.length", v); },
  get sendKey() { return read(local, "hs.sendKey", "enter"); },
  set sendKey(v) { write(local, "hs.sendKey", v); },
  get steps() { return read(local, "hs.steps", true); },
  set steps(v) { write(local, "hs.steps", v); },
  get nextUp() { return read(local, "hs.nextUp", true); },
  set nextUp(v) { write(local, "hs.nextUp", v); },
  get start() { return read(local, "hs.start", "home"); },
  set start(v) { write(local, "hs.start", v); },
  get searches() { return read(local, "hs.searches", []); },
  set searches(v) { write(local, "hs.searches", v); },
  get demoDismissed() { return read(session, "hs.demo", false); },
  set demoDismissed(v) { write(session, "hs.demo", v); },
  // The API key lives in sessionStorage only: it disappears with the tab.
  get apiKey() { return read(session, "hs.key", ""); },
  set apiKey(v) { write(session, "hs.key", v); },
};

/** Most recent first, without repeats. */
export function remember(list, item, max = 8) { return [item, ...list.filter((x) => x.toLowerCase() !== item.toLowerCase())].slice(0, max); }

/** This browser's random name. Saved chats belong to it, so it is as private as a password. */
export function clientId() {
  let id = read(local, "hs.client", "");
  if (!id) { id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join(""); write(local, "hs.client", id); }
  return id;
}

export function applyTheme() {
  const t = prefs.theme;
  for (const k of ["glass", "accent", "motion", "text"]) document.documentElement.dataset[k] = prefs[k];
  if (t === "system") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", t);
}
