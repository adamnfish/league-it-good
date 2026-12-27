"""
Chip Analysis Module - How did each chip use go?

Detailed, per-use analysis of chips, as opposed to the season totals in
stats.py. Covers:

    - Wildcard: for each manager who played a given Wildcard (1 or 2),
      compares their weekly score against the league average in the weeks
      before and after it.
    - Free Hit: a one-week chip, so for each manager who played a given Free
      Hit, compares that week's score with their average over the weeks
      around it.

Scores are always relative to that gameweek's league average, since some
gameweeks (doubles, blanks) score much higher or lower than others.

FPL gives each chip twice a season, each with its own window of gameweeks
(e.g. Wildcard 1 in GW2–19, Wildcard 2 in GW20–38). The windows come from the
bootstrap data's `chips` list, so they follow whatever FPL sets for the season.

Everything is read from the cache; no API requests are made.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import fpl, stats, storage


SEASON_GAMEWEEKS = 38

# Gameweeks either side of a chip to compare. Beyond this the "after" average
# says more about what happened next than about the chip.
DEFAULT_WINDOW = 4
MAX_WINDOW = 6

# Short labels for chips shown on charts
CHIP_LABELS = {
    "bboost": "BB",
    "3xc": "TC",
    "freehit": "FH",
    "wildcard": "WC",
    "manager": "AM",
}

# Names for chips in messages
CHIP_NAMES = {
    "wildcard": "Wildcard",
    "freehit": "Free Hit",
}


@dataclass
class ChipWindow:
    """The gameweeks in which one of a chip's uses can be played."""
    number: int
    start: int
    stop: int


@dataclass
class ManagerWeek:
    """One manager's score in one gameweek, relative to the league average."""
    gameweek: int
    relative: float
    chip: Optional[str]


def _after_cut_by(gameweek: int, window: int, after_span: int) -> Optional[str]:
    """Why the after side is shorter than the window: "season end" or
    "cache", or None if it isn't."""
    if after_span >= window:
        return None
    if SEASON_GAMEWEEKS - gameweek == after_span:
        return "season end"
    return "cache"


@dataclass
class WildcardUse:
    """One manager's use of a Wildcard, with their form either side of it."""
    fpl_name: str
    number: int
    gameweek: int
    # Gameweeks either side asked for, and actually used on each side. The
    # after side is cut short only by the end of the season or of the cache,
    # and the before side by the start of the season or to match the after side.
    window: int
    before_span: int
    after_span: int
    # The manager's weeks from the before window to the after window, in order
    weeks: List[ManagerWeek]
    # League (lowest, highest) score each plotted week, relative to the average
    league_range: Dict[int, Tuple[float, float]]
    # Gameweeks counted towards each average: in the window, cached, no other chip
    before_weeks: List[int]
    after_weeks: List[int]
    before_average: Optional[float]
    after_average: Optional[float]
    # Gameweeks inside the before/after windows that are not cached
    missing_weeks: List[int] = field(default_factory=list)

    @property
    def before_cut_by_season_start(self) -> bool:
        """Whether the season starting cut the before side short."""
        return self.gameweek - 1 < min(self.window, self.after_span)

    @property
    def after_cut_by(self) -> Optional[str]:
        """Why the after side is shorter than the window: "season end" or
        "cache", or None if it isn't."""
        return _after_cut_by(self.gameweek, self.window, self.after_span)

    @property
    def change(self) -> Optional[float]:
        """After average minus before average, or None if either is missing."""
        if self.before_average is None or self.after_average is None:
            return None
        return self.after_average - self.before_average

    @property
    def relative_score(self) -> Optional[float]:
        """The Wildcard week's own score relative to the league average."""
        return next((w.relative for w in self.weeks if w.gameweek == self.gameweek), None)


