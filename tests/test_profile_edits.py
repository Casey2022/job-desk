"""Changing profile.yaml from the comparison, without harming the file."""

import shutil
import sqlite3

import pytest

import ai
import app as desk
import my_profile
import scoring
from db import Cabinet
from test_app import FIRST, paste


@pytest.fixture
def person(tmp_path):
    path = tmp_path / "profile.yaml"
    shutil.copy(my_profile.SAMPLE, path)
    return path


@pytest.fixture
def client(tmp_path, person, monkeypatch):
    monkeypatch.setattr(ai, "read_listing", lambda listing: (FIRST["facts"], 0.05))
    monkeypatch.setattr(ai, "match", lambda needs, background, known: (FIRST["marks"], 0.05))
    return desk.create_app(tmp_path / "jobs.db", person).test_client()


def skills(path):
    return my_profile.load(path)["background"]["Skills"]


def test_adding_a_line_changes_nothing_else(person):
    before = person.read_text().splitlines()
    my_profile.change_line("Skills", "Docker, used at home", path=person)
    after = person.read_text().splitlines()
    assert [line for line in after if line not in before] == ["    - Docker, used at home"]
    assert [line for line in before if line not in after] == []  # comments survive too


@pytest.mark.parametrize("text", [
    "Tools: Docker # and Podman", "yes", "2019", "- a dash", '"quoted" it\'s', "a\n  b", "{x}", "é ✓",
])
def test_awkward_text_is_saved_as_typed(person, text):
    my_profile.change_line("Skills", text, path=person)
    assert skills(person)[-1] == " ".join(text.split())


def test_reword_remove_and_backup(person):
    old = skills(person)[0]
    original = person.read_text()
    my_profile.change_line("Skills", "Python and SQL", old, person)
    assert skills(person)[0] == "Python and SQL"
    assert person.with_name("profile.backup.yaml").read_text() == original
    my_profile.change_line("Skills", "", "Python and SQL", person)
    assert "Python and SQL" not in skills(person)
    assert not person.with_name("profile.new.yaml").exists()


@pytest.mark.parametrize("heading, new, old", [
    ("Skills", "x", "a line that isn't there"),
    ("Nope", "x", None),
    ("Skills", "  ", None),
    ("Skills", "x" * 501, None),
    ("Skills", "Explaining technical things in plain words", None),
])
def test_bad_changes_leave_the_file_alone(person, heading, new, old):
    before = person.read_text()
    with pytest.raises(my_profile.ProfileError):
        my_profile.change_line(heading, new, old, person)
    assert person.read_text() == before


def test_the_sample_is_never_changed():
    with pytest.raises(my_profile.ProfileError, match="sample"):
        my_profile.change_line("Skills", "x", path=my_profile.SAMPLE)


def test_a_section_must_be_a_list(person):
    person.write_text("name: X\nrules: {pay_floor_hourly: 1, towns: [A]}\nbackground: {Skills: SQL}")
    with pytest.raises(my_profile.ProfileError, match="dash"):
        my_profile.load(person)


def test_from_gap_to_checked_again(client, person, monkeypatch):
    page = paste(client).text
    assert page.count("Done this? Update your profile") == 2  # one partly, one gap
    assert "Check again" not in page
    assert "React" in client.get("/jobs/1/profile/4").text
    page = client.post("/jobs/1/profile/4", data={"heading": "Skills", "text": "React, one app"},
                       follow_redirects=True).text
    assert "Saved under Skills: React, one app" in page and "Check again" in page

    marks = [*FIRST["marks"][:4], {**FIRST["marks"][4], "verdict": "met",
                                   "evidence": "React, one app"}, FIRST["marks"][5]]
    monkeypatch.setattr(ai, "match", lambda needs, background, known: (marks, 0.05))
    monkeypatch.setattr(ai, "read_listing", lambda listing: pytest.fail("paid to read it twice"))
    page = client.post("/jobs/1/compare", follow_redirects=True).text
    assert "was 80 and is now 90" in page
    assert "Your profile may have changed" not in page


def test_reword_and_remove_from_the_page(client, person):
    paste(client)
    old = skills(person)[1]
    page = client.get("/jobs/1/profile/3").text
    assert "The line behind this mark" in page
    page = client.get("/jobs/1/profile/3", query_string={"heading": "Skills", "line": old}).text
    assert "Remove this line" in page
    client.post("/jobs/1/profile/3", data={"heading": "Skills", "old": old, "text": " "})
    assert old in skills(person)  # an emptied box is not a removal
    client.post("/jobs/1/profile/3", data={"heading": "Skills", "old": old, "remove": "1"})
    assert old not in skills(person)
    assert client.get("/jobs/1/profile/99").status_code == 404


def test_older_databases_still_open(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, added TEXT, listing TEXT, facts TEXT, "
                 "matches TEXT, letter TEXT DEFAULT '', status TEXT DEFAULT 'saved', cost REAL "
                 "DEFAULT 0)")
    conn.execute("INSERT INTO jobs (listing, letter) VALUES ('mine', 'my letter')")
    conn.commit()
    conn.close()
    Cabinet(path)
    assert Cabinet(path).get(1)["letter"] == "my letter"


def test_proof_line_finds_the_source():
    background = {"Work": ["Led a team"], "Skills": ["Python, SQL"]}
    assert scoring.proof_line("sql", background) == ("Skills", "Python, SQL")
    assert scoring.proof_line("", background) is None
