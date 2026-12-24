"""
Tests for sync.py

S3 is replaced by an in-memory fake client and the data directory by pytest's
tmp_path, so no AWS account or real cache is needed.

Run with: uv run pytest tests/test_sync.py -v
"""

from __future__ import annotations

import hashlib
import io
import json

import pytest
from click.testing import CliRunner

from src import main, storage, sync

BUCKET = "test-bucket"
SEASON = "2026-27"


class FakeS3:
    """The parts of the boto3 S3 client that sync uses, backed by a dict of key to bytes."""

    def __init__(self, objects: dict | None = None, etags: dict | None = None):
        self.objects = dict(objects or {})
        self.etags = dict(etags or {})
        self.puts: list[str] = []

    def get_paginator(self, name: str):
        assert name == "list_objects_v2"
        return self

    def paginate(self, Bucket: str, Prefix: str):
        assert Bucket == BUCKET
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        # Split into two pages so the tests cover paging
        middle = len(keys) // 2
        for page_keys in (keys[:middle], keys[middle:]):
            if page_keys:
                yield {"Contents": [{"Key": k, "ETag": f'"{self._etag(k)}"'} for k in page_keys]}
            else:
                yield {}

    def _etag(self, key: str) -> str:
        return self.etags.get(key) or hashlib.md5(self.objects[key]).hexdigest()

    def get_object(self, Bucket: str, Key: str) -> dict:
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        self.objects[Key] = Body
        self.puts.append(Key)


def content(value) -> bytes:
    return json.dumps(value, indent=2).encode()


def remote_key(path: str) -> str:
    return f"{SEASON}/cache/{path}"


LOCAL_ONLY = "gw1/league_1.json"
REMOTE_ONLY = "gw2/league_1.json"
IDENTICAL = "gw1/bootstrap.json"
CONFLICT = "gw1/manager_1.json"

LOCAL_VERSION = content({"entry_history": {"points": 50}})
REMOTE_VERSION = content({"entry_history": {"points": 52}})


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "get_data_dir", lambda: str(tmp_path))
    return tmp_path


def write_local(data_dir, path: str, data: bytes) -> None:
    full_path = data_dir / "cache" / path
    full_path.parent.mkdir(parents=True, exist_ok=True)
    full_path.write_bytes(data)


def read_local(data_dir, path: str) -> bytes | None:
    full_path = data_dir / "cache" / path
    return full_path.read_bytes() if full_path.exists() else None


@pytest.fixture
def client(data_dir) -> FakeS3:
    """A local cache and bucket with one file in each state."""
    write_local(data_dir, LOCAL_ONLY, content({"league": {"name": "Local"}}))
    write_local(data_dir, IDENTICAL, content({"events": []}))
    write_local(data_dir, CONFLICT, LOCAL_VERSION)
    return FakeS3({
        remote_key(REMOTE_ONLY): content({"league": {"name": "Remote"}}),
        remote_key(IDENTICAL): content({"events": []}),
        remote_key(CONFLICT): REMOTE_VERSION,
    })


def run_sync(client: FakeS3, mode: str, overwrite: bool = False) -> sync.Transfers:
    plan = sync.plan_sync(sync.scan_local_cache(), sync.scan_remote(client, BUCKET, SEASON))
    transfers = sync.select_transfers(plan, mode, overwrite)
    sync.execute_transfers(client, BUCKET, SEASON, transfers)
    return transfers


def test_plan_sync_classifies_each_file():
    local = {"gw1/a.json": "1", "gw1/same.json": "2", "gw1/diff.json": "3"}
    remote = {"gw2/b.json": "4", "gw1/same.json": "2", "gw1/diff.json": "5"}

    plan = sync.plan_sync(local, remote)

    assert plan == sync.SyncPlan(
        local_only=["gw1/a.json"],
        remote_only=["gw2/b.json"],
        identical=["gw1/same.json"],
        conflicts=["gw1/diff.json"],
    )


def test_scan_local_cache_only_reads_gameweek_json(data_dir):
    data = content({"league": {"name": "Test"}})
    write_local(data_dir, "gw1/league_1.json", data)
    write_local(data_dir, "gw1/notes.txt", b"notes")
    write_local(data_dir, "gw12/gw12.temp/league_1.json", data)
    write_local(data_dir, "gwx/league_1.json", data)
    write_local(data_dir, "other/league_1.json", data)

    assert sync.scan_local_cache() == {"gw1/league_1.json": hashlib.md5(data).hexdigest()}


