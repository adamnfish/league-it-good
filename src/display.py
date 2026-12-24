"""
Display Module - Output Formatting Layer

Handles all text formatting and output generation:
- WhatsApp-ready formatted text
- Section headings with emojis
- League table formatting
- Captain/bench/transfer displays
- Admin table display

This module has no data fetching (delegates to fpl module)
and no calculations (delegates to analysis module).
"""

import click
from typing import Dict, List, Optional, Any, Callable


def format_gameweek_summary(
    league_name: str,
    gameweek: int,
    standings: list,
    position_changes: Dict[int, Optional[int]],
    captain_choices: Dict[int, Dict[str, Any]],
    bench_stats: List[Dict[str, Any]],
    position_leaders: Dict[str, Dict[str, Any]],
    best_differential: Dict[str, Any],
    team_overload: List[Dict[str, Any]],
    transfer_stats: Optional[List[Dict[str, Any]]],
    chip_returns: Dict[str, List[Dict[str, Any]]],
    chip_returns_skipped: Dict[str, List[str]],
    chip_availability: Dict[str, List[str]],
    winning_streak: Optional[Dict[str, Any]] = None
) -> str:
    """
    Generate complete gameweek summary text.

    Args:
        league_name: Name of the league
        gameweek: Gameweek number (1 - 38)
        standings: League standings (sorted by rank)
        position_changes: Position change data
        captain_choices: Captain analysis results
        bench_stats: Bench points analysis
        position_leaders: Best performers by position
        best_differential: Differential pick analysis
        team_overload: Team overload violations
        transfer_stats: Transfer analysis (None for GW1)
        chip_returns: Chip return analysis
        chip_returns_skipped: Managers skipped due to missing previous gameweek data
        chip_availability: Chip availability data
        winning_streak: Winning streak analysis (None if no streak)

    Returns:
        str: Formatted summary text ready for WhatsApp
    """
    # Find highest and lowest scores for highlighting
    highest_score = max(standings, key=lambda x: x['event_total'])
    highest_points = highest_score['event_total']

    # Find all managers tied at the top
    top_scorers = [m for m in standings if m['event_total'] == highest_points]

    lowest_score = min(standings, key=lambda x: x['event_total'])

    summary = f"🌟 *{league_name}* - Gameweek {gameweek} Summary\n\n"

    # Gameweek highlights
    average_score = sum(m['event_total'] for m in standings) / len(standings)
    summary += "🏆 *WEEK AS I AM*\n"

    # Display winner(s) - handle ties
    if len(top_scorers) == 1:
        summary += f"Week {gameweek} winner: {highest_score['player_name']} ({highest_score['entry_name']}) - {highest_score['event_total']} pts\n"
    else:
        # Multiple tied winners - use more compact format
        winner_names = ", ".join([f"{m['player_name']}" for m in top_scorers])
        summary += f"Week {gameweek} tied winners ({highest_points} pts): {winner_names}\n"

    # Add winning streak callout if applicable
    if winning_streak:
        streak_length = winning_streak['streak_length']
        manager_names = winning_streak['manager_names']

        if len(manager_names) == 1:
            summary += f"  🔥 On a {streak_length}-week winning streak!\n"
        else:
            # Multiple managers on same streak (rare but possible)
            names_str = ", ".join(manager_names)
            summary += f"  🔥 {names_str} on {streak_length}-week winning streaks!\n"

    summary += f"Wooden spoon: {lowest_score['player_name']} ({lowest_score['entry_name']}) - {lowest_score['event_total']} pts\n"
    summary += f"League average: {average_score:.1f} pts\n"
    summary += "\n"
    
    # League standings
    highest_ids = [m['entry'] for m in top_scorers]
    summary += format_league_standings(standings, position_changes, highest_ids, lowest_score['entry'], gameweek)
    
    # Captain analysis
    if captain_choices:
        summary += format_captain_analysis(captain_choices)
    
    # Position performance
    if position_leaders:
        summary += format_position_analysis(position_leaders)
    
    # Bench points
    if bench_stats:
        summary += format_bench_analysis(bench_stats)
    
    # Best differential
    if best_differential['result']:
        summary += format_differential_analysis(best_differential['result'])
    else:
        if best_differential['reason'] == 'tie':
            print(click.style(f"ℹ️  Tie for best differential ({best_differential['tied_count']} players with {best_differential['tied_points']} pts) - skipping 'differential' section", fg='yellow'))
        else:
            print(click.style("ℹ️  No qualifying differential picks found - skipping 'differential' section", fg='yellow'))
            print(click.style("    (requires unique player with 6+ points, no ties)", fg='cyan', dim=True))

    # Team overload section
    overload_text = format_team_overload(team_overload)
    if overload_text:
        summary += overload_text
    else:
        print(click.style("ℹ️  No team violations - skipping 'OVER THE LIMIT' section", fg='yellow'))

    # Transfer analysis
    if gameweek > 1 and transfer_stats:
        summary += format_transfer_analysis(transfer_stats, standings, gameweek)
    elif gameweek <= 1:
        print(click.style("ℹ️  Transfer analysis not available for gameweek 1 - skipping 'WHEELER DEALER' section", fg='yellow'))
    elif not transfer_stats:
        print(click.style("ℹ️  No transfer data available - skipping 'WHEELER DEALER' section", fg='yellow'))

    # Chip returns
    chip_returns_text = format_chip_returns(chip_returns)
    if chip_returns_text:
        summary += chip_returns_text

    # Warn about skipped managers due to missing previous gameweek data
    total_skipped = sum(len(managers) for managers in chip_returns_skipped.values())
    if total_skipped > 0:
        skipped_details = []
        if chip_returns_skipped['wildcard']:
            managers_str = ", ".join(chip_returns_skipped['wildcard'])
            skipped_details.append(f"Wildcard ({managers_str})")
        if chip_returns_skipped['freehit']:
            managers_str = ", ".join(chip_returns_skipped['freehit'])
            skipped_details.append(f"Free Hit ({managers_str})")

        details_str = "; ".join(skipped_details)
        print(click.style(f"⚠️  Unable to calculate chip returns for {total_skipped} manager(s) - missing previous gameweek data", fg='yellow'))
        print(click.style(f"    {details_str}", fg='cyan', dim=True))

    # Chip availability
    if chip_availability:
        summary += format_chip_availability(chip_availability)

    return summary


