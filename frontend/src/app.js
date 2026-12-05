// Retro: the page. Reads rounds from the contract, sends the transactions, draws the graph.
import { Chain, knownTx } from "./chain.js";
import { drawGraph, pairStates } from "./graph.js";
import { big, gen, toWei, label } from "./format.js";

const $ = (id) => document.getElementById(id);
const state = { chain: null, source: null, contract: "", roundId: null, data: null, config: {} };

// ---------- small helpers ----------
function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== false && v !== null && v !== undefined) e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false) e.append(k instanceof Node ? k : String(k));
  return e;
}
const short = (a) => (a ? a.slice(0, 6) + "…" + a.slice(-4) : "");
function safeLink(url) {
  return /^https:\/\//.test(url) ? h("a", { href: url, title: url, target: "_blank", rel: "noopener noreferrer" }, label(url)) : url;
}
function log(msg, cls = "") {
  const li = h("li", { class: cls }, new Date().toLocaleTimeString() + "  ", msg);
  $("log").prepend(li);
}

// ---------- data sources ----------
class LiveSource {
  constructor(chain, contract) {
    this.chain = chain;
    this.contract = contract;
    this.live = true;
  }
  read(method, args = []) {
    return this.chain.read(this.contract, method, args);
  }
}

class SavedSource {
  // a saved run (docs/demo/*.json): the same views, read from a file; nothing can be sent
  constructor(json) {
    this.j = json;
    this.live = false;
  }
  async read(method, args = []) {
    if (method === "get_rounds") return this.j.rounds;
    const r = this.j.round[String(args[0])];
    if (!r) throw new Error("no such round");
    return { get_round: r.round, get_nominees: r.nominees, get_comparisons: r.comparisons, get_standings: r.standings }[method];
  }
}

// ---------- loading ----------
async function loadRounds() {
  const list = $("rounds");
  list.replaceChildren(h("li", { class: "muted" }, "Loading…"));
  try {
    const rounds = await state.source.read("get_rounds");
    list.replaceChildren();
    if (!rounds.length) list.append(h("li", { class: "muted" }, "No rounds yet. Open the first one below."));
    for (const r of rounds) {
      list.append(
        h("li", { class: r.id === state.roundId ? "active" : "", onclick: () => selectRound(r.id) },
          h("strong", {}, r.title), " ",
          h("span", { class: "pill " + r.phase }, r.phase), " ",
          h("span", { class: "muted" }, `${gen(r.pool)} GEN · ${r.nominees} nominated · ${r.decided + r.split}/${r.comparisons} judged`)),
      );
    }
    if (rounds.length && !state.roundId) await selectRound(rounds[rounds.length - 1].id);
    else if (rounds.length && !state.data) await refreshRound();
  } catch (e) {
    list.replaceChildren(h("li", { class: "error" }, "Could not read rounds: " + e.message));
  }
}

async function selectRound(id) {
  state.roundId = id;
  const params = new URLSearchParams(location.search);
  params.set("round", id);
  history.replaceState(null, "", "?" + params.toString());
  [...$("rounds").children].forEach((li, i) => li.classList.toggle("active", i + 1 === id));
  await refreshRound();
}

async function refreshRound() {
  if (!state.roundId) return;
  const id = state.roundId;
  const [round, nominees, comparisons, standings] = await Promise.all([
    state.source.read("get_round", [id]),
    state.source.read("get_nominees", [id]),
    state.source.read("get_comparisons", [id]),
    state.source.read("get_standings", [id]),
  ]);
  state.data = { round, nominees, comparisons, standings };
  renderRound();
}

// ---------- rendering ----------
function renderRound() {
  const { round, nominees, comparisons, standings } = state.data;
  $("round-panel").hidden = false;
  $("round-title").textContent = `Round ${round.id}: ${round.title}`;
  $("round-phase").textContent = round.phase;
  $("round-phase").className = "pill " + round.phase;
  $("round-rubric").textContent = round.rubric;
  $("round-facts").replaceChildren(
    fact("Pool", gen(round.pool) + " GEN"),
    fact("Funder", short(round.funder)),
    fact("Nominations", `${round.nominees} / ${round.max_nominees}`),
    fact("Comparisons", `${round.decided + round.split} judged · ${round.pending} waiting`),
    fact("Schedule", `seed ${round.seed}, degree ${round.degree}${round.both_orders ? ", both orders" : ""}`),
    fact("Appeal window", `${round.appeal_window} s after the last judgement`),
    fact("Contest bond", gen(round.contest_bond) + " GEN"),
  );
  renderActions(round);
  drawGraph($("graph"), nominees, comparisons, standings.strengths);
  renderNominees(round, nominees, standings);
  renderComparisons(round, nominees, comparisons);
}

function fact(k, v) {
  return h("div", { class: "fact" }, h("span", { class: "muted" }, k), h("span", {}, v));
}

