"use strict";
// Vestige Intel screens. Plain JS, no build step. Every string from complaints or captured pages is escaped (hostile input).
let ME = null, SEQ = 0, HERE = "";
const STALE = new Error("the page changed");
const can = (p) => ME && ME.permissions.includes(p);
const off = (p) => (can(p) ? "" : `disabled title="Your role cannot do this"`);

async function api(path, opts = {}) {
  const o = { headers: {}, credentials: "same-origin", ...opts };
  if (o.body && !(o.body instanceof FormData)) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(o.body); }
  let r;
  try { r = await fetch(path, o); } catch { throw new Error("The app is not answering. Check that it is still running on this computer, then try again."); }
  if (r.status === 401 && path !== "/api/login") { showLogin(); throw new Error("You are signed out. Sign in again."); }
  const data = (r.headers.get("content-type") || "").includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error((data && (typeof data.detail === "string" ? data.detail : data.detail && JSON.stringify(data.detail))) || data || r.statusText);
  return data;
}
const post = (path, body) => api(path, { method: "POST", body });
const page = async (path) => { const n = SEQ, d = await api(path); if (n !== SEQ) throw STALE; return d; };   // drops answers for a page already left
// Runs an action with its button held, so a second click cannot send it twice.
async function run(btn, fn) {
  if (btn) { btn.disabled = true; btn.setAttribute("aria-busy", "true"); }
  try { await fn(); } catch (e) { if (e !== STALE) fail(e); } finally { if (btn) { btn.disabled = false; btn.removeAttribute("aria-busy"); } }
}
const runSummary = (r) => !r || typeof r !== "object" ? "" : r.complaints !== undefined ? `${plural(r.complaints, "complaint")}, ${plural(r.websites, "website")}, ${plural(r.campaigns, "suspected campaign")}.` : r.websites !== undefined ? `${plural(r.websites, "website")} checked.` : "";

const EVIDENCE = { url: "Same web address", domain: "Same website", upi: "Same UPI ID", bank_account: "Same bank account", crypto_wallet: "Same crypto wallet", phone: "Same phone number", whatsapp: "Same phone number", email: "Same e-mail",
  telegram: "Same Telegram handle", instagram: "Same Instagram handle", facebook: "Same Facebook page", social_handle: "Same social media handle", payment_link: "Same payment link", kit_exact: "Identical page layout", kit_near: "Similar page layout", method: "Same story wording",
  lookalike_sibling: "Look-alike website names", ip: "Same hosting address", nameserver_set: "Same name servers", cert_fingerprint: "Same security certificate" };
const TYPES = { url: "Web address", domain: "Website", upi: "UPI ID", bank_account: "Bank account", crypto_wallet: "Crypto wallet", phone: "Phone", whatsapp: "WhatsApp", email: "E-mail", telegram: "Telegram", instagram: "Instagram", facebook: "Facebook", social_handle: "Social media handle",
  payment_link: "Payment link", kit_exact: "Page layout", kit_near: "Similar layout", ip: "Hosting address", nameserver_set: "Name servers", cert_fingerprint: "Certificate" };
const words = (s) => { const t = String(s ?? "").replace(/_/g, " ").replace(/\b(kyc|upi|ip|url)\b/g, (x) => x.toUpperCase()); return t.charAt(0).toUpperCase() + t.slice(1); };
const typeName = (t) => TYPES[t] || words(t);
const KINDS = { web: "Website", kit: "Page layout", method: "Story wording", infra: "Hosting" };      // kinds of evidence, in plain words
const kindName = (k) => KINDS[k] || words(k);
const cut = (s, n) => (String(s).length > n ? String(s).slice(0, n) + "…" : String(s));
const complaintLink = (id) => `<a class="id" href="#/complaint/${esc(encodeURIComponent(id))}">${esc(id)}</a>`;
const campaignLink = (id) => `<a class="id" href="#/campaign/${esc(encodeURIComponent(id))}">${esc(id)}</a>`;

// ------------------------------------------------------------------ sign in
function showLogin() { ME = null; $("#app").classList.add("hidden"); $("#login").classList.remove("hidden"); $("#skip").classList.add("hidden"); $$("dialog[open]").forEach((d) => d.close()); }
const showPw = (on) => { $("#lp").type = on ? "text" : "password"; $("#showPw").textContent = on ? "Hide" : "Show"; $("#showPw").setAttribute("aria-pressed", on); };
$("#showPw").addEventListener("click", () => showPw($("#lp").type === "password"));
$("#loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target), b = $("button[type=submit]", e.target);
  $("#loginErr").textContent = ""; b.disabled = true;
  try { await post("/api/login", { username: f.get("username"), password: f.get("password") }); e.target.reset(); showPw(false); await boot(); }
  catch (err) { $("#loginErr").textContent = err.message === "invalid username or password" ? "That username and password do not match. Try again." : err.message; e.target.password.focus(); }
  finally { b.disabled = false; }
});
$("#logout").onclick = async () => { try { await post("/api/logout"); } catch { /* already signed out */ } showLogin(); };

async function boot() {
  ME = await api("/api/me");
  $("#login").classList.add("hidden"); $("#app").classList.remove("hidden"); $("#skip").classList.remove("hidden");
  $("#who").textContent = ME.username; $("#whoRole").textContent = words(ME.role);
  $$("#nav a[data-perm]").forEach((a) => a.classList.toggle("hidden", !can(a.dataset.perm)));
  HERE = ""; route();
}

// ------------------------------------------------------------------ shell
$$("#nav a").forEach((a) => { a.innerHTML = `${icon(a.dataset.i)}<span>${esc(a.textContent)}</span><b class="count" hidden></b>`; });
$("#logout").innerHTML = icon("out"); $("#menu").innerHTML = icon("menu"); $("#railClose").innerHTML = icon("close"); $("#findClose").innerHTML = icon("close");
$$(".find-i").forEach((s) => (s.innerHTML = icon("search")));
const drawer = (open) => { $("#rail").classList.toggle("open", open); $("#scrim").classList.toggle("hidden", !open); $("#menu").setAttribute("aria-expanded", open); if (open) $("#railClose").focus(); };
$("#menu").onclick = () => drawer(true);
$("#railClose").onclick = $("#scrim").onclick = () => { drawer(false); $("#menu").focus(); };
$("#skip").onclick = (e) => { e.preventDefault(); $("#view").focus(); };

// Counts beside the menu are work that is waiting, never decoration.
async function counts() {
  let s; try { s = await api("/api/summary"); } catch { return; }
  const q = (s.linking_stats || {}).questions || 0;
  const n = { queue: [s.pending_review, "awaiting a decision"], campaigns: [q, "open questions"], ownership: [s.owners_waiting, "shared details waiting"], notices: [s.notices_pending, "awaiting approval"], monitor: [s.alerts_open, "open alerts"] };
  for (const [k, [c, what]] of Object.entries(n)) { const b = $(`#nav a[href="#/${k}"] .count`); b.hidden = !c; b.textContent = c || ""; b.title = c ? `${c} ${what}` : ""; }
  $("#bell").innerHTML = icon("bell") + (s.alerts_open ? `<b>${s.alerts_open}</b>` : ""); $("#bell").setAttribute("aria-label", `Monitoring alerts, ${s.alerts_open} open`);
}