def get_standings_title(gameweek: int) -> str:
    """Get the league standings title based on gameweek number."""
    titles = {
        1: "LET'S GO!",
        2: "TWO GOOD TO BE TRUE",
        3: "HAT TRICK HEROES",
        4: "STANDINGS FOUR NOW",
        5: "FAMOUS (GAMEWEEK) FIVE",
        6: "YOU SIX-Y THINGS",
        7: "SEVEN DEADLY WINS",
        8: "WHO DO WE APPRECI-8?",
        9: "CLOUD (GAMEWEEK) NINE",
        10: "PERFECT TEN",
        11: "THESE GO TO (GW) ELEVEN",
        12: "TWELFTH GAMEWEEK",
        13: "UNLUCKY FOR SOME?",
        16: "SWEET SIXTEEN",
        17: "DANCING QUEENS",
        18: "🔞",
        19: "LIVIN' ON A PRAYER",
        20: "HINDSIGHT IS GAMEWEEK TWENTY",
        21: "21 SECONDS TO GO",
        38: "THE FINAL COUNTDOWN"
    }
    return titles.get(gameweek, "LEAGUE IT GOOD")


def format_league_standings(standings: list, position_changes: Dict[int, Optional[int]],
                            highest_ids: List[int], lowest_id: int, gameweek: int) -> str:
    """Format the league standings table."""
    from . import analysis

    title = get_standings_title(gameweek)
    output = f"📊 *{title}*\n"

    # Calculate proper ranks handling ties
    proper_ranks = analysis.calculate_proper_ranks(standings)

    for manager in standings:
        # Use calculated rank instead of API rank
        rank = proper_ranks[manager['entry']]

        # Format position change
        change = position_changes.get(manager['entry'])
        if change is None:
            change_str = ""  # New manager or GW1
        elif change > 0:
            change_str = f"(↑{change}) " if change > 1 else "(↑1) "
        elif change < 0:
            change_str = f"(↓{abs(change)}) " if abs(change) > 1 else "(↓1) "
        else:
            change_str = "(=) "

        # Format awards
        awards = ""
        if manager['entry'] in highest_ids:
            awards = " ⭐"
        elif manager['entry'] == lowest_id:
            awards = " 💩"

        # Two-line format
        gw_points = manager['event_total']
        output += f"{rank}. {change_str}{manager['player_name']} - {manager['total']} pts (+{gw_points})\n"
        output += f"      {manager['entry_name']}{awards}\n"

    return output


