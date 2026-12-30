"""The dealbreakers, in plain Python: pay and area.

Each check answers pass, fail or unknown, with a reason in words. A listing
that says nothing gets "unknown", never a guess.
"""

import re

HOURS = {"hour": 1, "week": 40, "month": 2080 / 12, "year": 2080}


def _result(name, verdict, reason):
    return {"name": name, "verdict": verdict, "reason": reason}


def hourly(amount, period):
    """A salary as an hourly rate, assuming 40 hours a week."""
    return amount / HOURS[period] if amount and period in HOURS else None


def check_pay(facts, rules):
    floor = rules["pay_floor_hourly"]
    amounts = [a for a in (facts["pay_min"], facts["pay_max"]) if a]
    if not amounts or facts["pay_period"] not in HOURS:
        return _result("Pay", "unknown", "The listing doesn't state the pay.")
    low = hourly(min(amounts), facts["pay_period"])
    high = hourly(max(amounts), facts["pay_period"])
    shown = f"${low:.2f}" if low == high else f"${low:.2f} to ${high:.2f}"
    if high < floor:
        return _result("Pay", "fail", f"{shown} an hour is below your ${floor:.2f} floor.")
    if low < floor:
        return _result("Pay", "pass", f"{shown} an hour. The low end is below your "
                                      f"${floor:.2f} floor, so ask for more.")
    return _result("Pay", "pass", f"{shown} an hour meets your ${floor:.2f} floor.")


def _state(name):
    name = (name or "").strip().upper()
    return {"NEW YORK": "NY"}.get(name, name)


def _in_area(place, rules):
    """Rochester, NY counts. Rochester, MN doesn't."""
    if place["state"] and _state(place["state"]) != _state(rules.get("state")):
        return False
    city = place["city"] or ""
    return any(re.search(rf"\b{re.escape(town)}\b", city, re.I) for town in rules["towns"])


def check_area(facts, rules):
    if facts["work_mode"] == "remote":
        if rules.get("remote_ok"):
            return _result("Area", "pass", "Remote.")
        return _result("Area", "fail", "Remote, and your profile says no remote jobs.")
    places = facts["locations"]
    if not places:
        return _result("Area", "unknown", "The listing doesn't state the location.")
    names = "; ".join(", ".join(p for p in (place["city"], place["state"]) if p)
                      for place in places)
    if any(_in_area(place, rules) for place in places):
        return _result("Area", "pass", f"{names} is in your area.")
    if all(not place["city"] for place in places):
        return _result("Area", "unknown", f"The listing only says {names}.")
    return _result("Area", "fail", f"{names} is outside your area.")


def check_all(facts, profile):
    return [check_pay(facts, profile["rules"]), check_area(facts, profile["rules"])]
