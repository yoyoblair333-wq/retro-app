// The comparison graph: contributions on a circle, one line per pair.
// A decided pair is drawn as an arrow from the winner; a pair whose two legs disagree, or a
// contested split, is drawn amber; a pair still waiting is a dashed grey line.
const NS = "http://www.w3.org/2000/svg";

function el(name, attrs, text) {
  const e = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text !== undefined) e.textContent = text;
  return e;
}

export function pairStates(comparisons) {
  const pairs = new Map();
  for (const c of comparisons) {
    const key = Math.min(c.a, c.b) + "-" + Math.max(c.a, c.b);
    if (!pairs.has(key)) pairs.set(key, { lo: Math.min(c.a, c.b), hi: Math.max(c.a, c.b), legs: [] });
    pairs.get(key).legs.push(c);
  }
  for (const p of pairs.values()) {
    const wins = p.legs.filter((c) => c.state !== "pending").map((c) => (c.state === "split" ? -1 : c.winner === "A" ? c.a : c.b));
    const pending = p.legs.some((c) => c.state === "pending");
    if (!wins.length) p.kind = "pending";
    else if (wins.includes(-1) || new Set(wins).size > 1) p.kind = "split";
    else p.kind = pending ? "partial" : "decided";
    p.winner = p.kind === "decided" || p.kind === "partial" ? wins[0] : null;
  }
  return [...pairs.values()];
}

export function drawGraph(svg, nominees, comparisons, strengths) {
  svg.replaceChildren();
  const W = 420, H = 420, cx = W / 2, cy = H / 2, R = 160;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const defs = el("defs", {});
  const marker = el("marker", { id: "arrow", viewBox: "0 0 10 10", refX: "22", refY: "5", markerWidth: "7", markerHeight: "7", orient: "auto-start-reverse" });
  marker.appendChild(el("path", { d: "M 0 0 L 10 5 L 0 10 z", class: "arrowhead" }));
  defs.appendChild(marker);
  svg.appendChild(defs);
  const n = nominees.length;
  const pos = nominees.map((_, i) => {
    const t = (2 * Math.PI * i) / Math.max(n, 1) - Math.PI / 2;
    return [cx + R * Math.cos(t), cy + R * Math.sin(t)];
  });
  for (const p of pairStates(comparisons)) {
    let [a, b] = [p.lo, p.hi];
    if (p.winner !== null && p.winner === p.hi) [a, b] = [p.hi, p.lo];
    const line = el("line", { x1: pos[a][0], y1: pos[a][1], x2: pos[b][0], y2: pos[b][1], class: "edge " + p.kind });
    if (p.kind === "decided" || p.kind === "partial") line.setAttribute("marker-end", "url(#arrow)");
    const title = el("title", {}, `#${p.lo} vs #${p.hi}: ${p.kind}`);
    line.appendChild(title);
    svg.appendChild(line);
  }
  const max = Math.max(1, ...(strengths || []).map(Number));
  nominees.forEach((nm, i) => {
    const s = strengths ? Number(strengths[i]) / max : 0.4;
    const r = 9 + 13 * Math.sqrt(Math.max(s, 0));
    const g = el("g", { class: "node", "data-index": i });
    g.appendChild(el("circle", { cx: pos[i][0], cy: pos[i][1], r }));
    g.appendChild(el("text", { x: pos[i][0], y: pos[i][1] + 4, "text-anchor": "middle" }, String(i)));
    g.appendChild(el("title", {}, `#${i} ${nm.url}`));
    svg.appendChild(g);
  });
}