def format_captain_analysis(captain_choices: Dict[int, Dict[str, Any]]) -> str:
    """Format the captain analysis section."""
    output = "\n👑 *CAPTAINS LOG*\n"

    # Sort by points, then by popularity
    sorted_captains = sorted(captain_choices.values(),
                            key=lambda data: (data['points'], len(data['managers'])),
                            reverse=True)

    for data in sorted_captains:
        managers_str = ", ".join([f"_{manager}_" for manager in data['managers']])
        output += f"{data['name']} ({data['points']} pts):\n  {managers_str}\n"
    
    return output


def format_position_analysis(position_leaders: Dict[str, Dict[str, Any]]) -> str:
    """Format the positional performance section."""
    output = "\n⚽ *DOING ZONE GOOD*\n"
    
    for pos, leader in position_leaders.items():
        output += f"Best {pos.title()}: {leader['manager']} ({leader['points']} pts)\n"
    
    return output


def format_bench_analysis(bench_stats: List[Dict[str, Any]]) -> str:
    """Format the bench points section."""
    output = "\n🪑 *BENCH PRESS*\n"
    
    bench_leader = max(bench_stats, key=lambda x: x['bench_points'])
    output += f"Most Points on Bench: {bench_leader['manager']} ({bench_leader['bench_points']} pts)"
    
    # Add bench boost callout if applicable
    if bench_leader.get('used_bench_boost'):
        output += " 💪"
    
    output += "\n"
    
    return output


def format_differential_analysis(result: Dict[str, Any]) -> str:
    """Format the differential pick section."""
    output = "\n🎯 *HIGHCONOCLAST*\n"
    output += f"Best Differential: _{result['manager']}_\n"
    if result.get('benched'):
        output += f"  {result['player_name']} ({result['points']} pts, benched)\n"
    else:
        output += f"  {result['player_name']} ({result['points']} pts)\n"
    return output


def format_team_overload(violations: List[Dict[str, Any]]) -> str:
    """
    Format team overload violations section.

    Groups managers by team and player count.

    Args:
        violations: List of violation dicts with manager_name, team_name, count

    Returns:
        str: Formatted section, or empty string if no violations
    """
    if not violations:
        return ""

    output = "\n🍻 *OVER THE LIMIT*\n"

    # Group by (count, team_name)
    groups = {}
    for violation in violations:
        key = (violation['count'], violation['team_name'])
        if key not in groups:
            groups[key] = []
        groups[key].append(f"_{violation['manager_name']}_")

    # Display grouped by count (descending), then alphabetically by team
    for (count, team_name) in sorted(groups.keys(), key=lambda x: (-x[0], x[1])):
        managers_str = ", ".join(groups[(count, team_name)])
        plural = "players" if count > 1 else "player"
        output += f"{count} {team_name} {plural}\n  {managers_str}\n"

    return output


