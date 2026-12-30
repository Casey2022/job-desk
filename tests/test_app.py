"""The whole trip through the web page, with stand-ins for the AI calls."""

import json
from types import SimpleNamespace

import anthropic
import pytest

import ai
import app as desk
import my_profile
from db import Cabinet

DEMO = json.loads((desk.HERE / "examples" / "demo_jobs.json").read_text())
FIRST = DEMO[0]


@pytest.fixture
def path(tmp_path):
    return tmp_path / "jobs.db"


@pytest.fixture
def client(path, monkeypatch):
    monkeypatch.setattr(ai, "read_listing", lambda listing: (FIRST["facts"], 0.05))
    monkeypatch.setattr(ai, "match", lambda needs, background, known: (FIRST["marks"], 0.05))
    monkeypatch.setattr(ai, "draft_letter", lambda *a: ("I bring 99 years of Python.", 0.1))
    return desk.create_app(path, my_profile.SAMPLE).test_client()


def paste(client, listing=FIRST["listing"]):
    return client.post("/jobs", data={"listing": listing}, follow_redirects=True)


def test_paste_to_letter_to_applied(client, path):
    page = paste(client).text
    assert "Junior Support Developer" in page and "<span>80</span>" in page
    page = client.post("/jobs/1/draft", follow_redirects=True).text
    assert "Check these numbers:" in page and "99" in page
    page = client.post("/jobs/1/letter", data={"letter": "I handled 40 calls a day."},
                       follow_redirects=True).text
    assert "Check these numbers:" not in page
    client.post("/jobs/1/status", data={"status": "applied"})
    job = Cabinet(path).get(1)
    assert job["status"] == "applied" and job["cost"] == pytest.approx(0.2)


def test_every_job_page_leads_back(client):
    assert "+ New listing" not in client.get("/").text
    page = paste(client).text
    assert 'href="/">← All jobs' in page and 'href="/#listing">+ New listing' in page


def test_a_failed_call_keeps_the_listing(client, path, monkeypatch):
    def fail(listing):
        raise ai.AIError("The AI service is busy.")
    monkeypatch.setattr(ai, "read_listing", fail)
    page = paste(client).text
    assert "The AI service is busy." in page and "Analyze this listing" in page
    assert Cabinet(path).get(1)["listing"] == FIRST["listing"]


def test_short_paste_is_refused(client, path):
    assert "too short" in paste(client, "hello").text
    assert Cabinet(path).all() == []


@pytest.mark.parametrize("text", [
    "https://www.linkedin.com/jobs/view/123/?alternateChannel=search&refId=" + "a" * 80,
    "Look at this one: www.example.com/jobs/" + "a" * 80,
])
def test_a_bare_link_never_reaches_the_ai(client, path, text):
    assert "only a link" in paste(client, text).text
    assert Cabinet(path).all() == []


def test_a_listing_that_contains_a_link_is_fine(client, path):
    paste(client, FIRST["listing"] + "\nApply at https://example.com/apply")
    assert len(Cabinet(path).all()) == 1


def test_text_that_is_not_a_listing_says_so(client, monkeypatch):
    empty = {**FIRST["facts"], "title": "", "requirements": []}
    monkeypatch.setattr(ai, "read_listing", lambda listing: (empty, 0.01))
    assert "look like a job listing" in paste(client, "Sign in to see more. " * 10).text


def test_listing_text_is_shown_as_text(client):
    page = paste(client, "<script>alert(1)</script>" + FIRST["listing"]).text
    assert "<script>alert(1)" not in page


def test_other_websites_cannot_post_here(client):
    reply = client.post("/jobs", data={"listing": FIRST["listing"]},
                        headers={"Origin": "https://evil.example"})
    assert reply.status_code == 403
    assert client.post("/jobs", data={"listing": FIRST["listing"]},
                       headers={"Origin": "http://localhost"}).status_code == 302
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_unknown_job_and_status(client):
    assert client.get("/jobs/7").status_code == 404
    paste(client)
    assert client.post("/jobs/1/status", data={"status": "hired!"}).status_code == 400


def test_demo_ranks_out_of_area_last(path):
    desk.load_demo(Cabinet(path))
    page = desk.create_app(path, my_profile.SAMPLE, demo=True).test_client().get("/").text
    order = [page.index(t) for t in ("Junior Support", "IT Help Desk", "Python Developer")]
    assert order == sorted(order)


def fake_reply(**changes):
    usage = SimpleNamespace(input_tokens=1_000_000, output_tokens=100_000)
    return SimpleNamespace(**{"stop_reason": "end_turn", "parsed_output": ai.Letter(body=" Hi "),
                              "usage": usage, **changes})


def fake_client(monkeypatch, answer):
    sent = {}

    def parse(**request):
        sent.update(request)
        if isinstance(answer, Exception):
            raise answer
        return answer
    messages = SimpleNamespace(parse=parse)
    monkeypatch.setattr(anthropic, "Anthropic",
                        lambda: SimpleNamespace(beta=SimpleNamespace(messages=messages)))
    return sent


def test_letter_call_and_its_cost(monkeypatch):
    monkeypatch.setattr(ai, "MODEL", "claude-opus-5-6")
    sent = fake_client(monkeypatch, fake_reply())
    letter, cost = ai.draft_letter("the listing", [], "the background")
    assert letter == "Hi" and cost == pytest.approx(4 + 2)
    assert "the listing" in sent["messages"][0]["content"]


def test_redraft_sends_the_old_letter_and_the_request(monkeypatch):
    sent = fake_client(monkeypatch, fake_reply())
    ai.draft_letter("L", [], "B", "my own words", "old letter", "warmer opening")
    content = sent["messages"][0]["content"]
    for part in ("my own words", "old letter", "warmer opening"):
        assert part in content
    ai.draft_letter("L", [], "B", "", "old letter", "")  # no request: start fresh
    assert "old letter" not in sent["messages"][0]["content"]


def test_request_box_reaches_the_ai(client, monkeypatch):
    paste(client)
    assert "What should change" not in client.get("/jobs/1").text
    client.post("/jobs/1/draft")
    assert "What should change" in client.get("/jobs/1").text
    seen = []
    monkeypatch.setattr(ai, "draft_letter", lambda *a: seen.extend(a) or ("New", 0))
    client.post("/jobs/1/draft", data={"request": "less stiff"})
    assert seen[-2:] == ["I bring 99 years of Python.", "less stiff"]


@pytest.mark.parametrize("answer", [
    fake_reply(stop_reason="max_tokens"),
    fake_reply(stop_reason="refusal", parsed_output=None),
    ValueError("cut-off JSON"),
])
def test_unusable_answers_become_a_clear_error(monkeypatch, answer):
    fake_client(monkeypatch, answer)
    with pytest.raises(ai.AIError):
        ai.read_listing("x")


def test_missing_key_is_explained(monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(ai.AIError, match="No API key"):
        ai.read_listing("x")
