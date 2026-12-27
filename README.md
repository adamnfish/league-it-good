# League it Good

A Python tool for generating comprehensive Fantasy Premier League gameweek summaries and statistics.

## Features

- Fetches data from the official FPL API
- Generates detailed gameweek summaries with:
  - League standings with position changes
  - Chip usage overview
  - Captain analysis with triple captain indicators
  - Positional performance breakdown
  - Bench points tracking with bench boost highlights
  - Best differential picks
  - Transfer analysis with wildcard indicators (requires previous gameweek data)
- Season-long statistics (`lig stats`) across all cached gameweeks:
  - Most gameweek wins
  - Best positional scores (defence / midfield / attack)
  - Highest points left on the bench
  - Best chip returns
  - Most points spent on transfer hits
- Visual charts (`lig graphs`) rendered as PNGs:
  - Weekly scores, league position, and cumulative points across the season
  - Wins/losses, bench points, transfer costs, positional and consistency breakdowns
  - Per-chip return charts
- Chip deep dives (`lig chip-analysis`) rendered as PNGs:
  - Each manager's form against the league average either side of their Wildcard
  - How each manager's Free Hit week compared with their average around it
- Administrative tools:
  - League cache management
  - Skipped section notifications
- Caches API responses to minimize requests
- Outputs WhatsApp-ready formatted text

## Setup

