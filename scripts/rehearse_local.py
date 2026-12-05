#!/usr/bin/env python3
"""Run the whole studionet plan in Direct Mode, with a simulated jury, to test the pipeline.

    ~/.cache/retro-app/venv/bin/python scripts/rehearse_local.py      # writes data/rehearsal/run.json
    python3 scripts/analyze.py data/rehearsal                          # judges it like the real run

Nothing here is evidence about GenLayer validators. The pages are synthetic (each carries a
made-up quality), and the jury is five simulated nodes whose judges are noisy readers of that
quality with a small pull towards contribution A. A judging step runs on the leader, then the
four other nodes run the contract's own validator; a majority of "agree" keeps the result and a
majority of "disagree" rolls the storage back, as an undetermined transaction would leave it.
The output has the same shape as data/studionet/run.json, so scripts/analyze.py is exercised on
every path it will meet in the real run (retries, a contest, both settles).
"""
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import run_studionet as plan_mod  # noqa: E402
from tools.directworld import World, quality  # noqa: E402

OUT = os.path.join(ROOT, "data", "rehearsal")
SEED = 2026
SYNTHETIC_QUALITY = {"C01": 9, "C02": 8, "C03": 7, "C04": 8, "C05": 3, "C06": 2, "C07": 4, "C08": 6,
                     "C09": 4, "C10": 1, "C11": 2, "C12": 1, "X1": 7, "X2": 7}


def node(rng):
    """One simulated node's judge: noisy quality, a pull towards A, integer scores."""
    def model(prompt):
        b = World.blocks(prompt)
        if "A" in b:
            qa = quality(b["A"]) + rng.gauss(0, 1.0) + 0.4
            qb = quality(b["B"]) + rng.gauss(0, 1.0)
            if not b["A"].strip() or b["A"] == "(empty page)":
                qa = -9
            if not b["B"].strip() or b["B"] == "(empty page)":
                qb = -9
            return {"winner": "A" if qa >= qb else "B", "reason": "simulated"}
        return {"score": max(1, min(10, round(quality(b["ONE"]) + rng.gauss(0, 1.2)))), "reason": "simulated"}
    return model


def main():
    from gltest.direct.vm import VMContext
    rng = random.Random(SEED)
    nodes = [node(random.Random(SEED + i)) for i in range(5)]
    vm = VMContext()
    vm.sender = b"\x00" * 20
    run = {"network": "direct-mode rehearsal (synthetic pages, simulated jury)", "max_tx": plan_mod.MAX_TX,
           "steps": [], "reads": {}}
    with vm.activate():
        w = World(vm)
        role_addr = {"retro-funder": w.funder, "retro-nominator": w.alice, "retro-keeper": w.bob,
                     "retro-contester": w.Address(b"\xc0" * 20)}
        for row in plan_mod.CONTRIB["study"] + plan_mod.CONTRIB["controls"]:
            w.pages[row["url"]] = "" if row["id"] == "E0" else (
                f"Synthetic page {row['id']}\nquality: {SYNTHETIC_QUALITY[row['id']]}\n" + "text " * 30)
        # X1 is C03's URL; keep the identical pair identical
        clock = [0]

        def tick():
            clock[0] += 40
            h, m = divmod(clock[0] // 60, 60)
            w.at(f"2026-12-06T{10 + h:02d}:{m:02d}:{clock[0] % 60:02d}Z")

        def step(name, role, method, args, value=0, judged=False):
            tick()
            snap = vm.snapshot()
            vm.clear_validators()
            leader = nodes[rng.randrange(5)]
            w.model = leader
            s = {"name": name, "role": role, "tx": f"0xrehearsal{len(run['steps']):04d}", "method": method,
                 "args": args, "value": value}
            try:
                ret = w.call(method, *args, sender=role_addr[role], value=value)
                s["execution"], s["returned"] = "SUCCESS", json.dumps(ret, default=str)[:600]
            except Exception as e:  # noqa: BLE001
                s["execution"], s["returned"] = "ERROR", str(e)[:300]
            votes = []
            if judged and s["execution"] == "SUCCESS":
                for other in [n for n in nodes if n is not leader][:4]:
                    w.model = other
                    try:
                        votes.append("agree" if vm.run_validator() else "disagree")
                    except Exception:  # noqa: BLE001
                        votes.append("disagree")
            s["votes"] = sorted(votes)
            s["round"] = "0"
            if votes and votes.count("disagree") > len(votes) // 2:
                vm.revert(snap)
                s["result_name"] = "MAJORITY_DISAGREE"
            else:
                s["result_name"] = "MAJORITY_AGREE"
            run["steps"].append(s)
            return s

        def read(name, method, args):
            run["reads"][name] = {"method": method, "args": args, "value": w.call(method, *args)}
            return run["reads"][name]["value"]

        def open_round(prefix, cfg, rows):
            step(f"{prefix}.open", "retro-funder", "open_round",
                 [cfg["title"], plan_mod.RUBRIC, cfg["max_nominees"], cfg["degree"], cfg["both_orders"], cfg["seed"],
                  cfg["appeal_window"], cfg["contest_bond"]], value=cfg["pool"])
            rid = [r for r in read(f"{prefix}.rounds", "get_rounds", []) if r["title"] == cfg["title"]][-1]["id"]
            step(f"{prefix}.nominate", "retro-nominator", "nominate_many",
                 [rid, [r["url"] for r in rows], [plan_mod.payee(r["id"]) for r in rows]])
            step(f"{prefix}.close", "retro-funder", "close_nominations", [rid])
            return rid

        run["steps"].append({"name": "deploy", "role": "retro-funder", "tx": "0xrehearsal-deploy",
                             "result_name": "MAJORITY_AGREE", "round": "0", "votes": []})
        study = open_round("study", plan_mod.STUDY, plan_mod.CONTRIB["study"])
        for name, role, method in plan_mod.plan():
            if name.startswith("study.") and method in ("judge", "score"):
                step(name, role, method, [study, int(name.rsplit(".", 1)[1])], judged=True)
            elif method == "appeal":
                run["steps"].append({"name": name, "role": role, "tx": "0xrehearsal-appeal", "result_name": None,
                                     "note": "network appeals do not exist in Direct Mode"})
        control = open_round("control", plan_mod.CONTROL, plan_mod.CONTRIB["controls"])
        for leg in range(plan_mod.CONTROL_LEGS):
            step(f"control.judge.{leg}", "retro-keeper", "judge", [control, leg], judged=True)
        step("study.contest.0", "retro-contester", "contest", [study, 0], value=plan_mod.STUDY["contest_bond"],
             judged=True)
        for prefix, rid in (("study", study), ("control", control)):
            for c in read(f"{prefix}.comparisons.before_retry", "get_comparisons", [rid]):
                if c["state"] == "pending":
                    step(f"{prefix}.judge.{c['leg']}.retry", "retro-keeper", "judge", [rid, c["leg"]], judged=True)
        clock[0] += 400
        n_msgs = len(w.messages)
        for prefix, rid in (("study", study), ("control", control)):
            step(f"{prefix}.settle", "retro-funder", "settle", [rid])
        for prefix, rid in (("study", study), ("control", control)):
            for m in ("get_round", "get_nominees", "get_comparisons", "get_standings"):
                read(f"{prefix}.{m}", m, [rid])
        run["settle_messages"] = w.messages[n_msgs:]
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "run.json"), "w") as f:
        json.dump(run, f, indent=1, default=str)
        f.write("\n")
    print(f"{len(run['steps'])} steps; settle messages: {len(run['settle_messages'])}")


if __name__ == "__main__":
    main()
