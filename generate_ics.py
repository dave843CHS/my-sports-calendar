#!/usr/bin/env python3
"""Generate a single master .ics calendar (my-sports.ics) from ESPN's public JSON API.

Zero third-party dependencies — Python 3.12 standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = BASE_DIR / "config.json"
DEFAULT_OUTPUT_PATH = BASE_DIR / "my-sports.ics"

ESPN_SITE_API = "https://site.api.espn.com/apis/site/v2/sports"
USER_AGENT = "my-sports-ics/1.2 (https://github.com)"
REQUEST_TIMEOUT = 20
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 1.5
RETRYABLE_HTTP_CODES = frozenset({429, 500, 502, 503, 504})

F1_DURATION_HOURS = 2.0
F1_EXCLUDED_TOKENS = frozenset(
    {
        "practice",
        "qual",
        "qualifying",
        "sprint",
        "shootout",
        "warmup",
        "test",
        "fp1",
        "fp2",
        "fp3",
        "ss",
        "sr",
    }
)

try:
    EASTERN_TZ: timezone | ZoneInfo = ZoneInfo("America/New_York")
except ZoneInfoNotFoundError:
    # Minimal fallback if system tzdata is unavailable; Linux/GitHub runners include it.
    EASTERN_TZ = timezone(timedelta(hours=-5))


@dataclass(frozen=True)
class LeagueConfig:
    key: str
    label: str
    sport: str
    slug: str
    duration_hours: float

    @property
    def teams_url(self) -> str:
        return f"{ESPN_SITE_API}/{self.sport}/{self.slug}/teams?limit=1000"

    def schedule_url(self, team_id: str, season_type: int | None = None) -> str:
        base = f"{ESPN_SITE_API}/{self.sport}/{self.slug}/teams/{team_id}/schedule"
        if season_type is not None:
            return f"{base}?seasontype={season_type}"
        return base


@dataclass(frozen=True)
class CalendarEvent:
    uid: str
    start_utc: datetime
    end_utc: datetime
    summary: str
    location: str
    description: str
    all_day: bool = False


LEAGUES: dict[str, LeagueConfig] = {
    "nfl": LeagueConfig("nfl", "NFL", "football", "nfl", 3.5),
    "nba": LeagueConfig("nba", "NBA", "basketball", "nba", 2.5),
    "mlb": LeagueConfig("mlb", "MLB", "baseball", "mlb", 3.0),
    "nhl": LeagueConfig("nhl", "NHL", "hockey", "nhl", 2.5),
    "mls": LeagueConfig("mls", "MLS", "soccer", "usa.1", 2.0),
    "ncaaf": LeagueConfig("ncaaf", "NCAAF", "football", "college-football", 3.5),
    "ncaab": LeagueConfig("ncaab", "NCAAB", "basketball", "mens-college-basketball", 2.0),
    "ncaaw": LeagueConfig("ncaaw", "NCAAW", "basketball", "womens-college-basketball", 2.0),
}


class FetchError(RuntimeError):
    """Raised when a required ESPN API endpoint fails after retries."""


def fetch_json(url: str, *, allow_not_found: bool = False) -> dict | None:
    """Fetch JSON with bounded retries and exponential backoff on transient failures."""
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    last_error: Exception | None = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with urlopen(req, timeout=REQUEST_TIMEOUT) as response:
                payload = json.loads(response.read().decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError(f"Expected JSON object, got {type(payload).__name__}")
                return payload
        except HTTPError as exc:
            if allow_not_found and exc.code in (400, 404):
                return None
            last_error = exc
            if exc.code not in RETRYABLE_HTTP_CODES or attempt == MAX_RETRIES:
                break
        except (URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
            last_error = exc
            if attempt == MAX_RETRIES:
                break

        time.sleep(RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1)))

    if allow_not_found:
        print(f"Warning: optional endpoint failed ({url}): {last_error}", file=sys.stderr)
        return None
    raise FetchError(f"Failed to fetch {url}: {last_error}")


def as_dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def as_list(value: object) -> list:
    return value if isinstance(value, list) else []


def first_non_empty_str(*values: object, default: str = "") -> str:
    for value in values:
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned:
                return cleaned
    return default


def parse_utc(value: object) -> datetime | None:
    """Parse an ESPN ISO-8601 timestamp into a timezone-aware UTC datetime."""
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_ics_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def escape_ics(text: str) -> str:
    """Escape text values according to RFC 5545 section 3.3.11."""
    return (
        text.replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace(";", r"\;")
        .replace(",", r"\,")
        .replace("\n", r"\n")
    )


def fold_ics_line(line: str, max_octets: int = 75) -> str:
    """Fold a content line at max_octets UTF-8 bytes without splitting characters."""
    if len(line.encode("utf-8")) <= max_octets:
        return line

    chunks: list[str] = []
    current: list[str] = []
    current_bytes = 0
    limit = max_octets

    for ch in line:
        ch_bytes = len(ch.encode("utf-8"))
        if current and current_bytes + ch_bytes > limit:
            chunks.append("".join(current))
            current = [ch]
            current_bytes = ch_bytes
            limit = max_octets - 1  # reserve 1 byte for the leading space
        else:
            current.append(ch)
            current_bytes += ch_bytes

    if current:
        chunks.append("".join(current))
    return "\r\n ".join(chunks)


def _extract_broadcast_names(obj: dict) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()

    def add(raw: object) -> None:
        if not isinstance(raw, str):
            return
        cleaned = raw.strip()
        lowered = cleaned.lower()
        if cleaned and lowered != "tbd" and lowered not in seen:
            seen.add(lowered)
            names.append(cleaned)

    def add_entry(entry: object) -> None:
        entry_dict = as_dict(entry)
        if not entry_dict:
            add(entry)
            return
        raw_names = entry_dict.get("names")
        if isinstance(raw_names, list):
            for item in raw_names:
                add(item)
        else:
            add(raw_names)
        media = entry_dict.get("media")
        if isinstance(media, dict):
            add(media.get("shortName"))
            add(media.get("name"))
        else:
            add(media)
        add(entry_dict.get("shortName"))

    for entry in as_list(obj.get("broadcasts")):
        add_entry(entry)

    if not names:
        for entry in as_list(obj.get("geoBroadcasts")):
            add_entry(entry)

    return names


def extract_broadcast(competition: dict, event: dict | None = None) -> str:
    """Return TV/streaming broadcast info from broadcasts -> geoBroadcasts -> 'TBD'."""
    names = _extract_broadcast_names(competition)
    if not names and event is not None:
        names = _extract_broadcast_names(event)
    return " / ".join(names) if names else "TBD"


def extract_venue(competition: dict, event: dict | None = None) -> str:
    """Return a clean venue or circuit name with optional city and state/country."""
    candidates: list[dict] = [as_dict(competition.get("venue"))]
    if event is not None:
        candidates.append(as_dict(event.get("circuit")))
        candidates.append(as_dict(event.get("venue")))

    for venue in candidates:
        if not venue:
            continue
        full_name = first_non_empty_str(venue.get("fullName"), venue.get("name"))
        raw_address = venue.get("address")
        if isinstance(raw_address, dict):
            city = first_non_empty_str(raw_address.get("city"))
            region = first_non_empty_str(raw_address.get("state"), raw_address.get("country"))
            location = ", ".join(part for part in (city, region) if part)
        elif isinstance(raw_address, str):
            location = raw_address.strip()
        else:
            location = ""

        if full_name and location and location.lower() not in full_name.lower():
            return f"{full_name} ({location})"
        if full_name:
            return full_name
        if location:
            return location

    return ""


def is_completed(obj: dict) -> bool:
    status_type = as_dict(as_dict(obj.get("status")).get("type"))
    return bool(status_type.get("completed")) or first_non_empty_str(status_type.get("state")).lower() == "post"


def is_time_tbd(competition: dict) -> bool:
    raw = competition.get("timeValid")
    if raw is False:
        return True
    if isinstance(raw, str) and raw.strip().lower() == "false":
        return True
    return False


def _iter_directory_teams(data: dict) -> list[dict]:
    """Yield team dicts from either nested sports[].leagues[].teams[] or flat teams[]."""
    teams: list[dict] = []
    for sport_entry in as_list(data.get("sports")):
        for league_entry in as_list(as_dict(sport_entry).get("leagues")):
            for wrapper in as_list(as_dict(league_entry).get("teams")):
                wrapper_dict = as_dict(wrapper)
                nested = as_dict(wrapper_dict.get("team"))
                teams.append(nested or wrapper_dict)

    if not teams:
        for wrapper in as_list(data.get("teams")):
            wrapper_dict = as_dict(wrapper)
            nested = as_dict(wrapper_dict.get("team"))
            teams.append(nested or wrapper_dict)

    return teams


def load_team_directory(
    league: LeagueConfig,
    cache: dict[str, tuple[dict[str, str], set[str]]],
) -> tuple[dict[str, str], set[str]]:
    """Fetch and cache (UPPERCASE abbr -> first team ID, ambiguous abbr set)."""
    if league.key in cache:
        return cache[league.key]

    data = fetch_json(league.teams_url)
    if data is None:
        return ({}, set())

    mapping: dict[str, str] = {}
    ambiguous: set[str] = set()

    for team in _iter_directory_teams(data):
        abbr = first_non_empty_str(team.get("abbreviation")).upper()
        team_id = str(team.get("id") or "").strip()
        if not abbr or not team_id:
            continue
        if abbr in mapping and mapping[abbr] != team_id:
            ambiguous.add(abbr)
        else:
            mapping[abbr] = team_id

    result = (mapping, ambiguous)
    # Only cache non-empty or valid directory responses so transient outages can retry later.
    if mapping:
        cache[league.key] = result
    return result


def resolve_team_id(
    league: LeagueConfig,
    team_ref: str,
    cache: dict[str, tuple[dict[str, str], set[str]]],
) -> str:
    """Resolve an ESPN team abbreviation (or numeric ID) to an ESPN team ID."""
    cleaned = team_ref.strip()
    if cleaned.isdigit():
        return cleaned

    try:
        mapping, ambiguous = load_team_directory(league, cache)
    except FetchError as exc:
        print(
            f"Warning: {league.label} team directory unavailable ({exc}); trying raw slug '{cleaned}'.",
            file=sys.stderr,
        )
        return cleaned.lower()

    upper = cleaned.upper()
    team_id = mapping.get(upper)
    if team_id:
        if upper in ambiguous:
            print(
                f"Warning: abbreviation '{cleaned}' is ambiguous in {league.label}; "
                f"resolved to ID {team_id}. Use a numeric ID in config.json to be explicit.",
                file=sys.stderr,
            )
        return team_id

    print(
        f"Warning: '{cleaned}' not found in {league.label} directory; trying raw slug.",
        file=sys.stderr,
    )
    return cleaned.lower()


def _pick_away_home(competitors: list) -> tuple[dict, dict]:
    """Extract (away_team, home_team) without assigning the same competitor to both slots."""
    away: dict | None = None
    home: dict | None = None
    unassigned: list[dict] = []

    for item in competitors:
        comp_dict = as_dict(item)
        team = as_dict(comp_dict.get("team"))
        if not team:
            continue
        side = first_non_empty_str(comp_dict.get("homeAway")).lower()
        if side == "away" and away is None:
            away = team
        elif side == "home" and home is None:
            home = team
        else:
            unassigned.append(team)

    if away is None and unassigned:
        away = unassigned.pop(0)
    if home is None and unassigned:
        home = unassigned.pop(0)

    return (away or {}, home or {})


def _build_description(title: str, venue_label: str, venue: str, broadcast: str, time_tbd: bool) -> str:
    lines = [title]
    if venue:
        lines.append(f"{venue_label}: {venue}")
    if time_tbd:
        lines.append("Time: TBD (start time not yet announced)")
    lines.append(f"Watch: {broadcast}")
    return "\n".join(lines)


def _extract_event_id(event: dict) -> str:
    raw_id = event.get("id")
    if raw_id is not None and str(raw_id).strip():
        return str(raw_id).strip()
    return first_non_empty_str(event.get("uid"))


def build_team_event(league: LeagueConfig, event: dict, now_utc: datetime) -> CalendarEvent | None:
    """Convert an ESPN team schedule event into a normalized CalendarEvent."""
    event_id = _extract_event_id(event)
    competitions = as_list(event.get("competitions"))
    comp = as_dict(competitions[0]) if competitions else {}

    if not event_id or is_completed(comp) or is_completed(event):
        return None

    start_utc = parse_utc(comp.get("date") or event.get("date"))
    if start_utc is None:
        return None

    time_tbd = is_time_tbd(comp)
    if time_tbd:
        event_date = start_utc.astimezone(EASTERN_TZ).date()
        if event_date < now_utc.astimezone(EASTERN_TZ).date():
            return None
        end_utc = start_utc + timedelta(days=1)
    else:
        if start_utc < now_utc:
            return None
        end_utc = start_utc + timedelta(hours=league.duration_hours)

    away, home = _pick_away_home(as_list(comp.get("competitors")))
    broadcast = extract_broadcast(comp, event)
    venue = extract_venue(comp, event)

    if away or home:
        away_abbr = first_non_empty_str(
            away.get("abbreviation"), away.get("shortDisplayName"), away.get("name"), away.get("location"), default="TBD"
        )
        home_abbr = first_non_empty_str(
            home.get("abbreviation"), home.get("shortDisplayName"), home.get("name"), home.get("location"), default="TBD"
        )
        away_full = first_non_empty_str(
            away.get("displayName"), away.get("name"), away.get("shortDisplayName"), away.get("location"), default=away_abbr
        )
        home_full = first_non_empty_str(
            home.get("displayName"), home.get("name"), home.get("shortDisplayName"), home.get("location"), default=home_abbr
        )
        summary = f"{league.label}: {away_abbr} @ {home_abbr}"
        title = f"{away_full} at {home_full}"
    else:
        fallback_short = first_non_empty_str(event.get("shortName"), event.get("name"), default="TBD")
        fallback_full = first_non_empty_str(event.get("name"), event.get("shortName"), default=fallback_short)
        summary = f"{league.label}: {fallback_short}"
        title = fallback_full

    return CalendarEvent(
        uid=f"{league.key}-{event_id}@mysports",
        start_utc=start_utc,
        end_utc=end_utc,
        summary=summary,
        location=broadcast,
        description=_build_description(title, "Venue", venue, broadcast, time_tbd=time_tbd),
        all_day=time_tbd,
    )


def fetch_team_events(
    league: LeagueConfig,
    team_ref: str,
    now_utc: datetime,
    cache: dict[str, tuple[dict[str, str], set[str]]],
) -> list[CalendarEvent]:
    """Fetch upcoming default and postseason games for a single team."""
    team_id = resolve_team_id(league, team_ref, cache)
    results: list[CalendarEvent] = []

    endpoints = (
        (league.schedule_url(team_id), False),
        (league.schedule_url(team_id, season_type=3), True),
    )
    for url, optional in endpoints:
        data = fetch_json(url, allow_not_found=optional)
        if not data:
            continue
        for event in as_list(data.get("events")):
            event_dict = as_dict(event)
            if not event_dict:
                continue
            try:
                parsed = build_team_event(league, event_dict, now_utc)
            except Exception as exc:
                print(
                    f"Warning: skipped malformed {league.label} event for '{team_ref}': {exc}",
                    file=sys.stderr,
                )
                continue
            if parsed is not None:
                results.append(parsed)

    return results


def is_f1_main_race(competition: dict) -> bool:
    """Return True only for the main Formula 1 Grand Prix race session."""
    comp_type = as_dict(competition.get("type"))
    text = first_non_empty_str(comp_type.get("text"))
    abbr = first_non_empty_str(comp_type.get("abbreviation"))
    type_id = str(comp_type.get("id") or "").strip()

    tokens = set(re.findall(r"[a-z0-9]+", f"{text} {abbr}".lower()))
    if tokens & F1_EXCLUDED_TOKENS:
        return False

    return "race" in tokens or type_id == "3"


def fetch_f1_events(now_utc: datetime) -> tuple[list[CalendarEvent], list[str]]:
    """Fetch upcoming Formula 1 Grand Prix main races, isolating failures per year."""
    results: list[CalendarEvent] = []
    errors: list[str] = []

    for year in (now_utc.year, now_utc.year + 1):
        url = f"{ESPN_SITE_API}/racing/f1/scoreboard?dates={year}"
        try:
            # Next year's schedule may not be published yet early in the year.
            data = fetch_json(url, allow_not_found=(year > now_utc.year))
        except FetchError as exc:
            msg = f"f1/{year}: {exc}"
            errors.append(msg)
            print(f"Warning: failed to load {msg}", file=sys.stderr)
            continue

        if not data:
            continue

        for event in as_list(data.get("events")):
            event_dict = as_dict(event)
            event_id = _extract_event_id(event_dict)
            event_name = first_non_empty_str(event_dict.get("name"), event_dict.get("shortName"), default="Grand Prix")
            if not event_id:
                continue

            for comp in as_list(event_dict.get("competitions")):
                comp_dict = as_dict(comp)
                if not comp_dict:
                    continue
                try:
                    if not is_f1_main_race(comp_dict) or is_completed(comp_dict):
                        continue

                    start_utc = parse_utc(comp_dict.get("date") or event_dict.get("date"))
                    if start_utc is None or start_utc < now_utc:
                        continue

                    broadcast = extract_broadcast(comp_dict, event_dict)
                    venue = extract_venue(comp_dict, event_dict)
                    time_tbd = is_time_tbd(comp_dict)

                    results.append(
                        CalendarEvent(
                            uid=f"f1-{event_id}@mysports",
                            start_utc=start_utc,
                            end_utc=(
                                start_utc + timedelta(days=1)
                                if time_tbd
                                else start_utc + timedelta(hours=F1_DURATION_HOURS)
                            ),
                            summary=f"F1: {event_name}",
                            location=broadcast,
                            description=_build_description(
                                event_name, "Circuit", venue, broadcast, time_tbd=time_tbd
                            ),
                            all_day=time_tbd,
                        )
                    )
                    break  # one main Grand Prix race per race weekend
                except Exception as exc:
                    print(f"Warning: skipped malformed F1 event '{event_name}': {exc}", file=sys.stderr)
                    continue

    return results, errors


def render_ics(calendar_name: str, events: list[CalendarEvent]) -> str:
    """Render CalendarEvent records into a valid RFC 5545 .ics string with CRLF endings."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//My Sports Calendar//generate_ics.py//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape_ics(calendar_name)}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
        "X-PUBLISHED-TTL:PT12H",
    ]

    sorted_events = sorted(events, key=lambda e: (e.start_utc, e.uid))
    for event in sorted_events:
        # Deterministic DTSTAMP keeps daily GitHub Actions commits strictly tied to real changes.
        stamp = format_ics_utc(event.start_utc)
        if event.all_day:
            start_day = event.start_utc.astimezone(EASTERN_TZ).date()
            end_day = start_day + timedelta(days=1)
            dt_lines = [
                f"DTSTART;VALUE=DATE:{start_day.strftime('%Y%m%d')}",
                f"DTEND;VALUE=DATE:{end_day.strftime('%Y%m%d')}",
            ]
        else:
            dt_lines = [
                f"DTSTART:{format_ics_utc(event.start_utc)}",
                f"DTEND:{format_ics_utc(event.end_utc)}",
            ]

        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{escape_ics(event.uid)}",
                f"DTSTAMP:{stamp}",
                *dt_lines,
                f"SUMMARY:{escape_ics(event.summary)}",
                f"LOCATION:{escape_ics(event.location)}",
                f"DESCRIPTION:{escape_ics(event.description)}",
                "STATUS:CONFIRMED",
                "TRANSP:TRANSPARENT",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    return "\r\n".join(fold_ics_line(line) for line in lines) + "\r\n"


