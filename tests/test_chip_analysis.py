"""Tests for src/chip_analysis.py"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from src import chip_analysis as ca
from src.chip_analysis import ChipWindow, ManagerWeek


BOOTSTRAP = {
    "chips": [
        {"name": "wildcard", "start_event": 20, "stop_event": 38},
        {"name": "bboost", "start_event": 1, "stop_event": 19},
        {"name": "wildcard", "start_event": 2, "stop_event": 19},
        {"name": "freehit", "start_event": 2, "stop_event": 19},
        {"name": "freehit", "start_event": 20, "stop_event": 38},
    ]
}

def flat_weeks(gameweeks, relative=0.0, chips=None):
    """A manager's weeks, all at `relative`, with optional chips by gameweek."""
    chips = chips or {}
    return {g: ManagerWeek(g, relative, chips.get(g)) for g in gameweeks}


def build(gameweek, manager_weeks, window=4, available=None, latest=None):
    available = sorted(manager_weeks) if available is None else available
    latest = max(manager_weeks) if latest is None else latest
    league_range = {g: (-10.0, 10.0) for g in manager_weeks}
    return ca.build_wildcard_use(
        "Adam", 1, gameweek, window, manager_weeks, league_range, available, latest,
    )


# ---------------------------------------------------------------------------
# chip_windows
# ---------------------------------------------------------------------------

class TestChipWindows:
    def test_numbered_in_order_of_start(self):
        windows = ca.chip_windows(BOOTSTRAP, "wildcard")
        assert windows == [ChipWindow(1, 2, 19), ChipWindow(2, 20, 38)]

    def test_other_chips_ignored(self):
        assert ca.chip_windows(BOOTSTRAP, "bboost") == [ChipWindow(1, 1, 19)]

    def test_no_chips(self):
        assert ca.chip_windows({}, "wildcard") == []


# ---------------------------------------------------------------------------
# relative_to_average
# ---------------------------------------------------------------------------

class TestRelativeToAverage:
    def test_scores_relative_to_week_average(self):
        weeks = {1: {"Adam": (60, None), "Beth": (40, "3xc")}}
        by_manager, league_range = ca.relative_to_average(weeks)
        assert by_manager["Adam"][1] == ManagerWeek(1, 10.0, None)
        assert by_manager["Beth"][1] == ManagerWeek(1, -10.0, "3xc")
        assert league_range[1] == (-10.0, 10.0)

    def test_average_uses_managers_present_that_week(self):
        weeks = {1: {"Adam": (60, None), "Beth": (40, None)}, 2: {"Adam": (50, None)}}
        by_manager, _ = ca.relative_to_average(weeks)
        assert by_manager["Adam"][2].relative == 0.0
        assert 2 not in by_manager["Beth"]


# ---------------------------------------------------------------------------
# build_wildcard_use
# ---------------------------------------------------------------------------

