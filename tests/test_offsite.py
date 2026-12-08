"""Tests for the off-site backup sync. No network: a fake store stands in."""

from pathlib import Path
from typing import Any

import pytest
from botocore.exceptions import ClientError
from typer.testing import CliRunner

from fire_exposure import offsite
from fire_exposure.cli import build_app
from fire_exposure.config import Paths
from fire_exposure.offsite import OffsiteStore, sync

BUCKET = "example-backup-bucket"
SECRET = "wJalrFAKEsecretFAKEvalue0123"
ACCESS_KEY = "AKIAFAKEKEYID0123"
ENV = {
    "BACKUP_AWS_ACCESS_KEY_ID": ACCESS_KEY,
    "BACKUP_AWS_SECRET_ACCESS_KEY": SECRET,
    "FIRE_EXPOSURE_BACKUP_BUCKET": BUCKET,
    "FIRE_EXPOSURE_BACKUP_REGION": "ap-southeast-2",
}

RAW_DIR = "raw/firms_viirs_snpp_nrt/20261201T000000Z"

runner = CliRunner()


class FakeOffsiteStore:
    """In-memory store that records calls and fails the test on any delete."""

    def __init__(
        self, present: tuple[str, ...] = (), fail_with: Exception | None = None
    ) -> None:
        self.objects: dict[str, str] = {key: "etag" for key in present}
        self.calls: list[tuple[str, Any]] = []
        self.fail_with = fail_with

    def list_etags(self, bucket: str) -> dict[str, str]:
        self.calls.append(("list", bucket))
        return dict(self.objects)

    def upload_file(self, bucket: str, key: str, path: Path) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.calls.append(("put", key))
        self.objects[key] = "etag"

    def delete_objects(self, bucket: str, keys: Any) -> None:
        pytest.fail("the off-site sync must never delete")

    def puts(self) -> list[str]:
        return [key for kind, key in self.calls if kind == "put"]

    def lists(self) -> int:
        return sum(1 for kind, _ in self.calls if kind == "list")


