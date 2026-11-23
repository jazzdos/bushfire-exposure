"""Tests for the OSM fetch. No test opens a socket."""

import datetime
import email.message
import hashlib
import io
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
import pytest
from typer.testing import CliRunner

from fire_exposure.cli import build_app, ref_fetch_osm
from fire_exposure.config import Paths
from fire_exposure.db import connect, migrate
from fire_exposure.http import FetchError
from fire_exposure.orchestration import steps
from fire_exposure.source_register import read_rows
from fire_exposure.sources import osm
from fire_exposure.sources.firms import load_areas
from osm_helpers import make_pbf, opl_ids, require_osmium

REPO_ROOT = Path(__file__).resolve().parents[1]
DATED_URL = (
    "https://download.geofabrik.de/australia-oceania/australia/australia-261119.osm.pbf"
)


class FakeResponse:
    def __init__(
        self,
        body: bytes = b"",
        *,
        status: int = 200,
        headers: dict[str, str] | None = None,
        fail_after: int | None = None,
    ) -> None:
        self.status = status
        self.headers = headers or {}
        self._body = io.BytesIO(body)
        self._fail_after = fail_after
        self._served = 0

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        if self._fail_after is not None and self._served >= self._fail_after:
            raise OSError("connection reset")
        chunk = self._body.read(size)
        self._served += len(chunk)
        return chunk


def redirect_error(url: str, code: int, location: str | None) -> urllib.error.HTTPError:
    headers = email.message.Message()
    if location is not None:
        headers["Location"] = location
    return urllib.error.HTTPError(url, code, "redirect", headers, None)


def head_opener(
    answers: dict[str, Any], calls: list[str] | None = None
) -> Callable[..., Any]:
    """Opener answering HEAD requests from `answers` (value: exception or response)."""

    def opener(request: urllib.request.Request, timeout: float = 60) -> Any:
        assert request.get_method() == "HEAD"
        if calls is not None:
            calls.append(request.full_url)
        answer = answers.get(request.full_url)
        if answer is None:
            answer = redirect_error(request.full_url, 404, None)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    return opener


def test_sources_row() -> None:
    rows = [
        row
        for row in read_rows(REPO_ROOT / "data" / "SOURCES.md")
        if row.dataset == "osm_buildings"
    ]
    assert len(rows) == 1
    assert rows[0].licence == "ODbL"
    assert rows[0].attribution == "© OpenStreetMap contributors"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", rows[0].retrieved)
    assert re.fullmatch(r"[0-9a-f]{64} \(filtered [0-9a-f]{64}\)", rows[0].sha256)


@pytest.mark.db
def test_migration_table_shape(db_dsn: str) -> None:
    source = "a" * 64
    filtered = "b" * 64
    insert = (
        "INSERT INTO ref.building_version"
        " (extract_date, source_sha256, filtered_sha256, row_count)"
        " VALUES ('2026-11-19', %s, %s, %s)"
    )
    conn = connect(db_dsn)
    migrate(conn)
    applied = conn.execute("SELECT 1 FROM meta.schema_migrations WHERE version = 1401")
    assert applied.fetchone() is not None
    conn.execute(insert, (source, filtered, None))
    row = conn.execute(
        "SELECT version_id, row_count IS NULL FROM ref.building_version"
    ).fetchone()
    assert row == (1, True)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(insert, ("abc", filtered, None))
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(insert, ("c" * 64, filtered, -1))
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute(insert, (source, filtered, None))


def test_resolve_latest_follows_redirect() -> None:
    calls: list[str] = []
    opener = head_opener(
        {osm.LATEST_URL: redirect_error(osm.LATEST_URL, 307, DATED_URL)}, calls
    )
    extract = osm.resolve_latest(opener=opener)
    assert extract.url == DATED_URL
    assert extract.name == "australia-261119.osm.pbf"
    assert extract.md5_url == DATED_URL + ".md5"
    assert calls == [osm.LATEST_URL]


def test_resolve_latest_accepts_returned_redirect_and_relative_location() -> None:
    relative = "/australia-oceania/australia/australia-261119.osm.pbf"
    response = FakeResponse(status=302, headers={"Location": relative})
    extract = osm.resolve_latest(opener=head_opener({osm.LATEST_URL: response}))
    assert extract.url == DATED_URL


