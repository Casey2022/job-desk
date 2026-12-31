"""The desk itself: a small web page that runs on your own computer.

    python3 app.py          your profile, real AI calls
    python3 app.py --demo   made-up person and jobs, no API key needed
"""

import argparse
import json
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, url_for

load_dotenv(Path(__file__).parent / ".env")

import ai  # noqa: E402  (reads its model name from .env)
import factcheck  # noqa: E402
import importer  # noqa: E402
import links  # noqa: E402
import my_profile as profiles  # noqa: E402
import rules  # noqa: E402
import scoring  # noqa: E402
import skills  # noqa: E402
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
    job["stale"] = (job["matches"] is not None
                    and job["checked_against"] != profiles.fingerprint(profile))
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

    def no_ai_in_demo():
        if demo:
            raise ai.AIError("The demo makes no AI calls. Add an API key and run "
                             "without --demo to use this.")

    def analyze(job_id):
        """Steps 2 to 4: read the listing, then compare it with the profile."""
        no_ai_in_demo()
        job = find(job_id)
        facts, cost = ai.read_listing(job["listing"])
        cabinet.add_cost(job_id, cost)
        if not facts["title"] and not facts["requirements"]:
            raise ai.AIError("That doesn't look like a job listing. Delete this one and paste "
                             "the whole job description.")
        cabinet.update(job_id, facts=facts, matches=None)
        compare(job_id, facts["requirements"])

    def compare(job_id, requirements):
        me = profile()
        background = profiles.background_text(me)
        marks, cost = ai.match(requirements, background,
                               skills.known_names(cabinet.all()))
        cabinet.add_cost(job_id, cost)
        cabinet.update(job_id, matches=scoring.settle(requirements, marks, background),
                       checked_against=profiles.fingerprint(me))

    @app.get("/")
    def desk():
        me = profile()
        jobs = sorted((describe(job, me) for job in cabinet.all()), key=ranking)
        return render_template("desk.html", jobs=jobs, profile=me,
                               link=links.tidy(request.args.get("link", "")) or "")

    @app.post("/jobs")
    def add():
        listing = request.form.get("listing", "").strip()
        link = links.tidy(request.form.get("link", ""))
        if link is None:
            flash("That link doesn't look right. It should start with https://.")
            return redirect(url_for("desk"))
        found = LINK.search(listing)
        if found and len(LINK.sub("", listing).strip()) < MIN_LISTING:
            link, listing = link or links.tidy(found.group()) or "", ""  # a link in the text box
        if cabinet.with_link(link):
            flash("You've already saved this job, so nothing was added.")
            return redirect(url_for("job", job_id=cabinet.with_link(link)))
        if link and not listing:
            try:
                if demo:
                    raise importer.ImportProblem("The demo doesn't open links.")
                listing = importer.fetch(link)
            except importer.ImportProblem as problem:
                flash(str(problem))
                return redirect(url_for("desk", link=link))
        if len(listing) < MIN_LISTING:
            flash("That looks too short to be a job listing. Paste the whole thing.")
            return redirect(url_for("desk", link=link))
        if len(listing) > MAX_LISTING:
            flash(f"That's over {MAX_LISTING:,} characters. Paste only the job listing.")
            return redirect(url_for("desk", link=link))
        job_id = cabinet.add(listing, link)  # saved first, so a failed call loses nothing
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

    @app.post("/jobs/<int:job_id>/compare")
    def compare_again(job_id):
        """Compare with the current profile, without paying to read the listing again."""
        job = find(job_id)
        if job["facts"] is None:
            abort(400)
        try:
            no_ai_in_demo()
            compare(job_id, job["facts"]["requirements"])
            before, after = scoring.score(job["matches"] or []), \
                scoring.score(find(job_id)["matches"])
            flash(f"Checked again. The match was {before} and is now {after}."
                  if before is not None else "Checked again.")
        except ai.AIError as error:
            flash(str(error))
        return redirect(url_for("job", job_id=job_id) + "#requirements")

    @app.get("/jobs/<int:job_id>/profile/<int:number>")
    def edit_profile(job_id, number):
        """Add or reword a profile line, starting from one row of the comparison."""
        job, me = find(job_id), profile()
        if not job["matches"] or number >= len(job["matches"]):
            abort(404)
        row = job["matches"][number]
        heading, old = request.args.get("heading"), request.args.get("line")
        if old is not None and old not in me["background"].get(heading, []):
            flash("That line has changed. Pick it again.")
            old = None
        return render_template("edit_profile.html", job=job, row=row, number=number, profile=me,
                               heading=heading, old=old, limit=profiles.MAX_LINE,
                               proof=scoring.proof_line(row["evidence"], me["background"]))

    @app.post("/jobs/<int:job_id>/profile/<int:number>")
    def save_profile(job_id, number):
        find(job_id)
        heading, old = request.form.get("heading", ""), request.form.get("old")
        new = "" if "remove" in request.form else request.form.get("text", "")
        if "remove" not in request.form and not new.strip():
            flash("Write something first. To take a line out, use Remove this line.")
            return redirect(url_for("edit_profile", job_id=job_id, number=number,
                                    heading=heading, line=old))
        try:
            saved = profiles.change_line(heading, new, old, profile_path)
        except profiles.ProfileError as error:
            flash(str(error))
            return redirect(url_for("edit_profile", job_id=job_id, number=number))
        flash(f"Saved under {heading}: {saved}" if saved else f"Removed from {heading}: {old}")
        return redirect(url_for("job", job_id=job_id) + "#requirements")

    @app.get("/skills")
    def skill_list():
        jobs = cabinet.all()
        found = skills.gather(jobs, cabinet.skill_statuses())
        unnamed = [j for j in jobs if any(not r.get("skill") for r in j["matches"] or [])]
        return render_template("skills.html", **found, unnamed=unnamed, profile=profile(),
                               limit=skills.MAX_NAME, tiers=skills.TIERS,
                               skill_statuses=skills.STATUSES)

    @app.post("/skills/status")
    def set_skill_status():
        name, status = request.form.get("name", "").strip(), request.form.get("status")
        if not name or status not in skills.STATUSES:
            abort(400)
        cabinet.set_skill_status(name, status)
        flash(f"{name}: {status}.")
        return redirect(url_for("skill_list"))

    @app.post("/skills/rename")
    def rename_skill():
        old = request.form.get("old", "").strip()
        new = " ".join(request.form.get("new", "").split())
        if not old or not new or len(new) > skills.MAX_NAME:
            flash("Give the skill a name of up to 60 characters.")
        else:
            cabinet.rename_skill(old, new)
            flash(f"{old} is now counted as {new}.")
        return redirect(url_for("skill_list"))

    @app.post("/jobs/<int:job_id>/draft")
    def draft(job_id):
        job = find(job_id)
        try:
            no_ai_in_demo()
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

    @app.post("/jobs/<int:job_id>/link")
    def save_link(job_id):
        find(job_id)
        link = links.tidy(request.form.get("link", ""))
        other = cabinet.with_link(link) if link else None
        if link is None:
            flash("That link doesn't look right. It should start with https://.")
        elif other and other != job_id:
            flash("Another saved job already has that link. You may have added this one twice.")
        else:
            cabinet.update(job_id, link=link)
            flash("Link saved." if link else "Link removed.")
        return redirect(url_for("job", job_id=job_id))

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
    sample = profiles.load(profiles.SAMPLE)
    background = profiles.background_text(sample)
    for item in json.loads((HERE / "examples" / "demo_jobs.json").read_text(encoding="utf-8")):
        job_id = cabinet.add(item["listing"], item["link"])
        cabinet.update(job_id, facts=item["facts"], letter=item["letter"], status=item["status"],
                       checked_against=profiles.fingerprint(sample),
                       matches=scoring.settle(item["facts"]["requirements"], item["marks"],
                                              background))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="made-up data, no API key")
    if parser.parse_args().demo:
        with tempfile.TemporaryDirectory() as folder:  # gone when you stop it
            path = Path(folder) / "demo.db"
            person = Path(folder) / "profile.yaml"  # a copy, so edits don't touch the sample
            shutil.copy(profiles.SAMPLE, person)
            load_demo(Cabinet(path))
            create_app(path, person, demo=True).run(port=PORT)
    else:
        create_app(HERE / "jobs.db").run(port=PORT)


if __name__ == "__main__":
    main()