@dataclass
class FreeHitUse:
    """One manager's use of a Free Hit, against their average around it."""
    fpl_name: str
    number: int
    gameweek: int
    # Gameweeks either side asked for, and actually used on each side. Each
    # side is cut short only by the season or the cache: the weeks are pooled
    # into one average, so the sides needn't match.
    window: int
    before_span: int
    after_span: int
    # The manager's weeks from the before window to the after window, in
    # order, including the Free Hit week
    weeks: List[ManagerWeek]
    # League (lowest, highest) score each plotted week, relative to the average
    league_range: Dict[int, Tuple[float, float]]
    # Gameweeks counted towards the average: either side, cached, no other chip
    average_weeks: List[int]
    average: Optional[float]
    # Gameweeks inside the window that are not cached
    missing_weeks: List[int] = field(default_factory=list)

    @property
    def before_cut_by_season_start(self) -> bool:
        """Whether the season starting cut the before side short."""
        return self.gameweek - 1 < self.window

    @property
    def after_cut_by(self) -> Optional[str]:
        """Why the after side is shorter than the window: "season end" or
        "cache", or None if it isn't."""
        return _after_cut_by(self.gameweek, self.window, self.after_span)

    @property
    def relative_score(self) -> Optional[float]:
        """The Free Hit week's own score relative to the league average."""
        return next((w.relative for w in self.weeks if w.gameweek == self.gameweek), None)

    @property
    def uplift(self) -> Optional[float]:
        """The Free Hit week's score minus the average, or None without both."""
        if self.average is None or self.relative_score is None:
            return None
        return self.relative_score - self.average

    @property
    def rank(self) -> Optional[int]:
        """Where the Free Hit week ranks among it and the averaged weeks,
        from 1 (best); ties go to the Free Hit."""
        score = self.relative_score
        if score is None:
            return None
        scores = {w.gameweek: w.relative for w in self.weeks}
        return 1 + sum(scores[g] > score for g in self.average_weeks)

    @property
    def ranked_weeks(self) -> int:
        """How many weeks the rank is out of: the Free Hit and averaged weeks."""
        return len(self.average_weeks) + 1

    @property
    def rank_text(self) -> Optional[str]:
        """Where the Free Hit week ranked, e.g. "best of 7 weeks" or
        "2nd best of 7 weeks"."""
        rank = self.rank
        if rank is None:
            return None
        if rank == 1:
            place = "best"
        elif rank == self.ranked_weeks:
            place = "worst"
        else:
            suffix = "th" if 10 <= rank % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(rank % 10, "th")
            place = f"{rank}{suffix} best"
        return f"{place} of {self.ranked_weeks} weeks"


@dataclass
class ChipAnalysis:
    """Every use of one chip (e.g. Wildcard 1) in a league."""
    league_id: int
    league_name: str
    chip_window: ChipWindow
    window: int
    latest_gameweek: int
    uses: list
    # Gameweeks in the chip's window (up to the latest cached) that are not cached:
    # a chip played in one of these can't be found
    missing_chip_weeks: List[int]


def chip_windows(bootstrap_data: dict, chip_name: str) -> List[ChipWindow]:
    """
    Return a chip's windows from bootstrap data, numbered from 1 in order.

    Args:
        bootstrap_data: Bootstrap static data, with its `chips` list
        chip_name: FPL chip name, e.g. "wildcard"

    Returns:
        list: ChipWindow per use of the chip, earliest first
    """
    entries = sorted(
        (c for c in bootstrap_data.get("chips", []) if c.get("name") == chip_name),
        key=lambda c: c.get("start_event", 0),
    )
    return [
        ChipWindow(number=i, start=c["start_event"], stop=c["stop_event"])
        for i, c in enumerate(entries, start=1)
    ]


def load_league_weeks(league_id: int, gameweeks: List[int]) -> Dict[int, Dict[str, Tuple[int, Optional[str]]]]:
    """
    Load every manager's score and active chip for each gameweek.

    Scores are after transfer hits, since a hit is part of how a week went.

    Args:
        league_id: League ID
        gameweeks: Gameweeks to load

    Returns:
        dict: {gameweek: {manager name: (points after hits, active chip or None)}},
              without gameweeks that have no cached data
    """
    weeks: Dict[int, Dict[str, Tuple[int, Optional[str]]]] = {}
    for gameweek in gameweeks:
        records = fpl.load_gameweek_scores(league_id, gameweek)
        if not records:
            continue
        row = {}
        for record in records:
            manager_path = storage.get_cache_path(gameweek, "manager", manager_id=record["entry"])
            manager_data = storage.load_from_cache(manager_path) or {}
            net = record["event_total"] - record.get("event_transfers_cost", 0)
            row[record["player_name"]] = (net, manager_data.get("active_chip"))
        weeks[gameweek] = row
    return weeks


def relative_to_average(
    weeks: Dict[int, Dict[str, Tuple[int, Optional[str]]]],
) -> Tuple[Dict[str, Dict[int, ManagerWeek]], Dict[int, Tuple[float, float]]]:
    """
    Express each score relative to that gameweek's league average.

    Args:
        weeks: Output of load_league_weeks

    Returns:
        tuple: ({manager name: {gameweek: ManagerWeek}},
                {gameweek: (lowest, highest) relative score in the league})
    """
    by_manager: Dict[str, Dict[int, ManagerWeek]] = {}
    league_range: Dict[int, Tuple[float, float]] = {}
    for gameweek, row in weeks.items():
        if not row:
            continue
        average = sum(points for points, _ in row.values()) / len(row)
        relatives = []
        for name, (points, chip) in row.items():
            relative = points - average
            relatives.append(relative)
            by_manager.setdefault(name, {})[gameweek] = ManagerWeek(gameweek, relative, chip)
        league_range[gameweek] = (min(relatives), max(relatives))
    return by_manager, league_range