const ROUTES = {
  dashboard: viewDashboard, queue: viewQueue, website: viewWebsite, campaigns: viewCampaigns, campaign: viewCampaign,
  complaints: viewComplaints, complaint: viewComplaint, ownership: viewOwnership, intel: viewIntel, monitor: viewMonitor, notices: viewNotices,
  records: viewRecords, audit: viewAudit, admin: viewAdmin,
};
const PARENT = { website: "queue", campaign: "campaigns", complaint: "complaints" };
const where = () => { const [p, q] = location.hash.replace(/^#\/?/, "").split("?"); const [name, ...rest] = p.split("/"); return { name: ROUTES[name] ? name : "dashboard", arg: rest.length ? decodeURIComponent(rest.join("/")) : undefined, q: new URLSearchParams(q || "") }; };
const param = (k) => where().q.get(k) || "";
function setParam(k, val) {                 // filters and tabs live in the address, so Back and a copied link keep them
  const w = where(); if (val) w.q.set(k, val); else w.q.delete(k);
  const q = w.q.toString(); history.replaceState(null, "", location.hash.split("?")[0] + (q ? "?" + q : ""));
}
async function route() {
  if (!ME) return;
  const { name, arg } = where(), key = name + "/" + (arg || ""), same = key === HERE, y = window.scrollY, first = !HERE;
  const n = ++SEQ; HERE = key; drawer(false);
  $$("#nav a").forEach((a) => { const on = a.getAttribute("href") === "#/" + (PARENT[name] || name); a.classList.toggle("active", on); if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  const v = $("#view");
  if (!same) { v.innerHTML = skeleton(); window.scrollTo(0, 0); }
  try {
    await ROUTES[name](v, arg);
    const h = $("h1", v); document.title = (h ? h.textContent + " · " : "") + "Vestige Intel";
    if (same) window.scrollTo(0, y); else if (!first && h) h.focus({ preventScroll: true });
    counts();
  } catch (e) {
    if (e === STALE || n !== SEQ || !ME) return;
    v.innerHTML = pageHead("This page could not be loaded") + notice("bad", `<p>${esc(e.message)}</p><button type="button" id="again">Try again</button>`);
    $("#again").onclick = () => { HERE = ""; route(); };
  }
}
window.addEventListener("hashchange", route);
const refreshIf = (...names) => { if (names.includes(where().name)) route(); else counts(); };

// ------------------------------------------------------------------ find anything
const F = $("#find"); let POOL = null;
async function openFind() {
  if (!ME || document.querySelector("dialog[open]")) return;
  F.showModal(); $("#findText").value = ""; $("#findText").focus(); $("#findOut").innerHTML = `<p class="muted">Loading…</p>`; POOL = null;
  try {
    const [cs, ws, camp] = await Promise.all([api("/api/complaints"), api("/api/websites"), api("/api/campaigns")]);
    POOL = [["Campaigns", (camp.campaigns || []).map((c) => ({ href: "#/campaign/" + c.id, a: c.id, b: `${plural(c.size, "complaint")}, ${Object.keys(c.categories).map(words).join(", ")}`, t: [c.id, ...Object.keys(c.categories), ...c.key_identifiers.map((k) => k.value), ...c.members].join(" ") }))],
      ["Websites", ws.map((w) => ({ href: "#/website/" + w.website_id, a: w.URL, b: `${w["Risk Level"]} risk, ${w["Website Type"]}`, t: [w.URL, w["Final URL"], w["Website Type"], w["Risk Level"]].join(" ") }))],
      ["Complaints", cs.map((c) => ({ href: "#/complaint/" + encodeURIComponent(c.complaint_id), a: c.complaint_id, b: `${c.district}, ${c.fraud_type_name}`, t: [c.complaint_id, c.district, c.fraud_type_name, c.category_reported, c.excerpt].join(" ") }))]];
    drawFind();
  } catch (e) { $("#findOut").innerHTML = notice("bad", esc(e.message)); }
}
function drawFind() {
  if (!POOL) return;
  const q = $("#findText").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const out = POOL.map(([name, items]) => { const hit = items.filter((x) => { const t = x.t.toLowerCase(); return q.every((w) => t.includes(w)); }); return hit.length ? `<h3>${name} <span class="muted">${hit.length}</span></h3>${hit.slice(0, 6).map((x) => `<a href="${esc(x.href)}"><span class="id">${esc(x.a)}</span><span class="muted">${esc(x.b)}</span></a>`).join("")}` : ""; }).join("");
  $("#findOut").innerHTML = out || `<p class="muted">Nothing matches. Try part of a number, a web address or a district.</p>`;
}
$("#findBtn").onclick = openFind; $("#findClose").onclick = () => F.close(); $("#findText").oninput = drawFind;
F.addEventListener("click", (e) => { if (e.target === F || e.target.closest("a")) F.close(); });
F.addEventListener("keydown", (e) => {
  const links = $$("#findOut a"), i = links.indexOf(document.activeElement);
  if (e.key === "ArrowDown" && links.length) { e.preventDefault(); links[Math.min(i + 1, links.length - 1)].focus(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); (i > 0 ? links[i - 1] : $("#findText")).focus(); }
  else if (e.key === "Enter" && e.target.id === "findText" && links[0]) { e.preventDefault(); links[0].click(); }
});
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openFind(); }
  else if (e.key === "/" && !e.target.closest("input, textarea, select")) { e.preventDefault(); openFind(); }
  else if (e.key === "Escape" && $("#rail").classList.contains("open")) { drawer(false); $("#menu").focus(); }
});

// ------------------------------------------------------------------ jobs
function watchJob(id, label, done) {
  const b = $("#banner");
  const tick = async () => {
    let j;
    try { j = await api("/api/jobs/" + id); } catch (e) { b.innerHTML = notice("bad", `${esc(label)}: progress is not available. ${esc(e.message)}`); return; }
    if (j.status === "running") { b.innerHTML = `<div class="msg work"><i class="spin" aria-hidden="true"></i><div><b>${esc(label)}</b> ${esc(j.progress || "working…")}</div></div>`; setTimeout(tick, 1500); }
    else if (j.status === "done") { b.innerHTML = notice("ok", `<b>${esc(label)} finished.</b> ${esc(runSummary(j.result))}`); setTimeout(() => (b.innerHTML = ""), 8000); if (done) done(j); }
    else b.innerHTML = notice("bad", `<b>${esc(label)} failed.</b> <pre>${esc(j.error)}</pre>`);
  };
  tick();
}

// ------------------------------------------------------------------ overview
const LEVELS = ["Critical", "High", "Medium", "Low", "Not assessed"];
async function viewDashboard(v) {
  const [s, cd] = await Promise.all([page("/api/summary"), page("/api/campaigns")]);
  const m = s.mode, ls = s.linking_stats || {}, cs = cd.campaigns || [], top = Math.max(1, ...LEVELS.map((k) => s.risk_levels[k] || 0));
  const todo = [
    [s.owners_waiting, "ownership", "Confirm whose the shared details are", "They link complaints only after that"],
    [ls.questions || 0, "campaigns", "Answer the linking questions", "Each shows what would merge or split"],
    [s.pending_review, "queue", "Decide on websites", "No notice can be drafted before a decision"],
    [s.notices_pending, "notices", "Approve or reject draft notices", "By an authorised officer other than the one who drafted it"],
    [s.alerts_open, "monitor", "Look at changes on monitored sites", "New payment details, addresses or content"],
  ];
  const waiting = todo.filter((t) => t[0]);
  const intake = panel("Import complaints", `<p class="muted">The daily NCRP export, as XLSX or CSV. Rows that cannot be read are reported, never dropped silently.</p>
    <div class="form-row"><label>Export file <input type="file" id="file" accept=".xlsx,.xlsm,.csv" ${off("ingest")}></label><button type="button" class="${s.complaints ? "" : "primary"}" id="up" ${off("ingest")}>Import and analyse</button></div>
    <div class="split-line"><button type="button" class="quiet" id="demo" ${off("ingest")}>Load the demo dataset</button><span class="muted">73 invented complaints and local replica sites</span></div><div id="ingestOut" aria-live="polite"></div>`);
  const setup = panel("How this copy is set up", kv([
    ["Domain lookups", m.live_lookups ? "Live" : "Off; labelled sample data is used"], ["Capture of outside sites", m.external_capture ? "On" : "Off"], ["Demo replica sites", m.demo_replicas ? "On" : "Off"],
    ["Screenshots", m.browser.available ? "Working" : "Not working: " + esc(m.browser.reason)],
    ["Local model for types", !m.llm.types.enabled ? "Off, rules only" : m.llm.types.installed ? `Ready, suggests only (<span class="mono">${esc(m.llm.types.model)}</span>)` : m.llm.types.reachable ? "Not installed, rules only" : "Not running, rules only"]]));
  v.innerHTML = pageHead("Overview", { sub: s.complaints ? `${plural(s.complaints, "complaint")}, ${plural(s.websites, "website")} and ${plural(s.indicators, "suspect detail")} on this computer.` : "" }) + (!s.complaints ? `
   ${emptyState("Start with an export", "Import a day's complaints. The app reads out phone numbers, payment IDs and websites, captures the sites, and proposes which complaints belong together.")}
   <div class="cols">${intake}${setup}</div>` : `
   <div class="cols lead">
    ${officerPanel("Waiting for an officer", waiting.length ? `<ol class="todo">${waiting.map(([n, to, what, why]) => `<li><a href="#/${to}"><b>${n}</b><span><strong>${what}</strong><small>${why}</small></span>${icon("arrow")}</a></li>`).join("")}</ol>` : `<p>Nothing is waiting. New work appears here after an import or a site check.</p>`)}
    ${panel("Websites by risk level", `<div class="bars">${LEVELS.map((k) => { const n = s.risk_levels[k] || 0; return `<a href="#/queue?risk=${encodeURIComponent(k)}"><span>${k}</span><i class="track"><i class="${k}" style="width:${(n / top) * 100}%"></i></i><b>${n}</b></a>`; }).join("")}</div><p class="muted">A low score is not a clearance. "Not assessed" means the page could not be read.</p>`)}
   </div>
   ${panel("Largest suspected campaigns", table(["Campaign", "Complaints", "Type of fraud", "Links", "Held", "Evidence found"], cs.slice(0, 5).map((c) => `<tr><td>${campaignLink(c.id)}</td><td class="n">${c.size}</td><td>${esc(Object.keys(c.categories).map(words).join(", "))}</td><td>${rel("strong", c.strong_links + " strong")} ${c.links > c.strong_links ? rel("suspected", c.links - c.strong_links + " suspected") : ""}</td><td>${c.pending_bridges.length ? rel("held", c.pending_bridges.length) : "—"}</td><td>${esc(c.evidence_kinds.map(kindName).join(", "))}</td></tr>`), { empty: "No campaigns yet.", label: "Largest suspected campaigns" }), { actions: `<a class="button quiet" href="#/campaigns">All ${cs.length} campaigns</a>` })}
   <div class="cols">${intake}${panel("Linking", kv([["Links in use", ls.active ?? "—"], ["Held for an officer", ls.held ?? "—"], ["Removed by officers", ls.removed ?? "—"], ["Identifiers flagged as shared or decoy", s.flagged_identifiers], ["Last run", esc(runSummary(s.last_run)) || "—"]]))}</div>
   ${panel("Recent imports", table(["No.", "File", "Imported", "New", "Duplicates", "By", "SHA-256 of the file"], s.batches.map((b) => `<tr><td class="n">${b.id}</td><td>${esc(b.filename)}</td><td class="nowrap">${when(b.ingested_at)}</td><td class="n">${b.imported}</td><td class="n">${b.skipped}</td><td>${esc(b.username)}</td><td class="mono hash" title="${esc(b.sha256)}">${esc(cut(b.sha256, 24))}</td></tr>`), { empty: "Nothing imported yet.", label: "Recent imports" }))}
   ${setup}`);
  const after = (r) => {
    $("#ingestOut").innerHTML = notice(r.problems.length ? "warn" : "ok", `Imported <b>${r.imported.length}</b>, ${plural(r.duplicates.length, "duplicate")}${r.updated.length ? `, ${r.updated.length} of them with new suspect details` : ""}.${r.problems.length ? `<br>To check: ${esc(r.problems.slice(0, 5).map((p) => (p.row ? "row " + p.row + ": " : "") + p.reason).join("; "))}${r.problems.length > 5 ? ` and ${r.problems.length - 5} more` : ""}` : ""}<details><summary>Columns matched</summary>${esc(Object.entries(r.column_map).map(([k, c]) => `${k} from "${c}"`).join(", "))}</details>`);
    watchJob(r.job, "Processing the import.", () => refreshIf("dashboard", "queue", "campaigns", "complaints", "ownership"));
  };
  $("#up").onclick = (e) => { const f = $("#file").files[0]; if (!f) { $("#file").focus(); return toast("Choose an export file first."); } const fd = new FormData(); fd.append("file", f); run(e.currentTarget, async () => after(await post("/api/ingest", fd))); };
  $("#demo").onclick = (e) => run(e.currentTarget, async () => after(await post("/api/demo/load")));
}

// ------------------------------------------------------------------ queue
const verification = (t) => (/^Pending/.test(t) ? mark("waiting", "Pending") : /^Confirmed/.test(t) ? mark("confirmed", esc(t)) : mark("plain", esc(t)));
async function viewQueue(v) {
  const rows = await page("/api/websites"), states = ["Pending", "Confirmed", "Rejected", "Requires Further Examination"];
  v.innerHTML = pageHead("Patrol queue", { sub: "Highest risk first. Types are suggestions; every website needs an officer's decision before a notice." }) + `
  <div class="filters"><label>Find <input id="q" type="search" value="${esc(param("q"))}"></label>
   <label>Risk <select id="fr"><option value="">All levels</option>${LEVELS.map((x) => `<option ${param("risk") === x ? "selected" : ""}>${x}</option>`).join("")}</select></label>
   <label>Decision <select id="fv"><option value="">Any</option>${states.map((x) => `<option ${param("state") === x ? "selected" : ""}>${x}</option>`).join("")}</select></label><span class="found" id="found" role="status"></span></div><div id="out"></div>`;
  const draw = () => {
    const q = $("#q").value.trim(), ql = q.toLowerCase(), fv = $("#fv").value, fr = $("#fr").value; setParam("q", q); setParam("state", fv); setParam("risk", fr);
    const hit = rows.filter((r) => (!ql || JSON.stringify(r).toLowerCase().includes(ql)) && (!fv || r["Human Verification"].startsWith(fv)) && (!fr || r["Risk Level"] === fr));
    $("#found").textContent = `${hit.length} of ${plural(rows.length, "website")}`;
    $("#out").innerHTML = table(["Risk", "Website", "Suggested type", "Payment", "Known as", "Campaign", "Complaints", "Decision", "Action"], hit.map((r) => { const model = r["Model Website Type (unconfirmed)"]; return `<tr>
      <td>${badge(r["Risk Level"], r["Risk Score"])}</td>
      <td class="wide"><a class="strong" href="#/website/${r.website_id}">${esc(r.URL)}</a>${r["Final URL"] && r["Final URL"] !== r.URL ? `<small>opens ${esc(r["Final URL"])}</small>` : ""}</td>
      <td>${esc(r["Website Type"])}<small>rules' confidence ${esc(r["AI Confidence"])}</small>${model && model !== r["Website Type"] ? `<small class="differs">Model says: ${esc(model)}</small>` : ""}</td>
      <td>${esc(r["Payment Mode"] || "—")}<small>payment risk ${r["Payment Risk %"] === "" ? "not assessed" : esc(r["Payment Risk %"]) + "%"}</small></td>
      <td>${esc(r["Domain Status"])}${r["Blacklist Status"] === "Yes" || r["Blacklist Source"] ? `<small>blacklist: ${esc(r["Blacklist Status"])}${r["Blacklist Source"] ? ", " + esc(r["Blacklist Source"]) : ""}</small>` : ""}</td>
      <td>${r.Campaign ? campaignLink(r.Campaign) : "—"}</td><td class="n">${r.complaints.length}</td><td>${verification(r["Human Verification"])}</td><td>${esc(r["Action Recommended"])}</td></tr>`; }),
      { cls: "long queue", id: "t", label: "Websites to review", empty: rows.length ? "No website matches these filters." : `No websites yet. <a href="#/dashboard">Import complaints</a> to fill the queue.` });
  };
  $("#q").oninput = draw; $("#fv").onchange = draw; $("#fr").onchange = draw; draw();
}

// ------------------------------------------------------------------ type suggestions: the rules' answer and the model's, side by side
const TYPE_ROWS = [["website_type", "Website type", "wt"], ["fraud_type", "Fraud type", "ft"]];
function suggestions(rules, model, scores, rows) {
  const m = model || {}, answered = m.status === "answered";
  const differ = (k) => answered && m[k] && m[k] !== rules[k];
  const cell = (src, k, sel, who) => src[k] ? `${mark("suggested", esc(src[k + "_name"]))}${differ(k) && can("review") ? ` <button type="button" class="small" data-use="${sel}" data-v="${esc(src[k])}" aria-label="Use ${esc(who)} answer, ${esc(src[k + "_name"])}">Use this</button>` : ""}` : "—";
  return `${table(["", "Rules", ...(answered ? ["Local model", "Agreement"] : [])].map((h, i) => (i ? h : `<span class="sr">Question</span>`)), rows.map(([k, label, sel]) => `<tr><th scope="row">${label}</th><td>${cell(rules, k, sel, "the rules'")}</td>${answered ? `<td>${cell(m, k, sel, "the model's")}</td><td>${differ(k) ? `<b class="differs">They differ</b>` : m[k] ? "Same" : "—"}</td>` : ""}</tr>`), { label: "Suggested types" })}
   ${m.website_type === "benign" ? notice("warn", `The model's "benign" is only a type suggestion. It does not change the risk level or the place in the queue.`) : ""}
   ${m.status === "failed" || m.status === "skipped" ? `<p class="muted">Rules only: ${esc(m.reason)}.</p>` : ""}
   ${answered && scores ? `<p class="muted">Measured right answers. ${rows.map(([k, label]) => `${label}: rules ${esc(scores["rules_" + k])}%, model ${esc(scores[k])}%`).join("; ")}. <b>${esc(scores.tested_on)}</b>, not real complaints.</p>` : ""}`;
}
const typeOptions = (types, rules, model, k) => {
  const differ = model && model.status === "answered" && model[k] && model[k] !== rules[k];
  return `${differ ? `<option value="" selected>Choose…</option>` : ""}${types.map((x) => `<option value="${esc(x.id)}" ${!differ && x.id === rules[k] ? "selected" : ""}>${esc(x.name)}</option>`).join("")}`;
};
const bindUse = () => $$("[data-use]").forEach((b) => (b.onclick = () => { const s = $("#" + b.dataset.use); s.value = b.dataset.v; s.focus(); }));

// ------------------------------------------------------------------ website detail
const TABS = ["Evidence", "Risk profile", "Payment", "Domain & infrastructure", "Intelligence", "Verify & notice", "History"];
const DECISIONS = {
  accept: ["Accept a suggestion", "Records the chosen type as confirmed. A notice can then be drafted."],
  modify: ["Choose another type", "Records your own choice of type as confirmed. A notice can then be drafted."],
  reject: ["Reject the suggestions", "Records that the suggested types are wrong."],
  further: ["Requires further examination", "Keeps the website open for more work."],
  benign: ["Benign / false positive", "Marks the domain as whitelisted or benign in the register. Say why in the remarks."],
};
const DECIDED = { accept: "Type confirmed", modify: "Type confirmed", reject: "Suggestions rejected", further: "Needs more examination", benign: "Marked benign" };
async function viewWebsite(v, id) {
  const d = await page("/api/websites/" + encodeURIComponent(id));
  const w = d.website, r = d.risk || {}, p = d.payment || {}, c = d.classification || {}, s = (d.intel && d.intel.summary) || {};
  const cap = d.captures.find((x) => x.profile === "desktop") || {};
  const decided = d.reviews.find((x) => x.target_type === "website");
  const flagRev = {}; d.reviews.filter((x) => x.target_type === "flag").reverse().forEach((x) => (flagRev[x.target_id.split(":")[1]] = x));
  const allFlags = [...(r.flags || []), ...((p.score || {}).flags || [])];
  const listed = Object.entries(d.flag_decisions || {}).filter(([k, x]) => x === "confirm" && allFlags.some((f) => f.id === k)).map(([k]) => allFlags.find((f) => f.id === k).name);
  const pane = (i, body) => `<section role="tabpanel" id="pane${i}" aria-labelledby="tab${i}" data-p="${i}" class="hidden">${body}</section>`;
  v.innerHTML = pageHead(esc(w.url), { crumb: crumb("#/queue", "Patrol queue", "Website"), marks: badge(r.level, r.percent) + (decided ? mark("confirmed", `${esc(DECIDED[decided.decision] || decided.decision)} by ${esc(decided.username)}`) : mark("waiting", "No decision yet")),
    actions: `<button type="button" id="recap" ${off("capture")}>Capture again</button>` }) + `
  ${kv([["Domain", `<a href="#/intel/${esc(encodeURIComponent(w.domain))}">${esc(w.domain)}</a>`], ["Register", esc(c.register_status)], ["Blacklist", esc((c.blacklist || {}).status)], ["Campaign", d.campaigns.map(campaignLink).join(", ")],
    ["Complaints", d.complaints.slice(0, 4).map(complaintLink).join(", ") + (d.complaints.length > 4 ? ` <details class="inline"><summary>${d.complaints.length - 4} more</summary>${d.complaints.slice(4).map(complaintLink).join(", ")}</details>` : "")]], "strip")}
  <div class="tabs" id="tabs" role="tablist" aria-label="Website details">${TABS.map((t, i) => `<button type="button" role="tab" id="tab${i}" aria-controls="pane${i}" data-t="${i}">${t}</button>`).join("")}</div>
  <div id="panes">
   ${pane(0, evidencePane(d, cap))}${pane(1, riskPane(r, flagRev))}${pane(2, paymentPane(p, flagRev))}${pane(3, intelPane(d.intel, s))}${pane(4, correlationPane(c, d.facts || {}, cap))}
   ${pane(5, `<div class="cols"><div>
     ${panel("Suggested types", `${suggestions(c, c.model, d.model_scores, TYPE_ROWS)}${kv([["Rules' confidence", esc(c.confidence)], ["Rules' evidence", esc((c.matched || []).join(", "))], ["Recommended action", esc(r.action)]])}
      ${(c.considered || []).length ? `<details><summary>What the rules' suggestion is based on</summary>${table(["Input", "Found", "Effect"], c.considered.map((x) => `<tr><td>${esc(x.input)}</td><td>${esc(x.finding)}</td><td>${esc(x.effect)}</td></tr>`), { label: "What the suggestion is based on" })}</details>` : ""}`, { note: "From the rules and the local model. An officer decides." })}
     </div>${officerPanel("Officer decision", `${decided ? `<p>${mark("confirmed", `<b>${esc(DECIDED[decided.decision] || decided.decision)}</b> by ${esc(decided.username)}, ${when(decided.ts)}`)}</p>${decided.remarks ? `<p class="quote">${esc(decided.remarks)}</p>` : ""}` : `<p>${mark("waiting", "Pending human verification")}</p>`}
      <div class="form"><label>Decision <select id="dec">${Object.entries(DECISIONS).map(([k, [t]]) => `<option value="${k}">${t}</option>`).join("")}</select></label><p class="effect" id="decEffect" role="status"></p>
       <div class="two"><label>Website type <select id="wt">${typeOptions(d.categories.website_types, c, c.model, "website_type")}</select></label><label>Fraud type <select id="ft">${typeOptions(d.categories.fraud_types, c, c.model, "fraud_type")}</select></label></div>
       <label>Action <select id="act">${["Monitor", "Verify", "Block", "Notice", "Other"].map((x) => `<option>${x}</option>`).join("")}</select></label>
       <label>Remarks, printed in a notice <textarea id="rem" rows="2"></textarea></label><label>Supporting evidence, such as a file reference, printed in a notice <textarea id="evd" rows="2"></textarea></label>
       <div class="actions"><button type="button" class="primary" id="save" ${off("review")}>Record decision</button></div></div>`)}</div>
    ${noticePanel(d, p, decided, listed)}`)}
   ${pane(6, panel("Infrastructure seen over time", table(["Checked", "IP address", "Name servers", "Registrar", "Certificate"], d.history.map((h) => `<tr><td class="nowrap">${when(h.ts)}</td><td class="mono">${esc(h.ip)}</td><td>${esc((h.nameservers || []).join(", "))}</td><td>${esc(h.registrar)}</td><td class="mono">${esc((h.tls_fingerprint || "").slice(0, 16))}</td></tr>`), { label: "Infrastructure history" }), { note: "This app's own observations." }) +
     panel("Officer decisions on this website", table(["Time", "Officer", "About", "Decision", "Remarks"], d.reviews.map((x) => `<tr><td class="nowrap">${when(x.ts)}</td><td>${esc(x.username)}</td><td>${x.target_type === "flag" ? `Red flag ${esc(x.target_id.split(":")[1])}` : "Website"}</td><td>${esc(x.target_type === "website" ? DECIDED[x.decision] || x.decision : words(x.decision))}</td><td>${esc(x.remarks)}</td></tr>`), { empty: "No decisions yet.", label: "Officer decisions" })) +
     panel("Change alerts", table(["Time", "Change", "Severity", "Detail"], d.alerts.map((a) => `<tr><td class="nowrap">${when(a.ts)}</td><td>${esc(words(a.kind))}</td><td>${esc(words(a.severity))}</td><td>${esc(a.detail)}</td></tr>`), { empty: "No changes found by monitoring.", label: "Change alerts" })))}
  </div>`;
  const show = (t) => { $$("#panes > section").forEach((x) => x.classList.toggle("hidden", x.dataset.p !== t)); setParam("tab", t === "0" ? "" : t); };
  bindTabs($("#tabs"), show);
  ($(`#tabs [data-t="${/^[0-6]$/.test(param("tab")) ? param("tab") : 0}"]`)).click();
  const effect = () => { const k = $("#dec").value; $("#decEffect").textContent = DECISIONS[k][1]; const pick = k === "accept" || k === "modify"; $("#wt").disabled = $("#ft").disabled = !pick; };
  $("#dec").onchange = effect; effect(); bindUse(); bindPreview();
  $("#recap").onclick = (e) => run(e.currentTarget, async () => { const j = await post(`/api/websites/${id}/recapture`); watchJob(j.job, "Capturing the website again.", () => { if (where().name === "website" && where().arg === String(id)) route(); }); });
  $("#save").onclick = (e) => {
    const pick = ["accept", "modify"].includes($("#dec").value), miss = pick && ["wt", "ft"].find((x) => !$("#" + x).value);
    if (miss) { $("#" + miss).focus(); return toast("The rules and the model differ. Choose which type is right.", 6000, "bad"); }
    run(e.currentTarget, async () => { await post(`/api/websites/${id}/review`, { decision: $("#dec").value, website_type: $("#wt").value, fraud_type: $("#ft").value, action: $("#act").value, remarks: $("#rem").value, evidence: $("#evd").value }); toast("Decision recorded."); await route(); });
  };
  $$("[data-pid]").forEach((b) => (b.onclick = () => run(b, async () => { await post("/api/ownership", { type: "page", value: b.dataset.pid, role: b.dataset.r, website_id: Number(id) }); toast(b.dataset.r === "suspect" ? "Confirmed as the suspect's. It can now appear in a notice." : "Recorded as not theirs. It stays out of notices."); await route(); })));
  $("#notice").onclick = (e) => run(e.currentTarget, async () => { const n = await post(`/api/websites/${id}/notice`); toast(`Draft ${n.ref} created. It waits for the authorised officer.`, 6000); await route(); });
  $$("[data-flag]").forEach((b) => (b.onclick = async () => {
    let remarks = "";
    if (b.dataset.d === "dismiss") { remarks = await askRemarks(`Dismiss "${b.dataset.name}"`, { effect: `<p>The risk score is worked out again without this flag. You can restore it later.</p>`, confirm: "Dismiss flag", danger: true }); if (remarks === null) return; }
    run(b, async () => { await post(`/api/websites/${id}/flags/${b.dataset.flag}`, { decision: b.dataset.d, remarks }); toast(`Red flag ${b.dataset.d === "confirm" ? "confirmed" : "dismissed"}. The score was worked out again.`); await route(); });
  }));
}

function noticePanel(d, p, decided, listed) {
  const ids = ((p.table || {})["Payment identifiers"] || []), ok = ((p.notice_identifiers || {}).allowed || []).filter((x) => ids.includes(x));
  const typed = decided && ["accept", "modify"].includes(decided.decision);
  const row = (good, text) => `<li class="${good ? "ok" : "gap"}">${icon(good ? "check" : "alert")}<span>${text}</span></li>`;
  return panel("Draft Section 79(3)(b) notice", `<div class="cols"><div><h3>What the draft will contain</h3><ul class="checks">
     ${row(typed, typed ? "The type is confirmed by an officer." : "The type is not confirmed. Record a decision above first.")}
     ${row(listed.length, listed.length ? `${plural(listed.length, "confirmed red flag")}: ${esc(listed.join("; "))}` : `No red flags are confirmed. Confirm them under Risk profile and Payment.`)}
     ${row(!ids.length || ok.length, !ids.length ? "The page shows no payment details." : `${ok.length} of ${plural(ids.length, "payment detail")} confirmed as the suspect's.${ok.length < ids.length ? " The others are left out." : ""}`)}
     ${row(false, "Statutory wording and timelines are left blank for the Legal Section.")}</ul>
     <div class="actions"><button type="button" id="notice" class="${typed ? "primary" : ""}" ${off("review")}>Create draft (DOCX and PDF)</button></div></div>
    <div><h3>Drafts</h3>${table(["No.", "Drafted", "Status", "Files"], d.notices.map((n) => `<tr><td class="n">${n.id}</td><td>${when(n.ts)}<small>by ${esc(n.created_by)}</small></td><td>${noticeStatus(n)}</td><td>${noticeFiles(n)}</td></tr>`), { empty: "No drafts yet.", label: "Drafts for this website" })}</div></div>`,
    { note: "Only confirmed facts are used, never a suggestion. The system never sends anything." });
}

function evidencePane(d, cap) {
  const shot = cap.has_shot && can("view_evidence"), bad = (cap.redirect_chain || []).find((h) => h.certificate);
  return `<div class="cols shot-cols">${panel("Captured page", `${cap.mode === "demo_replica" ? notice("info", "Captured from an offline demo replica, not a live site.") : ""}
     ${shot ? `<a href="/api/evidence/${cap.id}/screenshot" target="_blank" rel="noopener" title="Open full size"><img class="shot" src="/api/evidence/${cap.id}/screenshot" alt="Screenshot of the captured page"></a>` : `<p class="muted">${cap.failure_reason ? "No screenshot: " + esc(cap.failure_reason) : can("view_evidence") ? "No screenshot was taken." : "Your role cannot open evidence files."}</p>`}`)}
    <div>${panel("Where it came from", `${kv([["Address asked for", `<span class="mono">${esc(cap.requested_url)}</span>`], ["Address reached", `<span class="mono">${esc(cap.final_url)}</span>`], ["Answer", `${esc(cap.status_code ?? "—")} over ${(cap.requested_url || "").startsWith("https") ? "HTTPS" : "HTTP"}${bad ? `. Its certificate cannot be trusted: ${esc(bad.certificate)}` : ""}`], ["Captured", when(cap.ts)], ["Outcome", esc(cap.failure_reason || "Captured")], ["Page title", esc(cap.title)],
       ["Redirects", (cap.redirect_chain || []).map((h) => `<div class="mono">${esc(h.status)} ${esc(h.url)}${h.client_side ? " (by the page itself)" : ""}</div>`).join("")],
       ["Screenshot SHA-256", `<span class="mono">${esc(cap.screenshot_sha256 || "—")}</span>`], ["HTML SHA-256", `<span class="mono">${esc(cap.html_sha256 || "—")}</span>`], ["Layout fingerprint", `<span class="mono">${esc((cap.kit || {}).simhash || "—")}</span>`]])}
       ${cap.html_sha256 && can("view_evidence") ? `<p><a href="/api/evidence/${cap.id}/html" target="_blank" rel="noopener">Open the captured HTML as text ${icon("external")}</a></p>` : ""}`)}</div></div>
   ${panel("What the page asks for and shows", pageElements(cap.elements || {}))}
   ${panel("Checks made", `${table(["Step", "Decision", "Reason", "Result"], (cap.planner_log || []).map((x) => `<tr><td>${esc(words(x.step))}</td><td>${esc(words(x.decision))}</td><td>${esc(x.reason)}</td><td>${esc(x.result)}</td></tr>`), { label: "Checks made" })}
     ${d.captures.length > 1 ? `<details><summary>All ${d.captures.length} captures</summary>${table(["No.", "Time", "Profile", "Address", "Outcome", "Screenshot"], d.captures.map((x) => `<tr><td class="n">${x.id}</td><td class="nowrap">${when(x.ts)}</td><td>${esc(x.profile)}</td><td class="mono">${esc(x.final_url || x.requested_url)}</td><td>${esc(x.failure_reason || x.status_code || "")}</td><td>${x.has_shot && can("view_evidence") ? `<a href="/api/evidence/${x.id}/screenshot" target="_blank" rel="noopener">Open</a>` : "—"}</td></tr>`), { label: "All captures" })}</details>` : ""}`, { note: "Every address gets the first capture. Follow-up checks are chosen from what was seen, within the set limits." })}`;
}
function pageElements(e) {
  const c = e.contacts || {}, list = (k) => (c[k] && c[k].length ? [typeName(k), c[k].map(tag).join("")] : null);
  return kv([["Login page", (e.login_page ? "Yes" : "No") + (e.has_password ? ", but it asks for a password" : "")], ["Registration form", e.registration_form ? "Yes" : "No"], ["Payment page", e.payment_page ? "Yes" : "No"], ["Sensitive fields", esc((e.sensitive_fields || []).join(", "))],
    ["Claims", esc(Object.entries(e.claims || {}).filter(([, x]) => x).map(([k, x]) => `${k}: “${x}”`).join("; "))], ["Presents itself as", esc(e.gov_identity || e.bank_identity)],
    ...["upi", "phone", "whatsapp", "telegram", "email", "crypto_wallet", "bank_account"].map(list),
    ["Forms", (e.forms || []).map((f) => `<div>${esc(f.method.toUpperCase())} to <span class="mono">${esc(f.action)}</span>: ${esc(f.fields.join(", "))}</div>`).join("")], ["Other domains used", esc((e.external_domains || []).join(", "))]], "wide");
}

function flagItem(f, flagRev, restore) {
  const rv = flagRev[f.id];
  return `<li class="${restore ? "dismissed" : ""}"><div class="flag-text"><b>${esc(f.name)}</b> <span class="muted">${esc(f.id)}${f.group ? ", " + esc(f.group) : ""}${f.weight !== undefined ? ", weight " + esc(f.weight) : ""}</span>${f.reason ? `<p>${esc(f.reason)}</p>` : ""}</div>
    <div class="flag-act">${rv ? mark(rv.decision === "confirm" ? "confirmed" : "plain", `${rv.decision === "confirm" ? "Confirmed" : "Dismissed"} by ${esc(rv.username)}`) : mark("suggested", "Not reviewed")}
    ${can("review") ? (restore ? `<button type="button" class="small" data-flag="${esc(f.id)}" data-d="confirm">Restore</button>` : `${rv && rv.decision === "confirm" ? "" : `<button type="button" class="small approve" data-flag="${esc(f.id)}" data-d="confirm">Confirm</button>`}<button type="button" class="small danger" data-flag="${esc(f.id)}" data-d="dismiss" data-name="${esc(f.name)}">Dismiss</button>`) : ""}</div></li>`;
}
const flagList = (fl, rev, none) => (fl.length ? `<ul class="flags">${fl.map((f) => flagItem(f, rev)).join("")}</ul>` : `<p class="muted">${none}</p>`);
const dismissedList = (fl, rev) => (fl.length ? `<h3>Dismissed by an officer</h3><ul class="flags">${fl.map((f) => flagItem(f, rev, true)).join("")}</ul>` : "");
const notAssessed = (fl) => !fl.length ? "" : `<details><summary>${fl.length} could not be assessed; not counted as clean</summary><ul class="plain">${fl.map((f) => `<li>${esc(f.name)} <span class="muted">${esc(f.id)}${(f.missing || []).length ? ", missing " + esc(f.missing.join(", ")) : ""}</span></li>`).join("")}</ul></details>`;
function riskPane(r, flagRev) {
  if (!r || !r.groups) return emptyState("Not assessed yet", "The risk profile appears after the website has been captured.");
  return `<div class="cols side">${panel("Risk score", `<p class="figure"><b>${r.percent === null ? "—" : esc(r.percent) + "%"}</b> ${badge(r.level)}</p>${r.level === "Not assessed" ? `<p class="muted">The page has not been read, so a low score cannot be given.</p>` : ""}${r.last_check ? `<p>Last check ${when(r.last_check.ts)}: ${esc(r.last_check.problem)}. ${r.last_check.copy_from ? `This score uses the copy saved on ${when(r.last_check.copy_from)}.` : "No earlier copy of the page is saved."}</p>` : ""}
     ${kv([["Red flags", `${r.red_flags} of ${r.applicable_criteria} criteria that apply`], ["Red-flag weight", `${esc(r.weighted_score)}${r.flag_percent === undefined || r.flag_percent === null ? "" : ` (${esc(r.flag_percent)}%)`}`], ["Recommended action", esc(r.action)]])}
     <h3>Strength by area</h3><div class="bars plain">${Object.entries(r.groups).map(([k, x]) => `<div><span>${esc({ intel: "Intelligence" }[k] || words(k))}</span><i class="track"><i style="width:${x.percent || 0}%"></i></i><b>${x.percent === null ? "Not read" : esc(x.percent) + "%"}</b></div>`).join("")}</div>
     ${r.floors.length ? `<h3>Minimum scores applied</h3><ul class="plain">${r.floors.map((f) => `<li>${esc(f.reason)} <span class="muted">${esc(f.id)}, at least ${esc(f.min_percent)}%</span></li>`).join("")}</ul>` : ""}`)}
   ${panel("Red flags and reasons", `${flagList(r.flags, flagRev, "No red flags were found.")}${dismissedList(r.dismissed, flagRev)}${notAssessed(r.not_assessed)}`, { note: "Only the ones you confirm can appear in a notice." })}</div>`;
}
function paymentPane(p, flagRev) {
  if (!p || !p.table) return emptyState("Not assessed yet", "Payment details appear after the website has been captured.");
  const t = p.table, sc = p.score || {}, ni = p.notice_identifiers || {}, allowed = ni.allowed || [];
  const rows = ["Payment Mode", "Payment Gateway", "Gateway Domain", "Beneficiary Information", "Anonymous Payment Indicator", "Suspicious Payment Indicator", "Illegal/Unauthorised Gateway Indicator"];
  const ids = t["Payment identifiers"] || [];
  return `${ids.length ? officerPanel("Payment details on the page", `<ul class="rows">${ids.map((x) => { const known = ni.mode === "none" && allowed.includes(x); return `<li><span class="mono">${esc(x)}</span>${known ? "" : `${allowed.includes(x) ? mark("confirmed", "Confirmed for notices") : mark("waiting", "Left out of notices until confirmed")}${can("review") ? `<span class="actions">${allowed.includes(x) ? "" : `<button type="button" class="small approve" data-pid="${esc(x)}" data-r="suspect">Suspect's</button>`}<button type="button" class="small" data-pid="${esc(x)}" data-r="reference">Not theirs</button></span>` : ""}`}</li>`; }).join("")}</ul>`, { note: "A notice names a payment detail only after an officer confirms it is the suspect's." }) : ""}
   <div class="cols side">${panel("How the page takes money", `<p class="figure"><b>${sc.percent == null ? "—" : esc(sc.percent) + "%"}</b> ${badge(sc.level)}</p>${kv([...rows.map((k) => [esc(words(k.toLowerCase())), esc(t[k])]), ["Payment red flags", `${sc.count ?? 0} of ${sc.applicable ?? 0} that apply`], ["Officer check", esc(p.verification || "Pending")], ["QR code payees", (t["QR payees"] || []).map((q) => `<div><span class="mono">${esc(q.upi)}</span> ${esc(q.name || "no payee name")}</div>`).join("")]])}`, { note: "Read from the page only. No payment is ever attempted." })}
   ${panel("Payment red flags", `${flagList(sc.flags || [], flagRev, "No payment red flags were found.")}${dismissedList(sc.dismissed || [], flagRev)}${notAssessed(sc.not_assessed || [])}`)}</div>`;
}
function intelPane(intel, s) {
  if (!intel) return emptyState("No domain details collected", "They are collected when the website is captured.");
  return `${intel._source === "fixture" ? notice("info", "Offline: these values come from labelled sample data, not a live lookup.") : ""}<div class="cols">
   ${panel("Registration", kv([["Registrar", esc(s.registrar)], ["Created", esc(s.created)], ["Age in days", esc(s.age_days)], ["Expires", esc(s.expires)], ["Domain status", esc((s.status || []).join(", "))], ["Abuse contact", esc(s.abuse_email)], ["Legal contact", esc(s.legal_email)], ["Privacy protected", esc(s.privacy_protected)], ["Source", intel._source === "fixture" ? "Sample data (offline demo)" : esc(intel._source)], ["Collected", when(intel._ts)]]))}
   ${panel("Hosting and certificate", kv([["IP address", `<span class="mono">${esc(s.ip)}</span>`], ["IPv6", `<span class="mono">${esc(s.ipv6 || "—")}</span>`], ["Name servers", esc((s.nameservers || []).join(", "))], ["Mail servers", esc((s.mx || []).join(", "))], ["Hosting company", esc(s.hosting_org)], ["Network (ASN)", esc(s.asn)], ["Country", esc(s.country)], ["CDN or proxy", esc(s.cdn)], ["Certificate from", esc(s.tls_issuer)], ["Valid", `${esc(s.tls_valid_from || "?")} to ${esc(s.tls_valid_to || "?")}`], ["Fingerprint", `<span class="mono">${esc(s.tls_fingerprint || "—")}</span>`]]))}</div>`;
}
function correlationPane(c, f, cap) {
  const look = c.lookalike || {}, nb = c.neighbours || {}, rep = c.repeats || {}, bl = c.blacklist || {}, all = nb.all || {};
  const doms = (a) => (a || []).map((x) => `<a class="mono" href="#/intel/${esc(encodeURIComponent(x))}">${esc(x)}</a>`).join(", ");
  return `<div class="cols">${panel("Register and blacklist", kv([["Register status", `<b>${esc(c.register_status)}</b>`], ["Blacklist", esc(bl.status)], ["Source", esc(bl.source)], ["Listed", esc(bl.listed_at)], ["Reason", esc(bl.reason)], ["Source confidence", esc(bl.confidence)], ["Earlier blocking", esc(f["intel.prior_action"] || "None on record")], ["Related blacklisted domains", esc(f["intel.related_blacklisted"])], ["Complaints naming it", esc(f["intel.prior_complaints"])]]), { note: "A blacklist match is a lead, not a finding of fraud." })}
   ${panel("Look-alikes and neighbours", kv([["Brand imitated", look.brand ? `${esc(look.brand.brand)} <span class="muted">${esc(look.brand.method)}; official site ${esc(look.brand.official)}</span>` : ""], ["Known variants", (look.known_variants || []).map((x) => `<div><span class="mono">${esc(x.domain)}</span> ${esc(x.method)}, <b>${esc(x.status)}</b></div>`).join("")],
     ["Same IP address", doms(all.ip) + (nb.common_infra_ignored ? ` <span class="muted">common hosting, ignored for risk</span>` : "")], ["Same name servers", doms(all.nameservers)], ["Same certificate", doms(all.certificate)], ["Same registrant", doms(all.registrant)], ["Shared an IP earlier", doms(all.past_ip)],
     ["Reached from the page", esc(((cap.planner_log || []).find((x) => x.step === "related_domains") || {}).result)], ["Suspicious neighbours", doms(nb.bad)], ["Payment IDs seen elsewhere", (rep.repeated || []).map((x) => `<div><span class="mono">${esc(x.value)}</span> in ${plural(x.count, "other complaint or site", "other complaints or sites")}</div>`).join("")]]))}</div>`;
}

// ------------------------------------------------------------------ campaigns
const QUESTION_TEXT = {
  identifier: (q) => q.type.startsWith("kit_") ? `The websites in ${q.members.length} complaints have ${q.type === "kit_exact" ? "the same" : "nearly the same"} page layout, but the complaints tell different stories. Is it one operation's own page, or a ready-made page others use too? <span class="mono muted">${esc(q.value)}</span>` : `Do the ${q.members.length} complaints sharing the ${esc(typeName(q.type)).replace(/^(?!UPI)./, (x) => x.toLowerCase())} <span class="mono">${esc(q.value)}</span> belong to one operation?`,
  phrase: (q) => `Two groups both mention <b>${esc(q.value)}</b>, and no other complaint does. Are they the same operation?`,
  script: () => `Two groups tell a similar story but share no identifier. Are they the same operation?`,
};
// What an answer would do, drawn as group sizes: 5 + 4 → 9, or 11 → 9 | 1 | 1.
function answerEffect(e) {
  const box = (n, cls = "") => `<b class="grp ${cls}">${n}</b>`, sum = (m) => new Set(m.flat()).size;
  const ids = (m) => `<details><summary>Which complaints</summary>${m.map((g, i) => `<div><span class="muted">Group ${i + 1}:</span> ${g.map(complaintLink).join(", ")}</div>`).join("")}</details>`;
  const rows = [...e.merges.map((m) => `<div class="flow" role="img" aria-label="Merges groups of ${m.map((g) => g.length).join(" and ")} into one of ${sum(m)}">${m.map((g) => box(g.length)).join("<i>+</i>")}${icon("arrow")}${box(sum(m), "out")}<span>Merge</span></div>${ids(m)}`),
    ...e.splits.map((m) => `<div class="flow" role="img" aria-label="Splits one group of ${sum(m)} into ${m.map((g) => g.length).join(", ")}">${box(sum(m))}${icon("arrow")}${m.map((g) => box(g.length, "out")).join("<i>|</i>")}<span>Split</span></div>${ids(m)}`)];
  if (!rows.length) rows.push(`<p>Campaigns stay as they are.</p>`);
  if (e.held_links_cleared > 0) rows.push(`<p>${plural(e.held_links_cleared, "held link")} settled.</p>`);
  return rows.join("");
}
// [answer, button, what it changes]
const SHARED_HELP = "Links resting on it alone are dropped. It still supports links that have other evidence.";
const EXCLUDE_HELP = "Ignored as evidence everywhere, even between complaints of one real operation.";
function answerButtons(q) {
  if (q.kind === "identifier" && !q.payment) return [["same", "Same operation", "Links through it count normally."],
    ["different", "Not the same – don't link on this alone", SHARED_HELP], ["exclude", "Decoy – exclude everywhere", EXCLUDE_HELP]];
  if (q.kind === "identifier") return [["same", "Same operation", "Links through it count normally."],
    ["different", "Not the same – exclude everywhere", EXCLUDE_HELP]];
  return [["same", "Same operation", "Joins the two groups."], ["different", "Not the same", "Keeps the two groups apart."]];
}
function questionList(qs) {
  if (!qs.length) return `<p>No open questions.</p>`;
  return `<ol class="questions">${qs.slice(0, 8).map((q) => `<li><h3>${QUESTION_TEXT[q.kind](q)}</h3><div class="answers">${answerButtons(q).map(([a, label, help]) => `<div>
      ${answerEffect(q.answers[a])}<p class="muted">${help}</p><button type="button" ${label.includes("exclude") ? `class="danger"` : ""} data-q="${esc(q.id)}" data-answer="${a}" ${off("review")}>${label}</button></div>`).join("")}</div></li>`).join("")}</ol>
    ${qs.length > 8 ? `<p class="muted">${qs.length - 8} more after these.</p>` : ""}`;
}
function bindQuestions(qs) {
  $$("button[data-q]").forEach((b) => (b.onclick = async () => {
    const q = qs.find((x) => x.id === b.dataset.q), help = answerButtons(q).find((x) => x[0] === b.dataset.answer)[2];
    const remarks = await askRemarks(b.textContent, { effect: `${answerEffect(q.answers[b.dataset.answer])}<p>${help}</p>`, confirm: "Record answer", danger: b.classList.contains("danger") }); if (remarks === null) return;
    run(b, async () => { const r = await post(`/api/questions/${encodeURIComponent(b.dataset.q)}/answer`, { answer: b.dataset.answer, remarks }); toast(`Answer recorded. ${plural(r.stats.campaigns, "campaign")} now, ${plural(r.stats.questions, "question")} left.`, 6000); await route(); });
  }));
}

async function viewCampaigns(v) {
  const [d, qd] = await Promise.all([page("/api/campaigns"), page("/api/questions")]);
  const cs = d.campaigns || [], fl = d.flagged_identifiers || [], qs = qd.questions || [];
  v.innerHTML = pageHead("Suspected campaigns", { sub: d.computed_at ? `Complaints that look like the work of one operation. Worked out ${when(d.computed_at)} in ${esc(d.seconds)} seconds.` : "Complaints that look like the work of one operation.", actions: `<button type="button" id="rc" ${off("review")}>Work out again</button>` }) + `
  ${qs.length ? officerPanel(`Questions for you (${qs.length})`, questionList(qs), { note: "Ordered by how much an answer is expected to change the campaigns. The order is a guide; you decide." }) : ""}
  <div class="filters"><label>Find <input id="q" type="search" value="${esc(param("q"))}"></label><span class="found" id="found" role="status"></span>
   <span class="legend">${rel("strong", "Strong: two kinds of evidence")}${rel("suspected", "Suspected: one strong identifier")}${rel("held", "Held: waiting for an officer")}</span></div><div id="out"></div>
  ${panel(`Identifiers that may be shared or decoys (${fl.length})`, flaggedTable(fl), { note: "They join complaints that tell clearly different stories. Links resting only on them are held, except payment IDs, which always count." })}`;
  const draw = () => {
    const q = $("#q").value.trim(), ql = q.toLowerCase(), hit = cs.filter((c) => !ql || JSON.stringify(c).toLowerCase().includes(ql)); setParam("q", q); $("#found").textContent = `${hit.length} of ${plural(cs.length, "campaign")}`;
    $("#out").innerHTML = table(["Campaign", "Complaints", "Type of fraud", "Links", "What ties it together", "Changes seen"], hit.map((c) => `<tr><td>${campaignLink(c.id)}</td><td class="n"><b>${c.size}</b></td><td>${Object.entries(c.categories).map(([k, n]) => `<div>${esc(words(k))}${Object.keys(c.categories).length > 1 ? ` <span class="muted">${n}</span>` : ""}</div>`).join("")}</td>
      <td class="nowrap"><div>${rel("strong", c.strong_links + " strong")}</div>${c.links > c.strong_links ? `<div>${rel("suspected", c.links - c.strong_links + " suspected")}</div>` : ""}${c.pending_bridges.length ? `<div>${rel("held", c.pending_bridges.length + " held")}</div>` : ""}</td>
      <td class="wide">${c.key_identifiers.slice(0, 3).map((k) => `<div><span class="muted">${esc(typeName(k.type))}</span> <span class="mono">${esc(cut(k.value, 40))}</span></div>`).join("")}${c.key_identifiers.length > 3 ? `<small>and ${c.key_identifiers.length - 3} more</small>` : ""}</td>
      <td>${Object.entries(c.rotation).map(([t, vs]) => `<div>${vs.length} ${esc(typeName(t).replace(/^(?!UPI)./, (x) => x.toLowerCase()))}s used</div>`).join("") || "—"}</td></tr>`), { id: "t", label: "Suspected campaigns", empty: cs.length ? "No campaign matches." : `No campaigns yet. <a href="#/dashboard">Import complaints</a>, then <a href="#/ownership">confirm whose the shared details are</a>.` });
  };
  $("#q").oninput = draw; draw();
  $("#rc").onclick = (e) => run(e.currentTarget, async () => { const s = await post("/api/campaigns/recompute"); toast(`Worked out again. ${plural(s.campaigns, "campaign")}.`); await route(); });
  bindIdentifierButtons(); bindQuestions(qs);
}

const FLAG_ACTIONS = { genuine: ["Genuine – release", "Links through it count normally."], shared: ["Shared – don't link on this alone", SHARED_HELP], decoy: ["Decoy – exclude everywhere", EXCLUDE_HELP], clear: ["Reset", "Takes back the officer's decision, so the rules apply again."] };
function flaggedTable(fl) {
  return table(["Identifier", "Complaints", "Stories it joins", "Effect now", ""], fl.map((f) => {
    const key = `${f.type}:${f.value}`, st = f.officer_status, done = ["decoy", "shared", "genuine"].includes(st);
    const btn = (a) => `<button type="button" class="small ${a === "decoy" ? "danger" : a === "clear" ? "quiet" : ""}" data-key="${esc(key)}" data-a="${a}">${FLAG_ACTIONS[a][0]}</button>`;
    return `<tr><td><span class="muted">${esc(typeName(f.type))}</span><div class="mono">${esc(f.value)}</div></td><td class="n">${f.complaints}</td><td>${f.groups.map((g) => `<div>${g.size} ${esc(Object.keys(g.categories).map(words).join(", "))}</div>`).join("")}</td>
    <td>${done ? mark("confirmed", { decoy: "Ignored everywhere", shared: "Never links alone", genuine: "Released, counts normally" }[st]) : mark("waiting", f.holds_links ? "Links resting on it are held" : "For information; payment IDs still count")}</td>
    <td>${can("review") ? `<div class="stack">${btn("genuine")}${f.payment ? "" : btn("shared")}${btn("decoy")}${done ? btn("clear") : ""}</div>` : ""}</td></tr>`;
  }), { empty: "None.", label: "Identifiers that may be shared or decoys" });
}
function bindIdentifierButtons() {
  $$("button[data-key]").forEach((b) => (b.onclick = async () => {
    const [label, help] = FLAG_ACTIONS[b.dataset.a];
    const remarks = await askRemarks(label, { effect: `<p class="mono">${esc(b.dataset.key)}</p><p>${help} The campaigns are worked out again. You can reset this later.</p>`, confirm: "Record decision", danger: b.dataset.a === "decoy" }); if (remarks === null) return;
    run(b, async () => { const r = await post("/api/identifiers/override", { key: b.dataset.key, action: b.dataset.a, remarks }); toast(`Recorded. ${plural(r.stats.campaigns, "campaign")} now, ${plural(r.stats.held, "link")} held.`, 6000); if (where().name === "campaign") location.hash = "#/campaigns"; else await route(); });
  }));
}

async function viewCampaign(v, id) {
  const d = await page("/api/campaigns/" + encodeURIComponent(id)), c = d.campaign, L = [...d.links].sort((a, b) => b.score - a.score);
  const by = {}; L.forEach((l) => (by[relKind(l)] = (by[relKind(l)] || 0) + 1));
  const kinds = [...new Set(L.flatMap((l) => l.evidence.map((e) => e.kind)))], many = L.length > d.nodes.length * 2;
  const outside = d.nodes.filter((n) => !n.member).length;
  v.innerHTML = pageHead(esc(c.id), { crumb: crumb("#/campaigns", "Campaigns", "Campaign"), marks: mark("suggested", "Suspected, not confirmed"), sub: `${plural(c.size, "complaint")} joined by ${plural(c.links, "link")}, ${c.strong_links} of them strong. ${esc(Object.keys(c.categories).map(words).join(", "))}.${outside ? ` ${plural(outside, "complaint")} outside it ${outside === 1 ? "is" : "are"} connected by a held link.` : ""}` }) + `
  <div class="explorer">
   <section class="panel graph-panel" aria-label="Link graph">
    <div class="graph-bar"><fieldset><legend class="sr">Links to show</legend>${Object.keys(REL).filter((k) => by[k]).map((k) => `<label class="chip"><input type="checkbox" data-kind="${k}" checked>${rel(k, `${REL[k]} ${by[k]}`)}</label>`).join("")}</fieldset>
     <label>Evidence <select id="gk"><option value="">Any kind</option>${kinds.map((k) => `<option value="${esc(k)}">${esc(kindName(k))}</option>`).join("")}</select></label></div>
    <div class="graph-wrap"><svg id="g" class="graph" role="group" aria-label="Complaints and the links between them. A table of all links follows below."></svg>
     <div class="zoom"><button type="button" id="zi" aria-label="Zoom in">${icon("plus")}</button><button type="button" id="zo" aria-label="Zoom out">${icon("minus")}</button><button type="button" id="zf" aria-label="Show everything">${icon("fit")}</button></div></div>
    <div class="graph-foot"><label class="chip"><input type="checkbox" id="gs" ${many ? "checked" : ""}>Only the strongest links that hold it together</label><label class="chip"><input type="checkbox" id="gl">Name the evidence on the lines</label><span id="gn" class="muted" role="status"></span></div>
    <div class="legend" id="gc"></div>
   </section>
   <aside class="panel detail" id="ld" aria-live="polite" aria-label="Selected link or complaint"></aside>
  </div>
  <div class="cols">${panel("What the operation reuses", kv([...c.key_identifiers.map((k) => [esc(typeName(k.type)), `<span class="mono">${esc(k.value)}</span> <span class="muted">${plural(k.links, "link")}</span>`])]))}
   ${panel("What it changes", kv([...Object.entries(c.rotation).map(([t, vs]) => [esc(typeName(t)), vs.map(tag).join("")]), ["Websites", d.websites.map((w) => `<div><a href="#/website/${w.id}">${esc(w.url)}</a></div>`).join("")]]))}</div>
  ${d.flagged.length ? panel("Flagged identifiers in this campaign", flaggedTable(d.flagged)) : ""}
  ${panel("Complaints", table(["Complaint", "Reported", "District", "Fraud type", "What it says", ""], d.nodes.map((n) => `<tr><td>${complaintLink(n.id)}${n.member ? "" : `<small>outside</small>`}</td><td class="nowrap">${esc(n.reported_at)}</td><td>${esc(n.district)}</td><td>${esc(n.fraud_type)}</td><td class="wide">${esc(n.excerpt)}${n.excerpt.length >= 180 ? "…" : ""}</td><td><button type="button" class="small quiet" data-node="${esc(n.id)}" aria-label="Show complaint ${esc(n.id)} in the graph">Show links</button></td></tr>`), { label: "Complaints in this campaign" }))}
  ${panel(`All links (${L.length})`, `<details><summary>Show as a table</summary>${table(["Between", "Strength", "Score", "Evidence", ""], L.map((l, i) => `<tr><td class="nowrap">${complaintLink(l.a)} and ${complaintLink(l.b)}</td><td>${rel(relKind(l))}</td><td class="n">${esc(l.score)}</td><td>${esc([...new Set(l.evidence.map((e) => EVIDENCE[e.type] || words(e.type)))].join(", "))}</td><td><button type="button" class="small quiet" data-link="${i}" aria-label="Explain the link between ${esc(l.a)} and ${esc(l.b)}">Explain</button></td></tr>`), { cls: "long", label: "All links" })}</details>`)}`;
  const best = (l) => { const e = [...l.evidence].sort((x, y) => y.weight - x.weight)[0]; return e ? EVIDENCE[e.type] || words(e.type) : "Similar wording"; };
  const g = linkGraph($("#g"), d.nodes, L, { onLink: showLink, onNode: showNode, label: best });
  $("#gc").innerHTML = `<span class="muted">Complaint colour:</span>${g.cats.map((x) => `<span class="dot"><i style="background:${g.colour(x)}"></i>${esc(x)}</span>`).join("")}${outside ? `<span class="dot"><i class="hollow"></i>Outside this campaign</span>` : ""}`;
  const apply = () => { const n = g.set({ kinds: new Set($$("[data-kind]").filter((x) => x.checked).map((x) => x.dataset.kind)), evidence: $("#gk").value, spine: $("#gs").checked, labels: $("#gl").checked }); $("#gn").textContent = `${n} of ${plural(L.length, "link")} shown`; };
  $$("[data-kind], #gk, #gs, #gl").forEach((x) => (x.onchange = apply)); apply();
  $("#zi").onclick = () => g.zoom(0.8); $("#zo").onclick = () => g.zoom(1.25); $("#zf").onclick = () => { g.clear(); g.fit(); apply(); };
  const see = () => { const r = $(".explorer").getBoundingClientRect(); if (r.top < 0 || r.top > innerHeight / 2) $(".explorer").scrollIntoView({ block: "start" }); $("#ld h2").focus({ preventScroll: true }); };
  $$("[data-node]").forEach((b) => (b.onclick = () => { g.pickNode(b.dataset.node); apply(); see(); }));
  $$("[data-link]").forEach((b) => (b.onclick = () => { g.pickLink(L[b.dataset.link]); apply(); see(); }));
  $("#ld").onclick = (e) => { const b = e.target.closest("[data-pick]"); if (b) { g.pickLink(L[b.dataset.pick]); apply(); $("#ld h2").focus({ preventScroll: true }); } };
  const want = param("link").split("|"), start = L.find((l) => want.includes(l.a) && want.includes(l.b)) || L.find((l) => l.status === "active") || L[0];
  if (start) { g.pickLink(start); apply(); } else $("#ld").innerHTML = `<p class="muted">This campaign has no links to explain.</p>`;   // start with the best-supported link instead of an empty panel
  bindIdentifierButtons();

  function showNode(n, ls) {
    $("#ld").innerHTML = `<h2 tabindex="-1">Complaint <span class="id">${esc(n.id)}</span></h2>${kv([["Reported", `${esc(n.reported_at)}, ${esc(n.district)}`], ["Fraud type", esc(n.fraud_type)]])}<p class="quote">${esc(n.excerpt)}${n.excerpt.length >= 180 ? "…" : ""}</p><p><a class="button" href="#/complaint/${esc(encodeURIComponent(n.id))}">Open complaint</a></p>
     <h3>${plural(ls.length, "link")}</h3><ul class="links">${ls.map((l) => `<li><button type="button" class="row-btn" data-pick="${L.indexOf(l)}">${rel(relKind(l), l.a === n.id ? l.b : l.a)}<small>${esc(best(l))}</small></button></li>`).join("")}</ul>`;
  }
}

const LINK_ACTIONS = {
  confirm: ["Confirm link", "Records that an officer agrees these two complaints belong together. The link is kept even if the rules change their mind."],
  remove: ["Remove link", "The two complaints are no longer joined directly. The campaign may split. You can restore the link later from either complaint."],
  clear: ["Take back decision", "Removes the officer's decision on this link, so the rules apply again."],
};
async function overrideLink(btn, l, action) {
  const [label, help] = LINK_ACTIONS[action];
  const remarks = await askRemarks(label, { effect: `<p><span class="id">${esc(l.a)}</span> and <span class="id">${esc(l.b)}</span></p><p>${help}</p>`, confirm: label, danger: action === "remove" }); if (remarks === null) return;
  run(btn, async () => {
    const r = await post("/api/links/override", { a: l.a, b: l.b, action, remarks }); toast(`Recorded. ${plural(r.stats.campaigns, "campaign")} now.`);
    if (where().name !== "campaign") return route();
    const now = ((await api("/api/campaigns")).campaigns || []).find((c) => c.members.includes(l.a));      // the campaign's number can change after recalculation
    const to = now ? `#/campaign/${now.id}?link=${encodeURIComponent(l.a + "|" + l.b)}` : "#/campaigns"; if (location.hash === to) route(); else location.hash = to;
  });
}
function showLink(l) {
  const k = relKind(l), ruled = l.confirmed || l.status === "removed";
  setParam("link", l.a + "|" + l.b);
  $("#ld").innerHTML = `<h2 tabindex="-1" id="lh">Why these two are linked</h2><p class="pair">${complaintLink(l.a)}${lineKey(k)}${complaintLink(l.b)}</p>
   <p>${rel(k)} <span class="muted">score ${esc(l.score)}, story similarity ${esc(l.narrative_similarity)}</span></p>${l.hold_reason ? notice("warn", esc(l.hold_reason)) : ""}
   <h3>Evidence</h3><ul class="evidence">${[...l.evidence].sort((x, y) => y.weight - x.weight).map((e) => `<li><div><b>${esc(EVIDENCE[e.type] || words(e.type))}</b> <span class="muted">${esc(kindName(e.kind))}</span>${weight(e.weight)}</div><div class="mono">${esc(e.value)}</div>${e.flagged ? `<small class="differs">Flagged: also joins different stories</small>` : ""}${e.note ? `<small>${esc(e.note)}</small>` : ""}</li>`).join("")}</ul>
   <p class="muted">The weights combine into the score. Strong needs two different kinds of evidence.</p>
   ${can("review") ? `<div class="decide">${l.confirmed ? mark("confirmed", "Confirmed by an officer") : l.status === "removed" ? mark("plain", "Removed by an officer") : mark("suggested", "Suggested by the rules")}<div class="actions">${l.confirmed ? "" : `<button type="button" class="approve" id="lc">Confirm link</button>`}${l.status === "removed" ? "" : `<button type="button" class="danger" id="lr">Remove link</button>`}${ruled ? `<button type="button" class="quiet" id="lx">Take back decision</button>` : ""}</div></div>` : ""}`;
  for (const [sel, a] of [["#lr", "remove"], ["#lc", "confirm"], ["#lx", "clear"]]) if ($(sel)) $(sel).onclick = (e) => overrideLink(e.currentTarget, l, a);
}

// ------------------------------------------------------------------ complaints
async function viewComplaints(v) {
  const rows = await page("/api/complaints"), uniq = (k) => [...new Set(rows.map((r) => r[k]).filter(Boolean))].sort();
  const sel = (id, k, p) => `<select id="${id}"><option value="">All</option>${uniq(k).map((x) => `<option ${param(p) === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>`;
  v.innerHTML = pageHead("Complaints", { sub: "Fraud types are suggested from the complaint's own words until an officer confirms them." }) + `
  <div class="filters"><label>Find <input id="q" type="search" value="${esc(param("q"))}"></label><label>Fraud type ${sel("fft", "fraud_type_name", "type")}</label><label>District ${sel("fd", "district", "district")}</label><span class="found" id="found" role="status"></span></div><div id="out"></div>`;
  const draw = () => {
    const q = $("#q").value.trim(), ql = q.toLowerCase(), t = $("#fft").value, ds = $("#fd").value; setParam("q", q); setParam("type", t); setParam("district", ds);
    const hit = rows.filter((r) => (!ql || JSON.stringify(r).toLowerCase().includes(ql)) && (!t || r.fraud_type_name === t) && (!ds || r.district === ds)); $("#found").textContent = `${hit.length} of ${plural(rows.length, "complaint")}`;
    $("#out").innerHTML = table(["Complaint", "Reported", "District", "Category given", "Fraud type", "Details", "Campaign", "What it says"], hit.map((r) => `<tr><td>${complaintLink(r.complaint_id)}</td><td class="nowrap">${esc(r.reported_at)}</td><td>${esc(r.district)}</td><td>${esc(r.category_reported)}</td><td>${esc(r.fraud_type_name)}</td><td class="n">${r.indicators}</td><td>${r.campaign ? campaignLink(r.campaign) : "—"}</td><td class="wide"><div class="clip">${esc(r.excerpt)}</div></td></tr>`),
      { cls: "long", id: "t", label: "Complaints", empty: rows.length ? "No complaint matches these filters." : `No complaints yet. <a href="#/dashboard">Import an export file</a>.` });
  };
  $("#q").oninput = draw; $("#fft").onchange = draw; $("#fd").onchange = draw; draw();
}
function highlight(text, inds) {
  const spans = inds.filter((i) => i.source === "narrative" && i.end > i.start).sort((a, b) => a.start - b.start || b.end - a.end);
  let out = "", pos = 0;
  for (const i of spans) { if (i.start < pos) continue; out += esc(text.slice(pos, i.start)) + `<mark class="t-${esc(i.type)} r-${esc(i.role)}" title="${esc(typeName(i.type))}, ${esc(i.role)}: ${esc(i.normalized)}">${esc(text.slice(i.start, i.end))}</mark>`; pos = i.end; }
  return out + esc(text.slice(pos));
}
async function viewComplaint(v, id) {
  const c = await page("/api/complaints/" + encodeURIComponent(id)), done = c.types.confirmed;
  const fields = (o) => esc(Object.entries(o || {}).filter(([, x]) => x).map(([k, x]) => `${words(k)}: ${x}`).join("; "));
  const ROLE = { complainant: "Victim's", suspect: "Suspect's", reference: "Neither", unknown: "Unclear" };
  v.innerHTML = pageHead(`Complaint ${esc(c.complaint_id)}`, { crumb: crumb("#/complaints", "Complaints", "Complaint"), marks: done ? mark("confirmed", `${esc(done.fraud_type_name)}, by ${esc(done.username)}`) : mark("suggested", esc(c.fraud_type_name)), sub: `Reported ${esc(c.reported_at)}, ${esc(c.district)}. Category given: ${esc(c.category_reported)}.${c.campaign ? ` Part of ${campaignLink(c.campaign)}.` : ""}` }) + `
  <div class="cols">${panel("In the complainant's words", `<div class="narr">${highlight(c.narrative || "", c.indicators)}</div><p class="keys"><mark class="t-upi">Payment</mark> <mark class="t-url">Website</mark> <mark class="t-phone">Contact</mark> <mark class="r-complainant">Victim's own, never used for linking</mark></p>`)}
   ${panel("From the complaint form", kv([["Suspect", fields(c.suspect)], ["Complainant", fields(c.complainant) + (can("view_complainant_pii") ? "" : ` <span class="muted">(masked for your role)</span>`)], ["Websites", c.websites.map((w) => `<div><a href="#/website/${w.id}">${esc(w.url)}</a></div>`).join("")], c.llm ? ["Local model", `${esc(c.llm.accepted_new)} new values accepted; ${esc((c.llm.rejected || []).length)} rejected as not in the text`] : null]))}</div>
  ${c.types.rules ? `<div class="cols">${panel("Suggested fraud type", suggestions(c.types.rules, c.types.model, c.model_scores, [TYPE_ROWS[1]]))}
   ${officerPanel("Officer decision", `<p>${done ? mark("confirmed", `<b>${esc(done.fraud_type_name)}</b> by ${esc(done.username)}, ${when(done.ts)}`) : mark("waiting", "Pending human verification")}</p>${can("review") ? `<div class="form"><label>Fraud type <select id="ft">${typeOptions(c.fraud_types, c.types.rules, c.types.model, "fraud_type")}</select></label><div class="actions"><button type="button" class="primary" id="confirmType">Confirm fraud type</button></div></div>` : ""}`)}</div>` : ""}
  ${panel("Details read from the complaint", table(["Type", "Detail", "Whose", "Also in", "Where it was", "Read by", "Correct it"], c.indicators.map((i) => `<tr class="${i.verified ? "" : "struck"}"><td>${esc(typeName(i.type))}</td><td class="wide"><span class="mono">${esc(i.normalized)}</span>${i.verified ? "" : `<small>marked as a wrong reading</small>`}${i.note ? `<small>${esc(i.note)}</small>` : ""}</td><td>${esc(ROLE[i.role] || i.role)}</td>
     <td>${(i.also_in || []).length ? `<details class="inline"><summary>${plural(i.also_in.length, "other complaint")}</summary>${i.also_in.slice(0, 20).map(complaintLink).join(", ")}${i.also_in.length > 20 ? "…" : ""}</details>` : "—"}</td><td>${i.source === "narrative" ? "Text" : esc(words(i.source))}</td><td>${esc(words(i.method))}</td>
     <td>${can("review") ? `<select data-ind="${i.id}" aria-label="Correct ${esc(typeName(i.type))} ${esc(i.normalized)}"><option value="">Choose…</option><option value="ok">Read correctly</option><option value="bad">Wrong reading</option><option value="complainant">Victim's</option><option value="suspect">Suspect's</option></select>` : ""}</td></tr>`), { empty: "No details were found in this complaint.", label: "Details read from the complaint" }))}
  ${panel("Links to other complaints", table(["Complaint", "Strength", "Why", ""], c.links.map((l, n) => { const o = l.a === c.complaint_id ? l.b : l.a, k = relKind(l); return `<tr><td>${complaintLink(o)}</td><td class="nowrap">${rel(k)}</td><td class="wide">${esc([...new Set(l.evidence.map((e) => EVIDENCE[e.type] || words(e.type)))].join(", "))}<details><summary>Full explanation</summary>${esc(l.explanation)}</details>${l.hold_reason ? `<small>${esc(l.hold_reason)}</small>` : ""}</td><td>${k === "removed" && can("review") ? `<button type="button" class="small" data-restore="${n}">Restore link</button>` : ""}</td></tr>`; }), { empty: "No links to other complaints.", label: "Links to other complaints" }))}`;
  bindUse();
  if ($("#confirmType")) $("#confirmType").onclick = (e) => {
    if (!$("#ft").value) { $("#ft").focus(); return toast("Choose a fraud type first."); }
    run(e.currentTarget, async () => { await post(`/api/complaints/${encodeURIComponent(id)}/type`, { fraud_type: $("#ft").value }); toast("Fraud type confirmed."); await route(); });
  };
  $$("[data-restore]").forEach((b) => (b.onclick = () => overrideLink(b, c.links[b.dataset.restore], "clear")));
  $$("select[data-ind]").forEach((s) => (s.onchange = () => {
    const m = { ok: { verified: true }, bad: { verified: false }, complainant: { verified: true, role: "complainant" }, suspect: { verified: true, role: "suspect" } }[s.value];
    if (m) run(s, async () => { await post("/api/indicators/" + s.dataset.ind, m); toast("Saved. Choose Work out again on the Campaigns page to use it for linking.", 6000); await route(); });
  }));
}

// ------------------------------------------------------------------ whose detail is it
const OWNER = { suspect: "Suspect's", complainant: "Victim's", reference: "Neither" };
let RECENT = [];                            // decisions made on this screen since it was opened, so a slip can be corrected
async function viewOwnership(v) {
  const q = await page("/api/ownership"), owner = (p) => (p.length > 1 ? "Unclear" : OWNER[p[0]]);
  const save = (b, x, role) => run(b, async () => {
    const r = await post("/api/ownership", { type: x.type, value: x.value, role, complaint_ids: x.complaints.map((c) => c.id) });
    RECENT = [{ x, role }, ...RECENT.filter((y) => y.x.type !== x.type || y.x.value !== x.value)].slice(0, 5);
    toast(`Saved for ${plural(r.complaints, "complaint")}. ${plural(r.campaigns, "campaign")} now.`); await route();
  });
  v.innerHTML = pageHead("Confirm whose detail it is", { sub: q.mode === "none" ? "Suggested owners are used for linking until an officer decides otherwise. Notices still need confirmation." : "A phone number or payment ID links complaints, or appears in a notice, only after an officer confirms it is the suspect's." }) + `
  ${RECENT.length ? panel("Just decided", `<ul class="rows">${RECENT.map((y, n) => `<li><span class="mono">${esc(y.x.value)}</span>${mark("confirmed", OWNER[y.role])}${y.role === "reference" ? `<span class="muted">Change it on the complaint's page</span>` : `<button type="button" class="small" data-swap="${n}">Change to ${y.role === "suspect" ? "victim's" : "suspect's"}</button>`}</li>`).join("")}</ul>`) : ""}
  ${q.shared ? "" : notice("ok", `No shared details are waiting. <a href="#/campaigns">See which complaints are linked and why</a>.`)}
  <div class="filters"><span class="found"><b>${q.shared}</b> in several complaints, which can link them. ${q.single} in one complaint only.</span></div>
  ${table(["Detail", "In", "What the complaints say", "Suggested", "Whose is it?"], q.items.map((x, n) => { const line = (c) => `<div class="says">${complaintLink(c.id)} …${esc(c.context)}…</div>`; return `<tr><td><span class="muted">${esc(typeName(x.type))}</span><div class="mono">${esc(x.value)}</div></td><td class="nowrap">${plural(x.complaints.length, "complaint")}</td>
    <td class="wide">${x.complaints.slice(0, 2).map(line).join("")}${x.complaints.length > 2 ? `<details><summary>${x.complaints.length - 2} more</summary>${x.complaints.slice(2).map(line).join("")}</details>` : ""}</td><td class="nowrap">${mark("suggested", owner(x.proposed))}</td>
    <td>${can("review") ? `<div class="actions tight">${Object.entries(OWNER).map(([k, t]) => `<button type="button" class="small" data-own="${n}" data-r="${k}" ${k === "reference" ? `title="For example a real helpline or a well-known business"` : ""}>${t}</button>`).join("")}</div>` : ""}</td></tr>`; }), { empty: "Nothing is waiting.", label: "Details waiting for an officer" })}`;
  $$("[data-own]").forEach((b) => (b.onclick = async () => {
    const x = q.items[b.dataset.own];
    if (b.dataset.r === "reference" && (await askRemarks("This detail is neither side's", { effect: `<p class="mono">${esc(x.value)}</p><p>It will not link complaints or appear in a notice. Use this for a real helpline or a well-known business. It can then be changed only on each complaint's own page.</p>`, confirm: "Record as neither", remarks: false })) === null) return;
    save(b, x, b.dataset.r);
  }));
  $$("[data-swap]").forEach((b) => (b.onclick = () => { const y = RECENT[b.dataset.swap]; save(b, y.x, y.role === "suspect" ? "complainant" : "suspect"); }));
}

