"""Fill in a listing from its link.

Three ways in, tried by address:

1. Greenhouse, Lever and Ashby publish their customers' open jobs as data
   for anyone to read, so those are asked directly.
2. Many other career pages carry a hidden "JobPosting" block, the one Google
   reads for job search. That gets used if the site's robots.txt allows it.
3. LinkedIn, Indeed and similar boards restrict automated reading, so they're
   never contacted. You paste the text instead.

Nothing here guesses. If a page has no job data, it says so.
"""

import html
import ipaddress
import json
import re
import socket
import time
from datetime import date
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests

AGENT = "JobDesk"
HEADERS = {"User-Agent": f"{AGENT}/1.0 (personal job search tool)"}
MAX_BYTES = 8_000_000
SECONDS = 20
PASTE = "Open it, copy the whole description and paste that instead."
CLOSED_BOARDS = {"linkedin.com": "LinkedIn", "lnkd.in": "LinkedIn", "indeed.com": "Indeed",
                 "indeed.to": "Indeed", "glassdoor.com": "Glassdoor",
                 "ziprecruiter.com": "ZipRecruiter"}


class ImportProblem(Exception):
    """The listing couldn't be filled in, said in words the page can show."""


# Fetching

def _check_public(url):
    """Only ordinary websites: never this computer or the home network."""
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        port = -1
    if parts.scheme not in ("http", "https") or not parts.hostname or port not in (None, 80, 443):
        raise ImportProblem(f"Job Desk can't open that address. {PASTE}")
    try:
        found = socket.getaddrinfo(parts.hostname, None)
    except (OSError, UnicodeError) as error:
        raise ImportProblem("Couldn't find that website. Check the link and your internet "
                            "connection.") from error
    if not all(ipaddress.ip_address(item[4][0].split("%")[0]).is_global for item in found):
        raise ImportProblem(f"Job Desk can't open that address. {PASTE}")


def _get(url):
    """Returns (status, text, final address). Each redirect is checked too."""
    deadline = time.monotonic() + SECONDS
    try:
        for _ in range(6):
            _check_public(url)
            with requests.get(url, headers=HEADERS, timeout=10, stream=True,
                              allow_redirects=False) as reply:
                if reply.is_redirect:
                    url = urljoin(url, reply.headers["Location"])
                    continue
                body = b""
                for chunk in reply.iter_content(65536):
                    body += chunk
                    if len(body) > MAX_BYTES or time.monotonic() > deadline:
                        raise ImportProblem(f"That page is too big or too slow. {PASTE}")
                declared = "charset" in reply.headers.get("Content-Type", "").lower()
                coding = reply.encoding if declared and reply.encoding else "utf-8"
                try:
                    return reply.status_code, body.decode(coding, "replace"), url
                except LookupError:  # an encoding nobody has heard of
                    return reply.status_code, body.decode("utf-8", "replace"), url
    except requests.RequestException as error:
        raise ImportProblem(f"That site didn't answer. {PASTE}") from error
    raise ImportProblem(f"That link redirects too many times. {PASTE}")


def _check_status(status):
    if status in (404, 410):
        raise ImportProblem("That posting wasn't found, so the job may be closed.")
    if status != 200:
        raise ImportProblem(f"That site wouldn't share the page (error {status}). {PASTE}")


def _get_json(url):
    status, text, _ = _get(url)
    _check_status(status)
    try:
        return json.loads(text)
    except ValueError as error:
        raise ImportProblem(f"That site's answer made no sense. {PASTE}") from error


# Reading HTML

