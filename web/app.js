"use strict";
// Vestige Intel UI. Plain JS, no build step. Every string from complaints or captured pages is escaped (hostile input).
const $ = (s, el = document) => el.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let ME = null;
const can = (p) => ME && ME.permissions.includes(p);

async function api(path, opts = {}) {
  const o = { headers: {}, credentials: "same-origin", ...opts };
  if (o.body && !(o.body instanceof FormData)) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(o.body); }
  const r = await fetch(path, o);
  if (r.status === 401) { showLogin(); throw new Error("not signed in"); }
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error((data && data.detail) || data || r.statusText);
  return data;
}
function toast(msg, ms = 3500) { const t = $("#toast"); t.textContent = msg; t.classList.remove("hidden"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.add("hidden"), ms); }
// In-page replacement for prompt(): resolves to the remarks text, or null if cancelled.
function askRemarks(title) {
  return new Promise((resolve) => {
    const m = $("#modal"), f = $("#modalForm"), txt = $("#modalText");
    $("#modalTitle").textContent = title; txt.value = ""; m.classList.remove("hidden"); txt.focus();
    const done = (v) => { m.classList.add("hidden"); f.onsubmit = null; $("#modalCancel").onclick = null; resolve(v); };
    f.onsubmit = (e) => { e.preventDefault(); done(txt.value); };
    $("#modalCancel").onclick = () => done(null);
  });
}
const fail = (e) => toast("⚠ " + e.message, 6000);
const badge = (lvl, pct) => `<span class="badge ${esc(lvl)}">${esc(lvl || "—")}${pct !== undefined && pct !== "" ? " " + esc(pct) + "%" : ""}</span>`;
const tier = (t) => `<span class="tag ${esc(t)}">${esc(t)}</span>`;
const when = (ts) => {                      // stored in UTC; shown in Indian time and labelled
  if (!ts) return "—";
  if (!/T.*(Z|[+-]\d\d:\d\d)$/.test(ts)) return esc(String(ts).replace("T", " ").slice(0, 19));
  return esc(new Date(new Date(ts).getTime() + 19800000).toISOString().replace("T", " ").slice(0, 19) + " IST");
};
const runSummary = (r) => !r || typeof r !== "object" ? "" : r.complaints !== undefined ? `${r.complaints} complaints, ${r.websites} websites, ${r.campaigns} suspected campaigns.` : r.websites !== undefined ? `${r.websites} websites checked.` : "";
const EVIDENCE = { url: "Same web address", domain: "Same website", upi: "Same UPI ID", bank_account: "Same bank account", crypto_wallet: "Same crypto wallet", phone: "Same phone number", whatsapp: "Same phone number", email: "Same e-mail",
  telegram: "Same Telegram handle", instagram: "Same Instagram handle", facebook: "Same Facebook page", payment_link: "Same payment link", kit_exact: "Identical page layout", kit_near: "Similar page layout", method: "Same story wording",
  lookalike_sibling: "Look-alike website names", ip: "Same hosting address", nameserver_set: "Same name servers", cert_fingerprint: "Same security certificate" };

// ------------------------------------------------------------------ auth
function showLogin() { $("#app").classList.add("hidden"); $("#login").classList.remove("hidden"); }
$("#loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  try { await api("/api/login", { method: "POST", body: { username: f.get("username"), password: f.get("password") } }); boot(); }
  catch (err) { $("#loginErr").textContent = err.message; }
});
$("#logout").onclick = async () => { await api("/api/logout", { method: "POST" }); showLogin(); };

async function boot() {
  try { ME = await api("/api/me"); } catch { return; }
  $("#login").classList.add("hidden"); $("#app").classList.remove("hidden");
  $("#who").textContent = `${ME.username} (${ME.role.replace("_", " ")})`;
  route();
}
window.addEventListener("hashchange", route);

