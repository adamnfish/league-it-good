"""
Briefing Module - The facts behind a gameweek write-up

Turns a league's gameweek data into the plain text given to the model that
drafts the write-up. Every comparison and sum is done here, so the model only
has to choose what to say. No I/O.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from . import football
from .graphs.config import LeagueConfig, ManagerConfig

UK = ZoneInfo("Europe/London")

CHIP_NAMES = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost", "3xc": "Triple Captain"}

# A player nobody in the league had is worth mentioning from this score
BIG_HAUL = 9


@dataclass
class Briefing:
    """Everything known about one gameweek in one league."""

    league_name: str
    gameweek: int
    standings: list
    """Rows of collect_gameweek's standings, ordered by total."""
    bootstrap: Dict[str, Any]
    player_points: Dict[int, int]
    fixtures: list
    """The season's fixtures, from FPL."""
    picks: Dict[int, Dict[str, Any]]
    """Entry to picks response for this gameweek."""
    previous_picks: Dict[int, Dict[str, Any]]
    """Entry to the squad that transfers are compared against."""
    histories: Dict[int, Dict[str, Any]]
    stats_summary: str
    config: Optional[LeagueConfig] = None
    previous_notes: Optional[str] = None
    notes: List[str] = field(default_factory=list)
    player_stats: Dict[int, Dict[str, Any]] = field(default_factory=dict)
    """Player ID to their live stats for the gameweek."""


class _Lookup:
    def __init__(self, data: Briefing):
        self.data = data
        self.players = {p["id"]: p for p in data.bootstrap["elements"]}
        self.teams = {t["id"]: t for t in data.bootstrap["teams"]}
        self.matches = [f for f in data.fixtures if f.get("event") == data.gameweek]

    def points(self, element: int) -> int:
        return self.data.player_points.get(element, 0)

    def name(self, element: int) -> str:
        player = self.players.get(element)
        if not player:
            return "Unknown player"
        return f"{player['web_name']} ({self.teams[player['team']]['short_name']})"

    def scored(self, element: int) -> str:
        return f"{self.name(element)} {self.points(element)}"

    def team(self, query: str) -> Optional[Dict[str, Any]]:
        wanted = query.casefold()
        return next((t for t in self.teams.values()
                     if wanted in (t["name"].casefold(), t["short_name"].casefold())), None)


def _manager_config(data: Briefing, fpl_name: str) -> Optional[ManagerConfig]:
    return data.config.get_manager(fpl_name) if data.config else None


def short_names(data: Briefing) -> Dict[int, str]:
    """Entry to the name the write-up uses for that manager."""
    names = {}
    for row in data.standings:
        config = _manager_config(data, row["player_name"])
        names[row["entry"]] = config.display_name if config else row["player_name"].split()[0]
    clashes = {name for name, count in Counter(names.values()).items() if count > 1}
    return {row["entry"]: row["player_name"] if names[row["entry"]] in clashes else names[row["entry"]]
            for row in data.standings}


def _ranks(totals: Dict[int, int]) -> Dict[int, int]:
    """Competition ranking: equal totals share a rank."""
    ordered = sorted(totals.values(), reverse=True)
    return {entry: ordered.index(total) + 1 for entry, total in totals.items()}


