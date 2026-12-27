"""
Free Hit Chart

A deep dive on one manager's use of a Free Hit: did that one week stand out
from their average over the weeks around it? Gameweeks run along the x axis
and the y axis is the manager's weekly score relative to the league average
(the dashed line at zero).

    - The manager's score line through the weeks either side, shaded to the
      league average. It skips the Free Hit week, from the week before to the
      week after, leaving that span to the comparison.
    - Weeks with another chip as hollow points labelled with the chip, with
      the line to them faded and dashed: they're left out of the average. A
      counted week with no solid line to it is marked with a small dot.
    - The manager's average over the counted weeks as a short muted line
      across the Free Hit week.
    - The Free Hit week as the manager's avatar, joined to the average by a
      dotted line in green (gain) or red (loss), with a small arrowhead on
      the average pointing at the avatar, and the difference labelled above
      (gain) or below (loss) the avatar.
    - The league's lowest-to-highest score each week as a faint band behind.

The headline numbers sit top-right, in headroom kept clear of the data. The
frame shared with the other chip charts is in chip_common.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.figure
from matplotlib.transforms import Bbox, offset_copy

from ..config import LeagueConfig
from .. import render
from ...chip_analysis import FreeHitUse, ManagerWeek
from . import chip_common as common
from .chip_common import AVERAGE_COLOUR, AVERAGE_LABEL_COLOUR, signed


# Half-width of the short average line across the Free Hit week, in gameweeks
AVERAGE_HALF_WIDTH = 0.35

AVATAR_RADIUS_PT = render.AVATAR_DIAMETER_PT_LEGEND / 2
# Gap from the avatar's centre to the near edge of the difference label
LABEL_GAP_PT = AVATAR_RADIUS_PT + 4
# Room needed beyond the Free Hit score for the avatar and the label below it
ROOM_PT = LABEL_GAP_PT + 22

# Below this difference the avatar sits on the average and the arrow is left out
ARROW_MIN_DIFFERENCE = 1.0
ARROW_SIZE_PT = 9
# Gap between the arrow's tip and the avatar when the arrow is nudged clear of
# it. Negative tucks the tip against the ring: the arrow's outline, in the
# background colour, keeps them apart.
ARROW_GAP_PT = -1.5


def _describe_window(use: FreeHitUse) -> str:
    """The chart's description, saying how many weeks either side it covers."""
    if use.before_span == use.after_span:
        window = f"{common.weeks_text(use.after_span)} either side"
    elif use.after_span == 0:
        window = f"{common.weeks_text(use.before_span)} before"
    else:
        window = (f"{common.weeks_text(use.before_span)} before, "
                  f"{common.weeks_text(use.after_span)} after")
    return f"Free Hit week vs average, {window}"


def _runs(use: FreeHitUse) -> List[List[ManagerWeek]]:
    """The weeks before and after the Free Hit, each drawn as its own line."""
    before = [w for w in use.weeks if w.gameweek < use.gameweek]
    after = [w for w in use.weeks if w.gameweek > use.gameweek]
    return [run for run in (before, after) if run]


def _draw_runs(ax, runs: List[List[ManagerWeek]], gameweek: int, colour: str, label_gap: float) -> None:
    """
    The score line either side of the Free Hit, with other chip weeks.

    A counted week with no solid segment touching it (alone on its side, or
    next only to other chips) would otherwise show as nothing more than the
    end of a faded line, so it gets a small dot.
    """
    for run in runs:
        if len(run) > 1:
            common.draw_score_line(ax, run, gameweek, colour)
        for i, week in enumerate(run):
            if common.is_other_chip(week, gameweek):
                common.draw_other_chip(ax, week, colour, label_gap)
                continue
            neighbours = run[max(0, i - 1):i] + run[i + 1:i + 2]
            if all(common.is_other_chip(n, gameweek) for n in neighbours):
                ax.scatter([week.gameweek], [week.relative], s=55, color=colour,
                           edgecolor=render.BACKGROUND, lw=1.5, zorder=4)


def _make_room(fig, ax, score: float, up: bool) -> None:
    """
    For a loss, lower the bottom of the plot until the avatar and the label
    below it fit under the Free Hit score. (For a gain the headroom kept for
    the headline is enough, and the label moves aside if it isn't.)
    """
    if up:
        return
    low, high = ax.get_ylim()
    height_pt = ax.get_window_extent().height * 72 / fig.dpi
    need = ROOM_PT * (high - low) / height_pt
    if score - low < need:
        ax.set_ylim(score - need * 1.05, high)


def _draw_arrow(fig, ax, gameweek: int, average: float, up: bool, colour: str,
                avatar: Bbox) -> Bbox:
    """
    A small arrowhead on the average, pointing at the avatar.

    It sits on the far side of the average from the avatar, its tip touching
    the average. When the avatar comes down (or up) over it, it is nudged
    further out until it clears the avatar.

    Returns:
        Bbox: the arrowhead, in display coordinates
    """
    _, y = ax.transData.transform((gameweek, average))
    px_per_pt = fig.dpi / 72
    # The avatar's near edge, from the average towards the avatar, in points
    edge = ((avatar.y0 - y) if up else (y - avatar.y1)) / px_per_pt
    # The arrow's centre, from the average towards the avatar, in points: by
    # default with its tip on the average, otherwise clear of the avatar
    offset = min(-ARROW_SIZE_PT / 2, edge - ARROW_GAP_PT - ARROW_SIZE_PT / 2)
    shifted = offset_copy(ax.transData, fig=fig, y=offset if up else -offset, units="points")
    arrow = ax.plot([gameweek], [average], marker="^" if up else "v",
                    markersize=ARROW_SIZE_PT, color=colour,
                    markeredgecolor=render.BACKGROUND, markeredgewidth=1,
                    transform=shifted, zorder=5)[0]
    fig.canvas.draw()
    return arrow.get_window_extent(fig.canvas.get_renderer())


