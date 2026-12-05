import { test } from "node:test";
import assert from "node:assert/strict";
import { gen, toWei, label } from "../src/format.js";
import { pairStates } from "../src/graph.js";

test("amounts round-trip between GEN text and wei", () => {
  assert.equal(toWei("1"), 10n ** 18n);
  assert.equal(toWei("0.1"), 10n ** 17n);
  assert.equal(gen("5100000000000000000"), "5.1");
  assert.equal(gen(12164962913246269n), "0.0121");
  assert.throws(() => toWei("1e3"));
});

test("raw GitHub URLs get a short label", () => {
  assert.equal(label("https://raw.githubusercontent.com/genlayerlabs/genlayer-docs/a171ba9e26f3/pages/a/b/c.mdx"),
    "genlayer-docs@a171ba9: b/c.mdx");
  assert.equal(label("https://docs.example.org/x/y/z"), "docs.example.org/…/y/z");
});

test("pair states: agreeing legs, disagreeing legs, contest splits, waiting", () => {
  const legs = [
    { a: 0, b: 1, state: "decided", winner: "A" }, { a: 1, b: 0, state: "decided", winner: "B" },
    { a: 1, b: 2, state: "decided", winner: "A" }, { a: 2, b: 1, state: "decided", winner: "A" },
    { a: 2, b: 3, state: "split", winner: "A" }, { a: 3, b: 2, state: "decided", winner: "B" },
    { a: 3, b: 0, state: "pending", winner: "" }, { a: 0, b: 3, state: "pending", winner: "" },
  ];
  const kinds = Object.fromEntries(pairStates(legs).map((p) => [`${p.lo}-${p.hi}`, [p.kind, p.winner]]));
  assert.deepEqual(kinds, { "0-1": ["decided", 0], "1-2": ["split", null], "2-3": ["split", null], "0-3": ["pending", null] });
});