def test_scan_local_cache_without_cache_dir(data_dir):
    assert sync.scan_local_cache() == {}


def test_scan_remote_only_reads_this_seasons_cache():
    data = content({"events": []})
    client = FakeS3({
        remote_key("gw1/bootstrap.json"): data,
        "2025-26/cache/gw1/bootstrap.json": data,
        f"{SEASON}/other/1.toml": b"[league]",
        f"{SEASON}/config/.hidden": b"no",
        f"{SEASON}/config/../escape": b"no",
        remote_key("gw1/nested/bootstrap.json"): data,
    })

    assert sync.scan_remote(client, BUCKET, SEASON) == {"gw1/bootstrap.json": hashlib.md5(data).hexdigest()}


def test_scan_remote_hashes_multipart_objects():
    data = content({"events": []})
    client = FakeS3({remote_key("gw1/bootstrap.json"): data},
                    etags={remote_key("gw1/bootstrap.json"): "0123abcd-2"})

    assert sync.scan_remote(client, BUCKET, SEASON) == {"gw1/bootstrap.json": hashlib.md5(data).hexdigest()}


def test_both_copies_missing_files_and_leaves_conflicts(data_dir, client):
    transfers = run_sync(client, "both")

    assert remote_key(LOCAL_ONLY) in client.objects
    assert read_local(data_dir, REMOTE_ONLY) == client.objects[remote_key(REMOTE_ONLY)]
    assert read_local(data_dir, CONFLICT) == LOCAL_VERSION
    assert client.objects[remote_key(CONFLICT)] == REMOTE_VERSION
    assert transfers.skipped_conflicts == [CONFLICT]
    assert client.puts == [remote_key(LOCAL_ONLY)]


def test_save_only_uploads(data_dir, client):
    run_sync(client, "save")

    assert remote_key(LOCAL_ONLY) in client.objects
    assert read_local(data_dir, REMOTE_ONLY) is None
    assert client.objects[remote_key(CONFLICT)] == REMOTE_VERSION


def test_load_only_downloads(data_dir, client):
    run_sync(client, "load")

    assert remote_key(LOCAL_ONLY) not in client.objects
    assert read_local(data_dir, REMOTE_ONLY) is not None
    assert read_local(data_dir, CONFLICT) == LOCAL_VERSION


def test_save_overwrite_replaces_remote_conflicts(data_dir, client):
    transfers = run_sync(client, "save", overwrite=True)

    assert client.objects[remote_key(CONFLICT)] == LOCAL_VERSION
    assert read_local(data_dir, CONFLICT) == LOCAL_VERSION
    assert transfers.overwritten == [CONFLICT]
    assert transfers.skipped_conflicts == []


def test_load_overwrite_replaces_local_conflicts(data_dir, client):
    run_sync(client, "load", overwrite=True)

    assert read_local(data_dir, CONFLICT) == REMOTE_VERSION
    assert client.objects[remote_key(CONFLICT)] == REMOTE_VERSION
    assert client.puts == []


def test_overwrite_needs_a_direction():
    with pytest.raises(ValueError):
        sync.select_transfers(sync.SyncPlan(), "both", overwrite=True)


def test_download_leaves_no_temporary_files(data_dir, client):
    run_sync(client, "load", overwrite=True)

    assert sorted(p.name for p in (data_dir / "cache" / "gw1").iterdir()) == [
        "bootstrap.json", "league_1.json", "manager_1.json",
    ]


def test_user_files_sync_both_ways(data_dir):
    local = data_dir / "config" / "leagues" / "1.toml"
    local.parent.mkdir(parents=True)
    local.write_bytes(b"[league]")
    (local.parent / ".1.toml.swp").write_bytes(b"swap")
    client = FakeS3({f"{SEASON}/writeups/1/gw1.txt": b"Hello"})
    plan = sync.plan_sync(sync.scan_local(), sync.scan_remote(client, BUCKET, SEASON))

    sync.execute_transfers(client, BUCKET, SEASON, sync.select_transfers(plan, "both"))

    assert client.puts == [f"{SEASON}/config/leagues/1.toml"]
    assert (data_dir / "writeups" / "1" / "gw1.txt").read_bytes() == b"Hello"