def build_freehit_figure(
    use: FreeHitUse,
    config: LeagueConfig,
    league_name: str,
) -> Optional[matplotlib.figure.Figure]:
    """
    Draw the chart for one Free Hit use.

    Args:
        use:         The Free Hit use, from chip_analysis.analyse_freehit
        config:      League config for display names, colours, avatars
        league_name: League name for the subtitle

    Returns:
        Figure, or None if there are no weeks to compare the Free Hit with
    """
    score = use.relative_score
    if use.average is None or score is None:
        return None
    gameweek, average = use.gameweek, use.average
    difference = use.uplift
    up = difference >= 0
    result_colour = render.WIN_COLOUR if up else render.LOSS_COLOUR

    style = common.ManagerStyle(config, use.fpl_name)
    fig, ax = common.new_figure(
        title=f"Free Hit {use.number} · {style.display_name}",
        subtitle=f"{league_name}  ·  Gameweek {gameweek}",
        description=_describe_window(use),
    )
    _, _, span = common.set_limits(ax, use.weeks, use.league_range, [average])
    common.draw_league_frame(ax, use.league_range, use.weeks[-1].gameweek)

    runs = _runs(use)
    _draw_runs(ax, runs, gameweek, style.colour, span * 0.06)

    # The average across the Free Hit week, and the dotted line from it to
    # the Free Hit score
    average_line = [(gameweek - AVERAGE_HALF_WIDTH, average),
                    (gameweek + AVERAGE_HALF_WIDTH, average)]
    ax.plot(*zip(*average_line), color=AVERAGE_COLOUR, lw=1.5, zorder=4,
            solid_capstyle="butt")
    ax.plot([gameweek, gameweek], [average, score], color=result_colour, lw=2,
            linestyle=(0, (1, 2.5)), dash_capstyle="round", zorder=4)
    common.place_avatar(ax, style, gameweek, score)

    difference_label = ax.annotate(
        f"{signed(difference)} vs average", xy=(gameweek, score),
        xytext=(0, LABEL_GAP_PT if up else -LABEL_GAP_PT), textcoords="offset points",
        ha="center", va="bottom" if up else "top",
        fontsize=12, fontweight="bold", color=result_colour,
        bbox=dict(boxstyle="round,pad=0.2", facecolor=render.BACKGROUND, edgecolor="none"),
        zorder=7,
    )
    average_label = ax.annotate(
        f"average {signed(average)}", xy=(gameweek, average),
        xytext=(0, 0), textcoords="offset points", ha="left", va="center",
        fontsize=10, color=AVERAGE_LABEL_COLOUR,
        bbox=dict(boxstyle="round,pad=0.2", facecolor=render.BACKGROUND, edgecolor="none"),
        zorder=6,
    )

    common.draw_headline(
        ax, f"{signed(difference)} pts vs average", result_colour,
        f"{use.rank_text}  ·  average {signed(average)}  ·  Free Hit {signed(score)}",
    )
    common.finish_layout()
    _make_room(fig, ax, score, up)

    avatar = common.avatar_box(fig, ax, gameweek, score)
    obstacles = [avatar]
    if abs(difference) >= ARROW_MIN_DIFFERENCE:
        obstacles.append(_draw_arrow(fig, ax, gameweek, average, up, result_colour, avatar))
    obstacles += common.point_boxes(
        fig, ax, [(w.gameweek, w.relative) for run in runs for w in run] + [(gameweek, average)])
    for run in runs:
        obstacles += common.line_boxes(fig, ax, [(w.gameweek, w.relative) for w in run])
    obstacles += common.line_boxes(fig, ax, average_line)

    # The difference label: its own side of the avatar first, then further
    # out, then beside it, and only then the other side
    sign = 1 if up else -1
    beside = AVATAR_RADIUS_PT + 6
    difference_offsets = [
        (0, sign * LABEL_GAP_PT), (0, sign * (LABEL_GAP_PT + 16)),
        (beside, sign * 10), (-beside, sign * 10), (beside, 0), (-beside, 0),
        (0, -sign * LABEL_GAP_PT),
    ]
    # The average label: off either end of the average line, then above or
    # below an end
    px_per_gameweek = (ax.transData.transform((gameweek + 1, 0))[0]
                       - ax.transData.transform((gameweek, 0))[0])
    end = AVERAGE_HALF_WIDTH * px_per_gameweek * 72 / fig.dpi
    average_offsets = [
        (end + 5, 0), (-end - 5, 0),
        (end, 10), (-end, 10), (end, -10), (-end, -10),
        (end, 24), (-end, 24), (end, -24), (-end, -24),
    ]
    common.place_labels(fig, ax, [(difference_label, difference_offsets),
                                  (average_label, average_offsets)], obstacles)
    return fig


def render_freehit_chart(
    use: FreeHitUse,
    config: LeagueConfig,
    league_name: str,
    output_path: Path,
) -> bool:
    """
    Render the chart for one Free Hit use and save it as a PNG.

    Args:
        use:         The Free Hit use, from chip_analysis.analyse_freehit
        config:      League config for display names, colours, avatars
        league_name: League name for the subtitle
        output_path: Destination PNG path

    Returns:
        bool: True if a chart was saved
    """
    fig = build_freehit_figure(use, config, league_name)
    if fig is None:
        return False
    render.save_figure(fig, output_path)
    return True
