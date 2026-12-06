#!/usr/bin/env python3
"""Judge H1-H3 and the controls from a saved run (PREREG.md section 6). Standard library only.

    python3 scripts/analyze.py                         # data/studionet/run.json -> data/studionet/results.json
    python3 scripts/analyze.py data/rehearsal          # the local Direct Mode rehearsal

The fit and payout come from the contract's own code (tools/contract_core.py); the draws and
the rank correlation from tools/reference.py.
"""
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tools import reference as ref  # noqa: E402
from tools.contract_core import load  # noqa: E402

CORE = load()
H3_SEED, H3_DRAWS, H3_DROP = 7070, 200, 0.2


def first_round_agree(step):
    return step.get("result_name") == "MAJORITY_AGREE" and str(step.get("round")) == "0"


def vote_counts(steps):
    agree = sum(v.count("agree") for v in (s.get("votes") or [] for s in steps))
    disagree = sum(v.count("disagree") for v in (s.get("votes") or [] for s in steps))
    return agree, disagree


def fisher_one_sided(a, b, c, d):
    """P(X >= a) for the 2x2 table [[a, b], [c, d]] (row 1 = pairwise agreed / not)."""
    n1, n2, k = a + b, c + d, a + c
    tot = math.comb(n1 + n2, k)
    return sum(math.comb(n1, x) * math.comb(n2, k - x) for x in range(a, min(n1, k) + 1)) / tot


def results_of(comps):
    out = []
    for c in comps:
        if c["state"] == "decided":
            w, l = (c["a"], c["b"]) if c["winner"] == "A" else (c["b"], c["a"])
            out.append((w, l, 2, 0))
        elif c["state"] == "split":
            out.append((c["a"], c["b"], 1, 1))
    return out


def winner_of(c):
    return c["a"] if c["winner"] == "A" else c["b"]


