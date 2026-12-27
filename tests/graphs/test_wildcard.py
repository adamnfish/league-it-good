"""
Tests for graphs/charts/wildcard.py

Renders charts for typical and edge-case Wildcard uses, and checks that the
text fits: no labels overlap each other or run off the figure.
"""

from __future__ import annotations

import pytest
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from src.chip_analysis import ManagerWeek, build_wildcard_use
from src.graphs import render
from src.graphs.charts.wildcard import build_wildcard_figure, render_wildcard_chart
from src.graphs.config import LeagueConfig, ManagerConfig


CONFIG = LeagueConfig(id=12345, managers=[
    ManagerConfig(fpl_name="Adam Fisher", display_name="Adam", colour="#e63946"),
])

# Swings either side of the league average, with a couple of big weeks
PATTERN = [12, -18, 4, -6, 25, -30, 8, 15, -3, 20, -12, 6, 30, -25, 2, 10, -8, 14, 0]


def make_use(gameweek, latest=19, chips=None, missing=(), window=4, number=1,
             fpl_name="Adam Fisher"):
    chips = chips or {}
    gameweeks = [g for g in range(1, latest + 1) if g not in missing]
    weeks = {
        g: ManagerWeek(g, float(PATTERN[(g - 1) % len(PATTERN)]), chips.get(g))
        for g in gameweeks
    }
    weeks[gameweek] = ManagerWeek(gameweek, weeks[gameweek].relative, "wildcard")
    league_range = {g: (min(-35.0, weeks[g].relative), max(35.0, weeks[g].relative))
                    for g in gameweeks}
    return build_wildcard_use(fpl_name, number, gameweek, window,
                              weeks, league_range, gameweeks, latest)


CASES = {
    "typical": dict(gameweek=8),
    "early": dict(gameweek=2),
    "one_week_after": dict(gameweek=16, latest=17),
    "at_the_peak": dict(gameweek=13),          # wildcard week is the highest score
    "chips_nearby": dict(gameweek=10, chips={7: "bboost", 12: "freehit", 19: "3xc"}),
    "missing_week": dict(gameweek=10, missing=(8,)),
    "late": dict(gameweek=19, latest=23),
    "unknown_manager": dict(gameweek=8, fpl_name="Someone Else"),
    # A chip on the highest score, at the right edge, under the headline
    "chip_under_headline": dict(gameweek=9, latest=13, chips={13: "3xc"}),
    "long_name": dict(gameweek=8, fpl_name="Bartholomew Fitzwilliam-Smythe"),
    # One week either side: the two average labels sit close together
    "window_of_one": dict(gameweek=8, window=1),
    "window_of_two": dict(gameweek=8, window=2),
}


@pytest.mark.parametrize("name", CASES)
def test_text_fits(name):
    fig = build_wildcard_figure(make_use(**CASES[name]), CONFIG,
                                "A Rather Long League Name For Testing")
    try:
        assert render.find_text_problems(fig) == []
    finally:
        plt.close(fig)


@pytest.mark.parametrize("gameweek, latest, expected", [
    (8, 19, "4 weeks either side"),
    (2, 19, "1 week before, 4 weeks after"),
    (12, 13, "1 week either side"),
])
def test_description_gives_weeks_each_side(gameweek, latest, expected):
    from src.graphs.charts.wildcard import _describe_window
    assert _describe_window(make_use(gameweek, latest=latest)).endswith(expected)


def test_renders_png(tmp_path):
    output = tmp_path / "nested" / "wildcard.png"
    assert render_wildcard_chart(make_use(8), CONFIG, "League", output)
    assert output.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_no_chart_for_wildcard_in_latest_week(tmp_path):
    use = make_use(16, latest=16)
    assert use.after_span == 0
    output = tmp_path / "wildcard.png"
    assert not render_wildcard_chart(use, CONFIG, "League", output)
    assert not output.exists()


