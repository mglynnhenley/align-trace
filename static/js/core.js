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
  if (!response.ok) throw new Error(result.error || "The request failed. Try again.");
  return result;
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