function renderActions(round) {
  const box = $("round-actions");
  box.replaceChildren();
  const live = state.source.live;
  const me = (state.chain && state.chain.address || "").toLowerCase();
  const funder = me && me === String(round.funder).toLowerCase();
  if (!live) {
    box.append(h("p", { class: "muted" }, "Saved run: read-only. Enter a contract address above to act on a live round."));
    return;
  }
  if (round.phase === "nominating") {
    box.append(nominateForm(round));
    if (funder) {
      box.append(h("button", { onclick: () => send("close_nominations", [round.id]) }, "Close nominations and draw the schedule"));
      box.append(h("button", { class: "secondary", onclick: () => send("cancel_round", [round.id]) }, "Cancel round and refund the pool"));
    }
  }
  if (round.phase === "judging") {
    if (round.pending) {
      box.append(h("button", { onclick: () => judgeNext(round) }, "Judge the next waiting comparison"));
    }
    const label = round.pending ? (funder ? "Settle now (waiting comparisons are left out)" : null) : "Settle and pay the pool";
    if (label) box.append(h("button", { class: round.pending ? "secondary" : "", onclick: () => send("settle", [round.id]) }, label));
    box.append(h("p", { class: "muted" }, "Settling is possible once the appeal window has passed since the last judgement or contest."));
  }
  if (round.phase === "nominating" || round.phase === "judging") {
    box.append(h("p", { class: "muted" }, "Absolute 1–10 scores are a reference only; payouts come from the comparisons."));
  }
}

function nominateForm(round) {
  const url = h("input", { type: "url", placeholder: "https://… a merged pull request, a docs page, a tool's README", required: true });
  const payee = h("input", { type: "text", placeholder: "0x… address to pay", value: state.chain?.address || "" });
  const f = h("form", { class: "inline", onsubmit: (e) => { e.preventDefault(); send("nominate", [round.id, url.value.trim(), payee.value.trim()]); } },
    h("label", {}, "Nominate a contribution", url), h("label", {}, "Pay to", payee), h("button", { type: "submit" }, "Nominate"));
  return f;
}

function renderNominees(round, nominees, standings) {
  const body = $("nominees");
  body.replaceChildren();
  const s = standings.strengths.map(Number);
  const total = s.reduce((a, b) => a + b, 0) || 1;
  const order = nominees.map((_, i) => i).sort((a, b) => s[b] - s[a] || a - b);
  const settled = round.phase === "settled";
  $("money-head").textContent = settled ? "Paid (GEN)" : "Projected (GEN)";
  order.forEach((i, rank) => {
    const nm = nominees[i];
    const amount = settled ? nm.payout : standings.projected[i];
    body.append(
      h("tr", {},
        h("td", {}, rank + 1),
        h("td", {}, "#" + i),
        h("td", { class: "url" }, safeLink(nm.url)),
        h("td", { class: "mono" }, short(nm.payee)),
        h("td", { class: "num" }, ((100 * s[i]) / total).toFixed(1) + "%"),
        h("td", { class: "num" }, gen(amount)),
        h("td", { class: "num", title: nm.score_reason || "" },
          nm.score >= 0 ? nm.score : state.source.live && round.phase !== "settled" && round.phase !== "cancelled"
            ? h("button", { class: "small secondary", onclick: () => send("score", [round.id, i]) }, "Score") : "–"),
      ),
    );
  });
}

function renderComparisons(round, nominees, comparisons) {
  const body = $("comparisons");
  body.replaceChildren();
  const flips = pairStates(comparisons).filter((p) => p.kind === "split").length;
  $("comparison-note").textContent = comparisons.length
    ? `${comparisons.length} comparisons in ${pairStates(comparisons).length} pairs; ${flips} pairs split (the legs disagree, or a contest split them).`
    : "The schedule is drawn when nominations close.";
  for (const c of comparisons) {
    const winner = c.state === "pending" ? null : c.winner === "A" ? c.a : c.b;
    const actions = h("td", { class: "actions" });
    if (state.source.live && round.phase === "judging") {
      if (c.state === "pending") actions.append(h("button", { class: "small", onclick: () => send("judge", [round.id, c.leg]) }, "Judge"));
      if (c.state === "decided" && !c.contested) {
        actions.append(h("button", { class: "small secondary", title: "Re-judge with A and B swapped; your bond is returned if the verdict changes",
          onclick: () => send("contest", [round.id, c.leg], big(round.contest_bond)) }, "Contest"));
      }
      if (c.state !== "pending") actions.append(h("button", { class: "small secondary", onclick: () => appeal(round, c) }, "Appeal"));
    }
    body.append(
      h("tr", { class: c.state },
        h("td", {}, c.leg),
        h("td", {}, h("span", { class: winner === c.a ? "won" : "" }, "#" + c.a), " vs ", h("span", { class: winner === c.b ? "won" : "" }, "#" + c.b)),
        h("td", {}, c.state === "pending" ? "waiting" : c.state === "split" ? "split" : "#" + winner + (c.contested ? " (contest upheld)" : "")),
        h("td", { class: "reason" }, c.reason || "", c.contest_reason ? h("div", { class: "muted" }, "Swapped re-judge: " + c.contest_reason) : ""),
        actions,
      ),
    );
  }
}

