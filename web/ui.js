"use strict";
// Shared parts of the interface: icons, marks, frames. No data access here.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// One icon set: 20 px grid, 1.6 px round strokes.
const ICONS = {
  dashboard: "M3 10.5 10 4l7 6.5M5 9v7.5h10V9M8.5 16.5v-4h3v4", queue: "M4 5h12M4 10h12M4 15h7", campaigns: "M5 6.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM15 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM8 17.500a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM6.900 5.200l6.200 1.300M5.500 6.400l1.900 7.200M9.300 14l4.300-5.500",
  complaints: "M5 2.500h7l3.500 3.500v11.500H5zM12 2.500V6h3.500M7.500 10h5M7.500 13h5", ownership: "M8 9.500a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM2.500 16.500c.4-3 2.500-4.500 5.500-4.500 1.200 0 2.200.2 3 .7M12.500 14.500l1.800 1.800 3.200-3.600",
  intel: "M4 3.500h12v5H4zM4 11.500h12v5H4zM7 6h.01M7 14h.01M10 6h3M10 14h3", monitor: "M2.500 10h3.200l2-5 4 10 2-5h3.800", notices: "M4 3.500h12v13H4zM7 7h6M7 10h6M7 13h3",
  records: "M3.500 4h13v12h-13zM3.500 8h13M3.500 12h13M8.500 4v12", audit: "M10 17.500a7.500 7.500 0 1 0 0-15 7.500 7.500 0 0 0 0 15ZM10 5.800V10l3 1.800", admin: "M4 6h7M15 6h1M4 14h1M9 14h7M13 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM7 16a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z",
  search: "M9 15A6 6 0 1 0 9 3a6 6 0 0 0 0 12ZM13.500 13.500 17 17", menu: "M3 5.500h14M3 10h14M3 14.500h14", close: "M5 5l10 10M15 5 5 15", check: "M4.500 10.500l3.500 3.500 7.500-8", arrow: "M4 10h12M11.500 5.500 16 10l-4.500 4.500", chevron: "M7.500 5l5 5-5 5",
  clock: "M10 16.500a6.500 6.500 0 1 0 0-13 6.500 6.500 0 0 0 0 13ZM10 6.500V10l2.200 1.500", alert: "M10 3 2.500 16.500h15zM10 8v4M10 14.300v.01", plus: "M10 4v12M4 10h12", minus: "M4 10h12", fit: "M3.500 7.500v-4h4M12.500 3.500h4v4M16.500 12.500v4h-4M7.500 16.500h-4v-4",
  file: "M5 2.500h7l3.500 3.500v11.500H5zM12 2.500V6h3.500", bell: "M5.500 13.500V9a4.500 4.500 0 0 1 9 0v4.500l1.500 1.500H4zM8.300 17.200h3.400", lock: "M5 9h10v7.500H5zM7 9V6.500a3 3 0 0 1 6 0V9", out: "M8 3.500H4v13h4M12 6.500l3.500 3.500-3.500 3.500M15.500 10H8", external: "M8 4H4v12h12v-4M11.500 4H16v4.500M16 4l-7 7", flag: "M5 17V3.500h9.500l-2 3.500 2 3.500H5",
};
const icon = (n, cls = "") => `<svg class="icon ${cls}" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="${ICONS[n]}"/></svg>`;

// The line language: the same strokes stand for the same links everywhere.
const REL = { strong: "Strong", suspected: "Suspected", held: "Held", confirmed: "Officer-confirmed", removed: "Removed", active: "In use", weak: "Weak" };
const lineKey = (k) => `<svg class="linekey ${k}" viewBox="0 0 26 10" aria-hidden="true" focusable="false">${k === "strong" || k === "confirmed" ? `<path d="M1 3h24M1 7h24"/>` : `<path d="M1 5h24"/>`}</svg>`;
const relKind = (l) => (l.status === "held" || l.status === "removed" ? l.status : l.confirmed ? "confirmed" : l.tier);
const rel = (k, text) => `<span class="rel ${esc(k)}">${lineKey(k)}${esc(text || REL[k] || k)}</span>`;

// Suggestion, decision, waiting: never colour alone.
const mark = (kind, text) => `<span class="mark ${kind}">${kind === "confirmed" ? icon("check") : kind === "waiting" ? icon("clock") : `<i class="ring" aria-hidden="true"></i>`}<span>${text}</span></span>`;
const badge = (lvl, pct) => `<span class="badge ${esc(lvl)}">${esc(lvl || "Not assessed")}${pct !== undefined && pct !== null && pct !== "" ? ` <b>${esc(pct)}%</b>` : ""}</span>`;
const tag = (t) => `<span class="tag">${esc(t)}</span>`;
const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
const weight = (w) => `<span class="weight"><i style="width:${Math.max(4, Math.round(Math.min(1, w) * 100))}%"></i></span><span class="num">${Number(w).toFixed(2)}</span>`;

const when = (ts) => {                      // stored in UTC; shown in Indian time and labelled
  if (!ts) return "—";
  if (!/T.*(Z|[+-]\d\d:\d\d)$/.test(ts)) return esc(String(ts).replace("T", " ").slice(0, 19));
  return `<time datetime="${esc(ts)}">${esc(new Date(new Date(ts).getTime() + 19800000).toISOString().replace("T", " ").slice(0, 19) + " IST")}</time>`;
};

