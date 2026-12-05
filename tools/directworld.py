"""A Direct Mode world for Retro: the deployed contract plus fake pages, a fake judge and a
record of every value-transfer message. Used by the tests (tests/conftest.py) and by the local
rehearsal of the studionet plan (scripts/rehearse_local.py).

* pages: URL -> text (or an HTTP status), served to gl.nondet.web.get and web.render;
* model: a stand-in for the judge. By default it reads the contributions out of the prompt and
  prefers the one with the higher "quality" (a number written in the page as `quality: N`),
  picking A on a tie, which is the position bias of a weak judge;
* messages: every value-transfer message the contract emits (in Direct Mode nothing moves, so
  callers read the messages instead).
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTRACT = os.path.join(ROOT, "contracts", "retro.py")

# The contract pins runner py-genlayer:1jb45aa8..., which ships in GenVM v0.2.16. genlayer-test
# picks the newest release in ~/.cache/gltest-direct/, so this always asks for v0.2.16.
try:
    from gltest.direct import sdk_loader as _sdk_loader
    _sdk_loader.list_cached_versions = lambda: ["v0.2.16"]
except ImportError:  # pragma: no cover - verify.py reports a missing toolchain as SKIP
    pass

QUALITY = re.compile(r"quality:\s*(\d+)")
BLOCK = re.compile(r"<contribution(?:_([AB]))?>\n(.*?)\n</contribution(?:_[AB])?>", re.S)


def quality(text):
    m = QUALITY.search(text)
    return int(m.group(1)) if m else 0


class World:
    def __init__(self, vm):
        self.vm = vm
        self.pages = {}
        self.messages = []
        self.prompts = []
        self.model = self.quality_model
        vm._match_web_mock = self._web
        vm._match_llm_mock = self._llm
        vm._gl_call_hook = self._hook
        vm.check_pickling = True
        vm.warp("2026-12-05T10:00:00Z")
        vm.sender = b"\xf1" * 20
        from gltest.direct.loader import deploy_contract
        self.c = deploy_contract(CONTRACT, vm)
        from genlayer.py.types import Address  # importable once the runner is loaded
        self.Address = Address
        self.funder = Address(b"\xf1" * 20)
        self.alice = Address(b"\xa1" * 20)
        self.bob = Address(b"\xb2" * 20)

    # fakes
    def _web(self, url, method="GET"):
        if url not in self.pages:
            return {"status": 404, "body": "not found"}
        v = self.pages[url]
        return {"status": v, "body": ""} if isinstance(v, int) else {"status": 200, "body": v}

    def _llm(self, prompt):
        self.prompts.append(prompt)
        return json.dumps(self.model(prompt))

    def _hook(self, vm, request):
        for kind in ("EthSend", "PostMessage"):
            if kind in request:
                d = request[kind]
                addr = d.get("address")
                self.messages.append({"kind": kind, "to": addr.as_hex if hasattr(addr, "as_hex") else str(addr),
                                      "value": int(d.get("value", 0))})
        return None

    @staticmethod
    def blocks(prompt):
        return {(k or "ONE"): v for k, v in BLOCK.findall(prompt)}

    def quality_model(self, prompt):
        b = self.blocks(prompt)
        if "A" in b:
            qa, qb = quality(b["A"]), quality(b["B"])
            return {"winner": "B" if qb > qa else "A", "reason": f"quality {qa} against {qb}"}
        return {"score": max(1, min(10, quality(b["ONE"]))), "reason": "by quality"}

    # calls
    def call(self, method, *args, sender=None, value=0):
        self.vm.sender = sender or self.funder
        self.vm.value = value
        try:
            return getattr(self.c, method)(*args)
        finally:
            self.vm.value = 0

    def reverts(self, message, method, *args, **kw):
        with self.vm.expect_revert(message):
            self.call(method, *args, **kw)

    def at(self, iso):
        self.vm.warp(iso)

    def open_round(self, pool=10 ** 18, n_max=12, degree=3, both=True, seed=70, window=600, bond=10 ** 16,
                   rubric="Fund the most useful page."):
        return self.call("open_round", "Demo", rubric, n_max, degree, both, seed, window, bond, value=pool)

    def add_pages(self, rid, qualities, prefix="https://raw.githubusercontent.com/o/r/c/p"):
        urls, payees = [], []
        for i, q in enumerate(qualities):
            url = f"{prefix}{i}.md"
            self.pages[url] = f"Page {i}\nquality: {q}\n" + "text " * 20
            urls.append(url)
            payees.append("0x" + f"{i + 1:02x}" * 20)
        self.call("nominate_many", rid, urls, payees, sender=self.alice)
        return urls, payees
