#!/usr/bin/env python3
"""The pre-registered studionet run (PREREG.md section 7). Resumable; never sends without --go.

    python3 -m venv ~/.cache/retro-app/glpy && ~/.cache/retro-app/glpy/bin/pip install genlayer-py==0.19.2
    ~/.cache/retro-app/glpy/bin/python scripts/run_studionet.py --plan     # print the plan, send nothing
    ~/.cache/retro-app/glpy/bin/python scripts/run_studionet.py --go       # run (or resume) it

Rules:
  * at most MAX_TX (80) transactions, deploy included, counted before each send; 63 are planned;
  * every hash is written to data/studionet/run.json the moment it is known, and a step that has a
    hash is only ever looked up again, never re-sent;
  * at most 20 HTTP requests a minute to the RPC;
  * one throw-away key per role (retro-funder, retro-nominator, retro-keeper, retro-contester) in
    ~/.config/glkit/keys.json, outside the repository, created under a lock and never printed;
  * receipts are saved to data/studionet/receipts/ with every validator node_config block removed.
"""
import argparse
import fcntl
import hashlib
import json
import os
import sys
import threading
import time
import types
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "studionet")
RUN = os.path.join(OUT, "run.json")
RECEIPTS = os.path.join(OUT, "receipts")
KEYS = os.environ.get("GLKIT_KEYS") or os.path.expanduser("~/.config/glkit/keys.json")
RPC = "https://studio.genlayer.com/api"
UA = "retro-app/1.0 (study run)"
MAX_TX, PER_MIN = 80, 20
GEN = 10 ** 18

