"""The parts that must never guess: pay, area, score and fact check."""

import pytest

import factcheck
import my_profile
import rules
import scoring

RULES = {"pay_floor_hourly": 24, "state": "NY", "towns": ["Rochester", "Penfield"],
         "remote_ok": True}


def facts(**changes):
    return {"pay_min": None, "pay_max": None, "pay_period": "not_stated",
            "work_mode": "onsite", "locations": [], **changes}


def place(city, state=""):
    return {"city": city, "state": state}


@pytest.mark.parametrize("low, high, period, verdict", [
    (24, 24, "hour", "pass"),
    (23.99, 23.99, "hour", "fail"),
    (20, 26, "hour", "pass"),
    (None, 20, "hour", "fail"),
    (49920, 49920, "year", "pass"),      # exactly $24 an hour
    (49000, 49000, "year", "fail"),
    (4160, 4160, "month", "pass"),
    (960, 960, "week", "pass"),
    (None, None, "not_stated", "unknown"),
    (30, 30, "not_stated", "unknown"),   # $30 per what?
])
def test_pay(low, high, period, verdict):
    listing = facts(pay_min=low, pay_max=high, pay_period=period)
    assert rules.check_pay(listing, RULES)["verdict"] == verdict


def test_a_range_that_starts_low_says_so():
    result = rules.check_pay(facts(pay_min=20, pay_max=26, pay_period="hour"), RULES)
    assert "below your $24.00 floor" in result["reason"]


@pytest.mark.parametrize("places, mode, verdict", [
    ([place("Rochester", "NY")], "onsite", "pass"),
    ([place("Greater Rochester Area", "New York")], "hybrid", "pass"),
    ([place("Rochester")], "onsite", "pass"),
    ([place("Rochester", "MN")], "onsite", "fail"),
    ([place("Buffalo", "NY"), place("Penfield", "NY")], "onsite", "pass"),
    ([place("Buffalo", "NY")], "hybrid", "fail"),
    ([place("", "NY")], "onsite", "unknown"),
    ([], "not_stated", "unknown"),
    ([place("Austin", "TX")], "remote", "pass"),
])
def test_area(places, mode, verdict):
    listing = facts(locations=places, work_mode=mode)
    assert rules.check_area(listing, RULES)["verdict"] == verdict


def test_remote_can_be_a_dealbreaker():
    listing = facts(work_mode="remote")
    assert rules.check_area(listing, {**RULES, "remote_ok": False})["verdict"] == "fail"


def requirement(text, must_have=True):
    return {"text": text, "must_have": must_have}


def mark(number, verdict, evidence=""):
    return {"requirement_id": number, "verdict": verdict, "evidence": evidence, "note": "n"}


def test_proof_must_be_in_the_profile():
    rows = scoring.settle([requirement("SQL"), requirement("AWS")],
                          [mark(0, "met", "python and  SQL"), mark(1, "met", "5 years of AWS")],
                          "- Python and SQL\n- Git")
    assert [row["verdict"] for row in rows] == ["met", "gap"]
    assert "proof" in rows[1]["note"]


def test_credit_without_a_quote_is_refused():
    assert scoring.settle([requirement("SQL")], [mark(0, "partial")], "SQL")[0]["verdict"] == "gap"


def test_a_skipped_requirement_is_a_gap():
    assert scoring.settle([requirement("SQL")], [], "SQL")[0]["verdict"] == "gap"


def test_score_counts_must_haves_double():
    rows = [{"must_have": True, "verdict": "met"}, {"must_have": True, "verdict": "partial"},
            {"must_have": False, "verdict": "gap"}]
    assert scoring.score(rows) == 60  # (2 + 1 + 0) out of 5
    assert scoring.score([]) is None


def test_planted_number_is_flagged():
    letter = "I led a team of six for 10 years and saved $1,500."
    assert factcheck.unsupported(letter, "Team of 6. Saved $1500.") == ["10"]


def test_same_number_written_another_way_is_fine():
    assert factcheck.unsupported("I earn $52k across 12 sites", "$52,000", "twelve sites") == []


def test_model_never_sees_pay_floor_or_contact():
    profile = my_profile.load(my_profile.SAMPLE)
    text = my_profile.background_text(profile)
    assert "Plant Pal" in text
    assert "jordan@example.com" not in text
    assert "pay_floor" not in text


def test_broken_profile_says_what_is_wrong(tmp_path):
    path = tmp_path / "p.yaml"
    path.write_text("name: X\nrules: {pay_floor_hourly: lots}\nbackground: {A: [b]}")
    with pytest.raises(my_profile.ProfileError, match="must be a number"):
        my_profile.load(path)
