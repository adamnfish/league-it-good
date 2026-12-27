"""
Tests for stats_timeseries.py

All functions are tested with synthetic data via monkeypatching of
fpl.load_gameweek_scores — no real cache or FPL API needed.

Run with: python -m pytest src/tests/test_stats_timeseries.py -v
"""

from __future__ import annotations

import pytest
from unittest.mock import patch

from src import stats_timeseries as ts


# ---------------------------------------------------------------------------
# Test data helpers
# ---------------------------------------------------------------------------

def make_manager(name: str, event_total: int, total: int, transfers_cost: int = 0) -> dict:
    """Build a minimal score record as returned by fpl.load_gameweek_scores."""
    return {
        "player_name": name,
        "event_total": event_total,
        "total": total,
        "event_transfers_cost": transfers_cost,
    }


# Reusable fixture: three managers over three gameweeks
MANAGERS_GW1 = [
    make_manager("Adam", 60, 60),
    make_manager("Beth", 50, 50),
    make_manager("Carl", 40, 40),
]
MANAGERS_GW2 = [
    make_manager("Adam", 45, 105),
    make_manager("Beth", 70, 120),
    make_manager("Carl", 55, 95),
]
MANAGERS_GW3 = [
    make_manager("Adam", 80, 185),
    make_manager("Beth", 40, 160),
    make_manager("Carl", 60, 155),
]

# fpl.load_gameweek_scores returns a flat list of score records per gameweek.
GW_DATA = {
    1: MANAGERS_GW1,
    2: MANAGERS_GW2,
    3: MANAGERS_GW3,
}


def fake_load(league_id: int, gameweek: int):
    return GW_DATA.get(gameweek)


# ---------------------------------------------------------------------------
# calculate_weekly_scores
# ---------------------------------------------------------------------------

