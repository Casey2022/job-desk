"""The filing cabinet: jobs, and the status you give each skill. No other file writes SQL.

Only what was read, matched or typed is stored. The pay check, the area
check, the score and the fact check are worked out fresh each time, so they
always follow your current profile.
"""

import json
import sqlite3
from contextlib import closing

STATUSES = ["saved", "applied", "interview", "offer", "closed"]
COLUMNS = {"listing", "facts", "matches", "letter", "status", "cost", "checked_against",
           "link"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id      INTEGER PRIMARY KEY,
    added   TEXT NOT NULL DEFAULT (date('now', 'localtime')),
    listing TEXT NOT NULL,
    facts   TEXT,
    matches TEXT,
    letter  TEXT NOT NULL DEFAULT '',
    status  TEXT NOT NULL DEFAULT 'saved',
    cost    REAL NOT NULL DEFAULT 0,
    checked_against TEXT,  -- fingerprint of the profile the matches came from
    link    TEXT NOT NULL DEFAULT ''
)"""


SKILLS = """
CREATE TABLE IF NOT EXISTS skills (
    name   TEXT PRIMARY KEY COLLATE NOCASE,
    status TEXT NOT NULL
)"""


class Cabinet:
    def __init__(self, path):
        self.path = str(path)
        with closing(self._open()) as conn, conn:
            conn.execute(SCHEMA)
            conn.execute(SKILLS)
            # Databases made before these columns existed get them added.
            have = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
            for name, kind in (("checked_against", "TEXT"), ("link", "TEXT NOT NULL DEFAULT ''")):
                if name not in have:
                    conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {kind}")

    def _open(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _job(row):
        job = dict(row)
        for key in ("facts", "matches"):
            job[key] = json.loads(job[key]) if job[key] else None
        return job

    def add(self, listing, link=""):
        with closing(self._open()) as conn, conn:
            return conn.execute("INSERT INTO jobs (listing, link) VALUES (?, ?)",
                                (listing, link)).lastrowid

    def with_link(self, link):
        """The id of the job saved with this link, if there is one."""
        with closing(self._open()) as conn:
            row = conn.execute("SELECT id FROM jobs WHERE link = ? AND link != ''",
                               (link,)).fetchone()
        return row["id"] if row else None

    def get(self, job_id):
        with closing(self._open()) as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job(row) if row else None

    def all(self):
        with closing(self._open()) as conn:
            return [self._job(r) for r in conn.execute("SELECT * FROM jobs ORDER BY id DESC")]

    def update(self, job_id, **changes):
        assert changes.keys() <= COLUMNS
        for key in ("facts", "matches"):
            if key in changes:
                changes[key] = json.dumps(changes[key])
        fields = ", ".join(f"{key} = ?" for key in changes)
        with closing(self._open()) as conn, conn:
            conn.execute(f"UPDATE jobs SET {fields} WHERE id = ?", (*changes.values(), job_id))

    def add_cost(self, job_id, dollars):
        with closing(self._open()) as conn, conn:
            conn.execute("UPDATE jobs SET cost = cost + ? WHERE id = ?", (dollars, job_id))

    def delete(self, job_id):
        with closing(self._open()) as conn, conn:
            conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))

    def skill_statuses(self):
        with closing(self._open()) as conn:
            return {r["name"]: r["status"] for r in conn.execute("SELECT * FROM skills")}

    def set_skill_status(self, name, status):
        with closing(self._open()) as conn, conn:
            conn.execute("INSERT INTO skills VALUES (?, ?) ON CONFLICT (name) "
                         "DO UPDATE SET status = excluded.status", (name, status))

    def rename_skill(self, old, new):
        """Rename a skill in every job. Using another skill's name merges the two."""
        with closing(self._open()) as conn, conn:
            for row in conn.execute("SELECT id, matches FROM jobs").fetchall():
                matches = json.loads(row["matches"] or "null")
                if not matches:
                    continue
                for match in matches:
                    if (match.get("skill") or match["text"]).casefold() == old.casefold():
                        match["skill"] = new
                conn.execute("UPDATE jobs SET matches = ? WHERE id = ?",
                             (json.dumps(matches), row["id"]))
            if old.casefold() != new.casefold():
                # The merged skill keeps its own status, or takes over the old one.
                conn.execute("INSERT OR IGNORE INTO skills SELECT ?, status FROM skills "
                             "WHERE name = ?", (new, old))
                conn.execute("DELETE FROM skills WHERE name = ?", (old,))
