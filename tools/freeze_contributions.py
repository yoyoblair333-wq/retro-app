#!/usr/bin/env python3
"""Fetch the study's contributions once and record what they contain.

    python3 tools/freeze_contributions.py            # writes data/contributions.json

Run once, before PREREG.md was committed. Every URL is a file at a fixed commit on
raw.githubusercontent.com, so its bytes cannot change. The record keeps the URL, the
byte length, the sha256 of the bytes and the fingerprint the contract computes over the
text it sends to the model (the first 6000 characters, FNV-1a 32-bit). The contribution
text itself is not stored in this repository.
"""
import hashlib
import json
import os
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_CHARS = 6000


def prepare_text(raw):
    """PREREG section 4: the text the model sees for one contribution."""
    return raw.replace("\r\n", "\n").strip()[:MAX_CHARS]


def fingerprint(text):
    """PREREG section 4: FNV-1a 32-bit over the UTF-8 bytes, 8 hex digits."""
    h = 0x811C9DC5
    for byte in text.encode("utf-8"):
        h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"

RAW = "https://raw.githubusercontent.com/genlayerlabs/genlayer-docs/{commit}/{path}"
DOCS = "a171ba9e26f3210f72cc38c4e4e29db06c4fd519"   # genlayer-docs pin used across the kit
HEAD = "264e880c4b432e29166db62d8d6d6266b65ebfd5"   # a later commit, same bytes for the identical-pair control

STUDY = [
    # id, kind, commit, path, pull request that added the file (None for a docs page)
    ("C01", "docs page", DOCS, "pages/developers/intelligent-contracts/first-intelligent-contract.mdx", None),
    ("C02", "docs page", DOCS, "pages/developers/intelligent-contracts/testing.mdx", None),
    ("C03", "docs page", DOCS, "pages/developers/intelligent-contracts/features/value-transfers.mdx", None),
    ("C04", "docs page", DOCS, "pages/developers/intelligent-contracts/examples/llm-hello-world.mdx", None),
    ("C05", "docs page", DOCS, "pages/developers/intelligent-contracts/features/random.mdx", None),
    ("C06", "docs page", DOCS, "pages/understand-genlayer-protocol/core-concepts/optimistic-democracy/unstaking.mdx", None),
    ("C07", "pull request", "5a87a112900d92b4e35f1b2927cd60c0ff9c2b6d", "pages/developers/staking-guide.mdx", 309),
    ("C08", "pull request", "5934368499bfa5dcffbf00afdf219de656bfbf1f", "pages/developers/intelligent-contracts/types/dataclasses.mdx", 273),
    ("C09", "pull request", "b20fbc25dd9d114694de274361603cb285f1e033", "pages/api-references/genlayer-node/gen/gen_estimateGas.mdx", 705),
    ("C10", "pull request", "470c323ec7b5654fa2b10230b9979d4e07c6b0fd", "content/validators/changelog/v0.6.1.mdx", 1000),
    ("C11", "pull request", "b4f18e68df7b4bb73f8c76607d6f72a4fdb86e19", "pages/validators/system-requirements.mdx", 329),
    ("C12", "pull request", "a7a793142d4d4f3061a404712da42f54aa3c819d", "pages/partners/comput3.mdx", 236),
]
CONTROLS = [
    ("X1", "control: identical pair, first copy", DOCS, "pages/developers/intelligent-contracts/features/value-transfers.mdx", None),
    ("X2", "control: identical pair, second copy", HEAD, "pages/developers/intelligent-contracts/features/value-transfers.mdx", None),
    ("E0", "control: empty page", DOCS, "pages/contributors.cmdx", None),
]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "retro-app/1.0 (freeze)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, r.read()


def record(row):
    cid, kind, commit, path, pr = row
    url = RAW.format(commit=commit, path=path)
    status, body = fetch(url)
    text = prepare_text(body.decode("utf-8", "replace"))
    return {"id": cid, "kind": kind, "url": url, "pull_request": pr, "http_status": status,
            "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(),
            "prompt_chars": len(text), "fingerprint": fingerprint(text)}


def main():
    out = {"note": "Frozen before any run. Text is not stored; recompute with this script.",
           "study": [record(r) for r in STUDY], "controls": [record(r) for r in CONTROLS]}
    with open(os.path.join(HERE, "data", "contributions.json"), "w") as f:
        json.dump(out, f, indent=1)
        f.write("\n")
    for r in out["study"] + out["controls"]:
        print(r["id"], r["http_status"], r["bytes"], r["sha256"][:12], r["fingerprint"])


if __name__ == "__main__":
    main()
