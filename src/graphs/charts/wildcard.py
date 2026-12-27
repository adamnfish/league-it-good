"""
Wildcard Chart

A deep dive on one manager's use of a Wildcard, covering the weeks either side
of it. Gameweeks run along the x axis and the y axis is the manager's weekly
score relative to the league average (the dashed line at zero).

    - The manager's score line, shaded to the league average
    - Weeks with another chip as hollow points labelled with the chip, with
      the line to them faded and dashed: they're left out of the averages
    - Ticks down for the weeks before the Wildcard, up for the weeks after
    - The Wildcard week as the manager's avatar, with a faint vertical line
      dividing before from after
    - A step between the before and after averages
    - The league's lowest-to-highest score each week as a faint band behind

The headline numbers sit top-right, in headroom kept clear of the data. The
frame shared with the other chip charts is in chip_common.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.figure

from ..config import LeagueConfig
from .. import render
from ...chip_analysis import WildcardUse
from . import chip_common as common
from .chip_common import AVERAGE_COLOUR, AVERAGE_LABEL_COLOUR, signed


def _describe_window(use: WildcardUse) -> str:
    """The chart's description, saying how many weeks either side it covers."""
    if use.before_span == use.after_span:
        window = f"{common.weeks_text(use.after_span)} either side"
    else:
        window = (f"{common.weeks_text(use.before_span)} before, "
                  f"{common.weeks_text(use.after_span)} after")
    return f"Weekly score vs league average, {window}"


# Offsets (in points) from an average line to try for its label, in order of
# preference; the first two are flipped to put the label first on the side
# away from the score line
LABEL_OFFSETS = (7, -7, -26, 26)


def _label_offsets(direction: int) -> List[Tuple[float, float]]:
    """(dx, dy) offsets to try for an average label, preferring +1 above or
    -1 below."""
    return [(0, o * direction if i < 2 else o) for i, o in enumerate(LABEL_OFFSETS)]


def _average_label(ax, x: float, average: float, ha: str):
    """Create the label for one end of an average line (placed later)."""
    return ax.annotate(
        f"average {signed(average)}",
        xy=(x, average),
        xytext=(0, LABEL_OFFSETS[0]),
        textcoords="offset points",
        ha=ha,
        va="bottom",
        fontsize=10,
        color=AVERAGE_LABEL_COLOUR,
        bbox=dict(boxstyle="round,pad=0.2", facecolor=render.BACKGROUND,
                  edgecolor="none"),
        zorder=6,
    )


def _label_averages(ax, use: WildcardUse) -> list:
    """
    Label the before and after average lines at their outer ends.

    Returns:
        list: (label, offsets to try) pairs, for chip_common.place_labels,
              preferring the side away from the manager's score at that end
    """
    scores = {w.gameweek: w.relative for w in use.weeks}
    labels = []
    if use.before_average is not None:
        start = min(use.before_weeks)
        direction = 1 if scores[start] <= use.before_average else -1
        labels.append((_average_label(ax, start - 0.3, use.before_average, "left"),
                       _label_offsets(direction)))
    if use.after_average is not None:
        end = max(use.after_weeks)
        direction = 1 if scores[end] <= use.after_average else -1
        labels.append((_average_label(ax, end + 0.3, use.after_average, "right"),
                       _label_offsets(direction)))
    return labels


def build_wildcard_figure(
    use: WildcardUse,
    config: LeagueConfig,
    league_name: str,
) -> Optional[matplotlib.figure.Figure]:
    """
    Draw the chart for one Wildcard use.

    Args:
        use:         The Wildcard use, from chip_analysis.analyse_wildcard
        config:      League config for display names, colours, avatars
        league_name: League name for the subtitle

    Returns:
        Figure, or None if there are no weeks either side to plot
    """
    if use.after_span == 0 or not use.weeks or use.relative_score is None:
        return None

    style = common.ManagerStyle(config, use.fpl_name)
    fig, ax = common.new_figure(
        title=f"Wildcard {use.number} · {style.display_name}",
        subtitle=f"{league_name}  ·  Gameweek {use.gameweek}",
        description=_describe_window(use),
    )

    last = use.weeks[-1].gameweek
    wildcard_y = use.relative_score
    averages = [a for a in (use.before_average, use.after_average) if a is not None]
    y_min, y_max, span = common.set_limits(ax, use.weeks, use.league_range, averages)
    tick_length = span * 0.04

    common.draw_league_frame(ax, use.league_range, last)
    # The before/after divider stops at the top of the data, so it stays out
    # of the headline's headroom
    ax.vlines(use.gameweek, y_min - span * common.FOOTROOM_FRACTION, y_max,
              color=render.TEXT_SECONDARY, lw=1, alpha=0.35, zorder=0)

    common.draw_score_line(ax, use.weeks, use.gameweek, style.colour)

    # Ticks: down before the Wildcard, up after; hollow points for other chips
    for week in use.weeks:
        if week.gameweek == use.gameweek:
            continue
        if week.chip:
            common.draw_other_chip(ax, week, style.colour, tick_length * 1.5)
            continue
        direction = -1 if week.gameweek < use.gameweek else 1
        ax.vlines(week.gameweek, week.relative, week.relative + direction * tick_length,
                  color=style.colour, lw=2.5, zorder=4)

    # Step between the before and after averages
    step_x: List[float] = []
    step_y: List[float] = []
    if use.before_average is not None:
        step_x += [min(use.before_weeks) - 0.3, use.gameweek]
        step_y += [use.before_average, use.before_average]
    if use.after_average is not None:
        step_x += [use.gameweek, max(use.after_weeks) + 0.3]
        step_y += [use.after_average, use.after_average]
    if step_x:
        ax.plot(step_x, step_y, color=AVERAGE_COLOUR, lw=1.5, zorder=2,
                solid_joinstyle="miter")
    average_labels = _label_averages(ax, use)

    common.place_avatar(ax, style, use.gameweek, wildcard_y)

    change = use.change
    detail = "  ·  ".join(
        f"{side} {signed(avg)}"
        for side, avg in (("before", use.before_average), ("after", use.after_average))
        if avg is not None
    )
    if change is None:
        common.draw_headline(ax, "too soon to tell", render.TEXT_SECONDARY, detail, big=False)
    else:
        common.draw_headline(ax, f"{signed(change)} pts/wk",
                             render.WIN_COLOUR if change >= 0 else render.LOSS_COLOUR,
                             detail)

    common.finish_layout()
    common.place_labels(fig, ax, average_labels,
                        [common.avatar_box(fig, ax, use.gameweek, wildcard_y)])
    return fig


def render_wildcard_chart(
    use: WildcardUse,
    config: LeagueConfig,
    league_name: str,
    output_path: Path,
) -> bool:
    """
    Render the chart for one Wildcard use and save it as a PNG.

    Args:
        use:         The Wildcard use, from chip_analysis.analyse_wildcard
        config:      League config for display names, colours, avatars
        league_name: League name for the subtitle
        output_path: Destination PNG path

    Returns:
        bool: True if a chart was saved
    """
    fig = build_wildcard_figure(use, config, league_name)
    if fig is None:
        return False
    render.save_figure(fig, output_path)
    return True
