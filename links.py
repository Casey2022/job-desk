"""Links to job postings: checked and tidied. importer.py opens them."""

import re
from urllib.parse import parse_qs, urlsplit

MAX_LINK = 2000


def tidy(text):
    """A clean http(s) link, "" for an empty box, or None if it isn't a link.

    LinkedIn, Greenhouse, Lever and Ashby links shrink to the job's own
    address, so the same job always has the same link. Other sites keep theirs as typed,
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
    # These put the job in the path, so what follows it is tracking or a form.
    job = re.match(r"/[^/]+/(jobs/\d+|[0-9a-fA-F-]{36})", parts.path)
    if job and re.fullmatch(r"(job-)?boards\.greenhouse\.io|jobs\.(eu\.)?lever\.co|"
                            r"jobs\.ashbyhq\.com", host):
        return f"https://{host}{job.group()}"
    return text