def _average(values: List[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _after_span(gameweek: int, window: int, latest_gameweek: int) -> int:
    """Gameweeks after a chip to use: the window, cut by season end or cache."""
    return max(0, min(window, SEASON_GAMEWEEKS - gameweek, latest_gameweek - gameweek))


def _counted(span, manager_weeks: Dict[int, ManagerWeek]) -> List[int]:
    """Gameweeks in span that count: cached, and with no chip played."""
    return [g for g in span if g in manager_weeks and manager_weeks[g].chip is None]


def build_wildcard_use(
    fpl_name: str,
    number: int,
    gameweek: int,
    window: int,
    manager_weeks: Dict[int, ManagerWeek],
    league_range: Dict[int, Tuple[float, float]],
    available: List[int],
    latest_gameweek: int,
) -> WildcardUse:
    """
    Work out one manager's form either side of their Wildcard.

    The after window is the `window` gameweeks after the Wildcard, or fewer if
    the season ends or the cache runs out first. The before window is the same
    length as the after window, to keep the comparison (and the chart)
    balanced, but is cut shorter for an early Wildcard: a GW2 Wildcard has only
    GW1 before it, and that shouldn't cut its after window. The Wildcard week
    itself is in neither.

    Weeks in which the manager played another chip are left out of the
    averages, as are weeks with no cached data; these leave gaps rather than
    shortening the windows.

    The chart covers just these weeks: the Wildcard week and the windows
    either side of it.

    Args:
        fpl_name: Manager's FPL name
        number: Which Wildcard (1 or 2)
        gameweek: Gameweek the Wildcard was played
        window: Gameweeks either side to compare
        manager_weeks: The manager's weeks, from relative_to_average
        league_range: League range per gameweek, from relative_to_average
        available: All cached gameweeks
        latest_gameweek: Latest cached gameweek

    Returns:
        WildcardUse
    """
    after_span = _after_span(gameweek, window, latest_gameweek)
    before_span = min(after_span, gameweek - 1)
    before_range = range(gameweek - before_span, gameweek)
    after_range = range(gameweek + 1, gameweek + after_span + 1)

    before_weeks = _counted(before_range, manager_weeks)
    after_weeks = _counted(after_range, manager_weeks)
    missing = [g for g in list(before_range) + list(after_range) if g not in available]

    plotted = [g for g in list(before_range) + [gameweek] + list(after_range)
               if g in manager_weeks]

    return WildcardUse(
        fpl_name=fpl_name,
        number=number,
        gameweek=gameweek,
        window=window,
        before_span=before_span,
        after_span=after_span,
        weeks=[manager_weeks[g] for g in plotted],
        league_range={g: league_range[g] for g in plotted if g in league_range},
        before_weeks=before_weeks,
        after_weeks=after_weeks,
        before_average=_average([manager_weeks[g].relative for g in before_weeks]),
        after_average=_average([manager_weeks[g].relative for g in after_weeks]),
        missing_weeks=missing,
    )


def build_freehit_use(
    fpl_name: str,
    number: int,
    gameweek: int,
    window: int,
    manager_weeks: Dict[int, ManagerWeek],
    league_range: Dict[int, Tuple[float, float]],
    available: List[int],
    latest_gameweek: int,
) -> FreeHitUse:
    """
    Work out one manager's Free Hit week against their average around it.

    The average pools the `window` gameweeks either side of the Free Hit. Each
    side is cut short only by the start or end of the season, or (after) by
    the cache running out. Unlike the Wildcard, the sides aren't balanced: a
    Free Hit is one week, so there is no before and after to compare, and a
    recent Free Hit can still be compared with the weeks before it.

    Weeks in which the manager played another chip are left out of the
    average, as are weeks with no cached data; these leave gaps rather than
    shortening the window.

    Args:
        fpl_name: Manager's FPL name
        number: Which Free Hit (1 or 2)
        gameweek: Gameweek the Free Hit was played
        window: Gameweeks either side to average
        manager_weeks: The manager's weeks, from relative_to_average
        league_range: League range per gameweek, from relative_to_average
        available: All cached gameweeks
        latest_gameweek: Latest cached gameweek

    Returns:
        FreeHitUse
    """
    after_span = _after_span(gameweek, window, latest_gameweek)
    before_span = min(window, gameweek - 1)
    before_range = range(gameweek - before_span, gameweek)
    after_range = range(gameweek + 1, gameweek + after_span + 1)
    span = list(before_range) + list(after_range)

    average_weeks = _counted(span, manager_weeks)
    plotted = [g for g in list(before_range) + [gameweek] + list(after_range)
               if g in manager_weeks]

    return FreeHitUse(
        fpl_name=fpl_name,
        number=number,
        gameweek=gameweek,
        window=window,
        before_span=before_span,
        after_span=after_span,
        weeks=[manager_weeks[g] for g in plotted],
        league_range={g: league_range[g] for g in plotted if g in league_range},
        average_weeks=average_weeks,
        average=_average([manager_weeks[g].relative for g in average_weeks]),
        missing_weeks=[g for g in span if g not in available],
    )


def _analyse_chip(league_id: int, chip_name: str, number: int, window: int, build_use) -> ChipAnalysis:
    """
    Find every use of one of a chip's uses in a league, and build each.

    Args:
        league_id: League ID
        chip_name: FPL chip name, e.g. "wildcard"
        number: Which use of the chip (1 or 2)
        window: Gameweeks either side of each use
        build_use: build_wildcard_use or build_freehit_use

    Returns:
        ChipAnalysis

    Raises:
        ValueError: If the league has no cached data, the season has no such
                    chip, or the window is outside 1 to MAX_WINDOW
    """
    label = CHIP_NAMES.get(chip_name, chip_name)
    if not 1 <= window <= MAX_WINDOW:
        raise ValueError(f"The window must be between 1 and {MAX_WINDOW} gameweeks")
    available = stats.get_available_gameweeks(league_id)
    if not available:
        raise ValueError(
            f"No cached data found for league {league_id}. "
            f"Run 'lig fetch -l {league_id} -g <n>' first."
        )
    latest = max(available)

    bootstrap = storage.load_from_cache(storage.get_cache_path(latest, "bootstrap")) or {}
    windows = chip_windows(bootstrap, chip_name)
    if not windows:
        raise ValueError(f"The GW{latest} bootstrap data lists no {label} chips")
    chip_window = next((w for w in windows if w.number == number), None)
    if chip_window is None:
        raise ValueError(f"This season has {len(windows)} {label}(s), so there is no {label} {number}")

    league_data = storage.load_from_cache(storage.get_cache_path(latest, "league", league_id=league_id)) or {}
    league_name = league_data.get("league", {}).get("name") or f"League {league_id}"

    weeks = load_league_weeks(league_id, available)
    by_manager, league_range = relative_to_average(weeks)

    uses = []
    for gameweek in range(chip_window.start, chip_window.stop + 1):
        for name, (_, chip) in weeks.get(gameweek, {}).items():
            if chip == chip_name:
                uses.append(build_use(
                    name, number, gameweek, window,
                    by_manager[name], league_range, available, latest,
                ))

    missing_chip_weeks = [
        g for g in range(chip_window.start, min(chip_window.stop, latest) + 1)
        if g not in available
    ]

    return ChipAnalysis(
        league_id=league_id,
        league_name=league_name,
        chip_window=chip_window,
        window=window,
        latest_gameweek=latest,
        uses=uses,
        missing_chip_weeks=missing_chip_weeks,
    )


def analyse_wildcard(league_id: int, number: int, window: int = DEFAULT_WINDOW) -> ChipAnalysis:
    """
    Analyse every use of a Wildcard in a league.

    Args:
        league_id: League ID
        number: Which Wildcard (1 or 2)
        window: Gameweeks either side of each Wildcard to compare

    Returns:
        ChipAnalysis, with a WildcardUse per use

    Raises:
        ValueError: If the league has no cached data, the season has no such
                    Wildcard, or the window is outside 1 to MAX_WINDOW
    """
    return _analyse_chip(league_id, "wildcard", number, window, build_wildcard_use)


def analyse_freehit(league_id: int, number: int, window: int = DEFAULT_WINDOW) -> ChipAnalysis:
    """
    Analyse every use of a Free Hit in a league.

    Args:
        league_id: League ID
        number: Which Free Hit (1 or 2)
        window: Gameweeks either side of each Free Hit to average

    Returns:
        ChipAnalysis, with a FreeHitUse per use

    Raises:
        ValueError: If the league has no cached data, the season has no such
                    Free Hit, or the window is outside 1 to MAX_WINDOW
    """
    return _analyse_chip(league_id, "freehit", number, window, build_freehit_use)


def format_gameweeks(gameweeks: List[int]) -> str:
    """
    Format gameweeks compactly, joining runs: [8, 17, 18, 19] -> "GW8, GW17–19".
    """
    parts = []
    run: List[int] = []
    for gameweek in sorted(gameweeks):
        if run and gameweek == run[-1] + 1:
            run.append(gameweek)
            continue
        if run:
            parts.append(f"GW{run[0]}" if len(run) == 1 else f"GW{run[0]}–{run[-1]}")
        run = [gameweek]
    if run:
        parts.append(f"GW{run[0]}" if len(run) == 1 else f"GW{run[0]}–{run[-1]}")
    return ", ".join(parts)
