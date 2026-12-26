"use strict";
// The campaign's link graph. Lines follow the shared line language (see DESIGN.md); selecting anything explains it.
const NODE_COLOURS = ["#1f6f8b", "#7a4e9c", "#8a5a2b", "#3f6b3a", "#9b3d6a", "#4a5a8a", "#6b6b2a", "#5d5d66"];

// The fewest strongest links that still connect everything the given links connect.
function backbone(links) {
  const up = {}, root = (x) => { while (up[x] !== undefined && up[x] !== x) x = up[x]; return x; };
  return [...links].sort((a, b) => b.score - a.score).filter((l) => { const a = root(l.a), b = root(l.b); if (a === b) return false; up[a] = b; return true; });
}

function linkGraph(svg, nodes, links, { onLink, onNode, label }) {
  const NS = "http://www.w3.org/2000/svg", W = Math.max(320, svg.clientWidth), H = Math.max(300, svg.clientHeight);
  const el = (n, at = {}, parent) => { const e = document.createElementNS(NS, n); for (const k in at) e.setAttribute(k, at[k]); if (parent) parent.append(e); return e; };
  const cats = [...new Set(nodes.map((n) => n.fraud_type))];
  const P = {};
  nodes.forEach((n, i) => (P[n.id] = { x: W / 2 + Math.cos(i * 2.4) * (60 + i * 8), y: H / 2 + Math.sin(i * 2.4) * (50 + i * 6), vx: 0, vy: 0, n }));
  const E = links.filter((l) => P[l.a] && P[l.b]);
  const spine = new Set(backbone(E.filter((l) => l.status === "active")));

  const all = Object.values(P), push = 5200 + 60000 / Math.max(6, all.length);
  for (let it = 0; it < 400; it++) {
    for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) {
      const a = all[i], b = all[j], dx = a.x - b.x, dy = a.y - b.y, f = push / (dx * dx + dy * dy + 40) / 10;
      a.vx += dx * f; a.vy += dy * f; b.vx -= dx * f; b.vy -= dy * f;
    }
    E.forEach((l) => { const a = P[l.a], b = P[l.b], k = spine.has(l) ? 0.035 : l.status === "active" ? 0.0015 : 0.004, dx = b.x - a.x, dy = b.y - a.y; a.vx += dx * k; a.vy += dy * k; b.vx -= dx * k; b.vy -= dy * k; });
    all.forEach((p) => { p.vx += (W / 2 - p.x) * 0.006; p.vy += (H / 2 - p.y) * 0.011; const s = Math.min(1, 26 / (Math.hypot(p.vx, p.vy) || 1)); p.x += p.vx * 0.5 * s; p.y += p.vy * 0.5 * s; p.vx *= 0.6; p.vy *= 0.6; });
  }

  // stretch the layout to the drawing area, so labels are drawn at their real size
  const span = (k, size, a, b) => { const v = all.map((p) => p[k]), lo = Math.min(...v), hi = Math.max(...v), f = Math.min((size - a - b) / (hi - lo || 1), 3); all.forEach((p) => (p[k] = a + (size - a - b) / 2 + (p[k] - (lo + hi) / 2) * f)); };
  span("x", W, 50, 70); span("y", H, 36, 54);

  svg.innerHTML = "";
  const world = el("g", {}, svg), gl = el("g", {}, world), gn = el("g", {}, world), gt = el("g", { class: "edge-labels" }, world);
  const lines = E.map((l) => {
    const kind = relKind(l), g = el("g", { class: "edge " + kind }, gl);
    const parts = [el("line", { class: "hit" }, g), el("line", { class: "o" }, g)];
    if (kind === "strong" || kind === "confirmed") parts.push(el("line", { class: "i" }, g));
    el("title", {}, g).textContent = `${l.a} and ${l.b}: ${label(l)}`;
    const t = el("text", { "text-anchor": "middle" }, gt); t.textContent = label(l);
    g.addEventListener("click", () => pickLink(l));
    g.addEventListener("pointerenter", () => t.classList.add("over")); g.addEventListener("pointerleave", () => t.classList.remove("over"));
    return { l, g, t, parts, kind };
  });
  const dots = all.map((p) => {
    const g = el("g", { class: "node" + (p.n.member ? "" : " outside"), tabindex: 0, role: "button", "aria-label": `Complaint ${p.n.id}, ${p.n.fraud_type}${p.n.member ? "" : ", outside this campaign"}` }, gn);
    el("circle", { r: 20, class: "halo" }, g);
    const c = el("circle", { r: p.n.member ? 12 : 10 }, g); if (p.n.member) c.style.fill = NODE_COLOURS[cats.indexOf(p.n.fraud_type) % NODE_COLOURS.length];
    el("text", { y: 28, "text-anchor": "middle" }, g).textContent = "…" + p.n.id.slice(-5);
    el("title", {}, g).textContent = `${p.n.id}, ${p.n.fraud_type}`;
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pickNode(p.n); } });
    let moved = false;
    g.addEventListener("pointerdown", (e) => {
      e.stopPropagation(); g.setPointerCapture(e.pointerId); moved = false; const from = at(e), x0 = p.x, y0 = p.y;
      g.onpointermove = (ev) => { const q = at(ev); if (Math.hypot(q.x - from.x, q.y - from.y) > 3) moved = true; if (moved) { p.x = x0 + q.x - from.x; p.y = y0 + q.y - from.y; place(); } };
      g.onpointerup = g.onpointercancel = () => { g.onpointermove = null; if (!moved) pickNode(p.n); };
    });
    return { g, p };
  });

  const place = () => {
    lines.forEach(({ l, parts, t }) => { const a = P[l.a], b = P[l.b]; parts.forEach((x) => { x.setAttribute("x1", a.x); x.setAttribute("y1", a.y); x.setAttribute("x2", b.x); x.setAttribute("y2", b.y); }); t.setAttribute("x", (a.x + b.x) / 2); t.setAttribute("y", (a.y + b.y) / 2 - 8); t.classList.toggle("short", Math.hypot(a.x - b.x, a.y - b.y) < 130); });
    dots.forEach(({ g, p }) => g.setAttribute("transform", `translate(${p.x},${p.y})`));
  };

  // view: a plain viewBox, so text and lines stay sharp
  let box;
  const show = () => svg.setAttribute("viewBox", `${box.x} ${box.y} ${box.w} ${box.h}`);
  const at = (e) => { const q = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse()); return { x: q.x, y: q.y }; };
  const zoom = (f, c = { x: box.x + box.w / 2, y: box.y + box.h / 2 }) => { const w = Math.max(220, Math.min(2600, box.w * f)), k = w / box.w; box = { x: c.x - (c.x - box.x) * k, y: c.y - (c.y - box.y) * k, w, h: box.h * k }; show(); };
  const fit = () => {                      // the first view, widened if something was dragged out of it
    const xs = all.map((p) => p.x), ys = all.map((p) => p.y), x = Math.min(0, Math.min(...xs) - 40), y = Math.min(0, Math.min(...ys) - 40);
    box = { x, y, w: Math.max(W, Math.max(...xs) + 40) - x, h: Math.max(H, Math.max(...ys) + 40) - y }; show();
  };
  svg.onwheel = (e) => { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); zoom(e.deltaY > 0 ? 1.15 : 0.87, at(e)); };
  svg.onpointerdown = (e) => {
    if (e.target.closest(".edge") || e.pointerType === "touch") return;
    const s = { x: e.clientX, y: e.clientY, bx: box.x, by: box.y }, k = 1 / svg.getScreenCTM().a; svg.setPointerCapture(e.pointerId); svg.classList.add("panning");
    svg.onpointermove = (ev) => { box.x = s.bx - (ev.clientX - s.x) * k; box.y = s.by - (ev.clientY - s.y) * k; show(); };
    svg.onpointerup = svg.onpointercancel = () => { svg.onpointermove = null; svg.classList.remove("panning"); };
  };

  // what is shown
  let sel = {}, view = { kinds: new Set(Object.keys(REL)), evidence: "", spine: false, labels: false }, visible = [];
  const paint = () => {
    visible = [];
    lines.forEach(({ l, g, t, kind }) => {
      const ok = !!(view.kinds.has(kind) && (!view.evidence || l.evidence.some((e) => e.kind === view.evidence)) && (!view.spine || spine.has(l) || kind === "held" || l === sel.link || (sel.node && (l.a === sel.node || l.b === sel.node))));
      const near = !sel.node || l.a === sel.node || l.b === sel.node;      // choosing a link leaves the rest readable
      g.classList.toggle("off", !ok); g.classList.toggle("dim", ok && !near); g.classList.toggle("sel", l === sel.link);
      t.classList.toggle("on", ok && (l === sel.link || (view.labels && near))); if (ok) visible.push(l);
    });
    const touch = new Set(sel.node ? [sel.node, ...visible.filter((l) => l.a === sel.node || l.b === sel.node).flatMap((l) => [l.a, l.b])] : all.map((p) => p.n.id));
    dots.forEach(({ g, p }) => { g.classList.toggle("dim", !touch.has(p.n.id)); g.classList.toggle("sel", p.n.id === sel.node || (!!sel.link && (sel.link.a === p.n.id || sel.link.b === p.n.id))); g.setAttribute("aria-pressed", p.n.id === sel.node); });
    return visible.length;
  };
  const pickLink = (l) => { sel = { link: l }; paint(); onLink(l); };
  const pickNode = (n) => { sel = { node: n.id }; paint(); onNode(n, E.filter((l) => l.a === n.id || l.b === n.id).sort((a, b) => b.score - a.score)); };
  place(); fit(); paint();
  return { fit, zoom, pickLink, pickNode: (id) => P[id] && pickNode(P[id].n), clear: () => { sel = {}; paint(); }, set: (v) => { Object.assign(view, v); return paint(); }, spine: spine.size, cats, colour: (c) => NODE_COLOURS[cats.indexOf(c) % NODE_COLOURS.length] };
}