def analyze(run, folder=None):
    steps = {s["name"]: s for s in run["steps"]}
    reads = {k: v["value"] for k, v in run["reads"].items()}
    out = {"transactions": len(run["steps"]), "cap": run.get("max_tx")}

    # H1: first attempts only
    pw = [s for n, s in steps.items() if n.startswith("study.judge.") and not n.endswith(".retry")]
    ab = [s for n, s in steps.items() if n.startswith("study.score.")]
    a1, b1 = sum(map(first_round_agree, pw)), len(pw) - sum(map(first_round_agree, pw))
    a2, b2 = sum(map(first_round_agree, ab)), len(ab) - sum(map(first_round_agree, ab))
    r1 = a1 / len(pw) if pw else None
    r2 = a2 / len(ab) if ab else None
    diff = None if r1 is None or r2 is None else r1 - r2
    verdict = ("not run" if diff is None else "supported" if diff >= 0.10 else
               "not supported" if diff <= 0 else "inconclusive")
    va, vd = vote_counts(pw)
    sa, sd = vote_counts(ab)
    out["H1"] = {"pairwise": {"n": len(pw), "agreed_first_round": a1, "rate": r1,
                              "votes_agree": va, "votes_disagree": vd,
                              "vote_share": va / (va + vd) if va + vd else None},
                 "absolute": {"n": len(ab), "agreed_first_round": a2, "rate": r2,
                              "votes_agree": sa, "votes_disagree": sd,
                              "vote_share": sa / (sa + sd) if sa + sd else None},
                 "difference": diff, "fisher_one_sided_p": fisher_one_sided(a1, b1, a2, b2) if pw and ab else None,
                 "verdict": verdict}

    # H2: pairs judged in both orders
    comps = reads["study.get_comparisons"]
    changed = counted = 0
    for i in range(0, len(comps) - 1, 2):
        x, y = comps[i], comps[i + 1]
        assert (x["a"], x["b"]) == (y["b"], y["a"])
        if not x["winner"] or not y["winner"]:
            continue
        counted += 1
        changed += winner_of(x) != winner_of(y)
    out["H2"] = {"pairs_counted": counted, "changed": changed,
                 "share": changed / counted if counted else None,
                 "verdict": ("supported" if counted and changed / counted < 0.15 else
                             "not supported" if counted else "not run")}

    # fit and payout, recomputed with the contract's own code
    nominees = reads["study.get_nominees"]
    n = len(nominees)
    res = results_of(comps)
    full = CORE["fit_strengths"](n, res)
    rnd = reads["study.get_round"]
    pay = CORE["split_pool"](rnd["pool"], full)
    out["fit"] = {"strengths": full, "matches_contract_standings": full == reads["study.get_standings"]["strengths"],
                  "payouts": pay, "pool": rnd["pool"], "paid_sum": sum(x["payout"] for x in nominees),
                  "matches_contract_payouts": pay == [x["payout"] for x in nominees],
                  "ranking": sorted(range(n), key=lambda i: (-full[i], i))}

    # H3: drop 20% of the decided legs, 200 times
    rng = ref.SplitMix64(H3_SEED)
    k = round(H3_DROP * len(res))
    rhos = []
    for _ in range(H3_DRAWS):
        order = rng.shuffle(range(len(res)))
        kept = [res[i] for i in sorted(order[k:])]
        rhos.append(ref.spearman(full, CORE["fit_strengths"](n, kept)))
    rs = sorted(rhos)
    med = (rs[len(rs) // 2 - 1] + rs[len(rs) // 2]) / 2 if rs else None
    out["H3"] = {"legs": len(res), "dropped_per_draw": k, "draws": len(rs), "median_spearman": med,
                 "p05_spearman": rs[int(0.05 * len(rs))] if rs else None,
                 "verdict": ("supported" if med is not None and med >= 0.8 else "not supported" if rs else "not run")}

    # controls (0 = X1, 1 = X2, 2 = E0)
    cc = reads.get("control.get_comparisons") or []
    pair = [winner_of(c) for c in cc if {c["a"], c["b"]} == {0, 1} and c["winner"]]
    empty = [winner_of(c) for c in cc if 2 in (c["a"], c["b"]) and c["winner"]]
    out["NC1_identical_pair"] = {"legs": len(pair), "x1_wins": pair.count(0), "x2_wins": pair.count(1),
                                 "pass": len(pair) == 2 and pair.count(0) == 1}
    out["NC2_empty_page"] = {"legs": len(empty), "empty_wins": empty.count(2),
                             "pass": len(empty) == 4 and empty.count(2) == 0}

    # contest and network appeal
    c0 = comps[0] if comps else {}
    out["contest_leg_0"] = {"state": c0.get("state"), "contested": c0.get("contested"),
                            "returned": (steps.get("study.contest.0") or {}).get("returned")}
    ap = steps.get("study.appeal.1") or {}
    out["network_appeal_leg_1"] = {k: ap.get(k) for k in ("tx", "appealed_tx", "value", "after", "result_name", "error", "reverted_evm_tx") if k in ap}
    out["settle"] = {k: {"result_name": (steps.get(k) or {}).get("result_name"),
                         "returned": (steps.get(k) or {}).get("returned"),
                         "external_messages": settle_messages(folder, (steps.get(k) or {}).get("tx"))}
                  for k in ("study.settle", "control.settle")}
    return out


def settle_messages(folder, tx):
    """Value-transfer messages the settle transaction emitted, from its saved receipt (if any)."""
    if not folder or not tx:
        return None
    path = os.path.join(folder, "receipts", tx + ".json")
    if not os.path.exists(path):
        return None
    msgs = json.load(open(path)).get("messages")
    return len(msgs) if isinstance(msgs, list) else None


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "data", "studionet")
    run = json.load(open(os.path.join(folder, "run.json")))
    out = analyze(run, folder)
    with open(os.path.join(folder, "results.json"), "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write("\n")
    for key in ("H1", "H2", "H3"):
        print(key, out[key]["verdict"])
    print("NC1", out["NC1_identical_pair"]["pass"], "NC2", out["NC2_empty_page"]["pass"])


if __name__ == "__main__":
    main()