CONTRIB = json.load(open(os.path.join(ROOT, "data", "contributions.json")))
RUBRIC = open(os.path.join(ROOT, "PREREG.md")).read().split("## 2. The rubric (frozen)")[1].split("## 3.")[0]
RUBRIC = " ".join(line.lstrip("> ").strip() for line in RUBRIC.strip().splitlines())
STUDY = dict(title="GenLayer newcomer docs, study round", pool=5 * GEN, max_nominees=12, degree=3,
             both_orders=True, seed=70, appeal_window=300, contest_bond=GEN // 10)
CONTROL = dict(title="Retro controls: identical pair and empty page", pool=3 * GEN // 10, max_nominees=3,
               degree=2, both_orders=True, seed=71, appeal_window=300, contest_bond=GEN // 10)
STUDY_LEGS, CONTROL_LEGS = 34, 6
CONTEST_LEG = 0          # PREREG section 7: the contest is of study leg 0
APPEAL_LEG = 1           # and the network appeal of study leg 1


def payee(cid):
    """A fixed address nobody holds a key for: the demo pool is studionet GEN only."""
    return "0x" + hashlib.sha256(b"retro-app demo payee " + cid.encode()).digest()[:20].hex()


def plan():
    """Every planned transaction in order: (step name, role, method, args builder)."""
    steps = [("deploy", "retro-funder", None)]
    steps += [("study.open", "retro-funder", "open_round"), ("study.nominate", "retro-nominator", "nominate_many"),
              ("study.close", "retro-funder", "close_nominations")]
    s = 0
    for leg in range(STUDY_LEGS):                 # one score after every third leg, so both arms share the hours
        steps.append((f"study.judge.{leg}", "retro-keeper", "judge"))
        if leg == APPEAL_LEG:
            steps.append((f"study.appeal.{leg}", "retro-contester", "appeal"))
        if leg % 3 == 2 and s < 12:
            steps.append((f"study.score.{s}", "retro-keeper", "score"))
            s += 1
    while s < 12:
        steps.append((f"study.score.{s}", "retro-keeper", "score"))
        s += 1
    steps += [("control.open", "retro-funder", "open_round"), ("control.nominate", "retro-nominator", "nominate_many"),
              ("control.close", "retro-funder", "close_nominations")]
    steps += [(f"control.judge.{leg}", "retro-keeper", "judge") for leg in range(CONTROL_LEGS)]
    steps += [(f"study.contest.{CONTEST_LEG}", "retro-contester", "contest"),
              ("study.settle", "retro-funder", "settle"), ("control.settle", "retro-funder", "settle")]
    return steps


def scrub(x):
    if isinstance(x, dict):
        return {k: scrub(v) for k, v in x.items() if k != "node_config"}
    if isinstance(x, list):
        return [scrub(v) for v in x]
    return x


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Bucket:
    def __init__(self, per_min):
        self.per_min, self.times, self.lock = per_min, [], threading.Lock()

    def take(self):
        while True:
            with self.lock:
                t = time.time()
                self.times = [x for x in self.times if t - x < 60]
                if len(self.times) < self.per_min:
                    self.times.append(t)
                    return
                wait = 60.5 - (t - self.times[0])
            time.sleep(wait)


def key_for(role):
    if not role.startswith("retro-"):
        raise SystemExit("this run only uses retro-* key roles")
    from eth_account import Account
    os.makedirs(os.path.dirname(KEYS), exist_ok=True)
    with open(KEYS + ".lock", "a") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            keys = json.load(open(KEYS)) if os.path.exists(KEYS) else {}
            if role not in keys:
                keys[role] = Account.create().key.hex()
                tmp = KEYS + ".tmp"
                with open(tmp, "w") as f:
                    json.dump(keys, f)
                os.chmod(tmp, 0o600)
                os.replace(tmp, KEYS)
            return keys[role]
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def retry(fn, tries=5):
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            print("  retry:", str(e)[:140], flush=True)
            time.sleep(8 * (i + 1))


class Runner:
    def __init__(self):
        import requests
        import genlayer_py.provider.provider as prov
        from genlayer_py import create_account, create_client
        from genlayer_py.chains import studionet
        bucket = Bucket(PER_MIN)

        def _post(url, **kw):
            bucket.take()
            h = dict(kw.pop("headers", None) or {})
            h["User-Agent"] = UA
            h.setdefault("Content-Type", "application/json")
            return requests.post(url, headers=h, timeout=kw.pop("timeout", 90), **kw)
        prov.requests = types.SimpleNamespace(post=_post, exceptions=requests.exceptions)
        os.makedirs(RECEIPTS, exist_ok=True)
        self.d = json.load(open(RUN)) if os.path.exists(RUN) else {
            "network": "studionet", "rpc": RPC, "genlayer_py": "0.19.2", "max_tx": MAX_TX, "steps": [], "reads": {}}
        self.acct = {r: create_account(key_for(r)) for r in
                     ("retro-funder", "retro-nominator", "retro-keeper", "retro-contester")}
        self.c = create_client(chain=studionet, endpoint=RPC, account=self.acct["retro-funder"])
        senders = self.d.setdefault("senders", {})
        for role, a in self.acct.items():
            if senders.get(role) != a.address:
                try:
                    self.c.fund_account(a.address, 100 * GEN)
                except Exception as e:  # noqa: BLE001
                    print("fund:", str(e)[:100])
                senders[role] = a.address
        self.save()

    def save(self):
        tmp = RUN + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.d, f, indent=1)
        os.replace(tmp, RUN)

    def step(self, name):
        return next((s for s in self.d["steps"] if s["name"] == name), None)

    def sent(self):
        return len(self.d["steps"])

    def receipt(self, s):
        r = dict(retry(lambda: self.c.wait_for_transaction_receipt(
            transaction_hash=s["tx"], wait_until="decided", interval=5000, retries=200)))
        r = scrub(json.loads(json.dumps(r, default=str)))
        with open(os.path.join(RECEIPTS, s["tx"] + ".json"), "w") as f:
            json.dump(r, f, indent=1, sort_keys=True)
        cd = r.get("consensus_data") or {}
        leader = cd.get("leader_receipt")
        leader = leader[0] if isinstance(leader, list) and leader else leader or {}
        lr = r.get("last_round") or {}
        s.update({"result_name": r.get("result_name"), "execution": str(leader.get("execution_result")),
                  "round": lr.get("round"), "votes": sorted(str(v) for v in (cd.get("votes") or {}).values()),
                  "decided_at": now()})
        res = leader.get("result") or {}
        payload = res.get("payload") if isinstance(res, dict) else None
        s["returned"] = str(payload.get("readable") if isinstance(payload, dict) else payload)[:600]
        if s["name"] == "deploy":
            s["address"] = (r.get("data") or {}).get("contract_address") or r.get("recipient") or r.get("to_address")
        self.save()
        print(f"{s['name']:<22} {s['result_name']} {s['execution']} round={s['round']} {s['votes']} {s['returned'][:80]}",
              flush=True)
        return s

    def send(self, name, role, fn, extra=None, messages=False):
        s = self.step(name)
        if s and s.get("result_name"):
            return s
        if not s:
            if self.sent() >= MAX_TX:
                raise SystemExit(f"transaction cap {MAX_TX} reached before {name}")
            h = fn(self.acct[role])
            h = h if isinstance(h, str) else h.hex()
            s = {"name": name, "role": role, "tx": h, "sent_at": now(), **(extra or {})}
            self.d["steps"].append(s)
            self.save()                                   # the hash is on disk before any wait
        return self.receipt(s)

    def write(self, name, role, method, args, value=0, messages=False):
        addr = self.d["contract"]

        def go(acct):
            if messages:
                fees = retry(lambda: self.c.estimate_transaction_fees_for_write(
                    address=addr, function_name=method, account=acct, args=args, value=value))
            else:
                fees = retry(lambda: self.c.estimate_transaction_fees())
            return self.c.write_contract(address=addr, function_name=method, account=acct, args=args,
                                         value=value, fees=fees)
        return self.send(name, role, go, {"method": method, "args": args, "value": value})

    def read(self, name, method, args):
        v = retry(lambda: self.c.read_contract(address=self.d["contract"], function_name=method, args=args), tries=3)
        v = json.loads(json.dumps(v, default=str))
        self.d["reads"][name] = {"at": now(), "method": method, "args": args, "value": v}
        self.save()
        return v

    def appeal(self, name, leg_step):
        s = self.step(name)
        if s and s.get("result_name"):
            return s
        if not s:
            if self.sent() >= MAX_TX:
                raise SystemExit(f"transaction cap {MAX_TX} reached before {name}")
            target = self.step(leg_step)["tx"]
            if not retry(lambda: self.c.can_appeal(transaction_id=target), tries=3):
                # Studionet answered CanNotAppeal for this decided comparison. The first attempt (before
                # this check existed) sent one appeal that reverted on the EVM side: it is recorded here.
                s = {"name": name, "role": "retro-contester", "tx": None, "appealed_tx": target,
                     "result_name": "NOT_APPEALABLE", "can_appeal": False, "sent_at": now(),
                     "reverted_evm_tx": "0xd63b37d8c7fb8860d65683c46af00f061c76ec50b80963c05867b76370e30e8d",
                     "error": "Appeal reverted: CanNotAppeal (gen_estimateLatestAppealCharge also refused)"}
                self.d["steps"].append(s)
                self.save()
                print(f"{name:<22} not appealable (CanNotAppeal); recorded", flush=True)
                return s
            try:
                q = retry(lambda: self.c.get_appeal_quote(transaction_id=target), tries=3)
            except Exception as e:  # noqa: BLE001
                q = {"error": str(e)[:200]}
            value = int(q["total"]) if "total" in q else 10 ** 6
            did = int(q["decision_id"]) if "decision_id" in q else None
            h = self.c.appeal_transaction(transaction_id=target, account=self.acct["retro-contester"], value=value,
                                          expected_decision_id=did)
            h = h if isinstance(h, str) else h.hex()
            s = {"name": name, "role": "retro-contester", "tx": h, "appealed_tx": target, "value": value,
                 "quote": q, "sent_at": now()}
            self.d["steps"].append(s)
            self.save()
        # the appealed comparison is looked up again once it is decided after the appeal
        time.sleep(20)
        r = dict(retry(lambda: self.c.wait_for_transaction_receipt(
            transaction_hash=s["appealed_tx"], wait_until="decided", interval=5000, retries=200)))
        r = scrub(json.loads(json.dumps(r, default=str)))
        with open(os.path.join(RECEIPTS, s["appealed_tx"] + ".after_appeal.json"), "w") as f:
            json.dump(r, f, indent=1, sort_keys=True)
        s["result_name"] = r.get("result_name")
        s["after"] = {"result_name": r.get("result_name"), "round": (r.get("last_round") or {}).get("round"),
                      "appealed": r.get("appealed"), "appeal_failed": r.get("appeal_failed")}
        self.save()
        print(f"{name:<22} {s['after']}", flush=True)
        return s


def run():
    R = Runner()
    if "contract" not in R.d:
        src = open(os.path.join(ROOT, "contracts", "retro.py")).read()
        s = R.send("deploy", "retro-funder", lambda a: R.c.deploy_contract(
            code=src, account=a, args=[], fees=R.c.estimate_transaction_fees()),
            {"source_sha256": hashlib.sha256(src.encode()).hexdigest()})
        if not s.get("address"):
            raise SystemExit("deploy did not return an address")
        R.d["contract"] = s["address"]
        R.save()

    def open_round(prefix, cfg, rows):
        s = R.write(f"{prefix}.open", "retro-funder", "open_round",
                    [cfg["title"], RUBRIC, cfg["max_nominees"], cfg["degree"], cfg["both_orders"], cfg["seed"],
                     cfg["appeal_window"], cfg["contest_bond"]], value=cfg["pool"])
        rid = R.d.setdefault("round_ids", {}).get(prefix)
        if rid is None:
            mine = [r for r in R.read(f"{prefix}.rounds", "get_rounds", []) if r["title"] == cfg["title"]]
            rid = R.d["round_ids"][prefix] = int(mine[-1]["id"])
            R.save()
        R.write(f"{prefix}.nominate", "retro-nominator", "nominate_many",
                [rid, [r["url"] for r in rows], [payee(r["id"]) for r in rows]])
        R.write(f"{prefix}.close", "retro-funder", "close_nominations", [rid])
        return rid

    study = open_round("study", STUDY, CONTRIB["study"])
    for name, role, method in plan():
        if not name.startswith("study.") or method not in ("judge", "score", "appeal"):
            continue
        idx = int(name.rsplit(".", 1)[1])
        if method == "appeal":
            R.appeal(name, f"study.judge.{idx}")
        else:
            R.write(name, role, method, [study, idx])
    control = open_round("control", CONTROL, CONTRIB["controls"])
    for leg in range(CONTROL_LEGS):
        R.write(f"control.judge.{leg}", "retro-keeper", "judge", [control, leg])
    R.write(f"study.contest.{CONTEST_LEG}", "retro-contester", "contest", [study, CONTEST_LEG],
            value=STUDY["contest_bond"], messages=True)
    # one retry for any comparison still pending, so the round can settle (PREREG section 6)
    for prefix, rid in (("study", study), ("control", control)):
        for c in R.read(f"{prefix}.comparisons.before_retry", "get_comparisons", [rid]):
            if c["state"] == "pending":
                R.write(f"{prefix}.judge.{c['leg']}.retry", "retro-keeper", "judge", [rid, c["leg"]])
    wait = max(STUDY["appeal_window"], CONTROL["appeal_window"]) + 30
    print(f"waiting {wait}s for the appeal windows", flush=True)
    if not R.step("study.settle"):
        time.sleep(wait)
    for prefix, rid in (("study", study), ("control", control)):
        R.write(f"{prefix}.settle", "retro-funder", "settle", [rid], messages=True)
    for prefix, rid in (("study", study), ("control", control)):
        for m in ("get_round", "get_nominees", "get_comparisons", "get_standings"):
            R.read(f"{prefix}.{m}", m, [rid])
    R.d["finished_at"] = now()
    R.save()
    print(f"done: {R.sent()} transactions (cap {MAX_TX})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--go", action="store_true", help="send transactions to studionet")
    ap.add_argument("--plan", action="store_true", help="print the plan and exit")
    a = ap.parse_args()
    steps = plan()
    if a.plan or not a.go:
        for i, (name, role, method) in enumerate(steps, 1):
            print(f"{i:>3} {name:<22} {role:<16} {method or 'deploy'}")
        print(f"{len(steps)} planned transactions, cap {MAX_TX}")
        if not a.go:
            print("nothing sent (pass --go to run)")
        return
    assert len(steps) <= MAX_TX
    run()


if __name__ == "__main__":
    sys.exit(main())
