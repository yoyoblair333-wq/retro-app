"""A whole round in Direct Mode: open, nominate, close, judge every leg, contest, settle, pay."""
from tools import reference as ref

POOL = 10 ** 18


def judge_all(world, rid):
    for c in world.call("get_comparisons", rid):
        if c["state"] == "pending":
            world.call("judge", rid, c["leg"], sender=world.bob)


def test_full_round_pays_the_pool_in_proportion(world):
    rid = world.open_round(pool=POOL)
    qualities = [5, 1, 9, 3, 7, 2, 8, 4, 6, 10, 0, 5]
    urls, payees = world.add_pages(rid, qualities)
    assert world.call("close_nominations", rid) == 34
    legs = [(c["a"], c["b"]) for c in world.call("get_comparisons", rid)]
    assert legs == ref.schedule(12, 3, 70, True)          # the contract draws the pre-registered schedule
    judge_all(world, rid)
    comps = world.call("get_comparisons", rid)
    assert all(c["state"] == "decided" and c["reason"] for c in comps)
    # the fake judge prefers higher quality, so a nominee's results follow quality
    results = []
    for c in comps:
        w, l = (c["a"], c["b"]) if c["winner"] == "A" else (c["b"], c["a"])
        assert qualities[w] >= qualities[l]
        results.append((w, l, 2, 0))
    st = world.call("get_standings", rid)
    assert st["strengths"] == ref.fit(12, results)
    world.reverts("appeal window still open", "settle", rid, sender=world.bob)
    world.at("2026-12-05T10:10:00Z")
    pay = world.call("settle", rid, sender=world.bob)
    assert pay == ref.payouts(POOL, ref.fit(12, results)) and sum(pay) == POOL
    assert pay.index(max(pay)) == qualities.index(10)
    sent = {m["to"].lower(): m["value"] for m in world.messages}
    assert len(world.messages) == sum(1 for p in pay if p > 0)
    for p, amt in zip(payees, pay):
        assert sent.get(p.lower(), 0) == amt
    assert all(m["kind"] == "EthSend" for m in world.messages)   # accounts are paid by external message
    assert world.call("get_round", rid)["phase"] == "settled"
    assert [n["payout"] for n in world.call("get_nominees", rid)] == pay
    world.reverts("round is not being judged", "judge", rid, 0)


def test_identical_pair_splits_and_empty_page_loses(world):
    """Local versions of NC1 and NC2 with the weak fake judge (ties go to A)."""
    rid = world.open_round(n_max=3, degree=2, seed=71)
    same = "quality: 6\nsame text"
    world.pages.update({"https://raw.githubusercontent.com/x/1/p.md": same,
                        "https://raw.githubusercontent.com/x/2/p.md": same,
                        "https://raw.githubusercontent.com/x/1/e.md": ""})
    world.call("nominate_many", rid, list(world.pages), ["0x" + "01" * 20, "0x" + "02" * 20, "0x" + "03" * 20])
    world.call("close_nominations", rid)
    judge_all(world, rid)
    comps = world.call("get_comparisons", rid)
    wins = [0, 0, 0]
    for c in comps:
        wins[c["a"] if c["winner"] == "A" else c["b"]] += 1
    pair01 = [c for c in comps if {c["a"], c["b"]} == {0, 1}]
    assert sorted((c["a"] if c["winner"] == "A" else c["b"]) for c in pair01) == [0, 1]   # 1-1 split
    assert wins[2] == 0                                                                    # empty never wins
    assert any("(empty page)" in p for p in world.prompts)
    st = world.call("get_standings", rid)["strengths"]
    assert st[0] == st[1] > st[2]


def test_contest_stands_or_splits(world):
    rid = world.open_round(n_max=3, degree=2, seed=71, bond=100)
    world.add_pages(rid, [4, 4, 9])
    world.call("close_nominations", rid)
    judge_all(world, rid)
    comps = world.call("get_comparisons", rid)
    # a leg between the two quality-4 pages was decided by position; swapped, the other one wins
    tie_leg = next(c["leg"] for c in comps if {c["a"], c["b"]} == {0, 1})
    clear_leg = next(c["leg"] for c in comps if 2 in (c["a"], c["b"]))
    world.reverts("bond below", "contest", rid, tie_leg, sender=world.alice, value=99)
    assert world.call("contest", rid, tie_leg, sender=world.alice, value=100) == "split"
    assert world.messages[-1]["value"] == 100 and world.messages[-1]["to"].lower() == world.alice.as_hex.lower()
    pool = world.call("get_round", rid)["pool"]
    assert world.call("contest", rid, clear_leg, sender=world.bob, value=150) == "stands"
    assert world.call("get_round", rid)["pool"] == pool + 150                # a failed contest funds the pool
    world.reverts("already contested", "contest", rid, clear_leg, sender=world.bob, value=150)
    c = world.call("get_comparisons", rid)
    assert c[tie_leg]["state"] == "split" and c[tie_leg]["contested"] and c[tie_leg]["contest_reason"]
    assert c[clear_leg]["state"] == "decided"
    # the window restarts at the last contest
    world.at("2026-12-05T10:09:59Z")
    world.reverts("appeal window still open", "settle", rid)
    world.at("2026-12-05T10:10:00Z")
    pay = world.call("settle", rid)
    assert sum(pay) == pool + 150


def test_funder_may_settle_with_pending_legs_others_may_not(world):
    rid = world.open_round(window=0)
    world.add_pages(rid, [1, 2, 3, 4])
    world.call("close_nominations", rid)
    world.call("judge", rid, 0)
    world.reverts("still pending", "settle", rid, sender=world.bob)
    pay = world.call("settle", rid)
    assert sum(pay) == 10 ** 18


def test_cancel_refunds_the_funder(world):
    rid = world.open_round(pool=777)
    world.reverts("only the funder", "cancel_round", rid, sender=world.bob)
    world.call("cancel_round", rid)
    assert world.messages == [{"kind": "EthSend", "to": world.funder.as_hex, "value": 777}]
    r = world.call("get_round", rid)
    assert r["phase"] == "cancelled" and r["pool"] == 0
    world.reverts("not taking nominations", "nominate", rid, "https://a.example/x", "0x" + "01" * 20)


def test_absolute_scores_are_stored_but_never_paid_on(world):
    rid = world.open_round()
    world.add_pages(rid, [3, 8])
    assert world.call("score", rid, 1) == 8
    world.reverts("already scored", "score", rid, 1)
    n = world.call("get_nominees", rid)
    assert n[1]["score"] == 8 and n[0]["score"] == -1


def test_many_rounds_are_listed(world):
    a = world.open_round(pool=5)
    b = world.open_round(pool=6)
    rounds = world.call("get_rounds")
    assert [r["id"] for r in rounds] == [a, b] and [r["pool"] for r in rounds] == [5, 6]