class TestBuildWildcardUse:
    def test_windows_either_side_exclude_wildcard_week(self):
        use = build(10, flat_weeks(range(1, 20)))
        assert use.before_weeks == [6, 7, 8, 9]
        assert use.after_weeks == [11, 12, 13, 14]

    def test_averages_and_change(self):
        weeks = flat_weeks(range(1, 20))
        for g in (6, 7, 8, 9):
            weeks[g] = ManagerWeek(g, -8.0, None)
        for g in (11, 12, 13, 14):
            weeks[g] = ManagerWeek(g, 4.0, None)
        weeks[10] = ManagerWeek(10, 50.0, "wildcard")   # not in either average
        use = build(10, weeks)
        assert use.before_average == -8.0
        assert use.after_average == 4.0
        assert use.change == 12.0
        assert use.relative_score == 50.0

    def test_other_chip_weeks_left_out_of_averages(self):
        weeks = flat_weeks(range(1, 20), chips={8: "bboost", 12: "freehit"})
        use = build(10, weeks)
        assert use.before_weeks == [6, 7, 9]
        assert use.after_weeks == [11, 13, 14]

    def test_early_wildcard_keeps_full_after_window(self):
        use = build(2, flat_weeks(range(1, 20)))
        assert (use.before_span, use.after_span) == (1, 4)
        assert use.before_weeks == [1]
        assert use.after_weeks == [3, 4, 5, 6]
        assert use.before_cut_by_season_start
        assert use.after_cut_by is None
        assert use.missing_weeks == []

    def test_missing_cached_week_reported(self):
        weeks = flat_weeks(w for w in range(1, 20) if w != 8)
        use = build(10, weeks)
        assert use.before_weeks == [6, 7, 9]
        assert use.missing_weeks == [8]

    def test_before_matches_after_when_cache_runs_out(self):
        use = build(12, flat_weeks(range(1, 17)), window=6)
        assert (use.before_span, use.after_span) == (4, 4)
        assert use.before_weeks == [8, 9, 10, 11]
        assert use.after_weeks == [13, 14, 15, 16]
        assert use.after_cut_by == "cache"
        assert not use.before_cut_by_season_start

    def test_early_wildcard_with_cache_running_out(self):
        # GW3 Wildcard, cached to GW5: two weeks after, and the two before
        use = build(3, flat_weeks(range(1, 6)), window=4)
        assert (use.before_span, use.after_span) == (2, 2)
        assert not use.before_cut_by_season_start
        assert use.after_cut_by == "cache"
        # GW2 Wildcard, cached to GW5: three after, only GW1 before
        use = build(2, flat_weeks(range(1, 6)), window=4)
        assert (use.before_span, use.after_span) == (1, 3)
        assert use.before_cut_by_season_start

    def test_wildcard_in_latest_week_has_no_weeks(self):
        use = build(16, flat_weeks(range(1, 17)))
        assert (use.before_span, use.after_span) == (0, 0)
        assert use.before_weeks == []
        assert use.after_weeks == []
        assert use.change is None
        assert use.missing_weeks == []

    def test_window_cut_at_season_end(self):
        use = build(37, flat_weeks(range(1, 39)))
        assert (use.before_span, use.after_span) == (1, 1)
        assert use.before_weeks == [36]
        assert use.after_weeks == [38]
        assert use.after_cut_by == "season end"

    def test_full_window_not_cut(self):
        use = build(10, flat_weeks(range(1, 20)))
        assert (use.before_span, use.after_span) == (4, 4)
        assert use.after_cut_by is None
        assert not use.before_cut_by_season_start

    def test_gaps_do_not_shorten_window(self):
        # GW8 uncached and GW12 a Free Hit: still 4 weeks either side
        weeks = flat_weeks((g for g in range(1, 20) if g != 8), chips={12: "freehit"})
        use = build(10, weeks)
        assert (use.before_span, use.after_span) == (4, 4)
        assert use.before_weeks == [6, 7, 9]
        assert use.after_weeks == [11, 13, 14]

    def test_plotted_weeks_are_the_windows_and_wildcard_week(self):
        use = build(10, flat_weeks(range(1, 25)))
        assert [w.gameweek for w in use.weeks] == list(range(6, 15))
        assert sorted(use.league_range) == list(range(6, 15))

    def test_plotted_weeks_follow_window_size(self):
        use = build(10, flat_weeks(range(1, 25)), window=6)
        assert [w.gameweek for w in use.weeks] == list(range(4, 17))

    def test_plotted_weeks_stop_at_season_start_and_cache(self):
        early = build(2, flat_weeks(range(1, 17)))
        assert [w.gameweek for w in early.weeks] == [1, 2, 3, 4, 5, 6]
        late = build(16, flat_weeks(range(1, 18)))
        assert [w.gameweek for w in late.weeks] == [15, 16, 17]

    def test_plotted_weeks_include_other_chip_weeks(self):
        use = build(10, flat_weeks(range(1, 20), chips={12: "freehit"}))
        assert 12 in [w.gameweek for w in use.weeks]
        assert 12 not in use.after_weeks


# ---------------------------------------------------------------------------
# build_freehit_use
# ---------------------------------------------------------------------------

def build_fh(gameweek, manager_weeks, window=4, available=None, latest=None):
    available = sorted(manager_weeks) if available is None else available
    latest = max(manager_weeks) if latest is None else latest
    league_range = {g: (-10.0, 10.0) for g in manager_weeks}
    weeks = dict(manager_weeks)
    if gameweek in weeks:
        weeks[gameweek] = ManagerWeek(gameweek, weeks[gameweek].relative, "freehit")
    return ca.build_freehit_use(
        "Adam", 1, gameweek, window, weeks, league_range, available, latest,
    )


def scored(scores):
    """A manager's weeks from {gameweek: relative score}."""
    return {g: ManagerWeek(g, float(v), None) for g, v in scores.items()}