// ------------------------------------------------------------------ infrastructure
async function viewIntel(v, domain) {
  const [d, clusters] = await Promise.all([page("/api/register"), page("/api/infrastructure")]);
  const opt = (a) => a.map((x) => `<option>${esc(x)}</option>`).join("");
  v.innerHTML = pageHead("Infrastructure", { sub: "What is known about domains: who shares hosting, what is on the register, and which lists name them." }) + `
  ${panel("Look up a domain", `<form class="form-row" id="lookForm"><label>Domain <input id="dom" spellcheck="false" autocapitalize="none" value="${esc(domain || "")}"></label><button type="submit" class="primary" id="look">Look up</button></form><div id="lookOut" aria-live="polite"></div>`)}
  ${panel(`Domains that share infrastructure (${clusters.length})`, table(["Domains", "What they share"], clusters.map((k) => `<tr><td>${k.domains.map((x) => `<div><a class="mono" href="#/intel/${esc(encodeURIComponent(x))}">${esc(x)}</a></div>`).join("")}</td><td>${k.shared.map((x) => `<div><b>${esc(words(x.kind))}</b> <span class="mono">${esc(x.value)}</span> <span class="muted">${esc(x.domains.join(", "))}</span></div>`).join("")}</td></tr>`), { empty: "None found.", label: "Domains that share infrastructure" }), { note: "Joined by IP address, name servers, certificate or registrant. Common hosting is ignored." })}
  ${panel(`Register (${d.register.length})`, table(["Entry", "Kind", "Status", "Source", "Last seen"], d.register.map((r) => `<tr><td class="mono">${esc(r.value)}</td><td>${esc(typeName(r.kind))}</td><td>${esc(r.status)}${r.action_detail ? `<small>${esc(r.action_detail)}</small>` : ""}</td><td>${esc(r.source)}</td><td class="nowrap">${when(r.last_seen)}</td></tr>`), { cls: "long", empty: "The register is empty.", label: "Register" }))}
  ${panel(`Blacklist (${d.blacklist.length})`, `${table(["Domain", "Status", "Source", "Listed", "Confidence", "Reason"], d.blacklist.slice(0, 300).map((r) => `<tr><td class="mono">${esc(r.value)}</td><td>${esc(r.status)}</td><td>${esc(r.source)}</td><td class="nowrap">${when(r.listed_at)}</td><td class="n">${esc(r.confidence)}</td><td>${esc(r.reason)}</td></tr>`), { cls: "long", empty: "No list has been imported.", label: "Blacklist" })}${d.blacklist.length > 300 ? `<p class="muted">Showing the newest 300 of ${d.blacklist.length}.</p>` : ""}
    <h3>Feeds</h3>${d.feeds.map((f) => `<div>${esc(f.name)}: ${esc(f.count)} entries, ${when(f.last_refresh)}</div>`).join("") || `<p class="muted">None loaded.</p>`}<div class="actions"><button type="button" id="feeds" ${off("review")}>Refresh public feeds</button><span class="muted">Works only when live lookups are switched on.</span></div>`)}
  <div class="cols">${officerPanel("Add or update a register entry", `<form class="form" id="regForm"><label>Domain or identifier <input id="rv" required spellcheck="false"></label><div class="two"><label>Kind <select id="rk">${["domain", "upi", "phone", "telegram", "instagram", "facebook", "bank_account", "email"].map((x) => `<option value="${x}">${typeName(x)}</option>`).join("")}</select></label><label>Status <select id="rs">${opt(d.statuses)}</select></label></div><label>Action taken, if any <input id="ra"></label><label>Notes <input id="rn"></label><div class="actions"><button type="submit" class="primary" id="radd" ${off("review")}>Save entry</button></div></form>`)}
   ${officerPanel("Import an authorised blacklist", `<form class="form" id="blForm"><label>List file, one domain or address per line <input type="file" id="bf"></label><label>Name of the source <input id="bn" required></label><div class="two"><label>Confidence, 0 to 1 <input id="bc" type="number" step="0.05" min="0" max="1" value="0.8"></label><label>Status <select id="bs">${opt(["Confirmed Blacklisted", "Reported", "Suspected"])}</select></label></div><label>Reason <input id="br"></label><div class="actions"><button type="submit" class="primary" id="bimp" ${off("review")}>Import list</button></div></form>`)}</div>`;
  const look = (b) => {
    const x = $("#dom").value.trim(); if (!x) return $("#dom").focus();
    return run(b, async () => {
      const r = await api("/api/domain/" + x.split("/").map(encodeURIComponent).join("/")), st = r.status, lk = r.lookalikes, s = (r.intel || {}).summary || {};
      $("#lookOut").innerHTML = kv([["Domain", `<b class="mono">${esc(x)}</b>`], ["Register", `<b>${esc(st.status)}</b>`], ["Blacklist", `${esc(st.blacklist.status)} ${esc(st.blacklist.source || "")}`], ["Complaints", st.complaints.map(complaintLink).join(", ") || "None"], ["Brand look-alike", lk.brand ? esc(`${lk.brand.brand}, ${lk.brand.method}`) : ""], ["Known variants", esc(lk.known_variants.map((y) => `${y.domain} (${y.method}, ${y.status})`).join("; "))],
        ["Registrar", esc(s.registrar || "Unavailable")], ["Age in days", esc(s.age_days ?? "Unavailable")], ["IP and network", `${esc(s.ip || "Unavailable")} ${esc(s.asn || "")}`], ["Source of these details", r.intel._source === "fixture" ? "Sample data (offline demo)" : esc(r.intel._source)]], "wide");
    });
  };
  $("#lookForm").onsubmit = (e) => { e.preventDefault(); look($("#look")); }; if (domain) look();
  $("#regForm").onsubmit = (e) => { e.preventDefault(); run($("#radd"), async () => { await post("/api/register", { value: $("#rv").value, kind: $("#rk").value, status: $("#rs").value, action_detail: $("#ra").value, notes: $("#rn").value }); toast("Entry saved."); await route(); }); };
  $("#blForm").onsubmit = (e) => {
    e.preventDefault(); const f = $("#bf").files[0]; if (!f) { $("#bf").focus(); return toast("Choose a list file first."); }
    const fd = new FormData(); fd.append("file", f); fd.append("name", $("#bn").value); fd.append("confidence", $("#bc").value); fd.append("status", $("#bs").value); fd.append("reason", $("#br").value || "authorised list");
    run($("#bimp"), async () => { const r = await post("/api/blacklist/import", fd); toast(`Imported ${plural(r.imported, "entry", "entries")}.`); await route(); });
  };
  $("#feeds").onclick = (e) => run(e.currentTarget, async () => { const r = await post("/api/feeds/refresh"); toast(Object.entries(r).map(([k, x]) => `${words(k)}: ${typeof x === "object" ? JSON.stringify(x) : x}`).join("; "), 8000); });
}

