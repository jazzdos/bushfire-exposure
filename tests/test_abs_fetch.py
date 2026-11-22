"""Tests for the ABS fetch command and its source pins. No test opens a socket."""

import email.message
import hashlib
import io
import re
import urllib.error
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from fire_exposure import budget
from fire_exposure.cli import build_app, ref_fetch_abs
from fire_exposure.db import connect, migrate
from fire_exposure.source_register import read_rows
from fire_exposure.sources import abs as abs_source

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASETS = abs_source.DATASETS
URLS = [d.url for d in DATASETS]
BODIES = {d.url: f"body of {d.dataset}".encode() for d in DATASETS}
SIZES_300 = dict(
    zip(URLS, (100_000_000, 100_000_000, 50_000_000, 50_000_000), strict=True)
)
SIZES_TINY = dict.fromkeys(URLS, 10)


class FakeResponse:
    def __init__(self, headers: dict[str, str], body: bytes) -> None:
        self.status = 200
        self.headers = headers
        self._body = body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


class FakeOpener:
    def __init__(
        self,
        sizes: Mapping[str, int | None],
        fail_head: Mapping[str, int] | None = None,
    ) -> None:
        self.sizes = sizes
        self.fail_head = fail_head or {}
        self.calls: list[tuple[str, str]] = []

    @property
    def gets(self) -> list[tuple[str, str]]:
        return [call for call in self.calls if call[0] == "GET"]

    def __call__(self, target: Any, timeout: float) -> FakeResponse:
        if isinstance(target, urllib.request.Request):
            method, url = target.get_method(), target.full_url
        else:
            method, url = "GET", target
        self.calls.append((method, url))
        if method == "HEAD":
            if url in self.fail_head:
                raise urllib.error.HTTPError(
                    url,
                    self.fail_head[url],
                    "msg",
                    email.message.Message(),
                    io.BytesIO(b""),
                )
            size = self.sizes[url]
            headers = {} if size is None else {"Content-Length": str(size)}
            return FakeResponse(headers, b"")
        return FakeResponse({}, BODIES[url])


def install(monkeypatch: pytest.MonkeyPatch, opener: FakeOpener) -> None:
    monkeypatch.setattr(ref_fetch_abs, "HEAD_OPENER", opener)
    monkeypatch.setattr(ref_fetch_abs, "GET_OPENER", opener)


def test_over_threshold_refuses_without_yes(monkeypatch: pytest.MonkeyPatch) -> None:
    opener = FakeOpener(SIZES_300)
    install(monkeypatch, opener)
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    result = CliRunner().invoke(build_app(), ["ref", "fetch-abs"])
    assert result.exit_code != 0
    assert "300.0 MB" in result.output
    assert "--yes" in result.output + result.stderr
    assert opener.gets == []


def test_unknown_size_refuses_without_yes(monkeypatch: pytest.MonkeyPatch) -> None:
    sizes: dict[str, int | None] = dict(SIZES_TINY)
    sizes[URLS[2]] = None
    opener = FakeOpener(sizes)
    install(monkeypatch, opener)
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    result = CliRunner().invoke(build_app(), ["ref", "fetch-abs"])
    assert result.exit_code != 0
    assert "size unknown" in result.output
    assert opener.gets == []


def test_yes_without_dsn_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    opener = FakeOpener(SIZES_300)
    install(monkeypatch, opener)
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    result = CliRunner().invoke(build_app(), ["ref", "fetch-abs", "--yes"])
    assert result.exit_code == 2
    assert "DSN" in result.output + result.stderr
    assert opener.gets == []


def test_head_failure_exits_1_without_get(monkeypatch: pytest.MonkeyPatch) -> None:
    opener = FakeOpener(SIZES_TINY, fail_head={URLS[1]: 404})
    install(monkeypatch, opener)
    result = CliRunner().invoke(build_app(), ["ref", "fetch-abs", "--yes"])
    assert result.exit_code == 1
    assert "404" in result.output + result.stderr
    assert opener.gets == []


@pytest.mark.db
def test_yes_downloads_lands_and_logs(
    monkeypatch: pytest.MonkeyPatch, db_dsn: str, tmp_path: Path
) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    monkeypatch.setenv("FIRE_EXPOSURE_DATA_ROOT", str(tmp_path))
    opener = FakeOpener(SIZES_300)
    install(monkeypatch, opener)
    result = CliRunner().invoke(
        build_app(), ["ref", "fetch-abs", "--yes", "--dsn", db_dsn]
    )
    assert result.exit_code == 0, result.output
    assert len(opener.gets) == 4

    stamps = set()
    for d in DATASETS:
        found = [p.name for p in (tmp_path / "raw" / d.dataset).iterdir()]
        assert len(found) == 1
        stamps.add(found[0])
    assert len(stamps) == 1
    stamp = stamps.pop()

    rows = conn.execute(
        "SELECT dataset, as_of, url_redacted, path, sha256, bytes "
        "FROM meta.fetch_log ORDER BY dataset"
    ).fetchall()
    assert len(rows) == 4
    by_dataset = {row[0]: row for row in rows}
    for d in DATASETS:
        body = BODIES[d.url]
        relative = f"raw/{d.dataset}/{stamp}/{d.filename}"
        target = tmp_path / relative
        assert target.read_bytes() == body
        assert (tmp_path / f"{relative}.sha256").is_file()
        dataset, as_of, url, path, sha, size = by_dataset[d.dataset]
        assert as_of == stamp
        assert url == d.url
        assert path == relative
        assert sha == hashlib.sha256(body).hexdigest()
        assert size == len(body)
    conn.close()


def test_sources_register_rows() -> None:
    rows = read_rows(REPO_ROOT / "data" / "SOURCES.md")
    for d in DATASETS:
        matching = [row for row in rows if row.dataset == d.dataset]
        assert len(matching) == 1
        row = matching[0]
        assert row.url.strip("`") == d.url
        assert row.licence == "CC BY 4.0"
        assert row.attribution
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row.retrieved)
        assert re.fullmatch(r"[0-9a-f]{64}", row.sha256)
    firms = [row for row in rows if "FIRMS" in row.dataset]
    assert len(firms) == 2


def test_pins() -> None:
    text = Path(abs_source.__file__).read_text(encoding="utf-8")
    assert "latest-release" not in text
    assert all("latest-release" not in u for u in URLS)
    by_name = {d.dataset: d for d in DATASETS}
    assert set(by_name) == {
        "abs_mb_2021",
        "abs_poa_2021",
        "abs_mb_counts_2021",
        "abs_mb_poa_2021",
    }
    for name in ("abs_mb_2021", "abs_poa_2021", "abs_mb_poa_2021"):
        assert "edition-3-july-2021-june-2026" in by_name[name].url
    assert "/2021/" in by_name["abs_mb_counts_2021"].url
    assert [d.filename for d in DATASETS] == [
        "MB_2021_AUST_SHP_GDA2020.zip",
        "POA_2021_AUST_GDA2020_SHP.zip",
        "Mesh Block Counts, 2021.xlsx",
        "POA_2021_AUST.xlsx",
    ]


@pytest.mark.live
def test_live_urls_resolve() -> None:
    for d in DATASETS:
        assert budget.head(d.url).status == 200
