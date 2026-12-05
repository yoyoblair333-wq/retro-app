"""Inputs and permissions the contract refuses."""
P = "0x" + "01" * 20


def test_open_round_checks(world):
    world.reverts("send the pool", "open_round", "t", "r", 5, 2, True, 1, 0, 0)
    world.reverts("max_nominees must be 2-30", "open_round", "t", "r", 31, 2, True, 1, 0, 0, value=1)
    world.reverts("degree must be 1-6", "open_round", "t", "r", 5, 7, True, 1, 0, 0, value=1)
    world.reverts("rubric must be", "open_round", "t", " ", 5, 2, True, 1, 0, 0, value=1)
    world.reverts("title must be", "open_round", "", "r", 5, 2, True, 1, 0, 0, value=1)
    world.reverts("seed must fit", "open_round", "t", "r", 5, 2, True, 2 ** 64, 0, 0, value=1)


def test_nomination_checks(world):
    rid = world.open_round(n_max=2)
    world.reverts("url must be", "nominate", rid, "http://plain.example/x", P)
    world.reverts("url must be", "nominate", rid, "https://a.example/x y", P)
    world.reverts("not an address", "nominate", rid, "https://a.example/x", "nobody")
    assert world.call("nominate", rid, "https://a.example/x", P, sender=world.bob) == 0
    world.reverts("already nominated", "nominate", rid, "https://a.example/x", P)
    world.call("nominate", rid, "https://a.example/y", P)
    world.reverts("round is full", "nominate", rid, "https://a.example/z", P)
    world.reverts("same length", "nominate_many", rid, ["https://a.example/q"], [])
    world.reverts("no such round", "nominate", 9, "https://a.example/x", P)
    assert world.call("get_nominees", rid)[0]["nominator"].lower() == world.bob.as_hex.lower()


def test_close_and_judge_checks(world):
    rid = world.open_round()
    world.reverts("at least two", "close_nominations", rid)
    world.add_pages(rid, [1, 2, 3])
    world.reverts("only the funder", "close_nominations", rid, sender=world.bob)
    world.reverts("not being judged", "judge", rid, 0)
    world.call("close_nominations", rid)
    world.reverts("not taking nominations", "nominate", rid, "https://a.example/late", P)
    world.reverts("no such comparison", "judge", rid, 99)
    world.call("judge", rid, 0)
    world.reverts("already judged", "judge", rid, 0)
    world.reverts("only a decided comparison", "contest", rid, 1, value=10 ** 16)
    world.reverts("only a round still taking nominations", "cancel_round", rid)


def test_degree_is_capped_by_round_size(world):
    rid = world.open_round(degree=6)
    world.add_pages(rid, [1, 2, 3])
    assert world.call("close_nominations", rid) == 6       # 3 pairs, both orders