// ------------------------------------------------------------------ monitoring
async function viewMonitor(v) {
  const [al, st] = await Promise.all([page("/api/alerts"), page("/api/monitor/status")]);
  v.innerHTML = pageHead("Monitoring", { sub: `${plural(st.monitored, "page")} watched. ${st.interval_minutes ? `Checked every ${st.interval_minutes} minutes.` : "Automatic checks are off."} Last check: ${st.last ? `${when(st.last.ts)}, ${plural(st.last.alerts, "change")}` : "never"}.`,
    actions: `${st.demo ? `<button type="button" id="chg" ${off("capture")}>Demo: ${st.demo_changed ? "restore the replica site" : "change a replica site"}</button>` : ""}<button type="button" class="primary" id="run" ${off("capture")}>Check all sites now</button>` }) + `
  ${table(["Time", "Website", "Change", "Severity", "What changed", ""], al.map((a) => `<tr class="${a.acknowledged ? "done" : ""}"><td class="nowrap">${when(a.ts)}</td><td><a href="#/website/${a.website_id}">${esc(a.url)}</a></td><td>${esc(words(a.kind))}</td><td>${esc(words(a.severity))}</td><td class="wide">${esc(a.detail)}</td><td>${a.acknowledged ? mark("plain", "Seen") : can("review") ? `<button type="button" class="small" data-ack="${a.id}">Mark as seen</button>` : mark("waiting", "Open")}</td></tr>`), { cls: "long", empty: "No changes found so far. A check captures each site again and compares it with the last time.", label: "Changes on monitored sites" })}
  <p class="muted">Compared each time: IP address, DNS, hosting, registrar, certificate, content, payment gateway, payment IDs, related domains, blacklist status and whether the site is up.${st.interval_minutes ? "" : " To check automatically, set monitoring.interval_minutes in the settings and restart."}</p>`;
  if ($("#chg")) $("#chg").onclick = (e) => run(e.currentTarget, async () => { const r = await post("/api/demo/change"); toast(r.changed ? "The replica of quickprofit-trade.xyz now shows new payment details. Run a check to find the change." : "The replica is back to its first version.", 7000); await route(); });
  $("#run").onclick = (e) => run(e.currentTarget, async () => { const j = await post("/api/monitor/run"); watchJob(j.job, "Checking the monitored sites.", () => refreshIf("monitor")); });
  $$("[data-ack]").forEach((b) => (b.onclick = () => run(b, async () => { await post(`/api/alerts/${b.dataset.ack}/ack`); await route(); })));
}