def test_nothing_to_plot(tmp_path):
    use = make_use(8)
    use.weeks = []
    output = tmp_path / "wildcard.png"
    assert not render_wildcard_chart(use, CONFIG, "League", output)
    assert not output.exists()


class TestFindTextProblems:
    def test_reports_overlap(self):
        fig, ax = plt.subplots()
        ax.text(0.5, 0.5, "first label", transform=ax.transAxes)
        ax.text(0.5, 0.5, "second label", transform=ax.transAxes)
        try:
            assert render.find_text_problems(fig) == ["'first label' overlaps 'second label'"]
        finally:
            plt.close(fig)

    def test_reports_text_off_figure(self):
        fig, ax = plt.subplots()
        fig.text(0.99, 0.5, "this runs off the edge")
        try:
            assert render.find_text_problems(fig) == ["'this runs off the edge' runs off the figure"]
        finally:
            plt.close(fig)

    def test_clean_figure(self):
        fig, ax = plt.subplots()
        ax.text(0.1, 0.1, "one", transform=ax.transAxes)
        ax.text(0.8, 0.8, "two", transform=ax.transAxes)
        try:
            assert render.find_text_problems(fig) == []
        finally:
            plt.close(fig)


def _use_from_scores(gameweek, scores):
    """A Wildcard use from {gameweek: relative score}."""
    weeks = {g: ManagerWeek(g, float(v), "wildcard" if g == gameweek else None)
             for g, v in scores.items()}
    league_range = {g: (-35.0, 35.0) for g in scores}
    return build_wildcard_use("Adam Fisher", 1, gameweek, 4,
                              weeks, league_range, list(scores), max(scores))


def test_average_labels_clear_of_avatar():
    from src.graphs.charts.chip_common import avatar_box
    # Wildcard week level with both averages
    scores = {g: 3 + (1 if g % 2 else -1) for g in range(2, 11)}
    scores[6] = 3
    use = _use_from_scores(6, scores)
    fig = build_wildcard_figure(use, CONFIG, "League")
    try:
        ax = fig.axes[0]
        renderer = fig.canvas.get_renderer()
        avatar = avatar_box(fig, ax, use.gameweek, use.relative_score)
        labels = [t for t in ax.texts if t.get_text().startswith("average ")]
        assert len(labels) == 2
        for label in labels:
            assert not label.get_window_extent(renderer).overlaps(avatar), label.get_text()
        assert render.find_text_problems(fig) == []
    finally:
        plt.close(fig)


def test_average_label_moves_past_an_obstacle():
    """A label blocked on both sides of its line moves further out."""
    from matplotlib.transforms import Bbox
    from src.graphs.charts.chip_common import place_labels
    from src.graphs.charts.wildcard import _label_offsets
    fig = build_wildcard_figure(make_use(8), CONFIG, "League")
    try:
        ax = fig.axes[0]
        renderer = fig.canvas.get_renderer()
        label = next(t for t in ax.texts if t.get_text().startswith("average "))
        x, y = ax.transData.transform(label.xy)
        width = label.get_window_extent(renderer).width
        # Covers 20 points above and below the line, where the near offsets go
        blocker = Bbox.from_extents(x - width * 2, y - 20, x + width * 2, y + 20)
        place_labels(fig, ax, [(label, _label_offsets(1))], [blocker])
        assert not label.get_window_extent(renderer).overlaps(blocker)
        assert abs(label.xyann[1]) > 20
        assert label.xyann[0] == 0
    finally:
        plt.close(fig)


def _contrast(a, b):
    def lum(h):
        h = h.lstrip("#")
        c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    high, low = sorted([lum(a), lum(b)], reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_average_labels_meet_aaa_contrast():
    from src.graphs import render
    from src.graphs.charts.chip_common import AVERAGE_LABEL_COLOUR
    assert _contrast(AVERAGE_LABEL_COLOUR, render.BACKGROUND) >= 7