def test_resolve_latest_follows_two_hops() -> None:
    hop = "https://download.geofabrik.de/other/hop"
    calls: list[str] = []
    opener = head_opener(
        {
            osm.LATEST_URL: redirect_error(osm.LATEST_URL, 301, hop),
            hop: redirect_error(hop, 302, DATED_URL),
        },
        calls,
    )
    assert osm.resolve_latest(opener=opener).url == DATED_URL
    assert calls == [osm.LATEST_URL, hop]


def test_resolve_latest_gives_up_after_three_hops() -> None:
    hops = [f"https://download.geofabrik.de/hop{i}" for i in range(5)]
    answers: dict[str, Any] = {
        osm.LATEST_URL: redirect_error(osm.LATEST_URL, 302, hops[0])
    }
    for current, nxt in zip(hops, hops[1:], strict=False):
        answers[current] = redirect_error(current, 302, nxt)
    calls: list[str] = []
    with pytest.raises(FetchError):
        osm.resolve_latest(opener=head_opener(answers, calls))
    assert len(calls) == 3


@pytest.mark.parametrize(
    "location",
    [
        "https://evil.example.com/australia-oceania/australia/australia-261119.osm.pbf",
        "http://download.geofabrik.de/australia-oceania/australia/"
        "australia-261119.osm.pbf",
        "https://download.geofabrik.de/australia-oceania/australia/australia.html",
        None,
    ],
)
def test_resolve_rejects_bad_location(location: str | None) -> None:
    error = redirect_error(osm.LATEST_URL, 302, location)
    with pytest.raises(FetchError):
        osm.resolve_latest(opener=head_opener({osm.LATEST_URL: error}))


def test_resolve_rejects_non_redirect_answers() -> None:
    with pytest.raises(FetchError):
        osm.resolve_latest(
            opener=head_opener({osm.LATEST_URL: FakeResponse(status=200)})
        )
    not_found = redirect_error(osm.LATEST_URL, 404, None)
    with pytest.raises(FetchError) as info:
        osm.resolve_latest(opener=head_opener({osm.LATEST_URL: not_found}))
    assert "404" in str(info.value)


def test_default_opener_does_not_follow_redirects() -> None:
    handler = osm._NoRedirect()
    request = urllib.request.Request(osm.LATEST_URL, method="HEAD")
    headers = email.message.Message()
    assert (
        handler.redirect_request(
            request, io.BytesIO(), 302, "Found", headers, DATED_URL
        )
        is None
    )


def test_parse_md5_file() -> None:
    digest = "0123456789abcdef0123456789ABCDEF"
    assert osm.parse_md5_file(f"{digest}  australia-261119.osm.pbf\n") == digest.lower()
    for bad in ("", "xyz  file", "abc  file", "g" * 32 + "  file"):
        with pytest.raises(osm.ChecksumMismatchError):
            osm.parse_md5_file(bad)


def test_missing_header_raises(tmp_path: Path) -> None:
    pbf = make_pbf(tmp_path, with_header=False)
    with pytest.raises(osm.OsmHeaderError):
        osm.read_extract_date(pbf)


def test_extract_date_from_header(tmp_path: Path) -> None:
    pbf = make_pbf(tmp_path)
    assert osm.read_extract_date(pbf) == datetime.datetime(
        2026, 11, 19, 20, 21, 22, tzinfo=datetime.UTC
    )


def test_read_extract_date_fails_on_missing_file(tmp_path: Path) -> None:
    require_osmium()
    with pytest.raises(osm.OsmiumError):
        osm.read_extract_date(tmp_path / "absent.osm.pbf")


def test_require_osmium_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(osm.shutil, "which", lambda name: None)
    with pytest.raises(osm.OsmiumError, match="osmium-tool not found"):
        osm.require_osmium()


def test_filtered_fixture_contents(tmp_path: Path) -> None:
    pbf = make_pbf(tmp_path)
    filtered = tmp_path / "filtered.osm.pbf"
    work = tmp_path / "work"
    work.mkdir()
    osm.clip_and_filter(pbf, filtered, bbox=load_areas()["wa"].bbox, work_dir=work)
    ids = opl_ids(filtered)
    assert {"w101", "w102", "r201", "n301"} <= ids
    assert not ids & {"w104", "w105", "w106", "w107"}
    assert not (work / "clipped.osm.pbf").exists()


