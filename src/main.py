"""
Main Module - Application Entry Point

Orchestrates the application workflow:
- CLI argument parsing using Click
- Coordinates between storage, fpl, analysis, and display modules
- Application-level error handling
- Progress logging

This is the glue that ties all the modules together.
"""

import os
from pathlib import Path

import click
import requests
from . import storage, fpl, collect, display, season, stats, sync, league_files, writeup, writer, records


class GroupedCommands(click.Group):
    """Custom Click Group that organizes commands into sections."""

    def invoke(self, ctx):
        """Show season errors from any command as a plain error message."""
        try:
            return super().invoke(ctx)
        except season.SeasonError as e:
            raise click.ClickException(str(e))

    def format_commands(self, ctx, formatter):
        """Format commands into grouped sections."""
        # Define command groups
        command_groups = {
            'FPL Commands': ['leagues', 'season', 'gen', 'fetch'],
            'Stats & Graphs': ['stats', 'graphs', 'graphs-config', 'chip-analysis'],
            'Write-ups': ['write', 'config'],
            'Backup Commands': ['backups', 'export', 'import', 'describe', 'sync']
        }

        # Get all commands
        commands = []
        for subcommand in self.list_commands(ctx):
            cmd = self.get_command(ctx, subcommand)
            if cmd is None:
                continue
            if cmd.hidden:
                continue
            commands.append((subcommand, cmd))

        # If no commands, nothing to format
        if not commands:
            return

        # Format each group
        for group_name, group_commands in command_groups.items():
            # Filter commands for this group
            group_items = [(name, cmd) for name, cmd in commands if name in group_commands]
            if not group_items:
                continue

            with formatter.section(group_name):
                formatter.write_dl([(name, cmd.get_short_help_str(limit=formatter.width))
                                   for name, cmd in group_items])


@click.group(cls=GroupedCommands, invoke_without_command=True, context_settings={'help_option_names': ['-h', '--help']})
@click.pass_context
def cli(ctx):
    """
    League it Good - Fantasy Premier League gameweek summary generator.

    \b
    Generate gameweek 11 summary for league ID 123456:
        lig gen -l 123456 -g 11
    """
    # If no subcommand is provided, show help
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


def generate_summary(league_id: int, gameweek: int) -> str:
    """
    Generate a comprehensive gameweek summary.

    Args:
        league_id: FPL league ID
        gameweek: Gameweek number

    Returns:
        str: Formatted gameweek summary
    """
    try:
        results = collect.collect_gameweek(league_id, gameweek)
    except collect.CollectError as e:
        return f"❌ {e}"

    return display.format_gameweek_summary(**results)


@cli.command()
@click.option('--league-id', '-l', type=int, required=True, help='FPL league ID')
@click.option('--gameweek', '-g', type=int, required=True, help='Gameweek number')
def gen(league_id, gameweek):
    """Generate FPL gameweek summary for a specific league and gameweek."""
    print("🚀 Generating FPL Gameweek Summary...")
    summary = generate_summary(league_id, gameweek)
    print("\n" + "="*50)
    print(summary)

    # Save to file
    output_file = storage.save_summary(summary, league_id, gameweek)
    print(f"\n💾 Summary saved to '{output_file}'")


@cli.command('write')
@click.option('--league-id', '-l', type=int, required=True, help='FPL league ID')
@click.option('--gameweek', '-g', type=int, required=True, help='Gameweek number')
@click.option('--note', '-n', 'notes', multiple=True,
              help='Something about this week to include. Can be given more than once.')
@click.option('--dry-run', is_flag=True, help="Save what Claude would be given, without calling it")
@click.option('--model', default='opus', show_default=True, help='Claude model to write with')
@click.option('--regenerate', is_flag=True, help="Make the notes again, replacing this gameweek's")
@click.option('--refetch', is_flag=True, help='Download the gameweek from FPL again instead of using the cache')
def write_cmd(league_id, gameweek, notes, dry_run, model, regenerate, refetch):
    """Make notes for writing the gameweek's message to the league.

    The notes are saved as the gameweek's record, which next week's notes
    can follow up. Once saved, they are shown again until you pass
    --regenerate.
    """
    record = records.record_path(league_id, gameweek)
    if record.exists() and not (regenerate or dry_run):
        click.echo(records.load_record(league_id, gameweek))
        click.echo(f"📁 These are the saved notes from '{record}', so nothing new was made.")
        if notes or refetch:
            click.echo("   --note and --refetch only take effect when the notes are made again.")
        click.echo(f"   To make them again: lig write -l {league_id} -g {gameweek} --regenerate")
        return

    if refetch:
        try:
            if not fpl.refetch(gameweek):
                click.echo(f"⚠️  GW{gameweek} isn't the current gameweek, so its cached league standings "
                           "and player data are kept: FPL only serves today's")
        except requests.exceptions.RequestException as e:
            raise click.ClickException(f"Could not reach FPL: {e}")

    try:
        text = writeup.build(league_id, gameweek, notes)
    except collect.CollectError as e:
        raise click.ClickException(str(e))

    output = Path(storage.get_data_dir()) / "summaries" / f"league_{league_id}_gw{gameweek}_briefing.txt"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    click.echo(f"\n💾 Briefing saved to '{output}'")
    if dry_run:
        return

    click.echo("✍️  Asking Claude for notes...")
    try:
        message = writer.write_notes(text, model)
    except writer.WriterError as e:
        raise click.ClickException(str(e))

    deadline = writeup.next_deadline()
    if deadline:
        message = f"{message}\n\n{deadline}"
    records.save_record(message, league_id, gameweek)
    click.echo("\n" + "=" * 50)
    click.echo(message)
    click.echo(f"\n💾 Notes saved to '{record}'")