def test_export_and_import_carry_user_files(data_dir):
    write_local(data_dir, "gw1/league_1.json", content({"league": {"name": "Test"}}))
    record = data_dir / "writeups" / "1" / "gw1.txt"
    record.parent.mkdir(parents=True)
    record.write_text("original")
    archive = storage.export_backup(str(data_dir / "backup.zip"))

    record.write_text("edited")
    assert storage.import_backup(archive)["user_files"] == []
    assert record.read_text() == "edited"

    record.unlink()
    assert storage.import_backup(archive)["user_files"] == ["writeups/1/gw1.txt"]
    assert record.read_text() == "original"


def invoke(*args: str):
    return CliRunner().invoke(main.cli, ["sync", *args, "--profile", "test", "--bucket", BUCKET, "--season", SEASON])


def test_cli_rejects_overwrite_without_mode():
    result = invoke("--overwrite")

    assert result.exit_code == 2
    assert "direction" in result.output


def test_cli_needs_a_season_for_an_empty_cache(data_dir):
    result = CliRunner().invoke(main.cli, ["sync", "--profile", "test", "--bucket", BUCKET],
                                env={"LIG_SEASON": None})

    assert result.exit_code == 2
    assert "--season" in result.output


def test_cli_rejects_season_that_does_not_match_the_cache(data_dir, monkeypatch):
    write_local(data_dir, "gw1/bootstrap.json", content({"events": [{"id": 1, "deadline_time": "2025-08-15T17:30:00Z"}]}))
    monkeypatch.setattr(sync, "make_client", lambda profile: FakeS3())

    result = invoke()

    assert result.exit_code == 1
    assert "2025-26" in result.output


def test_cli_dry_run_changes_nothing(data_dir, client, monkeypatch):
    monkeypatch.setattr(sync, "make_client", lambda profile: client)

    result = invoke("--dry-run")

    assert result.exit_code == 0, result.output
    assert client.puts == []
    assert read_local(data_dir, REMOTE_ONLY) is None


def test_cli_load_overwrite_creates_safety_backup(data_dir, client, monkeypatch):
    monkeypatch.setattr(sync, "make_client", lambda profile: client)

    result = invoke("load", "--overwrite")

    assert result.exit_code == 0, result.output
    assert len(list((data_dir / "backups").glob("pre-sync-*.zip"))) == 1
    assert read_local(data_dir, CONFLICT) == REMOTE_VERSION


def bootstrap(current: int) -> bytes:
    """A bootstrap fetched while the given gameweek was current."""
    return content({"events": [{"id": gw, "is_current": gw == current} for gw in range(1, 4)]})


RIGHT = bootstrap(2)
WRONG = bootstrap(3)
BOOTSTRAP = "gw2/bootstrap.json"


def test_is_correct_bootstrap():
    assert storage.is_correct_bootstrap(RIGHT, 2)
    assert not storage.is_correct_bootstrap(WRONG, 2)
    assert not storage.is_correct_bootstrap(b"not json", 2)


@pytest.mark.parametrize("local, remote, direction", [
    (RIGHT, WRONG, "upload"),
    (WRONG, RIGHT, "download"),
    (WRONG, bootstrap(1), None),
    (RIGHT, content({"events": [{"id": 2, "is_current": True}], "total_players": 1}), None),
])
def test_bootstrap_fix_direction(local, remote, direction):
    assert sync.bootstrap_fix_direction(BOOTSTRAP, local, remote) == direction


def run_fix(remote: bytes, mode: str, overwrite: bool = False):
    client = FakeS3({remote_key(BOOTSTRAP): remote})
    plan = sync.plan_sync(sync.scan_local_cache(), sync.scan_remote(client, BUCKET, SEASON))
    fixes = sync.find_bootstrap_fixes(client, BUCKET, SEASON, plan)
    transfers = sync.select_transfers(plan, mode, overwrite, fixes)
    sync.execute_transfers(client, BUCKET, SEASON, transfers)
    return client, transfers


def test_fix_bootstraps_downloads_the_right_copy(data_dir):
    write_local(data_dir, BOOTSTRAP, WRONG)

    _, transfers = run_fix(RIGHT, "both")

    assert read_local(data_dir, BOOTSTRAP) == RIGHT
    assert transfers.fixed == [BOOTSTRAP]
    assert transfers.skipped_conflicts == []


