"""
Chip Chart Common Pieces

The frame shared by the chip deep-dive charts (Wildcard, Free Hit): one
manager's weekly score relative to the league average across the gameweeks
around a chip, with

    - the league's lowest-to-highest score each week as a faint band behind
    - the league average as a dashed line at zero, labelled at the right
    - the manager's score line, shaded to the league average, faded and
      dashed into and out of weeks with another chip (hollow points
      labelled with the chip), as those are left out of the comparison
    - the chip week as the manager's avatar
    - headline numbers top-right, in headroom kept clear of the data

and collision-aware placement for labels on the plot.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

import matplotlib.figure
import matplotlib.pyplot as plt
from matplotlib.transforms import Bbox

from ..config import LeagueConfig
from .. import render
from ...chip_analysis import CHIP_LABELS, ManagerWeek


# Supporting lines (averages, baselines) are secondary to the score line, so
# they are drawn in a muted colour. Their labels are lighter, for legible small
# text: about 11.6:1 contrast against the background (WCAG AAA needs 7:1)
AVERAGE_COLOUR = render.TEXT_SECONDARY
AVERAGE_LABEL_COLOUR = render.lighten(render.TEXT_SECONDARY, 0.6)

# Headroom above the data, as a fraction of the data's span, kept free for the
# headline text in the top-right corner
HEADROOM_FRACTION = 0.35
FOOTROOM_FRACTION = 0.08

# Room on the right of the last gameweek for the "league average" label
RIGHT_MARGIN = 1.4


def signed(value: float) -> str:
    return f"{value:+.1f}"


def weeks_text(n: int) -> str:
    return f"{n} week{'s' if n != 1 else ''}"


class ManagerStyle:
    """How a manager is drawn: display name, colour and avatar."""

    def __init__(self, config: LeagueConfig, fpl_name: str):
        manager_cfg = config.get_manager(fpl_name)
        self.colour = manager_cfg.colour if manager_cfg else "#888888"
        self.display_name = manager_cfg.display_name if manager_cfg else fpl_name
        self.avatar = render.load_avatar(
            manager_cfg.avatar_path if manager_cfg else None,
            self.display_name,
            self.colour,
            size=render.AVATAR_PHOTO_PX_LEGEND,
        )


def new_figure(title: str, subtitle: str, description: str):
    """A figure and axes styled for a chip chart."""
    fig, ax = plt.subplots(figsize=(render.FIGURE_WIDTH, 9))
    render.apply_line_style(
        fig, ax,
        title=title,
        ylabel="Points vs league average",
        subtitle=subtitle,
        description=description,
    )
    return fig, ax


def set_limits(
    ax,
    weeks: List[ManagerWeek],
    league_range: Dict[int, Tuple[float, float]],
    extra: Sequence[float] = (),
) -> Tuple[float, float, float]:
    """
    Set the axes' limits to fit the weeks, the league range and any extra
    values (e.g. averages), with headroom above for the headline.

    Returns:
        tuple: (lowest, highest, span) of the data in points
    """
    xs = [w.gameweek for w in weeks]
    ys = [w.relative for w in weeks]
    lows = [low for low, _ in league_range.values()]
    highs = [high for _, high in league_range.values()]
    y_min = min(ys + lows + list(extra) + [0])
    y_max = max(ys + highs + list(extra) + [0])
    span = (y_max - y_min) or 1
    ax.set_ylim(y_min - span * FOOTROOM_FRACTION, y_max + span * HEADROOM_FRACTION)
    ax.set_xticks(list(range(xs[0], xs[-1] + 1)))
    ax.set_xlim(xs[0] - 0.5, xs[-1] + RIGHT_MARGIN)
    return y_min, y_max, span


def draw_league_frame(ax, league_range: Dict[int, Tuple[float, float]], last: int) -> None:
    """The league range band and the labelled league average line, behind."""
    band_gws = sorted(league_range)
    if band_gws:
        ax.fill_between(band_gws,
                        [league_range[g][0] for g in band_gws],
                        [league_range[g][1] for g in band_gws],
                        color=render.TEXT_SECONDARY, alpha=0.08, lw=0, zorder=0)
    ax.axhline(0, color=render.TEXT_SECONDARY, lw=1.2, ls="--", zorder=1)
    ax.text(last + 0.6, 0, "league\naverage", va="center", ha="left",
            color=render.TEXT_SECONDARY, fontsize=9)


def is_other_chip(week: ManagerWeek, chip_gameweek: int) -> bool:
    """Whether the week had a chip other than the one being analysed."""
    return week.chip is not None and week.gameweek != chip_gameweek


def draw_score_line(ax, weeks: List[ManagerWeek], chip_gameweek: int, colour: str) -> None:
    """
    The manager's score line, shaded to the league average.

    Weeks with another chip aren't in the comparison, so the line into and out
    of them is faded and dashed, with no shading, to keep them from reading as
    part of the trend.
    """
    xs = [w.gameweek for w in weeks]
    ys = [w.relative for w in weeks]
    other_chip = [is_other_chip(w, chip_gameweek) for w in weeks]
    ax.fill_between(xs, ys, 0, where=[not c for c in other_chip],
                    color=colour, alpha=0.15, lw=0, zorder=1)
    for i in range(len(xs) - 1):
        faded = other_chip[i] or other_chip[i + 1]
        ax.plot(xs[i:i + 2], ys[i:i + 2], color=colour, lw=3, zorder=3,
                alpha=0.4 if faded else 1.0,
                linestyle=(0, (3, 3)) if faded else "-",
                solid_capstyle="round")


def draw_other_chip(ax, week: ManagerWeek, colour: str, label_gap: float) -> None:
    """A week with another chip: a hollow point labelled with the chip."""
    ax.scatter([week.gameweek], [week.relative], s=60, facecolor=render.BACKGROUND,
               edgecolor=colour, lw=2, zorder=4)
    ax.text(week.gameweek, week.relative + label_gap,
            CHIP_LABELS.get(week.chip, week.chip.upper()),
            ha="center", va="bottom", color=render.TEXT_SECONDARY,
            fontsize=9, fontweight="bold", zorder=5)


def place_avatar(ax, style: ManagerStyle, x: float, y: float) -> None:
    """The manager's ringed avatar, marking the chip week."""
    render.place_avatar_ringed(
        ax, x=x, y=y, avatar_rgba=style.avatar, ring_colour=style.colour,
        diameter_pt=render.AVATAR_DIAMETER_PT_LEGEND,
        ring_width_pt=render.AVATAR_RING_WIDTH_PT_LEGEND,
    )


