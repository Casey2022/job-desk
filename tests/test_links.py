"""Links to the postings."""

import pytest

import ai
import app as desk
import links
import my_profile
from db import Cabinet
from test_app import FIRST


@pytest.mark.parametrize("typed, saved", [
    ("", ""),
    ("  https://example.com/jobs?jk=1 ", "https://example.com/jobs?jk=1"),
    ("example.com/job/7", "https://example.com/job/7"),
    ("https://www.linkedin.com/jobs/view/4494972350/?alternateChannel=search&trackingId=x",
     "https://www.linkedin.com/jobs/view/4494972350/"),
    ("https://linkedin.com/jobs/view/python-developer-at-acme-123",
     "https://www.linkedin.com/jobs/view/123/"),
    ("https://www.linkedin.com/jobs/search/?currentJobId=99&keywords=python",
     "https://www.linkedin.com/jobs/view/99/"),
    ("https://notlinkedin.com/jobs/view/5/?a=b", "https://notlinkedin.com/jobs/view/5/?a=b"),
    ("https://boards.greenhouse.io/acme/jobs/42?gh_src=x", "https://boards.greenhouse.io/acme/jobs/42"),
    ("https://jobs.lever.co/acme/5ac21346-8e0c-4494-8e7a-3eb92ff77902/apply?lever-source=x",
     "https://jobs.lever.co/acme/5ac21346-8e0c-4494-8e7a-3eb92ff77902"),
    ("https://boards.greenhouse.io/acme?gh_src=x", "https://boards.greenhouse.io/acme?gh_src=x"),
    ("javascript:alert(1)", None),
    ("ftp://example.com", None),
    ("not a link", None),
    ("https://", None),
    ("https://[bad", None),
    ("https://example.com/" + "a" * 2000, None),
])
def test_tidy(typed, saved):
    assert links.tidy(typed) == saved


@pytest.fixture
def path(tmp_path):
    return tmp_path / "jobs.db"


@pytest.fixture
def client(path, monkeypatch):
    monkeypatch.setattr(ai, "read_listing", lambda listing: (FIRST["facts"], 0))
    monkeypatch.setattr(ai, "match", lambda needs, background, known: (FIRST["marks"], 0))
    return desk.create_app(path, my_profile.SAMPLE).test_client()


def add(client, link="", listing=FIRST["listing"]):
    return client.post("/jobs", data={"listing": listing, "link": link}, follow_redirects=True)


def test_a_job_links_to_its_posting(client):
    assert 'href="https://example.com/1"' in add(client, "https://example.com/1").text
    assert 'href="https://example.com/1"' in client.get("/").text


def test_a_saved_job_can_get_a_link_later(client, path):
    assert "Add a link to the posting" in add(client).text
    client.post("/jobs/1/link", data={"link": "https://example.com/1"})
    assert Cabinet(path).get(1)["link"] == "https://example.com/1"
    client.post("/jobs/1/link", data={"link": "javascript:alert(1)"})
    assert Cabinet(path).get(1)["link"] == "https://example.com/1"
    client.post("/jobs/1/link", data={"link": ""})
    assert Cabinet(path).get(1)["link"] == ""


def test_the_same_posting_is_not_counted_twice(client, path):
    add(client, "https://www.linkedin.com/jobs/view/5/?trk=a")
    page = add(client, "https://www.linkedin.com/jobs/view/5/?trk=b").text
    assert "already saved this job" in page
    assert len(Cabinet(path).all()) == 1
    add(client)
    add(client)  # jobs without links are never treated as the same job
    assert len(Cabinet(path).all()) == 3
    page = client.post("/jobs/2/link", data={"link": "https://www.linkedin.com/jobs/view/5"},
                       follow_redirects=True).text
    assert "Another saved job" in page


def test_a_bare_link_moves_to_the_link_box(client, path):
    page = add(client, listing="https://www.linkedin.com/jobs/view/5/?trk=a").text
    assert 'value="https://www.linkedin.com/jobs/view/5/"' in page
    assert Cabinet(path).all() == []
