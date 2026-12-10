"""
Write-up Module - Gathers a gameweek's data into a briefing

Does the I/O for briefing.py, which turns the data into text.
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import requests

from . import briefing, collect, display, fpl, records, season, storage
from .graphs.config import ConfigError, load_league_config


DEADLINE_PREFIX = "Next deadline:"


def _required(data, what: str):
    if data is None:
        raise collect.CollectError(f"Could not fetch {what}")
    return data


def _without_deadline(notes: Optional[str]) -> Optional[str]:
    """Notes without the deadline line, which is out of date a week later."""
    if notes is None:
        return None
    return "\n".join(line for line in notes.splitlines() if not line.startswith(DEADLINE_PREFIX))


def gather(league_id: int, gameweek: int, notes: List[str]) -> briefing.Briefing:
    """
    Fetch and load everything the briefing is built from.

    Args:
        league_id: FPL league ID
        gameweek: Gameweek number
        notes: The user's own lines about the week

    Raises:
        collect.CollectError: If data can't be fetched
    """
    results = collect.collect_gameweek(league_id, gameweek)
    bootstrap = _required(fpl.fetch_bootstrap_data(gameweek), "player data")
    live = _required(fpl.fetch_gameweek_live(gameweek), "player points")
    player_points = fpl.get_player_points(live)
    fixtures = _required(fpl.fetch_season_fixtures(gameweek), "fixtures")

    picks, previous_picks, histories = {}, {}, {}
    for manager in results["standings"]:
        entry = manager["entry"]
        picks[entry] = _required(fpl.fetch_manager_gameweek(entry, gameweek), "a manager's team")
        histories[entry] = _required(fpl.fetch_manager_history(entry, gameweek), "a manager's history")
        # A Free Hit squad is given back, so compare with the squad before it
        for earlier in (gameweek - 1, gameweek - 2):
            if earlier < 1 or not any(w["event"] == earlier for w in histories[entry].get("current", [])):
                break
            previous = fpl.fetch_manager_gameweek(entry, earlier)
            if previous and previous.get("active_chip") != "freehit":
                previous_picks[entry] = previous
                break

    config = None
    config_dir = Path(storage.get_config_dir())
    if (config_dir / "leagues" / f"{league_id}.toml").exists():
        try:
            config = load_league_config(config_dir, league_id)
        except ConfigError as e:
            raise collect.CollectError(str(e))
    if config is None or config.author is None:
        print(f"⚠️  No author set for this league. Run 'lig config edit -l {league_id}' to say who you are")

    return briefing.Briefing(
        league_name=results["league_name"],
        gameweek=gameweek,
        standings=results["standings"],
        bootstrap=bootstrap,
        player_points=player_points,
        fixtures=fixtures,
        picks=picks,
        previous_picks=previous_picks,
        histories=histories,
        stats_summary=display.format_gameweek_summary(**results),
        config=config,
        previous_notes=_without_deadline(records.load_record(league_id, gameweek - 1)),
        notes=list(notes),
        player_stats={element["id"]: element["stats"] for element in live.get("elements", [])},
    )


def build(league_id: int, gameweek: int, notes: List[str]) -> str:
    """The briefing for a league's gameweek."""
    return briefing.build_briefing(gather(league_id, gameweek, notes))


def next_deadline(now: Optional[datetime] = None) -> Optional[str]:
    """
    The next deadline, from what FPL is publishing right now.

    Never read from the cache, as deadlines can be rescheduled. Returns None
    rather than guess, when FPL can't be reached or is serving another season.

    Returns:
        str: e.g. "Next deadline: gameweek 15, Saturday 12 December at 13:30 (UK time)"
    """
    now = now or datetime.now(timezone.utc)
    try:
        bootstrap = fpl._request_bootstrap()
    except requests.exceptions.RequestException:
        return None
    cached_season = season.get_cache_season()
    if cached_season and season.season_from_bootstrap(bootstrap) != cached_season:
        return None
    upcoming = []
    for event in bootstrap.get("events", []):
        if event.get("deadline_time"):
            deadline = datetime.fromisoformat(event["deadline_time"].replace("Z", "+00:00"))
            if deadline > now:
                upcoming.append((deadline, event["id"]))
    if not upcoming:
        return None
    deadline, gameweek = min(upcoming)
    local = deadline.astimezone(briefing.UK)
    return f"{DEADLINE_PREFIX} gameweek {gameweek}, {local:%A} {local.day} {local:%B} at {local:%H:%M} (UK time)"
