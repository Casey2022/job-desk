"""Your profile: one YAML file that every other part reads.

The file has two halves. `rules` and `contact` stay in Python. Only
`background` goes to the AI model, so a pay floor can't leak into a letter.
"""

from pathlib import Path

import yaml

HERE = Path(__file__).parent
REAL = HERE / "profile.yaml"
SAMPLE = HERE / "profile.sample.yaml"


class ProfileError(Exception):
    """Something in the profile needs fixing, said in words."""


def load(path=None):
    path = Path(path) if path else (REAL if REAL.exists() else SAMPLE)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ProfileError(f"{path.name} isn't valid YAML: {error}") from error
    if not isinstance(data, dict):
        raise ProfileError(f"{path.name} is empty.")
    for key in ("name", "rules", "background"):
        if not data.get(key):
            raise ProfileError(f"{path.name} is missing '{key}'.")
    if not isinstance(data["rules"].get("pay_floor_hourly"), (int, float)):
        raise ProfileError("rules.pay_floor_hourly must be a number, such as 24.")
    if not data["rules"].get("towns"):
        raise ProfileError("rules.towns needs at least one town.")
    data["is_sample"] = path.name == SAMPLE.name
    return data


def background_text(profile):
    """The half of the profile that the AI model may see."""
    lines = []
    for heading, facts in profile["background"].items():
        lines.append(f"{heading}:")
        lines += [f"- {fact}" for fact in facts]
    return "\n".join(lines)


def signature(profile):
    return "\n".join([profile["name"], *map(str, profile.get("contact", []))])
