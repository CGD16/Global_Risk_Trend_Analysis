# Global Risk Trends

**Website: [cgd16.github.io/Global_Risk_Trend_Analysis](https://cgd16.github.io/Global_Risk_Trend_Analysis/)**
(Anyone can open the page; a password is required to read the briefings. The password is nz4d2-5v4vx-dr7d7-fv9t6-gzyqf)

A project by [@CGD16](https://github.com/CGD16) and [@tintinTra](https://github.com/tintinTra).

A multi-agent pipeline that turns the world's news of the last 24 hours into a daily,
fact-checked risk briefing: a website with one tile per day and an email newsletter.

Stories are sorted into the five categories of the
[WEF Global Risks Report 2026](https://www.weforum.org/publications/global-risks-report-2026):
Economic, Environmental, Geopolitical, Societal and Technological. By default the language
model runs on your own computer; a [daily run on GitHub](#daily-run-without-your-computer) with
Gemini is prepared. This is an independent project, not affiliated with the WEF.

- [How it works](#how-it-works)
- [Status](#status)
- [Setup](#setup)
- [Usage](#usage)
- [Newsletter](#newsletter)
- [Website for selected people](#website-for-selected-people)
- [Daily run without your computer](#daily-run-without-your-computer)
- [Configuration](#configuration)
- [API](#api)
- [Project structure](#project-structure)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [License](#license)

## How it works

```text
WEF report (PDF) ──► 1. Taxonomy agent   once: 33 risks and search keywords
                              │
RSS feeds, Tavily ──► 2. News agent      daily: collect, classify, group, fact-check
                              │
                      3. Eval agent      score 0-100, select up to 25 stories
                              │
                      4. Publisher       website and email newsletter
```

The model classifies, groups, summarizes and compares texts. Everything that must be
reliable is plain code: time window, allowed sources, links, dates, totals and selection.

**Two-source rule.** A story is published only if two independent sources confirm its
central event. Reprinted agency reports do not count as a second source. If only one source
is known, the agent looks for another one. Unconfirmed stories are stored with the reason,
but never published.

**Stepwise search.** The goal is at least three stories per category:

1. Search with the keywords of the risks, compare all loaded articles, and look up the most
   important open events.
2. With fewer than three confirmed stories: search with a broad term such as `global economy
   news`.
3. Still fewer: repeat this with regional and specialist media only (`"specialist": true` in
   `data/news_sources.json`).

If two sources still cannot be found, the category stays below three; nothing is made up.

**Open events.** If an event only lacked a second source, the next run compares it with the new
articles, up to five events per category. This costs no search. It is published only if a new
article confirms it and the older one can still be read.

**Risk table and charts.** The start page ranks all 33 risks and shows how many places each one
gained or lost. The reader chooses the comparison (day, week, month, year) and the view: table,
the five categories, heatmap, knowledge graph, comparison with the ranks of the WEF report or rank
over time.
Periods without enough data cannot be chosen yet. Points are the average of dominance (share of
articles) and importance (highest confirmed score). They measure attention in the news, not
the actual risk. The history is read from `dist/news/`, which is not in Git. Back that folder
up, or save it encrypted with `src.publish.state` as described
[below](#daily-run-without-your-computer).

**Knowledge graph.** Every point is an article; a click shows its connections and the link to the
original. Two stories are connected if they share a specific topic such as "El Niño" or "Nvidia",
or if an article itself says that one led to the other. The model only proposes connections. Code
checks that a topic occurs in the story and that the quoted passage is literally in the article,
and a second model pass judges the passage. The page shows an own sentence, never the quote.
Unconfirmed stories are included, drawn as outlines, after a check of their headline. The graph is
created after the newsletter, so a failure never delays it. For earlier days run
`uv run --env-file .env python -m src.agents.graph_agent 2026-12-23`; delete the file
`dist/news/<day>_graph.json` first to create it again.

**Search.** `search.html` lists the stories of all issues and filters them by risk, category and
words in the headline, risk or source. The risk named below each headline leads there.

**Boundaries.** Only articles of the last 24 hours with a clear publication time (48 hours for the
first source of an open event), only English
and German editions, and every event only once, even if it fits two categories.

**Fact check.** A second pass compares the headline and every sentence with the source texts.
Unsupported or contradicted sentences are removed, and figures must occur literally in a
source. Each remaining sentence links to its sources, for example `[1][2]`.

**Scoring.** The rubric is fixed in `data/scoring_rubric.json`, so that days stay comparable:
systemic impact (35), novelty or escalation (25), urgency (20), source reliability (20).
The three best stories of each category are selected first, the rest by score.

The rules are documented in [docs/editorial_principles.md](docs/editorial_principles.md)
and [docs/source_policy.md](docs/source_policy.md) (both in German).

> **Limits.** The same model writes and checks the texts, so errors can remain. Read an issue
> before sending it to others. Several sources permit only private, non-commercial use; clear
> the rights before you publish the website or send the newsletter to third parties.

## Status

As of 2026-12-24:

| Part | State |
| --- | --- |
| Taxonomy agent | Run with a real model, all 33 risks found |
| News agent and eval agent | Run with live news: 231 articles, 8 confirmed stories, about 7 minutes on an RTX 4090 |
| Website | [Online](https://cgd16.github.io/Global_Risk_Trend_Analysis/), encrypted; password, navigation and dark mode checked in Firefox |
| Email delivery | Real emails sent through Brevo, including the welcome email for new members |
| `src.daily` as one run, 5:00 timer | Installed, not yet run end to end |
| Daily run on GitHub with Gemini | Prepared; the model was tested with example sentences only, the workflow has not run yet |

Known gaps: few permitted sources, so categories such as Environmental can stay empty; no NewsAPI integration, English output only.

## Setup

Requirements: Linux, [uv](https://docs.astral.sh/uv/), a local model served by Ollama or
Docker Model Runner, and a [Tavily](https://tavily.com) API key. uv installs Python 3.12 itself.

```bash
git clone https://github.com/CGD16/Global_Risk_Trend_Analysis.git
cd Global_Risk_Trend_Analysis
uv sync
cp .env_example .env      # then fill in your values
```

Choose one model backend and add its lines to `.env`:

**Ollama** (used for the runs above; the 27B model needs about 18 GB of GPU memory)

```bash
ollama pull qwen3.5:27b
```

```env
LLM_BACKEND_ollama=ollama
LLM_BASE_URL_ollama=http://localhost:11434/v1
LLM_MODEL_4090=qwen3.5:27b
```

**Docker Model Runner** (about 6 to 8 GB; these values are also the defaults)

```bash
docker model pull ai/qwen3.5:9B-UD-Q4_K_XL
```

```env
LLM_BACKEND_docker=docker
LLM_BASE_URL_docker=http://localhost:12434/engines/v1
LLM_MODEL_3060=ai/qwen3.5:9B-UD-Q4_K_XL
```

`.env` is not loaded automatically. Every command below passes it with `--env-file .env`.
Check which backend is active:

```bash
uv run --env-file .env python -c "import src.llm.client as c; print(c.BACKEND, c.BASE_URL, c.MODEL)"
```

## Usage

Create today's briefing. This collects, checks, scores and publishes, but sends nothing:

```bash
uv run --env-file .env python -m src.daily
```

Open the website directly, or through the API:

```bash
xdg-open dist/site/index.html

uv run --env-file .env uvicorn src.api.main:app --reload
# then open http://127.0.0.1:8000/site/
```

The steps can also be run separately:

| Command | Result |
| --- | --- |
| `uv run --env-file .env python -m src.agents.taxonomy_agent` | `data/taxonomy_2026.json`; replaced only with `--force` |
| `uv run --env-file .env python -m src.agents.news_agent` | `dist/news/<date>.json`; limit with `--categories Economic` |
| `uv run --env-file .env python -m src.agents.eval_agent` | `dist/news/<date>_ranking.json` |
| `uv run python -m src.publish.site` | Rebuilds `dist/site/` from the existing rankings |

A full run uses up to 32 Tavily searches. If today's ranking already exists, `src.daily`
reuses it instead of collecting again.

The taxonomy is already in the repository. Its risk names come from the report, but the
keywords are suggestions of the model and can be edited by hand.

## Newsletter

The email has the same seven boxes as the page of the day: Summary, Top News and the five
categories.

1. Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER` and `SMTP_PASSWORD` in `.env`. Use an app
   password if your provider offers one. Port 465 uses TLS, other ports use STARTTLS.
2. Copy `recipients.example.txt` to `recipients.txt` and add one person per line. Start with
   only yourself, and add others only with their consent.
3. Send a first issue:

   ```bash
   uv run --env-file .env python -m src.daily --send
   ```

Everyone gets a separate email and cannot see the other addresses. Nobody receives the issue
of a day twice.

New members do not have to wait until 5:00: about a minute after `recipients.txt` was saved,
everyone who never received an issue gets the latest one. The delay prevents emails to
half-typed addresses. To do it by hand: `uv run --env-file .env python -m src.publish.welcome`.

To send it daily at 5:00 and to welcome new members, install the systemd units. The run starts at 4:30 and waits until
5:00 before sending. If the computer is off, the run is made up after the next start.

```bash
mkdir -p ~/.config/systemd/user
for f in daily.service daily.timer welcome.service welcome.path; do
  sed "s|__PROJECT__|$PWD|; s|__UV__|$(command -v uv)|" deploy/global-risk-$f \
    > ~/.config/systemd/user/global-risk-$f
done
systemctl --user daemon-reload
systemctl --user enable --now global-risk-daily.timer global-risk-welcome.path
loginctl enable-linger "$USER"      # also run while you are not logged in
```

```bash
systemctl --user list-timers global-risk-daily.timer     # next run
journalctl --user -u global-risk-daily.service           # log
journalctl --user -u global-risk-welcome.service         # log of the welcome emails
systemctl --user disable --now global-risk-daily.timer   # switch off
```

### Sign-up on the website

An email field in the header, also on the password page, lets readers sign up themselves.
The website is static, so the field sends the address to a form hosted by Brevo, which answers
in a new tab. Brevo stores the address in a contact list, and every daily run sends to
`recipients.txt` plus this list.

1. In Brevo, create a contact list and a sign-up form for it. Choose **double opt-in**
   (confirmation by email), otherwise anyone can sign up other people. The email address must
   be the only required field, and the form must not use a captcha: the field on the website
   cannot answer one.
2. Create an API key in Brevo. If Brevo blocks unknown IP addresses for API keys, switch this
   off: the servers of GitHub change their address with every run.
3. Set `SIGNUP_URL` (public link of the form, `https://….sibforms.com/serve/…`), `BREVO_API_KEY` and `BREVO_LIST_ID` in `.env`.
4. For the run on GitHub, repeat `uv run --env-file .env python -m src.server setup`.
   The field appears the next time the website is published.

Set the `IMPRINT_*` values as well, so that the privacy policy is published with the field. Its
text is in `src/publish/privacy.py`; keep it in line with your Brevo settings.

New subscribers get their first issue with the next daily run. If someone unsubscribes by
reply, block the contact in Brevo; blocked contacts get nothing, even if they are in
`recipients.txt`. If the list cannot be read, only `recipients.txt` is used and the run is
marked as failed.

## Website for selected people

The website can be published on GitHub Pages. GitHub Pages is public, so the pages are
encrypted on your computer first (AES-256-GCM, key derived with PBKDF2). Readers enter a shared
password and their browser decrypts the page. Without it only a password form is visible.

1. Create a long random password and add it to `.env` as `SITE_PASSWORD`. Everyone can download
   the encrypted files, so a short password could be guessed:

   ```bash
   uv run python -c "import secrets; print(secrets.token_urlsafe(18))"
   ```

2. Publish the website. This replaces the branch `gh-pages` of your repository:

   ```bash
   uv run --env-file .env python -m src.publish.deploy
   ```

3. In the repository on GitHub, open *Settings > Pages* and choose the branch `gh-pages` with
   the folder `/ (root)`.
4. Set `SITE_URL` to the address, for example `https://<user>.github.io/<repository>`.

From then on the daily run publishes the website before it sends the newsletter. If that
fails, the newsletter is sent anyway.

Give the password to your readers personally. To shut someone out, change `SITE_PASSWORD` and
publish again; pages that were copied before stay readable with the old password.

## Daily run without your computer

GitHub Actions can do the daily run, so that your computer may be off. Standard runners are free
for public repositories. They have no graphics card, so Gemini replaces the local model
there: **the article texts are sent to Google.** Locally nothing changes; Gemini is only used
with `LLM_PROVIDER=gemini`.

1. Create an API key in [Google AI Studio](https://aistudio.google.com/apikey). Its
   [rate limits](https://aistudio.google.com/rate-limit) must allow roughly 200 requests a day.
2. Add `GEMINI_API_KEY` and `STATE_KEY` (at least 32 random characters) to `.env`.
   `SITE_PASSWORD` and the mail settings are needed as well.
3. Commit and push `.github/workflows/daily.yml` to the default branch.
4. Store the settings and recipients as encrypted GitHub secrets, then start a trial run that
   publishes and sends nothing:

   ```bash
   uv run --env-file .env python -m src.server setup
   gh workflow run daily.yml -f task=check
   ```

5. If the trial run is good, upload the history and let the server take over. Switch off the
   local units first, otherwise everyone gets two emails:

   ```bash
   systemctl --user disable --now global-risk-daily.timer global-risk-welcome.path
   uv run --env-file .env python -m src.publish.state save
   gh variable set SEND_DAILY --body true
   for f in members.service members.path; do
     sed "s|__PROJECT__|$PWD|; s|__UV__|$(command -v uv)|" deploy/global-risk-$f \
       > ~/.config/systemd/user/global-risk-$f
   done
   systemctl --user daemon-reload
   systemctl --user enable --now global-risk-members.path
   ```

You still edit `recipients.txt` on your computer. After saving, the list is sent to the
server, which welcomes new members.

The news history and the delivery log are kept in the branch `state`, encrypted with
`STATE_KEY`. Get a copy with `uv run --env-file .env python -m src.publish.state load`.
Keep `STATE_KEY` in a safe place and do not give it to readers; the history is lost without it.

GitHub can start scheduled runs late, so the run begins at 3:37. It may also switch off the
schedule after 60 days without activity in the repository. Optional repository variables:
`GEMINI_MODEL` and `GEMINI_RPM` (requests per minute, default 10).

To go back: `gh variable set SEND_DAILY --body false`, load the history, disable
`global-risk-members.path` and enable the two local units again.

## Configuration

Environment variables in `.env`:

| Variable | Purpose |
| --- | --- |
| `TAVILY_API_KEY` | Required for the news agent and `/research/search` |
| `LLM_BACKEND_ollama`, `LLM_BASE_URL_ollama`, `LLM_MODEL_4090` | Ollama; used first if set |
| `LLM_BACKEND_docker`, `LLM_BASE_URL_docker`, `LLM_MODEL_3060` | Docker Model Runner |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | Required for sending; the default port is 465 |
| `SMTP_FROM` | Sender address, if it differs from the SMTP login (for example with Brevo) |
| `GEMINI_API_KEY`, `STATE_KEY` | Only for the [daily run on GitHub](#daily-run-without-your-computer) |
| `SITE_PASSWORD` | Optional, publishes the [encrypted website](#website-for-selected-people); at least 16 characters |
| `IMPRINT_NAME`, `IMPRINT_STREET`, `IMPRINT_CITY`, `IMPRINT_EMAIL` | Legal notice (Impressum) and privacy policy (Datenschutzerklärung), public without a password; they appear only if all four are set |
| `SIGNUP_URL`, `BREVO_API_KEY`, `BREVO_LIST_ID` | Optional, all three together: [sign-up on the website](#sign-up-on-the-website) |
| `SITE_URL` | Optional public address of the website, links the name in the email to the start page and adds "View in browser" |

`OPENAI_API_KEY` and `NEWS_API_KEY` in `.env_example` are not used at present.

Files you can edit:

| File | Content |
| --- | --- |
| `data/wef_ranks_2026.json` | Ranks of the 33 risks as printed in the WEF report (figure 10) |
| `data/news_sources.json` | Permitted publishers with domains and RSS feeds |
| `data/scoring_rubric.json` | Explanation of the scoring criteria; the maximum points are also fixed in the code |
| `data/taxonomy_2026.json` | Risks and search keywords |
| `prompts/*.md` | Instructions for the model |

Before adding a source, check its `robots.txt` and terms of use as described in
[docs/source_policy.md](docs/source_policy.md). Sources that reserve AI use or text mining,
such as BBC, Financial Times or Tagesschau, are excluded on purpose.

## API

Start it with `uv run --env-file .env uvicorn src.api.main:app --reload`.
Interactive documentation: http://127.0.0.1:8000/docs

| Endpoint | Purpose |
| --- | --- |
| `GET /site/` | Website with the daily briefings |
| `GET /health` | Shows that the API runs; does not check the model |
| `GET /llm/test` | Tests the connection to the model |
| `POST /research/queries` | Generates search queries for a topic |
| `POST /research/search` | Generates queries and runs up to three Tavily searches |

```bash
curl -X POST http://127.0.0.1:8000/research/search \
  -H 'Content-Type: application/json' \
  -d '{"topic":"Geopolitical risks","days":7}'
```

The `/research` endpoints are the earlier, topic-based research agent. They search the whole
web and are independent of the daily briefing and its source list. Invalid requests return
`422`, a missing Tavily key `503`, and failures of the model or the search `502`.

## Project structure

```text
src/
├── daily.py             # Daily run: collect, score, publish, send
├── server.py            # Settings and members for the run on GitHub
├── agents/              # taxonomy_agent, news_agent, eval_agent, graph_agent, research_agent
├── publish/             # Page and email layout, website, email delivery
├── tools/               # RSS, Tavily, article pages, WEF report
├── schemas/             # Validated data structures
├── llm/client.py        # Connection to the local model or Gemini
└── api/                 # FastAPI application and routes
data/                    # Taxonomy, news sources, scoring rubric
prompts/                 # Instructions for the model
docs/                    # Editorial principles and source policy
deploy/                  # systemd units: daily run, welcome email, members for GitHub
.github/workflows/       # Daily run on GitHub Actions
tests/                   # Tests with simulated model, search and mail server
dist/                    # Generated files, ignored by Git
├── news/                # Collected news, rankings, delivery log
├── site/                # Website
├── cache/               # Downloaded WEF report
└── runs/                # Debug output of the research agent
```

## Development

```bash
uv run pytest              # needs no model, API key or network
uv run ruff check src tests
uv add <package>           # add a dependency
```

Article texts are treated as untrusted data: they are never executed, never followed as
instructions, and escaped in the website and the email. Full article texts are only kept in
memory during a run.

## Troubleshooting

| Symptom | Cause and solution |
| --- | --- |
| `APITimeoutError` or very slow runs | The model runs on the CPU. `ollama ps` should show `100% GPU`; check the driver with `nvidia-smi`. |
| `502` on `/llm/test` | Model name or address is wrong. Check the active backend as shown in [Setup](#setup). |
| `Tavily is not configured` | `TAVILY_API_KEY` is missing, or the command was started without `--env-file .env`. |
| `Tavily search failed (HTTP 401 ...)` | The key is invalid or was revoked. Create a new one at [app.tavily.com](https://app.tavily.com). The run continues with RSS feeds only. |
| `Missing in .env: SMTP_...` | The mail settings are incomplete. |
| `Website not published: git push failed` | Check with `ssh -T git@github.com` that this computer may push to GitHub. |
| Few or no stories | Often expected: only stories with two independent sources are published. See `unconfirmed` in `dist/news/<date>.json`. |
| `500` on `/site/` | The website has not been built yet. Run `src.daily` first. |
| `Address already in use` | Another server uses port 8000. Stop it, or start with `--port 8001`. |

## License

No license has been chosen yet. Without a license file, others may not reuse the code.