def format_transfer_analysis(transfer_stats: List[Dict[str, Any]], standings: list, gameweek: int) -> str:
    """Format the transfer analysis section."""
    from . import fpl
    
    output = "\n💸 *WHEELER DEALER*\n"
    
    active_managers = [t for t in transfer_stats if t['transfers_made'] > 0]
    
    if active_managers:
        # Best and worst transfer performance
        best = max(transfer_stats, key=lambda x: x['new_player_points'])
        output += f"Best Transfers: {best['manager']} ({best['new_player_points']} pts from new signings)\n"
        
        worst = min(transfer_stats, key=lambda x: x['new_player_points'] - x['net_cost'])
        if worst != best:
            net_return = worst['new_player_points'] - worst['net_cost']
            output += f"Worst Transfers: {worst['manager']} ({net_return} pts net return)\n"
        
        # Group managers by number of transfers
        transfer_groups = {}
        for manager_transfer in active_managers:
            transfers = manager_transfer['transfers_made']
            if transfers not in transfer_groups:
                transfer_groups[transfers] = []
            
            # Format manager name with indicators
            cost_str = f" (-{manager_transfer['transfer_cost']} pts)" if manager_transfer['transfer_cost'] > 0 else ""
            wc_str = " *(wc)*" if manager_transfer['used_wildcard'] else ""
            manager_display = f"_{manager_transfer['manager']}{cost_str}{wc_str}_"
            transfer_groups[transfers].append(manager_display)
        
        # Display grouped transfers
        output += "\n"
        for transfer_count in sorted(transfer_groups.keys(), reverse=True):
            managers_str = ", ".join(transfer_groups[transfer_count])
            plural = "transfers" if transfer_count > 1 else "transfer"
            output += f"{transfer_count} {plural}:\n  {managers_str}\n"
        
        # Show managers who didn't make any transfers
        no_transfer_managers = []
        for manager in standings:
            manager_data = fpl.fetch_manager_gameweek(manager['entry'], gameweek)
            if manager_data:
                transfers_made = manager_data['entry_history']['event_transfers']
                active_chip = manager_data.get('active_chip')
                if transfers_made == 0 and active_chip not in ['wildcard', 'freehit']:
                    no_transfer_managers.append(f"_{manager['player_name']}_")
        
        if no_transfer_managers:
            managers_str = ", ".join(no_transfer_managers)
            output += f"If it ain't broke...\n  {managers_str}\n"

        # Show free hit users
        free_hit_managers = []
        for manager in standings:
            manager_data = fpl.fetch_manager_gameweek(manager['entry'], gameweek)
            if manager_data:
                active_chip = manager_data.get('active_chip')
                if active_chip == 'freehit':
                    free_hit_managers.append(f"_{manager['player_name']}_ *(fh)*")

        if free_hit_managers:
            managers_str = ", ".join(free_hit_managers)
            output += f"Free Hit:\n  {managers_str}\n"

    return output


def _should_use_multirow_format(max_gw: int) -> bool:
    """
    Determine if multi-row format should be used for gameweek display.

    Args:
        max_gw: Maximum gameweek number

    Returns:
        bool: True if max_gw >= 10, False otherwise
    """
    return max_gw >= 10


def _build_gameweek_cells(gameweeks: List[int], min_gw: int, max_gw: int,
                         icon_func: Callable[[int, List[int]], str]) -> Dict[int, str]:
    """
    Build mapping of gameweek numbers to display icons.

    Args:
        gameweeks: List of gameweeks that have data
        min_gw: Minimum gameweek number
        max_gw: Maximum gameweek number
        icon_func: Function that takes (gw, gameweeks) and returns icon/status string

    Returns:
        Dict mapping gameweek number to display icon
    """
    cells = {}
    for gw in range(min_gw, max_gw + 1):
        cells[gw] = icon_func(gw, gameweeks)
    return cells