@cli.command('stats')
@click.option('--league-id', '-l', type=int, required=True, help='FPL league ID')
@click.option('--gameweek-range', '-r', type=str, help='Gameweek range: "all", "1-10", or "1,3,5" (defaults to "all")')
def stats_cmd(league_id, gameweek_range):
    """Analyze season-long aggregate statistics for a league.

    Calculates statistics across cached gameweeks:
    - Most gameweeks won
    - Best position scores (defence/midfield/attack)
    - Highest points on bench
    - Best chip returns
    - Most transfer points spent

    Examples:
      lig stats -l 123456              # All cached gameweeks
      lig stats -l 123456 -r all       # Explicit all gameweeks
      lig stats -l 123456 -r "1-10"    # Gameweeks 1-10
      lig stats -l 123456 -r "1,3,5"   # Specific gameweeks
    """
    try:
        print("📊 Analyzing season statistics...")

        # Get available gameweeks
        available_gameweeks = stats.get_available_gameweeks(league_id)
        if not available_gameweeks:
            print(f"❌ Error: No cached data found for league {league_id}")
            print(f"Run 'lig fetch -l {league_id} -g <gameweek>' to fetch data first")
            return

        # Parse gameweek range
        try:
            gameweeks = stats.parse_gameweek_range(gameweek_range, available_gameweeks)
        except ValueError as e:
            print(f"❌ Error: {e}")
            return

        print(f"Found {len(available_gameweeks)} cached gameweek(s) for league {league_id}")
        print(f"Analyzing {len(gameweeks)} gameweek(s)...\n")

        # Calculate statistics
        statistics = stats.calculate_season_statistics(league_id, gameweeks)

        # Format and display
        summary = stats.format_stats_summary(statistics)
        print(summary)

        # Save to file
        output_dir = storage.get_data_dir()
        summaries_dir = os.path.join(output_dir, "summaries")
        os.makedirs(summaries_dir, exist_ok=True)

        output_file = os.path.join(summaries_dir, f"league_{league_id}_season_stats.txt")
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(summary)

        print(f"💾 Stats saved to '{output_file}'")

    except Exception as e:
        print(f"❌ Error generating stats: {e}")
        import traceback
        traceback.print_exc()


def _list_charts() -> None:
    """Print one line per chart: name and short description."""
    from .graphs import CHART_DESCRIPTIONS
    width = max(len(name) for name in CHART_DESCRIPTIONS)
    for name, desc in CHART_DESCRIPTIONS.items():
        click.echo(f"  {name.ljust(width)}  {desc}")


@cli.command('graphs')
@click.option('--league-id', '-l', type=int, required=False,
              help='FPL league ID (required unless --list is given).')
@click.option('--gameweeks', '-g', default='all', show_default=True,
              help='Gameweeks to include. "all", a range like "1-20", or a list "1,3,5".')
@click.option('--config-dir', '-c', default=None,
              type=click.Path(file_okay=False),
              help='Config directory (default: ~/.fpl-tools/config/).')
@click.option('--output-dir', '-o', default=None,
              type=click.Path(file_okay=False),
              help='Output directory (default: ~/.fpl-tools/graphs/<league-id>/).')
@click.option('--chart', 'chart_name', default=None,
              help='Render only this chart instead of all. See --list for names.')
@click.option('--season', default=None,
              help='Season label for the legend chart (e.g. "2025/26"). Derived if omitted.')
@click.option('--list', 'list_charts', is_flag=True,
              help='List available chart names and exit.')
@click.pass_context
def graphs_cmd(ctx, league_id, gameweeks, config_dir, output_dir,
               chart_name, season, list_charts):
    """Render PNG charts for a league.

    \b
    Examples:
      lig graphs --list                         # show available chart names
      lig graphs -l 123456                      # render every chart
      lig graphs -l 123456 --chart legend       # render just one chart
      lig graphs -l 123456 -g 1-20              # restrict to a gameweek range
    """
    if list_charts:
        _list_charts()
        ctx.exit(0)

    if league_id is None:
        raise click.UsageError("Missing option '-l' / '--league-id' (required unless --list is given).")

    from .graphs import CHART_NAMES, build_chart_dispatch
    from .graphs.config import load_league_config, ConfigError

    if chart_name is not None and chart_name not in CHART_NAMES:
        raise click.ClickException(
            f"Unknown chart '{chart_name}'. Valid options: {', '.join(CHART_NAMES)}"
        )

    config_path = Path(config_dir) if config_dir else Path(storage.get_config_dir())
    output_path = Path(output_dir) if output_dir else Path(storage.get_data_dir()) / "graphs" / str(league_id)

    try:
        league_config = load_league_config(config_path, league_id)
    except ConfigError as e:
        raise click.ClickException(str(e))

    available = stats.get_available_gameweeks(league_id)
    if not available:
        raise click.ClickException(
            f"No cached data found for league {league_id}. "
            f"Run 'lig fetch -l {league_id} -g <n>' first."
        )

    try:
        gw_list = stats.parse_gameweek_range(gameweeks, available)
    except ValueError as e:
        raise click.ClickException(str(e))

    # Display name precedence: config override → API name → "League <id>"
    first_gw_data = stats.load_gameweek_data(league_id, gw_list[0])
    api_name = (
        first_gw_data.get("league_data", {}).get("league", {}).get("name")
        if first_gw_data else None
    )
    league_name = league_config.name or api_name or f"League {league_id}"

    output_path.mkdir(parents=True, exist_ok=True)

    click.echo(f"Rendering graphs for {league_name}")
    click.echo(f"  Gameweeks: {gw_list[0]}–{gw_list[-1]} ({len(gw_list)} weeks)")
    click.echo(f"  Output:    {output_path}")
    click.echo()

    dispatch = build_chart_dispatch(
        league_id=league_id,
        gameweeks=gw_list,
        config=league_config,
        output_dir=output_path,
        league_name=league_name,
        season=season,
    )

    if chart_name:
        click.echo(f"  Rendering {chart_name}.png...")
        dispatch[chart_name]()
    else:
        for name, render_fn in dispatch.items():
            click.echo(f"  Rendering {name}.png...")
            render_fn()

    click.echo(f"\n  Done! Output: {output_path}")


