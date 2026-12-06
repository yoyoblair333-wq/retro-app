#!/usr/bin/env python3
"""Re-check every claim Retro makes, and recompute every number from data/.

    bash setup_env.sh                                   once: Direct Mode toolchain + GenVM v0.2.16
    RETRO_PY=~/.cache/retro-app/venv/bin/python python3 -I verify.py

The script itself needs only the standard library and runs from a fresh shell. Checks that need
something missing are reported as SKIP with the reason; they never pass without running:
  * the Direct Mode tests need a Python with genlayer-test 0.29.2 (RETRO_PY, else
    ~/.cache/retro-app/venv/bin/python) and GenVM v0.2.16 in ~/.cache/gltest-direct/;
  * the lint check needs `genvm-lint` on PATH;
  * the content re-fetch needs network access to raw.githubusercontent.com (RETRO_OFFLINE=1 skips it);
  * the frontend rebuild needs `node` and frontend/node_modules (`cd frontend && npm ci`);
  * the studionet checks need data/studionet/run.json (written by scripts/run_studionet.py --go);
  * the key scan needs ~/.config/glkit/keys.json (or GLKIT_KEYS).
"""
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "scripts"))
from tools import reference as ref  # noqa: E402
from tools.contract_core import load  # noqa: E402

PREREG_SHA = "78f317c0a792ccf355e83c354fd96f4ac29e4a30319bbba8d95fd3a388c16d29"
DEFAULT_PY = os.path.join(os.path.expanduser("~"), ".cache", "retro-app", "venv", "bin", "python")
PY = os.environ.get("RETRO_PY") or (DEFAULT_PY if os.path.exists(DEFAULT_PY) else sys.executable)
GLTEST_TARBALL = os.path.join(os.path.expanduser("~"), ".cache", "gltest-direct", "genvm-universal-v0.2.16.tar.xz")
KEYS = os.environ.get("GLKIT_KEYS") or os.path.expanduser("~/.config/glkit/keys.json")
MAX_TX = 80
# Wording the repository must not contain, as sha256 of the lowercase word or two-word phrase.
FORBIDDEN = {
    "32e83e92d45d71f69dcf9d214688f0375542108631b45d344e5df2eb91c11566",
    "a39a7ffad4a3013f29da97b84f264337f234c1cf9b3c40c7c30c677a8a18609a",
    "eea82f53ecaed277e542e8a867863be69c50efc4b94dad1f50a33944ca0c2f1f",
    "d4f0bc5a29de06b510f9aa428f1eedba926012b591fef7a518e776a7c9bd1824",
    "8c70b25cbbbe8e7935bbc70516181551934ae5e917b40d25c4a72bbbd865f2e4",
    "c857d09db23e6822e3600bc06ad8d58f92ed62bc8efd81c753f77048662cb97d",
    "c70eca6b0f88f44d81a41311647e50fda1ac454ec04ffd442b0eb4743a993131",
    "60965168ce762e949600281ba6d01fee136e5b6e8257b1f216f9025ed324474c",
    "7d3194f79e645c42e4396dda38be04766810ec6a00d00aced3ffc2a0a1f1a9ef",
    "8316b399af66208937f9fe28d70a160fa0d26060ab53df53cb5ab55c10eb4cfe",
    "7023691fe4775860fd1e99cb7cebe66fb8828d8c7552792d9111bb773a03fefa",
    "3ea125d0bff386e6754b3782b300016fc79a9cf8f8669c0a5c3db64467ddb681",
}
CHAIN_RECORDS = ("data/studionet/", "docs/demo/studionet.json")
CHAIN_ONLY_ALLOWED = {"32e83e92d45d71f69dcf9d214688f0375542108631b45d344e5df2eb91c11566"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache"}

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""))