def _format_multirow_gameweeks(gw_cells: Dict[int, str], min_gw: int, max_gw: int) -> List[str]:
    """
    Format gameweek cells into multi-row blocks (rows of 10).

    Args:
        gw_cells: Mapping of gameweek number to display icon
        min_gw: Minimum gameweek number
        max_gw: Maximum gameweek number

    Returns:
        List of strings, one per row (GW 1-9, 10-19, 20-29, 30-38)
        Each string contains: tens column (dim styled) + gameweek data cells
    """
    rows = []

    # Determine which decade rows we need (0 for GW 1-9, 10, 20, 30)
    start_tens = 0  # Always start with GW 1-9
    end_tens = (max_gw // 10) * 10

    for tens in range(start_tens, end_tens + 1, 10):
        row_cells = []

        # Tens column (empty for first row, 10/20/30 for subsequent rows)
        if tens == 0:
            tens_label = "  "  # Empty for first row
        else:
            tens_label = click.style(str(tens), dim=True) + " "
        row_cells.append(tens_label)

        # Build columns 0-9 (ones digits)
        for ones in range(10):
            gw = tens + ones

            # For first row (tens=0), skip column 0 (no GW 0)
            if tens == 0 and ones == 0:
                row_cells.append("  ")  # Empty cell with padding
            # Check if this gameweek exists in our range
            elif min_gw <= gw <= max_gw:
                icon = gw_cells[gw]
                row_cells.append(f"{icon} ")  # Icon + space for padding
            else:
                # Beyond our range (e.g., GW 39 doesn't exist)
                row_cells.append("  ")  # Empty cell with padding

        rows.append(" ".join(row_cells))

    return rows


def format_admin_table(league_data: Dict[int, Dict[str, Any]],
                       season_labels: Optional[List[str]] = None) -> None:
    """
    Display administrative table of cached leagues.

    Args:
        league_data: Cached league data from storage module
        season_labels: Seasons of the data, shown at the right of the title line
    """
    if not league_data:
        print("No cached league data found")
        return

    title = "📊 Cached League Data"
    if season_labels:
        label = "Season " + ", ".join(season_labels)
        # The emoji takes two columns, so the title is one column wider than its length
        padding = max(1, 80 - (len(title) + 1) - len(label))
        title += " " * padding + click.style(label, dim=True)
    print(title)
    print("=" * 80)

    # Find the maximum gameweek across all leagues
    all_gameweeks = set()
    for data in league_data.values():
        all_gameweeks.update(data['gameweeks'])

    if not all_gameweeks:
        print("No gameweek data found")
        return

    max_gw = max(all_gameweeks)
    min_gw = min(all_gameweeks)

    # Check if any league has 50+ teams to determine column width
    has_large_league = any(
        data['team_count'] is not None and data['team_count'] >= 50
        for data in league_data.values()
    )
    team_col_width = 3 if has_large_league else 2

    # Determine if we should use multi-row format
    use_multirow = _should_use_multirow_format(max_gw)

    if use_multirow:
        # Multi-row format: header shows ones digits (0-9)
        zero = click.style("0", fg='cyan', dim=True)
        header_gw = f"GW  {zero}  1  2  3  4  5  6  7  8  9"
        print(f"{'League ID':<10} {'League Name':<25} {'👥':<{team_col_width}} {header_gw}")
    else:
        # Single-row format: header shows all gameweek numbers
        gw_numbers = " ".join(str(gw) for gw in range(min_gw, max_gw + 1))
        print(f"{'League ID':<10} {'League Name':<25} {'👥':<{team_col_width}} GW {gw_numbers}")

    print("-" * 80)

    for league_id in sorted(league_data.keys()):
        data = league_data[league_id]
        gameweeks = data['gameweeks']
        team_count = data['team_count']
        league_name = data['league_name'] or 'Unknown'

        # Truncate league name if too long
        if len(league_name) > 23:
            league_name = league_name[:20] + "..."

        if team_count is None:
            team_count_str = '?'
        elif team_count >= 50:
            team_count_str = '50+'
        else:
            team_count_str = str(team_count)

        if use_multirow:
            # Multi-row format
            # Icon function for admin table
            def admin_icon_func(gw: int, gws: List[int]) -> str:
                if gw in gws:
                    return "✓"
                else:
                    return click.style("x", bold=True)

            # Build gameweek cells
            gw_cells = _build_gameweek_cells(gameweeks, min_gw, max_gw, admin_icon_func)

            # Format into multi-row strings
            gw_rows = _format_multirow_gameweeks(gw_cells, min_gw, max_gw)

            # Print first row with league info
            print(f"{league_id:<10} {league_name:<25} {team_count_str:<{team_col_width}}   {gw_rows[0]}")

            # Print continuation rows (empty league columns)
            league_info_spacing = " " * 10 + " " + " " * 25 + " " * team_col_width
            for gw_row in gw_rows[1:]:
                print(f"{league_info_spacing}   {gw_row}")
        else:
            # Single-row format (existing implementation)
            # Build gameweek display with ✓ for present, x for missing
            # Pad icons to match width of gameweek numbers (2 chars for 10+, 1 char for 1-9)
            # Left-align so icons line up with first digit of gameweek number
            gw_display = []
            for gw in range(min_gw, max_gw + 1):
                gw_width = len(str(gw))
                if gw in gameweeks:
                    gw_display.append(f"{'✓':<{gw_width}}")
                else:
                    gw_display.append(click.style(f"{'x':<{gw_width}}", bold=True))

            gw_string = " ".join(gw_display)
            print(f"{league_id:<10} {league_name:<25} {team_count_str:<{team_col_width}}     {gw_string}")

    print(f"\nLegend: ✓ = gameweek cached, {click.style('x', bold=True)} = missing gameweek data")


def format_import_table(league_data: Dict[int, Dict[str, Any]],
                       import_status: Dict[int, Dict[int, str]]) -> None:
    """
    Display import results table with status icons.

    Similar to format_admin_table() but uses status icons from import:
    - ✓ = Already exists locally (skipped)
    - ↓ = Imported from backup
    - x = Not in backup

    Args:
        league_data: League structure (same format as list_leagues_data())
        import_status: Dict mapping league_id -> {gameweek -> status_icon}
    """
    if not league_data:
        print("No league data found")
        return

    print("=" * 80)

    # Find the maximum gameweek across all leagues
    all_gameweeks = set()
    for data in league_data.values():
        all_gameweeks.update(data['gameweeks'])

    if not all_gameweeks:
        print("No gameweek data found")
        return

    max_gw = max(all_gameweeks)
    min_gw = min(all_gameweeks)

    # Check if any league has 50+ teams to determine column width
    has_large_league = any(
        data['team_count'] is not None and data['team_count'] >= 50
        for data in league_data.values()
    )
    team_col_width = 3 if has_large_league else 2

    # Determine if we should use multi-row format
    use_multirow = _should_use_multirow_format(max_gw)

    if use_multirow:
        # Multi-row format: header shows ones digits (0-9)
        zero = click.style("0", fg='cyan', dim=True)
        header_gw = f"GW  {zero}  1  2  3  4  5  6  7  8  9"
        print(f"{'League ID':<10} {'League Name':<25} {'👥':<{team_col_width}} {header_gw}")
    else:
        # Single-row format: header shows all gameweek numbers
        gw_numbers = " ".join(str(gw) for gw in range(min_gw, max_gw + 1))
        print(f"{'League ID':<10} {'League Name':<25} {'👥':<{team_col_width}} GW {gw_numbers}")

    print("-" * 80)

    for league_id in sorted(league_data.keys()):
        data = league_data[league_id]
        gameweeks_in_archive = data['gameweeks']
        team_count = data['team_count']
        league_name = data['league_name'] or 'Unknown'

        # Truncate league name if too long
        if len(league_name) > 23:
            league_name = league_name[:20] + "..."

        if team_count is None:
            team_count_str = '?'
        elif team_count >= 50:
            team_count_str = '50+'
        else:
            team_count_str = str(team_count)

        if use_multirow:
            # Multi-row format
            # Icon function for import table
            def import_icon_func(gw: int, gws: List[int]) -> str:
                # Get status from import_status
                if league_id in import_status and gw in import_status[league_id]:
                    return import_status[league_id][gw]
                # If not in backup, show x
                elif gw not in gws:
                    return click.style("x", bold=True)
                else:
                    # Shouldn't happen, but default to ?
                    return "?"

            # Build gameweek cells
            gw_cells = _build_gameweek_cells(gameweeks_in_archive, min_gw, max_gw, import_icon_func)

            # Format into multi-row strings
            gw_rows = _format_multirow_gameweeks(gw_cells, min_gw, max_gw)

            # Print first row with league info
            print(f"{league_id:<10} {league_name:<25} {team_count_str:<{team_col_width}}   {gw_rows[0]}")

            # Print continuation rows (empty league columns)
            league_info_spacing = " " * 10 + " " + " " * 25 + " " * team_col_width
            for gw_row in gw_rows[1:]:
                print(f"{league_info_spacing}   {gw_row}")
        else:
            # Single-row format (existing implementation)
            # Build gameweek display with status icons
            # Pad icons to match width of gameweek numbers
            gw_display = []
            for gw in range(min_gw, max_gw + 1):
                gw_width = len(str(gw))

                # Get status from import_status
                if league_id in import_status and gw in import_status[league_id]:
                    status = import_status[league_id][gw]
                    gw_display.append(f"{status:<{gw_width}}")
                # If not in backup, show x
                elif gw not in gameweeks_in_archive:
                    gw_display.append(click.style(f"{'x':<{gw_width}}", bold=True))
                else:
                    # Shouldn't happen, but default to ?
                    gw_display.append(f"{'?':<{gw_width}}")

            gw_string = " ".join(gw_display)
            print(f"{league_id:<10} {league_name:<25} {team_count_str:<{team_col_width}}     {gw_string}")

    print(f"\nLegend: ✓ = skipped (already exists), ↓ = imported, {click.style('x', bold=True)} = not in backup")


def format_chip_returns(chip_returns: Dict[str, List[Dict[str, Any]]]) -> str:
    """
    Format the chip returns section.

    Shows the points return for each chip used this gameweek,
    grouped by chip type.

    Args:
        chip_returns: Chip return data from analyze_chip_returns()

    Returns:
        str: Formatted chip returns section
    """
    output = "\n🎲 *CHIP HAPPENS*\n"

    # Track if any chips were used
    any_chips_used = False

    # Triple Captain
    if chip_returns['triple_captain']:
        any_chips_used = True
        output += "*Triple Captain* 🎩\n"
        for item in chip_returns['triple_captain']:
            output += f"  _{item['manager']}_ ({item['player']}): {item['points']} pts\n"

    # Bench Boost
    if chip_returns['bench_boost']:
        any_chips_used = True
        output += "*Bench Boost* 💪\n"
        for item in chip_returns['bench_boost']:
            output += f"  _{item['manager']}_: {item['points']} pts\n"

    # Wildcard
    if chip_returns['wildcard']:
        any_chips_used = True
        output += "*Wildcard* 🃏\n"
        for item in chip_returns['wildcard']:
            output += f"  _{item['manager']}_: {item['points']} pts from new players\n"

    # Free Hit
    if chip_returns['free_hit']:
        any_chips_used = True
        output += "*Free Hit* 🎯\n"
        for item in chip_returns['free_hit']:
            output += f"  _{item['manager']}_: {item['points']} pts from new players\n"

    # Return empty string if no chips were used
    if not any_chips_used:
        return ""

    return output


def format_chip_availability(chip_data: Dict[str, List[str]]) -> str:
    """
    Format the chip availability section.

    Args:
        chip_data: Mapping of chip pattern to list of manager names

    Returns:
        str: Formatted chip availability section
    """
    output = "\n🍟 *CHIP SHAPE*\n"

    for pattern, managers in chip_data.items():
        managers_str = ", ".join([f"_{manager}_" for manager in managers])

        # Special label for all chips available
        if pattern == 'BB, TC, WC, FH':
            output += f"All chips available:\n  {managers_str}\n"
        else:
            output += f"{pattern}:\n  {managers_str}\n"

    return output


def format_backups_list(backups: List[Dict[str, Any]], backups_dir: str) -> None:
    """
    Display list of backup archives.

    Args:
        backups: List of backup info dicts from storage.list_backups()
        backups_dir: Path to backups directory
    """
    print("📦 Backup Archives\n")

    if not backups:
        print(f"No backups found in {backups_dir}")
        return

    def format_size(size_bytes: int) -> str:
        """Format file size in human-readable format."""
        if size_bytes < 1024:
            return f"{size_bytes}B"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.0f}KB"
        else:
            return f"{size_bytes / (1024 * 1024):.1f}MB"

    # Display each backup
    for backup in backups:
        timestamp = backup['modified'].strftime('%Y-%m-%d %H:%M:%S')
        size_str = format_size(backup['size'])
        filename = click.style(backup['filename'], fg='cyan')
        print(f"{timestamp}  {size_str:>6}  {filename}")

    # Summary
    print(f"\n{len(backups)} backup{'s' if len(backups) != 1 else ''} found in {backups_dir}")

    # Usage note
    filename_placeholder = click.style('<filename>', fg='cyan')
    print(f"\nTo inspect a backup: lig describe {filename_placeholder}")
    print(f"To import from backup: lig import {filename_placeholder} [--dry-run]")


