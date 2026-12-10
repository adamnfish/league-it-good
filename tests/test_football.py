"""Tests for football.py"""

from __future__ import annotations

from src import football

TEAMS = {
    n: {"name": name, "short_name": short}
    for n, (name, short) in enumerate([
        ("Arsenal", "ARS"), ("Spurs", "TOT"), ("Hull", "HUL"), ("Coventry", "COV"),
    ], start=1)
}


def match(event, home, away, home_score, away_score):
    return {"event": event, "team_h": home, "team_a": away,
            "team_h_score": home_score, "team_a_score": away_score,
            "kickoff_time": "2026-09-01T14:00:00Z"}


def test_table_and_form_ignore_unplayed_and_later_matches():
    fixtures = [match(1, 1, 2, 2, 0), match(2, 2, 3, 1, 1), match(3, 3, 1, 5, 0), match(None, 1, 4, 1, 0),
                match(2, 4, 1, None, None)]

    matches = football.played(fixtures, 2)

    assert football.results_by_team(matches, TEAMS) == {1: "W", 2: "LD", 3: "D", 4: ""}
    assert football.positions(matches, TEAMS)[1] == {"position": 1, "points": 3}
    assert football.table_lines(fixtures, 2, TEAMS)[0] == "1. Arsenal 3 pts, form W"


def test_notable_results():
    fixtures = [match(gw, 1, 3, 1, 0) for gw in range(1, 6)] + [match(6, 3, 1, 4, 0), match(6, 2, 1, 3, 3)]

    notes = football.notable_results(fixtures, 6, TEAMS)

    assert notes[0] == ("Hull 4-0 Arsenal: a thrashing; Hull's first win in 6 matches; "
                        "ended Arsenal's 5-match unbeaten run")
    assert notes[1].startswith("Spurs 3-3 Arsenal: North London derby; a goal-fest")
