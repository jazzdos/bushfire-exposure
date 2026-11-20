"""Tests for the raw landing store, the path config and the fetch log."""

import hashlib
import os
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import psycopg
import pytest

from fire_exposure.config import DATA_ROOT_ENV, LOG_ROOT_ENV, Paths
from fire_exposure.db import connect, migrate
from fire_exposure.landing import (
    LandedFile,
    LandingConflictError,
    format_as_of,
    record_fetch,
    store_raw,
)

AS_OF = datetime(2026, 11, 20, 3, 4, 5, tzinfo=UTC)
STAMP = "20261120T030405Z"
FAKE_KEY = "FAKEKEY1234567890"
FAKE_URL = (
    f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{FAKE_KEY}"
    "/VIIRS_SNPP_NRT/112,-36,129,-13/1/2026-11-20"
)


def make_paths(tmp_path: Path) -> Paths:
    return Paths(data_root=tmp_path / "data", log_root=tmp_path / "logs")


def all_files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


def test_paths_from_env_honours_both_overrides(tmp_path: Path) -> None:
    paths = Paths.from_env(
        {DATA_ROOT_ENV: str(tmp_path / "d"), LOG_ROOT_ENV: str(tmp_path / "l")}
    )
    assert paths.data_root == tmp_path / "d"
    assert paths.log_root == tmp_path / "l"


def test_paths_from_env_treats_empty_values_as_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    paths = Paths.from_env({DATA_ROOT_ENV: "", LOG_ROOT_ENV: ""})
    assert paths.data_root == tmp_path / "data" / "fire-exposure"
    assert paths.log_root == tmp_path / "logs" / "fire-exposure"


def test_paths_from_env_defaults_under_home_at_call_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv(DATA_ROOT_ENV, raising=False)
    monkeypatch.delenv(LOG_ROOT_ENV, raising=False)
    paths = Paths.from_env()
    assert paths.data_root == tmp_path / "data" / "fire-exposure"
    assert paths.log_root == tmp_path / "logs" / "fire-exposure"


def test_paths_from_env_expands_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    paths = Paths.from_env({DATA_ROOT_ENV: "~/somewhere", LOG_ROOT_ENV: "~/logs"})
    assert paths.data_root == tmp_path / "somewhere"
    assert paths.log_root == tmp_path / "logs"