@cli.group('chip-analysis')
def chip_analysis_group():
    """Deep-dive charts on how each chip use went."""


def _slug(text: str) -> str:
    """Lower-case, hyphenated form of a name, for file names."""
    return "-".join("".join(c if c.isalnum() else " " for c in text.lower()).split())


def _weeks_text(n: int) -> str:
    return f"{n} week{'s' if n != 1 else ''}"


def _chip_analysis_paths(league_id, config_dir, output_dir):
    """The league config and output directory for a chip-analysis command."""
    from .graphs.config import load_league_config, ConfigError

    config_path = Path(config_dir) if config_dir else Path(storage.get_config_dir())
    output_path = (Path(output_dir) if output_dir
                   else Path(storage.get_data_dir()) / "graphs" / str(league_id) / "chip-analysis")
    try:
        league_config = load_league_config(config_path, league_id)
    except ConfigError as e:
        raise click.ClickException(str(e))
    return league_config, output_path


def _chip_analysis_header(chip, number, league_name, analysis, window, output_path):
    """
    Print what a chip-analysis command covers, and warn about uncached weeks
    in the chip's window.

    Returns:
        bool: Whether anyone played the chip
    """
    from . import chip_analysis

    chip_window = analysis.chip_window
    click.echo(f"\n{chip} {number} for {league_name}")
    click.echo(f"  Played in:  GW{chip_window.start}–{chip_window.stop}")
    click.echo(f"  Window:     {window} gameweeks either side")
    click.echo(f"  Cached to:  GW{analysis.latest_gameweek}")
    click.echo(f"  Output:     {output_path}")

    if analysis.missing_chip_weeks:
        click.echo(f"\n⚠️  {chip_analysis.format_gameweeks(analysis.missing_chip_weeks)} not cached: "
                   f"any {chip} {number} played then can't be found")
    if not analysis.uses:
        click.echo(f"\nNo one has played {chip} {number} in the cached gameweeks.")
        return False
    click.echo()
    return True


def _chips_left_out(use, span) -> str:
    """Other chips played in span, e.g. "GW9 WC, GW10 BB"."""
    from . import chip_analysis

    chip_weeks = {w.gameweek: w.chip for w in use.weeks
                  if w.chip and w.gameweek != use.gameweek}
    return ", ".join(
        f"GW{g} {chip_analysis.CHIP_LABELS.get(chip_weeks[g], chip_weeks[g])}"
        for g in span if g in chip_weeks
    )


@chip_analysis_group.command('wildcard')
@click.argument('number', type=click.IntRange(1, 2), metavar='NUMBER')
@click.option('--league-id', '-l', type=int, required=True, help='FPL league ID')
@click.option('--window', '-w', type=click.IntRange(1, 6), default=4, show_default=True,
              help='Gameweeks either side of each Wildcard to compare (at most 6).')
@click.option('--config-dir', '-c', default=None, type=click.Path(file_okay=False),
              help='Config directory (default: ~/.fpl-tools/config/).')
@click.option('--output-dir', '-o', default=None, type=click.Path(file_okay=False),
              help='Output directory (default: ~/.fpl-tools/graphs/<league-id>/chip-analysis/).')
def chip_analysis_wildcard_cmd(number, league_id, window, config_dir, output_dir):
    """Chart each manager's form either side of Wildcard NUMBER (1 or 2).

    Renders one PNG per manager who played the Wildcard, comparing their
    weekly score against the league average in the weeks before and after it.
    Run it once the weeks after the latest Wildcard have been fetched: a
    Wildcard played late in its window needs gameweeks beyond the window.

    \b
    Examples:
      lig chip-analysis wildcard 1 -l 123456
      lig chip-analysis wildcard 2 -l 123456 --window 6
    """
    from . import chip_analysis
    from .graphs.charts.wildcard import render_wildcard_chart

    league_config, output_path = _chip_analysis_paths(league_id, config_dir, output_dir)
    try:
        analysis = chip_analysis.analyse_wildcard(league_id, number, window)
    except ValueError as e:
        raise click.ClickException(str(e))

    league_name = league_config.name or analysis.league_name
    fmt = chip_analysis.format_gameweeks
    if not _chip_analysis_header("Wildcard", number, league_name, analysis, window, output_path):
        return

    for use in sorted(analysis.uses, key=lambda u: (u.gameweek, u.fpl_name)):
        manager_cfg = league_config.get_manager(use.fpl_name)
        display_name = manager_cfg.display_name if manager_cfg else use.fpl_name
        filename = f"wildcard{number}_{_slug(use.fpl_name)}_gw{use.gameweek}.png"
        if use.after_span == 0:
            later = min(use.gameweek + window, chip_analysis.SEASON_GAMEWEEKS)
            click.echo(f"  {display_name}, GW{use.gameweek}: too soon to tell, no chart")
            click.echo(f"    ⚠️  GW{use.gameweek + 1}–{later} not fetched yet: "
                       f"run again once GW{later} has been fetched")
            continue

        change = "too soon to tell" if use.change is None else f"{use.change:+.1f} pts/wk"
        click.echo(f"  {display_name}, GW{use.gameweek}: {change} → {filename}")

        if use.after_cut_by == "season end":
            click.echo(f"    ⚠️  window cut to {_weeks_text(use.after_span)} either side: "
                       f"the season ends in GW38")
        elif use.after_cut_by == "cache":
            later = min(use.gameweek + window, chip_analysis.SEASON_GAMEWEEKS)
            click.echo(f"    ⚠️  window cut to {_weeks_text(use.after_span)} either side: "
                       f"{fmt(list(range(analysis.latest_gameweek + 1, later + 1)))} not fetched yet; "
                       f"run again once GW{later} has been fetched")
        if use.before_cut_by_season_start:
            click.echo(f"    ⚠️  before: {_weeks_text(use.before_span)} only, as the season starts in GW1")

        spans = (("before", use.before_weeks, use.before_span,
                  range(use.gameweek - use.before_span, use.gameweek)),
                 ("after", use.after_weeks, use.after_span,
                  range(use.gameweek + 1, use.gameweek + use.after_span + 1)))
        for side, weeks, length, span in spans:
            if len(weeks) < length:
                counted = "no weeks" if not weeks else f"only {fmt(weeks)}"
                chips = _chips_left_out(use, span)
                left_out = f"; {chips} left out" if chips else ""
                click.echo(f"    ⚠️  {side}: {counted} to compare{left_out}")

        if use.missing_weeks:
            click.echo(f"    ⚠️  {fmt(use.missing_weeks)} missing from the cache")

        render_wildcard_chart(use, league_config, league_name, output_path / filename)

    click.echo(f"\n  Done! Output: {output_path}")


