#!/usr/bin/env python3
"""Standard-library unit tests for generate_ics.py."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import generate_ics as g


class TestIcsFormatting(unittest.TestCase):
    def test_escape_ics_special_characters(self) -> None:
        raw = "Team A; Team B, Live\r\nLine 2\rLine 3\\End"
        escaped = g.escape_ics(raw)
        self.assertEqual(escaped, r"Team A\; Team B\, Live\nLine 2\nLine 3\\End")

    def test_render_ics_crlf_and_utf8_folding(self) -> None:
        event = g.CalendarEvent(
            uid="f1-60001@mysports",
            start_utc=datetime(2027, 11, 7, 17, 0, tzinfo=timezone.utc),
            end_utc=datetime(2027, 11, 7, 19, 0, tzinfo=timezone.utc),
            summary="F1: São Paulo Grand Prix, Special; Test",
            description=(
                "São Paulo Grand Prix\n"
                "Circuit: Autódromo José Carlos Pace (São Paulo, Brazil)\n"
                "Watch: ESPN / F1 TV"
            ),
        )
        ics = g.render_ics("My Sports", [event])

        # Strictly CRLF line endings.
        self.assertIn("\r\n", ics)
        self.assertNotIn("\n", ics.replace("\r\n", ""))

        # Required headers and RFC 5545 escaping.
        self.assertIn("X-WR-CALNAME:My Sports\r\n", ics)
        self.assertIn("REFRESH-INTERVAL;VALUE=DURATION:PT12H\r\n", ics)
        self.assertIn("X-PUBLISHED-TTL:PT12H\r\n", ics)
        self.assertNotIn("X-WR-TIMEZONE:UTC", ics)
        self.assertIn(r"SUMMARY:F1: São Paulo Grand Prix\, Special\; Test", ics)

        # Every folded physical line must fit within 75 UTF-8 octets.
        for line in ics.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75, f"Line exceeds 75 bytes: {line!r}")

    def test_time_valid_false_renders_all_day_eastern_event(self) -> None:
        now = datetime(2026, 12, 21, 18, 0, tzinfo=timezone.utc)
        raw_event = {
            "id": "401873174",
            "date": "2027-01-10T05:00Z",  # midnight EST placeholder
            "competitions": [
                {
                    "date": "2027-01-10T05:00Z",
                    "timeValid": False,
                    "competitors": [
                        {"homeAway": "away", "team": {"abbreviation": "CLE", "displayName": "Cleveland Browns"}},
                        {"homeAway": "home", "team": {"abbreviation": "CIN", "displayName": "Cincinnati Bengals"}},
                    ],
                    "status": {"type": {"completed": False, "state": "pre"}},
                }
            ],
        }
        parsed = g.build_team_event(g.LEAGUES["nfl"], raw_event, now)
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertTrue(parsed.all_day)
        self.assertIn("Time: TBD (start time not yet announced)", parsed.description)

        ics = g.render_ics("My Sports", [parsed])
        self.assertIn("DTSTART;VALUE=DATE:20270110\r\n", ics)
        self.assertIn("DTEND;VALUE=DATE:20270111\r\n", ics)


class TestBroadcastFallback(unittest.TestCase):
    def test_prefers_broadcasts_names_and_dedupes(self) -> None:
        comp = {
            "broadcasts": [
                {"names": ["ESPN", "Peacock", "espn"]},
                {"media": {"shortName": "ABC"}},
            ],
            "geoBroadcasts": [{"media": {"shortName": "FOX"}}],
        }
        self.assertEqual(g.extract_broadcast(comp), "ESPN / Peacock / ABC")

    def test_falls_back_to_geo_broadcasts_when_missing_or_tbd(self) -> None:
        comp = {
            "broadcasts": [{"names": ["TBD"]}],
            "geoBroadcasts": [{"media": {"shortName": "CBS"}}, {"media": {"shortName": "Paramount+"}}],
        }
        self.assertEqual(g.extract_broadcast(comp), "CBS / Paramount+")

    def test_falls_back_to_event_level_then_tbd(self) -> None:
        event_with_media = {"geoBroadcasts": [{"media": {"shortName": "TNT"}}]}
        self.assertEqual(g.extract_broadcast({"broadcasts": []}, event_with_media), "TNT")
        self.assertEqual(g.extract_broadcast({}), "TBD")
        self.assertEqual(g.extract_broadcast({"broadcasts": None, "geoBroadcasts": None}), "TBD")


class TestF1Filtering(unittest.TestCase):
    def test_includes_only_main_grand_prix_race(self) -> None:
        self.assertTrue(g.is_f1_main_race({"type": {"id": "3", "abbreviation": "Race"}}))
        self.assertTrue(g.is_f1_main_race({"type": {"id": "3", "text": "Race", "abbreviation": "Race"}}))

        excluded = [
            {"type": {"id": "1", "abbreviation": "FP1"}},
            {"type": {"id": "1", "text": "Practice 2", "abbreviation": "FP2"}},
            {"type": {"id": "2", "abbreviation": "Qual"}},
            {"type": {"id": "2", "text": "Qualifying", "abbreviation": "Q"}},
            {"type": {"id": "5", "abbreviation": "SS"}},
            {"type": {"id": "6", "abbreviation": "SR"}},
            {"type": {"id": "4", "text": "Sprint Shootout", "abbreviation": "SS"}},
            {"type": {"id": "99", "text": "Sprint Race", "abbreviation": "Race"}},
            {"type": {}},
        ]
        for comp in excluded:
            self.assertFalse(g.is_f1_main_race(comp), f"Should exclude {comp!r}")


class TestDeduplicationAndCompetitors(unittest.TestCase):
    def test_away_home_fallback_never_duplicates_same_team(self) -> None:
        away, home = g._pick_away_home(
            [
                {"homeAway": "home", "team": {"abbreviation": "CIN", "displayName": "Cincinnati Bengals"}},
                {"team": {"abbreviation": "CLE", "displayName": "Cleveland Browns"}},
            ]
        )
        self.assertEqual(away["abbreviation"], "CLE")
        self.assertEqual(home["abbreviation"], "CIN")

    def test_main_deduplicates_head_to_head_matchup_across_two_followed_teams(self) -> None:
        future_start = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        shared_event = {
            "id": "401999999",
            "date": future_start,
            "competitions": [
                {
                    "date": future_start,
                    "competitors": [
                        {"homeAway": "away", "team": {"abbreviation": "CLE", "displayName": "Cleveland Browns"}},
                        {"homeAway": "home", "team": {"abbreviation": "CIN", "displayName": "Cincinnati Bengals"}},
                    ],
                    "broadcasts": [{"names": ["CBS"]}],
                    "venue": {"fullName": "Paycor Stadium", "address": {"city": "Cincinnati", "state": "OH"}},
                    "status": {"type": {"completed": False, "state": "pre"}},
                }
            ],
        }
        directory_payload = {
            "sports": [
                {
                    "leagues": [
                        {
                            "teams": [
                                {"team": {"id": "4", "abbreviation": "CIN"}},
                                {"team": {"id": "5", "abbreviation": "CLE"}},
                            ]
                        }
                    ]
                }
            ]
        }

        def fake_fetch(url: str, *, allow_not_found: bool = False) -> dict | None:
            if "/teams?limit=" in url:
                return directory_payload
            if "seasontype=3" in url:
                return {"events": []}
            return {"events": [shared_event]}

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            out_path = Path(tmp) / "my-sports.ics"
            cfg_path.write_text(
                json.dumps({"calendar_name": "My Sports", "teams": {"nfl": ["CIN", "CLE"]}, "series": {"f1": False}}),
                encoding="utf-8",
            )
            with mock.patch.object(g, "fetch_json", side_effect=fake_fetch):
                exit_code = g.main(["--config", str(cfg_path), "--output", str(out_path)])

            self.assertEqual(exit_code, 0)
            with out_path.open("r", encoding="utf-8", newline="") as handle:
                ics = handle.read()
            unfolded = ics.replace("\r\n ", "")
            self.assertEqual(ics.count("BEGIN:VEVENT"), 1)
            self.assertIn("UID:nfl-401999999@mysports\r\n", ics)
            self.assertIn("SUMMARY:NFL: CLE @ CIN\r\n", ics)
            self.assertNotIn("LOCATION:", unfolded)
            self.assertIn("Watch: CBS", unfolded)

    def test_one_broken_league_does_not_abort_calendar_build(self) -> None:
        future_start = (datetime.now(timezone.utc) + timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
        nba_event = {
            "id": "401888888",
            "date": future_start,
            "competitions": [
                {
                    "date": future_start,
                    "competitors": [
                        {"homeAway": "away", "team": {"name": "Celtics"}},
                        {"homeAway": "home", "team": {"name": "Cavaliers"}},
                    ],
                    "broadcasts": [{"media": "ESPN"}],
                    "venue": {"name": "Rocket Arena", "address": "Cleveland, OH"},
                    "status": {"type": {"state": "pre"}},
                }
            ],
        }

        def fake_fetch(url: str, *, allow_not_found: bool = False) -> dict | None:
            if "/football/nfl/" in url:
                raise g.FetchError("Simulated NFL outage")
            if "/basketball/nba/teams?limit=" in url:
                return {"teams": [{"id": "5", "abbreviation": "CLE"}]}
            if "seasontype=3" in url:
                return {"events": []}
            return {"events": [nba_event]}

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            out_path = Path(tmp) / "my-sports.ics"
            cfg_path.write_text(
                json.dumps(
                    {
                        "calendar_name": "My Sports",
                        "teams": {"nfl": ["4"], "nba": ["CLE"]},
                        "series": {"f1": False},
                    }
                ),
                encoding="utf-8",
            )
            with mock.patch.object(g, "fetch_json", side_effect=fake_fetch):
                exit_code = g.main(["--config", str(cfg_path), "--output", str(out_path)])

            self.assertEqual(exit_code, 0)
            with out_path.open("r", encoding="utf-8", newline="") as handle:
                ics = handle.read()
            unfolded = ics.replace("\r\n ", "")
            self.assertEqual(ics.count("BEGIN:VEVENT"), 1)
            self.assertIn("SUMMARY:NBA: Celtics @ Cavaliers\r\n", ics)
            self.assertNotIn("LOCATION:", unfolded)
            self.assertIn("Watch: ESPN", unfolded)
            self.assertIn("Venue: Rocket Arena (Cleveland\\, OH)", unfolded)

    def test_total_outage_leaves_existing_output_untouched(self) -> None:
        def always_fail(url: str, *, allow_not_found: bool = False) -> dict | None:
            raise g.FetchError("Total ESPN outage")

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            out_path = Path(tmp) / "my-sports.ics"
            out_path.write_text("SENTINEL", encoding="utf-8")
            cfg_path.write_text(
                json.dumps({"calendar_name": "My Sports", "teams": {"nfl": ["4"]}, "series": {"f1": False}}),
                encoding="utf-8",
            )
            with mock.patch.object(g, "fetch_json", side_effect=always_fail):
                exit_code = g.main(["--config", str(cfg_path), "--output", str(out_path)])

            self.assertEqual(exit_code, 1)
            self.assertEqual(out_path.read_text(encoding="utf-8"), "SENTINEL")

    def test_missing_competitors_falls_back_to_event_name(self) -> None:
        now = datetime(2026, 12, 21, 18, 0, tzinfo=timezone.utc)
        raw_event = {
            "id": "555",
            "date": "2027-02-07T23:30Z",
            "shortName": "Super Bowl LXI",
            "name": "Super Bowl LXI",
            "competitions": [{"date": "2027-02-07T23:30Z", "competitors": []}],
        }
        parsed = g.build_team_event(g.LEAGUES["nfl"], raw_event, now)
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed.summary, "NFL: Super Bowl LXI")
        self.assertIn("Watch: TBD", parsed.description)


if __name__ == "__main__":
    unittest.main()