def test_paths_subdirectories_sit_under_data_root(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    assert paths.raw == paths.data_root / "raw"
    assert paths.interim == paths.data_root / "interim"
    assert paths.curated == paths.data_root / "curated"


def test_format_as_of_renders_utc_seconds_for_any_offset() -> None:
    plus_eight = datetime(2026, 11, 20, 11, 4, 5, tzinfo=timezone(timedelta(hours=8)))
    assert format_as_of(AS_OF) == STAMP
    assert format_as_of(plus_eight) == STAMP
    assert format_as_of(AS_OF.replace(microsecond=999999)) == STAMP


def test_store_raw_same_bytes_twice_is_idempotent(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    first = store_raw("firms", AS_OF, "a.csv", b"abc", paths=paths)
    second = store_raw("firms", AS_OF, "a.csv", b"abc", paths=paths)
    assert first.created is True
    assert second.created is False
    assert second.path == first.path
    assert first.path == paths.raw / "firms" / STAMP / "a.csv"
    assert first.relative_path == f"raw/firms/{STAMP}/a.csv"
    assert (first.dataset, first.as_of) == ("firms", STAMP)
    names = sorted(path.name for path in first.path.parent.iterdir())
    assert names == ["a.csv", "a.csv.sha256"]


def test_store_raw_different_bytes_raise_and_keep_original(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    landed = store_raw("firms", AS_OF, "a.csv", b"abc", paths=paths)
    with pytest.raises(LandingConflictError):
        store_raw("firms", AS_OF, "a.csv", b"different", paths=paths)
    assert landed.path.read_bytes() == b"abc"
    names = sorted(path.name for path in landed.path.parent.iterdir())
    assert names == ["a.csv", "a.csv.sha256"]


def test_store_raw_same_name_at_different_as_of_lands_in_separate_directories(
    tmp_path: Path,
) -> None:
    paths = make_paths(tmp_path)
    one = store_raw("firms", AS_OF, "a.csv", b"abc", paths=paths)
    two = store_raw(
        "firms", AS_OF + timedelta(hours=1), "a.csv", b"different", paths=paths
    )
    assert one.path.parent != two.path.parent
    assert one.path.read_bytes() == b"abc"
    assert two.path.read_bytes() == b"different"
    assert two.as_of == "20261120T040405Z"


def test_store_raw_sidecar_is_sha256sum_format(tmp_path: Path) -> None:
    data = b"some,csv\n1,2\n"
    landed = store_raw("firms", AS_OF, "a.csv", data, paths=make_paths(tmp_path))
    digest = hashlib.sha256(landed.path.read_bytes()).hexdigest()
    assert landed.sha256 == digest
    assert landed.size == len(data)
    assert landed.sidecar == landed.path.with_name("a.csv.sha256")
    assert landed.sidecar.read_text() == f"{digest}  a.csv\n"


def test_store_raw_default_paths_come_from_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    monkeypatch.setenv(DATA_ROOT_ENV, str(root))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    landed = store_raw("firms", AS_OF, "a.csv", b"abc")
    written = all_files(tmp_path)
    assert landed.path.is_relative_to(root)
    assert len(written) == 2
    assert all(path.is_relative_to(root) for path in written)
    assert not (tmp_path / "home").exists()


@pytest.mark.parametrize(
    ("dataset", "name"),
    [
        ("", "a.csv"),
        ("firms", ""),
        ("..", "a.csv"),
        ("firms", ".."),
        (".", "a.csv"),
        ("firms", "."),
        ("a/b", "a.csv"),
        ("firms", "a/b"),
        ("a\\b", "a.csv"),
        ("firms", "a\\b"),
        ("fi\0rms", "a.csv"),
        ("firms", "a\0.csv"),
        ("firms", "x.sha256"),
    ],
)
def test_store_raw_rejects_bad_dataset_or_name_and_writes_nothing(
    tmp_path: Path, dataset: str, name: str
) -> None:
    paths = make_paths(tmp_path)
    with pytest.raises(ValueError):
        store_raw(dataset, AS_OF, name, b"abc", paths=paths)
    assert not paths.data_root.exists()
    assert all_files(tmp_path) == []


@pytest.mark.parametrize(
    "bad_as_of",
    [datetime(2026, 11, 20, 3, 4, 5), date(2026, 11, 20), "20261120T030405Z"],
    ids=["naive-datetime", "plain-date", "string"],
)
def test_store_raw_rejects_non_aware_datetime_as_of_and_writes_nothing(
    tmp_path: Path, bad_as_of: Any
) -> None:
    paths = make_paths(tmp_path)
    with pytest.raises(TypeError):
        store_raw("firms", bad_as_of, "a.csv", b"abc", paths=paths)
    assert not paths.data_root.exists()


def test_store_raw_recreates_missing_sidecar(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    landed = store_raw("firms", AS_OF, "a.csv", b"abc", paths=paths)
    landed.sidecar.unlink()
    again = store_raw("firms", AS_OF, "a.csv", b"abc", paths=paths)
    assert again.created is False
    assert again.sidecar.read_text() == f"{landed.sha256}  a.csv\n"


def test_store_raw_rejects_sidecar_with_different_digest(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    landed = store_raw("firms", AS_OF, "a.csv", b"abc", paths=paths)
    landed.sidecar.write_text(f"{'0' * 64}  a.csv\n")
    with pytest.raises(LandingConflictError):
        store_raw("firms", AS_OF, "a.csv", b"abc", paths=paths)
    assert landed.path.read_bytes() == b"abc"


def test_store_raw_failed_replace_leaves_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = make_paths(tmp_path)

    def failing_replace(source: Any, destination: Any) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError, match="replace failed"):
        store_raw("firms", AS_OF, "a.csv", b"abc", paths=paths)
    assert all_files(tmp_path) == []


def test_landed_file_is_frozen(tmp_path: Path) -> None:
    landed: LandedFile = store_raw(
        "firms", AS_OF, "a.csv", b"abc", paths=make_paths(tmp_path)
    )
    with pytest.raises(AttributeError):
        landed.created = False  # type: ignore[misc]  # frozen dataclass on purpose


def fetch_row(conn: psycopg.Connection[Any], row_id: int) -> tuple[Any, ...]:
    row = conn.execute(
        "SELECT dataset, as_of, url_redacted, path, sha256, bytes, run_id "
        "FROM meta.fetch_log WHERE id = %s",
        (row_id,),
    ).fetchone()
    assert row is not None
    return tuple(row)


@pytest.mark.db
def test_record_fetch_inserts_redacted_row(db_dsn: str, tmp_path: Path) -> None:
    data = b"latitude,longitude\n-33.8,151.2\n"
    landed = store_raw("firms", AS_OF, "a.csv", data, paths=make_paths(tmp_path))
    conn = connect(db_dsn)
    try:
        migrate(conn)
        first = record_fetch(conn, url=FAKE_URL, landed=landed)
        second = record_fetch(conn, url=FAKE_URL, landed=landed, run_id="run-7")
        dataset, as_of, url_redacted, path, sha256, nbytes, run_id = fetch_row(
            conn, first
        )
        second_run_id = fetch_row(conn, second)[6]
    finally:
        conn.close()
    assert second > first
    assert second_run_id == "run-7"
    assert dataset == "firms"
    assert as_of == landed.as_of == STAMP
    assert FAKE_KEY not in url_redacted
    assert "***" in url_redacted
    assert path == landed.relative_path == f"raw/firms/{STAMP}/a.csv"
    assert not path.startswith("/")
    assert sha256 == hashlib.sha256(data).hexdigest()
    assert nbytes == len(data)
    assert run_id is None


@pytest.mark.db
def test_record_fetch_honours_explicit_fetched_at(db_dsn: str, tmp_path: Path) -> None:
    landed = store_raw("firms", AS_OF, "a.csv", b"abc", paths=make_paths(tmp_path))
    when = datetime(2026, 11, 20, 5, 0, 0, tzinfo=UTC)
    conn = connect(db_dsn)
    try:
        migrate(conn)
        row_id = record_fetch(conn, url=FAKE_URL, landed=landed, fetched_at=when)
        row = conn.execute(
            "SELECT fetched_at FROM meta.fetch_log WHERE id = %s", (row_id,)
        ).fetchone()
    finally:
        conn.close()
    assert row == (when,)