class TestBuildFreeHitUse:
    def test_average_pools_both_sides_without_free_hit_week(self):
        use = build_fh(10, flat_weeks(range(1, 20)))
        assert use.average_weeks == [6, 7, 8, 9, 11, 12, 13, 14]
        assert (use.before_span, use.after_span) == (4, 4)

    def test_average_and_uplift(self):
        scores = {g: 0 for g in range(1, 20)}
        scores.update({8: -6, 9: -2, 11: 4, 12: 8, 10: 30})
        use = build_fh(10, scored(scores), window=2)
        assert use.average == 1.0
        assert use.relative_score == 30.0
        assert use.uplift == 29.0

    def test_other_chip_weeks_left_out_of_average(self):
        weeks = flat_weeks(range(1, 20), chips={8: "bboost", 12: "wildcard"})
        use = build_fh(10, weeks)
        assert use.average_weeks == [6, 7, 9, 11, 13, 14]
        assert 8 in [w.gameweek for w in use.weeks]

    def test_recent_free_hit_uses_weeks_before_only(self):
        # Unlike the Wildcard, the before side isn't cut to match the after side
        use = build_fh(16, flat_weeks(range(1, 17), relative=3.0))
        assert (use.before_span, use.after_span) == (4, 0)
        assert use.average_weeks == [12, 13, 14, 15]
        assert use.average == 3.0
        assert use.after_cut_by == "cache"

    def test_after_side_cut_by_cache(self):
        use = build_fh(14, flat_weeks(range(1, 17)))
        assert (use.before_span, use.after_span) == (4, 2)
        assert use.after_cut_by == "cache"
        assert not use.before_cut_by_season_start

    def test_after_side_cut_by_season_end(self):
        use = build_fh(37, flat_weeks(range(1, 39)))
        assert (use.before_span, use.after_span) == (4, 1)
        assert use.after_cut_by == "season end"

    def test_early_free_hit_keeps_full_after_side(self):
        use = build_fh(2, flat_weeks(range(1, 20)))
        assert (use.before_span, use.after_span) == (1, 4)
        assert use.average_weeks == [1, 3, 4, 5, 6]
        assert use.before_cut_by_season_start

    def test_full_window_not_cut(self):
        use = build_fh(10, flat_weeks(range(1, 20)))
        assert use.after_cut_by is None
        assert not use.before_cut_by_season_start

    def test_missing_cached_week_reported(self):
        use = build_fh(10, flat_weeks(g for g in range(1, 20) if g != 8))
        assert use.missing_weeks == [8]
        assert 8 not in use.average_weeks

    def test_nothing_to_compare(self):
        weeks = flat_weeks(range(1, 6), chips={1: "wildcard", 3: "bboost", 4: "3xc", 5: "manager"})
        use = build_fh(2, weeks)
        assert use.average_weeks == []
        assert use.average is None
        assert use.uplift is None

    def test_plotted_weeks_are_the_window_and_free_hit_week(self):
        use = build_fh(10, flat_weeks(range(1, 25)))
        assert [w.gameweek for w in use.weeks] == list(range(6, 15))
        assert sorted(use.league_range) == list(range(6, 15))

    def test_rank_among_averaged_weeks(self):
        scores = {8: 5, 9: -3, 10: 2, 11: 9, 12: 0}
        use = build_fh(10, scored(scores), window=2)
        assert use.rank == 3
        assert use.ranked_weeks == 5
        assert use.rank_text == "3rd best of 5 weeks"

    def test_rank_ties_go_to_the_free_hit(self):
        use = build_fh(10, scored({9: 4, 10: 4, 11: 1}), window=1)
        assert use.rank == 1
        assert use.rank_text == "best of 3 weeks"

    def test_rank_text_worst(self):
        use = build_fh(10, scored({9: 4, 10: -8, 11: 1}), window=1)
        assert use.rank_text == "worst of 3 weeks"

    @pytest.mark.parametrize("rank, text", [(2, "2nd"), (11, "11th"), (12, "12th"), (13, "13th")])
    def test_rank_text_ordinals(self, rank, text):
        scores = {g: 0 for g in range(1, 30)}
        for g in range(1, rank):
            scores[g] = 10          # better than the Free Hit
        scores[15] = 5              # the Free Hit
        use = build_fh(15, scored(scores), window=14)
        assert use.rank == rank
        assert use.rank_text.startswith(f"{text} best")


# ---------------------------------------------------------------------------
# analyse_wildcard
# ---------------------------------------------------------------------------

def fake_cache(path):
    if path.endswith("bootstrap.json"):
        return BOOTSTRAP
    if "league_" in path:
        return {"league": {"name": "Test League"}}
    return None


