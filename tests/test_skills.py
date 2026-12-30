"""Counting gaps across jobs."""

import pytest

import ai
import app as desk
import my_profile
import skills
from db import Cabinet
from test_app import FIRST, fake_client, fake_reply


def row(skill, verdict="gap", must=True, text="As the listing says it"):
    return {"skill": skill, "verdict": verdict, "must_have": must, "text": text,
            "evidence": "", "note": ""}


def job(number, *rows):
    return {"id": number, "matches": list(rows)}


def test_ranked_by_how_many_jobs_ask():
    jobs = [job(1, row("SQL"), row("Cloud platforms"), row("cloud platforms")),
            job(2, row("Cloud Platforms", "partial", must=False), row("Python", "met")),
            {"id": 3, "matches": None}]
    ranked, closed, compared = skills.gather(jobs, {})
    assert [(s["name"], s["count"]) for s in ranked] == [("Cloud platforms", 2), ("SQL", 1)]
    assert (ranked[0]["must"], ranked[0]["gaps"]) == (1, 1)
    assert (closed, compared) == ([], 2)


def test_settled_skills_sink_and_closed_gaps_are_kept():
    jobs = [job(1, row("AWS"), row("SQL")), job(2, row("AWS"), row("Docker", "met"))]
    ranked, closed, _ = skills.gather(jobs, {"aws": "done", "Docker": "learning"})
    assert [s["name"] for s in ranked] == ["SQL", "AWS"]
    assert closed == ["Docker"]


def test_an_older_comparison_uses_the_listing_wording():
    old = row("")
    del old["skill"]
    assert skills.gather([job(1, old)], {})[0][0]["name"] == "As the listing says it"
    assert skills.known_names([job(1, old, row("SQL")), job(2, row("sql"))]) == ["SQL"]


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "jobs.db"
    desk.load_demo(Cabinet(path))
    return path


@pytest.fixture
def client(path):
    return desk.create_app(path, my_profile.SAMPLE).test_client()


def names(path):
    cabinet = Cabinet(path)
    return {s["name"]: s for s in skills.gather(cabinet.all(), cabinet.skill_statuses())[0]}


def test_status_and_merge_from_the_page(client, path):
    page = client.get("/skills").text
    assert "Cloud platforms" in page and "Check again" not in page
    client.post("/skills/status", data={"name": "Cloud platforms", "status": "learning"})
    assert names(path)["Cloud platforms"]["status"] == "learning"
    client.post("/skills/rename", data={"old": "cloud platforms", "new": "Windows support"})
    merged = names(path)["Windows support"]
    assert (merged["count"], merged["status"]) == (2, "learning")  # one job asks for both
    assert "Cloud platforms" not in names(path)


def test_changing_only_the_capitals_keeps_the_status(client, path):
    client.post("/skills/status", data={"name": "Writing", "status": "learning"})
    client.post("/skills/rename", data={"old": "Writing", "new": "WRITING"})
    assert names(path)["WRITING"]["status"] == "learning"


def test_bad_requests_change_nothing(client, path):
    before = names(path).keys()
    assert client.post("/skills/status", data={"name": "SQL", "status": "x"}).status_code == 400
    client.post("/skills/rename", data={"old": "Writing", "new": " "})
    client.post("/skills/rename", data={"old": "Writing", "new": "x" * 61})
    assert names(path).keys() == before


def test_an_empty_desk_has_a_page(tmp_path):
    app = desk.create_app(tmp_path / "new.db", my_profile.SAMPLE)
    assert "No gaps yet" in app.test_client().get("/skills").text


def test_a_job_that_failed_to_compare_is_skipped(client, path):
    cabinet = Cabinet(path)
    cabinet.update(cabinet.add("half done"), facts=FIRST["facts"], matches=None)
    assert client.get("/skills").status_code == 200
    client.post("/skills/rename", data={"old": "Writing", "new": "Clear writing"})
    assert "Clear writing" in names(path)


def test_known_names_reach_the_ai_and_counts_follow(client, path, monkeypatch):
    seen = []

    def match(needs, background, known):
        seen.extend(known)
        return [{**mark, "verdict": "met", "evidence": "Git"} for mark in FIRST["marks"]], 0
    monkeypatch.setattr(ai, "match", match)
    first = next(j["id"] for j in Cabinet(path).all() if "Junior" in j["facts"]["title"])
    assert "JavaScript frameworks" in names(path)
    client.post(f"/jobs/{first}/compare")
    assert "Cloud platforms" in seen
    assert "JavaScript frameworks" not in names(path)


def test_match_prompt_carries_known_names(monkeypatch):
    sent = fake_client(monkeypatch, fake_reply(parsed_output=ai.Marks(marks=[])))
    ai.match([{"text": "Terraform"}], "background", ["Infrastructure as code"])
    assert "Infrastructure as code" in sent["messages"][0]["content"]