const ROUTES = {
  dashboard: viewDashboard, queue: viewQueue, website: viewWebsite, campaigns: viewCampaigns, campaign: viewCampaign,
  complaints: viewComplaints, complaint: viewComplaint, ownership: viewOwnership, intel: viewIntel, monitor: viewMonitor, notices: viewNotices,
  records: viewRecords, admin: viewAdmin,
};
async function route() {
  if (!ME) return;
  const [name, arg] = (location.hash.replace(/^#\//, "") || "dashboard").split("/");
  document.querySelectorAll("nav a").forEach((a) => a.classList.toggle("active", a.getAttribute("href") === "#/" + name || (name === "website" && a.getAttribute("href") === "#/queue") || (name === "campaign" && a.getAttribute("href") === "#/campaigns") || (name === "complaint" && a.getAttribute("href") === "#/complaints")));
  const v = $("#view");
  SCROLL = window.scrollY;
  v.innerHTML = `<p class="muted">Loading…</p>`;
  try { await (ROUTES[name] || viewDashboard)(v, arg ? decodeURIComponent(arg) : undefined); } catch (e) { v.innerHTML = `<div class="note">⚠ ${esc(e.message)}</div>`; }
}

// ------------------------------------------------------------------ jobs
async function watchJob(id, label, done) {
  const b = $("#banner");
  const tick = async () => {
    let j;
    try { j = await api("/api/jobs/" + id); } catch (e) { b.innerHTML = ""; return; }
    if (j.status === "running") { b.innerHTML = `<div class="note info">⏳ ${esc(label)}: ${esc(j.progress || "working…")}</div>`; setTimeout(tick, 1500); }
    else if (j.status === "done") { b.innerHTML = `<div class="note info">✔ ${esc(label)} finished. ${esc(runSummary(j.result))}</div>`; setTimeout(() => (b.innerHTML = ""), 8000); done && done(j); }
    else { b.innerHTML = `<div class="note">✖ ${esc(label)} failed: <pre>${esc(j.error)}</pre></div>`; }
  };
  tick();
}

// ------------------------------------------------------------------ dashboard
async function viewDashboard(v) {
  const s = await api("/api/summary");
  const m = s.mode;
  const lv = (k) => s.risk_levels[k] || 0;
  v.innerHTML = `
  <h2>Today's patrol</h2>
  <div class="row" style="margin-bottom:12px">
    <span class="tag">${m.live_lookups ? "Live domain lookups ON" : "Offline: domain intel from labelled fixtures"}</span>
    <span class="tag">${m.external_capture ? "External capture ON" : "External capture OFF"}</span>
    ${m.demo_replicas ? `<span class="tag">Demo replica sites enabled</span>` : ""}
    <span class="tag">${m.browser.available ? "Screenshots: working" : "Screenshots not working: " + esc(m.browser.reason)}</span>
    <span class="tag">Local model for type suggestions: ${!m.llm.types.enabled ? "off, rules only" : m.llm.types.installed ? "ready (" + esc(m.llm.types.model) + ")" : m.llm.types.reachable ? "not installed, rules only" : "not running, rules only"}</span>
  </div>
  ${s.complaints ? `<div class="note info" style="margin-bottom:12px">${s.owners_waiting ? `Next: <a href="#/ownership">confirm whose ${s.owners_waiting} shared details are</a>. They link complaints only after that.` : `Next: <a href="#/campaigns">see which complaints are linked and why</a>, or open the <a href="#/queue">patrol queue</a>.`}</div>` : ""}
  <div class="grid g6">
    <div class="card stat"><b>${s.complaints}</b><span>Complaints</span></div>
    <div class="card stat"><b>${s.indicators}</b><span>Suspect indicators</span></div>
    <div class="card stat"><b>${s.websites}</b><span>Websites</span></div>
    <div class="card stat"><b>${s.campaigns}</b><span>Suspected campaigns</span></div>
    <div class="card stat"><b>${s.pending_review}</b><span>Awaiting officer review</span></div>
    <div class="card stat"><b>${s.alerts_open}</b><span>Open alerts</span></div>
  </div>
  <div class="grid g2" style="margin-top:14px">
    <div class="card"><h3>Ingest daily NCRP export</h3>
      <p class="muted">XLSX or CSV. The header row is detected automatically; unreadable rows are reported, never dropped silently.</p>
      <div class="row"><input type="file" id="file" accept=".xlsx,.xlsm,.csv"> <button class="primary" id="up" ${can("ingest") ? "" : "disabled"}>Ingest & analyse</button></div>
      <hr style="border:0;border-top:1px solid var(--line);margin:14px 0">
      <div class="row"><button id="demo" ${can("ingest") ? "" : "disabled"}>Load synthetic demo dataset</button><span class="muted small">73 fictional complaints, replica sites, seeded register</span></div>
      <div id="ingestOut" class="small" style="margin-top:8px"></div>
    </div>
    <div class="card"><h3>Risk distribution</h3>
      <div class="row">${["Critical", "High", "Medium", "Low"].map((k) => `${badge(k)} <b>${lv(k)}</b>`).join(" &nbsp; ")}</div>
      <h3 style="margin-top:14px">Linking</h3>
      ${s.linking_stats ? `<div class="kv"><div>Active links</div><div>${s.linking_stats.active}</div><div>Held bridges (pending review)</div><div>${s.linking_stats.held}</div>
      <div>Flagged shared/decoy identifiers</div><div>${s.flagged_identifiers}</div><div>Officer-removed links</div><div>${s.linking_stats.removed}</div></div>` : `<p class="muted">No campaigns computed yet.</p>`}
      ${s.last_run ? `<p class="muted small">Last run: ${esc(runSummary(s.last_run))}</p>` : ""}
      <p class="muted small">Notices awaiting the authorised officer: ${s.notices_pending}</p>
    </div>
  </div>
  <div class="card" style="margin-top:14px"><h3>Recent batches</h3>
    <table><tr><th>#</th><th>File</th><th>SHA-256 of file</th><th>Ingested</th><th>Imported</th><th>Duplicates</th><th>By</th></tr>
    ${s.batches.map((b) => `<tr><td>${b.id}</td><td>${esc(b.filename)}</td><td class="mono small">${esc(b.sha256)}</td><td>${when(b.ingested_at)}</td><td>${b.imported}</td><td>${b.skipped}</td><td>${esc(b.username)}</td></tr>`).join("") || `<tr><td colspan=7 class="muted">Nothing ingested yet.</td></tr>`}</table></div>`;
  const after = (r) => {
    $("#ingestOut").innerHTML = `Imported <b>${r.imported.length}</b>, duplicates ${r.duplicates.length}. Columns: ${esc(Object.entries(r.column_map).map(([k, c]) => `${k}←"${c}"`).join(", "))}${r.problems.length ? `<br>Problems: ${esc(r.problems.slice(0, 5).map((p) => (p.row ? "row " + p.row + ": " : "") + p.reason).join("; "))}` : ""}`;
    watchJob(r.job, "Processing batch", () => route());
  };
  $("#up").onclick = async () => {
    const f = $("#file").files[0]; if (!f) return toast("Choose a file first");
    const fd = new FormData(); fd.append("file", f);
    try { after(await api("/api/ingest", { method: "POST", body: fd })); } catch (e) { fail(e); }
  };
  $("#demo").onclick = async () => { try { after(await api("/api/demo/load", { method: "POST" })); } catch (e) { fail(e); } };
}

// ------------------------------------------------------------------ queue
async function viewQueue(v) {
  const rows = await api("/api/websites");
  v.innerHTML = `<div class="row"><h2>Patrol queue</h2><span class="spacer"></span>
    <input id="q" placeholder="Filter (domain, type, status…)" style="width:280px">
    <select id="fv"><option value="">All verification states</option><option>Pending</option><option>Confirmed</option><option>Rejected</option><option>Requires Further Examination</option></select></div>
  <p class="muted">AI output is a recommendation. Every row needs an officer decision before any notice.</p>
  <table id="t"><thead><tr><th>Risk</th><th>URL</th><th>Domain status</th><th>Blacklist</th><th>Suggested website type</th><th>Payment</th><th>Campaign</th><th>Complaints</th><th>Verification</th><th>Action</th></tr></thead><tbody></tbody></table>`;
  const draw = () => {
    const q = $("#q").value.toLowerCase(), fv = $("#fv").value;
    $("#t tbody").innerHTML = rows.filter((r) => (!q || JSON.stringify(r).toLowerCase().includes(q)) && (!fv || r["Human Verification"].startsWith(fv))).map((r) => `
      <tr class="click" data-id="${r.website_id}"><td>${badge(r["Risk Level"], r["Red-Flag Percentage"])}</td>
      <td><b>${esc(r.URL)}</b>${r["Final URL"] && r["Final URL"] !== r.URL ? `<br><span class="muted small">→ ${esc(r["Final URL"])}</span>` : ""}</td>
      <td>${esc(r["Domain Status"])}</td><td>${esc(r["Blacklist Status"])}${r["Blacklist Source"] ? `<br><span class="small muted">${esc(r["Blacklist Source"])}</span>` : ""}</td>
      <td>${esc(r["Website Type"])}${r["Model Website Type (unconfirmed)"] && r["Model Website Type (unconfirmed)"] !== r["Website Type"] ? `<br><span class="small">model says: ${esc(r["Model Website Type (unconfirmed)"])}</span>` : ""}<br><span class="small muted">rules' confidence ${esc(r["AI Confidence"])}</span></td>
      <td>${esc(r["Payment Mode"] || "—")}<br><span class="small muted">payment risk ${esc(r["Payment Risk %"])}%</span></td>
      <td>${r.Campaign ? `<a href="#/campaign/${esc(r.Campaign)}">${esc(r.Campaign)}</a>` : "—"}</td><td>${r.complaints.length}</td>
      <td>${esc(r["Human Verification"])}</td><td>${esc(r["Action Recommended"])}</td></tr>`).join("");
    document.querySelectorAll("#t tr.click").forEach((tr) => (tr.onclick = (e) => { if (e.target.tagName !== "A") location.hash = "#/website/" + tr.dataset.id; }));
  };
  $("#q").oninput = draw; $("#fv").onchange = draw; draw();
}

// ------------------------------------------------------------------ type suggestions: the rules' answer and the model's, side by side
const TYPE_ROWS = [["website_type", "Website type", "wt"], ["fraud_type", "Fraud type", "ft"]];
function suggestions(rules, model, scores, rows) {
  const m = model || {}, answered = m.status === "answered";
  const differ = (k) => answered && m[k] && m[k] !== rules[k];
  const cell = (src, k, sel) => src[k] ? `${esc(src[k + "_name"])}${differ(k) && can("review") ? ` <button data-use="${sel}" data-v="${esc(src[k])}">Use</button>` : ""}` : "—";
  return `<table><tr><th></th><th>Rules</th>${answered ? "<th>Local model</th><th></th>" : ""}</tr>
   ${rows.map(([k, label, sel]) => `<tr><td>${label}</td><td>${cell(rules, k, sel)}</td>${answered ? `<td>${cell(m, k, sel)}</td><td>${differ(k) ? `<span class="tag flag">they differ</span>` : m[k] ? "same" : ""}</td>` : ""}</tr>`).join("")}</table>
   ${m.website_type === "benign" ? `<p class="small muted">The model's "benign" is only a type suggestion. It does not change the risk level or the place in the queue.</p>` : ""}
   ${m.status === "failed" || m.status === "skipped" ? `<p class="small muted">Rules only: ${esc(m.reason)}.</p>` : ""}
   ${answered && scores ? `<p class="small muted">Measured right answers, ${rows.map(([k, label]) => `${label.toLowerCase()}: rules ${esc(scores["rules_" + k])}%, model ${esc(scores[k])}%`).join("; ")}. <b>${esc(scores.tested_on)}</b>, not real complaints.</p>` : ""}`;
}
const typeOptions = (types, rules, model, k) => {
  const differ = model && model.status === "answered" && model[k] && model[k] !== rules[k];
  return `${differ ? `<option value="" selected>Choose…</option>` : ""}${types.map((x) => `<option value="${esc(x.id)}" ${!differ && x.id === rules[k] ? "selected" : ""}>${esc(x.name)}</option>`).join("")}`;
};
const bindUse = () => document.querySelectorAll("[data-use]").forEach((b) => (b.onclick = () => ($("#" + b.dataset.use).value = b.dataset.v)));

// ------------------------------------------------------------------ website detail
let TAB = {}, SCROLL = 0;                    // saving a decision redraws the page; stay on the same tab and place
async function viewWebsite(v, id) {
  const d = await api("/api/websites/" + id);
  const w = d.website, r = d.risk || {}, p = d.payment || {}, c = d.classification || {}, s = (d.intel && d.intel.summary) || {};
  const cap = d.captures.find((x) => x.profile === "desktop") || {};
  const latestReview = d.reviews.find((x) => x.target_type === "website");
  const flagRev = {}; d.reviews.filter((x) => x.target_type === "flag").reverse().forEach((x) => (flagRev[x.target_id.split(":")[1]] = x));
  const wt = d.categories.website_types, ft = d.categories.fraud_types;
  v.innerHTML = `
  <div class="row"><h2 style="margin-bottom:0">${esc(w.url)}</h2>${badge(r.level, r.percent)}<span class="spacer"></span>
    <button id="recap" ${can("capture") ? "" : "disabled"}>Re-capture now</button></div>
  <p class="muted">Domain <a href="#/intel/${esc(w.domain)}">${esc(w.domain)}</a> · register status <b>${esc(c.register_status)}</b> · blacklist <b>${esc((c.blacklist || {}).status)}</b>
   · complaints ${d.complaints.map((x) => `<a href="#/complaint/${esc(x)}">${esc(x)}</a>`).join(", ")} ${d.campaigns.length ? "· campaign " + d.campaigns.map((x) => `<a href="#/campaign/${esc(x)}">${esc(x)}</a>`).join(", ") : ""}</p>
  <div class="tabs" id="tabs">${["Evidence", "Risk profile", "Payment", "Domain & infrastructure", "Intelligence", "Verify & notice", "History"].map((t, i) => `<button data-t="${i}" class="${i ? "" : "on"}">${t}</button>`).join("")}</div>
  <div id="panes">
   <section data-p="0">
    <div class="grid g2">
     <div class="card"><h3>Primary capture (${esc(cap.mode)})</h3>
      ${cap.mode === "demo_replica" ? `<div class="note small">Captured from an offline demo replica, not the live site.</div>` : ""}
      ${cap.has_shot && can("view_evidence") ? `<img class="shot" src="/api/evidence/${cap.id}/screenshot" alt="screenshot">` : `<p class="muted">${cap.failure_reason ? "No screenshot – " + esc(cap.failure_reason) : "No screenshot available."}</p>`}
     </div>
     <div class="card"><h3>Capture record</h3><div class="kv">
      <div>Requested URL</div><div class="mono">${esc(cap.requested_url)}</div><div>Final URL</div><div class="mono">${esc(cap.final_url)}</div>
      <div>HTTP status</div><div>${esc(cap.status_code ?? "—")} ${(cap.requested_url || "").startsWith("https") ? "(HTTPS)" : "(HTTP)"}</div>
      <div>Accessed (UTC)</div><div>${when(cap.ts)}</div><div>Outcome</div><div>${esc(cap.failure_reason || "Captured")}</div>
      <div>Page title</div><div>${esc(cap.title || "—")}</div>
      <div>Screenshot SHA-256</div><div class="mono">${esc(cap.screenshot_sha256 || "—")}</div><div>HTML SHA-256</div><div class="mono">${esc(cap.html_sha256 || "—")}</div>
      <div>Kit DNA</div><div class="mono">${esc((cap.kit || {}).simhash || "—")}</div>
      <div>Redirect chain</div><div>${(cap.redirect_chain || []).map((h) => `<div class="mono small">${esc(h.status)} ${esc(h.url)}${h.client_side ? " (client-side)" : ""}</div>`).join("") || "—"}</div>
      </div>
      ${cap.html_sha256 && can("view_evidence") ? `<p><a href="/api/evidence/${cap.id}/html" target="_blank" rel="noopener">View captured HTML (as text)</a></p>` : ""}
      <h3 style="margin-top:12px">Page elements</h3>${pageElements(cap.elements || {})}
     </div>
    </div>
    <div class="card" style="margin-top:14px"><h3>Planner decisions</h3><p class="muted small">Every URL gets the primary capture; follow-up checks are chosen from what was observed, within configured limits.</p>
     <table class="plan"><tr><th>Step</th><th>Decision</th><th>Reason</th><th>Result</th></tr>${(cap.planner_log || []).map((x) => `<tr><td>${esc(x.step)}</td><td class="${esc(x.decision)}">${esc(x.decision)}</td><td>${esc(x.reason)}</td><td class="small">${esc(x.result)}</td></tr>`).join("")}</table>
     ${d.captures.length > 1 ? `<details><summary>All captures (${d.captures.length})</summary><table><tr><th>#</th><th>Time</th><th>Profile</th><th>URL</th><th>Outcome</th><th>Screenshot</th></tr>${d.captures.map((x) => `<tr><td>${x.id}</td><td>${when(x.ts)}</td><td>${esc(x.profile)}</td><td class="mono small">${esc(x.final_url || x.requested_url)}</td><td>${esc(x.failure_reason || x.status_code || "")}</td><td>${x.has_shot && can("view_evidence") ? `<a href="/api/evidence/${x.id}/screenshot" target="_blank">open</a>` : "—"}</td></tr>`).join("")}</table></details>` : ""}
    </div>
   </section>
   <section data-p="1" class="hidden">${riskPane(r, flagRev)}</section>
   <section data-p="2" class="hidden">${paymentPane(p, flagRev)}</section>
   <section data-p="3" class="hidden">${intelPane(d.intel, s)}</section>
   <section data-p="4" class="hidden">${correlationPane(c, d.facts || {}, cap)}</section>
   <section data-p="5" class="hidden">
    <div class="grid g2">
     <div class="card"><h3>Suggested types (an officer decides)</h3>
      ${suggestions(c, c.model, d.model_scores, TYPE_ROWS)}<div class="kv">
      <div>Rules' confidence</div><div>${esc(c.confidence)}</div>
      <div>Rules' evidence</div><div>${esc((c.matched || []).join(", ") || "—")}</div>
      <div>Recommended action</div><div>${esc(r.action)}</div></div>
      ${(c.considered || []).length ? `<details><summary>What the rules' suggestion is based on</summary><table><tr><th>Input</th><th>Found</th><th>Effect</th></tr>${c.considered.map((x) => `<tr><td>${esc(x.input)}</td><td>${esc(x.finding)}</td><td>${esc(x.effect)}</td></tr>`).join("")}</table></details>` : ""}
      <h3 style="margin-top:12px">Officer decision</h3>
      ${latestReview ? `<div class="note info small">Latest: <b>${esc(latestReview.decision)}</b> by ${esc(latestReview.username)} at ${when(latestReview.ts)} – ${esc(latestReview.remarks)}</div>` : `<div class="note small">Pending human verification.</div>`}
      <div class="grid" style="margin-top:8px">
       <label>Decision <select id="dec"><option value="accept">Accept a suggestion</option><option value="modify">Choose another type</option><option value="reject">Reject the suggestions</option><option value="further">Requires further examination</option><option value="benign">Benign / false positive</option></select></label>
       <label>Website type <select id="wt">${typeOptions(wt, c, c.model, "website_type")}</select></label>
       <label>Fraud type <select id="ft">${typeOptions(ft, c, c.model, "fraud_type")}</select></label>
       <label>Action <select id="act">${["Monitor", "Verify", "Block", "Notice", "Other"].map((x) => `<option>${x}</option>`).join("")}</select></label>
       <label>Remarks <textarea id="rem" rows="2"></textarea></label>
       <label>Supporting evidence (reference/notes) <textarea id="evd" rows="2"></textarea></label>
       <button class="primary" id="save" ${can("review") ? "" : "disabled"}>Record decision</button>
      </div>
     </div>
     <div class="card"><h3>Draft Section 79(3)(b) notice</h3>
      <p class="muted small">Available only after an officer records a type. Only the confirmed type and confirmed red flags are used, never a suggestion. Drafts go to the specially authorised officer; the system never sends anything.</p>
      <p class="small">Confirmed red flags that will be listed: <b>${Object.entries(d.flag_decisions || {}).filter(([k, x]) => x === "confirm" && [...(r.flags || []), ...((p.score || {}).flags || [])].some((f) => f.id === k)).map(([k]) => esc([...(r.flags || []), ...((p.score || {}).flags || [])].find((f) => f.id === k).name)).join("; ") || "none yet"}</b>. Confirm them on the Risk profile and Payment tabs.</p>
      <button id="notice" ${can("review") ? "" : "disabled"}>Generate draft (DOCX + PDF)</button>
      <table style="margin-top:10px"><tr><th>#</th><th>Created</th><th>Status</th><th>Files</th></tr>
      ${d.notices.map((n) => `<tr><td>${n.id}</td><td>${when(n.ts)} by ${esc(n.created_by)}</td><td>${esc(n.status)}${n.decided_by ? `<br><span class="small muted">${esc(n.decided_by)} ${when(n.decided_at)}</span>` : ""}</td><td><a href="/api/notices/${n.id}/docx">DOCX</a> · <a href="/api/notices/${n.id}/pdf" target="_blank">PDF</a></td></tr>`).join("") || `<tr><td colspan=4 class="muted">No drafts.</td></tr>`}</table>
     </div>
    </div>
   </section>
   <section data-p="6" class="hidden"><div class="card"><h3>Infrastructure history (own observations)</h3>
    <table><tr><th>Time</th><th>IP</th><th>Nameservers</th><th>Registrar</th><th>Certificate</th></tr>${d.history.map((h) => `<tr><td>${when(h.ts)}</td><td>${esc(h.ip)}</td><td class="small">${esc((h.nameservers || []).join(", "))}</td><td>${esc(h.registrar)}</td><td class="mono small">${esc((h.tls_fingerprint || "").slice(0, 16))}</td></tr>`).join("")}</table>
    <h3 style="margin-top:14px">Alerts</h3>${d.alerts.map((a) => `<div class="flag-item"><b>${esc(a.kind)}</b> (${esc(a.severity)}) ${when(a.ts)}<br>${esc(a.detail)}</div>`).join("") || `<p class="muted">No change alerts.</p>`}</div></section>
  </div>`;
  document.querySelectorAll("#tabs button").forEach((b) => (b.onclick = () => {
    TAB = { site: id, tab: b.dataset.t };
    document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x === b));
    document.querySelectorAll("#panes section").forEach((sct) => sct.classList.toggle("hidden", sct.dataset.p !== b.dataset.t));
  }));
  if (TAB.site === id && TAB.tab !== "0") { const y = SCROLL; $(`#tabs button[data-t="${TAB.tab}"]`).click(); window.scrollTo(0, y); }
  $("#recap").onclick = async () => { try { const j = await api(`/api/websites/${id}/recapture`, { method: "POST" }); watchJob(j.job, "Re-capture", () => route()); } catch (e) { fail(e); } };
  bindUse();
  $("#save").onclick = async () => {
    try {
      await api(`/api/websites/${id}/review`, { method: "POST", body: { decision: $("#dec").value, website_type: $("#wt").value, fraud_type: $("#ft").value, action: $("#act").value, remarks: $("#rem").value, evidence: $("#evd").value } });
      toast("Decision recorded"); route();
    } catch (e) { fail(e); }
  };
  document.querySelectorAll("[data-pid]").forEach((b) => (b.onclick = async () => {
    try { await api("/api/ownership", { method: "POST", body: { type: "page", value: b.dataset.pid, role: b.dataset.r, website_id: Number(id) } }); toast("Saved"); route(); } catch (e) { fail(e); } }));
  $("#notice").onclick = async () => { try { const n = await api(`/api/websites/${id}/notice`, { method: "POST" }); toast(`Draft ${n.ref} created – awaiting authorised officer`); route(); } catch (e) { fail(e); } };
  document.querySelectorAll("[data-flag]").forEach((b) => (b.onclick = async () => {
    try { await api(`/api/websites/${id}/flags/${b.dataset.flag}`, { method: "POST", body: { decision: b.dataset.d, remarks: "" } }); toast("Flag " + b.dataset.d + "ed; score recomputed"); route(); } catch (e) { fail(e); }
  }));
}

function pageElements(e) {
  const c = e.contacts || {};
  const list = (k, label) => (c[k] && c[k].length ? `<div>${label}</div><div>${c[k].map((x) => `<span class="tag">${esc(x)}</span>`).join("")}</div>` : "");
  return `<div class="kv small">
    <div>Login / credential page</div><div>${e.login_page ? "Yes" : "No"}${e.has_password ? " (password field)" : ""}</div>
    <div>Registration form</div><div>${e.registration_form ? "Yes" : "No"}</div><div>Payment page</div><div>${e.payment_page ? "Yes" : "No"}</div>
    <div>Sensitive fields requested</div><div>${esc((e.sensitive_fields || []).join(", ") || "—")}</div>
    <div>Claims</div><div>${esc(Object.entries(e.claims || {}).filter(([, v]) => v).map(([k, v]) => `${k}: “${v}”`).join("; ") || "—")}</div>
    <div>Identity presented</div><div>${esc(e.gov_identity || e.bank_identity || "—")}</div>
    ${list("upi", "UPI IDs")}${list("phone", "Phones")}${list("whatsapp", "WhatsApp")}${list("telegram", "Telegram")}${list("email", "Emails")}${list("crypto_wallet", "Crypto wallets")}${list("bank_account", "Bank accounts")}
    <div>Forms</div><div>${(e.forms || []).map((f) => `<div class="small">${esc(f.method.toUpperCase())} → <span class="mono">${esc(f.action)}</span>: ${esc(f.fields.join(", "))}</div>`).join("") || "—"}</div>
    <div>Referenced domains</div><div>${esc((e.external_domains || []).join(", ") || "—")}</div></div>`;
}

function riskPane(r, flagRev) {
  if (!r || !r.groups) return `<div class="card muted">Not assessed yet.</div>`;
  const g = Object.entries(r.groups).map(([k, x]) => `<div><div class="row"><b>${esc(k)}</b><span class="spacer"></span>${x.percent === null ? "not assessed" : esc(x.percent) + "%"} · ${x.flags} flags</div><div class="bar"><i style="width:${x.percent || 0}%"></i></div></div>`).join("");
  return `<div class="grid g2"><div class="card"><h3>Website Risk Profile</h3><div class="kv">
    <div>Risk level</div><div>${badge(r.level, r.percent)}</div><div>Red flags</div><div>${r.red_flags}</div><div>Applicable criteria</div><div>${r.applicable_criteria}</div>
    <div>Weighted score</div><div>${esc(r.weighted_score)}</div><div>Red-flag percentage</div><div>${esc(r.percent)}%</div><div>Recommended action</div><div>${esc(r.action)}</div></div>
    <div class="grid" style="margin-top:12px">${g}</div>
    ${r.floors.length ? `<h3 style="margin-top:12px">Decisive-signal floors applied</h3>${r.floors.map((f) => `<div class="flag-item">${esc(f.id)}: ${esc(f.reason)} (min ${f.min_percent}%)</div>`).join("")}` : ""}</div>
   <div class="card"><h3>Red flags and reasons</h3>
    ${r.flags.map((f) => { return `<div class="flag-item"><div class="row"><b>${esc(f.id)} ${esc(f.name)}</b><span class="tag">${esc(f.group)} · w${f.weight}</span><span class="spacer"></span>
      ${flagButtons(f, flagRev)}</div><div>${esc(f.reason)}</div></div>`; }).join("") || `<p class="muted">No red flags fired.</p>`}
    ${r.dismissed.length ? `<h3>Dismissed by officer</h3>${r.dismissed.map((f) => `<div class="flag-item dismissed"><div class="row"><b>${esc(f.id)} ${esc(f.name)}</b><span class="spacer"></span>${can("review") ? `<button data-flag="${esc(f.id)}" data-d="confirm">Restore</button>` : ""}</div></div>`).join("")}` : ""}
    <details><summary>Could not be assessed (${r.not_assessed.length}) – excluded from the denominator, not counted as clean</summary>${r.not_assessed.map((f) => `<div class="flag-item na">${esc(f.id)} ${esc(f.name)} <span class="small muted">missing: ${esc((f.missing || []).join(", "))}</span></div>`).join("")}</details>
   </div></div>`;
}

function flagButtons(f, flagRev, restore) {
  const rv = flagRev[f.id];
  return `<span class="flag-act">${rv ? `<span class="small">${rv.decision === "confirm" ? "confirmed" : "dismissed"} by ${esc(rv.username)}</span>` : `<span class="small muted">not reviewed</span>`}
    ${can("review") ? (restore ? `<button data-flag="${esc(f.id)}" data-d="confirm">Restore</button>` : `<button data-flag="${esc(f.id)}" data-d="confirm">Confirm</button><button class="danger" data-flag="${esc(f.id)}" data-d="dismiss">Dismiss</button>`) : ""}</span>`;
}
function paymentPane(p, flagRev) {
  if (!p || !p.table) return `<div class="card muted">Not assessed.</div>`;
  const t = p.table, sc = p.score || {};
  const rows = ["Payment Mode", "Payment Gateway", "Gateway Domain", "Beneficiary Information", "Anonymous Payment Indicator", "Suspicious Payment Indicator", "Illegal/Unauthorised Gateway Indicator"];
  return `<div class="grid g2"><div class="card"><h3>Payment intelligence (passive)</h3><table>
    ${rows.map((k) => `<tr><th style="position:static">${esc(k)}</th><td>${esc(t[k] ?? "—")}</td></tr>`).join("")}
    <tr><th style="position:static">Number of payment red flags</th><td>${sc.count ?? 0} of ${sc.applicable ?? 0} applicable</td></tr>
    <tr><th style="position:static">Payment Risk Percentage</th><td>${badge(sc.level, sc.percent)}</td></tr>
    <tr><th style="position:static">Human verification</th><td><b>${esc(p.verification || "Pending")}</b> <span class="small muted">confirm or dismiss each flag</span></td></tr>
    <tr><th style="position:static">Payment identifiers</th><td>${(t["Payment identifiers"] || []).map((x) => `<div class="row"><span class="tag">${esc(x)}</span>${(p.notice_identifiers || {}).mode === "none" && (p.notice_identifiers.allowed || []).includes(x) ? "" : `<span class="small muted">${((p.notice_identifiers || {}).allowed || []).includes(x) ? "confirmed for notices" : "left out of notices until confirmed"}</span>${can("review") ? `<button data-pid="${esc(x)}" data-r="suspect">Suspect's</button><button data-pid="${esc(x)}" data-r="reference">Not theirs</button>` : ""}`}</div>`).join("") || "—"}</td></tr>
    <tr><th style="position:static">Decoded QR payees</th><td>${(t["QR payees"] || []).map((q) => `<div>${esc(q.upi)} – ${esc(q.name || "no payee name")}</div>`).join("") || "—"}</td></tr></table></div>
   <div class="card"><h3>Payment red flags (16-rule set)</h3>
    ${(sc.flags || []).map((f) => `<div class="flag-item"><div class="row"><b>${esc(f.id)} ${esc(f.name)}</b> <span class="tag">w${f.weight}</span><span class="spacer"></span>${flagButtons(f, flagRev)}</div><div>${esc(f.reason)}</div></div>`).join("") || `<p class="muted">None fired.</p>`}
    ${(sc.dismissed || []).length ? `<h3>Dismissed by officer</h3>${sc.dismissed.map((f) => `<div class="flag-item dismissed"><div class="row"><b>${esc(f.id)} ${esc(f.name)}</b><span class="spacer"></span>${flagButtons(f, flagRev, true)}</div></div>`).join("")}` : ""}
    <details><summary>Not assessed (${(sc.not_assessed || []).length})</summary>${(sc.not_assessed || []).map((f) => `<div class="flag-item na">${esc(f.id)} ${esc(f.name)}</div>`).join("")}</details></div></div>`;
}

function intelPane(intel, s) {
  if (!intel) return `<div class="card muted">No domain intelligence collected.</div>`;
  const kv = [["Source", intel._source === "fixture" ? "Simulated fixture data (offline demo)" : intel._source], ["Collected", when(intel._ts)], ["Registrar", s.registrar], ["Created", s.created], ["Domain age (days)", s.age_days],
    ["Expires", s.expires], ["Domain status", (s.status || []).join(", ")], ["Abuse contact", s.abuse_email], ["Legal/contact email", s.legal_email], ["Privacy protected", s.privacy_protected],
    ["Resolved IP", s.ip], ["IPv6", s.ipv6], ["Nameservers", (s.nameservers || []).join(", ")], ["MX", (s.mx || []).join(", ")], ["Hosting organisation", s.hosting_org], ["ASN", s.asn], ["Country", s.country],
    ["CDN / proxy", s.cdn], ["TLS issuer", s.tls_issuer], ["TLS valid from", s.tls_valid_from], ["TLS valid to", s.tls_valid_to], ["TLS fingerprint", s.tls_fingerprint]];
  return `<div class="card"><h3>Domain & infrastructure intelligence</h3>${intel._source === "fixture" ? `<div class="note small">Offline mode: values come from labelled fixture data, not live lookups.</div>` : ""}
   <div class="kv">${kv.map(([k, v]) => `<div>${esc(k)}</div><div class="${k.includes("fingerprint") ? "mono" : ""}">${esc(v ?? "Unavailable")}</div>`).join("")}</div></div>`;
}

function correlationPane(c, f, cap) {
  const look = c.lookalike || {}, nb = c.neighbours || {}, rep = c.repeats || {}, bl = c.blacklist || {};
  return `<div class="grid g2"><div class="card"><h3>Register & blacklist</h3><div class="kv">
    <div>Domain status</div><div><b>${esc(c.register_status)}</b></div><div>Blacklist status</div><div>${esc(bl.status)}</div>
    <div>Source</div><div>${esc(bl.source || "—")}</div><div>Listed</div><div>${esc(bl.listed_at || "—")}</div><div>Reason</div><div>${esc(bl.reason || "—")}</div><div>Source confidence</div><div>${esc(bl.confidence ?? "—")}</div>
    <div>Previous blocking / takedown</div><div>${esc(f["intel.prior_action"] || "none on record")}</div><div>Related blacklisted domains</div><div>${esc(f["intel.related_blacklisted"] || "—")}</div>
    <div>Complaints naming it</div><div>${esc(f["intel.prior_complaints"])}</div></div>
    <p class="muted small">A blacklist match is an intelligence indicator, not a final determination of fraud.</p></div>
   <div class="card"><h3>Look-alikes & related infrastructure</h3><div class="kv">
    <div>Protected brand imitated</div><div>${look.brand ? `${esc(look.brand.brand)} (${esc(look.brand.method)}; official ${esc(look.brand.official)})` : "—"}</div>
    <div>Known variants</div><div>${(look.known_variants || []).map((x) => `<div>${esc(x.domain)} – ${esc(x.method)} – <b>${esc(x.status)}</b></div>`).join("") || "—"}</div>
    <div>Same IP</div><div>${esc(((nb.all || {}).ip || []).join(", ") || "—")}${nb.common_infra_ignored ? " <span class='small muted'>(common infrastructure, ignored for risk)</span>" : ""}</div>
    <div>Same nameservers</div><div>${esc(((nb.all || {}).nameservers || []).join(", ") || "—")}</div>
    <div>Same certificate</div><div>${esc(((nb.all || {}).certificate || []).join(", ") || "—")}</div>
    <div>Same registrant</div><div>${esc(((nb.all || {}).registrant || []).join(", ") || "—")}</div>
    <div>Shared an IP earlier</div><div>${esc(((nb.all || {}).past_ip || []).join(", ") || "—")}</div>
    <div>Reached or referenced by the page</div><div>${esc(((cap.planner_log || []).find((x) => x.step === "related_domains") || {}).result || "—")}</div>
    <div>Suspicious neighbours</div><div>${esc((nb.bad || []).join(", ") || "—")}</div>
    <div>Repeated payment IDs</div><div>${(rep.repeated || []).map((x) => `<div><span class="tag">${esc(x.value)}</span> in ${x.count} other complaint(s)/site(s)</div>`).join("") || "—"}</div></div></div></div>`;
}

// ------------------------------------------------------------------ campaigns
const QUESTION_TEXT = {
  identifier: (q) => q.type.startsWith("kit_") ? `The websites in ${q.members.length} complaints have ${q.type === "kit_exact" ? "the same" : "nearly the same"} page layout, but the complaints tell different stories. Is it one operation's own page, or a ready-made page others use too? <span class="mono small muted">${esc(q.value)}</span>` : `Do the ${q.members.length} complaints sharing ${esc(q.type)} <span class="mono">${esc(q.value)}</span> belong to one operation?`,
  phrase: (q) => `Two groups both mention <b>${esc(q.value)}</b>, and no other complaint does. Are they the same operation?`,
  script: () => `Two groups tell a similar story but share no identifier. Are they the same operation?`,
};
function answerEffect(e) {
  const ids = (g) => `<b>${g.length}</b> (${g.slice(0, 4).map((x) => `<a href="#/complaint/${esc(x)}">${esc(x)}</a>`).join(", ")}${g.length > 4 ? ", …" : ""})`;
  const rows = [...e.merges.map((m) => `Merges ${m.map(ids).join(" + ")}`), ...e.splits.map((m) => `Splits into ${m.map(ids).join(" | ")}`)];
  if (!rows.length) rows.push("Campaigns stay as they are.");
  if (e.held_links_cleared > 0) rows.push(`Clears ${e.held_links_cleared} held link(s).`);
  return rows.map((r) => `<div>${r}</div>`).join("");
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
  if (!qs.length) return `<p class="muted">No open questions.</p>`;
  return `<p class="small muted">Ordered by how much an answer is expected to change the campaigns. The order is a guide; you decide.</p>${qs.slice(0, 8).map((q, i) => `
    <div class="card" style="margin-top:10px"><div><b>${i + 1}.</b> ${QUESTION_TEXT[q.kind](q)}</div>
    <div class="grid ${answerButtons(q).length === 3 ? "g3" : "g2"}" style="margin-top:8px">${answerButtons(q).map(([a, label, help]) => `<div class="small">
      <button ${label.includes("exclude") ? `class="danger"` : ""} data-q="${esc(q.id)}" data-answer="${a}" ${can("review") ? "" : "disabled"}>${label}</button><div class="muted" style="margin-top:6px">${help}</div><div style="margin-top:6px">${answerEffect(q.answers[a])}</div></div>`).join("")}</div></div>`).join("")}
    ${qs.length > 8 ? `<p class="small muted">${qs.length - 8} more after these.</p>` : ""}`;
}
function bindQuestions() {
  document.querySelectorAll("button[data-q]").forEach((b) => (b.onclick = async () => {
    const remarks = await askRemarks(`Answer: ${b.textContent}`); if (remarks === null) return;
    try { const r = await api(`/api/questions/${encodeURIComponent(b.dataset.q)}/answer`, { method: "POST", body: { answer: b.dataset.answer, remarks } }); toast(`Recomputed: ${r.stats.campaigns} campaigns, ${r.stats.questions} questions left`); route(); } catch (e) { fail(e); }
  }));
}

async function viewCampaigns(v) {
  const [d, qd] = await Promise.all([api("/api/campaigns"), api("/api/questions")]);
  const cs = d.campaigns || [];
  v.innerHTML = `<div class="row"><h2>Suspected campaigns</h2><span class="spacer"></span><span class="muted small">computed ${when(d.computed_at)} in ${esc(d.seconds)}s</span>
    <button id="rc" ${can("review") ? "" : "disabled"}>Recompute</button></div>
  <div class="note info small">Each link explains itself. One strong identifier = <span class="tag suspected">suspected</span>; two independent kinds of evidence = <span class="tag strong">strong</span>.
   Identifiers that join clearly different narratives are <span class="tag flag">⚑ flagged</span> for review; links resting only on them are <span class="tag held">held</span> unless corroborated. Payment IDs are never held. Links resting only on similar wording are held too.</div>
  <div class="card" style="margin-top:14px"><h3>Questions for you (${qd.questions.length})</h3>${questionList(qd.questions)}</div>
  <div class="grid g3" style="margin-top:12px">${cs.map((c) => `<div class="card"><div class="row"><a href="#/campaign/${esc(c.id)}"><b>${esc(c.id)}</b></a><span class="spacer"></span><b>${c.size}</b> complaints</div>
    <div class="small muted">${c.links} links · ${c.strong_links} strong (${Math.round(c.confidence * 100)}%) · kinds: ${esc(c.evidence_kinds.join(", "))}</div>
    <div class="chips" style="margin:6px 0">${Object.entries(c.categories).map(([k, n]) => `<span class="tag">${esc(k)} ×${n}</span>`).join("")}</div>
    <div class="small">${c.key_identifiers.slice(0, 4).map((k) => `<div>${esc(k.type)}: <span class="mono">${esc(k.value.length > 40 ? k.value.slice(0, 40) + "…" : k.value)}</span></div>`).join("")}</div>
    ${Object.keys(c.rotation).length ? `<div class="small" style="margin-top:6px"><b>Rotation:</b> ${esc(Object.entries(c.rotation).map(([t, vs]) => `${vs.length} ${t}s`).join(", "))}</div>` : ""}
    ${c.pending_bridges.length ? `<div class="small" style="margin-top:6px"><span class="tag held">${c.pending_bridges.length} pending bridges</span></div>` : ""}</div>`).join("") || `<p class="muted">No campaigns yet.</p>`}</div>
  <div class="card" style="margin-top:14px"><h3>Flagged shared / decoy identifiers (${(d.flagged_identifiers || []).length})</h3>${flaggedTable(d.flagged_identifiers || [])}</div>`;
  $("#rc").onclick = async () => { try { await api("/api/campaigns/recompute", { method: "POST" }); route(); } catch (e) { fail(e); } };
  bindIdentifierButtons();
  bindQuestions();
}

function flaggedTable(fl) {
  if (!fl.length) return `<p class="muted">None.</p>`;
  return `<table><tr><th>Identifier</th><th>Complaints</th><th>Narrative groups</th><th>Effect</th><th>Officer status</th><th></th></tr>${fl.map((f) => {
    const key = `${f.type}:${f.value}`;
    return `<tr><td><b>${esc(f.type.startsWith("kit_") ? EVIDENCE[f.type] : f.type)}</b> <span class="mono">${esc(f.value)}</span></td><td>${f.complaints}</td>
    <td class="small">${f.groups.map((g) => `${g.size}× ${esc(Object.keys(g.categories).join("/"))}`).join(" | ")}</td>
    <td class="small">${f.officer_status === "decoy" ? "ignored everywhere (officer)" : f.officer_status === "shared" ? "never links alone; still supports other evidence (officer)" : f.officer_status === "genuine" ? "released by officer (links count normally)" : f.holds_links ? "uncorroborated links held" : "information only (payment IDs stay strong)"}</td><td>${esc(f.officer_status)}</td>
    <td>${can("review") ? `<button data-key="${esc(key)}" data-a="genuine" title="Links through it count normally.">Genuine – release</button> ${!f.payment ? `<button data-key="${esc(key)}" data-a="shared" title="${SHARED_HELP}">Shared – don't link on this alone</button> ` : ""}<button class="danger" data-key="${esc(key)}" data-a="decoy" title="${EXCLUDE_HELP}">Decoy – exclude everywhere</button> <button data-key="${esc(key)}" data-a="clear">Reset</button>` : ""}</td></tr>`;
  }).join("")}</table>`;
}
function bindIdentifierButtons() {
  document.querySelectorAll("button[data-key]").forEach((b) => (b.onclick = async () => {
    const remarks = await askRemarks(`Mark ${b.dataset.key} as ${b.dataset.a}`); if (remarks === null) return;
    try { const r = await api("/api/identifiers/override", { method: "POST", body: { key: b.dataset.key, action: b.dataset.a, remarks } }); toast(`Recomputed: ${r.stats.campaigns} campaigns, ${r.stats.held} held`); route(); } catch (e) { fail(e); }
  }));
}

async function viewCampaign(v, id) {
  const d = await api("/api/campaigns/" + encodeURIComponent(id));
  const c = d.campaign;
  v.innerHTML = `<div class="row"><h2>${esc(c.id)}</h2><span class="muted">${c.size} complaints · ${c.links} links (${c.strong_links} strong, ${Math.round(c.confidence * 100)}%)</span></div>
  <div class="grid g2"><div class="card"><h3>Link graph</h3><div class="legend small"><span>━ strong</span><span style="color:#0b6e99">━ suspected</span><span style="color:#c2185b">┅ held (pending review)</span><span>○ outside campaign</span></div>
    <svg id="g" class="graph"></svg><p class="small muted">Click a link to see its evidence. Drag nodes to rearrange.</p></div>
   <div class="card"><h3 id="lh">Select a link</h3><div id="ld" class="small muted">Every link lists the evidence behind it, its weight and tier. Removing a link recalculates the campaign.</div></div></div>
  <div class="grid g2" style="margin-top:14px"><div class="card"><h3>Operation fingerprint</h3><div class="kv">
    <div>Key identifiers</div><div>${c.key_identifiers.map((k) => `<div>${esc(k.type)}: <span class="mono">${esc(k.value)}</span> (${k.links} links)</div>`).join("")}</div>
    <div>Rotated identifiers</div><div>${Object.entries(c.rotation).map(([t, vs]) => `<div><b>${esc(t)}</b>: ${vs.map((x) => `<span class="tag">${esc(x)}</span>`).join("")}</div>`).join("") || "—"}</div>
    <div>Websites</div><div>${d.websites.map((w) => `<div><a href="#/website/${w.id}">${esc(w.url)}</a></div>`).join("") || "—"}</div></div></div>
   <div class="card"><h3>Flagged identifiers touching this campaign</h3>${flaggedTable(d.flagged)}</div></div>
  <div class="card" style="margin-top:14px"><h3>Members</h3><table><tr><th>Complaint</th><th>Fraud type</th><th>District</th><th>Excerpt</th></tr>
    ${d.nodes.map((n) => `<tr><td><a href="#/complaint/${esc(n.id)}">${esc(n.id)}</a>${n.member ? "" : " <span class='tag'>outside</span>"}</td><td>${esc(n.fraud_type)}</td><td>${esc(n.district)}</td><td class="small">${esc(n.excerpt)}</td></tr>`).join("")}</table></div>`;
  drawGraph($("#g"), d.nodes, d.links, (l) => showLink(l));
  const first = d.links.filter((l) => l.status === "active").sort((a, b) => b.score - a.score)[0];
  if (first) showLink(first);                                       // start with the best-supported link instead of an empty panel
  bindIdentifierButtons();
}

function showLink(l) {
  $("#lh").innerHTML = `${esc(l.a)} ↔ ${esc(l.b)} ${tier(l.tier)} ${l.status !== "active" ? tier(l.status) : ""}`;
  $("#ld").innerHTML = `<p><b>Score ${esc(l.score)}</b> · narrative similarity ${esc(l.narrative_similarity)} · kinds: ${esc(l.kinds.join(", "))}<br>The weights are combined into the score. Strong and suspected links both join complaints into a campaign; an officer can remove any link.</p>
   ${l.hold_reason ? `<div class="note small">${esc(l.hold_reason)}</div>` : ""}
   <table><tr><th>Evidence</th><th>Kind</th><th>Value</th><th>Weight</th></tr>${[...l.evidence].sort((x, y) => y.weight - x.weight).map((e) => `<tr><td>${esc(EVIDENCE[e.type] || e.type)}${e.flagged ? ` <span class="tag flag">⚑</span>` : ""}</td><td>${esc(e.kind)}</td><td class="mono small">${esc(e.value)}${e.note ? `<br><span class="muted">${esc(e.note)}</span>` : ""}</td><td>${esc(e.weight)}</td></tr>`).join("")}</table>
   ${can("review") ? `<div class="row" style="margin-top:10px"><button class="danger" id="lr">Remove link</button><button id="lc">Confirm link</button><button id="lx">Clear override</button></div>` : ""}`;
  const act = async (action) => {
    const remarks = await askRemarks(`${action[0].toUpperCase() + action.slice(1)} link ${l.a} ↔ ${l.b}`); if (remarks === null) return;
    try { const r = await api("/api/links/override", { method: "POST", body: { a: l.a, b: l.b, action, remarks } }); toast(`Recomputed: ${r.stats.campaigns} campaigns`); location.hash = "#/campaigns"; } catch (e) { fail(e); }
  };
  if ($("#lr")) { $("#lr").onclick = () => act("remove"); $("#lc").onclick = () => act("confirm"); $("#lx").onclick = () => act("clear"); }
}

function drawGraph(svg, nodes, links, onLink) {
  const W = svg.clientWidth || 700, H = svg.clientHeight || 560, NS = "http://www.w3.org/2000/svg";
  const cats = [...new Set(nodes.map((n) => n.fraud_type))];
  const palette = ["#0b6e99", "#d9480f", "#2e7d32", "#6a1b9a", "#b7791f", "#00838f", "#ad1457", "#455a64"];
  const P = {}; nodes.forEach((n, i) => (P[n.id] = { x: W / 2 + Math.cos(i * 2.4) * (60 + i * 6), y: H / 2 + Math.sin(i * 2.4) * (60 + i * 6), vx: 0, vy: 0, n }));
  const E = links.filter((l) => P[l.a] && P[l.b]);
  for (let it = 0; it < 300; it++) {
    const ks = Object.values(P);
    for (let i = 0; i < ks.length; i++) for (let j = i + 1; j < ks.length; j++) {
      const a = ks[i], b = ks[j]; let dx = a.x - b.x, dy = a.y - b.y; const d2 = dx * dx + dy * dy + 0.01, f = 1800 / d2;
      a.vx += dx * f / 10; a.vy += dy * f / 10; b.vx -= dx * f / 10; b.vy -= dy * f / 10;
    }
    E.forEach((l) => { const a = P[l.a], b = P[l.b]; const dx = b.x - a.x, dy = b.y - a.y; const k = l.status === "held" ? 0.002 : 0.012 * (0.5 + l.score);
      a.vx += dx * k; a.vy += dy * k; b.vx -= dx * k; b.vy -= dy * k; });
    ks.forEach((p) => { p.vx += (W / 2 - p.x) * 0.004; p.vy += (H / 2 - p.y) * 0.004; p.x += p.vx * 0.5; p.y += p.vy * 0.5; p.vx *= 0.6; p.vy *= 0.6;
      p.x = Math.max(20, Math.min(W - 20, p.x)); p.y = Math.max(20, Math.min(H - 20, p.y)); });
  }
  svg.innerHTML = "";
  const lines = E.map((l) => {
    const ln = document.createElementNS(NS, "line");
    ln.setAttribute("stroke", l.status === "held" ? "#c2185b" : l.status === "removed" ? "#aaa" : l.tier === "strong" ? "#13294b" : "#0b6e99");
    ln.setAttribute("stroke-width", l.tier === "strong" ? 3 : 1.6); if (l.status !== "active") ln.setAttribute("stroke-dasharray", "5 4");
    ln.style.cursor = "pointer"; ln.addEventListener("click", () => onLink(l));
    const t = document.createElementNS(NS, "title"); t.textContent = l.explanation; ln.appendChild(t);
    svg.appendChild(ln); return { ln, l };
  });
  const circles = Object.values(P).map((p) => {
    const g = document.createElementNS(NS, "g"), c = document.createElementNS(NS, "circle"), t = document.createElementNS(NS, "text"), tt = document.createElementNS(NS, "title");
    c.setAttribute("r", p.n.member ? 9 : 7); c.setAttribute("fill", p.n.member ? palette[cats.indexOf(p.n.fraud_type) % palette.length] : "#fff");
    c.setAttribute("stroke", "#13294b"); c.setAttribute("stroke-width", p.n.member ? 1 : 2);
    t.textContent = p.n.id.slice(-5); t.setAttribute("font-size", "10"); t.setAttribute("dx", "11"); t.setAttribute("dy", "4");
    tt.textContent = `${p.n.id} – ${p.n.fraud_type}\n${p.n.excerpt}`; g.append(c, t, tt); g.style.cursor = "grab"; svg.appendChild(g);
    g.addEventListener("dblclick", () => (location.hash = "#/complaint/" + p.n.id));
    g.addEventListener("pointerdown", (e) => { g.setPointerCapture(e.pointerId); const mv = (ev) => { const r = svg.getBoundingClientRect(); p.x = ev.clientX - r.left; p.y = ev.clientY - r.top; place(); };
      g.addEventListener("pointermove", mv); g.addEventListener("pointerup", () => g.removeEventListener("pointermove", mv), { once: true }); });
    return { g, p };
  });
  const place = () => { lines.forEach(({ ln, l }) => { ln.setAttribute("x1", P[l.a].x); ln.setAttribute("y1", P[l.a].y); ln.setAttribute("x2", P[l.b].x); ln.setAttribute("y2", P[l.b].y); });
    circles.forEach(({ g, p }) => g.setAttribute("transform", `translate(${p.x},${p.y})`)); };
  place();
}

// ------------------------------------------------------------------ complaints
async function viewComplaints(v) {
  const rows = await api("/api/complaints");
  v.innerHTML = `<div class="row"><h2>Complaints</h2><span class="spacer"></span><input id="q" placeholder="Filter" style="width:260px"></div>
  <table id="t"><thead><tr><th>Complaint</th><th>Date</th><th>District</th><th>Reported category</th><th>Fraud type (NLP)</th><th>Indicators</th><th>Campaign</th><th>Excerpt</th></tr></thead><tbody></tbody></table>`;
  const draw = () => { const q = $("#q").value.toLowerCase();
    $("#t tbody").innerHTML = rows.filter((r) => !q || JSON.stringify(r).toLowerCase().includes(q)).map((r) => `<tr class="click" data-id="${esc(r.complaint_id)}"><td>${esc(r.complaint_id)}</td><td>${esc(r.reported_at)}</td><td>${esc(r.district)}</td><td>${esc(r.category_reported)}</td><td>${esc(r.fraud_type_name)}</td><td>${r.indicators}</td><td>${r.campaign ? esc(r.campaign) : "—"}</td><td class="small">${esc(r.excerpt)}</td></tr>`).join("");
    document.querySelectorAll("#t tr.click").forEach((tr) => (tr.onclick = () => (location.hash = "#/complaint/" + tr.dataset.id))); };
  $("#q").oninput = draw; draw();
}

function highlight(text, inds) {
  const spans = inds.filter((i) => i.source === "narrative" && i.end > i.start).sort((a, b) => a.start - b.start || b.end - a.end);
  let out = "", pos = 0;
  for (const i of spans) { if (i.start < pos) continue; out += esc(text.slice(pos, i.start)) + `<mark class="t-${esc(i.type)} r-${esc(i.role)}" title="${esc(i.type)} · ${esc(i.role)} · ${esc(i.normalized)}">${esc(text.slice(i.start, i.end))}</mark>`; pos = i.end; }
  return out + esc(text.slice(pos));
}

async function viewComplaint(v, id) {
  const c = await api("/api/complaints/" + encodeURIComponent(id));
  v.innerHTML = `<div class="row"><h2>${esc(c.complaint_id)}</h2><span class="tag">${esc(c.fraud_type_name)}${c.types.confirmed ? " (confirmed)" : ""}</span>${c.campaign ? `<a href="#/campaign/${esc(c.campaign)}" class="tag strong">${esc(c.campaign)}</a>` : ""}</div>
  <div class="grid g2"><div class="card"><h3>Crime Additional Information</h3><div class="narr">${highlight(c.narrative || "", c.indicators)}</div>
   <p class="small muted"><mark class="t-upi">payment</mark> <mark class="t-url">web</mark> <mark class="t-phone">contact</mark> <mark class="r-complainant">complainant's own (never used for linking)</mark></p>
   <div class="kv small"><div>Reported</div><div>${esc(c.reported_at)} · ${esc(c.district)} · ${esc(c.category_reported)}</div>
   <div>Suspect fields</div><div>${esc(Object.entries(c.suspect || {}).map(([k, x]) => `${k}: ${x}`).join("; ") || "—")}</div>
   <div>Complainant</div><div>${esc(Object.entries(c.complainant || {}).map(([k, x]) => `${k}: ${x}`).join("; ") || "—")} ${can("view_complainant_pii") ? "" : "<span class='muted'>(masked for your role)</span>"}</div>
   <div>Websites and profiles</div><div>${c.websites.map((w) => `<div><a href="#/website/${w.id}">${esc(w.url)}</a></div>`).join("") || "—"}</div>
   ${c.llm ? `<div>Local LLM</div><div>${esc(c.llm.accepted_new)} new values accepted; ${esc((c.llm.rejected || []).length)} rejected as not present in source</div>` : ""}</div></div>
   <div class="card"><h3>Extracted indicators</h3><table><tr><th>Type</th><th>Value</th><th>Role</th><th>Also in</th><th>Source</th><th>Method</th><th></th></tr>
   ${c.indicators.map((i) => `<tr style="${i.verified ? "" : "opacity:.5;text-decoration:line-through"}"><td>${esc(i.type)}</td><td class="mono">${esc(i.normalized)}${i.note ? `<br><span class="small muted">${esc(i.note)}</span>` : ""}</td><td>${esc(i.role)}</td><td class="small">${(i.also_in || []).length ? `<span title="${esc(i.also_in.slice(0, 20).join(", "))}"><b>${i.also_in.length}</b> other complaint(s)</span>` : "—"}</td><td class="small">${esc(i.source)}</td><td class="small">${esc(i.method)}</td>
   <td>${can("review") ? `<select data-ind="${i.id}"><option value="">review…</option><option value="ok">correct</option><option value="bad">wrong extraction</option><option value="complainant">is complainant's</option><option value="suspect">is suspect's</option></select>` : ""}</td></tr>`).join("")}</table></div></div>
  ${c.types.rules ? `<div class="card" style="margin-top:14px"><h3>Suggested fraud type (an officer decides)</h3>
   ${suggestions(c.types.rules, c.types.model, c.model_scores, [TYPE_ROWS[1]])}
   ${c.types.confirmed ? `<div class="note info small">Confirmed: <b>${esc(c.types.confirmed.fraud_type_name)}</b> by ${esc(c.types.confirmed.username)} at ${when(c.types.confirmed.ts)}</div>` : `<div class="note small">Pending human verification.</div>`}
   ${can("review") ? `<p><select id="ft">${typeOptions(c.fraud_types, c.types.rules, c.types.model, "fraud_type")}</select> <button class="primary" id="confirmType">Confirm fraud type</button></p>` : ""}</div>` : ""}
  <div class="card" style="margin-top:14px"><h3>Links to other complaints</h3><table><tr><th>Other complaint</th><th>Tier</th><th>Status</th><th>Explanation</th></tr>
  ${c.links.map((l) => { const o = l.a === c.complaint_id ? l.b : l.a; return `<tr><td><a href="#/complaint/${esc(o)}">${esc(o)}</a></td><td>${tier(l.tier)}</td><td>${tier(l.status)}</td><td class="small">${esc(l.explanation)}${l.hold_reason ? `<br><i>${esc(l.hold_reason)}</i>` : ""}</td></tr>`; }).join("") || `<tr><td colspan=4 class="muted">No links.</td></tr>`}</table></div>`;
  bindUse();
  if ($("#confirmType")) $("#confirmType").onclick = async () => {
    if (!$("#ft").value) return toast("Choose a fraud type first");
    try { await api(`/api/complaints/${encodeURIComponent(id)}/type`, { method: "POST", body: { fraud_type: $("#ft").value } }); toast("Fraud type confirmed"); route(); } catch (e) { fail(e); }
  };
  document.querySelectorAll("select[data-ind]").forEach((s) => (s.onchange = async () => {
    const m = { ok: { verified: true }, bad: { verified: false }, complainant: { verified: true, role: "complainant" }, suspect: { verified: true, role: "suspect" } }[s.value];
    if (!m) return; try { await api("/api/indicators/" + s.dataset.ind, { method: "POST", body: m }); toast("Saved. Recompute campaigns to apply to linking."); route(); } catch (e) { fail(e); }
  }));
}

// ------------------------------------------------------------------ whose detail is it
async function viewOwnership(v) {
  const q = await api("/api/ownership");
  const owner = (p) => (p.length > 1 ? "unclear" : p[0] === "complainant" ? "victim's" : "suspect's");
  v.innerHTML = `<h2>Confirm whose detail it is</h2>
  <p class="small muted">${q.mode === "none" ? "Confirmation is optional now: suggested owners are used for linking until an officer decides otherwise (ownership.confirmation in settings)." : "A detail links complaints or appears in a notice only after an officer confirms it is the suspect's."} Details named in several complaints come first, because only those can link.</p>
  <p class="small"><b>${q.shared}</b> shared detail(s) waiting · ${q.single} named in one complaint only${q.shared ? "" : ` · Next: <a href="#/campaigns">see which complaints are linked and why</a>`}</p>
  <table><tr><th>Detail</th><th>Suggested owner</th><th>Complaints</th><th>What the complaints say</th><th></th></tr>
  ${q.items.map((x, n) => `<tr><td>${esc(x.type)}<br><span class="mono">${esc(x.value)}</span></td><td>${owner(x.proposed)}</td><td>${x.complaints.length}</td>
   <td class="small">${x.complaints.slice(0, 3).map((c) => `<div><a href="#/complaint/${esc(c.id)}">${esc(c.id)}</a> …${esc(c.context)}…</div>`).join("")}${x.complaints.length > 3 ? `<details><summary>${x.complaints.length - 3} more</summary>${x.complaints.slice(3).map((c) => `<div><a href="#/complaint/${esc(c.id)}">${esc(c.id)}</a> …${esc(c.context)}…</div>`).join("")}</details>` : ""}</td>
   <td>${can("review") ? `<span class="flag-act"><button data-own="${n}" data-r="suspect">Suspect's</button><button data-own="${n}" data-r="complainant">Victim's</button><button data-own="${n}" data-r="reference" title="For example a real helpline or a well-known business">Neither</button></span>` : ""}</td></tr>`).join("") || `<tr><td colspan="5" class="muted">Nothing is waiting.</td></tr>`}</table>`;
  document.querySelectorAll("[data-own]").forEach((b) => (b.onclick = async () => {
    const x = q.items[b.dataset.own];
    try { const r = await api("/api/ownership", { method: "POST", body: { type: x.type, value: x.value, role: b.dataset.r, complaint_ids: x.complaints.map((c) => c.id) } }); toast(`Saved for ${r.complaints} complaint(s); ${r.campaigns} campaigns now`); route(); } catch (e) { fail(e); }
  }));
}

// ------------------------------------------------------------------ intelligence
async function viewIntel(v, domain) {
  const [d, clusters] = await Promise.all([api("/api/register"), api("/api/infrastructure")]);
  v.innerHTML = `<h2>Intelligence register</h2>
  <div class="grid g3"><div class="card"><h3>Domain lookup</h3><div class="row"><input id="dom" placeholder="example.com" value="${esc(domain || "")}"><button id="look">Look up</button></div><div id="lookOut" class="small" style="margin-top:8px"></div></div>
   <div class="card"><h3>Add / update register entry</h3><div class="grid"><input id="rv" placeholder="domain or identifier"><select id="rk"><option>domain</option><option>upi</option><option>phone</option><option>telegram</option><option>instagram</option><option>facebook</option><option>bank_account</option><option>email</option></select>
    <select id="rs">${d.statuses.map((x) => `<option>${esc(x)}</option>`).join("")}</select><input id="ra" placeholder="action detail (if actioned)"><input id="rn" placeholder="notes"><button id="radd" ${can("review") ? "" : "disabled"}>Save</button></div></div>
   <div class="card"><h3>Import authorised blacklist</h3><p class="small muted">Plain text or CSV, one domain/URL per line. Source, date and confidence are recorded per entry.</p>
    <div class="grid"><input type="file" id="bf"><input id="bn" placeholder="Source name (e.g. internal blocklist)"><input id="bc" type="number" step="0.05" min="0" max="1" value="0.8">
    <select id="bs"><option>Confirmed Blacklisted</option><option>Reported</option><option>Suspected</option></select><input id="br" placeholder="reason"><button id="bimp" ${can("review") ? "" : "disabled"}>Import</button>
    <button id="feeds" ${can("review") ? "" : "disabled"}>Refresh public feeds (live mode only)</button></div></div></div>
  <div class="card" style="margin-top:14px"><h3>Infrastructure clusters (${clusters.length})</h3><p class="small muted">Domains joined by the same IP address, name servers, certificate or registrant. Common hosting is ignored.</p>
   ${clusters.length ? `<table><tr><th>Domains</th><th>What they share</th></tr>${clusters.map((k) => `<tr><td>${k.domains.map((x) => `<a class="mono" href="#/intel/${esc(x)}">${esc(x)}</a>`).join("<br>")}</td><td class="small">${k.shared.map((x) => `<div><b>${esc(x.kind)}</b> <span class="mono">${esc(x.value)}</span>: ${esc(x.domains.join(", "))}</div>`).join("")}</td></tr>`).join("")}</table>` : `<p class="muted">None found.</p>`}</div>
  <div class="grid g2" style="margin-top:14px"><div class="card"><h3>Register (${d.register.length})</h3><table><tr><th>Value</th><th>Kind</th><th>Status</th><th>Source</th><th>Last seen</th></tr>
   ${d.register.map((r) => `<tr><td class="mono">${esc(r.value)}</td><td>${esc(r.kind)}</td><td>${esc(r.status)}${r.action_detail ? `<br><span class="small muted">${esc(r.action_detail)}</span>` : ""}</td><td class="small">${esc(r.source)}</td><td class="small">${when(r.last_seen)}</td></tr>`).join("")}</table></div>
   <div class="card"><h3>Blacklist entries (${d.blacklist.length})</h3><table><tr><th>Domain</th><th>Status</th><th>Source</th><th>Listed</th><th>Conf.</th><th>Reason</th></tr>
   ${d.blacklist.slice(0, 300).map((r) => `<tr><td class="mono">${esc(r.value)}</td><td>${esc(r.status)}</td><td class="small">${esc(r.source)}</td><td class="small">${when(r.listed_at)}</td><td>${esc(r.confidence)}</td><td class="small">${esc(r.reason)}</td></tr>`).join("")}</table>
   <h3 style="margin-top:12px">Feeds</h3>${d.feeds.map((f) => `<div class="small">${esc(f.name)} – ${esc(f.count)} entries, ${when(f.last_refresh)}</div>`).join("") || `<p class="muted small">None loaded.</p>`}</div></div>`;
  const look = async () => {
    const x = $("#dom").value.trim(); if (!x) return;
    try { const r = await api("/api/domain/" + x.split("/").map(encodeURIComponent).join("/")); const st = r.status, lk = r.lookalikes, s = (r.intel || {}).summary || {};
      $("#lookOut").innerHTML = `<div class="kv"><div>Status</div><div><b>${esc(st.status)}</b></div><div>Blacklist</div><div>${esc(st.blacklist.status)} ${esc(st.blacklist.source || "")}</div><div>Complaints</div><div>${esc(st.complaints.join(", ") || "none")}</div>
      <div>Brand look-alike</div><div>${lk.brand ? esc(lk.brand.brand + " – " + lk.brand.method) : "—"}</div><div>Known variants</div><div>${esc(lk.known_variants.map((x) => x.domain + " (" + x.method + ", " + x.status + ")").join("; ") || "—")}</div>
      <div>Registrar / age</div><div>${esc(s.registrar || "?")} / ${esc(s.age_days ?? "?")} days</div><div>IP / ASN</div><div>${esc(s.ip || "?")} / ${esc(s.asn || "?")}</div><div>Intel source</div><div>${esc(r.intel._source)}</div></div>`; } catch (e) { fail(e); } };
  $("#look").onclick = look; if (domain) look();
  $("#radd").onclick = async () => { try { await api("/api/register", { method: "POST", body: { value: $("#rv").value, kind: $("#rk").value, status: $("#rs").value, action_detail: $("#ra").value, notes: $("#rn").value } }); toast("Saved"); route(); } catch (e) { fail(e); } };
  $("#bimp").onclick = async () => { const f = $("#bf").files[0]; if (!f || !$("#bn").value) return toast("Choose a file and a source name");
    const fd = new FormData(); fd.append("file", f); fd.append("name", $("#bn").value); fd.append("confidence", $("#bc").value); fd.append("status", $("#bs").value); fd.append("reason", $("#br").value || "authorised list");
    try { const r = await api("/api/blacklist/import", { method: "POST", body: fd }); toast(`Imported ${r.imported}`); route(); } catch (e) { fail(e); } };
  $("#feeds").onclick = async () => { try { toast(JSON.stringify(await api("/api/feeds/refresh", { method: "POST" })), 8000); } catch (e) { fail(e); } };
}

// ------------------------------------------------------------------ monitoring
async function viewMonitor(v) {
  const [al, st] = await Promise.all([api("/api/alerts"), api("/api/monitor/status")]);
  v.innerHTML = `<div class="row"><h2>Monitoring & alerts</h2><span class="spacer"></span>${st.demo ? `<button id="chg" ${can("capture") ? "" : "disabled"}>Demo: ${st.demo_changed ? "restore the replica site" : "change a replica site"}</button>` : ""}<button class="primary" id="run" ${can("capture") ? "" : "disabled"}>Re-check all monitored sites now</button></div>
  <p class="muted">Each check re-captures the site and re-collects domain intelligence, then compares IP, DNS, hosting, registrar, certificate, content, payment gateway, payment identifiers, related domains, blacklist status and availability.</p>
  <p class="small">${st.monitored} pages monitored · ${st.interval_minutes ? `automatic check every ${st.interval_minutes} minutes` : "automatic checks are off (monitoring.interval_minutes in settings, applied at start)"} · last check ${st.last ? `${when(st.last.ts)}, ${st.last.alerts} change(s)` : "never"}</p>
  <table><tr><th>Time</th><th>Website</th><th>Change</th><th>Severity</th><th>Detail</th><th></th></tr>${al.map((a) => `<tr style="${a.acknowledged ? "opacity:.55" : ""}"><td>${when(a.ts)}</td><td><a href="#/website/${a.website_id}">${esc(a.url)}</a></td><td>${esc(a.kind)}</td><td>${esc(a.severity)}</td><td class="small">${esc(a.detail)}</td><td>${a.acknowledged ? "ack" : can("review") ? `<button data-ack="${a.id}">Acknowledge</button>` : ""}</td></tr>`).join("") || `<tr><td colspan=6 class="muted">No alerts.</td></tr>`}</table>`;
  if ($("#chg")) $("#chg").onclick = async () => { try { const r = await api("/api/demo/change", { method: "POST" }); toast(r.changed ? "The replica of quickprofit-trade.xyz now shows new payment details. Run a check to find the change." : "Replica restored"); route(); } catch (e) { fail(e); } };
  $("#run").onclick = async () => { try { const j = await api("/api/monitor/run", { method: "POST" }); watchJob(j.job, "Monitoring", () => route()); } catch (e) { fail(e); } };
  document.querySelectorAll("[data-ack]").forEach((b) => (b.onclick = async () => { await api(`/api/alerts/${b.dataset.ack}/ack`, { method: "POST" }); route(); }));
}

// ------------------------------------------------------------------ notices
async function viewNotices(v) {
  const ns = await api("/api/notices");
  v.innerHTML = `<h2>Draft notices</h2><div class="note small">Drafts are never sent by the system. The specially authorised officer approves or rejects each draft; the drafting officer cannot approve their own draft. Dispatch is manual.</div>
  <table style="margin-top:10px"><tr><th>#</th><th>Website</th><th>Drafted</th><th>Status</th><th>Files (SHA-256)</th><th></th></tr>${ns.map((n) => `<tr><td>${n.id}</td><td><a href="#/website/${n.website_id}">${esc(n.url)}</a></td><td>${when(n.ts)} by ${esc(n.created_by)}</td>
  <td>${esc(n.status)}${n.decided_by ? `<br><span class="small muted">${esc(n.decided_by)} ${when(n.decided_at)} ${esc(n.remarks || "")}</span>` : ""}</td>
  <td class="small"><a href="/api/notices/${n.id}/docx">DOCX</a> <span class="mono">${esc((n.docx_sha256 || "").slice(0, 16))}…</span><br><a href="/api/notices/${n.id}/pdf" target="_blank">PDF</a> <span class="mono">${esc((n.pdf_sha256 || "").slice(0, 16))}…</span></td>
  <td>${n.status === "pending approval" && can("approve_notice") ? `<button data-n="${n.id}" data-d="approved" class="primary">Approve</button> <button data-n="${n.id}" data-d="rejected" class="danger">Reject</button>` : ""}</td></tr>`).join("") || `<tr><td colspan=6 class="muted">No drafts yet.</td></tr>`}</table>`;
  document.querySelectorAll("[data-n]").forEach((b) => (b.onclick = async () => { const remarks = await askRemarks(`${b.dataset.d === "approved" ? "Approve" : "Reject"} draft notice #${b.dataset.n}`); if (remarks === null) return;
    try { await api(`/api/notices/${b.dataset.n}/decision`, { method: "POST", body: { decision: b.dataset.d, remarks } }); route(); } catch (e) { fail(e); } }));
}

// ------------------------------------------------------------------ records
async function viewRecords(v) {
  const rows = await api("/api/records");
  const cols = ["Complaint ID", "URL", "Final URL", "Domain", "Website Type", "Fraud Type", "Blacklist Status", "Blacklist Source", "Domain Age", "Hosting/IP", "Payment Mode", "Payment Gateway", "Anonymous Transfer", "Suspicious Payment Indicator", "Payment Red Flags", "Website Red Flags", "Red-Flag Percentage", "Risk Level", "AI Confidence", "Evidence Available", "Human Verification", "Reviewer Remarks", "Action Recommended", "Date/Time"];
  v.innerHTML = `<div class="row"><h2>Consolidated records (Section C)</h2><span class="spacer"></span><a href="/api/export/records.csv"><button>Export CSV</button></a> <a href="/api/export/records.xlsx"><button class="primary">Export XLSX</button></a></div>
  <div style="overflow:auto"><table><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>${rows.map((r) => `<tr>${cols.map((c) => `<td class="small">${c === "Risk Level" ? badge(r[c]) : esc(r[c])}</td>`).join("")}</tr>`).join("")}</table></div>`;
}

// ------------------------------------------------------------------ admin
async function viewAdmin(v) {
  const cfg = await api("/api/config");
  v.innerHTML = `<h2>Administration</h2><div class="grid g2">
   <div class="card"><h3>Configuration (rules, weights, categories, roles)</h3><p class="small muted">New red-flag rules, fraud categories, blacklist feeds and payment indicators are added here without code changes. Saving re-assesses every website.</p>
    <div class="row"><select id="cf">${cfg.files.map((f) => `<option>${esc(f)}</option>`).join("")}</select><button id="cl">Load</button><span class="spacer"></span><button class="primary" id="cs" ${cfg.editable ? "" : "disabled"}>Validate & save</button></div>
    <textarea id="ct" rows="26" class="mono" style="margin-top:8px" ${cfg.editable ? "" : "readonly"}></textarea></div>
   <div class="card"><h3>Integrity</h3><div class="row"><button id="ve" ${can("view_evidence") ? "" : "disabled"}>Verify evidence vault</button><button id="va" ${can("view_audit") ? "" : "disabled"}>Verify audit chain</button></div><div id="vo" class="small" style="margin-top:8px"></div>
    <h3 style="margin-top:14px">Users</h3><div id="users" class="small muted">${can("manage_users") ? "" : "Administrator only."}</div>
    <h3 style="margin-top:14px">Change my password</h3><div class="row"><input id="np" type="password" placeholder="new password (10+ chars)"><button id="cp">Change</button></div>
    <h3 style="margin-top:14px">Audit log</h3><div id="audit" class="small muted">${can("view_audit") ? "" : "Administrator only."}</div></div></div>`;
  const load = async () => { $("#ct").value = await api("/api/config/" + $("#cf").value); };
  $("#cl").onclick = load; $("#cf").onchange = load; load();
  $("#cs").onclick = async () => { try { const r = await api("/api/config/" + $("#cf").value, { method: "PUT", body: { text: $("#ct").value, reassess: true } }); toast("Saved"); if (r.job) watchJob(r.job, "Re-assessment"); } catch (e) { fail(e); } };
  $("#ve").onclick = async () => { try { const r = await api("/api/evidence/verify"); $("#vo").innerHTML = r.ok ? `✔ ${r.checked} evidence files re-hashed; chain intact.` : `✖ ${esc(JSON.stringify(r.problems.slice(0, 5)))}`; } catch (e) { fail(e); } };
  $("#va").onclick = async () => { try { const r = await api("/api/audit"); $("#vo").innerHTML = r.verify.ok ? `✔ audit chain intact (head ${esc(r.verify.head.slice(0, 16))}…)` : `✖ broken at entry ${esc(r.verify.broken_at)}`; } catch (e) { fail(e); } };
  $("#cp").onclick = async () => { try { await api("/api/password", { method: "POST", body: { new_password: $("#np").value } }); toast("Password changed"); } catch (e) { fail(e); } };
  if (can("manage_users")) {
    const u = await api("/api/users");
    $("#users").innerHTML = `<table><tr><th>User</th><th>Role</th><th>Active</th><th></th></tr>${u.users.map((x) => `<tr><td>${esc(x.username)}</td><td>${esc(x.role)}</td><td>${x.active ? "yes" : "no"}</td><td><button data-u="${x.id}">${x.active ? "Disable" : "Enable"}</button></td></tr>`).join("")}</table>
     <div class="row" style="margin-top:6px"><input id="nu" placeholder="username"><select id="nr">${Object.keys(u.roles).map((r) => `<option>${esc(r)}</option>`).join("")}</select><button id="addu">Add user</button></div>`;
    document.querySelectorAll("[data-u]").forEach((b) => (b.onclick = async () => { await api(`/api/users/${b.dataset.u}/toggle`, { method: "POST" }); route(); }));
    $("#addu").onclick = async () => { try { const r = await api("/api/users", { method: "POST", body: { username: $("#nu").value, role: $("#nr").value } }); toast(`Initial password for ${r.username}: ${r.initial_password} (shown once – note it now)`, 20000); } catch (e) { fail(e); } };
  }
  if (can("view_audit")) {
    const a = await api("/api/audit");
    $("#audit").innerHTML = `<div class="${a.verify.ok ? "" : "err"}">${a.verify.ok ? "Chain intact" : "CHAIN BROKEN"}</div><div style="max-height:360px;overflow:auto"><table><tr><th>Time</th><th>User</th><th>Action</th><th>Target</th><th>Detail</th></tr>${a.entries.slice(0, 300).map((e) => `<tr><td>${when(e.ts)}</td><td>${esc(e.username)}</td><td>${esc(e.action)}</td><td class="mono">${esc(e.target)}</td><td>${esc((e.detail || "").slice(0, 120))}</td></tr>`).join("")}</table></div>`;
  }
}

boot().catch(() => showLogin());
fetch("/api/me", { credentials: "same-origin" }).then((r) => { if (r.status === 401) showLogin(); });