@chip_analysis_group.command('freehit')
@click.argument('number', type=click.IntRange(1, 2), metavar='NUMBER')
@click.option('--league-id', '-l', type=int, required=True, help='FPL league ID')
@click.option('--window', '-w', type=click.IntRange(1, 6), default=4, show_default=True,
              help='Gameweeks either side of each Free Hit to average (at most 6).')
@click.option('--config-dir', '-c', default=None, type=click.Path(file_okay=False),
              help='Config directory (default: ~/.fpl-tools/config/).')
@click.option('--output-dir', '-o', default=None, type=click.Path(file_okay=False),
              help='Output directory (default: ~/.fpl-tools/graphs/<league-id>/chip-analysis/).')
def chip_analysis_freehit_cmd(number, league_id, window, config_dir, output_dir):
    """Chart each Free Hit NUMBER (1 or 2) against the manager's average.

    Renders one PNG per manager who played the Free Hit, comparing that
    week's score (against the league average) with their average over the
    weeks either side of it. A Free Hit in the latest fetched week is
    compared with the weeks before it only; run it again later to include
    the weeks after.

    \b
    Examples:
      lig chip-analysis freehit 1 -l 123456
      lig chip-analysis freehit 2 -l 123456 --window 6
    """
    from . import chip_analysis
    from .graphs.charts.freehit import render_freehit_chart

    league_config, output_path = _chip_analysis_paths(league_id, config_dir, output_dir)
    try:
        analysis = chip_analysis.analyse_freehit(league_id, number, window)
    except ValueError as e:
        raise click.ClickException(str(e))

    league_name = league_config.name or analysis.league_name
    fmt = chip_analysis.format_gameweeks
    if not _chip_analysis_header("Free Hit", number, league_name, analysis, window, output_path):
        return

    for use in sorted(analysis.uses, key=lambda u: (u.gameweek, u.fpl_name)):
        manager_cfg = league_config.get_manager(use.fpl_name)
        display_name = manager_cfg.display_name if manager_cfg else use.fpl_name
        filename = f"freehit{number}_{_slug(use.fpl_name)}_gw{use.gameweek}.png"
        span = (list(range(use.gameweek - use.before_span, use.gameweek))
                + list(range(use.gameweek + 1, use.gameweek + use.after_span + 1)))
        chips = _chips_left_out(use, span)

        if use.uplift is None:
            click.echo(f"  {display_name}, GW{use.gameweek}: no weeks to compare with, no chart")
            if chips:
                click.echo(f"    ⚠️  {chips} left out of the average")
            if use.missing_weeks:
                click.echo(f"    ⚠️  {fmt(use.missing_weeks)} missing from the cache")
            continue

        click.echo(f"  {display_name}, GW{use.gameweek}: {use.uplift:+.1f} pts vs average, "
                   f"{use.rank_text} → {filename}")

        if use.after_cut_by == "season end":
            click.echo(f"    ⚠️  after: {_weeks_text(use.after_span)} only, as the season ends in GW38")
        elif use.after_cut_by == "cache":
            later = min(use.gameweek + window, chip_analysis.SEASON_GAMEWEEKS)
            unfetched = fmt(list(range(analysis.latest_gameweek + 1, later + 1)))
            counted = ("average from the weeks before only" if use.after_span == 0
                       else f"after: {_weeks_text(use.after_span)} only")
            click.echo(f"    ⚠️  {counted}: {unfetched} not fetched yet; "
                       f"run again once GW{later} has been fetched")
        if use.before_cut_by_season_start:
            click.echo(f"    ⚠️  before: {_weeks_text(use.before_span)} only, as the season starts in GW1")
        if chips:
            click.echo(f"    ⚠️  {chips} left out of the average")
        if use.missing_weeks:
            click.echo(f"    ⚠️  {fmt(use.missing_weeks)} missing from the cache")

        render_freehit_chart(use, league_config, league_name, output_path / filename)

    click.echo(f"\n  Done! Output: {output_path}")


def _league_members(league_id, gameweek=None):
    """League name and managers' FPL names from cached data, by default the latest."""
    available = stats.get_available_gameweeks(league_id)
    if not available:
        raise click.ClickException(
            f"No cached data found for league {league_id}. "
            f"Run 'lig fetch -l {league_id} -g <n>' first."
        )
    gw_data = stats.load_gameweek_data(league_id, gameweek or available[-1]) or {}
    league_data = gw_data.get("league_data", {})
    standings = league_data.get("standings", {}).get("results", [])
    if not standings:
        raise click.ClickException(f"No managers found for league {league_id}.")
    name = league_data.get("league", {}).get("name", f"League {league_id}")
    return name, [m.get("player_name", "") for m in standings]


def _load_league_file(league_id):
    from .graphs.config import load_league_config, ConfigError
    try:
        return load_league_config(Path(storage.get_config_dir()), league_id)
    except ConfigError as e:
        raise click.ClickException(str(e))


@cli.group('config')
def config_group():
    """Manage league files: nicknames, avatars and write-up notes."""


