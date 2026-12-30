"""Your profile: one YAML file that every other part reads.

The file has two halves. `rules` and `contact` stay in Python. Only
`background` goes to the AI model, so a pay floor can't leak into a letter.
"""

import hashlib
import shutil
from pathlib import Path

import yaml
from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

HERE = Path(__file__).parent
REAL = HERE / "profile.yaml"
SAMPLE = HERE / "profile.sample.yaml"
MAX_LINE = 500


class ProfileError(Exception):
    """Something in the profile needs fixing, said in words."""


def where(path=None):
    """The file in use: the one given, else yours, else the sample."""
    return Path(path) if path else (REAL if REAL.exists() else SAMPLE)


def load(path=None):
    path = where(path)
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
    if not isinstance(data["background"], dict):
        raise ProfileError("background needs headings, such as Work and Skills.")
    for heading, facts in data["background"].items():
        if not isinstance(facts, (list, type(None))):
            raise ProfileError(f"background, {heading}: start each line with a dash.")
        data["background"][heading] = [str(fact) for fact in facts or []]
    data["is_sample"] = path.name == SAMPLE.name
    return data


def background_text(profile):
    """The half of the profile that the AI model may see."""
    lines = []
    for heading, facts in profile["background"].items():
        if facts:
            lines.append(f"{heading}:")
            lines += [f"- {fact}" for fact in facts]
    return "\n".join(lines)


def fingerprint(profile):
    """Changes whenever the background does, so old comparisons can be spotted."""
    return hashlib.sha256(background_text(profile).encode()).hexdigest()[:16]


def change_line(heading, new, old=None, path=None):
    """Add a background line, reword one, or remove it (new="").

    `old` is the line's current text, so an edit made elsewhere in the
    meantime is never overwritten. The previous file is kept as
    profile.backup.yaml. Returns the text that was saved.
    """
    path = where(path)
    profile = load(path)
    if profile["is_sample"]:
        raise ProfileError("This is the sample profile. Copy profile.sample.yaml to "
                           "profile.yaml first, then change that one.")
    new = " ".join(new.split())
    if len(new) > MAX_LINE:
        raise ProfileError(f"That's over {MAX_LINE} characters. Split it into two lines.")
    if not new and old is None:
        raise ProfileError("Write something to add first.")
    expected = profile["background"]
    if heading not in expected:
        raise ProfileError(f"Your profile has no section called {heading}.")
    if new != old and new in expected[heading]:
        raise ProfileError(f"That line is already under {heading}.")

    # ruamel keeps comments, order and quoting, which PyYAML would drop.
    editor = YAML()
    editor.preserve_quotes = True
    editor.width = 10_000
    editor.indent(mapping=2, sequence=4, offset=2)
    document = editor.load(path.read_text(encoding="utf-8"))
    # PyYAML reads a bare yes as True and ruamel doesn't, so quote words like that.
    written = DoubleQuotedScalarString(new) if new.lower() in {"yes", "no", "on", "off"} else new
    if document["background"][heading] is None:
        document["background"][heading] = []
    if old is None:
        document["background"][heading].append(written)
        expected[heading].append(new)
    else:
        if old not in expected[heading]:
            raise ProfileError("That line has changed since you opened it. Try again.")
        spot = expected[heading].index(old)
        for lines, text in ((document["background"][heading], written), (expected[heading], new)):
            if new:
                lines[spot] = text
            else:
                del lines[spot]

    # Write beside the real file, read it back, and only then swap it in.
    draft = path.with_name("profile.new.yaml")
    try:
        with draft.open("w", encoding="utf-8") as file:
            editor.dump(document, file)
        saved = load(draft)
        if saved != profile:
            raise ProfileError("That change couldn't be saved safely, so nothing changed. "
                               f"Edit {path.name} by hand instead.")
        shutil.copy2(path, path.with_name("profile.backup.yaml"))
        shutil.copymode(path, draft)
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)
    return new


def signature(profile):
    return "\n".join([profile["name"], *map(str, profile.get("contact", []))])
