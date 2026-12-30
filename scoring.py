"""Turn the model's marks into a score, in code, so the same marks always
give the same number.

A must-have counts double. Met earns full credit, partly met earns half.
"""

import re

CREDIT = {"met": 1, "partial": 0.5, "gap": 0}
WEIGHT = {True: 2, False: 1}


def _plain(text):
    text = text.replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", text).strip(" .\"'").lower()


def settle(requirements, marks, background):
    """Pair each requirement with its mark, and test the proof.

    A mark above "gap" must quote the profile word for word. If the quote
    isn't there, the mark drops to a gap: no proof, no credit.
    """
    by_id = {mark["requirement_id"]: mark for mark in marks}
    source = _plain(background)
    settled = []
    for number, requirement in enumerate(requirements):
        row = {**requirement, "verdict": "gap", "evidence": "", "skill": "",
               "note": "The model skipped this one, so check it yourself."}
        mark = by_id.get(number)
        if mark:
            row.update(verdict=mark["verdict"], note=mark["note"],
                       skill=" ".join(mark.get("skill", "").split())[:60])
            quote = _plain(mark["evidence"])
            if mark["verdict"] != "gap":
                if quote and quote in source:
                    row["evidence"] = mark["evidence"].strip()
                else:
                    row.update(verdict="gap", note="Marked as a gap because the proof "
                                                   "wasn't found in your profile.")
        settled.append(row)
    return settled


def proof_line(evidence, background):
    """The profile line a quote came from, as (heading, line), or None."""
    quote = _plain(evidence)
    for heading, lines in background.items():
        for line in lines:
            if quote and quote in _plain(line):
                return heading, line
    return None


def score(matches):
    """0 to 100, or None when the listing has no requirements."""
    total = sum(WEIGHT[bool(row["must_have"])] for row in matches)
    if not total:
        return None
    earned = sum(WEIGHT[bool(row["must_have"])] * CREDIT[row["verdict"]] for row in matches)
    return round(100 * earned / total)