@config_group.command('show')
@click.option('--league-id', '-l', type=int, required=True, help='FPL league ID.')
def config_show_cmd(league_id):
    """Show what the league file says about each manager."""
    config = _load_league_file(league_id)
    click.echo(f"{league_files.league_file_path(league_id)}\n")
    click.echo(f"League: {config.name or league_id}")
    click.echo(f"Author: {config.author or '(not set)'}")
    click.echo(f"Tone:   {config.tone or '(not set)'}\n")
    for manager in config.managers:
        details = [manager.fpl_name, f"shown as {manager.display_name}"]
        if manager.nicknames:
            details.append("nicknames: " + ", ".join(manager.nicknames))
        if manager.team:
            details.append(f"supports {manager.team}")
        details.append("avatar" if manager.avatar_path else "no avatar")
        click.echo(" | ".join(details))
        if manager.notes:
            click.echo(f"    {manager.notes}")


@config_group.command('edit')
@click.option('--league-id', '-l', type=int, required=True, help='FPL league ID.')
def config_edit_cmd(league_id):
    """Open a league file in your editor, creating it if needed.

    New members of the league are added first, without changing existing
    entries. A new file ends with last season's league files as comments, to
    copy details from.
    """
    path = league_files.league_file_path(league_id)
    try:
        if not path.exists():
            league_files.create(league_id, *_league_members(league_id))
            click.echo(f"Created {path}")
            previous = league_files.previous_season_files()
            for old_path in previous:
                click.echo(f"\nLast season's league config, {old_path}:\n")
                click.echo(old_path.read_text(encoding="utf-8"))
            if previous:
                click.echo("These are also copied to the end of the new file, as comments")
            else:
                click.echo("No league files from an earlier season on this machine")
        else:
            added = league_files.add_missing(league_id, _league_members(league_id)[1])
            if added:
                click.echo(f"Added: {', '.join(added)}")
    except league_files.LeagueFileError as e:
        click.echo(f"Warning: {e}")
    click.edit(filename=str(path))
    _load_league_file(league_id)


@config_group.command('avatar')
@click.option('--league-id', '-l', type=int, required=True, help='FPL league ID.')
@click.argument('manager')
@click.argument('image', type=click.Path(exists=True, dir_okay=False, path_type=Path))
def config_avatar_cmd(league_id, manager, image):
    """Set a manager's avatar from an image file.

    MANAGER is an FPL name, display name or nickname.
    """
    config = _load_league_file(league_id)
    try:
        found = league_files.find_manager(config, manager)
        target = league_files.set_avatar(league_id, found.fpl_name, image)
    except league_files.LeagueFileError as e:
        raise click.ClickException(str(e))
    click.echo(f"Set {found.fpl_name}'s avatar to {target}")


@cli.command('graphs-config')
@click.option('--league-id', '-l', type=int, required=True, help='FPL league ID.')
@click.option('--gameweek', '-g', type=int, default=None,
              help='Gameweek to read manager list from (default: lowest cached).')
@click.option('--output-file', '-o', default=None,
              type=click.Path(dir_okay=False),
              help='Output TOML path (default: ~/.fpl-tools/config/leagues/<id>.toml).')
@click.option('--force', is_flag=True, help='Overwrite an existing config file.')
def graphs_config_cmd(league_id, gameweek, output_file, force):
    """Generate a stub TOML config file for a league.

    Reads cached league data and writes one [[managers]] entry per player,
    pre-filling fpl_name, a sensible display_name, and a cycled palette
    colour. Avatars are commented out — uncomment and supply paths to
    enable per-manager avatars.
    """
    available = stats.get_available_gameweeks(league_id)
    if not available:
        raise click.ClickException(
            f"No cached data found for league {league_id}. "
            f"Run 'lig fetch -l {league_id} -g <n>' first."
        )

    gw = gameweek if gameweek is not None else available[0]
    if gw not in available:
        raise click.ClickException(
            f"Gameweek {gw} is not cached for league {league_id}. "
            f"Available: {', '.join(str(g) for g in available)}"
        )

    league_name, fpl_names = _league_members(league_id, gw)

    if output_file:
        output_path = Path(output_file)
    else:
        output_path = league_files.league_file_path(league_id)

    if output_path.exists() and not force:
        raise click.ClickException(
            f"Config file already exists: {output_path}\n"
            f"Pass --force to overwrite."
        )

    league_files.create(league_id, league_name, fpl_names, output_path)
    click.echo(f"Wrote stub config to {output_path}")
    click.echo(f"  Managers: {len(fpl_names)}")
    click.echo(f"  Edit it then run: lig graphs -l {league_id}")


