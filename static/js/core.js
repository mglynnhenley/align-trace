"use strict";
/* Shared DOM, request and formatting helpers used by every page. */

const $ = (selector, parent = document) => parent.querySelector(selector);
const $$ = (selector, parent = document) => [...parent.querySelectorAll(selector)];
const isRenderable = value => value !== null && value !== undefined && value !== false;
let toastTimeout;

function node(name, attributes = {}, ...children) {
  const element = document.createElement(name);
  for (const [attribute, value] of Object.entries(attributes)) {
    if (isRenderable(value)) element.setAttribute(attribute, value === true ? "" : value);
  }
  element.append(...children.flat(Infinity).filter(isRenderable));
  return element;
}

/* Replaces an element's children, skipping empty values the way node() does. */
function setContent(element, ...children) {
  element.replaceChildren(...children.flat(Infinity).filter(isRenderable));
}

function icon(name) {
  const namespace = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(namespace, "svg");
  const use = document.createElementNS(namespace, "use");
  use.setAttribute("href", "#i-" + name);
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
}

function button(text, className = "secondary", symbol) {
  return node("button", { type: "button", class: "button " + className }, symbol && icon(symbol), text);
}

async function api(path, method = "GET", data) {
  const options = method === "GET" ? {} : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  };
  const response = await fetch(path, options);
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(result.error || "The request failed. Try again."), { status: response.status });
  return result;
}

// Like api(), but resolves to null when the endpoint does not exist yet (404), so a page can say so instead of failing.
async function apiIfAvailable(path) {
  try { return await api(path); }
  catch (error) { if (error.status === 404) return null; throw error; }
}

function externalLink(value, text = value) {
  try {
    const url = new URL(value);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return text;
    return node("a", { href: url.href, target: "_blank", rel: "noopener noreferrer" }, text);
  } catch {
    return text;
  }
}

function fields(record) {
  return node("dl", { class: "definition-list" }, Object.entries(record).filter(([, value]) => value)
    .map(([field, value]) => [node("dt", {}, field), node("dd", {}, field === "URL" ? externalLink(value) : value)]));
}

// Splits "#view?query" into the view key and its query parameters.
function parseHash() {
  const [key, query = ""] = location.hash.slice(1).split("?");
  return [key, new URLSearchParams(query)];
}

function markCurrent(links, isCurrent) {
  for (const link of links) {
    if (isCurrent(link)) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

function showError(element, text) {
  element.textContent = text;
  element.hidden = !text;
}

function flash(text) {
  const toast = $("#toast");
  toast.textContent = text;
  toast.hidden = false;
  clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => { toast.hidden = true; }, 6000);
}

const plural = (count, word, many = word + "s") => `${count} ${count === 1 ? word : many}`;

function shorten(text, limit) {
  return text.length <= limit ? text : text.slice(0, limit - 1).trimEnd() + "…";
}

const oneLine = text => String(text ?? "").replace(/\s+/g, " ").trim();

/* The first sentence of `text`, cut to about `limit` characters. A very short first sentence says too little on its
   own, so the line then runs on into the next. */
function firstSentence(text, limit = 120) {
  const value = oneLine(text);
  const sentence = value.match(/^.+?[.!?](?=\s|$)/)?.[0] || value;
  return shorten(sentence.length < 40 ? value : sentence, limit);
}

/* An item's quick view: one summary line, then everything else behind "Show details". When the summary line had to
   cut the text, the full text opens the details. Pass `open` to start expanded and `onToggle` to remember the state. */
function summaryWithDetails(text, details = [], { open = false, onToggle } = {}) {
  const line = firstSentence(text);
  const body = [line !== oneLine(text) && node("p", { class: "item-full-text" }, text), details].flat(Infinity)
    .filter(value => isRenderable(value) && value !== "");
  const more = body.length > 0 && node("details", { class: "item-details", open: open || null },
    node("summary", {}, "Show details"), node("div", { class: "item-details-body" }, body));
  if (more && onToggle) more.addEventListener("toggle", () => onToggle(more.open));
  return [line && node("p", { class: "item-summary" }, line), more];
}

/* A button that runs `action` once per click, disabled while it runs. Failures are shown as a toast. */
function actionButton(label, action, className = "secondary", symbol) {
  const control = button(label, className, symbol);
  control.addEventListener("click", async () => {
    control.disabled = true;
    try { await action(); }
    catch (error) { flash(error.message); }
    finally { control.disabled = false; }
  });
  return control;
}

/* A <select> from [value, label] pairs. */
function selectControl(choices, value = "", attributes = {}) {
  const control = node("select", attributes, choices.map(([key, label]) => node("option", { value: key }, label)));
  control.value = value;
  return control;
}

function showMoreRow(container, label, onClick) {
  const more = button(label, "secondary");
  more.addEventListener("click", onClick);
  const row = node("div", { class: "source-history-row" }, more);
  container.append(row);
  return row;
}

/* Renders the first `size` items, then a control that reveals the rest in place. Hidden items are rendered only on demand. */
function appendCollapsed(container, items, renderItem, size = 5) {
  container.append(...items.slice(0, size).map(renderItem));
  const hidden = items.slice(size);
  if (!hidden.length) return;
  const row = showMoreRow(container, `Show ${hidden.length} more`, () => {
    const revealed = hidden.map(renderItem);
    row.replaceWith(...revealed);
    revealed[0].querySelector("summary, button, a")?.focus();
  });
}