def write_atomic(path: Path, content: str) -> None:
    """Atomically write CRLF UTF-8 text so a crash never leaves a truncated .ics file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_config(path: Path) -> tuple[str, dict[str, list[str]], dict[str, bool]]:
    if not path.exists():
        raise ValueError(f"Config file not found: {path}")

    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("config.json root must be a JSON object.")

    calendar_name = first_non_empty_str(raw.get("calendar_name"), default="My Sports")
    teams_raw = raw.get("teams")
    series_raw = raw.get("series")

    if teams_raw is not None and not isinstance(teams_raw, dict):
        raise ValueError("config.json 'teams' must be a JSON object.")
    if series_raw is not None and not isinstance(series_raw, dict):
        raise ValueError("config.json 'series' must be a JSON object.")

    teams: dict[str, list[str]] = {}
    for league_key, items in (teams_raw or {}).items():
        if not isinstance(items, list):
            raise ValueError(f"config.json 'teams.{league_key}' must be a list.")
        teams[str(league_key).strip().lower()] = [str(item).strip() for item in items if str(item).strip()]

    series = {str(k).strip().lower(): bool(v) for k, v in (series_raw or {}).items()}
    return calendar_name, teams, series


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate my-sports.ics from ESPN's public JSON API.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="Path to config.json")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH, help="Output .ics path")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail without overwriting output if any configured feed errors.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        calendar_name, teams_cfg, series_cfg = load_config(args.config)
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    now_utc = datetime.now(timezone.utc)
    directory_cache: dict[str, tuple[dict[str, str], set[str]]] = {}
    deduped: dict[str, CalendarEvent] = {}
    succeeded_feeds = 0
    failed_feeds: list[str] = []

    for key, team_list in teams_cfg.items():
        league = LEAGUES.get(key)
        if league is None:
            print(f"Warning: unsupported league '{key}' in config.json; skipping.", file=sys.stderr)
            continue
        for team_ref in team_list:
            try:
                for event in fetch_team_events(league, team_ref, now_utc, directory_cache):
                    deduped[event.uid] = event
                succeeded_feeds += 1
            except FetchError as exc:
                msg = f"{key}/{team_ref}: {exc}"
                failed_feeds.append(msg)
                print(f"Warning: failed to load {msg}", file=sys.stderr)

    if series_cfg.get("f1"):
        f1_events, f1_errors = fetch_f1_events(now_utc)
        for event in f1_events:
            deduped[event.uid] = event
        if f1_errors:
            failed_feeds.extend(f1_errors)
        else:
            succeeded_feeds += 1

    if failed_feeds and (args.strict or succeeded_feeds == 0):
        print(
            f"Error: aborting with {len(failed_feeds)} failed feed(s); "
            f"keeping existing {args.output.name} unchanged.",
            file=sys.stderr,
        )
        return 1

    if failed_feeds:
        print(
            f"Warning: completed with {len(failed_feeds)} failed feed(s); "
            f"other leagues were preserved.",
            file=sys.stderr,
        )

    ics_content = render_ics(calendar_name, list(deduped.values()))
    write_atomic(args.output, ics_content)
    print(f"Wrote {len(deduped)} upcoming event(s) to {args.output.name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
