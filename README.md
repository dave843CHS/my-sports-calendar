# My Sports Calendar

A zero-dependency Python 3.12 script that pulls upcoming schedules and TV/streaming broadcast info from ESPN's public JSON API and generates a single master `.ics` calendar (`my-sports.ics`) for Fastmail Calendar, updated daily via GitHub Actions.

## Supported Leagues & Series

- **Team leagues (pro):** `nfl`, `nba`, `mlb`, `nhl`, `mls`
- **Team leagues (college):** `ncaaf`, `ncaab`, `ncaaw`
- **Full series:** `f1` (main Grand Prix race only — Practice, Qualifying, and Sprint sessions are filtered out)

## Setup

### 1. Push to GitHub

Create a **public** GitHub repository (required for a permanent, unauthenticated raw URL that Fastmail can poll) and push these files to `main`:

- `config.json`
- `generate_ics.py`
- `.github/workflows/update-calendar.yml`
- `README.md`

```bash
git init
git add config.json generate_ics.py .github/workflows/update-calendar.yml README.md
git commit -m "Initial sports calendar setup"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo>.git
git push -u origin main
```

Make sure **Settings → Actions → General → Workflow permissions** allows **Read and write permissions** (the workflow declares `permissions: contents: write`, though some account/org defaults override it).

### 2. Edit Your Teams

Update `config.json` with each team's ESPN abbreviation or numeric ESPN team ID, and toggle `"f1"` to `true` or `false`. Pushing changes on `main` to `config.json` or `generate_ics.py` automatically triggers the GitHub Action.

In the default `config.json`, Ohio State uses numeric ESPN team ID `"194"` across `ncaaf`, `ncaab`, and `ncaaw` to avoid ambiguity (`OSU` collides with Ohio State Newark in college football).

To run or test locally:

```bash
python3 generate_ics.py
# Or with custom paths:
python3 generate_ics.py --config config.json --output /tmp/test.ics
```

The script retries transient ESPN failures and exits without overwriting `my-sports.ics` if a required feed fails. Games whose start time is still unannounced (`timeValid: false`) are written as all-day events in US Eastern time with `Time: TBD` in the description instead of fake midnight blocks.

### 3. Get the Raw `.ics` URL

Once the **Update Sports Calendar** workflow finishes (scheduled daily at `0 11 * * *` UTC — 6:00 AM EST / 7:00 AM EDT — or triggered manually via **Actions → Update Sports Calendar → Run workflow**), open `my-sports.ics` on GitHub and click **Raw**. The URL will look like:

```text
https://raw.githubusercontent.com/<your-username>/<your-repo>/main/my-sports.ics
```

### 4. Subscribe in Fastmail

1. Open Fastmail and go to **Settings → Calendars**.
2. Click **Add subscription**.
3. Paste your raw GitHub URL (`https://raw.githubusercontent.com/.../my-sports.ics`).
4. Save — Fastmail refreshes the subscription on its polling schedule (`REFRESH-INTERVAL` / `X-PUBLISHED-TTL` set to 12 hours).

## Looking Up ESPN Team Abbreviations

Verify exact abbreviations (or numeric team IDs for ambiguous college teams) directly from ESPN's public teams endpoint in your browser:

- NFL: `https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams`
- NBA: `https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams`
- MLB: `https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/teams`
- NHL: `https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/teams`
- MLS: `https://site.api.espn.com/apis/site/v2/sports/soccer/usa.1/teams`
- NCAAF: `https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams?limit=1000`
- NCAAB: `https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams?limit=1000`
- NCAAW: `https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/teams?limit=1000`

Search the JSON for your team's `displayName` and copy its `abbreviation` (or numeric `id` if two schools share an abbreviation).
