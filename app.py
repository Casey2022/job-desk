"""The desk itself: a small web page that runs on your own computer.

    python3 app.py          your profile, real AI calls
    python3 app.py --demo   made-up person and jobs, no API key needed
"""

import argparse
import json
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, url_for

load_dotenv(Path(__file__).parent / ".env")

import ai  # noqa: E402  (reads its model name from .env)
import factcheck  # noqa: E402
import my_profile as profiles  # noqa: E402
import rules  # noqa: E402
import scoring  # noqa: E402
from db import STATUSES, Cabinet  # noqa: E402

HERE = Path(__file__).parent
PORT = 5002  # Answerwick uses 5001, and macOS takes 5000
MIN_LISTING = 80
MAX_LISTING = 40_000
LINK = re.compile(r"(?:https?://|www\.)\S+", re.I)


def describe(job, profile):
    """Add everything worked out in code to a stored job."""
    job["checks"] = rules.check_all(job["facts"], profile) if job["facts"] else []
    job["blocked"] = any(c["verdict"] == "fail" for c in job["checks"])
    job["score"] = scoring.score(job["matches"]) if job["matches"] else None
    job["flags"] = factcheck.unsupported(
        job["letter"], profiles.background_text(profile), profiles.signature(profile),
        job["listing"])
    return job


def ranking(job):
    """Best first: open jobs above blocked ones, then by score."""
    return (job["status"] == "closed", job["blocked"], -(job["score"] or 0), -job["id"])


def create_app(db_path, profile_path=None, demo=False):
    app = Flask(__name__)
    app.secret_key = "local-only"  # signs flash messages; there are no accounts
    app.config.update(MAX_CONTENT_LENGTH=1_000_000, TRUSTED_HOSTS=["localhost", "127.0.0.1"])
    cabinet = Cabinet(db_path)

    def profile():
        return profiles.load(profile_path)

    def find(job_id):
        return cabinet.get(job_id) or abort(404)

    @app.before_request
    def same_site_only():
        """Stop other websites from submitting forms to this one."""
        if request.method == "POST":
            origin = request.headers.get("Origin")
            if origin and urlsplit(origin).netloc != request.host:
                abort(403)

    @app.context_processor
    def everywhere():
        return {"demo": demo, "statuses": STATUSES}

    @app.errorhandler(profiles.ProfileError)
    def bad_profile(error):
        return render_template("problem.html", message=str(error)), 500

    def analyze(job_id):
        """Steps 2 to 4: read the listing, then compare it with the profile."""
        if demo:
            raise ai.AIError("The demo makes no AI calls. Add an API key and run "
                             "without --demo to analyze this listing.")
        job = find(job_id)
        background = profiles.background_text(profile())
        facts, cost = ai.read_listing(job["listing"])
        cabinet.add_cost(job_id, cost)
        if not facts["title"] and not facts["requirements"]:
            raise ai.AIError("That doesn't look like a job listing. Delete this one and paste "
                             "the whole job description.")
        cabinet.update(job_id, facts=facts, matches=None)
        marks, cost = ai.match(facts["requirements"], background)
        cabinet.add_cost(job_id, cost)
        cabinet.update(job_id, matches=scoring.settle(facts["requirements"], marks, background))

    @app.get("/")
    def desk():
        me = profile()
        jobs = sorted((describe(job, me) for job in cabinet.all()), key=ranking)
        return render_template("desk.html", jobs=jobs, profile=me)

    @app.post("/jobs")
    def add():
        listing = request.form.get("listing", "").strip()
        if LINK.search(listing) and len(LINK.sub("", listing).strip()) < MIN_LISTING:
            flash("That's only a link, and Job Desk can't open links. Open the job page, "
                  "copy the whole description and paste that.")
            return redirect(url_for("desk"))
        if len(listing) < MIN_LISTING:
            flash("That looks too short to be a job listing. Paste the whole thing.")
            return redirect(url_for("desk"))
        if len(listing) > MAX_LISTING:
            flash(f"That's over {MAX_LISTING:,} characters. Paste only the job listing.")
            return redirect(url_for("desk"))
        job_id = cabinet.add(listing)  # saved first, so a failed call loses nothing
        try:
            analyze(job_id)
        except ai.AIError as error:
            flash(str(error))
        return redirect(url_for("job", job_id=job_id))

    @app.get("/jobs/<int:job_id>")
    def job(job_id):
        me = profile()
        return render_template("job.html", job=describe(find(job_id), me), profile=me,
                               signature=profiles.signature(me))

    @app.post("/jobs/<int:job_id>/analyze")
    def analyze_again(job_id):
        try:
            analyze(job_id)
        except ai.AIError as error:
            flash(str(error))
        return redirect(url_for("job", job_id=job_id))

    @app.post("/jobs/<int:job_id>/draft")
    def draft(job_id):
        job = find(job_id)
        try:
            if demo:
                raise ai.AIError("The demo makes no AI calls.")
            if job["matches"] is None:
                raise ai.AIError("Analyze the listing first.")
            me = profile()
            letter, cost = ai.draft_letter(
                job["listing"], job["matches"], profiles.background_text(me),
                str(me.get("voice") or "").strip(), job["letter"],
                request.form.get("request", "").strip()[:2000])
            cabinet.add_cost(job_id, cost)
            cabinet.update(job_id, letter=letter)
        except ai.AIError as error:
            flash(str(error))
        return redirect(url_for("job", job_id=job_id) + "#letter")

    @app.post("/jobs/<int:job_id>/letter")
    def save_letter(job_id):
        find(job_id)
        text = request.form.get("letter", "").replace("\r\n", "\n").strip()
        cabinet.update(job_id, letter=text)
        flash("Letter saved.")
        return redirect(url_for("job", job_id=job_id) + "#letter")

    @app.post("/jobs/<int:job_id>/status")
    def set_status(job_id):
        find(job_id)
        status = request.form.get("status")
        if status not in STATUSES:
            abort(400)
        cabinet.update(job_id, status=status)
        return redirect(url_for("job", job_id=job_id))

    @app.post("/jobs/<int:job_id>/delete")
    def delete(job_id):
        find(job_id)
        cabinet.delete(job_id)
        flash("Job deleted.")
        return redirect(url_for("desk"))

    return app


def load_demo(cabinet):
    """Fill an empty cabinet with made-up jobs and hand-written answers."""
    background = profiles.background_text(profiles.load(profiles.SAMPLE))
    for item in json.loads((HERE / "examples" / "demo_jobs.json").read_text(encoding="utf-8")):
        job_id = cabinet.add(item["listing"])
        cabinet.update(job_id, facts=item["facts"], letter=item["letter"], status=item["status"],
                       matches=scoring.settle(item["facts"]["requirements"], item["marks"],
                                              background))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="made-up data, no API key")
    if parser.parse_args().demo:
        with tempfile.TemporaryDirectory() as folder:  # gone when you stop it
            path = Path(folder) / "demo.db"
            load_demo(Cabinet(path))
            create_app(path, profiles.SAMPLE, demo=True).run(port=PORT)
    else:
        create_app(HERE / "jobs.db").run(port=PORT)


if __name__ == "__main__":
    main()
