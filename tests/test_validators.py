"""What a validator does with the leader's answer (local negative controls, PREREG section 6)."""


def setup_pair(world):
    rid = world.open_round(n_max=2, degree=1)
    world.add_pages(rid, [2, 7])
    world.call("close_nominations", rid)
    return rid


def test_same_side_other_words_agrees(world):
    rid = setup_pair(world)
    world.call("judge", rid, 0)
    world.model = lambda p: {**world.quality_model(p), "reason": "worded quite differently"}
    assert world.vm.run_validator() is True


def test_other_side_disagrees(world):
    rid = setup_pair(world)
    world.call("judge", rid, 0)
    world.model = lambda p: {"winner": "B" if world.quality_model(p)["winner"] == "A" else "A", "reason": "x"}
    assert world.vm.run_validator() is False


def test_different_page_text_disagrees(world):
    rid = setup_pair(world)
    world.call("judge", rid, 0)
    url = world.call("get_nominees", rid)[0]["url"]
    world.pages[url] = world.pages[url] + " changed"       # same verdict, but the validator saw other text
    assert world.vm.run_validator() is False


def test_validator_model_error_disagrees(world):
    rid = setup_pair(world)
    world.call("judge", rid, 0)
    world.model = lambda p: {"verdict": "first"}
    try:
        ok = world.vm.run_validator()
    except Exception as e:  # in GenVM the sandbox turns this into a mismatch with the leader's Return
        ok = "no winner" not in str(e)
    assert ok is False


def test_leader_without_a_winner_is_a_user_error(world):
    rid = setup_pair(world)
    world.model = lambda p: {"winner": "neither"}
    world.reverts("model reply has no winner", "judge", rid, 0)
    assert world.call("get_comparisons", rid)[0]["state"] == "pending"


def test_lower_case_and_wordy_winner_is_read(world):
    rid = setup_pair(world)
    world.model = lambda p: {"winner": " b) the second ", "reason": "r" * 400}
    assert world.call("judge", rid, 0) == "B"
    assert len(world.call("get_comparisons", rid)[0]["reason"]) == 280


def score_world(world, leader_score):
    rid = world.open_round()
    world.add_pages(rid, [5])
    world.model = lambda p: {"score": leader_score, "reason": "x"}
    world.call("score", rid, 0)
    return rid


def test_score_one_apart_agrees(world):
    score_world(world, 6)
    world.model = lambda p: {"score": 7, "reason": "y"}
    assert world.vm.run_validator() is True


def test_score_two_apart_disagrees(world):
    score_world(world, 6)
    world.model = lambda p: {"score": 8, "reason": "y"}
    assert world.vm.run_validator() is False


def test_score_out_of_range_is_a_user_error(world):
    rid = world.open_round()
    world.add_pages(rid, [5])
    world.model = lambda p: {"score": 11}
    world.reverts("no score from 1 to 10", "score", rid, 0)


def test_unfetchable_page_is_judged_as_a_note(world):
    rid = setup_pair(world)
    url = world.call("get_nominees", rid)[1]["url"]
    world.pages[url] = 503
    world.call("judge", rid, 0)
    assert any("(the page could not be fetched: HTTP 503)" in p for p in world.prompts)


def test_non_raw_url_is_rendered(world):
    rid = world.open_round(n_max=2, degree=1)
    world.pages["https://docs.example.org/guide"] = "quality: 9 rendered"
    world.pages["https://raw.githubusercontent.com/o/r/c/a.md"] = "quality: 1"
    world.call("nominate_many", rid, list(world.pages), ["0x" + "01" * 20, "0x" + "02" * 20])
    world.call("close_nominations", rid)
    world.call("judge", rid, 0)
    assert any("quality: 9 rendered" in p for p in world.prompts)