class _Reader(HTMLParser):
    """Collects the readable text of a page and its JSON-LD blocks."""

    BREAKS = {"p", "div", "br", "li", "ul", "ol", "tr", "section", "h1", "h2", "h3", "h4", "h5"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.blocks, self.inside = [], [], None

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            kind = (dict(attrs).get("type") or "").split(";")[0].strip().lower()
            self.inside = "data" if kind == "application/ld+json" else "skip"
            if self.inside == "data":
                self.blocks.append("")
        elif tag in self.BREAKS:
            self.text.append("\n- " if tag == "li" else "\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.inside = None
        elif tag in self.BREAKS:
            self.text.append("\n")

    def handle_data(self, data):
        if self.inside == "data":
            self.blocks[-1] += data
        elif self.inside is None:
            self.text.append(re.sub(r"\s+", " ", data))


def _read(page):
    reader = _Reader()
    reader.feed(page)
    reader.close()
    return reader


def plain(markup):
    """HTML as plain text, with list items as dashes."""
    if not isinstance(markup, str):
        return ""
    if re.search(r"&lt;/?\w", markup):  # escaped once more than it should be
        markup = html.unescape(markup)
    lines = [re.sub(r"[ \xa0]+", " ", line).strip() for line in
             "".join(_read(markup).text).split("\n")]
    text = "\n".join(line for line in lines if line != "-")
    text = re.sub(r"\n- *\n+", "\n- ", text)  # a dash alone belongs to the next line
    text = re.sub(r"\n\s*\n(?=- )", "\n", text)  # no gaps inside a list
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# Putting a listing together

def _words(value):
    return value.strip() if isinstance(value, str) else ""


def _dict(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else [] if value is None else [value]


def _pay(low, high, currency, period):
    amounts = [a for a in (low, high) if a not in (None, "", 0)]
    if not amounts:
        return ""
    shown = [f"{a:,.2f}".removesuffix(".00") if isinstance(a, (int, float)) else str(a)
             for a in amounts]
    return " ".join([_words(currency), " to ".join(dict.fromkeys(shown)), period]).strip()


def _listing(title, company, places, workplace, pay, body):
    """The same plain layout for every source. Missing facts are left out."""
    if not _words(title) or len(body) < 80:
        raise ImportProblem(f"That page has a job title but no full description. {PASTE}")
    places = "; ".join(dict.fromkeys(p for p in map(_words, places) if p))
    facts = [("Company", _words(company)), ("Location", places),
             ("Workplace", _words(workplace)), ("Pay", _words(pay))]
    return "\n".join([_words(title), *(f"{name}: {value}" for name, value in facts if value),
                      "", body])


# Source 1: hiring systems with public job data

def _greenhouse(token, number):
    job = _dict(_get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(token, safe='')}"
                          f"/jobs/{quote(number, safe='')}?pay_transparency=true"))
    pay = "; ".join(filter(None, (
        " ".join(filter(None, (_words(r.get("title")),
                               _pay((r.get("min_cents") or 0) / 100, (r.get("max_cents") or 0) / 100,
                                    r.get("currency_type"), ""))))
        for r in map(_dict, _list(job.get("pay_input_ranges")))
        if r.get("min_cents") or r.get("max_cents"))))
    return _listing(job.get("title"), job.get("company_name") or token,
                    [_dict(job.get("location")).get("name")], "", pay, plain(job.get("content")))


def _lever(region, site, number):
    job = _dict(_get_json(f"https://api.{region}lever.co/v0/postings/{quote(site, safe='')}/{number}"))
    where = _dict(job.get("categories"))
    salary = _dict(job.get("salaryRange"))
    workplace = _words(job.get("workplaceType"))
    body = [_words(job.get("descriptionPlain")) or plain(job.get("description"))]
    for part in map(_dict, _list(job.get("lists"))):
        body.append(f"{_words(part.get('text'))}\n{plain(part.get('content'))}")
    body += [_words(job.get("salaryDescriptionPlain")), _words(job.get("additionalPlain"))]
    return _listing(job.get("text"), site,
                    _list(where.get("allLocations")) or [where.get("location")],
                    "" if workplace == "unspecified" else workplace,
                    _pay(salary.get("min"), salary.get("max"), salary.get("currency"),
                         _words(salary.get("interval")).replace("-", " ")),
                    "\n\n".join(filter(None, body)))


def _ashby(board, number):
    data = _dict(_get_json(f"https://api.ashbyhq.com/posting-api/job-board/{quote(board, safe='')}"
                           "?includeCompensation=true"))
    for job in map(_dict, _list(data.get("jobs"))):
        if number.lower() in _words(job.get("jobUrl")).lower():
            pay = _dict(job.get("compensation"))
            others = [_dict(p).get("location") for p in _list(job.get("secondaryLocations"))]
            return _listing(job.get("title"), board, [job.get("location"), *others],
                            job.get("workplaceType") or ("Remote" if job.get("isRemote") else ""),
                            pay.get("compensationTierSummary")
                            or pay.get("scrapeableCompensationSalarySummary"),
                            _words(job.get("descriptionPlain")) or plain(job.get("descriptionHtml")))
    raise ImportProblem("That posting isn't on the company's job board, so the job may be closed.")


# Source 2: the JobPosting block on a career page

def _postings(value):
    """Every JobPosting in a JSON-LD block, however deeply it's nested."""
    if isinstance(value, list):
        return [found for item in value for found in _postings(item)]
    if not isinstance(value, dict):
        return []
    if "JobPosting" in _list(value.get("@type")):
        return [value]
    return [found for item in value.values() if isinstance(item, (dict, list))
            for found in _postings(item)]


def _place(value):
    address = _dict(value).get("address")
    if isinstance(address, str):
        return address
    address = _dict(address)
    country = address.get("addressCountry")
    country = _dict(country).get("name") or country
    parts = [address.get("addressLocality"), address.get("addressRegion"), country]
    return ", ".join(filter(None, map(_words, parts)))


def _from_block(job):
    salary = _dict(job.get("baseSalary"))
    amount = salary.get("value")
    if not isinstance(amount, dict):
        amount = {"value": amount}
    low = amount.get("minValue") or amount.get("value")
    unit = _words(amount.get("unitText") or salary.get("unitText")).lower()
    remote = "TELECOMMUTE" in _list(job.get("jobLocationType"))
    company = job.get("hiringOrganization")
    return _listing(html.unescape(_words(job.get("title"))),
                    html.unescape(_words(_dict(company).get("name") or company)),
                    [_place(p) for p in _list(job.get("jobLocation"))],
                    "Remote" if remote else "",
                    _pay(low, amount.get("maxValue"), salary.get("currency"),
                         f"per {unit}" if unit else ""),
                    plain(job.get("description")))


def _allowed(url):
    """Ask the site's robots.txt whether programs may read this page."""
    status, text, _ = _get(urljoin(url, "/robots.txt"))
    if status >= 500:
        return False
    if status != 200:
        return True  # no rules
    rules = RobotFileParser()
    rules.parse(text.splitlines())
    return rules.can_fetch(AGENT, url)


def _career_page(url):
    if not _allowed(url):
        raise ImportProblem(f"That site asks programs not to read its job pages. {PASTE}")
    status, page, final = _get(url)
    _check_not_closed_board(final)
    _check_status(status)
    jobs = []
    for block in _read(page).blocks:
        try:
            jobs += _postings(json.loads(block, strict=False))
        except (ValueError, RecursionError):
            continue
    if not jobs:
        raise ImportProblem(f"That page doesn't share its job details in a form Job Desk can "
                            f"read. {PASTE}")
    if len(jobs) > 1:
        raise ImportProblem("That page lists several jobs. Open the one you want and use its link.")
    ends = _words(jobs[0].get("validThrough"))[:10]
    try:
        if date.fromisoformat(ends) < date.today():
            raise ImportProblem(f"That posting says it closed on {ends}. If it's still open, "
                                "paste the text instead.")
    except ValueError:
        pass  # no end date, or one that can't be read
    return _from_block(jobs[0])


def _check_not_closed_board(url):
    host = (urlsplit(url).hostname or "").lower()
    for board, name in CLOSED_BOARDS.items():
        if host == board or host.endswith("." + board):
            raise ImportProblem(f"{name} restricts programs from reading its jobs, so Job Desk "
                                f"doesn't open it. {PASTE}")


def fetch(url):
    """The listing's text, or an ImportProblem that says what to do instead."""
    _check_not_closed_board(url)
    parts = urlsplit(url)
    host, path = (parts.hostname or "").lower(), parts.path
    if re.fullmatch(r"(job-)?boards\.greenhouse\.io", host):
        found = re.match(r"/([\w-]+)/jobs/(\d+)", path)
        if found:
            return _greenhouse(*found.groups())
        query = parse_qs(parts.query)
        if path.startswith("/embed/job_app") and "for" in query and "token" in query:
            return _greenhouse(query["for"][0], query["token"][0])
    lever = re.fullmatch(r"jobs\.(eu\.)?lever\.co", host)
    found = re.match(r"/([^/]+)/([0-9a-fA-F-]{36})", path)
    if lever and found:
        return _lever(lever.group(1) or "", unquote(found.group(1)), found.group(2))
    if host == "jobs.ashbyhq.com" and found:
        return _ashby(unquote(found.group(1)), found.group(2))
    return _career_page(url)
