"""
League Files Module - Per-league config files

Creates and updates config/leagues/<league_id>.toml. The files are edited by
hand, so changes are made to the text, keeping the user's comments and layout.
Reading and validating them is graphs/config.py's job.
"""

import json
import re
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image

from . import season, storage
from .graphs.config import LeagueConfig, ManagerConfig

# Keep in sync with graphs/example_config.toml.
COLOURS = (
    "#e63946", "#457b9d", "#2a9d8f", "#e9c46a",
    "#f4a261", "#a8dadc", "#c77dff", "#06d6a0",
    "#ef476f", "#ffd166", "#118ab2", "#8ecae6",
)

_MANAGER_HEADER = re.compile(r"^\s*\[\[managers\]\]\s*(#.*)?$")


class LeagueFileError(Exception):
    """A league file can't be changed as asked."""


def league_file_path(league_id: int) -> Path:
    return Path(storage.get_config_dir()) / "leagues" / f"{league_id}.toml"


def _toml(value: Any) -> str:
    # JSON strings and arrays of strings are valid TOML
    return json.dumps(value, ensure_ascii=False)


def _read_toml(path: Path) -> Dict[str, Any]:
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise LeagueFileError(f"Failed to read {path}: {e}") from e


def previous_season_files() -> List[Path]:
    """
    The league files of the most recent earlier season that has any.

    League and manager IDs change every season, and managers can change their
    names, so nothing is copied across automatically.
    """
    data_dir = Path(storage.get_data_dir())
    if not data_dir.is_dir():
        return []
    seasons = sorted((p for p in data_dir.iterdir() if season.is_season_label(p.name)), reverse=True)
    for season_dir in seasons:
        files = sorted((season_dir / "config" / "leagues").glob("*.toml"))
        if files:
            return files
    return []


def _reference_lines(files: List[Path]) -> List[str]:
    # "#|" so that set_avatar can't mistake a copied line for one of this file's
    lines: List[str] = []
    for path in files:
        lines.append(f"#| ---- For reference: {path} ----")
        lines.extend(f"#| {line}" for line in path.read_text(encoding="utf-8").splitlines())
        lines.append("")
    return lines


def _manager_block(fpl_name: str, index: int) -> List[str]:
    display_name = fpl_name.split()[0] if fpl_name else f"Manager{index + 1}"
    return [
        "[[managers]]",
        f"fpl_name = {_toml(fpl_name)}",
        f"display_name = {_toml(display_name)}",
        f"colour = {_toml(COLOURS[index % len(COLOURS)])}",
        f'# avatar = "avatars/{slug(fpl_name)}.png"',
        "# nicknames = []",
        '# team = ""',
        '# notes = ""',
        "",
    ]


def create(league_id: int, league_name: str, fpl_names: List[str], path: Optional[Path] = None) -> Path:
    """
    Write a new league file with an entry per manager.

    Last season's files are added at the end as comments, to copy from.

    Args:
        league_id: FPL league ID
        league_name: League name from the FPL API
        fpl_names: Managers' names from the FPL API
        path: Where to write, by default the league's file in the config directory

    Returns:
        Path: The file written
    """
    path = path or league_file_path(league_id)
    lines = [
        "# League config, used by `lig graphs` and `lig write`.",
        "",
        "[league]",
        f"id = {league_id}",
        f"name = {_toml(league_name)}",
        "# Your own FPL name: write-ups are written as you",
        '# author = ""',
        "# How write-ups should feel for this league",
        '# tone = ""',
        "# Running jokes and background for write-ups",
        '# notes = ""',
        "",
    ]
    for i, fpl_name in enumerate(fpl_names):
        lines.extend(_manager_block(fpl_name, i))
    lines.extend(_reference_lines(previous_season_files()))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def add_missing(league_id: int, fpl_names: List[str]) -> List[str]:
    """
    Append entries for managers the league file doesn't have yet.

    Args:
        league_id: FPL league ID
        fpl_names: Managers' names from the FPL API

    Returns:
        list: The names added
    """
    path = league_file_path(league_id)
    existing = {m.get("fpl_name") for m in _read_toml(path).get("managers", [])}
    missing = [name for name in fpl_names if name not in existing]
    if not missing:
        return []
    lines: List[str] = []
    for i, name in enumerate(missing, start=len(existing)):
        lines.extend(_manager_block(name, i))
    text = path.read_text(encoding="utf-8").rstrip("\n")
    path.write_text(text + "\n\n" + "\n".join(lines), encoding="utf-8")
    return missing


def slug(name: str) -> str:
    return re.sub(r"[^\w]+", "_", name.lower()).strip("_") or "manager"


def find_manager(config: LeagueConfig, query: str) -> ManagerConfig:
    """
    Find one manager by FPL name, display name or nickname, ignoring case.

    Raises:
        LeagueFileError: If no manager, or more than one, matches
    """
    wanted = query.casefold()
    matches = [
        m for m in config.managers
        if wanted in (n.casefold() for n in (m.fpl_name, m.display_name, *m.nicknames))
    ]
    if len(matches) != 1:
        names = ", ".join(m.fpl_name for m in (matches or config.managers))
        problem = "matches more than one manager" if matches else "matches no manager"
        raise LeagueFileError(f"'{query}' {problem}: {names}")
    return matches[0]


def set_avatar(league_id: int, fpl_name: str, image: Path) -> Path:
    """
    Copy an image into the avatars directory and point the manager's entry at it.

    Args:
        league_id: FPL league ID
        fpl_name: Manager's name, as in the league file
        image: Any image Pillow can read

    Returns:
        Path: The avatar written
    """
    relative = f"avatars/{slug(fpl_name)}.png"
    target = Path(storage.get_config_dir()) / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with Image.open(image) as source:
            source.convert("RGBA").save(target, "PNG")
    except OSError as e:
        raise LeagueFileError(f"Can't read {image} as an image: {e}") from e

    path = league_file_path(league_id)
    lines = path.read_text(encoding="utf-8").split("\n")
    starts = [i for i, line in enumerate(lines) if _MANAGER_HEADER.match(line)]
    for start, end in zip(starts, starts[1:] + [len(lines)]):
        block = tomllib.loads("\n".join(lines[start:end]))["managers"][0]
        if block.get("fpl_name") != fpl_name:
            continue
        new_line = f"avatar = {_toml(relative)}"
        for i in range(start, end):
            if re.match(r"^\s*(#\s*)?avatar\s*=", lines[i]):
                lines[i] = new_line
                break
        else:
            lines.insert(start + 1, new_line)
        path.write_text("\n".join(lines), encoding="utf-8")
        return target
    raise LeagueFileError(f"No entry for {fpl_name} in {path}")
