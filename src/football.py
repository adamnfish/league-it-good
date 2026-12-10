"""
Football Module - The Premier League behind a gameweek

Works out the league table, form, notable results and rivalries from the FPL
API's fixtures. Teams are identified by their FPL team ID. No I/O.

The table is built from results alone, so it doesn't show points deductions.
"""

from typing import Any, Dict, List, Optional

# Derbies and long-standing rivalries, by FPL short name. Not in the FPL data.
RIVALRIES = {
    frozenset(pair): name for pair, name in (
        (("ARS", "TOT"), "North London derby"),
        (("ARS", "CHE"), "London rivalry"),
        (("CHE", "TOT"), "London rivalry"),
        (("CHE", "FUL"), "West London derby"),
        (("BRE", "FUL"), "West London derby"),
        (("LIV", "EVE"), "Merseyside derby"),
        (("MCI", "MUN"), "Manchester derby"),
        (("LIV", "MUN"), "North West rivalry"),
        (("NEW", "SUN"), "Tyne-Wear derby"),
        (("CRY", "BHA"), "M23 derby"),
        (("LEE", "MUN"), "Roses rivalry"),
        (("LEE", "HUL"), "Yorkshire derby"),
    )
}

# How many matches back form and runs are described
FORM_LENGTH = 5
# Early tables mean little, so no upsets are called before this gameweek
FIRST_UPSET_GAMEWEEK = 6


def played(fixtures: list, up_to: int) -> list:
    """Matches with a result from gameweeks up to and including up_to, in order."""
    matches = [
        f for f in fixtures
        if f.get("event") and f["event"] <= up_to and f.get("team_h_score") is not None
    ]
    return sorted(matches, key=lambda f: (f["event"], f.get("kickoff_time") or ""))


def _sides(match: Dict[str, Any]):
    """(team, goals for, goals against) for each side."""
    yield match["team_h"], match["team_h_score"], match["team_a_score"]
    yield match["team_a"], match["team_a_score"], match["team_h_score"]


def results_by_team(matches: list, teams: Dict[int, Dict[str, Any]]) -> Dict[int, str]:
    """Each team's results as a string of W, D and L, oldest first."""
    results = {team: "" for team in teams}
    for match in matches:
        for team, scored, conceded in _sides(match):
            results[team] += "W" if scored > conceded else "L" if scored < conceded else "D"
    return results


def positions(matches: list, teams: Dict[int, Dict[str, Any]]) -> Dict[int, Dict[str, int]]:
    """League position and points, ordered by points, goal difference then goals."""
    table = {team: [0, 0, 0] for team in teams}  # points, goal difference, goals scored
    for match in matches:
        for team, scored, conceded in _sides(match):
            table[team][0] += 3 if scored > conceded else 1 if scored == conceded else 0
            table[team][1] += scored - conceded
            table[team][2] += scored
    ordered = sorted(teams, key=lambda t: (*(-value for value in table[t]), teams[t]["name"]))
    return {team: {"position": i + 1, "points": table[team][0]} for i, team in enumerate(ordered)}


def _run(results: str, allowed: str) -> int:
    """How many of the latest results are all in allowed."""
    return len(results) - len(results.rstrip(allowed))


def ordinal(number: int) -> str:
    suffix = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def rivalry(home: int, away: int, teams: Dict[int, Dict[str, Any]]) -> Optional[str]:
    return RIVALRIES.get(frozenset((teams[home]["short_name"], teams[away]["short_name"])))


def notable_results(fixtures: list, gameweek: int, teams: Dict[int, Dict[str, Any]]) -> List[str]:
    """What stands out about this gameweek's matches."""
    before = played(fixtures, gameweek - 1)
    form = results_by_team(before, teams)
    table = positions(before, teams)
    notes = []
    for match in played(fixtures, gameweek):
        if match["event"] != gameweek:
            continue
        home, away = match["team_h"], match["team_a"]
        margin = match["team_h_score"] - match["team_a_score"]
        score = f"{teams[home]['name']} {match['team_h_score']}-{match['team_a_score']} {teams[away]['name']}"
        reasons = []

        derby = rivalry(home, away, teams)
        if derby:
            reasons.append(derby)
        if abs(margin) >= 3:
            reasons.append("a thrashing")
        if match["team_h_score"] + match["team_a_score"] >= 6:
            reasons.append("a goal-fest")
        if margin and gameweek >= FIRST_UPSET_GAMEWEEK:
            winner, loser = (home, away) if margin > 0 else (away, home)
            if table[winner]["position"] - table[loser]["position"] >= 8:
                reasons.append(f"an upset: {teams[winner]['name']} started {ordinal(table[winner]['position'])}, "
                               f"{teams[loser]['name']} {ordinal(table[loser]['position'])}")
        for team, scored, conceded in _sides(match):
            name = teams[team]["name"]
            winless, unbeaten = _run(form[team], "DL"), _run(form[team], "WD")
            winning = _run(form[team], "W")
            if scored > conceded and winless >= FORM_LENGTH:
                reasons.append(f"{name}'s first win in {winless + 1} matches")
            if scored < conceded and unbeaten >= FORM_LENGTH:
                reasons.append(f"ended {name}'s {unbeaten}-match unbeaten run")
            if scored > conceded and winning >= 3:
                reasons.append(f"{name}'s {winning + 1}th win in a row")
        if reasons:
            notes.append(f"{score}: {'; '.join(reasons)}")
    return notes


def table_lines(fixtures: list, gameweek: int, teams: Dict[int, Dict[str, Any]]) -> List[str]:
    """The league table after this gameweek, with movement and recent form."""
    after = played(fixtures, gameweek)
    now = positions(after, teams)
    previous = positions(played(fixtures, gameweek - 1), teams)
    form = results_by_team(after, teams)
    lines = []
    for team in sorted(teams, key=lambda t: now[t]["position"]):
        moved = previous[team]["position"] - now[team]["position"] if gameweek > 1 else 0
        change = f", up {moved}" if moved > 0 else f", down {-moved}" if moved < 0 else ""
        lines.append(f"{now[team]['position']}. {teams[team]['name']} {now[team]['points']} pts{change}, "
                     f"form {form[team][-FORM_LENGTH:] or '-'}")
    return lines