@cli.command()
@click.option('--league-id', '-l', type=int, help='FPL league ID to fetch')
@click.option('--gameweek', '-g', type=int, required=True, help='Gameweek number')
@click.option('--all', is_flag=True, help='Fetch for all cached leagues')
@click.option('--force', is_flag=True, help='Re-fetch even if data exists')
@click.option('--dry-run', is_flag=True, help='Show what would be fetched without making API calls')
def fetch(league_id, gameweek, all, force, dry_run):
    """Preload/refresh cache data without generating summary output.

    Useful for warming the cache before going offline, refreshing stale data,
    or testing API connectivity.

    Examples:
      lig fetch --league-id 123456 --gameweek 21
      lig fetch --gameweek 21 --all
      lig fetch --league-id 123456 --gameweek 21 --force
    """
    # Validate parameters
    if league_id and all:
        print("❌ Error: Cannot use both --league-id and --all")
        return

    if not league_id and not all:
        print("❌ Error: Must specify either --league-id or --all")
        return

    # Validate gameweek range
    if not (1 <= gameweek <= 38):
        print(f"❌ Error: Gameweek must be between 1 and 38 (got {gameweek})")
        return

    if dry_run:
        print("🔍 DRY RUN: No files will be fetched\n")

    print(f"🔄 Fetching data for Gameweek {gameweek}...\n")

    # Stop before writing anything if the API is serving a different season from the cache
    if not dry_run:
        try:
            fpl.check_live_season()
        except requests.exceptions.RequestException as e:
            print(f"❌ Error: Could not fetch bootstrap data to check the season: {e}")
            return

    # Determine target leagues
    if all:
        league_data = storage.get_cached_league_data()
        if not league_data:
            print("❌ Error: No cached leagues found")
            return
        league_ids = list(league_data.keys())
        print(f"📊 Found {len(league_ids)} cached league(s)")
    else:
        league_ids = [league_id]

    # Track statistics
    total_files_fetched = 0
    total_files_skipped = 0
    failed_fetches = []

    # Fetch bootstrap data (once, shared across all leagues)
    bootstrap_path = storage.get_cache_path(gameweek, "bootstrap")
    if not dry_run and (force or not storage.cache_exists(bootstrap_path)):
        try:
            print("📊 Bootstrap data")
            fpl.fetch_bootstrap_data(gameweek)
            total_files_fetched += 1
            print("  ✓ Fetched bootstrap.json\n")
        except Exception as e:
            print(f"  ❌ Failed to fetch bootstrap: {e}\n")
            failed_fetches.append(("bootstrap", str(e)))
    elif dry_run:
        exists = storage.cache_exists(bootstrap_path)
        status = "exists, would skip" if exists and not force else "would fetch"
        print(f"📊 Bootstrap data ({status})\n")
    else:
        total_files_skipped += 1
        print("📊 Bootstrap data (cached)\n")

    # Fetch player points for the gameweek (once, shared across all leagues)
    live_path = storage.get_cache_path(gameweek, "live")
    if not dry_run and (force or not storage.cache_exists(live_path)):
        print("📊 Player points")
        if fpl.fetch_gameweek_live(gameweek):
            total_files_fetched += 1
            print("  ✓ Fetched live.json\n")
        else:
            print("  ❌ Failed to fetch player points\n")
            failed_fetches.append(("live", "Failed to fetch player points"))
    elif dry_run:
        exists = storage.cache_exists(live_path)
        status = "exists, would skip" if exists and not force else "would fetch"
        print(f"📊 Player points ({status})\n")
    else:
        total_files_skipped += 1
        print("📊 Player points (cached)\n")

    # Fetch each league
    for idx, lid in enumerate(league_ids, 1):
        try:
            # Fetch league standings
            league_path = storage.get_cache_path(gameweek, "league", league_id=lid)

            if dry_run:
                exists = storage.cache_exists(league_path)
                status = "exists, would skip" if exists and not force else "would fetch"
                print(f"📊 League ID: {lid} ({status})")
            elif force or not storage.cache_exists(league_path):
                league_data = fpl.fetch_league_standings(lid, gameweek)
                if not league_data:
                    print(f"❌ League {lid}: Failed to fetch standings\n")
                    failed_fetches.append((f"league_{lid}", "Failed to fetch standings"))
                    continue

                league_name = league_data['league']['name']
                manager_count = len(league_data['standings']['results'])
                print(f"📊 League: {league_name} (ID: {lid})")
                print(f"  ✓ Fetched league standings ({manager_count} managers)")
                total_files_fetched += 1
            else:
                # Load from cache to get league name and manager count
                league_data = storage.load_from_cache(league_path)
                if league_data:
                    league_name = league_data['league']['name']
                    manager_count = len(league_data['standings']['results'])
                    print(f"📊 League: {league_name} (ID: {lid}) (cached)")
                    print(f"  • {manager_count} managers")
                    total_files_skipped += 1
                else:
                    print(f"📊 League ID: {lid} (cached)")
                    # Still need to fetch to get manager list
                    league_data = fpl.fetch_league_standings(lid, gameweek)
                    manager_count = len(league_data['standings']['results'])
                    total_files_fetched += 1

            if not dry_run:
                # Get manager list from league standings
                managers = league_data['standings']['results']

                # Fetch manager data
                print(f"  🔄 Fetching manager data...")
                manager_fetched = 0
                manager_skipped = 0

                for manager in managers:
                    manager_id = manager['entry']

                    # Fetch manager gameweek picks
                    manager_path = storage.get_cache_path(gameweek, "manager", manager_id=manager_id)
                    if force or not storage.cache_exists(manager_path):
                        try:
                            fpl.fetch_manager_gameweek(manager_id, gameweek)
                            manager_fetched += 1
                        except Exception as e:
                            failed_fetches.append((f"manager_{manager_id}_picks", str(e)))
                    else:
                        manager_skipped += 1

                    # Fetch manager history
                    history_path = storage.get_cache_path(gameweek, "history", manager_id=manager_id)
                    if force or not storage.cache_exists(history_path):
                        try:
                            fpl.fetch_manager_history(manager_id, gameweek)
                            manager_fetched += 1
                        except Exception as e:
                            failed_fetches.append((f"manager_{manager_id}_history", str(e)))
                    else:
                        manager_skipped += 1

                total_files_fetched += manager_fetched
                total_files_skipped += manager_skipped

                if manager_fetched > 0:
                    print(f"  ✓ {manager_fetched} file(s) fetched")
                if manager_skipped > 0:
                    print(f"  • {manager_skipped} file(s) skipped (already cached)")

            print()  # Blank line between leagues

        except Exception as e:
            print(f"❌ League {lid}: {e}\n")
            failed_fetches.append((f"league_{lid}", str(e)))

    # Summary
    print("="*50)
    if dry_run:
        print("🔍 Dry run complete - no files were fetched")
    else:
        print("✅ Fetch complete")
        print(f"  • {len(league_ids)} league(s)")
        print(f"  • {total_files_fetched} file(s) fetched")
        if total_files_skipped > 0:
            print(f"  • {total_files_skipped} file(s) skipped (use --force to refresh existing)")

    # Show failures if any
    if failed_fetches:
        print(f"\n⚠️  Some fetches failed:")
        for item, error in failed_fetches[:5]:  # Show first 5 failures
            print(f"  • {item}: {error}")
        if len(failed_fetches) > 5:
            print(f"  ... and {len(failed_fetches) - 5} more")


