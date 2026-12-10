"""Tests for league_files.py, using invented managers and pytest's tmp_path."""

from __future__ import annotations

import pytest
from PIL import Image

from src import league_files, storage
from src.graphs.config import load_league_config

NAMES = ["Ada Example", "Bo Sample"]


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "get_data_dir", lambda: str(tmp_path))
    return tmp_path


def load(data_dir):
    return load_league_config(data_dir / "config", 1)


def test_new_file_loads(data_dir):
    league_files.create(1, 'The "Test" League', NAMES)

    config = load(data_dir)

    assert config.name == 'The "Test" League'
    assert [m.display_name for m in config.managers] == ["Ada", "Bo"]
    assert config.author is None


def test_add_missing_keeps_edits(data_dir):
    path = league_files.create(1, "Test", NAMES[:1])
    path.write_text(path.read_text().replace('# nicknames = []', 'nicknames = ["Countess"]  # mine'))

    assert league_files.add_missing(1, NAMES) == ["Bo Sample"]
    assert league_files.add_missing(1, NAMES) == []

    assert "# mine" in path.read_text()
    assert load(data_dir).managers[0].nicknames == ("Countess",)
    assert load(data_dir).managers[1].fpl_name == "Bo Sample"


def test_new_file_quotes_last_seasons_without_applying_it(data_dir):
    for label, name in (("2024-25", "Older"), ("2025-26", "Countess")):
        old = data_dir / label / "config" / "leagues"
        old.mkdir(parents=True)
        (old / "9.toml").write_text(f'[league]\nid = 9\n[[managers]]\ndisplay_name = "{name}"\n')

    path = league_files.create(1, "Test", NAMES)

    text = path.read_text()
    assert '#| display_name = "Countess"' in text and "Older" not in text
    assert [m.display_name for m in load(data_dir).managers] == ["Ada", "Bo"]


@pytest.mark.parametrize("name", NAMES)
def test_set_avatar(data_dir, name):
    league_files.create(1, "Test", NAMES)
    image = data_dir / "photo.jpg"
    Image.new("RGB", (4, 4), "red").save(image)

    target = league_files.set_avatar(1, name, image)

    by_name = {m.fpl_name: m.avatar_path for m in load(data_dir).managers}
    assert by_name[name] == target.resolve()
    assert [path for who, path in by_name.items() if who != name] == [None]


def test_find_manager_by_nickname(data_dir):
    path = league_files.create(1, "Test", NAMES)
    path.write_text(path.read_text().replace('# nicknames = []', 'nicknames = ["Countess"]', 1))

    assert league_files.find_manager(load(data_dir), "countess").fpl_name == "Ada Example"
    with pytest.raises(league_files.LeagueFileError):
        league_files.find_manager(load(data_dir), "nobody")
