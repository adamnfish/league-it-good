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

The headline numbers sit top-right, in headroom kept clear of the data.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.figure
import matplotlib.pyplot as plt

from ..config import LeagueConfig
from .. import render
from ...chip_analysis import CHIP_LABELS, WildcardUse


# The before/after averages are secondary to the score line, so the step is
# drawn in a muted colour. Its labels are lighter, for legible small text:
# about 11.6:1 contrast against the background (WCAG AAA needs 7:1)
AVERAGE_COLOUR = render.TEXT_SECONDARY
AVERAGE_LABEL_COLOUR = render.lighten(render.TEXT_SECONDARY, 0.6)

# Headroom above the data, as a fraction of the data's span, kept free for the
# headline text in the top-right corner
HEADROOM_FRACTION = 0.35
FOOTROOM_FRACTION = 0.08


def _signed(value: float) -> str:
    return f"{value:+.1f}"


def _weeks(n: int) -> str:
    return f"{n} week{'s' if n != 1 else ''}"


def _describe_window(use: WildcardUse) -> str:
    """The chart's description, saying how many weeks either side it covers."""
    if use.before_span == use.after_span:
        window = f"{_weeks(use.after_span)} either side"
    else:
        window = f"{_weeks(use.before_span)} before, {_weeks(use.after_span)} after"
    return f"Weekly score vs league average, {window}"


# Offsets (in points) from an average line to try for its label, in order of
# preference; the first is flipped to the side away from the score line
LABEL_OFFSETS = (7, -7, -26, 26)