// ------------------------------------------------------------------ frames
const pageHead = (title, { crumb = "", sub = "", actions = "", marks = "" } = {}) => `<header class="page-head">${crumb ? `<nav class="crumbs" aria-label="Breadcrumb">${crumb}</nav>` : ""}
  <div class="page-title"><h1 tabindex="-1">${title}</h1>${marks}${actions ? `<div class="actions">${actions}</div>` : ""}</div>${sub ? `<p class="lede">${sub}</p>` : ""}</header>`;
const crumb = (href, label, here) => `<a href="${href}">${label}</a>${icon("chevron")}<span aria-current="page">${here}</span>`;
const panel = (title, body, { cls = "", note = "", actions = "", id = "" } = {}) => `<section class="panel ${cls}"${id ? ` id="${id}"` : ""}>${title ? `<div class="panel-head"><h2>${title}</h2>${actions ? `<div class="actions">${actions}</div>` : ""}</div>` : ""}${note ? `<p class="note-line">${note}</p>` : ""}${body}</section>`;
const officerPanel = (title, body, opts = {}) => panel(title, body, { ...opts, cls: "officer " + (opts.cls || "") });
const NUMERIC = new Set(["Complaints", "No.", "New", "Duplicates", "Score", "Details", "Confidence"]);      // columns whose heading sits over right-aligned numbers
// each cell carries its heading, so on a phone a row can be read as a card
const withHeads = (html) => {
  const t = document.createElement("template"); t.innerHTML = html;
  const heads = $$("thead th", t.content).map((h) => ($(".sr", h) ? "" : h.textContent));
  $$("tbody > tr", t.content).forEach((r) => [...r.children].forEach((c, i) => { if (c.colSpan === 1) c.dataset.h = heads[i] || ""; }));
  return t.innerHTML;
};
const table = (heads, rows, { empty = "Nothing here yet.", cls = "", id = "", label = "" } = {}) => withHeads(`<div class="tbl ${cls}" tabindex="0" role="region" aria-label="${esc(label || "Table")}"><table${id ? ` id="${id}"` : ""}><thead><tr>${heads.map((h) => `<th scope="col"${NUMERIC.has(h) ? ` class="n"` : ""}>${h || `<span class="sr">Actions</span>`}</th>`).join("")}</tr></thead><tbody>${rows.length ? rows.join("") : `<tr><td class="empty" colspan="${heads.length}">${empty}</td></tr>`}</tbody></table></div>`);
const kv = (pairs, cls = "") => `<dl class="kv ${cls}">${pairs.filter(Boolean).map(([k, v]) => `<div><dt>${k}</dt><dd>${v === "" || v === undefined || v === null ? "—" : v}</dd></div>`).join("")}</dl>`;
const notice = (kind, body) => `<div class="msg ${kind}">${icon(kind === "ok" ? "check" : kind === "info" ? "file" : "alert")}<div>${body}</div></div>`;
const emptyState = (title, body, action = "") => `<div class="empty-state"><h2>${title}</h2><p>${body}</p>${action}</div>`;
const skeleton = () => `<div class="skeleton" role="status"><span class="sr">Loading…</span><i class="sk-title"></i><i class="sk-line"></i><div><i></i><i></i></div><i class="sk-block"></i></div>`;

function toast(msg, ms = 4000, kind = "") {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast " + kind; clearTimeout(t._h);
  t._h = setTimeout(() => t.classList.add("hidden"), ms);
}
const fail = (e) => toast(e.message, 7000, "bad");

// In-page replacement for prompt(): resolves to the remarks text, or null if cancelled. `effect` is trusted markup.
function askRemarks(title, { effect = "", confirm = "Confirm", danger = false, remarks = true } = {}) {
  return new Promise((resolve) => {
    const m = $("#modal"), ok = $("#modalOk"), txt = $("#modalText");
    $("#modalTitle").textContent = title; $("#modalEffect").innerHTML = effect; txt.value = ""; $("#modalNote").classList.toggle("hidden", !remarks);
    ok.textContent = confirm; ok.className = danger ? "danger solid" : "primary";
    let out = null;
    $("#modalForm").onsubmit = (e) => { e.preventDefault(); out = txt.value; m.close(); };
    $("#modalCancel").onclick = () => m.close();
    m.onclose = () => { m.onclose = null; resolve(out); };
    m.showModal(); (remarks ? txt : ok).focus();
  });
}

// Tabs with arrow keys. `onPick` gets the tab's data-t.
function bindTabs(root, onPick) {
  const tabs = $$("[role=tab]", root);
  const pick = (b, focus) => { tabs.forEach((x) => { const on = x === b; x.classList.toggle("on", on); x.setAttribute("aria-selected", on); x.tabIndex = on ? 0 : -1; }); if (focus) b.focus(); onPick(b.dataset.t); };
  tabs.forEach((b, i) => {
    b.onclick = () => pick(b);
    b.onkeydown = (e) => { const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[e.key]; if (to === undefined) return; e.preventDefault(); pick(tabs[(to + tabs.length) % tabs.length], true); };
  });
}