def format_sync_report(plan: Any, transfers: Any, mode: str, dry_run: bool,
                       fix_bootstraps: bool = False) -> None:
    """
    Display the result of lig sync, grouped by gameweek.

    Args:
        plan: sync.SyncPlan comparing local and remote files
        transfers: sync.Transfers chosen for this run
        mode: 'both', 'save' or 'load'
        dry_run: True if nothing was copied
        fix_bootstraps: True if differing bootstraps were checked for the right copy
    """
    all_paths = plan.local_only + plan.remote_only + plan.identical + plan.conflicts
    if not all_paths:
        print("No files to sync found locally or in S3")
        return

    # Cache files are grouped by gameweek, then config and write-ups by directory
    def group(path: str) -> tuple:
        top = path.split('/')[0]
        if top.startswith('gw'):
            return (0, int(top[2:]))
        return (1, top)

    def count(paths: List[str], key: tuple) -> int:
        return sum(1 for path in paths if group(path) == key)

    overwrite_arrow = '↑' if mode == 'save' else '↓'

    print("=" * 80)
    print(f"{'GW':<8} {'↑ Up':>6} {'↓ Down':>7} {'= Same':>7}  Differs")
    print("-" * 80)

    for key in sorted({group(path) for path in all_paths}):
        conflicts = []
        for path in plan.conflicts:
            if group(path) == key:
                name = path.split('/', 1)[1]
                if path in transfers.overwritten:
                    name = f"{name} {overwrite_arrow}"
                elif path in transfers.fixed:
                    name = f"{name} {'↑' if path in transfers.uploads else '↓'}"
                conflicts.append(click.style(name, fg='green' if path in transfers.fixed else 'yellow'))

        up = count(transfers.uploads, key)
        down = count(transfers.downloads, key)
        same = count(plan.identical, key)
        label = f"GW{key[1]}" if key[0] == 0 else key[1]
        print(f"{label:<8} {up:>6} {down:>7} {same:>7}  {', '.join(conflicts)}")

    print()
    print("Summary:")
    print(f"↑ {'Would upload' if dry_run else 'Uploaded'}: {len(transfers.uploads)} file(s)")
    print(f"↓ {'Would download' if dry_run else 'Downloaded'}: {len(transfers.downloads)} file(s)")
    print(f"= Identical: {len(plan.identical)} file(s)")

    if mode == 'save' and plan.remote_only:
        print(f"- Not downloaded: {len(plan.remote_only)} file(s) only in S3 (run 'lig sync load' to fetch them)")
    if mode == 'load' and plan.local_only:
        print(f"- Not uploaded: {len(plan.local_only)} file(s) only on this machine (run 'lig sync save' to upload them)")

    if transfers.overwritten:
        where = "S3" if mode == 'save' else "the local cache"
        verb = "Would overwrite" if dry_run else "Overwrote"
        print(click.style(f"! {verb} {len(transfers.overwritten)} file(s) in {where}", fg='yellow'))

    if transfers.fixed:
        gameweeks = ", ".join(path.split('/')[0].upper() for path in transfers.fixed)
        print(f"✓ {'Would fix' if dry_run else 'Fixed'} bootstraps with the copy that is right: {gameweeks}")
    unfixed = [path for path in transfers.skipped_conflicts if path.endswith('/bootstrap.json')]
    if unfixed and not fix_bootstraps:
        print(click.style(f"! {len(unfixed)} bootstrap(s) differ: run with --fix-bootstraps to keep the right copies",
                          fg='yellow'))

    if transfers.skipped_conflicts:
        print()
        print(click.style(
            f"! {len(transfers.skipped_conflicts)} file(s) differ between this machine and S3 "
            f"and were left unchanged.", fg='yellow'))
        print("  To keep the local copies: lig sync save --overwrite")
        print("  To keep the S3 copies:    lig sync load --overwrite")

    if dry_run:
        print("\nRun without --dry-run to sync")
