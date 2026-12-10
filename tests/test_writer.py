"""Tests for writer.py and `lig write`, with a fake in place of the claude command."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime

import pytest
import requests
from click.testing import CliRunner

from src import fpl, main, records, storage, writeup, writer


class FakeClaude:
    """Stands in for subprocess.run."""

    def __init__(self, stdout: str, returncode: int = 0):
        self.stdout = stdout
        self.returncode = returncode
        self.calls: list = []

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, self.returncode, self.stdout, "")


def reply(text: str, is_error: bool = False) -> str:
    return json.dumps({"result": text, "is_error": is_error})


@pytest.fixture
def claude(monkeypatch):
    fake = FakeClaude(reply("A draft.\n"))
    monkeypatch.setattr(writer.subprocess, "run", fake)
    return fake


def test_notes_is_isolated_and_uses_the_subscription(claude, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")

    assert writer.write_notes("the briefing", "opus") == "A draft."

    command, kwargs = claude.calls[0]
    assert kwargs["input"] == "the briefing"
    assert "ANTHROPIC_API_KEY" not in kwargs["env"]
    assert command[command.index("--tools") + 1] == ""
    assert "--safe-mode" in command


@pytest.mark.parametrize("stdout, returncode", [
    (reply("Usage limit reached", is_error=True), 1),
    (reply(""), 0),
    ("not json", 1),
])
def test_notes_reports_failures(claude, stdout, returncode):
    claude.stdout, claude.returncode = stdout, returncode

    with pytest.raises(writer.WriterError):
        writer.write_notes("the briefing", "opus")


def test_missing_command(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(writer.subprocess, "run", missing)

    with pytest.raises(writer.WriterError, match="wasn't found"):
        writer.write_notes("the briefing", "opus")


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "get_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(writeup, "build", lambda league_id, gameweek, notes: "the briefing")
    monkeypatch.setattr(writeup, "next_deadline", lambda: None)
    return tmp_path


def invoke(*args: str):
    return CliRunner().invoke(main.cli, ["write", "-l", "1", "-g", "2", *args])


def test_write_saves_the_notes_as_the_record(data_dir, claude):
    result = invoke()

    assert result.exit_code == 0, result.output
    assert "A draft." in result.output
    assert records.load_record(1, 2) == "A draft.\n"


def test_write_keeps_an_existing_record(data_dir, claude):
    records.save_record("Earlier notes", 1, 2)

    result = invoke()

    assert result.exit_code == 0, result.output
    assert "Earlier notes" in result.output
    assert "lig write -l 1 -g 2 --regenerate" in result.output
    assert records.load_record(1, 2) == "Earlier notes\n"
    assert claude.calls == []

    assert invoke("--regenerate").exit_code == 0
    assert records.load_record(1, 2) == "A draft.\n"


@pytest.mark.parametrize("current_gameweek, league_file_kept", [(2, False), (3, True)])
def test_refetch_downloads_each_file_once(data_dir, monkeypatch, current_gameweek, league_file_kept):
    bootstrap = {"events": [{"id": current_gameweek, "is_current": True}]}
    monkeypatch.setattr(fpl, "_request_bootstrap", lambda: bootstrap)
    monkeypatch.setattr(fpl, "_refetch_dir", None)
    live = storage.get_cache_path(2, "live")
    league = storage.get_cache_path(2, "league", league_id=1)
    earlier = storage.get_cache_path(1, "live")
    for path in (live, league, earlier):
        storage.save_to_cache({"cached": True}, path)

    fpl.refetch(2)

    assert fpl._load_cached(live) is None
    assert fpl._load_cached(live) == {"cached": True}
    assert (fpl._load_cached(league) is not None) == league_file_kept
    assert fpl._load_cached(earlier) == {"cached": True}


def test_dry_run_calls_nothing(data_dir, claude):
    result = invoke("--dry-run")

    assert result.exit_code == 0, result.output
    assert claude.calls == []
    assert records.load_record(1, 2) is None
    assert (data_dir / "summaries" / "league_1_gw2_briefing.txt").read_text() == "the briefing"


def test_write_appends_the_deadline(data_dir, claude, monkeypatch):
    monkeypatch.setattr(writeup, "next_deadline", lambda: "Next deadline: soon")

    assert invoke().exit_code == 0
    assert records.load_record(1, 2) == "A draft.\n\nNext deadline: soon\n"
    assert writeup._without_deadline(records.load_record(1, 2)) == "A draft.\n"


@pytest.mark.parametrize("now, expected", [
    ("2026-08-01T00:00:00", "Next deadline: gameweek 1, Friday 21 August at 18:30 (UK time)"),
    ("2026-08-22T00:00:00", "Next deadline: gameweek 2, Saturday 28 November at 11:00 (UK time)"),
    ("2026-12-01T00:00:00", None),
])
def test_next_deadline_is_the_first_one_still_to_come(tmp_path, monkeypatch, now, expected):
    monkeypatch.setattr(storage, "get_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(fpl, "_request_bootstrap", lambda: {"events": [
        {"id": 2, "deadline_time": "2026-11-28T11:00:00Z"},
        {"id": 1, "deadline_time": "2026-08-21T17:30:00Z"},
    ]})

    assert writeup.next_deadline(datetime.fromisoformat(now + "+00:00")) == expected


def test_no_deadline_when_fpl_cannot_be_reached(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "get_data_dir", lambda: str(tmp_path))
    def unreachable():
        raise requests.exceptions.ConnectionError

    monkeypatch.setattr(fpl, "_request_bootstrap", unreachable)

    assert writeup.next_deadline() is None