class TestCalculateWeeklyScores:
    def test_returns_all_managers(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_scores(12345, [1, 2, 3])
        assert set(result.keys()) == {"Adam", "Beth", "Carl"}

    def test_correct_scores_per_gameweek(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_scores(12345, [1, 2, 3])
        assert result["Adam"] == [(1, 60), (2, 45), (3, 80)]
        assert result["Beth"] == [(1, 50), (2, 70), (3, 40)]
        assert result["Carl"] == [(1, 40), (2, 55), (3, 60)]

    def test_results_are_sorted_chronologically(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_scores(12345, [3, 1, 2])  # unsorted input
        gws = [gw for gw, _ in result["Adam"]]
        assert gws == sorted(gws)

    def test_missing_gameweek_skipped(self):
        def sparse_load(league_id, gameweek):
            return GW_DATA.get(gameweek) if gameweek != 2 else None

        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=sparse_load):
            result = ts.calculate_weekly_scores(12345, [1, 2, 3])
        # GW2 missing — Adam should only have GW1 and GW3
        assert len(result["Adam"]) == 2
        assert (2, 45) not in result["Adam"]

    def test_empty_gameweeks_returns_empty(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_scores(12345, [])
        assert result == {}

    def test_single_gameweek(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_scores(12345, [1])
        assert result["Adam"] == [(1, 60)]


# ---------------------------------------------------------------------------
# calculate_weekly_rankings
# ---------------------------------------------------------------------------

class TestCalculateWeeklyRankings:
    def test_returns_all_managers(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_rankings(12345, [1, 2, 3])
        assert set(result.keys()) == {"Adam", "Beth", "Carl"}

    def test_gw1_rankings(self):
        # Adam 60 total → 1st, Beth 50 → 2nd, Carl 40 → 3rd
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_rankings(12345, [1])
        assert result["Adam"] == [(1, 1)]
        assert result["Beth"] == [(1, 2)]
        assert result["Carl"] == [(1, 3)]

    def test_gw2_rankings(self):
        # Beth 120 → 1st, Adam 105 → 2nd, Carl 95 → 3rd
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_rankings(12345, [2])
        assert result["Beth"] == [(2, 1)]
        assert result["Adam"] == [(2, 2)]
        assert result["Carl"] == [(2, 3)]

    def test_tie_gives_same_rank(self):
        tied_data = {1: [
            make_manager("Adam", 60, 60),
            make_manager("Beth", 60, 60),  # tied with Adam
            make_manager("Carl", 40, 40),
        ]}

        def tied_load(league_id, gameweek):
            return tied_data.get(gameweek)

        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=tied_load):
            result = ts.calculate_weekly_rankings(12345, [1])
        assert result["Adam"][0][1] == 1
        assert result["Beth"][0][1] == 1
        # Carl should be 3rd (rank skips 2)
        assert result["Carl"][0][1] == 3

    def test_results_sorted_chronologically(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_rankings(12345, [3, 1, 2])
        gws = [gw for gw, _ in result["Adam"]]
        assert gws == sorted(gws)

    def test_missing_gameweek_skipped(self):
        def sparse_load(league_id, gameweek):
            return GW_DATA.get(gameweek) if gameweek != 2 else None

        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=sparse_load):
            result = ts.calculate_weekly_rankings(12345, [1, 2, 3])
        assert len(result["Adam"]) == 2


# ---------------------------------------------------------------------------
# calculate_cumulative_points
# ---------------------------------------------------------------------------

class TestCalculateCumulativePoints:
    def _run(self, gameweeks, data=None):
        data = GW_DATA if data is None else data
        with patch(
            "src.stats_timeseries.fpl.load_gameweek_scores",
            side_effect=lambda league_id, gw: data.get(gw),
        ):
            return ts.calculate_cumulative_points(12345, gameweeks)

    def test_running_totals_correct(self):
        result = self._run([1, 2, 3])
        # Series is prepended with a (0, 0) origin so all line charts
        # start from the same point.
        assert result["Adam"] == [(0, 0), (1, 60), (2, 105), (3, 185)]
        assert result["Beth"] == [(0, 0), (1, 50), (2, 120), (3, 160)]

    def test_single_gameweek(self):
        result = self._run([1])
        assert result["Adam"] == [(0, 0), (1, 60)]

    def test_empty_gameweeks(self):
        assert self._run([]) == {}

    def test_hits_are_subtracted(self):
        # Adam scores 45 in GW2 but takes a -8 hit, so his total only rises 37.
        data = {
            1: [make_manager("Adam", 60, 60)],
            2: [make_manager("Adam", 45, 97, transfers_cost=8)],
        }
        result = self._run([1, 2], data)
        assert result["Adam"] == [(0, 0), (1, 60), (2, 97)]

    def test_missing_gameweek_does_not_lose_points(self):
        # GW2 is not cached; GW3's total still includes GW2's points.
        data = {1: MANAGERS_GW1, 3: MANAGERS_GW3}
        result = self._run([1, 2, 3], data)
        assert result["Adam"] == [(0, 0), (1, 60), (3, 185)]

    def test_range_counts_from_its_start(self):
        # GW2-3 only: Adam had 60 before the range, so counts 45 then 125.
        result = self._run([2, 3])
        assert result["Adam"] == [(1, 0), (2, 45), (3, 125)]
        assert result["Beth"] == [(1, 0), (2, 70), (3, 110)]

    def test_range_baseline_accounts_for_hits(self):
        # Adam's GW2 total of 97 is 60 before the range + 45 - 8 hit.
        data = {2: [make_manager("Adam", 45, 97, transfers_cost=8)]}
        result = self._run([2], data)
        assert result["Adam"] == [(1, 0), (2, 37)]

    def test_matches_final_league_total(self):
        result = self._run([1, 2, 3])
        for manager in MANAGERS_GW3:
            assert result[manager["player_name"]][-1] == (3, manager["total"])


# ---------------------------------------------------------------------------
# calculate_weekly_wins_losses
# ---------------------------------------------------------------------------

class TestCalculateWeeklyWinsLosses:
    def test_returns_all_managers(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_wins_losses(12345, [1, 2, 3])
        assert set(result.keys()) == {"Adam", "Beth", "Carl"}

    def test_each_result_has_correct_keys(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_wins_losses(12345, [1])
        assert set(result["Adam"].keys()) == {"wins", "losses", "mid"}

    def test_win_counts(self):
        # GW1: Adam wins (60), Carl loses (40)
        # GW2: Beth wins (70), Carl loses (45 — wait, Adam has 45, Carl 55)
        # Actually: GW2 Beth=70 wins, Adam=45 loses
        # GW3: Adam wins (80), Beth loses (40)
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_wins_losses(12345, [1, 2, 3])
        assert result["Adam"]["wins"] == 2   # GW1, GW3
        assert result["Beth"]["wins"] == 1   # GW2
        assert result["Carl"]["wins"] == 0

    def test_loss_counts(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_wins_losses(12345, [1, 2, 3])
        assert result["Carl"]["losses"] == 1   # GW1 (40)
        assert result["Adam"]["losses"] == 1   # GW2 (45)
        assert result["Beth"]["losses"] == 1   # GW3 (40)

    def test_mid_counts(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_wins_losses(12345, [1, 2, 3])
        # GW1: Adam wins, Beth mid, Carl loses
        # GW2: Beth wins, Carl mid, Adam loses
        # GW3: Adam wins, Carl mid, Beth loses
        assert result["Adam"]["mid"] == 0   # won or lost every week
        assert result["Beth"]["mid"] == 1   # mid only in GW1
        assert result["Carl"]["mid"] == 2   # mid in GW2 and GW3

    def test_wins_losses_mid_sum_to_total_gameweeks(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_weekly_wins_losses(12345, [1, 2, 3])
        for manager, counts in result.items():
            assert counts["wins"] + counts["losses"] + counts["mid"] == 3

    def test_tied_win_both_get_win(self):
        tied_data = {1: [
            make_manager("Adam", 60, 60),
            make_manager("Beth", 60, 60),
            make_manager("Carl", 40, 40),
        ]}

        def tied_load(league_id, gameweek):
            return tied_data.get(gameweek)

        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=tied_load):
            result = ts.calculate_weekly_wins_losses(12345, [1])
        assert result["Adam"]["wins"] == 1
        assert result["Beth"]["wins"] == 1

    def test_two_managers_one_tied_as_loss(self):
        tied_loss_data = {1: [
            make_manager("Adam", 60, 60),
            make_manager("Beth", 40, 40),
            make_manager("Carl", 40, 40),
        ]}

        def tied_load(league_id, gameweek):
            return tied_loss_data.get(gameweek)

        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=tied_load):
            result = ts.calculate_weekly_wins_losses(12345, [1])
        assert result["Beth"]["losses"] == 1
        assert result["Carl"]["losses"] == 1

    def test_missing_gameweek_skipped(self):
        def sparse_load(league_id, gameweek):
            return GW_DATA.get(gameweek) if gameweek != 2 else None

        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=sparse_load):
            result = ts.calculate_weekly_wins_losses(12345, [1, 2, 3])
        for manager in result.values():
            assert manager["wins"] + manager["losses"] + manager["mid"] == 2


# ---------------------------------------------------------------------------
# calculate_score_consistency
# ---------------------------------------------------------------------------

class TestCalculateScoreConsistency:
    def test_returns_all_managers(self):
        weekly = {
            "Adam": [(1, 60), (2, 45), (3, 80)],
            "Beth": [(1, 50), (2, 70), (3, 40)],
        }
        result = ts.calculate_score_consistency(weekly)
        assert set(result.keys()) == {"Adam", "Beth"}

    def test_correct_keys(self):
        weekly = {"Adam": [(1, 60), (2, 40)]}
        result = ts.calculate_score_consistency(weekly)
        assert set(result["Adam"].keys()) == {"mean", "std", "high", "low", "range"}

    def test_mean_correct(self):
        weekly = {"Adam": [(1, 60), (2, 40), (3, 50)]}
        result = ts.calculate_score_consistency(weekly)
        assert result["Adam"]["mean"] == pytest.approx(50.0)

    def test_high_and_low(self):
        weekly = {"Adam": [(1, 60), (2, 40), (3, 80)]}
        result = ts.calculate_score_consistency(weekly)
        assert result["Adam"]["high"] == 80.0
        assert result["Adam"]["low"] == 40.0

    def test_range_is_high_minus_low(self):
        weekly = {"Adam": [(1, 60), (2, 40), (3, 80)]}
        result = ts.calculate_score_consistency(weekly)
        assert result["Adam"]["range"] == pytest.approx(40.0)

    def test_std_zero_for_identical_scores(self):
        weekly = {"Adam": [(1, 50), (2, 50), (3, 50)]}
        result = ts.calculate_score_consistency(weekly)
        assert result["Adam"]["std"] == pytest.approx(0.0)

    def test_std_positive_for_varied_scores(self):
        weekly = {"Adam": [(1, 60), (2, 40), (3, 80)]}
        result = ts.calculate_score_consistency(weekly)
        assert result["Adam"]["std"] > 0

    def test_single_gameweek(self):
        weekly = {"Adam": [(1, 60)]}
        result = ts.calculate_score_consistency(weekly)
        assert result["Adam"]["mean"] == 60.0
        assert result["Adam"]["std"] == 0.0
        assert result["Adam"]["high"] == 60.0
        assert result["Adam"]["low"] == 60.0

    def test_empty_manager_skipped(self):
        weekly = {"Adam": [], "Beth": [(1, 50)]}
        result = ts.calculate_score_consistency(weekly)
        assert "Adam" not in result
        assert "Beth" in result

    def test_empty_input(self):
        result = ts.calculate_score_consistency({})
        assert result == {}


# ---------------------------------------------------------------------------
# calculate_all_timeseries (integration)
# ---------------------------------------------------------------------------

class TestCalculateAllTimeseries:
    def test_returns_all_keys(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_all_timeseries(12345, [1, 2, 3])
        assert set(result.keys()) == {
            "weekly_scores",
            "weekly_rankings",
            "cumulative_points",
            "wins_losses",
            "consistency",
        }

    def test_cumulative_matches_league_totals(self):
        with patch("src.stats_timeseries.fpl.load_gameweek_scores", side_effect=fake_load):
            result = ts.calculate_all_timeseries(12345, [1, 2, 3])
        # Adam's GW3 league total is 185
        cumulative = result["cumulative_points"]
        assert cumulative["Adam"][-1] == (3, 185)