class TestAnalyseWildcard:
    def run(self, weeks, number=1, available=None):
        available = sorted(weeks) if available is None else available
        with patch.object(ca.stats, "get_available_gameweeks", return_value=available), \
             patch.object(ca.storage, "load_from_cache", side_effect=fake_cache), \
             patch.object(ca, "load_league_weeks", return_value=weeks):
            return ca.analyse_wildcard(12345, number, window=4)

    def test_finds_wildcards_in_chip_window(self):
        weeks = {g: {"Adam": (50, None), "Beth": (50, None)} for g in range(1, 17)}
        weeks[6]["Adam"] = (70, "wildcard")
        weeks[12]["Beth"] = (40, "wildcard")
        analysis = self.run(weeks)
        assert analysis.league_name == "Test League"
        assert [(u.fpl_name, u.gameweek) for u in analysis.uses] == [("Adam", 6), ("Beth", 12)]

    def test_second_wildcard_only_counts_its_window(self):
        weeks = {g: {"Adam": (50, None)} for g in range(1, 25)}
        weeks[6]["Adam"] = (50, "wildcard")
        weeks[22]["Adam"] = (50, "wildcard")
        analysis = self.run(weeks, number=2)
        assert [u.gameweek for u in analysis.uses] == [22]

    def test_missing_chip_weeks_reported(self):
        weeks = {g: {"Adam": (50, None)} for g in range(1, 17) if g != 8}
        analysis = self.run(weeks)
        assert analysis.missing_chip_weeks == [8]

    def test_no_such_wildcard(self):
        weeks = {1: {"Adam": (50, None)}}
        with pytest.raises(ValueError, match="no Wildcard 3"):
            self.run(weeks, number=3)

    def test_window_capped(self):
        weeks = {1: {"Adam": (50, None)}}
        with patch.object(ca.stats, "get_available_gameweeks", return_value=[1]):
            with pytest.raises(ValueError, match="between 1 and 6"):
                ca.analyse_wildcard(12345, 1, window=ca.MAX_WINDOW + 1)

    def test_no_cached_data(self):
        with pytest.raises(ValueError, match="No cached data"):
            self.run({}, available=[])


# ---------------------------------------------------------------------------
# analyse_freehit
# ---------------------------------------------------------------------------

class TestAnalyseFreeHit:
    def run(self, weeks, number=1, available=None):
        available = sorted(weeks) if available is None else available
        with patch.object(ca.stats, "get_available_gameweeks", return_value=available), \
             patch.object(ca.storage, "load_from_cache", side_effect=fake_cache), \
             patch.object(ca, "load_league_weeks", return_value=weeks):
            return ca.analyse_freehit(12345, number, window=4)

    def test_finds_free_hits_in_chip_window(self):
        weeks = {g: {"Adam": (50, None), "Beth": (50, None)} for g in range(1, 17)}
        weeks[6]["Adam"] = (80, "freehit")
        weeks[9]["Beth"] = (50, "wildcard")
        analysis = self.run(weeks)
        assert [(u.fpl_name, u.gameweek) for u in analysis.uses] == [("Adam", 6)]
        use = analysis.uses[0]
        assert isinstance(use, ca.FreeHitUse)
        assert use.uplift == 15.0      # Adam 15 above the league average, otherwise level

    def test_second_free_hit_only_counts_its_window(self):
        weeks = {g: {"Adam": (50, None)} for g in range(1, 25)}
        weeks[6]["Adam"] = (50, "freehit")
        weeks[22]["Adam"] = (50, "freehit")
        analysis = self.run(weeks, number=2)
        assert [u.gameweek for u in analysis.uses] == [22]
        assert analysis.chip_window == ChipWindow(2, 20, 38)

    def test_no_such_free_hit(self):
        with pytest.raises(ValueError, match="2 Free Hit\\(s\\), so there is no Free Hit 3"):
            self.run({1: {"Adam": (50, None)}}, number=3)

    def test_no_free_hits_in_season(self):
        with patch.object(ca.stats, "get_available_gameweeks", return_value=[1]), \
             patch.object(ca.storage, "load_from_cache", return_value={"chips": []}):
            with pytest.raises(ValueError, match="lists no Free Hit chips"):
                ca.analyse_freehit(12345, 1)


# ---------------------------------------------------------------------------
# format_gameweeks
# ---------------------------------------------------------------------------

class TestFormatGameweeks:
    def test_runs_joined(self):
        assert ca.format_gameweeks([19, 8, 17, 18]) == "GW8, GW17–19"

    def test_single(self):
        assert ca.format_gameweeks([8]) == "GW8"

    def test_empty(self):
        assert ca.format_gameweeks([]) == ""