def test_download_streams_and_cleans_part(tmp_path: Path) -> None:
    body = b"x" * ((1 << 20) + 10)
    dest = tmp_path / "ok.pbf"
    sha, md5 = osm.download_file(
        "https://example.org/a", dest, opener=lambda url, timeout: FakeResponse(body)
    )
    assert dest.read_bytes() == body
    assert sha == hashlib.sha256(body).hexdigest()
    assert md5 == hashlib.md5(body, usedforsecurity=False).hexdigest()
    assert not dest.with_name("ok.pbf.part").exists()

    broken = tmp_path / "broken.pbf"
    with pytest.raises(FetchError) as info:
        osm.download_file(
            "https://example.org/a",
            broken,
            opener=lambda url, timeout: FakeResponse(body, fail_after=1 << 20),
        )
    assert "OSError" in str(info.value)
    assert "connection reset" not in str(info.value)
    assert not broken.exists()
    assert not broken.with_name("broken.pbf.part").exists()


def test_download_maps_http_error(tmp_path: Path) -> None:
    def opener(url: str, timeout: float = 60) -> Any:
        raise urllib.error.HTTPError(url, 503, "busy", email.message.Message(), None)

    with pytest.raises(FetchError) as info:
        osm.download_file("https://example.org/a", tmp_path / "f", opener=opener)
    assert info.value.status == 503
    assert not list(tmp_path.iterdir())


class GetOpener:
    """GET opener serving the md5 file and the PBF, recording every URL."""

    def __init__(self, pbf: Path, md5_override: str | None = None) -> None:
        self.pbf_bytes = pbf.read_bytes()
        md5 = hashlib.md5(self.pbf_bytes, usedforsecurity=False).hexdigest()
        self.md5_text = f"{md5_override or md5}  australia-261119.osm.pbf\n"
        self.urls: list[str] = []

    def __call__(self, url: str, timeout: float = 60) -> FakeResponse:
        self.urls.append(url)
        if url == DATED_URL + ".md5":
            return FakeResponse(self.md5_text.encode())
        if url == DATED_URL:
            return FakeResponse(self.pbf_bytes)
        raise AssertionError(f"unexpected URL {url}")


def _extract() -> osm.Extract:
    return osm.Extract(
        url=DATED_URL, md5_url=DATED_URL + ".md5", name="australia-261119.osm.pbf"
    )


def _paths(tmp_path: Path) -> Paths:
    return Paths(data_root=tmp_path / "data", log_root=tmp_path / "logs")


@pytest.mark.db
def test_md5_requested_for_dated_name_only(db_dsn: str, tmp_path: Path) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    opener = GetOpener(make_pbf(tmp_path))
    osm.fetch_osm(
        conn,
        extract=_extract(),
        area=load_areas()["wa"],
        paths=_paths(tmp_path),
        get_opener=opener,
    )
    assert DATED_URL + ".md5" in opener.urls
    assert not any("australia-latest" in url for url in opener.urls)


@pytest.mark.db
def test_wrong_md5_raises_and_lands_nothing(db_dsn: str, tmp_path: Path) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    paths = _paths(tmp_path)
    opener = GetOpener(make_pbf(tmp_path), md5_override="0" * 32)
    with pytest.raises(osm.ChecksumMismatchError):
        osm.fetch_osm(
            conn,
            extract=_extract(),
            area=load_areas()["wa"],
            paths=paths,
            get_opener=opener,
        )
    assert not paths.raw.exists() or not [
        p for p in paths.raw.rglob("*") if p.is_file()
    ]
    assert not (paths.interim / "osm_buildings" / "australia-261119.osm.pbf").exists()
    for table in ("ref.building_version", "meta.fetch_log"):
        row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
        assert row == (0,)


