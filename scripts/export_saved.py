#!/usr/bin/env python3
"""Write a saved run as a read-only demo for the page: docs/demo/<name>.json.

    python3 scripts/export_saved.py data/rehearsal rehearsal "Local rehearsal (synthetic pages, simulated jury)"
    python3 scripts/export_saved.py data/studionet studionet "Studionet study run"

Integers too large for JavaScript numbers are written as strings, as genlayer-js returns them.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def js_safe(x):
    if isinstance(x, bool):
        return x
    if isinstance(x, int):
        return x if abs(x) <= 2 ** 53 - 1 else str(x)
    if isinstance(x, list):
        return [js_safe(v) for v in x]
    if isinstance(x, dict):
        return {k: js_safe(v) for k, v in x.items()}
    return x


def main():
    folder, name, label = sys.argv[1], sys.argv[2], sys.argv[3]
    run = json.load(open(os.path.join(folder, "run.json")))
    reads = {k: v["value"] for k, v in run["reads"].items()}
    out = {"label": label, "contract": run.get("contract"), "rounds": [], "round": {}}
    for prefix in ("study", "control"):
        if f"{prefix}.get_round" not in reads:
            continue
        r = reads[f"{prefix}.get_round"]
        out["rounds"].append(r)
        out["round"][str(r["id"])] = {"round": r, "nominees": reads[f"{prefix}.get_nominees"],
                                      "comparisons": reads[f"{prefix}.get_comparisons"],
                                      "standings": reads[f"{prefix}.get_standings"]}
    out["rounds"].sort(key=lambda r: r["id"])
    os.makedirs(os.path.join(ROOT, "docs", "demo"), exist_ok=True)
    with open(os.path.join(ROOT, "docs", "demo", f"{name}.json"), "w") as f:
        json.dump(js_safe(out), f, indent=1)
        f.write("\n")
    print("wrote docs/demo/%s.json" % name)


if __name__ == "__main__":
    main()