def avatar_box(fig, ax, x: float, y: float) -> Bbox:
    """The avatar's bounding box in display coordinates."""
    cx, cy = ax.transData.transform((x, y))
    radius = render.AVATAR_DIAMETER_PT_LEGEND / 2 * fig.dpi / 72
    return Bbox.from_extents(cx - radius, cy - radius, cx + radius, cy + radius)


def draw_headline(ax, headline: str, colour: str, detail: str = "", big: bool = True) -> None:
    """The headline numbers top-right, with a muted line of detail below."""
    ax.text(0.99, 0.97, headline, transform=ax.transAxes, ha="right", va="top",
            fontsize=20 if big else 14, fontweight="bold", color=colour)
    if detail:
        ax.text(0.99, 0.885, detail, transform=ax.transAxes, ha="right", va="top",
                fontsize=10, color=AVERAGE_LABEL_COLOUR)


def finish_layout() -> None:
    """Lay the figure out, leaving room above the axes for the titles."""
    plt.tight_layout(rect=[0, 0, 1, 0.93])


def place_labels(
    fig: matplotlib.figure.Figure,
    ax,
    labels: List[Tuple[object, Sequence[float]]],
    obstacle: Optional[Bbox] = None,
) -> None:
    """
    Move each label to the first of its offsets where it is clear of the
    obstacle (e.g. the avatar), other text and the edges of the plot.

    Each label is an annotation positioned by an offset in points from the
    point it labels; positive offsets put it above, negative below. Labels are
    placed in order, and each placed label becomes an obstacle for the rest.

    Args:
        fig:      The figure, laid out
        ax:       The axes holding the labels
        labels:   (annotation, vertical offsets in points to try, in order)
        obstacle: Something else to keep clear of, in display coordinates
    """
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    own = [label for label, _ in labels]
    obstacles = ([obstacle] if obstacle is not None else []) + [
        t.get_window_extent(renderer) for t in ax.texts
        if t not in own and t.get_visible() and t.get_text().strip()
    ]
    axes_box = ax.get_window_extent(renderer)

    def move(label, offset):
        label.xyann = (0, offset)
        label.set_va("bottom" if offset > 0 else "top")

    for label, offsets in labels:
        for offset in offsets:
            move(label, offset)
            box = label.get_window_extent(renderer)
            inside = (box.x0 >= axes_box.x0 and box.x1 <= axes_box.x1
                      and box.y0 >= axes_box.y0 and box.y1 <= axes_box.y1)
            if inside and not any(box.overlaps(o) for o in obstacles):
                break
        else:
            # Nowhere clear: fall back to the preferred offset
            move(label, offsets[0])
        obstacles.append(label.get_window_extent(renderer))