@cli.command('leagues')
def leagues_cmd():
    """List all cached league IDs and their available gameweeks."""
    league_data = storage.get_cached_league_data()
    display.format_admin_table(league_data, sorted(season.cache_seasons()))


@cli.command('backups')
def backups_cmd():
    """List all backup files in the backups directory."""
    backups = storage.list_backups()
    backups_dir = storage.get_backups_dir()
    display.format_backups_list(backups, backups_dir)


@cli.command()
@click.argument('path', required=False, default=None)
def export(path):
    """Export the cache, config and write-ups to a backup archive file.

    Creates a timestamped backup archive in the backups directory by default.
    Optionally specify a custom path for the backup file.

    Examples:
      lig export                    # Create timestamped backup in backups directory
      lig export /path/to/backup.tar.gz  # Create backup at custom path
    """
    try:
        print("📦 Creating backup...")
        backup_path = storage.export_backup(path)
        print(f"✓ Backup created: {backup_path}")
    except FileNotFoundError as e:
        print(f"❌ Error: {e}")
    except Exception as e:
        print(f"❌ Failed to create backup: {e}")


@cli.command('import')
@click.argument('backup_name', required=True)
@click.option('--file', '-f', 'use_full_path', is_flag=True,
              help='Treat argument as full path instead of filename in backups directory')
@click.option('--dry-run', is_flag=True,
              help='Show what would be imported without making changes')
@click.option('--fix-bootstraps', is_flag=True,
              help="Replace local bootstraps that are wrong for their gameweek with the backup's right ones")
def import_backup_cmd(backup_name, use_full_path, dry_run, fix_bootstraps):
    """Import missing gameweeks from a backup archive.

    By default, looks for the backup file in the backups directory by name.
    Use --file to specify a full path to the backup archive.

    Only imports gameweeks that don't already exist in your local cache.
    Creates a safety backup of your current cache before importing.

    A gameweek's bootstrap is only right if it was fetched during that
    gameweek, and can't be fetched again later. Existing bootstraps are left
    alone unless --fix-bootstraps is given: then each local one that is wrong
    is replaced by the backup's copy, if that one is right.

    Examples:
      lig import backup-2025-01-15.tar.gz       # Import from backups directory
      lig import backup-2025-01-15.tar.gz --dry-run  # Preview without importing
      lig import /path/to/backup.tar.gz --file  # Import from custom path
      lig import backup-2025-01-15.tar.gz --fix-bootstraps  # Also fix wrong bootstraps
    """
    # Resolve backup path based on --file flag
    backup_path = backup_name if use_full_path else storage.resolve_backup_name(backup_name)

    try:
        if dry_run:
            print("DRY RUN: No changes will be made\n")
            print(f"Would import from backup:\n{backup_path}\n")
        else:
            print(f"Importing from backup:\n{backup_path}\n")

        # Stop before importing data from a different season to the cache
        if season.check_backup(backup_path) is None:
            print("⚠️  This backup has no bootstrap data, so its season can't be checked\n")

        # Perform import (or dry-run)
        import_result = storage.import_backup(backup_path, dry_run=dry_run, fix_bootstraps=fix_bootstraps)

        # Get league metadata from archive for display
        league_data = storage.describe_backup(backup_path)

        # Show safety backup info (if created)
        if import_result['safety_backup'] and not dry_run:
            print(f"Created safety backup: {import_result['safety_backup']}\n")

        # Display import table
        display.format_import_table(league_data, import_result['league_status'])

        # Show summary
        print()
        if dry_run:
            print("Summary:")
            print(f"↓ Would import: {import_result['total_imported']} league/gameweek combinations")
            print(f"↓ Would import: {len(import_result['user_files'])} config and write-up file(s)")
            print(f"- Would skip: {import_result['total_skipped']} combinations (already exist)")
            print("\nRun without --dry-run to perform import")
        else:
            print("Summary:")
            print(f"↓ Total imported: {import_result['total_imported']} league/gameweek combinations ({import_result['file_count']} files)")
            print(f"↓ Imported: {len(import_result['user_files'])} config and write-up file(s)")
            print(f"- Total skipped: {import_result['total_skipped']} combinations (already exist)")

        fixes = import_result['bootstrap_fixes']
        if fixes:
            gameweeks = ", ".join(f"GW{gw}" for gw in fixes)
            if import_result['bootstraps_fixed']:
                print(f"✓ Fixed bootstraps: {gameweeks}")
            elif fix_bootstraps:
                print(f"✓ Would fix bootstraps: {gameweeks}")
            else:
                print(click.style(f"! The backup has right bootstraps for {gameweeks}, where local ones are wrong "
                                  f"(rerun with --fix-bootstraps to replace them)", fg='yellow'))

    except season.SeasonError:
        raise
    except FileNotFoundError as e:
        print(f"❌ Error: {e}")
    except Exception as e:
        print(f"❌ Failed to import backup: {e}")


@cli.command()
@click.argument('backup_name', required=True)
@click.option('--file', '-f', 'use_full_path', is_flag=True,
              help='Treat argument as full path instead of filename in backups directory')
def describe(backup_name, use_full_path):
    """Show information about a backup archive.

    Displays metadata and league/gameweek contents of a backup file.

    Examples:
      lig describe backup-2025-01-15.tar.gz       # Describe backup in backups directory
      lig describe /path/to/backup.tar.gz --file  # Describe backup at custom path
    """
    # Resolve backup path based on --file flag
    backup_path = backup_name if use_full_path else storage.resolve_backup_name(backup_name)

    try:
        # Read and display metadata
        metadata = storage.read_backup_metadata(backup_path)
        print(f"Backup Archive: {backup_path}")
        print(f"Exported: {metadata.get('export_date', 'Unknown')}")
        print(f"Tool Version: {metadata.get('tool_version', 'Unknown')}")
        print()

        # Display league data using existing format
        league_data = storage.describe_backup(backup_path)
        display.format_admin_table(league_data, sorted(season.backup_seasons(backup_path)))
    except FileNotFoundError as e:
        print(f"❌ Error: {e}")
    except Exception as e:
        print(f"❌ Failed to describe backup: {e}")


