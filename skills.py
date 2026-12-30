"""Skills to work on: the gaps and partlys from every job, counted together.

Nothing is counted in advance. The list is worked out from the saved
comparisons each time, so when a gap becomes met, its count drops by itself.
"""

STATUSES = ["to do", "learning", "done", "not for me"]
SETTLED = {"done", "not for me"}
MAX_NAME = 60
SHOWN = 15
TIERS = ["Start here", "Next", "Later"]  # five skills each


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
    """Count every skill, then pick the ones to focus on.

    top      the 15 most wanted, each with a rank and a tier
    more     the rest, still counted, so they can climb into the top
    settled  skills you marked done or not for me
    closed   skills you gave a status that no job calls a gap any more
    compared how many jobs were counted

    A skill you're learning always keeps a place in the top 15.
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
    ranked = sorted(found.values(), key=lambda s: (-s["count"], -s["must"], -s["gaps"],
                                                   s["name"].casefold()))
    active = [s for s in ranked if s["status"] not in SETTLED]
    picked = {s["name"] for s in sorted(active, key=lambda s: s["status"] != "learning")[:SHOWN]}
    top = [s for s in active if s["name"] in picked]
    for place, skill in enumerate(top):
        skill["rank"], skill["tier"] = place + 1, place // 5
    return {"top": top,
            "more": [s for s in active if s["name"] not in picked],
            "settled": [s for s in ranked if s["status"] in SETTLED],
            "closed": sorted((n for n in statuses if n.casefold() not in found),
                             key=str.casefold),
            "compared": len(compared)}
