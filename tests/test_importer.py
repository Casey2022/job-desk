"""Importing from a link, with stand-ins for the websites.

The reply shapes follow each service's public documentation:
docs.greenhouse.io/job-board.html, github.com/lever/postings-api,
developers.ashbyhq.com/docs/public-job-posting-api and Google's JobPosting page.
"""

import json
import socket

import pytest

import ai
import app as desk
import importer
import my_profile
from db import Cabinet
from test_app import FIRST

LONG = "You'll help customers with our software and write clear guides. " * 3
ID = "5ac21346-8e0c-4494-8e7a-3eb92ff77902"


@pytest.fixture
def web(monkeypatch):
    """A tiny pretend internet: address -> (status, text)."""
    pages, asked = {}, []

    def get(url):
        asked.append(url)
        status, text = pages.get(url, (404, ""))
        return status, text, url
    monkeypatch.setattr(importer, "_get", get)
    pages["asked"] = asked
    return pages


def test_greenhouse(web):
    web["https://boards-api.greenhouse.io/v1/boards/acme/jobs/42?pay_transparency=true"] = 200, \
        json.dumps({"title": "Support Engineer", "company_name": "Acme",
                    "location": {"name": "Rochester, NY"},
                    "content": f"&lt;p&gt;{LONG}&lt;/p&gt;&lt;ul&gt;&lt;li&gt;SQL &amp;amp; Python"
                               "&lt;/li&gt;&lt;/ul&gt;",
                    "pay_input_ranges": [{"min_cents": 5000000, "max_cents": 7550000,
                                          "currency_type": "USD", "title": "NY range"}]})
    text = importer.fetch("https://job-boards.greenhouse.io/acme/jobs/42")
    assert text.startswith("Support Engineer\nCompany: Acme\nLocation: Rochester, NY\n"
                           "Pay: NY range USD 50,000 to 75,500")
    assert "- SQL & Python" in text and "<" not in text and "&" in text


def test_lever(web):
    web[f"https://api.eu.lever.co/v0/postings/acme/{ID}"] = 200, json.dumps({
        "text": "Analyst", "categories": {"location": "Rochester, NY",
                                          "allLocations": ["Rochester, NY", "Buffalo, NY"]},
        "descriptionPlain": LONG, "workplaceType": "hybrid",
        "lists": [{"text": "Requirements", "content": "<li>Excel</li><li>SQL</li>"}],
        "salaryRange": {"currency": "USD", "interval": "per-hour-wage", "min": 25, "max": 30}})
    text = importer.fetch(f"https://jobs.eu.lever.co/acme/{ID}")
    assert "Location: Rochester, NY; Buffalo, NY\nWorkplace: hybrid" in text
    assert "Pay: USD 25 to 30 per hour wage" in text
    assert "Requirements\n- Excel\n- SQL" in text


def test_ashby_picks_the_right_job(web):
    web["https://api.ashbyhq.com/posting-api/job-board/Acme%20Co?includeCompensation=true"] = \
        200, json.dumps({"jobs": [
            {"title": "Other", "jobUrl": "https://jobs.ashbyhq.com/x/1", "descriptionPlain": LONG},
            {"title": "Developer", "jobUrl": f"https://jobs.ashbyhq.com/Acme%20Co/{ID}",
             "location": "Remote", "isRemote": True, "descriptionPlain": LONG,
             "compensation": {"compensationTierSummary": "$60K - $70K"}}]})
    text = importer.fetch(f"https://jobs.ashbyhq.com/Acme%20Co/{ID}")
    assert text.startswith("Developer\nCompany: Acme Co\nLocation: Remote")
    assert "Pay: $60K - $70K" in text
    with pytest.raises(importer.ImportProblem, match="may be closed"):
        importer.fetch(f"https://jobs.ashbyhq.com/Acme%20Co/{ID.replace('5', '6')}")


def posting(**changes):
    return {"@context": "https://schema.org/", "@type": "JobPosting", "title": "Clerk &amp; Lead",
            "description": f"<p>{LONG}</p>", "hiringOrganization": {"name": "Acme"},
            "jobLocation": {"address": {"addressLocality": "Penfield", "addressRegion": "NY",
                                        "addressCountry": "US"}},
            "baseSalary": {"currency": "USD", "value": {"minValue": 24, "maxValue": 28,
                                                        "unitText": "HOUR"}}, **changes}


def page(*blocks):
    return 200, "<html><style>x{}</style>" + "".join(
        f'<script type="application/ld+json">{json.dumps(b)}</script>' for b in blocks) + "</html>"


URL = "https://careers.example.com/job/7?x=1"