// ------------------------------------------------------------------ notices
const noticeStatus = (n) => (n.status === "pending approval" ? mark("waiting", "Awaiting approval") : `${mark(n.status.startsWith("approved") ? "confirmed" : "plain", `${n.status.startsWith("approved") ? "Approved, send manually;" : esc(words(n.status))} by ${esc(n.decided_by)}`)}<small>${when(n.decided_at)}</small>${n.remarks ? `<small>${esc(n.remarks)}</small>` : ""}`);
const noticeFiles = (n) => (can("view_evidence") ? `<div class="actions tight"><button type="button" class="small" data-preview="${n.id}">Preview</button><a class="button small" href="/api/notices/${n.id}/docx">DOCX</a><a class="button small" href="/api/notices/${n.id}/pdf">PDF</a></div>` : "—");
function bindPreview() {                    // shows the real PDF in the page; opening it is recorded like a download
  $$("[data-preview]").forEach((b) => (b.onclick = () => run(b, async () => {
    const r = await fetch(`/api/notices/${b.dataset.preview}/pdf`, { credentials: "same-origin" });
    if (!r.ok) throw new Error("The draft's PDF could not be opened. Create the draft again.");
    const url = URL.createObjectURL(await r.blob()), m = document.createElement("dialog");
    m.className = "sheet"; m.setAttribute("aria-label", `Draft notice ${b.dataset.preview}`);
    m.innerHTML = `<div class="panel-head"><h2>Draft notice ${esc(b.dataset.preview)}</h2><button type="button" class="quiet icon-btn" aria-label="Close">${icon("close")}</button></div><iframe title="Draft notice ${esc(b.dataset.preview)}" src="${url}"></iframe>`;
    document.body.append(m); $("button", m).onclick = () => m.close(); m.onclose = () => { URL.revokeObjectURL(url); m.remove(); b.focus(); }; m.showModal();
  })));
}
async function viewNotices(v) {
  const ns = await page("/api/notices"), open = ns.filter((n) => n.status === "pending approval").length;
  v.innerHTML = pageHead("Draft notices", { sub: `The system never sends a notice. An authorised officer approves or rejects each draft, and nobody can approve their own.${open ? ` ${open} waiting.` : ""}` }) + `
  ${table(["No.", "Website", "Drafted", "Status", "Files", "SHA-256 when drafted", ""], ns.map((n) => `<tr><td class="n">${n.id}</td><td class="wide"><a href="#/website/${n.website_id}?tab=5">${esc(n.url)}</a></td><td class="nowrap">${when(n.ts)}<small>by ${esc(n.created_by)}</small></td><td>${noticeStatus(n)}</td><td>${noticeFiles(n)}</td>
   <td class="mono nowrap"><div title="${esc(n.docx_sha256)}">DOCX ${esc((n.docx_sha256 || "").slice(0, 16))}…</div><div title="${esc(n.pdf_sha256)}">PDF ${esc((n.pdf_sha256 || "").slice(0, 16))}…</div></td>
   <td>${n.status === "pending approval" && can("approve_notice") ? `<div class="actions tight"><button type="button" class="small approve" data-n="${n.id}" data-d="approved">Approve</button><button type="button" class="small danger" data-n="${n.id}" data-d="rejected">Reject</button></div>` : ""}</td></tr>`), { empty: `No drafts yet. Open a website from the <a href="#/queue">patrol queue</a>, record a decision, then create a draft.`, label: "Draft notices" })}
  ${open && !can("approve_notice") ? `<p class="muted">Your role cannot approve notices.</p>` : ""}`;
  bindPreview();
  $$("[data-n]").forEach((b) => (b.onclick = async () => {
    const yes = b.dataset.d === "approved", remarks = await askRemarks(`${yes ? "Approve" : "Reject"} draft notice ${b.dataset.n}`, { effect: `<p>${yes ? "Records your approval of this draft. It is not sent; sending it is done outside this system." : "Records that this draft must not be used."}</p>`, confirm: yes ? "Approve draft" : "Reject draft", danger: !yes }); if (remarks === null) return;
    run(b, async () => { await post(`/api/notices/${b.dataset.n}/decision`, { decision: b.dataset.d, remarks }); toast(yes ? "Draft approved." : "Draft rejected."); await route(); });
  }));
}