This project uses [uv](https://docs.astral.sh/uv/) for dependency and
environment management, and needs Python 3.11 or newer.

The toolchain is pinned in `mise.toml` and `.python-version`, so if you use
[mise](https://mise.jdx.dev/) both Python 3.13 and uv are provisioned for you:

```bash
mise install
```

Otherwise install uv 0.11 or newer yourself, and make sure Python 3.13 is
available. Then:

```bash
uv sync
```

That creates `.venv`, installs the project and its dependencies from
`uv.lock`, and makes the `lig` and `league-it-good` commands available.

Run commands either through uv:

```bash
uv run lig --help
```

Or activate the virtual environment first:

```bash
source .venv/bin/activate
lig --help
```

### Development

`uv sync` installs the `dev` dependency group (pytest) by default. Run the
test suite with:

```bash
uv run pytest
```

To add or remove a dependency, use `uv add <package>` or `uv remove <package>`
rather than editing `pyproject.toml` by hand. This keeps `uv.lock` in step.
Commit the updated `uv.lock` alongside the `pyproject.toml` change.

## Usage

```bash
# Generate gameweek summary
lig gen --league-id YOUR_LEAGUE_ID --gameweek 1

# Or use the full name
league-it-good gen --league-id YOUR_LEAGUE_ID --gameweek 1

# Fetch and cache data for a gameweek (a single league, or all cached leagues with --all)
lig fetch --league-id YOUR_LEAGUE_ID --gameweek 1

# Season-long aggregate statistics across cached gameweeks
lig stats --league-id YOUR_LEAGUE_ID

# List cached leagues and their available gameweeks
lig leagues

# Show help
lig --help
```

### Graphs

`lig graphs` renders a folder of PNG charts (cover-sheet legend, weekly
scores, league position, cumulative points, global standing, wins/losses,
bench points, transfer costs, positional breakdown, consistency, and one
chart per chip) for a league. Output goes to
`~/.fpl-tools/graphs/<league-id>/`. The global standing chart places every
manager on the worldwide field as a percentile (with top 25/50/75% reference
lines), so you can see where the league sits among all FPL players.

Each league needs a small TOML config holding display names and per-manager
colours. Bootstrap one from cached data:

```bash
# Writes ~/.fpl-tools/config/leagues/YOUR_LEAGUE_ID.toml
lig graphs-config -l YOUR_LEAGUE_ID
```

Open the file and edit `display_name`, `colour`, and (optionally)
`avatar` for each manager. Avatars are local PNG files placed at
`~/.fpl-tools/config/avatars/<name>.png` and referenced as
`avatar = "avatars/<name>.png"` in the TOML. Managers without an avatar
fall back to a coloured circle with their initials.

Then render:

```bash
# All charts (the default)
lig graphs -l YOUR_LEAGUE_ID

# Just one chart — see `lig graphs --list` for available names
lig graphs -l YOUR_LEAGUE_ID --chart cumulative_points

# Restrict to a gameweek range
lig graphs -l YOUR_LEAGUE_ID -g 1-20
```

Charts read only from `~/.fpl-tools/cache/` — populate it with `lig fetch`
or `lig gen` first.

### Chip analysis

`lig chip-analysis` draws a deep-dive chart for each use of a chip. Chips come
twice a season, so you choose which one by number: Wildcard 1 is played in
GW2–19 and Wildcard 2 in GW20–38, and the same for the Free Hit (the windows
come from FPL's data).

```bash
# One chart per manager who played Wildcard 1
lig chip-analysis wildcard 1 -l YOUR_LEAGUE_ID

# Compare 6 gameweeks either side instead of 4 (6 is the most)
lig chip-analysis wildcard 2 -l YOUR_LEAGUE_ID --window 6

# One chart per manager who played Free Hit 1
lig chip-analysis freehit 1 -l YOUR_LEAGUE_ID
```

Each chart plots the manager's weekly score (after hits) against the league
average, so gameweeks that score unusually high or low across the league
(doubles, blanks) don't skew things, with the league's lowest-to-highest
scores as a band behind. Weeks in which they played another chip are marked,
and left out of the averages. The command warns about uncached gameweeks
inside a window and about weeks left out for other chips, rather than
putting notes on the charts. Output goes to
`~/.fpl-tools/graphs/<league-id>/chip-analysis/`, using the same league
config as `lig graphs`.

**Wildcard.** The Wildcard week is the manager's avatar, and a step shows
their average before and after it; the headline is the change in points per
week. The chart covers the window's gameweeks after the Wildcard, and the same
number before it, so the comparison stays balanced. If the gameweeks after run
out (a recent Wildcard has only the gameweeks fetched since), the weeks before
are cut to match. An early Wildcard has fewer weeks before it (a GW2 Wildcard
has only GW1), but still gets the full window after. The command says when
either happens. A Wildcard played late in its window needs gameweeks after the
window ends, so run this a few weeks after the window closes.

**Free Hit.** A Free Hit lasts one week, so the question is whether that week
stood out. The chart compares the Free Hit week's score with the manager's
average over the weeks either side of it (4 by default, `--window` up to 6).
The score line runs through those weeks and skips the Free Hit; the average is
a short line across the Free Hit week, with a dotted line up (green) or down
(red) to the manager's avatar at their Free Hit score. The headline is the
difference in points, with where the Free Hit ranked among those weeks
("2nd best of 7 weeks"). The weeks either side are pooled into one average, so
they needn't balance: a Free Hit in the latest fetched week is compared with
the weeks before it, and the command says to run it again later for the weeks
after.

### Write-up notes

`lig write` gives you notes to write your league's weekly message from: the
winner and wooden spoon with their records and margins, how the captains went,
the table, the best stories from each squad, how managers' clubs did, notable
Premier League results and the next deadline.

Set each manager's `team` in the league file to get the club section. The
Premier League table and form are worked out from FPL's results, so they don't
show points deductions. Rivalries are listed in `src/football.py`. It needs
[Claude Code](https://claude.com/claude-code) installed and logged in, and uses
your Claude subscription.

```bash
lig write -l <league-id> -g 14
lig write -l <league-id> -g 14 --note "Manager sacked on Sunday"   # Add your own colour
lig write -l <league-id> -g 14 --dry-run                           # See what Claude is given
lig write -l <league-id> -g 14 --regenerate                        # Make the notes again from the cache
lig write -l <league-id> -g 14 --regenerate --refetch              # Download first, then make them
```

The facts are worked out from FPL data and saved to
`~/.fpl-tools/summaries/league_<id>_gw<N>_briefing.txt`. Claude is given them
with `src/notes_guide.md`, and can't search the web or use any other tools.
The deadline is not written by Claude: it is added from what FPL is publishing
at the time, and left out if FPL can't be reached.

The notes are saved to `~/.fpl-tools/writeups/<league-id>/gw<N>.txt`. Running
`lig write` again shows them, until you pass `--regenerate`. The next gameweek
reads to follow up what happened. Check them before relying on
them, as Claude can get details wrong. Run `lig config edit` first, to say
which manager you are.

### League files

Each league can have a file at `~/.fpl-tools/config/leagues/<league-id>.toml`,
used by `lig graphs` and `lig write`. As well as display names, colours and
avatars, it holds nicknames, the Premier League team each manager supports,
notes, the league's tone and which manager is you. See
`src/graphs/example_config.toml`.

```bash
lig config edit -l <league-id>                    # Open it, creating it if needed
lig config show -l <league-id>                    # See what it says
lig config avatar -l <league-id> Smithy me.jpg    # Set an avatar from any image
```

`lig config edit` also adds anyone who has joined the league.

League files are set up afresh each season, as FPL gives leagues and managers
new IDs. A new file ends with last season's files as comments, to copy from.
Their avatars are in `~/.fpl-tools/<season>/config/avatars/`, and can be set
again with `lig config avatar`.

### Syncing backups to S3

`lig sync` keeps the cache, `config/` (league files and avatars) and
`writeups/` in step with an S3 bucket, so several machines can share the same
data. `lig export` and `lig import` carry the same files.

Deploy the bucket and IAM role once:

```bash
aws cloudformation deploy \
  --stack-name league-it-good-backups \
  --template-file cloudformation/league-it-good-backups.yaml \
  --capabilities CAPABILITY_NAMED_IAM

aws cloudformation describe-stacks --stack-name league-it-good-backups \
  --query 'Stacks[0].Outputs'
```

The outputs give the bucket name, the role ARN, and a link for switching to
the role in the AWS console. Add a profile that assumes the role to
`~/.aws/config`:

```ini
[profile lig]
role_arn = arn:aws:iam::123456789012:role/lig-backup-sync
source_profile = default
```

The source profile's user or role needs permission to call `sts:AssumeRole`
on `lig-backup-sync`.

Give the profile and bucket as options (`--profile`, `--bucket`) or
environment variables:

```bash
export LIG_AWS_PROFILE=lig
export LIG_S3_BUCKET=<bucket name from the stack outputs>

lig sync --dry-run    # Preview
lig sync              # Copy files missing on either side
lig sync save         # Upload only
lig sync load         # Download only
```

Files are stored under `<season>/` in the bucket, in `cache/`, `config/` and
`writeups/`. The season defaults to
the season held in the local cache. When the cache is empty, give it with
`--season` or `LIG_SEASON` (e.g. `2026-27`). A season that doesn't match the
cache is an error.

Sync never deletes files. A file that exists on both sides with different
contents is listed in the report and left unchanged. To replace these files,
give a direction:

- `lig sync save --overwrite` replaces the S3 copies with the local ones. The
  bucket keeps previous versions for 90 days.
- `lig sync load --overwrite` replaces the local copies with the S3 ones,
  after writing a `pre-sync-*.zip` backup to the backups directory.

### Seasons

The cache holds one FPL season at a time. The season comes from the cached
bootstrap data, and `lig leagues` shows it at the top right of its table.

```bash
lig season    # Show the cached season
```

Commands that write to the cache (`fetch`, `gen`, `graphs`, `import`, `sync`)
stop with an error if the new data is from a different season. An empty cache
takes whatever season the FPL API is serving.

When a new season begins, move the old season's data aside:

```bash
lig season start-new-season --dry-run    # Preview
lig season start-new-season
```

This moves `cache`, `summaries`, `graphs`, `backups`, `exports`, `config` and
`writeups` into `~/.fpl-tools/<season>/`.

## Output

### Gameweek Summaries
The script generates:
- Console output with the formatted summary
- A saved file in `~/.fpl-tools/summaries/` directory
- Cached API responses in `~/.fpl-tools/cache/` for faster subsequent runs

### Graphs
- PNG charts written to `~/.fpl-tools/graphs/<league-id>/`
- Chip analysis charts written to `~/.fpl-tools/graphs/<league-id>/chip-analysis/`
- League configs at `~/.fpl-tools/config/leagues/<league-id>.toml`
- Avatars at `~/.fpl-tools/config/avatars/<name>.png`

### Administrative Commands
- `leagues` shows a comprehensive table of cached league data including:
  - League IDs and names
  - Number of teams in each league
  - Available gameweeks with missing weeks highlighted