def _average_label(ax, x: float, average: float, ha: str):
    """Create the label for one end of an average line (placed later)."""
    return ax.annotate(
        f"average {_signed(average)}",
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
        list: (label, preferred direction) pairs, where the direction is +1
              (above the line) or -1 (below), whichever is away from the
              manager's score at that end
    """
    scores = {w.gameweek: w.relative for w in use.weeks}
    labels = []
    if use.before_average is not None:
        start = min(use.before_weeks)
        direction = 1 if scores[start] <= use.before_average else -1
        labels.append((_average_label(ax, start - 0.3, use.before_average, "left"), direction))
    if use.after_average is not None:
        end = max(use.after_weeks)
        direction = 1 if scores[end] <= use.after_average else -1
        labels.append((_average_label(ax, end + 0.3, use.after_average, "right"), direction))
    return labels


def _avatar_box(fig, ax, x: float, y: float):
    """The avatar's bounding box in display coordinates."""
    from matplotlib.transforms import Bbox
    cx, cy = ax.transData.transform((x, y))
    radius = render.AVATAR_DIAMETER_PT_LEGEND / 2 * fig.dpi / 72
    return Bbox.from_extents(cx - radius, cy - radius, cx + radius, cy + radius)


def _place_labels(fig, ax, labels: list, avatar_box) -> None:
    """
    Move each average label to the first offset where it is clear of the
    avatar, other text and the edges of the plot.
    """
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    own = [label for label, _ in labels]
    obstacles = [avatar_box] + [
        t.get_window_extent(renderer) for t in ax.texts
        if t not in own and t.get_visible() and t.get_text().strip()
    ]
    axes_box = ax.get_window_extent(renderer)

    for label, direction in labels:
        offsets = [o * direction if i < 2 else o for i, o in enumerate(LABEL_OFFSETS)]
        for offset in offsets:
            label.xyann = (0, offset)
            label.set_va("bottom" if offset > 0 else "top")
            box = label.get_window_extent(renderer)
            inside = (box.x0 >= axes_box.x0 and box.x1 <= axes_box.x1
                      and box.y0 >= axes_box.y0 and box.y1 <= axes_box.y1)
            if inside and not any(box.overlaps(o) for o in obstacles):
                break
        else:
            # Nowhere clear: fall back to the preferred side
            label.xyann = (0, offsets[0])
            label.set_va("bottom" if offsets[0] > 0 else "top")
        obstacles.append(label.get_window_extent(renderer))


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

    manager_cfg = config.get_manager(use.fpl_name)
    colour = manager_cfg.colour if manager_cfg else "#888888"
    display_name = manager_cfg.display_name if manager_cfg else use.fpl_name
    avatar = render.load_avatar(
        manager_cfg.avatar_path if manager_cfg else None,
        display_name,
        colour,
        size=render.AVATAR_PHOTO_PX_LEGEND,
    )

    fig, ax = plt.subplots(figsize=(render.FIGURE_WIDTH, 9))
    render.apply_line_style(
        fig, ax,
        title=f"Wildcard {use.number} · {display_name}",
        ylabel="Points vs league average",
        subtitle=f"{league_name}  ·  Gameweek {use.gameweek}",
        description=_describe_window(use),
    )

    xs = [w.gameweek for w in use.weeks]
    ys = [w.relative for w in use.weeks]
    first, last = xs[0], xs[-1]
    wildcard_y = use.relative_score

    # Y limits from everything drawn, with headroom for the headline
    band_gws = sorted(use.league_range)
    lows = [use.league_range[g][0] for g in band_gws]
    highs = [use.league_range[g][1] for g in band_gws]
    averages = [a for a in (use.before_average, use.after_average) if a is not None]
    y_min = min(ys + lows + averages + [0])
    y_max = max(ys + highs + averages + [0])
    span = (y_max - y_min) or 1
    ax.set_ylim(y_min - span * FOOTROOM_FRACTION, y_max + span * HEADROOM_FRACTION)
    tick_length = span * 0.04

    ax.set_xticks(list(range(first, last + 1)))
    ax.set_xlim(first - 0.5, last + 1.4)

    # League range, average line and the before/after divider, all behind
    if band_gws:
        ax.fill_between(band_gws, lows, highs, color=render.TEXT_SECONDARY,
                        alpha=0.08, lw=0, zorder=0)
    ax.axhline(0, color=render.TEXT_SECONDARY, lw=1.2, ls="--", zorder=1)
    ax.text(last + 0.6, 0, "league\naverage", va="center", ha="left",
            color=render.TEXT_SECONDARY, fontsize=9)
    # Stops at the top of the data, so it stays out of the headline's headroom
    ax.vlines(use.gameweek, y_min - span * FOOTROOM_FRACTION, y_max,
              color=render.TEXT_SECONDARY, lw=1, alpha=0.35, zorder=0)

    # Manager's score line, shaded to the league average. Weeks with another
    # chip aren't in the averages, so the line into and out of them is faded
    # and dashed, with no shading, to keep them from reading as part of the trend.
    other_chip = [w.chip is not None and w.gameweek != use.gameweek for w in use.weeks]
    plain = [not c for c in other_chip]
    ax.fill_between(xs, ys, 0, where=plain, color=colour, alpha=0.15, lw=0, zorder=1)
    for i in range(len(xs) - 1):
        faded = other_chip[i] or other_chip[i + 1]
        ax.plot(xs[i:i + 2], ys[i:i + 2], color=colour, lw=3, zorder=3,
                alpha=0.4 if faded else 1.0,
                linestyle=(0, (3, 3)) if faded else "-",
                solid_capstyle="round")

    # Ticks: down before the Wildcard, up after; hollow points for other chips
    for week in use.weeks:
        if week.gameweek == use.gameweek:
            continue
        if week.chip:
            ax.scatter([week.gameweek], [week.relative], s=60, facecolor=render.BACKGROUND,
                       edgecolor=colour, lw=2, zorder=4)
            ax.text(week.gameweek, week.relative + tick_length * 1.5,
                    CHIP_LABELS.get(week.chip, week.chip.upper()),
                    ha="center", va="bottom", color=render.TEXT_SECONDARY,
                    fontsize=9, fontweight="bold", zorder=5)
            continue
        direction = -1 if week.gameweek < use.gameweek else 1
        ax.vlines(week.gameweek, week.relative, week.relative + direction * tick_length,
                  color=colour, lw=2.5, zorder=4)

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

    # The Wildcard week
    render.place_avatar_ringed(
        ax, x=use.gameweek, y=wildcard_y, avatar_rgba=avatar, ring_colour=colour,
        diameter_pt=render.AVATAR_DIAMETER_PT_LEGEND,
        ring_width_pt=render.AVATAR_RING_WIDTH_PT_LEGEND,
    )

    # Headline, top-right inside the headroom
    change = use.change
    if change is None:
        headline, headline_colour = "too soon to tell", render.TEXT_SECONDARY
    else:
        headline = f"{_signed(change)} pts/wk"
        headline_colour = render.WIN_COLOUR if change >= 0 else render.LOSS_COLOUR
    ax.text(0.99, 0.97, headline, transform=ax.transAxes, ha="right", va="top",
            fontsize=20 if change is not None else 14, fontweight="bold",
            color=headline_colour)

    detail = "  ·  ".join(
        f"{side} {_signed(avg)}"
        for side, avg in (("before", use.before_average), ("after", use.after_average))
        if avg is not None
    )
    if detail:
        ax.text(0.99, 0.885, detail, transform=ax.transAxes, ha="right", va="top",
                fontsize=10, color=AVERAGE_LABEL_COLOUR)

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    _place_labels(fig, ax, average_labels, _avatar_box(fig, ax, use.gameweek, wildcard_y))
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