// ------------------------------------------------------------------ records
async function viewRecords(v) {
  const rows = await page("/api/records");
  const cols = ["Complaint ID", "URL", "Final URL", "Domain", "Website Type", "Fraud Type", "Blacklist Status", "Blacklist Source", "Domain Age", "Hosting/IP", "Payment Mode", "Payment Gateway", "Anonymous Transfer", "Suspicious Payment Indicator", "Payment Red Flags", "Website Red Flags", "Risk Score", "Red-Flag Percentage", "Risk Level", "AI Confidence", "Evidence Available", "Human Verification", "Reviewer Remarks", "Action Recommended", "Date/Time"];
  const long = new Set(["Payment Red Flags", "Website Red Flags", "Reviewer Remarks"]);
  v.innerHTML = pageHead("Records", { sub: `One row for each website in each complaint, in the format of Section C. ${plural(rows.length, "row")}.`, actions: `<a class="button" href="/api/export/records.csv">Export CSV</a><a class="button primary" href="/api/export/records.xlsx">Export XLSX</a>` }) +
   table(cols, rows.map((r) => `<tr>${cols.map((c) => `<td class="${c === "Complaint ID" ? "pin" : ""}">${c === "Risk Level" ? badge(r[c]) : c === "Complaint ID" ? complaintLink(r[c]) : long.has(c) ? `<div class="clip" title="${esc(r[c])}">${esc(r[c])}</div>` : esc(r[c])}</td>`).join("")}</tr>`), { cls: "long records", empty: "No records yet.", label: "Records, scrolls sideways" });
}