def test_fix_bootstraps_uploads_the_right_copy(data_dir):
    write_local(data_dir, BOOTSTRAP, RIGHT)

    client, _ = run_fix(WRONG, "both")

    assert client.objects[remote_key(BOOTSTRAP)] == RIGHT


def test_fix_bootstraps_keeps_to_the_direction_of_the_mode(data_dir):
    write_local(data_dir, BOOTSTRAP, WRONG)

    _, transfers = run_fix(RIGHT, "save")

    assert read_local(data_dir, BOOTSTRAP) == WRONG
    assert transfers.skipped_conflicts == [BOOTSTRAP]


def test_overwrite_never_replaces_a_right_bootstrap_with_a_wrong_one(data_dir):
    write_local(data_dir, BOOTSTRAP, WRONG)

    client, transfers = run_fix(RIGHT, "save", overwrite=True)

    assert client.objects[remote_key(BOOTSTRAP)] == RIGHT
    assert transfers.overwritten == []


def test_cli_fix_bootstraps_creates_safety_backup(data_dir, monkeypatch):
    write_local(data_dir, BOOTSTRAP, WRONG)
    client = FakeS3({remote_key(BOOTSTRAP): RIGHT})
    monkeypatch.setattr(sync, "make_client", lambda profile: client)

    result = invoke("--fix-bootstraps")

    assert result.exit_code == 0, result.output
    assert "Fixed bootstraps" in result.output
    assert len(list((data_dir / "backups").glob("pre-sync-*.zip"))) == 1
    assert read_local(data_dir, BOOTSTRAP) == RIGHT


def test_cli_suggests_fix_bootstraps(data_dir, monkeypatch):
    write_local(data_dir, BOOTSTRAP, WRONG)
    monkeypatch.setattr(sync, "make_client", lambda profile: FakeS3({remote_key(BOOTSTRAP): RIGHT}))

    result = invoke()

    assert "--fix-bootstraps" in result.output
    assert read_local(data_dir, BOOTSTRAP) == WRONG


@pytest.fixture
def archive_with_right_bootstrap(data_dir):
    """A backup whose GW2 bootstrap is right, with the local one then made wrong."""
    write_local(data_dir, "gw2/league_1.json", content({"league": {"name": "Test"}}))
    write_local(data_dir, BOOTSTRAP, RIGHT)
    archive = storage.export_backup(str(data_dir / "backup.zip"))
    write_local(data_dir, BOOTSTRAP, WRONG)
    return archive


def test_import_reports_bootstraps_it_could_fix(data_dir, archive_with_right_bootstrap):
    result = storage.import_backup(archive_with_right_bootstrap)

    assert result["bootstrap_fixes"] == [2]
    assert not result["bootstraps_fixed"]
    assert read_local(data_dir, BOOTSTRAP) == WRONG


def test_import_fix_bootstraps_replaces_wrong_ones(data_dir, archive_with_right_bootstrap):
    result = storage.import_backup(archive_with_right_bootstrap, fix_bootstraps=True)

    assert result["bootstraps_fixed"]
    assert read_local(data_dir, BOOTSTRAP) == RIGHT


def test_import_fix_bootstraps_keeps_right_ones(data_dir):
    write_local(data_dir, "gw2/league_1.json", content({"league": {"name": "Test"}}))
    write_local(data_dir, BOOTSTRAP, WRONG)
    archive = storage.export_backup(str(data_dir / "backup.zip"))
    write_local(data_dir, BOOTSTRAP, RIGHT)

    assert storage.import_backup(archive, fix_bootstraps=True)["bootstrap_fixes"] == []
    assert read_local(data_dir, BOOTSTRAP) == RIGHT


def test_import_of_a_missing_league_keeps_the_local_bootstrap(data_dir):
    write_local(data_dir, "gw2/league_2.json", content({"league": {"name": "Other"}}))
    write_local(data_dir, BOOTSTRAP, WRONG)
    archive = storage.export_backup(str(data_dir / "backup.zip"))
    (data_dir / "cache" / "gw2" / "league_2.json").unlink()
    write_local(data_dir, BOOTSTRAP, RIGHT)

    storage.import_backup(archive)

    assert read_local(data_dir, "gw2/league_2.json") is not None
    assert read_local(data_dir, BOOTSTRAP) == RIGHT
