"""Load the pure helpers from contracts/retro.py without the GenLayer runtime.

The deployed contract is one file, so its schedule, fit, payout, text and fingerprint helpers
live inside it. This module reads that file, keeps only the top-level constants, the
_SplitMix64 class and the pure functions named below, and runs them in a fresh namespace.
tests/test_core.py and verify.py use it to check the contract's own code against
tools/reference.py and to recompute every number from data/.
"""
import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTRACT = os.path.join(ROOT, "contracts", "retro.py")
NAMES = {"_SplitMix64", "draw_schedule", "fit_strengths", "split_pool", "prepare_text", "fingerprint",
         "pair_prompt", "score_prompt", "_shown"}


def load(path=CONTRACT):
    tree = ast.parse(open(path).read(), path)
    keep = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and all(isinstance(t, (ast.Name, ast.Tuple)) for t in node.targets):
            names = [n.id for t in node.targets for n in (t.elts if isinstance(t, ast.Tuple) else [t])]
            if all(n.isupper() or n == "_MASK64" for n in names):
                keep.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in NAMES:
            keep.append(node)
    ns = {}
    exec(compile(ast.Module(body=keep, type_ignores=[]), path, "exec"), ns)
    missing = NAMES - set(ns)
    if missing:
        raise RuntimeError(f"contract is missing {sorted(missing)}")
    return ns
