"""
Collect Module - Gameweek Data Collection

Fetches a league's gameweek data and runs the analyses on it, returning
structured results for the commands that present them.
"""

from typing import Any, Dict

from . import analysis, fpl


class CollectError(Exception):
    """Raised when data needed for a gameweek can't be fetched."""


def collect_gameweek(league_id: int, gameweek: int) -> Dict[str, Any]:
    """
    Fetch and analyse one gameweek for a league.

    Args:
        league_id: FPL league ID
        gameweek: Gameweek number

    Returns:
        dict: The arguments of display.format_gameweek_summary

    Raises:
        CollectError: If the league, player or points data can't be fetched
    """
    print("🔄 Loading league data...")
    league_data = fpl.fetch_league_standings(league_id, gameweek)
    if not league_data:
        raise CollectError("Could not fetch league data")
    
    print("🔄 Loading player database...")
    bootstrap_data = fpl.fetch_bootstrap_data(gameweek)
    if not bootstrap_data:
        raise CollectError("Could not fetch player data")

    live_data = fpl.fetch_gameweek_live(gameweek)
    if not live_data:
        raise CollectError("Could not fetch player points")
    player_points = fpl.get_player_points(live_data)
    
    league_name = league_data['league']['name']
    standings = league_data['standings']['results']

    # Correct each manager's gameweek score from the gameweek-pinned picks cache
    # rather than trusting the standings' volatile event_total, and order the
    # table by the corrected totals. Done before the analyses so that they list
    # managers in this gameweek's league order, and before winner detection so
    # the winner/streak and the displayed highest/lowest/average all use
    # reliable scores.
    for manager in standings:
        fpl.fetch_manager_gameweek(manager['entry'], gameweek)
    authoritative = fpl.load_gameweek_scores(league_id, gameweek)
    if authoritative:
        scores_by_entry = {r['entry']: r for r in authoritative}
        for manager in standings:
            record = scores_by_entry.get(manager['entry'])
            if record:
                manager['event_total'] = record['event_total']
                manager['total'] = record['total']
    standings.sort(key=lambda m: m['total'], reverse=True)

    # Analyze captain choices
    print("🔄 Loading captain details...")
    captain_choices = analysis.analyze_captain_choices(standings, gameweek, bootstrap_data, player_points)
    
    # Analyze bench and positions
    print("🔄 Analyzing bench points and position stats...")
    bench_position_data = analysis.analyze_bench_and_positions(standings, gameweek, bootstrap_data, player_points)
    
    # Analyze differential picks
    print("🔄 Analyzing differential picks...")
    best_differential = analysis.analyze_best_differential(standings, gameweek, bootstrap_data, player_points)

    # Analyze team overload violations
    print("🔄 Checking team overload violations...")
    # Players' teams come from the bootstrap, so they are only right for the
    # gameweek that was current when it was fetched
    bootstrap_gameweek = fpl.get_bootstrap_gameweek(bootstrap_data)
    if bootstrap_gameweek == gameweek:
        team_overload = analysis.analyze_team_overload(standings, gameweek, bootstrap_data)
    else:
        team_overload = []
        print(
            f"⚠️  Skipping team overloads: the cached bootstrap data was fetched "
            f"during GW{bootstrap_gameweek}, not GW{gameweek}, so players' teams may be wrong"
        )

    # Analyze transfers (if applicable)
    transfer_stats = None
    if gameweek > 1:
        print("🔄 Analyzing transfers...")
        transfer_stats = analysis.analyze_transfers(standings, gameweek, bootstrap_data, player_points)

    # Analyze chip returns
    print("🔄 Analyzing chip performance...")
    chip_returns_data = analysis.analyze_chip_returns(standings, gameweek, bootstrap_data, player_points)

    # Analyze chip availability
    print("🔄 Checking chip availability...")
    chip_availability = analysis.analyze_chip_availability(standings, gameweek, bootstrap_data)

    # Derive position changes from the reliable cumulative totals.
    # calculate_proper_ranks assumes its input is sorted by total desc, and the
    # previous week's totals come from the same gameweek-pinned picks cache.
    previous_records = None
    if gameweek > 1:
        previous_records = fpl.load_gameweek_scores(league_id, gameweek - 1)
        if previous_records:
            previous_records.sort(key=lambda m: m['total'], reverse=True)
    position_changes = analysis.calculate_position_changes(standings, previous_records)

    # Identify current gameweek winner(s)
    highest_score_points = max(standings, key=lambda x: x['event_total'])['event_total']
    current_winners = [m for m in standings if m['event_total'] == highest_score_points]

    # Analyze winning streak
    print("🔄 Checking for winning streaks...")
    winning_streak = analysis.analyze_winning_streak(current_winners, league_id, gameweek)

    return {
        'league_name': league_name,
        'gameweek': gameweek,
        'standings': standings,
        'position_changes': position_changes,
        'captain_choices': captain_choices,
        'bench_stats': bench_position_data['bench_stats'],
        'position_leaders': bench_position_data['position_leaders'],
        'best_differential': best_differential,
        'team_overload': team_overload,
        'transfer_stats': transfer_stats,
        'chip_returns': chip_returns_data['chip_returns'],
        'chip_returns_skipped': chip_returns_data['skipped_managers'],
        'chip_availability': chip_availability,
        'winning_streak': winning_streak,
    }
