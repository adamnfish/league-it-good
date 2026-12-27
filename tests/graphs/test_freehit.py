"""
Tests for graphs/charts/freehit.py

Renders charts for typical and edge-case Free Hit uses, and checks that the
text fits (no labels overlap each other or run off the figure), along with
the pieces specific to this chart: the line skipping the Free Hit week, the
arrowhead, and dots on lone counted weeks.
"""

from __future__ import annotations

import pytest
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from src.chip_analysis import ManagerWeek, build_freehit_use
from src.graphs import render
from src.graphs.charts import chip_common
from src.graphs.charts.freehit import (
    build_freehit_figure, render_freehit_chart, _describe_window,
)
from src.graphs.config import LeagueConfig, ManagerConfig


CONFIG = LeagueConfig(id=12345, managers=[
    ManagerConfig(fpl_name="Adam Fisher", display_name="Adam", colour="#e63946"),
])

# Swings either side of the league average, with a couple of big weeks
PATTERN = [12, -18, 4, -6, 25, -30, 8, 15, -3, 20, -12, 6, 30, -25, 2, 10, -8, 14, 0]


def make_use(gameweek, latest=19, chips=None, missing=(), window=4, number=1,
             fpl_name="Adam Fisher", score=None):
    """A Free Hit use on PATTERN, with the Free Hit week's score optionally set,
    or given relative to the average as e.g. "avg+3"."""
    chips = chips or {}
    gameweeks = [g for g in range(1, latest + 1) if g not in missing]
    weeks = {
        g: ManagerWeek(g, float(PATTERN[(g - 1) % len(PATTERN)]), chips.get(g))
        for g in gameweeks
    }
    weeks[gameweek] = ManagerWeek(gameweek, weeks[gameweek].relative, "freehit")
    league_range = {g: (min(-35.0, weeks[g].relative), max(35.0, weeks[g].relative))
                    for g in gameweeks}
    use = build_freehit_use(fpl_name, number, gameweek, window,
                            weeks, league_range, gameweeks, latest)
    if score is not None:
        if isinstance(score, str):
            score = use.average + float(score.removeprefix("avg"))
        weeks[gameweek] = ManagerWeek(gameweek, float(score), "freehit")
        league_range[gameweek] = (min(-35.0, score), max(35.0, score))
        use = build_freehit_use(fpl_name, number, gameweek, window,
                                weeks, league_range, gameweeks, latest)
    return use


CASES = {
    "typical": dict(gameweek=8),
    "big_gain": dict(gameweek=8, score=60),
    "big_loss": dict(gameweek=8, score=-45),
    "small_gain": dict(gameweek=8, score="avg+2"),
    "small_loss": dict(gameweek=8, score="avg-2"),
    "level": dict(gameweek=8, score="avg+0.3"),
    "early": dict(gameweek=2),
    "latest_week": dict(gameweek=19, latest=19),
    "one_week_after": dict(gameweek=16, latest=17),
    "chips_nearby": dict(gameweek=10, chips={7: "bboost", 9: "wildcard", 12: "3xc"}),
    "lone_weeks": dict(gameweek=10, chips={8: "bboost", 12: "wildcard"}),
    "missing_week": dict(gameweek=10, missing=(8,)),
    "late_season": dict(gameweek=37, latest=38),
    "unknown_manager": dict(gameweek=8, fpl_name="Someone Else"),
    "long_name": dict(gameweek=8, fpl_name="Bartholomew Fitzwilliam-Smythe"),
    "window_of_one": dict(gameweek=8, window=1),
    "window_of_six": dict(gameweek=10, window=6),
}


@pytest.fixture
def figure():
    figures = []

    def build(**case):
        fig = build_freehit_figure(make_use(**case), CONFIG,
                                   "A Rather Long League Name For Testing")
        figures.append(fig)
        return fig

    yield build
    for fig in figures:
        plt.close(fig)


@pytest.mark.parametrize("name", CASES)
def test_text_fits(name, figure):
    assert render.find_text_problems(figure(**CASES[name])) == []


def _arrows(fig):
    return [line for line in fig.axes[0].lines if line.get_marker() in ("^", "v")]


def _score_line_xs(fig, colour="#e63946"):
    """The x extents of each segment of the manager's score line."""
    return [tuple(line.get_xdata()) for line in fig.axes[0].lines
            if line.get_color() == colour and len(line.get_xdata()) == 2]


