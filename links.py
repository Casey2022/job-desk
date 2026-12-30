"""Links to job postings: checked and tidied, never opened."""

import re
from urllib.parse import parse_qs, urlsplit

MAX_LINK = 2000


def tidy(text):
    """A clean http(s) link, "" for an empty box, or None if it isn't a link.

    LinkedIn's long tracking links shrink to the job's own address, so the
    same job always has the same link. Other sites keep theirs as typed,
    since some need the part after the question mark.
    """
    text = text.strip()
    if not text:
        return ""
    if re.match(r"[\w-]+(\.[\w-]+)+(/|$)", text):  # typed without https://
        text = "https://" + text
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or "." not in host \
            or len(text) > MAX_LINK or re.search(r"\s", text):
        return None
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        number = re.match(r"/jobs/view/(?:[^/]*-)?(\d+)/?$", parts.path)
        number = number.group(1) if number else parse_qs(parts.query).get("currentJobId", [""])[0]
        if parts.path.startswith("/jobs") and re.fullmatch(r"\d+", number):
            return f"https://www.linkedin.com/jobs/view/{number}/"
    return text