def touch(root: Path, rel: str, text: str = "x") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@pytest.fixture
def data_root(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    for name in ("a.csv", "b.csv", "c.csv"):
        touch(root, f"{RAW_DIR}/{name}")
    touch(root, "curated/pgdump/2026-12-01.dump")
    touch(root, "curated/pgdump/2026-12-08.dump")
    return root


def paths_for(root: Path) -> Paths:
    return Paths(data_root=root, log_root=root / "logs")


def cli_env(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("FIRE_EXPOSURE_DATA_ROOT", str(root))


def use_store(monkeypatch: pytest.MonkeyPatch, store: FakeOffsiteStore) -> None:
    monkeypatch.setattr(
        "fire_exposure.cli.offsite.open_store", lambda *args, **kwargs: store
    )


def test_sync_uploads_missing_raw_file_and_newest_dump_only(data_root: Path) -> None:
    store = FakeOffsiteStore(present=(f"{RAW_DIR}/a.csv", f"{RAW_DIR}/b.csv"))
    result = sync(store, BUCKET, paths_for(data_root))
    assert result.uploaded == (
        f"{RAW_DIR}/c.csv",
        "curated/pgdump/2026-12-08.dump",
    )
    assert result.already_present == 2
    assert result.dump_key == "curated/pgdump/2026-12-08.dump"
    assert store.puts() == list(result.uploaded)
    assert not any(kind == "delete" for kind, _ in store.calls)
    assert store.lists() == 1


def test_second_sync_uploads_nothing(data_root: Path) -> None:
    store = FakeOffsiteStore()
    first = sync(store, BUCKET, paths_for(data_root))
    assert len(first.uploaded) == 4
    store.calls.clear()
    second = sync(store, BUCKET, paths_for(data_root))
    assert second.uploaded == ()
    assert second.already_present == 4
    assert store.puts() == []


def test_dry_run_cli_lists_would_upload_and_makes_no_put(
    data_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli_env(monkeypatch, data_root)
    store = FakeOffsiteStore(present=(f"{RAW_DIR}/a.csv",))
    use_store(monkeypatch, store)
    result = runner.invoke(build_app(), ["offsite-sync", "--dry-run"])
    assert result.exit_code == 0, result.output
    for key in (
        f"{RAW_DIR}/b.csv",
        f"{RAW_DIR}/c.csv",
        "curated/pgdump/2026-12-08.dump",
    ):
        assert f"would upload {key}" in result.stdout
    assert "2026-12-01.dump" not in result.stdout
    assert "dry run: 3 would be uploaded, 1 already present" in result.stdout
    assert store.puts() == []
    assert SECRET not in result.output
    assert ACCESS_KEY not in result.output


def test_cli_uploads_and_reports_counts(
    data_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli_env(monkeypatch, data_root)
    store = FakeOffsiteStore()
    use_store(monkeypatch, store)
    result = runner.invoke(build_app(), ["offsite-sync"])
    assert result.exit_code == 0, result.output
    assert f"uploaded {RAW_DIR}/a.csv" in result.stdout
    assert "4 uploaded, 0 already present" in result.stdout
    assert len(store.puts()) == 4


def test_keys_are_relative_to_the_data_root_with_forward_slashes(
    data_root: Path,
) -> None:
    store = FakeOffsiteStore()
    result = sync(store, BUCKET, paths_for(data_root), dry_run=True)
    assert result.uploaded
    for key in result.uploaded:
        assert not key.startswith("/")
        assert "\\" not in key
        assert str(data_root) not in key
        assert (data_root / key).is_file()


def test_only_firms_raw_files_are_candidates(data_root: Path) -> None:
    touch(data_root, "raw/abs_mesh_blocks/20261201T000000Z/m.zip")
    touch(data_root, "raw/osm_buildings/20261201T000000Z/wa.pbf")
    touch(data_root, "interim/scratch.csv")
    touch(data_root, f"{RAW_DIR}/.partial.tmp")
    touch(data_root, f"{RAW_DIR}/.x.tmp")
    target = touch(data_root, "elsewhere/real.csv")
    (data_root / RAW_DIR / "link.csv").symlink_to(target)
    store = FakeOffsiteStore()
    result = sync(store, BUCKET, paths_for(data_root), dry_run=True)
    assert result.uploaded == (
        f"{RAW_DIR}/a.csv",
        f"{RAW_DIR}/b.csv",
        f"{RAW_DIR}/c.csv",
        "curated/pgdump/2026-12-08.dump",
    )


def test_raw_files_are_found_recursively_and_sorted(tmp_path: Path) -> None:
    root = tmp_path / "data"
    touch(root, "raw/firms_modis_nrt/20261202T000000Z/z.csv")
    touch(root, "raw/firms_modis_nrt/20261202T000000Z/z.csv.sha256")
    touch(root, "raw/firms_viirs_snpp_nrt/20261201T000000Z/sub/a.csv")
    result = sync(FakeOffsiteStore(), BUCKET, paths_for(root), dry_run=True)
    assert result.uploaded == (
        "raw/firms_modis_nrt/20261202T000000Z/z.csv",
        "raw/firms_modis_nrt/20261202T000000Z/z.csv.sha256",
        "raw/firms_viirs_snpp_nrt/20261201T000000Z/sub/a.csv",
    )
    assert result.dump_key is None


def test_counts_sidecar_of_newest_dump_is_uploaded_after_it(data_root: Path) -> None:
    touch(data_root, "curated/pgdump/2026-12-08.counts")
    touch(data_root, "curated/pgdump/2026-12-01.counts")
    store = FakeOffsiteStore()
    result = sync(store, BUCKET, paths_for(data_root))
    assert result.uploaded[-2:] == (
        "curated/pgdump/2026-12-08.dump",
        "curated/pgdump/2026-12-08.counts",
    )
    assert "curated/pgdump/2026-12-01.counts" not in result.uploaded


def test_non_dump_names_in_pgdump_are_ignored(data_root: Path) -> None:
    touch(data_root, "curated/pgdump/2026-12-15.dump.tmp")
    touch(data_root, "curated/pgdump/latest.dump")
    result = sync(FakeOffsiteStore(), BUCKET, paths_for(data_root), dry_run=True)
    assert result.dump_key == "curated/pgdump/2026-12-08.dump"


def test_missing_directories_are_treated_as_empty(tmp_path: Path) -> None:
    store = FakeOffsiteStore()
    result = sync(store, BUCKET, paths_for(tmp_path / "nothing"))
    assert result.uploaded == ()
    assert result.dump_key is None
    assert store.lists() == 1


def test_no_dump_uploads_raw_files_and_exits_one(
    data_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for dump in (data_root / "curated" / "pgdump").glob("*.dump"):
        dump.unlink()
    cli_env(monkeypatch, data_root)
    store = FakeOffsiteStore()
    use_store(monkeypatch, store)
    result = runner.invoke(build_app(), ["offsite-sync"])
    assert result.exit_code == 1
    assert "no dump found under curated/pgdump" in result.stderr
    assert len(store.puts()) == 3


@pytest.mark.parametrize("missing", sorted(ENV))
def test_missing_variable_exits_two_naming_only_the_variable(
    missing: str, data_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli_env(monkeypatch, data_root)
    monkeypatch.delenv(missing)
    store = FakeOffsiteStore()
    use_store(monkeypatch, store)
    result = runner.invoke(build_app(), ["offsite-sync"])
    assert result.exit_code == 2
    assert missing in result.stderr
    for name, value in ENV.items():
        if name != missing:
            assert value not in result.output
            assert name not in result.stderr
    assert store.calls == []


def test_empty_variable_counts_as_missing(
    data_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli_env(monkeypatch, data_root)
    monkeypatch.setenv("BACKUP_AWS_SECRET_ACCESS_KEY", "")
    use_store(monkeypatch, FakeOffsiteStore())
    result = runner.invoke(build_app(), ["offsite-sync"])
    assert result.exit_code == 2
    assert "BACKUP_AWS_SECRET_ACCESS_KEY" in result.stderr


@pytest.mark.parametrize(
    "failure",
    [
        OSError(f"connection to {ACCESS_KEY} failed with {SECRET}"),
        ClientError(
            {"Error": {"Code": "AccessDenied", "Message": f"{ACCESS_KEY} {SECRET}"}},
            "PutObject",
        ),
    ],
    ids=["oserror", "client-error"],
)
def test_store_failure_exits_one_without_leaking_credentials(
    failure: Exception, data_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli_env(monkeypatch, data_root)
    use_store(monkeypatch, FakeOffsiteStore(fail_with=failure))
    result = runner.invoke(build_app(), ["offsite-sync"])
    assert result.exit_code == 1
    assert result.stderr.strip()
    assert SECRET not in result.stdout
    assert SECRET not in result.stderr
    assert ACCESS_KEY not in result.stdout
    assert ACCESS_KEY not in result.stderr


def test_offsite_sync_is_listed_in_help() -> None:
    result = runner.invoke(build_app(), ["--help"])
    assert result.exit_code == 0
    assert "offsite-sync" in result.output


def test_offsite_store_protocol_has_no_delete_method() -> None:
    assert not [name for name in dir(OffsiteStore) if "delete" in name]
    assert not [name for name in dir(offsite) if "delete" in name.lower()]