def _weeks(history: Optional[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    return {week["event"]: week for week in (history or {}).get("current", [])}


def _uk_time(timestamp: str) -> datetime:
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(UK)


def _join(items: List[str]) -> str:
    return ", ".join(items) if items else "none"


def _people(data: Briefing, names: Dict[int, str], lookup: _Lookup) -> List[str]:
    lines = ["## The league"]
    author = data.config.author if data.config else None
    for row in data.standings:
        config = _manager_config(data, row["player_name"])
        parts = [f"{names[row['entry']]}: full name {row['player_name']}, team name \"{row['entry_name']}\""]
        if row["player_name"] == author:
            parts.append("THIS IS YOU, the author")
        if config:
            if config.nicknames:
                parts.append("nicknames " + ", ".join(config.nicknames))
            if config.team:
                team = lookup.team(config.team)
                parts.append(f"supports {team['name'] if team else config.team}")
            if config.notes:
                parts.append(config.notes)
        lines.append("- " + "; ".join(parts))
    if data.config and data.config.notes:
        lines.append(f"Background: {data.config.notes}")
    if data.config and data.config.tone:
        lines.append(f"Tone for this league: {data.config.tone}")
    return lines


def _table(data: Briefing, names: Dict[int, str]) -> List[str]:
    gameweek = data.gameweek
    ranks = _ranks({row["entry"]: row["total"] for row in data.standings})
    previous_totals = {
        entry: _weeks(history)[gameweek - 1]["total_points"]
        for entry, history in data.histories.items()
        if gameweek - 1 in _weeks(history)
    }
    previous_ranks = _ranks(previous_totals)

    lines = ["## League table after this gameweek"]
    leader = data.standings[0]["total"]
    above = None
    for row in data.standings:
        entry = row["entry"]
        parts = [f"{ranks[entry]}. {names[entry]} {row['total']} pts, {row['event_total']} this gameweek"]
        if entry in previous_ranks:
            moved = previous_ranks[entry] - ranks[entry]
            parts.append(f"up {moved}" if moved > 0 else f"down {-moved}" if moved < 0 else "no change")
        if above is not None:
            parts.append(f"{leader - row['total']} behind the leader, {above - row['total']} behind the place above")
        above = row["total"]
        lines.append("; ".join(parts))

    scores = {row["entry"]: row["event_total"] for row in data.standings}
    best, worst = max(scores.values()), min(scores.values())
    lines.append(f"Gameweek winner: {_join([names[e] for e, s in scores.items() if s == best])} ({best})")
    lines.append(f"Gameweek wooden spoon: {_join([names[e] for e, s in scores.items() if s == worst])} ({worst})")
    lines.append(f"League average {sum(scores.values()) / len(scores):.1f}")
    return lines


def _record(history: Dict[int, set], entry: int, gameweek: int, what: str) -> str:
    """How often, and how recently, a manager has won or come last."""
    weeks = sorted(gw for gw, entries in history.items() if entry in entries)
    run = 0
    while gameweek - run in weeks:
        run += 1
    counts = Counter(e for entries in history.values() for e in entries)
    text = f"{what} number {len(weeks)} of the season"
    if len(weeks) == max(counts.values()):
        text += " (the most in the league)" if list(counts.values()).count(len(weeks)) == 1 else " (joint most)"
    if run > 1:
        text += f"; {run} gameweeks in a row"
    elif len(weeks) > 1:
        text += f"; the last was gameweek {weeks[-2]}"
    else:
        text += "; their first"
    return text


def _winner_and_loser(data: Briefing, names: Dict[int, str]) -> List[str]:
    winners: Dict[int, set] = {}
    spoons: Dict[int, set] = {}
    weeks = {entry: _weeks(history) for entry, history in data.histories.items()}
    for gameweek in range(1, data.gameweek + 1):
        played = {entry: w[gameweek]["points"] for entry, w in weeks.items() if gameweek in w}
        if played:
            winners[gameweek] = {e for e, p in played.items() if p == max(played.values())}
            spoons[gameweek] = {e for e, p in played.items() if p == min(played.values())}

    scores = {row["entry"]: row["event_total"] for row in data.standings}
    average = sum(scores.values()) / len(scores)
    lines = ["## Winner and wooden spoon"]
    for label, history, score, what in (("Winner", winners, max(scores.values()), "win"),
                                        ("Wooden spoon", spoons, min(scores.values()), "wooden spoon")):
        for entry in (e for e, points in scores.items() if points == score):
            line = f"{label}: {names[entry]}, {score} pts ({score - average:+.1f} against the average)"
            if entry in history.get(data.gameweek, set()):
                line += "; " + _record(history, entry, data.gameweek, what)
            lines.append(line)

    lines.append(_margin(names, scores, best=True))
    lines.append(_margin(names, scores, best=False))
    lines.append(f"{max(scores.values()) - min(scores.values())} points separated the best and worst scores")
    return lines


def _margin(names: Dict[int, str], scores: Dict[int, int], best: bool) -> str:
    """How far the winner or wooden spoon was from the next manager."""
    extreme = max(scores.values()) if best else min(scores.values())
    others = [score for score in scores.values() if score != extreme]
    label = "Winning margin" if best else "Wooden spoon margin"
    if not others:
        return f"{label}: everyone scored the same"
    closest = max(others) if best else min(others)
    who = _join([names[e] for e, score in scores.items() if score == closest])
    return f"{label}: {abs(extreme - closest)} pts {'ahead of' if best else 'behind'} {who} ({closest})"


def _fandom(data: Briefing, names: Dict[int, str], lookup: _Lookup) -> List[str]:
    """How each manager's own club did, and how their picks leaned."""
    lines = []
    table = football.positions(football.played(data.fixtures, data.gameweek), lookup.teams)
    form = football.results_by_team(football.played(data.fixtures, data.gameweek), lookup.teams)
    for row in data.standings:
        config = _manager_config(data, row["player_name"])
        club = lookup.team(config.team) if config and config.team else None
        picks = data.picks.get(row["entry"])
        if not club or not picks:
            continue
        results, opponents, derbies = [], set(), []
        for match in lookup.matches:
            if match.get("team_h_score") is None or club["id"] not in (match["team_h"], match["team_a"]):
                continue
            home = club["id"] == match["team_h"]
            opponents.add(match["team_a" if home else "team_h"])
            results.append(f"{lookup.teams[match['team_h']]['name']} {match['team_h_score']}-"
                           f"{match['team_a_score']} {lookup.teams[match['team_a']]['name']}")
            derby = football.rivalry(match["team_h"], match["team_a"], lookup.teams)
            if derby:
                derbies.append(derby)

        def picked(teams: set) -> str:
            found = []
            for pick in picks["picks"]:
                if lookup.players.get(pick["element"], {}).get("team") not in teams:
                    continue
                text = lookup.scored(pick["element"])
                if pick["multiplier"] == 0:
                    text += " (benched)"
                elif pick["multiplier"] >= 2:
                    text += " (captain)"
                found.append(text)
            return _join(found)

        lines.append(f"{names[row['entry']]}, {club['name']} fan: {_join(results)}"
                     f"{' (' + ', '.join(derbies) + ')' if derbies else ''}; "
                     f"{club['name']} are {football.ordinal(table[club['id']]['position'])}, form {form[club['id']][-5:] or '-'}. "
                     f"Own-club players picked: {picked({club['id']})}. "
                     f"Players picked from the opposition: {picked(opponents)}.")
    return ["## Fans and their clubs"] + lines if lines else []


def _premier_league(data: Briefing, lookup: _Lookup) -> List[str]:
    notable = football.notable_results(data.fixtures, data.gameweek, lookup.teams)
    return (["## Notable Premier League results"] + (notable or ["Nothing stood out by the usual measures"])
            + ["", "## Premier League table after this gameweek (from results; no points deductions)"]
            + football.table_lines(data.fixtures, data.gameweek, lookup.teams))


def _performance(data: Briefing, element: int, lookup: _Lookup) -> str:
    """What a player did, and how their club got on."""
    stats = data.player_stats.get(element, {})
    done = [f"{stats[key]} {label}" for key, label in (
        ("goals_scored", "goal(s)"), ("assists", "assist(s)"), ("penalties_saved", "penalty save(s)"),
        ("bonus", "bonus"), ("red_cards", "red card"),
    ) if stats.get(key)]
    player = lookup.players.get(element, {})
    if stats.get("clean_sheets") and player.get("element_type") in (1, 2):
        done.append("clean sheet")
    if stats.get("minutes") == 0:
        done = ["did not play"]

    matches = []
    for match in lookup.matches:
        if match.get("team_h_score") is None or player.get("team") not in (match["team_h"], match["team_a"]):
            continue
        home = player["team"] == match["team_h"]
        ours, theirs = match["team_h_score"], match["team_a_score"]
        if not home:
            ours, theirs = theirs, ours
        result = "won" if ours > theirs else "lost" if ours < theirs else "drew"
        opponent = lookup.teams[match["team_a" if home else "team_h"]]["name"]
        matches.append(f"{result} {ours}-{theirs} {'at home to' if home else 'away at'} {opponent}")
    return f"{', '.join(done) or 'no returns'}; their team {' and '.join(matches) or 'had no match'}"


def _captains(data: Briefing, names: Dict[int, str], lookup: _Lookup) -> List[str]:
    choices: Dict[int, List[int]] = {}
    labels = {}
    for entry, picks in data.picks.items():
        armband = next((p for p in picks["picks"] if p["multiplier"] >= 2), None)
        if not armband:
            continue
        label = names[entry]
        if armband["multiplier"] == 3:
            label += " (Triple Captain)"
        if not armband["is_captain"]:
            label += " (vice-captain stepped in)"
        labels[entry] = label
        choices.setdefault(armband["element"], []).append(entry)

    lines = ["## Captains"]
    if not choices:
        return lines + ["Nobody's captain played"]
    popular = max(choices, key=lambda e: (len(choices[e]), lookup.points(e)))
    total = sum(len(entries) for entries in choices.values())
    for element, entries in sorted(choices.items(), key=lambda c: (-lookup.points(c[0]), -len(c[1]))):
        line = (f"{lookup.name(element)}, {lookup.points(element)} pts before doubling: "
                f"{_join([labels[e] for e in entries])} ({len(entries)} of {total}). "
                f"{_performance(data, element, lookup)}.")
        if element != popular and len(entries) <= 2:
            difference = lookup.points(element) - lookup.points(popular)
            if difference > 0:
                line += (f" UNUSUAL PICK THAT PAID OFF: {difference} more than {lookup.name(popular)} "
                         "before doubling.")
            else:
                line += f" Unusual pick, did not beat {lookup.name(popular)}."
        lines.append(line)
    return lines


def _squad(data: Briefing, entry: int, name: str, owners: Counter, lookup: _Lookup) -> List[str]:
    picks = data.picks[entry]
    history = picks["entry_history"]
    squad = picks["picks"]
    playing = [p for p in squad if p["multiplier"] > 0]
    bench = [p for p in squad if p["multiplier"] == 0]
    chip = picks.get("active_chip")

    lines = [f"### {name}"]
    week = f"Score {history['points']}"
    if history.get("event_transfers_cost"):
        week += f" before a {history['event_transfers_cost']} point transfer hit"
    if chip:
        week += f"; played their {CHIP_NAMES.get(chip, chip)}"
    lines.append(week)

    named = next((p for p in squad if p["is_captain"]), None)
    armband = next((p for p in playing if p["multiplier"] >= 2), None)
    if armband:
        element = armband["element"]
        text = (f"Captain: {lookup.name(element)}, {lookup.points(element)} x{armband['multiplier']} "
                f"= {lookup.points(element) * armband['multiplier']}")
        if named and named["element"] != element:
            text += f" (vice-captain, because {lookup.name(named['element'])} did not play)"
        lines.append(text)
    elif named:
        lines.append(f"No captain points: {lookup.name(named['element'])} did not play, "
                     "and neither did the vice-captain")

    ordered = sorted(playing, key=lambda p: lookup.points(p["element"]), reverse=True)
    lines.append("Counting players: " + _join([lookup.scored(p["element"]) for p in ordered]))
    if chip != "bboost":
        total = sum(lookup.points(p["element"]) for p in bench)
        lines.append(f"Bench ({total} pts unused): " + _join([lookup.scored(p["element"]) for p in bench]))
    if picks.get("automatic_subs"):
        lines.append("Automatic substitutions: " + _join([
            f"{lookup.scored(sub['element_in'])} came on for {lookup.name(sub['element_out'])}"
            for sub in picks["automatic_subs"]
        ]))

    previous = data.previous_picks.get(entry)
    if previous:
        now = {p["element"] for p in squad}
        before = {p["element"] for p in previous["picks"]}
        if now != before:
            label = "Free Hit squad changes" if chip == "freehit" else "Transfers"
            lines.append(f"{label}: in {_join([lookup.scored(e) for e in sorted(now - before)])}; "
                         f"out {_join([lookup.scored(e) for e in sorted(before - now)])}")
        else:
            lines.append("No transfers")

    unique = [p["element"] for p in playing if owners[p["element"]] == 1]
    if unique:
        lines.append("Nobody else in the league had: " + _join([lookup.scored(e) for e in unique]))

    overall = f"Overall FPL rank {history['overall_rank']:,}"
    before_week = _weeks(data.histories.get(entry)).get(data.gameweek - 1)
    if before_week:
        overall += f", from {before_week['overall_rank']:,}"
    if history.get("rank") and data.bootstrap.get("total_players"):
        beaten = data.bootstrap["total_players"] - history["rank"]
        overall += f"; this gameweek beat about {max(beaten, 0):,} managers worldwide"
    lines.append(overall)
    return lines


def _league_wide(data: Briefing, names: Dict[int, str], owners: Counter, lookup: _Lookup) -> List[str]:
    lines = ["## Across the league"]
    bought: Dict[int, List[str]] = {}
    for entry, previous in data.previous_picks.items():
        if data.picks[entry].get("active_chip") == "freehit":
            continue
        before = {p["element"] for p in previous["picks"]}
        for pick in data.picks[entry]["picks"]:
            if pick["element"] not in before:
                bought.setdefault(pick["element"], []).append(names[entry])
    for element, buyers in sorted(bought.items(), key=lambda item: -len(item[1])):
        if len(buyers) > 1:
            lines.append(f"Brought in by {len(buyers)} managers ({_join(buyers)}): {lookup.scored(element)}")

    squads = {p["element"] for picks in data.picks.values() for p in picks["picks"]}
    missed = sorted((e for e in lookup.players if e not in squads and lookup.points(e) >= BIG_HAUL),
                    key=lookup.points, reverse=True)
    if missed:
        lines.append("Big scores that nobody in the league owned: " + _join([lookup.scored(e) for e in missed[:8]]))
    flops = [e for e, count in owners.items() if count >= len(data.picks) / 2 and lookup.points(e) <= 2]
    if flops:
        lines.append("Popular picks who flopped: " + _join(
            [f"{lookup.scored(e)} (in {owners[e]} teams)" for e in sorted(flops, key=lambda e: -owners[e])]))
    return lines


def _season_so_far(data: Briefing, names: Dict[int, str]) -> List[str]:
    weeks = {entry: _weeks(history) for entry, history in data.histories.items()}
    wins: Counter = Counter()
    spoons: Counter = Counter()
    leaders = []
    for gameweek in range(1, data.gameweek + 1):
        played = {entry: w[gameweek] for entry, w in weeks.items() if gameweek in w}
        if not played:
            continue
        best = max(w["points"] for w in played.values())
        worst = min(w["points"] for w in played.values())
        top = max(w["total_points"] for w in played.values())
        wins.update(e for e, w in played.items() if w["points"] == best)
        spoons.update(e for e, w in played.items() if w["points"] == worst)
        leaders.append(" and ".join(names[e] for e, w in played.items() if w["total_points"] == top))

    lines = ["## The season so far, up to and including this gameweek"]
    if leaders:
        run = 0
        for leader in reversed(leaders):
            if leader != leaders[-1]:
                break
            run += 1
        lines.append(f"{leaders[-1]} has led after each of the last {run} gameweek(s)")
    lines.append("Gameweek wins: " + _join([f"{names[e]} {n}" for e, n in wins.most_common()]))
    lines.append("Wooden spoons: " + _join([f"{names[e]} {n}" for e, n in spoons.most_common()]))

    recent = range(max(1, data.gameweek - 4), data.gameweek + 1)
    form = sorted(((sum(w[g]["points"] for g in recent if g in w), entry) for entry, w in weeks.items()),
                  reverse=True)
    lines.append(f"Points over the last {len(recent)} gameweeks: " + _join([f"{names[e]} {p}" for p, e in form]))
    return lines


def _chips(data: Briefing, names: Dict[int, str]) -> List[str]:
    upcoming = data.gameweek + 1
    windows = [c for c in data.bootstrap.get("chips", []) if c["start_event"] <= upcoming <= c["stop_event"]]
    if not windows:
        return []
    expiry = min(c["stop_event"] for c in windows)
    lines = ["## Chips still unused",
             f"Unused chips are lost after gameweek {expiry} ({expiry - data.gameweek} gameweek(s) left). "
             "Only one chip can be played per gameweek."]
    for entry, history in data.histories.items():
        used = history.get("chips", [])
        left = [
            CHIP_NAMES.get(c["name"], c["name"]) for c in windows
            if not any(u["name"] == c["name"] and c["start_event"] <= u["event"] <= min(c["stop_event"], data.gameweek)
                       for u in used)
        ]
        lines.append(f"{names[entry]}: {_join(left)}")
    return lines


def _matches(data: Briefing, lookup: _Lookup) -> List[str]:
    lines = ["## Premier League results this gameweek (UK kick-off times)"]
    for match in sorted(lookup.matches, key=lambda f: f.get("kickoff_time") or ""):
        if match.get("team_h_score") is None:
            continue
        home, away = lookup.teams[match["team_h"]]["name"], lookup.teams[match["team_a"]]["name"]
        text = f"{home} {match['team_h_score']}-{match['team_a_score']} {away}"
        if match.get("kickoff_time"):
            text += f", {_uk_time(match['kickoff_time']):%A %H:%M}"
        stats = {s["identifier"]: s["h"] + s["a"] for s in match.get("stats", [])}
        for identifier, label in (("goals_scored", "goals"), ("own_goals", "own goals"),
                                  ("assists", "assists"), ("red_cards", "red cards"),
                                  ("penalties_missed", "penalties missed")):
            events = [
                lookup.players[s["element"]]["web_name"] + (f" x{s['value']}" if s["value"] > 1 else "")
                for s in stats.get(identifier, []) if s["element"] in lookup.players
            ]
            if events:
                text += f"; {label}: {', '.join(events)}"
        lines.append(text)
    return lines


def build_briefing(data: Briefing) -> str:
    """
    Describe a gameweek in plain text.

    Args:
        data: The gameweek's data

    Returns:
        str: The briefing
    """
    lookup = _Lookup(data)
    names = short_names(data)
    owners = Counter(p["element"] for picks in data.picks.values() for p in picks["picks"] if p["multiplier"] > 0)

    sections = [
        [f"# {data.league_name}: gameweek {data.gameweek}"],
        _people(data, names, lookup),
        _winner_and_loser(data, names),
        _captains(data, names, lookup),
        _table(data, names),
        ["## Teams"] + [line for row in data.standings if row["entry"] in data.picks
                        for line in _squad(data, row["entry"], names[row["entry"]], owners, lookup)],
        _league_wide(data, names, owners, lookup),
        _season_so_far(data, names),
        _chips(data, names),
        _fandom(data, names, lookup),
        _matches(data, lookup),
        _premier_league(data, lookup),
        ["## Statistics already being sent to the league alongside the message",
         data.stats_summary.strip()],
    ]
    if data.previous_notes:
        sections.append([
            "## Last gameweek's notes",
            "For following up what happened next. These facts are a week old.",
            "<last_notes>", data.previous_notes.strip(), "</last_notes>",
        ])
    if data.notes:
        sections.append(["## Your own notes about this week (use these)"] + [f"- {n}" for n in data.notes])
    return "\n\n".join("\n".join(section) for section in sections if section) + "\n"