def test_career_page(web):
    web[URL] = page({"@type": "Organization"}, {"@graph": [posting()]})
    text = importer.fetch(URL)
    assert text.startswith("Clerk & Lead\nCompany: Acme\nLocation: Penfield, NY, US\n"
                           "Pay: USD 24 to 28 per hour")
    assert web["asked"][0] == "https://careers.example.com/robots.txt"


def test_career_page_with_odd_values(web):
    web[URL] = page(posting(jobLocation=[{"address": "Rochester NY"}, None], baseSalary=52000,
                            hiringOrganization="Acme", jobLocationType="TELECOMMUTE",
                            validThrough="soon"))
    text = importer.fetch(URL)
    assert "Location: Rochester NY\nWorkplace: Remote" in text and "Pay" not in text


@pytest.mark.parametrize("answer, message", [
    ((200, "<p>Loading...</p>"), "form Job Desk can read"),
    ((200, '<script type="application/ld+json">{broken</script>'), "form Job Desk can read"),
    (page(posting(), posting()), "several jobs"),
    (page(posting(validThrough="2020-01-31T00:00")), "closed on 2020-01-31"),
    (page(posting(description="Short")), "no full description"),
    ((404, ""), "may be closed"),
    ((403, ""), "error 403"),
])
def test_when_it_cannot_be_read(web, answer, message):
    web[URL] = answer
    with pytest.raises(importer.ImportProblem, match=message):
        importer.fetch(URL)


def test_robots_rules_are_respected(web):
    web["https://careers.example.com/robots.txt"] = 200, "User-agent: *\nDisallow: /job/"
    web[URL] = page(posting())
    with pytest.raises(importer.ImportProblem, match="asks programs not to"):
        importer.fetch(URL)
    assert URL not in web["asked"]


@pytest.mark.parametrize("url", ["https://www.linkedin.com/jobs/view/5/", "https://lnkd.in/x",
                                 "https://www.indeed.com/viewjob?jk=1"])
def test_closed_boards_are_never_contacted(web, url):
    with pytest.raises(importer.ImportProblem, match="restricts programs"):
        importer.fetch(url)
    assert web["asked"] == []


@pytest.mark.parametrize("address", ["127.0.0.1", "192.168.1.1", "169.254.169.254", "::1"])
def test_private_addresses_are_refused(monkeypatch, address):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a: [(0, 0, 0, "", (address, 0))])
    monkeypatch.setattr(importer.requests, "get", lambda *a, **k: pytest.fail("opened it"))
    with pytest.raises(importer.ImportProblem, match="can't open that address"):
        importer._get("https://sneaky.example.com/")


def test_a_redirect_to_a_private_address_is_refused(monkeypatch):
    class Reply:
        is_redirect, headers = True, {"Location": "http://localhost/admin"}
        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda self, *a: None  # noqa: E731
    asked = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, _: [
        (0, 0, 0, "", ("127.0.0.1" if host == "localhost" else "93.184.216.34", 0))])
    monkeypatch.setattr(importer.requests, "get", lambda url, **k: asked.append(url) or Reply())
    with pytest.raises(importer.ImportProblem):
        importer._get("https://example.com/")
    assert asked == ["https://example.com/"]


@pytest.fixture
def path(tmp_path):
    return tmp_path / "jobs.db"


@pytest.fixture
def client(path, monkeypatch):
    monkeypatch.setattr(ai, "read_listing", lambda listing: (FIRST["facts"], 0))
    monkeypatch.setattr(ai, "match", lambda needs, background, known: (FIRST["marks"], 0))
    return desk.create_app(path, my_profile.SAMPLE).test_client()


@pytest.mark.parametrize("form", [{"link": URL}, {"listing": URL}])
def test_a_link_alone_becomes_a_job(client, path, web, form):
    web[URL] = page(posting())
    shown = client.post("/jobs", data=form, follow_redirects=True).text
    assert "Requirements" in shown
    job = Cabinet(path).get(1)
    assert job["link"] == URL and job["listing"].startswith("Clerk & Lead")


def test_a_failed_import_keeps_the_link_and_costs_nothing(client, path, web, monkeypatch):
    monkeypatch.setattr(ai, "read_listing", lambda listing: pytest.fail("paid"))
    shown = client.post("/jobs", data={"listing": "https://www.linkedin.com/jobs/view/5/?trk=a"},
                        follow_redirects=True).text
    assert "LinkedIn restricts" in shown
    assert 'value="https://www.linkedin.com/jobs/view/5/"' in shown
    assert Cabinet(path).all() == []


def test_pasted_text_wins_over_the_link(client, path, web):
    client.post("/jobs", data={"link": URL, "listing": FIRST["listing"]})
    assert web["asked"] == [] and Cabinet(path).get(1)["listing"] == FIRST["listing"]