@pytest.mark.db
def test_building_version_row(db_dsn: str, tmp_path: Path) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    paths = _paths(tmp_path)
    opener = GetOpener(make_pbf(tmp_path))

    def run() -> tuple[Any, int]:
        return osm.fetch_osm(
            conn,
            extract=_extract(),
            area=load_areas()["wa"],
            paths=paths,
            get_opener=opener,
        )

    landed, version_id = run()
    expected = (
        paths.raw
        / "osm_buildings"
        / "20261119T202122Z"
        / "australia-261119.wa-buildings.osm.pbf"
    )
    assert landed.path == expected
    assert landed.sidecar.is_file()
    rows = conn.execute(
        "SELECT version_id, extract_date, source_sha256, filtered_sha256, row_count"
        " FROM ref.building_version"
    ).fetchall()
    assert rows == [
        (
            version_id,
            datetime.date(2026, 11, 19),
            hashlib.sha256(opener.pbf_bytes).hexdigest(),
            hashlib.sha256(expected.read_bytes()).hexdigest(),
            None,
        )
    ]
    assert len(rows[0][2]) == 64 and len(rows[0][3]) == 64
    log = conn.execute("SELECT dataset FROM meta.fetch_log").fetchall()
    assert log == [("osm_buildings",)]

    again, again_id = run()
    assert again_id == version_id
    count = conn.execute("SELECT count(*) FROM ref.building_version").fetchone()
    assert count == (1,)


class CliHeadOpener:
    """HEAD opener: the latest URL redirects to the dated file, which is 1 GB."""

    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, request: urllib.request.Request, timeout: float = 60) -> Any:
        assert request.get_method() == "HEAD"
        self.urls.append(request.full_url)
        if request.full_url == osm.LATEST_URL:
            raise redirect_error(request.full_url, 307, DATED_URL)
        assert request.full_url in (DATED_URL, DATED_URL + ".md5")
        if request.full_url == DATED_URL + ".md5":
            return FakeResponse()
        return FakeResponse(headers={"Content-Length": "1000000000"})


class CliGetOpener:
    """GET opener for the CLI: serves the md5 file and the PBF, records every URL."""

    def __init__(self, pbf: Path | None = None, md5_override: str | None = None):
        self.pbf_bytes = pbf.read_bytes() if pbf else b""
        md5 = hashlib.md5(self.pbf_bytes, usedforsecurity=False).hexdigest()
        self.md5_text = f"{md5_override or md5}  australia-261119.osm.pbf\n"
        self.urls: list[str] = []

    def __call__(self, url: str, timeout: float = 60) -> FakeResponse:
        self.urls.append(url)
        if url == DATED_URL + ".md5":
            return FakeResponse(self.md5_text.encode())
        if url == DATED_URL:
            return FakeResponse(self.pbf_bytes)
        raise AssertionError(f"unexpected URL {url}")


def _install(
    monkeypatch: pytest.MonkeyPatch, get: CliGetOpener
) -> tuple[CliHeadOpener, CliGetOpener]:
    head = CliHeadOpener()
    monkeypatch.setattr(ref_fetch_osm, "HEAD_OPENER", head)
    monkeypatch.setattr(ref_fetch_osm, "GET_OPENER", get)
    return head, get


def _no_work(*args: object, **kwargs: object) -> None:
    raise AssertionError("work started")


def test_cli_refuses_over_threshold_without_yes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    _, get = _install(monkeypatch, CliGetOpener())
    monkeypatch.setattr(osm, "fetch_osm", _no_work)
    monkeypatch.setattr(ref_fetch_osm, "connect", _no_work)
    result = CliRunner().invoke(build_app(), ["ref", "fetch-osm"])
    assert result.exit_code == 1
    assert "1000.0 MB" in result.output
    assert "--yes" in result.output
    assert get.urls == []