def skip(name, why):
    results.append((name, None))
    print(f"  [SKIP] {name}: {why}")


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def git(*args):
    p = subprocess.run(["git", "-C", HERE, *args], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


def repo_files():
    for root, dirs, files in os.walk(HERE):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            yield os.path.join(root, f)


def section(title):
    print(f"\n{title}")


def main():
    print("Retro verification")

    section("1. Pre-registration")
    check("PREREG.md sha256 is the recorded value", sha(os.path.join(HERE, "PREREG.md")) == PREREG_SHA, PREREG_SHA[:16])
    if git("rev-parse", "--git-dir") is not None:
        commits = git("log", "--reverse", "--format=%H").split()
        first = commits[0]
        prereg_log = git("log", "--format=%H", "--", "PREREG.md").split()
        check("PREREG.md committed once, in the first commit", prereg_log == [first], first[:8])
        in_first = set(git("ls-tree", "-r", "--name-only", first).split())
        check("no contract, test, frontend or verify.py existed at the pre-registration commit",
              not any(f.startswith(("contracts/", "tests/", "frontend/", "docs/")) or f == "verify.py" for f in in_first),
              ", ".join(sorted(in_first)))
        later = set(git("log", "--format=", "--name-only", f"{first}..HEAD", "--", "tools/reference.py",
                        "data/contributions.json").split())
        check("reference definitions and frozen contributions unchanged since", not later, ", ".join(sorted(later)))
    else:
        skip("git history checks", "not a git checkout")

    section("2. Manifest")
    bad, n = [], 0
    for line in open(os.path.join(HERE, "MANIFEST.sha256")):
        h, p = line.rstrip("\n").split("  ", 1)
        n += 1
        full = os.path.join(HERE, p)
        if not os.path.exists(full) or sha(full) != h:
            bad.append(p)
    check("MANIFEST.sha256 matches every listed file", not bad, f"{n} files" + (f", bad: {bad[:5]}" if bad else ""))

    section("3. The contract's own schedule, fit and payout code (no toolchain needed)")
    core = load()
    text = open(os.path.join(HERE, "PREREG.md")).read()
    block = text.split("The reference schedule is 17 pairs, 34 legs:")[1].split("```")[1]
    study = [tuple(map(int, m)) for m in re.findall(r"\((\d+),(\d+)\)", block)]
    check("contract draws the pre-registered study schedule", core["draw_schedule"](12, 3, 70, True) == study, f"{len(study)} legs")
    check("contract draws the pre-registered control schedule",
          core["draw_schedule"](3, 2, 71, True) == [(2, 1), (1, 2), (0, 2), (2, 0), (1, 0), (0, 1)])
    rng = random.Random(70)
    same = True
    for _ in range(150):
        n_ = rng.randint(2, 30)
        res = [(i, j, 2, 0) if rng.random() < 0.9 else (i, j, 1, 1) for i, j in
               (rng.sample(range(n_), 2) for _ in range(rng.randint(0, 3 * n_)))]
        s = core["fit_strengths"](n_, res)
        pool = rng.randint(1, 10 ** 22)
        same &= s == ref.fit(n_, res) and core["split_pool"](pool, s) == ref.payouts(pool, s)
        same &= core["draw_schedule"](n_, min(6, n_ - 1), pool % 2 ** 64, True) == ref.schedule(n_, min(6, n_ - 1), pool % 2 ** 64, True)
    check("contract fit, payout and schedule equal tools/reference.py on 150 random rounds", same)
    contrib = json.load(open(os.path.join(HERE, "data", "contributions.json")))
    e0 = next(r for r in contrib["controls"] if r["id"] == "E0")
    check("contract fingerprint of the empty page equals the frozen record",
          core["fingerprint"](core["prepare_text"]("")) == e0["fingerprint"], e0["fingerprint"])

    section("4. Direct Mode tests")
    problem = None
    try:
        p = subprocess.run([PY, "-c", "import gltest.direct, pytest, cloudpickle"], capture_output=True, text=True, timeout=120)
        if p.returncode != 0:
            problem = f"genlayer-test 0.29.2 / cloudpickle do not import with {PY}; run setup_env.sh and set RETRO_PY"
    except (OSError, subprocess.TimeoutExpired) as e:
        problem = f"cannot run {PY}: {e}"
    if not problem and not os.path.isfile(GLTEST_TARBALL):
        problem = "GenVM v0.2.16 is not in ~/.cache/gltest-direct/; run setup_env.sh"
    if problem:
        skip("pytest (contract, consensus controls, guards, core)", problem)
    else:
        p = subprocess.run([PY, "-m", "pytest", "-q"], cwd=HERE, capture_output=True, text=True)
        summary = next((ln for ln in reversed((p.stdout + p.stderr).splitlines()) if " passed" in ln or " failed" in ln), "")
        m = re.search(r"(\d+) passed", summary)
        check("pytest: every test passes", p.returncode == 0 and m and int(m.group(1)) >= 30, " ".join(summary.split()))
    if shutil.which("genvm-lint"):
        p = subprocess.run(["genvm-lint", "check", os.path.join(HERE, "contracts", "retro.py")], capture_output=True, text=True)
        check("genvm-lint check passes", p.returncode == 0 and "Lint passed" in p.stdout and "Validation passed" in p.stdout,
              " / ".join(ln.strip() for ln in p.stdout.splitlines() if "passed" in ln or "failed" in ln))
    else:
        skip("genvm-lint check", "genvm-lint is not on PATH")

    section("5. The frozen contributions")
    if os.environ.get("RETRO_OFFLINE"):
        skip("re-fetch the 15 frozen URLs", "RETRO_OFFLINE is set")
    else:
        mism, err = [], None
        for r in contrib["study"] + contrib["controls"]:
            try:
                req = urllib.request.Request(r["url"], headers={"User-Agent": "retro-app/1.0 (verify)"})
                body = urllib.request.urlopen(req, timeout=30).read()
            except Exception as e:  # noqa: BLE001
                err = str(e)[:80]
                break
            t = core["prepare_text"](body.decode("utf-8", "replace"))
            if hashlib.sha256(body).hexdigest() != r["sha256"] or core["fingerprint"](t) != r["fingerprint"]:
                mism.append(r["id"])
        if err:
            skip("re-fetch the 15 frozen URLs", f"network: {err}")
        else:
            check("all 15 URLs still serve the frozen bytes, and the contract's fingerprint matches", not mism, ", ".join(mism))

    import analyze  # noqa: E402
    for name, folder, required in (("rehearsal", "data/rehearsal", True), ("studionet", "data/studionet", False)):
        section(f"6{'a' if required else 'b'}. Saved run: {name}")
        run_path = os.path.join(HERE, folder, "run.json")
        if not os.path.exists(run_path):
            if required:
                check(f"{folder}/run.json exists", False)
            else:
                skip(f"{name} run", "not run yet: data/studionet/run.json is absent (scripts/run_studionet.py --go writes it)")
            continue
        run = json.load(open(run_path))
        fresh = analyze.analyze(run, os.path.join(HERE, folder))
        saved = json.load(open(os.path.join(HERE, folder, "results.json")))
        check(f"{folder}/results.json equals a fresh recomputation from run.json",
              json.loads(json.dumps(fresh, sort_keys=True)) == saved)
        check("fit recomputed from the comparisons equals the contract's own standings", fresh["fit"]["matches_contract_standings"])
        check("payout recomputed from the comparisons equals what the contract paid",
              fresh["fit"]["matches_contract_payouts"] and fresh["fit"]["paid_sum"] == fresh["fit"]["pool"],
              f"{fresh['fit']['paid_sum']} of {fresh['fit']['pool']} wei")
        check(f"transactions within the cap ({MAX_TX})", fresh["transactions"] <= MAX_TX, str(fresh["transactions"]))
        for h in ("H1", "H2", "H3"):
            print(f"         {h}: {fresh[h]['verdict']}")
        print(f"         NC1 identical pair: {fresh['NC1_identical_pair']}  NC2 empty page: {fresh['NC2_empty_page']}")
        if name == "studionet":
            missing = [s["tx"] for s in run["steps"] if s.get("tx") and not os.path.exists(
                os.path.join(HERE, folder, "receipts", s["tx"] + ".json")) and "appealed_tx" not in s]
            check("every studionet transaction has a saved receipt", not missing, f"missing {missing[:3]}" if missing else "")
            pre = json.load(open(os.path.join(HERE, "data", "contributions.json")))
            sm = fresh["settle"]["study.settle"]["external_messages"]
            check("study settle emitted one external value-transfer message per paid nominee",
                  sm == sum(1 for x in fresh["fit"]["payouts"] if x > 0), f"{sm} messages")
            check("the run nominated exactly the frozen URLs, in order",
                  next(s for s in run["steps"] if s["name"] == "study.nominate")["args"][1] == [r["url"] for r in pre["study"]])
        demo = os.path.join(HERE, "docs", "demo", f"{name}.json")
        if os.path.exists(demo):
            tmp = tempfile.mkdtemp()
            try:
                import export_saved
                reads = {k: v["value"] for k, v in run["reads"].items()}
                rebuilt = {"rounds": sorted((reads[f"{p}.get_round"] for p in ("study", "control") if f"{p}.get_round" in reads),
                                            key=lambda r: r["id"])}
                d = json.load(open(demo))
                check(f"docs/demo/{name}.json shows the same rounds as the run",
                      d["rounds"] == export_saved.js_safe(rebuilt["rounds"]))
            finally:
                shutil.rmtree(tmp)

    section("7. Frontend")
    fe = os.path.join(HERE, "frontend")
    if shutil.which("node") and os.path.isdir(os.path.join(fe, "node_modules")):
        tmp = tempfile.mkdtemp()
        try:
            p = subprocess.run(["node", "build.mjs"], cwd=fe, env=dict(os.environ, RETRO_OUT=tmp), capture_output=True, text=True)
            same = p.returncode == 0 and all(sha(os.path.join(tmp, f)) == sha(os.path.join(HERE, "docs", f))
                                             for f in ("app.js", "index.html", "style.css"))
            check("docs/ is exactly what `npm run build` produces", same)
        finally:
            shutil.rmtree(tmp)
        p = subprocess.run(["node", "--test", "test/format.test.mjs"], cwd=fe, capture_output=True, text=True)
        check("frontend unit tests pass", p.returncode == 0, next((ln for ln in p.stdout.splitlines() if ln.startswith("# pass")), ""))
    else:
        skip("frontend rebuild and unit tests", "needs node and frontend/node_modules (cd frontend && npm ci)")

    section("8. Hygiene")
    hits = []
    for p in repo_files():
        if p.endswith("MANIFEST.sha256"):
            continue
        try:
            t = open(p, encoding="utf-8").read().lower()
        except UnicodeDecodeError:
            continue
        words = re.findall(r"[a-z]+(?:-[a-z]+)?", t)
        grams = words + [f"{a} {b}" for a, b in zip(words, words[1:])]
        rel = os.path.relpath(p, HERE)
        # Verbatim chain records keep the validators' own reasons. Two of them describe a judged
        # partner page by a two-letter abbreviation from the hashed list; that one entry is allowed
        # in chain records only, so the records stay exactly as the chain returned them.
        allowed = CHAIN_ONLY_ALLOWED if rel.startswith(CHAIN_RECORDS) else set()
        if any(h in FORBIDDEN and h not in allowed for h in (hashlib.sha256(g.encode()).hexdigest() for g in set(grams))):
            hits.append(rel)
    check("no wording from the hashed list in any file (this one included; chain records: see CHAIN_ONLY_ALLOWED)",
          not hits, ", ".join(hits[:5]))
    nodecfg = [os.path.relpath(p, HERE) for p in repo_files() if p.endswith((".json", ".jsonl"))
               and "node_config" in open(p, errors="ignore").read()]
    check("no validator node_config block in saved records", not nodecfg, ", ".join(nodecfg[:5]))
    if os.path.exists(KEYS):
        secrets = set()
        for v in json.load(open(KEYS)).values():
            if isinstance(v, str) and len(v) >= 32:
                secrets |= {v.lower(), v.lower().removeprefix("0x")}
        found = 0
        for p in repo_files():
            try:
                t = open(p, errors="ignore").read().lower()
            except OSError:
                continue
            found += sum(1 for s in secrets if s in t)
        check("no stored private key appears in any file", found == 0, f"{len(secrets) // 2} keys checked, {found} found")
    else:
        skip("private key scan", f"{KEYS} is absent")

    passed = sum(1 for _, ok in results if ok)
    failed = sum(1 for _, ok in results if ok is False)
    skipped = sum(1 for _, ok in results if ok is None)
    print(f"\n{passed}/{passed + failed} checks pass" + (f" ({skipped} skipped)" if skipped else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
