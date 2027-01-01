import { ApiError } from "../api.js";
import { h, icon } from "../dom.js";

const MAX_VISIBLE = 3;               // a batch of uploads must not bury the page
let host;
export function toast(message, { kind = "info", timeout = 4500 } = {}) {
  host ||= document.body.appendChild(h("div", { id: "toasts", role: "status", "aria-live": "polite" }));
  const t = h("div", { class: `toast ${kind}` }, icon(kind === "error" ? "alert" : kind === "ok" ? "check" : "info", 16), h("span", {}, message),
    h("button", { type: "button", class: "icon-btn sm", "aria-label": "Dismiss", onclick: () => t.remove() }, icon("x", 14)));
  host.append(t);
  while (host.children.length > MAX_VISIBLE) (host.querySelector(".toast:not(.error)") || host.firstElementChild).remove();
  if (timeout) setTimeout(() => t.remove(), timeout);
  return t;
}

export function errorBlock({ title = "Something went wrong", message, onRetry }) {
  return h("div", { class: "notice error", role: "alert" }, icon("alert", 18),
    h("div", { class: "notice-body" }, h("strong", {}, title), h("p", {}, message)),
    onRetry ? h("button", { type: "button", class: "btn", onclick: onRetry }, "Try again") : null);
}

/** A failed load, explained: what happened in plain words, and the thing most likely to fix it. */
export function problem(e, { title, retry }) {
  const reload = h("button", { type: "button", class: "btn primary", onclick: () => location.reload() }, "Reload page"), again = h("button", { type: "button", class: "btn primary", onclick: () => retry() }, "Try again");
  if (!(e instanceof ApiError)) { console.error(e); return guide({ title: "This page needs a quick reload", body: "Retrievix was probably updated while it was open.", actions: [reload] }); }
  if (e.code === "network") return guide({ title: "Retrievix isn’t running", body: "Start it again. With Docker Desktop: open Containers and press play next to retrievix-app. Your documents and chats are safe.", actions: [again] });
  return guide({ title, body: e.friendly, actions: [again, h("a", { class: "btn", href: "#/library" }, "Review documents")] });
}

/** A page with nothing to show yet: says what will appear here and how to get it. */
export function guide({ title, body, steps = [], actions = [] }, ...extra) {
  return h("section", { class: "guide" }, h("h2", {}, title), body ? h("p", {}, body) : null,
    steps.length ? h("ol", { class: "guide-steps" }, steps.map((s, i) => h("li", {}, h("span", { class: "guide-n", "aria-hidden": "true" }, i + 1), h("span", {}, s)))) : null,
    actions.length ? h("div", { class: "empty-actions" }, actions) : null, extra);
}

export function notice(kind, title, message, actions = []) {
  return h("div", { class: `notice ${kind}` }, icon(kind === "warn" ? "alert" : "info", 18),
    h("div", { class: "notice-body" }, title ? h("strong", {}, title) : null, message ? h("p", {}, message) : null), ...actions);
}

export function emptyState({ title, body, actions = [] }) {
  return h("div", { class: "empty" }, h("h2", {}, title), body ? h("p", {}, body) : null, actions.length ? h("div", { class: "empty-actions" }, actions) : null);
}

/** Politely announce a result to screen readers (the visible UI updates are not live regions). */
export function announce(message) {
  const live = document.getElementById("sr-live");
  if (!live) return;
  live.textContent = "";
  setTimeout(() => { live.textContent = message; }, 50);
}

export function skeleton(lines = 3) {
  return h("div", { class: "skeleton", "aria-hidden": "true" }, Array.from({ length: lines }, (_, i) => h("i", { style: { width: `${92 - i * 14}%` } })));
}
