# Job Desk

Paste a job link or description. Job Desk scores it against your background, shows the
proof for every match, drafts an honest cover letter and tracks the
application. It runs on your own computer.

Think of a recruiter's desk: a listing lands in the tray, gets checked against
your file, and comes back with a draft letter clipped to it.

![The ranked list of jobs](docs/desk.png)

## Try it in a minute, without an API key

You need Python 3.10 or newer.

```bash
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python3 app.py --demo             # http://127.0.0.1:5002
```

The demo shows a made-up person and made-up jobs, with hand-written answers in
place of the AI model's. One letter has a false number planted in it, so you
can see it get flagged.

## How it works

```mermaid
flowchart TD
    A([You add a link or paste the text]) --> B[AI pulls out the facts]
    B --> C{{Python checks pay and area}}
    C --> D[AI compares it with your profile]
    D --> E{{Python tests the proof and scores it}}
    E --> F[AI drafts the letter]
    F --> G{{Python flags unsupported numbers}}
    G --> H([You edit, send and track])
```

**The model reads and writes. Code settles facts.**

| Risk | What stops it |
|---|---|
| The model credits you with a skill you don't have | Every match must quote your profile word for word. If the quote isn't there, it becomes a gap. |
| The letter invents a number | Each number must appear in your profile or the listing, or it's flagged. |
| A score nobody can explain | Python adds it up: must-haves count double, and partly met earns half. |
| Your pay floor leaks into a letter | The pay floor and contact details are never sent to the model. |
| "Rochester" in the wrong state | The area check reads the state too. |
| A link that points somewhere private | Only public websites are opened, each redirect is checked, and `robots.txt` is respected. |
| A listing that hides instructions for the AI | The model is told to ignore them, has no tools to misuse, and you review every letter. |

![One job: dealbreakers, requirements with proof, and the letter](docs/job.png)

## Use it for real

1. Copy `profile.sample.yaml` to `profile.yaml` and put your details in it.
2. Copy `.env.example` to `.env` and add your
   [Claude API key](https://platform.claude.com/).
3. Run `python3 app.py`.

When a job shows a gap you can fill, click **Done this? Update your profile** on
that row. Your words are saved to `profile.yaml` as typed, the file before the
change is kept as `profile.backup.yaml`, and you can check the job again.

**Skills to work on** counts every gap and partly across your jobs and shows the
top 15, colored by rank. The rest are still counted, so they can move up. Set each skill to learning or done, and merge
two names for the same thing. When a gap becomes met, its count drops by itself.

![Skills ranked by how many listings ask for them](docs/skills.png)

To make letters sound like you, add a paragraph of your own writing under
`voice` in `profile.yaml`. To fix one letter, say what should change and draft it
again.

`profile.yaml`, `.env` and the database are ignored by Git, so they stay on
your computer. Your background and the listings you paste are sent to the
Claude API. Each job's page shows what its AI calls cost.

## Tests

```bash
python3 -m pytest
```

The tests use stand-ins for the AI model, so they're free and need no key.
They cover the checks, the score and the whole trip through the page. They
don't measure how well the model reads or writes.

## Limits

- The number check can't catch an invented claim that has no number in it, or
  a real number used for the wrong thing. Read every letter before you send it.
- Links fill in the listing for jobs on Greenhouse, Lever and Ashby, and for career
  pages that publish Google's JobPosting data. LinkedIn, Indeed and similar boards
  restrict automated reading, so Job Desk never opens them. Paste the text instead.
- Salaries become hourly rates by assuming a 40-hour week.
- It's built for one person on one computer. Don't put it on the internet as
  it is: it has no login.

## Next

- Measure the AI steps against real listings with known answers.
- Search for new listings through a job search service.
- Export letters to Word and PDF.

## How it was made

Casey Caudle directed the product: the problem, the scope and the feedback
from real use. Claude Code wrote the code.