@cli.command('sync')
@click.argument('mode', required=False, type=click.Choice(['save', 'load']))
@click.option('--overwrite', is_flag=True,
              help='Replace files that differ, in the direction given by MODE')
@click.option('--fix-bootstraps', is_flag=True,
              help='Resolve differing bootstraps by copying the one that is right for its gameweek')
@click.option('--dry-run', is_flag=True,
              help='Show what would be copied without making changes')
@click.option('--profile', '-p', envvar='LIG_AWS_PROFILE', required=True,
              help='AWS CLI profile used for S3 calls (env: LIG_AWS_PROFILE)')
@click.option('--bucket', '-b', envvar='LIG_S3_BUCKET', required=True,
              help='S3 bucket holding backups (env: LIG_S3_BUCKET)')
@click.option('--season', '-s', 'season_label', envvar='LIG_SEASON', default=None,
              help="Season folder in the bucket, e.g. 2026-27 (env: LIG_SEASON, default: the cache's season)")
def sync_cmd(mode, overwrite, fix_bootstraps, dry_run, profile, bucket, season_label):
    """Sync the cache, config and write-ups with an S3 bucket.

    With no MODE, copies files that exist on only one side, in both
    directions. 'save' only uploads and 'load' only downloads.

    Files that exist on both sides with different contents are reported and
    left unchanged. Pass --overwrite with a MODE to replace them in that
    direction. 'load --overwrite' creates a safety backup first.

    A gameweek's bootstrap is only right if it was fetched during that
    gameweek. With --fix-bootstraps, a bootstrap that differs is copied from
    whichever side has the right one, in the directions MODE allows. A right
    bootstrap is then never replaced by a wrong one, even with --overwrite.

    \b
    Examples:
      lig sync                      # Copy missing files both ways
      lig sync --dry-run            # Preview without making changes
      lig sync save                 # Upload local files missing from S3
      lig sync load --overwrite     # Replace local files that differ from S3
      lig sync --fix-bootstraps     # Also copy right bootstraps over wrong ones
    """
    from botocore.exceptions import BotoCoreError, ClientError

    mode = mode or 'both'
    if overwrite and mode == 'both':
        raise click.UsageError(
            "--overwrite needs a direction: use 'lig sync save --overwrite' or 'lig sync load --overwrite'"
        )

    cache_season = season.get_cache_season()
    if season_label is None:
        if cache_season is None:
            raise click.UsageError("The cache has no season yet, so --season (or LIG_SEASON) is needed")
        season_label = cache_season
    elif not season.is_season_label(season_label):
        raise click.BadParameter(f"'{season_label}' is not a season such as 2026-27", param_hint="'--season'")
    elif cache_season is not None and season_label != cache_season:
        raise click.ClickException(
            f"--season {season_label} does not match the cache, which holds {cache_season} data. "
            f"Leave out --season to use the cache's season."
        )

    if dry_run:
        click.echo("DRY RUN: No changes will be made\n")
    click.echo(f"Syncing with s3://{bucket}/{sync.remote_prefix(season_label)} (profile: {profile})\n")

    try:
        client = sync.make_client(profile)
        plan = sync.plan_sync(sync.scan_local(), sync.scan_remote(client, bucket, season_label))
        fixes = sync.find_bootstrap_fixes(client, bucket, season_label, plan) if fix_bootstraps else None
        transfers = sync.select_transfers(plan, mode, overwrite, fixes)

        total = len(transfers.uploads) + len(transfers.downloads)
        if not dry_run and total:
            if any(path in plan.conflicts for path in transfers.downloads):
                safety_backup = storage.create_safety_backup(prefix="pre-sync")
                click.echo(f"Created safety backup: {safety_backup}\n")
            with click.progressbar(length=total, label="Copying files") as bar:
                sync.execute_transfers(client, bucket, season_label, transfers,
                                       progress=lambda path: bar.update(1))
            click.echo()
    except (BotoCoreError, ClientError) as e:
        raise click.ClickException(f"S3 sync failed: {e}")

    display.format_sync_report(plan, transfers, mode, dry_run, fix_bootstraps)


@cli.group('season', invoke_without_command=True)
@click.pass_context
def season_group(ctx):
    """Show the season held in the cache, or start a new season.

    The season comes from the cached bootstrap data. Commands that write to
    the cache stop with an error if the new data is from a different season.

    \b
    Examples:
      lig season                                # Show the cached season
      lig season start-new-season --dry-run     # Preview moving it aside
    """
    if ctx.invoked_subcommand is not None:
        return

    cached = season.get_cache_season()
    if cached is None:
        click.echo("The cache has no season yet. The next fetch from the FPL API sets it.")
    else:
        click.echo(f"Cached season: {cached}")


@season_group.command('start-new-season')
@click.option('--dry-run', is_flag=True, help='Show what would be moved without making changes')
def start_new_season_cmd(dry_run):
    """Move the cached season's data aside, ready for a new season.

    Moves cache, summaries, graphs, backups, exports, config and writeups from the data
    directory into a folder named after the season, e.g. 2026-27/. The next
    fetch from the FPL API then starts the new season with an empty cache.

    League configs, avatars and write-ups move too.
    Stops without moving anything if a destination folder already exists.
    """
    label, moves = season.plan_new_season()
    data_dir = storage.get_data_dir()

    if dry_run:
        click.echo("DRY RUN: No changes will be made\n")
    click.echo(f"{'Would move' if dry_run else 'Moving'} {label} data into {os.path.join(data_dir, label)}\n")
    for source, destination in moves:
        click.echo(f"  {os.path.relpath(source, data_dir)} → {os.path.relpath(destination, data_dir)}")

    if not dry_run:
        season.start_new_season(moves)
        click.echo("\nDone. The next fetch from the FPL API sets the new season.")


if __name__ == "__main__":
    cli()
