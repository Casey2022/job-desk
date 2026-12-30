"""Skills to work on: the gaps and partlys from every job, counted together.

Nothing is counted in advance. The list is worked out from the saved
comparisons each time, so when a gap becomes met, its count drops by itself.
"""

STATUSES = ["to do", "learning", "done", "not for me"]
SETTLED = {"done", "not for me"}
MAX_NAME = 60


def name_of(row):
    """The skill behind a requirement. Older comparisons only have its wording."""
    return row.get("skill") or row["text"]


def known_names(jobs):
    """Every skill named so far, so the model can reuse a name for the same thing."""
    names = {}
    for job in jobs:
        for row in job["matches"] or []:
            if row.get("skill"):
                names.setdefault(row["skill"].casefold(), row["skill"])
    return sorted(names.values(), key=str.casefold)


def gather(jobs, statuses):
    """One entry per skill, most wanted first. Settled skills sink to the end.

    Returns (open_skills, closed_names, compared), where closed_names are
    skills you gave a status that no job calls a gap any more.
    """
    chosen = {name.casefold(): status for name, status in statuses.items()}
    compared = [job for job in jobs if job["matches"]]
    found = {}
    for job in compared:
        for number, row in enumerate(job["matches"]):
            if row["verdict"] == "met":
                continue
            name = name_of(row)
            skill = found.setdefault(name.casefold(), {"name": name, "asks": [], "ids": set(),
                                                       "must": set(), "gaps": set()})
            skill["asks"].append({"job": job, "number": number, "row": row})
            skill["ids"].add(job["id"])  # a job that asks twice still counts once
            if row["must_have"]:
                skill["must"].add(job["id"])
            if row["verdict"] == "gap":
                skill["gaps"].add(job["id"])
    for key, skill in found.items():
        skill["status"] = chosen.get(key, STATUSES[0])
        skill["count"], skill["must"] = len(skill.pop("ids")), len(skill["must"])
        skill["gaps"] = len(skill["gaps"])
    ranked = sorted(found.values(), key=lambda s: (s["status"] in SETTLED, -s["count"],
                                                   -s["must"], -s["gaps"], s["name"].casefold()))
    closed = sorted((n for n in statuses if n.casefold() not in found), key=str.casefold)
    return ranked, closed, len(compared)