@pytest.mark.db
def test_cli_requests_dated_md5_only(
    db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FIRE_EXPOSURE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("FIRE_EXPOSURE_LOG_ROOT", str(tmp_path / "logs"))
    migrate(connect(db_dsn))
    head, get = _install(monkeypatch, CliGetOpener(make_pbf(tmp_path)))
    result = CliRunner().invoke(
        build_app(), ["ref", "fetch-osm", "--yes", "--dsn", db_dsn]
    )
    assert result.exit_code == 0, result.output
    seen = head.urls + get.urls
    assert DATED_URL + ".md5" in seen
    assert not any(url.endswith("australia-latest.osm.pbf.md5") for url in seen)
    assert "20261119T202122Z" in result.output
    conn = connect(db_dsn)
    rows = conn.execute("SELECT extract_date FROM ref.building_version").fetchall()
    assert rows == [(datetime.date(2026, 11, 19),)]


@pytest.mark.db
def test_cli_wrong_md5_exits_1_and_lands_nothing(
    db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_root = tmp_path / "data"
    monkeypatch.setenv("FIRE_EXPOSURE_DATA_ROOT", str(data_root))
    monkeypatch.setenv("FIRE_EXPOSURE_LOG_ROOT", str(tmp_path / "logs"))
    migrate(connect(db_dsn))
    _install(monkeypatch, CliGetOpener(make_pbf(tmp_path), md5_override="0" * 32))
    result = CliRunner().invoke(
        build_app(), ["ref", "fetch-osm", "--yes", "--dsn", db_dsn]
    )
    assert result.exit_code == 1
    assert not [p for p in (data_root / "raw").rglob("*") if p.is_file()]
    conn = connect(db_dsn)
    count = conn.execute("SELECT count(*) FROM ref.building_version").fetchone()
    assert count == (0,)


def test_cli_yes_without_dsn_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    _, get = _install(monkeypatch, CliGetOpener())
    result = CliRunner().invoke(build_app(), ["ref", "fetch-osm", "--yes"])
    assert result.exit_code == 2
    assert get.urls == []


def test_cli_missing_osmium_exits_2_before_download(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing() -> str:
        raise osm.OsmiumError("osmium-tool not found")

    monkeypatch.setattr(osm, "require_osmium", missing)
    monkeypatch.setattr(ref_fetch_osm, "connect", _no_work)
    _, get = _install(monkeypatch, CliGetOpener())
    result = CliRunner().invoke(
        build_app(), ["ref", "fetch-osm", "--yes", "--dsn", "postgresql:///unused"]
    )
    assert result.exit_code == 2
    assert "osmium-tool not found" in result.output
    assert get.urls == []


def test_cli_unknown_area_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    head, get = _install(monkeypatch, CliGetOpener())
    result = CliRunner().invoke(build_app(), ["ref", "fetch-osm", "--area", "nowhere"])
    assert result.exit_code == 2
    assert "wa" in result.output
    assert head.urls == [] and get.urls == []


def _dated(name: str) -> str:
    return osm.GEOFABRIK_DIR + name


def _served_answers(
    latest: str, *, served: tuple[str, ...] = (), pbf_only: tuple[str, ...] = ()
) -> dict[str, Any]:
    """Answers for a latest redirect, files served in full, and pbf-only files."""
    answers: dict[str, Any] = {
        osm.LATEST_URL: redirect_error(osm.LATEST_URL, 307, _dated(latest))
    }
    for name in served:
        answers[_dated(name)] = FakeResponse()
        answers[_dated(name) + ".md5"] = FakeResponse()
    for name in pbf_only:
        answers[_dated(name)] = FakeResponse()
    return answers


def test_resolve_served_latest_target_served() -> None:
    name = "australia-261121.osm.pbf"
    answers = _served_answers(name, served=(name,))
    resolution = osm.resolve_served(opener=head_opener(answers))
    assert resolution.extract.name == name
    assert resolution.extract == resolution.latest
    assert resolution.unserved == ()
    assert resolution.message() is None
    assert not resolution.fell_back


def test_resolve_served_falls_back_when_latest_pbf_is_404() -> None:
    answers = _served_answers(
        "australia-261121.osm.pbf", served=("australia-261120.osm.pbf",)
    )
    resolution = osm.resolve_served(opener=head_opener(answers))
    assert resolution.extract.name == "australia-261120.osm.pbf"
    assert resolution.extract.url == _dated("australia-261120.osm.pbf")
    assert resolution.extract.md5_url == _dated("australia-261120.osm.pbf.md5")
    assert resolution.latest.name == "australia-261121.osm.pbf"
    assert resolution.fell_back
    assert resolution.unserved == (("australia-261121.osm.pbf", 404),)
    assert resolution.message() == (
        "unserved extract: australia-261121.osm.pbf (HTTP 404);"
        " using australia-261120.osm.pbf"
    )


def test_resolve_served_incident_shape_lands_two_days_back() -> None:
    answers = _served_answers(
        "australia-261121.osm.pbf",
        served=("australia-261119.osm.pbf",),
        pbf_only=("australia-261120.osm.pbf",),
    )
    resolution = osm.resolve_served(opener=head_opener(answers))
    assert resolution.extract.name == "australia-261119.osm.pbf"
    assert resolution.message() == (
        "unserved extract: australia-261121.osm.pbf (HTTP 404),"
        " australia-261120.osm.pbf.md5 (HTTP 404);"
        " using australia-261119.osm.pbf"
    )


def test_resolve_served_latest_md5_404_falls_back() -> None:
    answers = _served_answers(
        "australia-261121.osm.pbf",
        served=("australia-261120.osm.pbf",),
        pbf_only=("australia-261121.osm.pbf",),
    )
    resolution = osm.resolve_served(opener=head_opener(answers))
    assert resolution.extract.name == "australia-261120.osm.pbf"
    assert resolution.message() == (
        "unserved extract: australia-261121.osm.pbf.md5 (HTTP 404);"
        " using australia-261120.osm.pbf"
    )


def test_resolve_served_gives_up_after_seven_days_back() -> None:
    calls: list[str] = []
    answers = _served_answers("australia-261121.osm.pbf")
    with pytest.raises(FetchError) as info:
        osm.resolve_served(opener=head_opener(answers, calls))
    assert _dated("australia-261121.osm.pbf") in str(info.value)
    assert "HTTP 404" in str(info.value)
    assert info.value.status == 404
    assert _dated("australia-261114.osm.pbf") in calls
    assert not any("australia-261113" in url for url in calls)


def test_resolve_served_503_raises_at_once() -> None:
    calls: list[str] = []
    answers = _served_answers("australia-261121.osm.pbf", served=())
    answers[_dated("australia-261121.osm.pbf")] = redirect_error(
        _dated("australia-261121.osm.pbf"), 503, None
    )
    with pytest.raises(FetchError) as info:
        osm.resolve_served(opener=head_opener(answers, calls))
    assert info.value.status == 503
    assert not any("australia-261120" in url for url in calls)


def test_resolve_served_crosses_a_month_boundary() -> None:
    answers = _served_answers(
        "australia-261201.osm.pbf", served=("australia-261130.osm.pbf",)
    )
    resolution = osm.resolve_served(opener=head_opener(answers))
    assert resolution.extract.name == "australia-261130.osm.pbf"


def test_name_date() -> None:
    assert osm.name_date("australia-261121.osm.pbf") == datetime.date(2026, 11, 21)
    with pytest.raises(osm.OsmError):
        osm.name_date("australia-latest.osm.pbf")


def _log_fetch(conn: psycopg.Connection[Any], url: str, sha256: str = "b" * 64) -> None:
    conn.execute(
        "INSERT INTO meta.fetch_log"
        " (dataset, as_of, url_redacted, path, sha256, bytes)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (osm.DATASET, "20261120T212051Z", url, "x", sha256, 1),
    )


def _version(
    conn: psycopg.Connection[Any], day: datetime.date, *, loaded: bool = True
) -> None:
    version_id = osm.insert_building_version(
        conn, extract_date=day, source_sha256="a" * 64, filtered_sha256="b" * 64
    )
    if loaded:
        conn.execute(
            "UPDATE ref.building_version SET row_count = 1 WHERE version_id = %s",
            (version_id,),
        )


@pytest.mark.db
def test_skip_reason_empty_table_is_none(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    extract = osm.extract_for_name("australia-261121.osm.pbf")
    assert osm.skip_reason(conn, extract) is None


@pytest.mark.db
def test_skip_reason_not_newer_than_loaded_version(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    _version(conn, datetime.date(2026, 11, 21))
    same = osm.skip_reason(conn, osm.extract_for_name("australia-261121.osm.pbf"))
    assert same is not None
    assert (
        "not newer than the loaded building version (extract_date 2026-11-21)" in same
    )
    assert "nothing downloaded" in same
    assert osm.skip_reason(conn, osm.extract_for_name("australia-261120.osm.pbf"))
    assert (
        osm.skip_reason(conn, osm.extract_for_name("australia-261122.osm.pbf")) is None
    )


@pytest.mark.db
def test_skip_reason_older_version_does_not_skip(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    _version(conn, datetime.date(2026, 11, 20))
    assert (
        osm.skip_reason(conn, osm.extract_for_name("australia-261121.osm.pbf")) is None
    )


@pytest.mark.db
def test_skip_reason_already_fetched(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    extract = osm.extract_for_name("australia-261121.osm.pbf")
    _version(conn, datetime.date(2026, 11, 20))
    _log_fetch(conn, extract.url)
    assert osm.skip_reason(conn, extract) == (
        "skipping australia-261121.osm.pbf: already fetched; nothing downloaded"
    )


@pytest.mark.db
def test_skip_reason_failed_load_is_retried(db_dsn: str) -> None:
    """A fetch whose load never finished (row_count NULL) must not be skipped."""
    conn = connect(db_dsn)
    migrate(conn)
    extract = osm.extract_for_name("australia-261121.osm.pbf")
    _version(conn, datetime.date(2026, 11, 21), loaded=False)
    _log_fetch(conn, extract.url)
    assert osm.skip_reason(conn, extract) is None
    conn.execute("UPDATE ref.building_version SET row_count = 1")
    assert osm.skip_reason(conn, extract) is not None


class ServedHeadOpener:
    """HEAD opener: latest redirects to `redirect_to`; only `served` URLs answer 200."""

    def __init__(self, redirect_to: str, served: set[str]) -> None:
        self.redirect_to = redirect_to
        self.served = served
        self.urls: list[str] = []

    def __call__(self, request: urllib.request.Request, timeout: float = 60) -> Any:
        assert request.get_method() == "HEAD"
        self.urls.append(request.full_url)
        if request.full_url == osm.LATEST_URL:
            raise redirect_error(request.full_url, 307, self.redirect_to)
        if request.full_url in self.served:
            return FakeResponse(headers={"Content-Length": "1000"})
        raise redirect_error(request.full_url, 404, None)


def _served_set(*names: str) -> set[str]:
    return {_dated(n) + suffix for n in names for suffix in ("", ".md5")}


def test_cli_falls_back_and_logs_unserved_extract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    head = ServedHeadOpener(
        _dated("australia-261121.osm.pbf"), _served_set("australia-261120.osm.pbf")
    )
    get = CliGetOpener()
    monkeypatch.setattr(ref_fetch_osm, "HEAD_OPENER", head)
    monkeypatch.setattr(ref_fetch_osm, "GET_OPENER", get)
    result = CliRunner().invoke(build_app(), ["ref", "fetch-osm"])
    assert result.exit_code == 2
    assert (
        "unserved extract: australia-261121.osm.pbf (HTTP 404);"
        " using australia-261120.osm.pbf" in result.output.splitlines()
    )
    assert _dated("australia-261120.osm.pbf") in head.urls
    assert get.urls == []


def test_cli_nothing_served_exits_1(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    head = ServedHeadOpener(_dated("australia-261121.osm.pbf"), set())
    get = CliGetOpener()
    monkeypatch.setattr(ref_fetch_osm, "HEAD_OPENER", head)
    monkeypatch.setattr(ref_fetch_osm, "GET_OPENER", get)
    result = CliRunner().invoke(build_app(), ["ref", "fetch-osm"])
    assert result.exit_code == 1
    assert "australia-261121.osm.pbf" in result.output
    assert "HTTP 404" in result.output
    assert get.urls == []


def _cli_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRE_EXPOSURE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("FIRE_EXPOSURE_LOG_ROOT", str(tmp_path / "logs"))


@pytest.mark.db
@pytest.mark.parametrize(
    "stored", [datetime.date(2026, 11, 19), datetime.date(2026, 11, 20)]
)
def test_cli_skips_when_loaded_version_is_not_older(
    db_dsn: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stored: datetime.date,
) -> None:
    _cli_env(tmp_path, monkeypatch)
    conn = connect(db_dsn)
    migrate(conn)
    _version(conn, stored)
    conn.commit()
    _, get = _install(monkeypatch, CliGetOpener(make_pbf(tmp_path)))
    monkeypatch.setattr(osm, "fetch_osm", _no_work)
    result = CliRunner().invoke(
        build_app(), ["ref", "fetch-osm", "--yes", "--dsn", db_dsn]
    )
    assert result.exit_code == 0, result.output
    assert "nothing downloaded" in result.output
    assert get.urls == []
    count = connect(db_dsn).execute("SELECT count(*) FROM ref.building_version")
    assert count.fetchone() == (1,)


@pytest.mark.db
def test_cli_older_stored_version_proceeds_to_fetch(
    db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cli_env(tmp_path, monkeypatch)
    conn = connect(db_dsn)
    migrate(conn)
    _version(conn, datetime.date(2026, 11, 18))
    conn.commit()
    _, get = _install(monkeypatch, CliGetOpener(make_pbf(tmp_path)))
    result = CliRunner().invoke(
        build_app(), ["ref", "fetch-osm", "--yes", "--dsn", db_dsn]
    )
    assert result.exit_code == 0, result.output
    assert "nothing downloaded" not in result.output
    assert DATED_URL in get.urls
    count = connect(db_dsn).execute("SELECT count(*) FROM ref.building_version")
    assert count.fetchone() == (2,)


@pytest.mark.db
def test_cli_skips_when_already_fetched(
    db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cli_env(tmp_path, monkeypatch)
    conn = connect(db_dsn)
    migrate(conn)
    _version(conn, datetime.date(2026, 11, 18))
    _log_fetch(conn, DATED_URL)
    conn.commit()
    _, get = _install(monkeypatch, CliGetOpener(make_pbf(tmp_path)))
    monkeypatch.setattr(osm, "fetch_osm", _no_work)
    result = CliRunner().invoke(
        build_app(), ["ref", "fetch-osm", "--yes", "--dsn", db_dsn]
    )
    assert result.exit_code == 0, result.output
    assert "already fetched" in result.output
    assert get.urls == []


@pytest.mark.db
def test_cli_fallback_meets_skip(
    db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cli_env(tmp_path, monkeypatch)
    conn = connect(db_dsn)
    migrate(conn)
    _version(conn, datetime.date(2026, 11, 20))
    conn.commit()
    head = ServedHeadOpener(
        _dated("australia-261121.osm.pbf"), _served_set("australia-261120.osm.pbf")
    )
    get = CliGetOpener()
    monkeypatch.setattr(ref_fetch_osm, "HEAD_OPENER", head)
    monkeypatch.setattr(ref_fetch_osm, "GET_OPENER", get)
    monkeypatch.setattr(osm, "fetch_osm", _no_work)
    result = CliRunner().invoke(
        build_app(), ["ref", "fetch-osm", "--yes", "--dsn", db_dsn]
    )
    assert result.exit_code == 0, result.output
    assert "unserved extract: australia-261121.osm.pbf (HTTP 404)" in result.output
    assert "nothing downloaded" in result.output
    assert get.urls == []


class DualOpener:
    """One callable for HEAD (a Request) and GET (a str); GET is never allowed."""

    def __init__(self, head: ServedHeadOpener) -> None:
        self.head = head
        self.get_urls: list[str] = []

    def __call__(self, target: Any, timeout: float = 60) -> Any:
        if isinstance(target, urllib.request.Request):
            return self.head(target, timeout)
        self.get_urls.append(str(target))
        raise AssertionError(f"unexpected GET {target}")


@pytest.mark.db
def test_step_skips_without_gate_or_download(
    db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    _version(conn, datetime.date(2026, 11, 21))
    conn.commit()
    name = "australia-261121.osm.pbf"
    opener = DualOpener(ServedHeadOpener(_dated(name), _served_set(name)))
    monkeypatch.setattr(osm, "require_osmium", _no_work)
    monkeypatch.setattr(osm, "fetch_osm", _no_work)
    report, got_name, result = steps.refresh_osm(
        db_dsn,
        paths=_paths(tmp_path),
        opener=opener,
        yes=True,
        threshold_mb=1500.0,
    )
    assert got_name == name
    assert result is None
    assert "nothing downloaded" in report
    assert opener.get_urls == []


@pytest.mark.db
def test_step_all_unserved_raises(db_dsn: str, tmp_path: Path) -> None:
    migrate(connect(db_dsn))
    latest = _dated("australia-261121.osm.pbf")
    opener = DualOpener(ServedHeadOpener(latest, set()))
    with pytest.raises(FetchError) as info:
        steps.refresh_osm(
            db_dsn,
            paths=_paths(tmp_path),
            opener=opener,
            yes=True,
            threshold_mb=1500.0,
        )
    assert latest in str(info.value)
    assert "HTTP 404" in str(info.value)
    assert opener.get_urls == []


@pytest.mark.live
def test_live_latest_resolves() -> None:
    extract = osm.resolve_latest()
    assert osm._DATED_NAME.match(extract.name)
    assert extract.md5_url == extract.url + ".md5"
