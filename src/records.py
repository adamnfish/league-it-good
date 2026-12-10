"""
Records Module - The notes made for each league and gameweek

writeups/<league_id>/gw<N>.txt holds the notes `lig write` made. The following
week reads them back, so that it can follow up what happened. Records move with
the season, and are synced between machines.
"""

from pathlib import Path
from typing import Optional

from . import storage


def record_path(league_id: int, gameweek: int) -> Path:
    return Path(storage.get_data_dir()) / "writeups" / str(league_id) / f"gw{gameweek}.txt"


def load_record(league_id: int, gameweek: int) -> Optional[str]:
    path = record_path(league_id, gameweek)
    return path.read_text(encoding="utf-8") if path.is_file() else None


def save_record(text: str, league_id: int, gameweek: int) -> Path:
    path = record_path(league_id, gameweek)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip() + "\n", encoding="utf-8")
    return path