// ---------- actions ----------
async function send(method, args, value = 0n) {
  if (!state.chain || !state.chain.address) {
    log("Choose a browser key or connect a wallet first.", "error");
    return;
  }
  try {
    log(`Sending ${method}(${args.map(String).join(", ")})…`);
    const hash = await state.chain.write(state.contract, method, args, value);
    log(h("span", {}, `${method} sent: `, h("a", { href: state.chain.explorer(hash), target: "_blank", rel: "noopener" }, short(hash))));
    const r = await state.chain.wait(hash);
    const outcome = r?.resultName || r?.result_name || r?.statusName || "decided";
    log(`${method}: ${outcome}`, /AGREE|ACCEPTED|FINALIZED/.test(String(outcome)) ? "ok" : "warn");
  } catch (e) {
    log(`${method} failed: ${e.shortMessage || e.message}`, "error");
  }
  await loadRounds();
  await refreshRound();
}

async function judgeNext(round) {
  const next = state.data.comparisons.find((c) => c.state === "pending");
  if (next) await send("judge", [round.id, next.leg]);
}

async function appeal(round, c) {
  let tx = knownTx(state.contract, "judge", [round.id, c.leg]);
  if (!tx) tx = prompt("Hash of the transaction that judged this comparison (0x…):") || "";
  if (!/^0x[0-9a-fA-F]{64}$/.test(tx)) {
    log("An appeal needs the judging transaction's hash.", "error");
    return;
  }
  try {
    const { hash, value } = await state.chain.appeal(tx);
    log(h("span", {}, `Appeal sent with ${gen(value)} GEN: `, h("a", { href: state.chain.explorer(hash), target: "_blank", rel: "noopener" }, short(hash))), "ok");
  } catch (e) {
    log("Appeal failed: " + (e.shortMessage || e.message), "error");
  }
}

async function openRound(e) {
  e.preventDefault();
  const f = e.target;
  try {
    const v = (name) => f.elements.namedItem(name);
    const args = [v("r_title").value.trim(), v("r_rubric").value.trim(), Number(v("r_max").value), Number(v("r_degree").value),
      v("r_both").checked, BigInt(v("r_seed").value), Number(v("r_window").value), toWei(v("r_bond").value)];
    await send("open_round", args, toWei(v("r_pool").value));
    state.roundId = null;
    await loadRounds();
  } catch (err) {
    log("Open round: " + err.message, "error");
  }
}

// ---------- wallet ----------
async function showWallet() {
  $("who").textContent = state.chain.address ? `${state.chain.mode}: ${state.chain.address}` : "Read-only";
  try {
    const b = await state.chain.balance();
    $("balance").textContent = b === null ? "" : `${gen(b, 3)} GEN`;
  } catch {
    $("balance").textContent = "";
  }
  if (state.data) renderRound();
}

// ---------- start ----------
async function useContract(address) {
  state.contract = address.trim();
  state.roundId = Number(new URLSearchParams(location.search).get("round")) || null;
  if (!/^0x[0-9a-fA-F]{40}$/.test(state.contract)) {
    log("That is not a contract address.", "error");
    return;
  }
  localStorage.setItem("retro.contract", state.contract);
  state.source = new LiveSource(state.chain, state.contract);
  $("source").textContent = "Live: " + short(state.contract) + " on studionet";
  $("open-panel").hidden = false;
  await loadRounds();
}

async function useSaved(name) {
  const res = await fetch(`demo/${name}.json`);
  if (!res.ok) throw new Error(`no saved run named ${name}`);
  const json = await res.json();
  state.source = new SavedSource(json);
  state.roundId = Number(new URLSearchParams(location.search).get("round")) || null;
  $("source").textContent = "Saved run: " + (json.label || name);
  $("open-panel").hidden = true;
  await loadRounds();
}

async function main() {
  state.chain = new Chain("studionet");
  try {
    state.config = await (await fetch("config.json")).json();
  } catch {
    state.config = {};
  }
  $("r_seed").value = String(Math.floor(Math.random() * 2 ** 31));
  $("use-burner").onclick = async () => { state.chain.useBurner(); await showWallet(); };
  $("use-wallet").onclick = async () => {
    try { await state.chain.useWallet(); await showWallet(); } catch (e) { log(e.message, "error"); }
  };
  $("faucet").onclick = async () => {
    try { await state.chain.faucet(); log("Studionet GEN requested.", "ok"); await showWallet(); } catch (e) { log("Faucet: " + e.message, "error"); }
  };
  $("contract-form").onsubmit = (e) => { e.preventDefault(); useContract($("contract").value); };
  $("open-form").onsubmit = openRound;
  $("refresh").onclick = () => refreshRound();
  const params = new URLSearchParams(location.search);
  const saved = params.get("saved");
  const contract = params.get("contract") || localStorage.getItem("retro.contract") || state.config.contract || "";
  $("contract").value = contract;
  if (saved) await useSaved(saved).catch((e) => log(e.message, "error"));
  else if (contract) await useContract(contract);
  else if (state.config.saved) await useSaved(state.config.saved).catch((e) => log(e.message, "error"));
  await showWallet();
}

main();
