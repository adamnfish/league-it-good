"""Tests for briefing.py, using an invented league."""

from __future__ import annotations

from src import briefing
from src.graphs.config import LeagueConfig, ManagerConfig

def player(element, name, team=1):
    return {"id": element, "web_name": name, "team": team}


def week(event, points, total):
    return {"event": event, "points": points, "total_points": total, "overall_rank": 1000 * event}


def picks(squad, points, chip=None, subs=()):
    """squad is a list of (element, multiplier, is_captain)."""
    return {
        "active_chip": chip,
        "automatic_subs": [{"element_in": i, "element_out": o} for i, o in subs],
        "entry_history": {"points": points, "overall_rank": 500, "rank": 100},
        "picks": [{"element": e, "multiplier": m, "is_captain": c} for e, m, c in squad],
    }


def make(**overrides) -> briefing.Briefing:
    values = dict(
        league_name="Test League",
        gameweek=2,
        standings=[
            {"entry": 1, "player_name": "Ada Example", "entry_name": "Engines", "total": 130, "event_total": 70},
            {"entry": 2, "player_name": "Bo Sample", "entry_name": "Samples", "total": 110, "event_total": 40},
        ],
        bootstrap={
            "elements": [player(1, "Striker"), player(2, "Keeper", 2), player(3, "Winger"),
                         player(4, "Sub", 2), player(5, "Missed", 2)],
            "teams": [{"id": 1, "name": "Arsenal", "short_name": "ARS"},
                      {"id": 2, "name": "Brentford", "short_name": "BRE"}],
            "events": [{"id": 3, "deadline_time": "2026-08-29T10:00:00Z"}],
            "chips": [{"name": "bboost", "start_event": 1, "stop_event": 19},
                      {"name": "wildcard", "start_event": 2, "stop_event": 19}],
            "total_players": 1000,
        },
        player_points={1: 10, 2: 6, 3: 0, 4: 2, 5: 15},
        fixtures=[{
            "event": 2, "team_h": 1, "team_a": 2, "team_h_score": 2, "team_a_score": 1,
            "kickoff_time": "2026-08-22T14:00:00Z",
            "stats": [{"identifier": "goals_scored", "h": [{"element": 1, "value": 2}], "a": []}],
        }],
        picks={
            1: picks([(1, 2, False), (2, 1, False), (3, 0, True)], 70, subs=[(2, 3)]),
            2: picks([(2, 1, False), (3, 2, True), (4, 0, False)], 40, chip="wildcard"),
        },
        previous_picks={1: picks([(3, 2, True), (4, 1, False), (2, 0, False)], 60)},
        histories={
            1: {"current": [week(1, 60, 60), week(2, 70, 130)], "chips": []},
            2: {"current": [week(1, 70, 70), week(2, 40, 110)], "chips": [{"name": "wildcard", "event": 2}]},
        },
        stats_summary="the stats",
    )
    values.update(overrides)
    return briefing.Briefing(**values)


def test_table_movement_and_gaps():
    text = briefing.build_briefing(make())

    assert "1. Ada 130 pts, 70 this gameweek; up 1" in text
    assert "2. Bo 110 pts, 40 this gameweek; down 1; 20 behind the leader" in text
    assert "Gameweek winner: Ada (70)" in text


def test_squad_details():
    text = briefing.build_briefing(make())

    assert "Captain: Striker (ARS), 10 x2 = 20 (vice-captain, because Winger (ARS) did not play)" in text
    assert "Keeper (BRE) 6 came on for Winger (ARS)" in text
    assert "Transfers: in Striker (ARS) 10; out Sub (BRE) 2" in text
    assert "Nobody else in the league had: Striker (ARS) 10" in text
    assert "Big scores that nobody in the league owned: Missed (BRE) 15" in text


def test_season_chips_matches_and_deadline():
    text = briefing.build_briefing(make())

    assert "Gameweek wins: Bo 1, Ada 1" in text
    assert "Ada has led after each of the last 1 gameweek(s)" in text
    assert "Ada: Bench Boost, Wildcard\nBo: Bench Boost\n" in text
    assert "Arsenal 2-1 Brentford, Saturday 15:00; goals: Striker x2" in text
    assert "deadline" not in text.lower()


def test_league_file_and_optional_sections():
    config = LeagueConfig(
        id=1,
        author="Ada Example",
        tone="gentle",
        managers=[ManagerConfig("Bo Sample", "Bosun", "#fff", nicknames=("Skipper",), team="bre")],
    )

    plain = briefing.build_briefing(make())
    full = briefing.build_briefing(make(config=config, previous_notes="Last week!", notes=["Derby day"]))

    assert "Last gameweek's notes" not in plain and "notes about this week" not in plain
    assert "full name Ada Example, team name \"Engines\"; THIS IS YOU, the author" in full
    assert "Bosun: full name Bo Sample, team name \"Samples\"; nicknames Skipper; supports Brentford" in full
    assert "Tone for this league: gentle" in full
    assert "Last week!" in full and "- Derby day" in full


def test_winner_and_spoon_records():
    text = briefing.build_briefing(make())

    assert "Winner: Ada, 70 pts (+15.0 against the average); win number 1 of the season (joint most); their first" in text
    assert "Wooden spoon: Bo, 40 pts" in text


def test_captain_who_beat_the_popular_choice():
    standings = [{"entry": n, "player_name": f"Manager{n} Example", "entry_name": "Team",
                  "total": 100 - n, "event_total": 50 + n} for n in (1, 2, 3, 4)]
    squads = {n: picks([(3 if n < 4 else 1, 2, True)], 50) for n in (1, 2, 3, 4)}
    data = make(standings=standings, picks=squads, previous_picks={}, histories={},
                player_stats={1: {"goals_scored": 2, "minutes": 90}})

    text = briefing.build_briefing(data)

    assert ("Striker (ARS), 10 pts before doubling: Manager4 (1 of 4). 2 goal(s); their team won 2-1 at home "
            "to Brentford. UNUSUAL PICK THAT PAID OFF: 10 more than Winger (ARS) before doubling.") in text


def test_margins_and_fans():
    config = LeagueConfig(id=1, managers=[ManagerConfig("Bo Sample", "Bo", "#fff", team="Brentford")])

    text = briefing.build_briefing(make(config=config))

    assert "Winning margin: 30 pts ahead of Bo (40)" in text
    assert "Wooden spoon margin: 30 pts behind Ada (70)" in text
    assert "Bo, Brentford fan: Arsenal 2-1 Brentford; Brentford are 2nd, form L." in text
    assert "Own-club players picked: Keeper (BRE) 6, Sub (BRE) 2 (benched)." in text
    assert "Players picked from the opposition: Winger (ARS) 0 (captain)." in text
    assert "Ada," not in text.split("## Fans and their clubs")[1].split("##")[0]