@pytest.mark.parametrize("gameweek, latest, window, expected", [
    (8, 19, 4, "4 weeks either side"),
    (2, 19, 4, "1 week before, 4 weeks after"),
    (19, 19, 4, "4 weeks before"),
    (16, 17, 4, "4 weeks before, 1 week after"),
])
def test_description_gives_weeks_each_side(gameweek, latest, window, expected):
    use = make_use(gameweek, latest=latest, window=window)
    assert _describe_window(use) == f"Free Hit week vs average, {expected}"


def test_line_skips_free_hit_week(figure):
    fig = figure(gameweek=10)
    segments = _score_line_xs(fig)
    assert segments
    assert all(not (x0 < 10 < x1) and 10 not in (x0, x1) for x0, x1 in segments)
    assert (8, 9) in segments and (11, 12) in segments


def test_arrow_points_at_avatar(figure):
    gain = figure(gameweek=8, score=60)
    loss = figure(gameweek=8, score=-45)
    assert [a.get_marker() for a in _arrows(gain)] == ["^"]
    assert [a.get_marker() for a in _arrows(loss)] == ["v"]


def test_arrow_left_out_when_level(figure):
    assert _arrows(figure(gameweek=8, score="avg+0.5")) == []
    assert _arrows(figure(gameweek=8, score="avg-0.9")) == []


@pytest.mark.parametrize("difference", ["avg+1", "avg+2", "avg-1.5", "avg-3", "avg+4"])
def test_arrow_clear_of_avatar_when_close(difference, figure):
    fig = figure(gameweek=8, score=difference)
    ax = fig.axes[0]
    arrows = _arrows(fig)
    assert len(arrows) == 1
    use = make_use(gameweek=8, score=difference)
    avatar = chip_common.avatar_box(fig, ax, 8, use.relative_score)
    box = arrows[0].get_window_extent(fig.canvas.get_renderer())
    # The tip may tuck against the ring, but the arrow stays outside it
    tuck = 2 * fig.dpi / 72
    if use.uplift > 0:
        assert box.y1 <= avatar.y0 + tuck
    else:
        assert box.y0 >= avatar.y1 - tuck


def test_arrow_sits_on_average_when_there_is_room(figure):
    fig = figure(gameweek=8, score=60)
    ax = fig.axes[0]
    use = make_use(gameweek=8, score=60)
    _, y = ax.transData.transform((8, use.average))
    box = _arrows(fig)[0].get_window_extent(fig.canvas.get_renderer())
    # Below the average, tip touching it (within the outline's width)
    assert abs(box.y1 - y) <= 2 * fig.dpi / 72


def test_difference_label_above_gain_below_loss(figure):
    for score, above in ((60, True), (-45, False)):
        fig = figure(gameweek=8, score=score)
        ax = fig.axes[0]
        label = next(t for t in ax.texts if t.get_text().endswith("vs average")
                     and not t.get_text().startswith("average"))
        renderer = fig.canvas.get_renderer()
        _, avatar_y = ax.transData.transform((8, score))
        box = label.get_window_extent(renderer)
        if above:
            assert box.y0 > avatar_y
        else:
            assert box.y1 < avatar_y


def test_headline_and_labels(figure):
    use = make_use(gameweek=8, score=60)
    fig = figure(gameweek=8, score=60)
    texts = [t.get_text() for t in fig.axes[0].texts]
    assert f"{use.uplift:+.1f} pts vs average" in texts
    assert f"{use.uplift:+.1f} vs average" in texts
    assert f"average {use.average:+.1f}" in texts
    assert any(t.startswith("best of ") for t in texts)


def test_lone_counted_weeks_get_dots(figure):
    # GW11 sits between the Free Hit and a Wildcard: no solid line reaches it
    fig = figure(gameweek=10, chips={12: "wildcard"})
    dots = [c for c in fig.axes[0].collections
            if hasattr(c, "get_offsets") and len(c.get_offsets()) == 1
            and tuple(c.get_offsets()[0]) == (11.0, float(PATTERN[10]))]
    assert dots


def test_renders_png(tmp_path):
    output = tmp_path / "nested" / "freehit.png"
    assert render_freehit_chart(make_use(8), CONFIG, "League", output)
    assert output.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_no_chart_without_weeks_to_compare(tmp_path):
    use = make_use(2, latest=5, chips={1: "wildcard", 3: "bboost", 4: "3xc", 5: "manager"})
    assert use.average is None
    output = tmp_path / "freehit.png"
    assert not render_freehit_chart(use, CONFIG, "League", output)
    assert not output.exists()