// ------------------------------------------------------------------ audit trail
async function viewAudit(v) {
  const a = await page("/api/audit"), acts = [...new Set(a.entries.map((e) => e.action))].sort(), who = [...new Set(a.entries.map((e) => e.username))].sort();
  v.innerHTML = pageHead("Audit trail", { sub: `Each entry carries a fingerprint of the one before it, so a changed or missing entry shows.${a.entries.length >= 1000 ? " Showing the newest 1,000." : ""}` }) + `
  ${a.verify.ok ? notice("ok", `The chain is intact. Latest fingerprint <span class="mono">${esc(String(a.verify.head).slice(0, 16))}…</span>`) : notice("bad", `<b>The chain is broken at entry ${esc(a.verify.broken_at)}.</b> Entries from there on cannot be trusted.`)}
  <div class="filters"><label>Find <input id="q" type="search" value="${esc(param("q"))}"></label><label>Person <select id="fu"><option value="">Everyone</option>${who.map((x) => `<option ${param("user") === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label><label>Action <select id="fa"><option value="">All</option>${acts.map((x) => `<option value="${esc(x)}" ${param("action") === x ? "selected" : ""}>${esc(words(x))}</option>`).join("")}</select></label><span class="found" id="found" role="status"></span></div><div id="out"></div>`;
  const draw = () => {
    const q = $("#q").value.trim(), ql = q.toLowerCase(), u = $("#fu").value, k = $("#fa").value; setParam("q", q); setParam("user", u); setParam("action", k);
    const hit = a.entries.filter((e) => (!u || e.username === u) && (!k || e.action === k) && (!ql || JSON.stringify(e).toLowerCase().includes(ql))); $("#found").textContent = `${hit.length} of ${plural(a.entries.length, "entry", "entries")}`;
    $("#out").innerHTML = table(["Time", "Person", "Action", "About", "Detail"], hit.map((e) => `<tr><td class="nowrap">${when(e.ts)}</td><td>${esc(e.username)}</td><td>${esc(words(e.action))}</td><td class="mono any">${esc(e.target)}</td><td class="wide"><div class="clip" title="${esc(e.detail)}">${esc(e.detail)}</div></td></tr>`), { cls: "long", empty: "No entry matches.", label: "Audit trail" });
  };
  $("#q").oninput = draw; $("#fu").onchange = draw; $("#fa").onchange = draw; draw();
}

// ------------------------------------------------------------------ administration
async function viewAdmin(v) {
  const cfg = await page("/api/config"), u = can("manage_users") ? await page("/api/users") : null;
  v.innerHTML = pageHead("Administration") + `
  ${panel("Rules and settings", `<div class="form-row"><label>File <select id="cf">${cfg.files.map((f) => `<option>${esc(f)}</option>`).join("")}</select></label><button type="button" id="cl">Reload</button>${cfg.editable ? `<button type="button" class="primary" id="cs">Check and save</button>` : `<span class="muted">Your role can read these but not change them.</span>`}</div><label class="sr" for="ct">File contents</label><textarea id="ct" rows="22" class="mono" spellcheck="false" ${cfg.editable ? "" : "readonly"}></textarea>`, { note: "Red-flag rules, weights, fraud types, lists and roles. Saving scores every website again." })}
  <div class="cols">${panel("Integrity checks", `<div class="actions"><button type="button" id="ve" ${off("view_evidence")}>Check evidence files</button><button type="button" id="va" ${off("view_audit")}>Check audit trail</button></div><div id="vo" aria-live="polite"></div>`, { note: "Works out the fingerprints again and compares them with the ones recorded." })}
   ${panel("Change my password", `<form class="form-row" id="pwForm"><label>New password, at least 10 characters <input id="np" type="password" autocomplete="new-password" minlength="10" required></label><button type="submit" id="cp">Change password</button></form>`)}</div>
  ${u ? panel("People", `${table(["User", "Role", "Can sign in", ""], u.users.map((x) => `<tr><td>${esc(x.username)}</td><td>${esc(words(x.role))}</td><td>${x.active ? "Yes" : "No"}</td><td><button type="button" class="small ${x.active ? "danger" : ""}" data-u="${x.id}" data-name="${esc(x.username)}" data-on="${x.active ? 1 : ""}">${x.active ? "Disable" : "Enable"}</button></td></tr>`), { label: "People" })}
    <form class="form-row" id="userForm"><label>Username <input id="nu" required spellcheck="false" autocomplete="off"></label><label>Role <select id="nr">${Object.keys(u.roles).map((r) => `<option value="${esc(r)}">${esc(words(r))}</option>`).join("")}</select></label><button type="submit" id="addu">Add person</button></form><div id="newUser" aria-live="polite"></div>`) : ""}`;
  const load = () => run(null, async () => { $("#ct").value = await page("/api/config/" + $("#cf").value); });
  $("#cl").onclick = load; $("#cf").onchange = load; load();
  if ($("#cs")) $("#cs").onclick = (e) => run(e.currentTarget, async () => { const r = await api("/api/config/" + $("#cf").value, { method: "PUT", body: { text: $("#ct").value, reassess: true } }); toast("Settings saved."); if (r.job) watchJob(r.job, "Scoring the websites again."); });
  $("#ve").onclick = (e) => run(e.currentTarget, async () => { const r = await api("/api/evidence/verify"); $("#vo").innerHTML = r.ok ? notice("ok", `${plural(r.checked, "evidence file")} checked. All match.`) : notice("bad", `Problems found: ${esc(JSON.stringify(r.problems.slice(0, 5)))}`); });
  $("#va").onclick = (e) => run(e.currentTarget, async () => { const r = await api("/api/audit"); $("#vo").innerHTML = r.verify.ok ? notice("ok", `The audit trail is intact. Latest fingerprint <span class="mono">${esc(r.verify.head.slice(0, 16))}…</span>`) : notice("bad", `The audit trail is broken at entry ${esc(r.verify.broken_at)}.`); });
  $("#pwForm").onsubmit = (e) => { e.preventDefault(); run($("#cp"), async () => { await post("/api/password", { new_password: $("#np").value }); $("#np").value = ""; toast("Password changed."); }); };
  if (!u) return;
  $$("[data-u]").forEach((b) => (b.onclick = async () => {
    if (b.dataset.on && (await askRemarks(`Disable ${b.dataset.name}`, { effect: "<p>This person can no longer sign in. You can enable the account again.</p>", confirm: "Disable account", danger: true, remarks: false })) === null) return;
    run(b, async () => { await post(`/api/users/${b.dataset.u}/toggle`); await route(); });
  }));
  $("#userForm").onsubmit = (e) => { e.preventDefault(); run($("#addu"), async () => { const r = await post("/api/users", { username: $("#nu").value, role: $("#nr").value }); $("#newUser").innerHTML = notice("warn", `First password for <b>${esc(r.username)}</b>: <code>${esc(r.initial_password)}</code><br>It is shown only now. Write it down before leaving this page.`); $("#nu").value = ""; }); };
}

boot().catch(() => showLogin());
