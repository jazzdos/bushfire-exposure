"""Tests for the DEA Hotspots client. No test opens a socket."""

import hashlib
import json
import urllib.error
import urllib.parse
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import dagster as dg
import psycopg
import pytest
from dagster._utils.schedules import cron_string_iterator
from typer.testing import CliRunner

import exposure_helpers as eh
import test_orchestration
from fire_exposure import checks, verify
from fire_exposure.cli import build_app, verify_dea
from fire_exposure.config import Paths
from fire_exposure.http import FetchError
from fire_exposure.orchestration import definitions, steps
from fire_exposure.orchestration.resources import Database, DataPaths
from fire_exposure.sources import dea
from fire_exposure.sources.dea import (
    DeaPageLimitError,
    DeaResponseError,
    build_cql,
    fetch_pages,
    parse_page,
)
from fire_exposure.sources.firms import Bbox
from fire_exposure.verify import (
    VerifyConfigError,
    Window,
    current_window,
    load_min_match_rate,
    run_verify,
)

FIXTURES = Path(__file__).parent / "fixtures" / "dea"
WA_BBOX = Bbox(112.5, -35.5, 129.1, -13.5)
START = datetime(2026, 11, 16, tzinfo=UTC)
END = datetime(2026, 11, 23, tzinfo=UTC)


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


class FakeWfs:
    """Serves fixture pages keyed by startIndex and records every URL."""

    def __init__(self, pages: dict[int, str]) -> None:
        self.pages = pages
        self.urls: list[str] = []

    def query(self, url: str) -> dict[str, list[str]]:
        return urllib.parse.parse_qs(urllib.parse.urlparse(url).query)

    def __call__(self, url: str, timeout: float = 0) -> FakeResponse:
        self.urls.append(url)
        start = int(self.query(url)["startIndex"][0])
        return FakeResponse(_fixture(self.pages.get(start, "wfs_empty.json")))


class FailingOpener:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, url: str, timeout: float = 0) -> FakeResponse:
        self.calls += 1
        raise urllib.error.HTTPError(url, 503, "unavailable", None, None)  # type: ignore[arg-type]


def _no_sleep(seconds: float) -> None:
    return None


def test_build_cql_clauses() -> None:
    cql = build_cql(WA_BBOX, START, END)
    assert cql == (
        "BBOX(geometry,112.5,-35.5,129.1,-13.5,'EPSG:4326')"
        " AND datetime >= '2026-11-16T00:00:00Z'"
        " AND datetime < '2026-11-23T00:00:00Z'"
        " AND product = 'AFIMG'"
        " AND satellite IN ('NOAA 20','NOAA 21')"
    )
    assert "'EPSG:4326'" in cql


def test_build_cql_whole_degrees_lose_the_point_zero() -> None:
    cql = build_cql(Bbox(112.0, -35.0, 129.0, -13.0), START, END)
    assert cql.startswith("BBOX(geometry,112,-35,129,-13,'EPSG:4326')")


def test_page_url_parameters() -> None:
    url = dea.page_url("product = 'AFIMG'", 1000, 2000)
    assert url.startswith(dea.DEA_WFS_URL + "?")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert q["service"] == ["WFS"]
    assert q["version"] == ["2.0.0"]
    assert q["request"] == ["GetFeature"]
    assert q["typeNames"] == ["public:hotspots"]
    assert q["outputFormat"] == ["application/json"]
    assert q["srsName"] == ["EPSG:4326"]
    assert q["count"] == ["1000"]
    assert q["startIndex"] == ["2000"]
    assert q["cql_filter"] == ["product = 'AFIMG'"]
    assert q["sortBy"] == ["id"]


def test_fetch_pages_two_pages() -> None:
    wfs = FakeWfs({0: "wfs_page1.json", 2: "wfs_page2.json"})
    pages = fetch_pages(WA_BBOX, START, END, wfs, page_size=2, sleep=_no_sleep)
    assert [p.index for p in pages] == [0, 1]
    detections = [d for p in pages for d in parse_page(p.body)]
    assert len(detections) == 3
    assert len(wfs.urls) == 2
    assert [p.url for p in pages] == wfs.urls
    for url in wfs.urls:
        q = wfs.query(url)
        cql = q["cql_filter"][0]
        assert "'EPSG:4326'" in cql
        assert "product = 'AFIMG'" in cql
        assert q["sortBy"] == ["id"]
    assert [int(wfs.query(u)["startIndex"][0]) for u in wfs.urls] == [0, 2]
    assert all(wfs.query(u)["count"] == ["2"] for u in wfs.urls)


def test_fetch_pages_full_last_page_costs_one_empty_request() -> None:
    wfs = FakeWfs({0: "wfs_page1.json", 2: "wfs_page1.json"})
    pages = fetch_pages(WA_BBOX, START, END, wfs, page_size=2, sleep=_no_sleep)
    assert len(wfs.urls) == 3
    assert len(pages) == 3
    assert parse_page(pages[2].body) == []


def test_fetch_pages_default_opener_when_none(monkeypatch: pytest.MonkeyPatch) -> None:
    wfs = FakeWfs({0: "wfs_page2.json"})
    monkeypatch.setattr(dea, "default_opener", wfs)
    pages = fetch_pages(WA_BBOX, START, END, None, page_size=2, sleep=_no_sleep)
    assert len(pages) == 1
    assert len(wfs.urls) == 1


def test_fetch_pages_http_failure_raises_fetch_error() -> None:
    opener = FailingOpener()
    with pytest.raises(FetchError):
        fetch_pages(WA_BBOX, START, END, opener, sleep=_no_sleep)
    assert opener.calls == 5


def test_fetch_pages_page_limit() -> None:
    wfs = FakeWfs({0: "wfs_page1.json", 2: "wfs_page1.json", 4: "wfs_page1.json"})
    with pytest.raises(DeaPageLimitError):
        fetch_pages(WA_BBOX, START, END, wfs, page_size=2, max_pages=2, sleep=_no_sleep)
    assert len(wfs.urls) == 2


def test_parse_page_fixture() -> None:
    first, second = parse_page(_fixture("wfs_page1.json"))
    assert first.satellite == "NOAA 20"
    assert first.acquired_at == datetime(2026, 11, 16, 5, 10, tzinfo=UTC)
    assert (first.longitude, first.latitude) == (116.4, -34.2)
    assert second.satellite == "NOAA 21"
    assert parse_page(_fixture("wfs_empty.json")) == []


def _collection(feature: dict[str, object]) -> bytes:
    return json.dumps({"type": "FeatureCollection", "features": [feature]}).encode()


def _feature(**overrides: object) -> dict[str, object]:
    feature: dict[str, object] = {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [116.4, -34.2]},
        "properties": {"datetime": "2026-11-16T05:10:00Z", "satellite": "NOAA 20"},
    }
    feature.update(overrides)
    return feature


def test_parse_page_naive_datetime_is_utc() -> None:
    feature = _feature(
        properties={"datetime": "2026-11-16T05:10:00", "satellite": "NOAA 20"}
    )
    (detection,) = parse_page(_collection(feature))
    assert detection.acquired_at == datetime(2026, 11, 16, 5, 10, tzinfo=UTC)
    assert detection.acquired_at.utcoffset() is not None


@pytest.mark.parametrize(
    "body",
    [
        b"not json at all",
        b'<?xml version="1.0"?><ows:ExceptionReport/>',
        b'{"type": "Feature", "features": []}',
        b'{"type": "FeatureCollection"}',
        b"[]",
        _collection(_feature(geometry=None)),
        _collection(_feature(geometry={"type": "Polygon", "coordinates": []})),
        _collection(_feature(geometry={"type": "Point", "coordinates": [116.4]})),
        _collection(
            _feature(properties={"datetime": "yesterday", "satellite": "NOAA 20"})
        ),
        _collection(_feature(properties={"satellite": "NOAA 20"})),
        _collection(_feature(properties={"datetime": "2026-11-16T05:10:00Z"})),
        _collection(
            _feature(properties={"datetime": "2026-11-16T05:10:00Z", "satellite": ""})
        ),
    ],
)
def test_parse_page_rejects_bad_bodies(body: bytes) -> None:
    with pytest.raises(DeaResponseError):
        parse_page(body)


def test_user_agent_has_no_contact_details() -> None:
    assert "@" not in dea.USER_AGENT


# ---------------------------------------------------------------------------
# Weekly verification: windows, config, matching and meta.verify.
# ---------------------------------------------------------------------------

NOAA20 = "VIIRS_NOAA20"
NOAA21 = "VIIRS_NOAA21"
RUN_DATE = date(2026, 11, 16)  # a Monday: the window is [2026-11-09, 2026-11-16)
WINDOW = Window(date(2026, 11, 9), date(2026, 11, 16))
PREV_WINDOW = Window(date(2026, 11, 2), date(2026, 11, 9))


class BodyWfs:
    """Serves one fixed response body for every request and records the URLs."""

    def __init__(self, body: bytes) -> None:
        self.body = body
        self.urls: list[str] = []

    def __call__(self, url: str, timeout: float = 0) -> FakeResponse:
        self.urls.append(url)
        return FakeResponse(self.body)


def ticking_now() -> Callable[[], datetime]:
    """A clock that moves one minute per call, so landed stamps never collide."""
    state = {"t": datetime(2026, 11, 16, 3, 13, tzinfo=UTC)}

    def now() -> datetime:
        state["t"] += timedelta(minutes=1)
        return state["t"]

    return now


def at(day: int, hh: int, mm: int, month: int = 11) -> datetime:
    return datetime(2026, month, day, hh, mm, tzinfo=UTC)


def add_firms(
    conn: psycopg.Connection[Any],
    label: str,
    sensor: str,
    lon: float,
    lat: float,
    acquired: datetime,
    *,
    dx: float = 0.0,
    dy: float = 0.0,
) -> None:
    """Insert one FIRMS row at (lon, lat) shifted by (dx, dy) projected metres."""
    day = acquired.date()
    conn.execute(
        "INSERT INTO core.hotspot_slice (sensor, utc_date, product, source, "
        "version, sha256, row_count) VALUES (%s, %s, 'NRT', %s, '2', %s, 0) "
        "ON CONFLICT DO NOTHING",
        (sensor, day, f"{sensor}_NRT", "0" * 64),
    )
    conn.execute(
        "INSERT INTO core.hotspot (hotspot_id, sensor, utc_date, longitude, "
        "latitude, acquired_at, instrument, satellite, confidence, "
        "confidence_pct, frp, scan, track, daynight, version, geom) "
        "VALUES (%(id)s, %(sensor)s, %(day)s, %(lon)s, %(lat)s, %(acq)s, "
        "'VIIRS', %(sat)s, 'n', 50, 10, 0.4, 0.4, 'D', '2.0NRT', "
        "ST_Translate(ST_Transform(ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), "
        "4326), 9473), %(dx)s, %(dy)s))",
        {
            "id": hashlib.sha1(label.encode()).hexdigest(),  # noqa: S324
            "sensor": sensor,
            "day": day,
            "lon": lon,
            "lat": lat,
            "acq": acquired,
            "sat": "N20" if sensor == NOAA20 else "N21",
            "dx": dx,
            "dy": dy,
        },
    )


def seed_scenario(conn: psycopg.Connection[Any]) -> None:
    """FIRMS rows matched against tests/fixtures/dea/wfs_verify.json (D1 to D9)."""
    # NOAA 20, inside the window.
    add_firms(conn, "F1", NOAA20, 116.00, -32.00, at(10, 5, 0))  # D1, 0 m, 0 min
    add_firms(conn, "F2", NOAA20, 116.10, -32.10, at(10, 6, 20), dx=800)  # D2
    add_firms(conn, "F3", NOAA20, 116.20, -32.20, at(10, 7, 0))  # D3 is NOAA 21
    add_firms(conn, "F4", NOAA20, 116.30, -32.30, at(11, 5, 0), dx=1200)  # D4
    add_firms(conn, "F5", NOAA20, 116.40, -32.40, at(11, 8, 31))  # D5, 31 min
    # NOAA 20, outside the window: not counted.
    add_firms(conn, "F10", NOAA20, 116.00, -32.00, at(16, 0, 0))  # end is exclusive
    add_firms(conn, "F11", NOAA20, 116.00, -32.00, at(8, 23, 59))
    # NOAA 21.
    add_firms(conn, "F6", NOAA21, 116.50, -32.50, at(12, 5, 30))  # D6, exactly 30 min
    add_firms(conn, "F7", NOAA21, 116.60, -32.60, at(12, 6, 0), dy=990)  # D7, 990 m
    add_firms(conn, "F8", NOAA21, 116.70, -32.70, at(9, 0, 10))  # D8 in start padding
    add_firms(conn, "F9", NOAA21, 116.80, -32.80, at(15, 23, 50))  # D9 in end padding


def _dea_feature(sat: str, lon: float, lat: float, when: datetime) -> dict[str, object]:
    return _feature(
        geometry={"type": "Point", "coordinates": [lon, lat]},
        properties={
            "datetime": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "satellite": sat,
        },
    )


def _dea_body(*features: dict[str, object]) -> bytes:
    return json.dumps(
        {"type": "FeatureCollection", "features": list(features)}
    ).encode()


def _verify_rows(
    conn: psycopg.Connection[Any], table: str = "meta.verify"
) -> list[Any]:
    return conn.execute(
        "SELECT window_start, window_end, sensor, firms_count, dea_count, matched, "
        f"match_rate, outcome FROM {table} ORDER BY verify_id"
    ).fetchall()


def _run(
    conn: psycopg.Connection[Any],
    tmp_path: Path,
    opener: Callable[..., Any],
    run_date: date = RUN_DATE,
    **kwargs: Any,
) -> verify.VerifyResult:
    return run_verify(
        conn,
        run_date,
        paths=Paths(tmp_path, tmp_path / "logs"),
        opener=opener,
        sleep=_no_sleep,
        now=ticking_now(),
        **kwargs,
    )


@pytest.fixture
def conn(db_dsn: str) -> Any:
    c = eh.migrated(db_dsn)
    try:
        yield c
    finally:
        c.close()


# --- windows and config (no database) --------------------------------------


@pytest.mark.parametrize(
    ("run_date", "start", "end"),
    [
        # Monday: the window ends on the run date itself.
        (date(2026, 11, 16), date(2026, 11, 9), date(2026, 11, 16)),
        # Sunday 22nd: the most recent Monday is the 16th.
        (date(2026, 11, 22), date(2026, 11, 9), date(2026, 11, 16)),
        # Wednesday 18th: the most recent Monday is the 16th.
        (date(2026, 11, 18), date(2026, 11, 9), date(2026, 11, 16)),
    ],
)
def test_current_window(run_date: date, start: date, end: date) -> None:
    assert current_window(run_date) == Window(start, end)
    assert (end - start).days == 7


def test_load_checks_still_loads_with_verify_table() -> None:
    names = {c.name for c in checks.load_checks()}
    assert "srid_not_9473" in names
    assert "verify" not in names and "dea" not in names


def test_load_min_match_rate_reads_the_packaged_threshold() -> None:
    assert load_min_match_rate() == 0.9


def _toml(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "checks.toml"
    path.write_text(text)
    return path


def test_load_min_match_rate_custom_value(tmp_path: Path) -> None:
    path = _toml(tmp_path, "[verify.dea]\nmin_match_rate = 1\n")
    assert load_min_match_rate(path) == 1.0


@pytest.mark.parametrize(
    "text",
    [
        "[checks.x]\nseverity = 'blocking'\n",
        "[verify]\n",
        "[verify.dea]\n",
        "[verify.dea]\nmin_match_rate = 'high'\n",
        "[verify.dea]\nmin_match_rate = true\n",
        "[verify.dea]\nmin_match_rate = 0\n",
        "[verify.dea]\nmin_match_rate = -0.5\n",
        "[verify.dea]\nmin_match_rate = 1.01\n",
    ],
)
def test_load_min_match_rate_rejects_bad_config(tmp_path: Path, text: str) -> None:
    with pytest.raises(VerifyConfigError):
        load_min_match_rate(_toml(tmp_path, text))


# --- matching against the database -----------------------------------------


@pytest.mark.db
def test_scenario_counts_and_landing(conn: Any, tmp_path: Path) -> None:
    seed_scenario(conn)
    wfs = FakeWfs({0: "wfs_verify.json"})
    result = _run(conn, tmp_path, wfs)
    # NOAA 20: FIRMS F1 to F5 are in the window (F10 is at the exclusive end,
    # F11 is a minute before the start), so firms_count = 5.
    #   F1 matches D1; F2 matches D2 (800 m, 20 min); F3 has only a NOAA 21
    #   partner; F4 is 1200 m from D4; F5 is 31 min from D5. matched = 2.
    #   dea_count = D1, D2, D4, D5 = 4. match_rate = 2 / 5 = 0.4 < 0.9.
    # NOAA 21: F6 (exactly 30 min), F7 (990 m), F8 (partner D8 in the start
    #   padding) and F9 (partner D9 in the end padding) all match.
    #   firms_count = 4, matched = 4, rate = 1.0. dea_count = D3, D6, D7 = 3
    #   (D8 and D9 are padding and are not counted).
    assert _verify_rows(conn) == [
        (WINDOW.start, WINDOW.end, NOAA20, 5, 4, 2, 0.4, "advisory"),
        (WINDOW.start, WINDOW.end, NOAA21, 4, 3, 4, 1.0, "pass"),
    ]
    assert [(r.sensor, r.outcome) for r in result.rows] == [
        (NOAA20, "advisory"),
        (NOAA21, "pass"),
    ]
    assert result.exit_code == checks.EXIT_ADVISORY
    run_ids = {str(r[0]) for r in conn.execute("SELECT run_id FROM meta.verify")}
    assert run_ids == {result.run_id}
    kind, status, counts = conn.execute(
        "SELECT kind, status, counts FROM meta.run WHERE run_id = %s", (result.run_id,)
    ).fetchone()
    assert (kind, status) == ("verify", "succeeded")
    assert counts["windows"] == {"2026-11-09": {NOAA20: "advisory", NOAA21: "pass"}}
    # One request, padded by 30 minutes on each side of the window.
    (url,) = wfs.urls
    cql = wfs.query(url)["cql_filter"][0]
    assert "datetime >= '2026-11-08T23:30:00Z'" in cql
    assert "datetime < '2026-11-16T00:30:00Z'" in cql
    # The response landed as a raw file with a fetch_log row.
    landed = sorted((tmp_path / "raw" / "dea_hotspots").glob("*/hotspots_*.json"))
    assert [p.name for p in landed] == ["hotspots_2026-11-09_2026-11-16_p000.json"]
    assert landed[0].read_bytes() == _fixture("wfs_verify.json")
    logged = conn.execute("SELECT dataset, path, run_id FROM meta.fetch_log").fetchall()
    assert len(logged) == 1
    assert logged[0][0] == "dea_hotspots"
    assert logged[0][1].endswith("hotspots_2026-11-09_2026-11-16_p000.json")
    assert logged[0][2] == result.run_id


@pytest.mark.db
@pytest.mark.parametrize(
    ("dx", "minutes", "matches"),
    [
        (0, 0, True),  # same place, same time
        (990, 0, True),  # inside 1000 m
        (1200, 0, False),  # 1200 m is outside 1000 m
        (0, 30, True),  # exactly 30 minutes apart is inclusive
        (0, 31, False),  # 31 minutes apart is outside
        (990, 30, True),  # both limits at once
    ],
)
def test_match_boundaries(
    conn: Any, tmp_path: Path, dx: float, minutes: int, matches: bool
) -> None:
    # One NOAA 20 FIRMS row dx metres and `minutes` after the one DEA detection.
    dea_time = at(10, 5, 0)
    add_firms(
        conn, "F", NOAA20, 116.0, -32.0, dea_time + timedelta(minutes=minutes), dx=dx
    )
    body = _dea_body(_dea_feature("NOAA 20", 116.0, -32.0, dea_time))
    _run(conn, tmp_path, BodyWfs(body))
    row = next(r for r in _verify_rows(conn) if r[2] == NOAA20)
    assert row[3:7] == (1, 1, int(matches), float(matches))


@pytest.mark.db
def test_no_firms_and_no_dea_is_pass_with_null_rate(conn: Any, tmp_path: Path) -> None:
    result = _run(conn, tmp_path, FakeWfs({}))
    assert _verify_rows(conn) == [
        (WINDOW.start, WINDOW.end, NOAA20, 0, 0, 0, None, "pass"),
        (WINDOW.start, WINDOW.end, NOAA21, 0, 0, 0, None, "pass"),
    ]
    assert result.exit_code == checks.EXIT_OK


@pytest.mark.db
def test_no_firms_but_dea_detections_is_advisory(conn: Any, tmp_path: Path) -> None:
    result = _run(conn, tmp_path, FakeWfs({0: "wfs_verify.json"}))
    # No FIRMS rows: NOAA 20 has 4 DEA detections in the window, NOAA 21 has 3.
    assert [(r[2], r[3], r[4], r[6], r[7]) for r in _verify_rows(conn)] == [
        (NOAA20, 0, 4, None, "advisory"),
        (NOAA21, 0, 3, None, "advisory"),
    ]
    assert result.exit_code == checks.EXIT_ADVISORY


@pytest.mark.db
def test_threshold_is_inclusive(conn: Any, tmp_path: Path) -> None:
    seed_scenario(conn)
    # NOAA 20 matches 2 of 5 = 0.4, so a threshold of 0.4 passes it.
    _run(conn, tmp_path, FakeWfs({0: "wfs_verify.json"}), min_match_rate=0.4)
    assert [r[7] for r in _verify_rows(conn)] == ["pass", "pass"]


# --- failures and re-checks -------------------------------------------------


def _assert_missed(rows: list[Any], window: Window) -> None:
    assert rows == [
        (window.start, window.end, NOAA20, None, None, None, None, "missed"),
        (window.start, window.end, NOAA21, None, None, None, None, "missed"),
    ]


@pytest.mark.db
def test_fetch_failure_writes_missed_rows(conn: Any, tmp_path: Path) -> None:
    opener = FailingOpener()
    result = _run(conn, tmp_path, opener)
    _assert_missed(_verify_rows(conn), WINDOW)
    assert result.exit_code == checks.EXIT_ADVISORY
    assert opener.calls == 5
    status, counts = conn.execute(
        "SELECT status, counts FROM meta.run WHERE run_id = %s", (result.run_id,)
    ).fetchone()
    assert status == "succeeded"
    assert counts["missed"] == [{"window": "2026-11-09", "error": "FetchError"}]
    assert not (tmp_path / "raw").exists()


@pytest.mark.db
def test_ows_exception_body_writes_missed_rows(conn: Any, tmp_path: Path) -> None:
    body = (
        b'<?xml version="1.0"?><ows:ExceptionReport>secret detail</ows:ExceptionReport>'
    )
    result = _run(conn, tmp_path, BodyWfs(body))
    _assert_missed(_verify_rows(conn), WINDOW)
    counts = conn.execute(
        "SELECT counts FROM meta.run WHERE run_id = %s", (result.run_id,)
    ).fetchone()[0]
    assert counts["missed"] == [{"window": "2026-11-09", "error": "DeaResponseError"}]
    assert "secret detail" not in json.dumps(counts)


@pytest.mark.db
def test_missed_window_is_rechecked_next_week(conn: Any, tmp_path: Path) -> None:
    first = _run(conn, tmp_path, FailingOpener(), run_date=date(2026, 11, 9))
    _assert_missed(_verify_rows(conn), PREV_WINDOW)
    assert first.exit_code == checks.EXIT_ADVISORY

    wfs = FakeWfs({})
    second = _run(conn, tmp_path, wfs)
    # Two requests: the old window first, then the current one.
    first_cql, second_cql = (wfs.query(u)["cql_filter"][0] for u in wfs.urls)
    assert "datetime >= '2026-11-01T23:30:00Z'" in first_cql
    assert "datetime >= '2026-11-08T23:30:00Z'" in second_cql
    assert len(wfs.urls) == 2
    # Append only: 2 missed rows, then 2 rows for the old window, 2 for the new.
    rows = _verify_rows(conn)
    assert len(rows) == 6
    assert [r[7] for r in rows] == ["missed", "missed", "pass", "pass", "pass", "pass"]
    assert [r[0] for r in rows[2:]] == [PREV_WINDOW.start] * 2 + [WINDOW.start] * 2
    latest = _verify_rows(conn, "meta.verify_latest")
    assert sorted((r[0], r[2], r[7]) for r in latest) == [
        (PREV_WINDOW.start, NOAA20, "pass"),
        (PREV_WINDOW.start, NOAA21, "pass"),
        (WINDOW.start, NOAA20, "pass"),
        (WINDOW.start, NOAA21, "pass"),
    ]
    assert second.exit_code == checks.EXIT_OK

    # Rechecked successfully: the week after fetches only the current window.
    wfs3 = FakeWfs({})
    _run(conn, tmp_path, wfs3, run_date=date(2026, 11, 23))
    assert len(wfs3.urls) == 1
    assert len(_verify_rows(conn)) == 8


@pytest.mark.db
def test_recheck_limit_is_eight_weeks(conn: Any, tmp_path: Path) -> None:
    # Missed windows [09-07, 09-14) and [09-14, 09-21), current start is 11-09.
    # The recheck range is 09-14 (11-09 minus 56 days) to 11-02 inclusive.
    _run(conn, tmp_path, FailingOpener(), run_date=date(2026, 9, 14))
    _run(conn, tmp_path, FailingOpener(), run_date=date(2026, 9, 21))
    wfs = FakeWfs({})
    _run(conn, tmp_path, wfs)
    assert len(wfs.urls) == 2  # the 09-14 window and the current one
    latest = {(r[0], r[2]): r[7] for r in _verify_rows(conn, "meta.verify_latest")}
    assert latest[(date(2026, 9, 7), NOAA20)] == "missed"
    assert latest[(date(2026, 9, 14), NOAA20)] == "pass"
    assert latest[(date(2026, 11, 9), NOAA20)] == "pass"


@pytest.mark.db
def test_other_errors_fail_the_run_and_propagate(
    conn: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("disk gone")

    monkeypatch.setattr(verify.landing, "store_raw", boom)
    with pytest.raises(RuntimeError, match="disk gone"):
        _run(conn, tmp_path, FakeWfs({0: "wfs_page2.json"}))
    status, step = conn.execute("SELECT status, failed_step FROM meta.run").fetchone()
    assert (status, step) == ("failed", "fetch:dea")
    assert _verify_rows(conn) == []


# --- schema ----------------------------------------------------------------


@pytest.mark.db
def test_meta_verify_exists_and_rejects_inconsistent_rows(conn: Any) -> None:
    assert conn.execute("SELECT to_regclass('meta.verify_latest')").fetchone()[0]
    run_id = "00000000-0000-0000-0000-000000000001"
    conn.execute("INSERT INTO meta.run (run_id, kind) VALUES (%s, 'verify')", (run_id,))
    insert = (
        "INSERT INTO meta.verify (run_id, window_start, window_end, sensor, "
        "firms_count, dea_count, matched, match_rate, outcome) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
    )
    start, end = date(2026, 11, 9), date(2026, 11, 16)
    bad = [
        (start, end, NOAA20, 5, 4, 2, 0.4, "missed"),  # missed with counts
        (start, end, NOAA20, None, None, None, None, "pass"),  # pass without counts
        (start, end, NOAA20, 5, 4, 6, 1.0, "pass"),  # matched above firms_count
        (start, end, NOAA20, 5, 4, 2, 0.9, "advisory"),  # rate does not match
        (start, end, NOAA20, 5, 4, 2, None, "advisory"),  # NULL rate, firms > 0
        (start, end, NOAA20, 0, 0, 0, 0.0, "pass"),  # rate given, firms = 0
        (start, end + timedelta(days=1), NOAA20, 5, 4, 2, 0.4, "advisory"),
        (start, end, "", 5, 4, 2, 0.4, "advisory"),
        (start, end, NOAA20, 5, 4, 2, 0.4, "maybe"),
    ]
    for row in bad:
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(insert, (run_id, *row))
    conn.execute(insert, (run_id, start, end, NOAA20, 5, 4, 2, 0.4, "advisory"))
    conn.execute(insert, (run_id, start, end, NOAA20, 0, 0, 0, None, "pass"))
    conn.execute(insert, (run_id, start, end, NOAA20, None, None, None, None, "missed"))
    latest = conn.execute(
        "SELECT outcome FROM meta.verify_latest WHERE sensor = %s", (NOAA20,)
    ).fetchall()
    assert latest == [("missed",)]


# --- verify-dea command ----------------------------------------------------


@pytest.fixture
def cli_env(
    conn: Any, db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Migrated database, tmp data and log roots, a fast clock and no sleeping."""
    monkeypatch.setenv("FIRE_EXPOSURE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("FIRE_EXPOSURE_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("FIRE_EXPOSURE_DSN", db_dsn)
    monkeypatch.setattr(verify_dea, "NOW", ticking_now())
    monkeypatch.setattr(verify_dea, "SLEEP", _no_sleep)
    return tmp_path


def run_cli(*args: str) -> Any:
    return CliRunner().invoke(build_app(), ["verify-dea", *args])


@pytest.mark.db
def test_cli_advisory_exits_four_and_prints_table(
    conn: Any, cli_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_scenario(conn)
    monkeypatch.setattr(verify_dea, "OPENER", FakeWfs({0: "wfs_verify.json"}))
    result = run_cli("--date", "2026-11-16")
    assert result.exit_code == checks.EXIT_ADVISORY, result.output
    lines = result.output.splitlines()
    assert lines[0].split() == [
        "window_start",
        "window_end",
        "sensor",
        "firms",
        "dea",
        "matched",
        "rate",
        "outcome",
    ]
    assert lines[1].split() == [
        "2026-11-09",
        "2026-11-16",
        NOAA20,
        "5",
        "4",
        "2",
        "0.400",
        "advisory",
    ]
    assert lines[2].split()[-2:] == ["1.000", "pass"]
    assert lines[-1] == "verify-dea 2026-11-16: 1 pass, 1 advisory, 0 missed"
    assert len(_verify_rows(conn)) == 2
    assert (cli_env / "logs").is_dir()


@pytest.mark.db
def test_cli_all_pass_exits_zero(
    conn: Any, cli_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(verify_dea, "OPENER", FakeWfs({}))
    result = run_cli("--date", "2026-11-16")
    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[-1] == (
        "verify-dea 2026-11-16: 2 pass, 0 advisory, 0 missed"
    )
    assert [r[7] for r in _verify_rows(conn)] == ["pass", "pass"]
    assert [r[6] for r in _verify_rows(conn)] == [None, None]
    assert "-" in result.output.splitlines()[1].split()


@pytest.mark.db
def test_cli_fetch_failure_writes_missed_and_exits_four(
    conn: Any, cli_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opener = FailingOpener()
    monkeypatch.setattr(verify_dea, "OPENER", opener)
    result = run_cli("--date", "2026-11-16")
    assert result.exit_code == checks.EXIT_ADVISORY, result.output
    assert [r[7] for r in _verify_rows(conn)] == ["missed", "missed"]
    assert result.output.splitlines()[-1] == (
        "verify-dea 2026-11-16: 0 pass, 0 advisory, 2 missed"
    )
    assert opener.calls == 5


@pytest.mark.db
def test_cli_database_error_exits_one_without_the_dsn(
    cli_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = "host=127.0.0.1 port=1 user=nobody password=hunter2pass dbname=none"
    monkeypatch.setattr(verify_dea, "OPENER", FakeWfs({}))
    result = run_cli("--date", "2026-11-16", "--dsn", bad)
    assert result.exit_code == 1
    assert "hunter2pass" not in result.output
    assert bad not in result.output


def test_cli_without_dsn_exits_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    monkeypatch.setenv("FIRE_EXPOSURE_LOG_ROOT", str(tmp_path))
    result = run_cli("--date", "2026-11-16")
    assert result.exit_code == 2
    assert "DSN" in result.output


def test_cli_bad_date_exits_two(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRE_EXPOSURE_DSN", "dbname=unused")
    result = run_cli("--date", "16/11/2026")
    assert result.exit_code == 2
    assert "invalid --date" in result.output


def test_cli_discovery_lists_verify_dea() -> None:
    result = CliRunner().invoke(build_app(), ["--help"])
    assert result.exit_code == 0
    assert "verify-dea" in result.output


# --- Dagster job, schedule and step ----------------------------------------


def test_verify_dea_weekly_schedule_metadata() -> None:
    schedule = definitions.verify_dea_weekly
    assert schedule.cron_schedule == "13 3 * * 1"
    assert schedule.execution_timezone == "UTC"
    assert schedule.default_status == dg.DefaultScheduleStatus.STOPPED
    assert schedule.job_name == "verify_dea_job"
    assert definitions.defs.resolve_job_def("verify_dea_job") is not None
    start = datetime(2026, 11, 21, tzinfo=UTC)
    ticks = cron_string_iterator(start.timestamp(), "13 3 * * 1", "UTC")
    fires = [next(ticks) for _ in range(3)]
    assert fires == [
        datetime(2026, 11, 23, 3, 13, tzinfo=UTC),
        datetime(2026, 11, 30, 3, 13, tzinfo=UTC),
        datetime(2026, 12, 7, 3, 13, tzinfo=UTC),
    ]
    assert all(fire.weekday() == 0 for fire in fires)


def test_verify_dea_weekly_tick_requests_the_tick_date() -> None:
    data = test_orchestration._tick(
        definitions.verify_dea_weekly, datetime(2026, 11, 23, 3, 13, tzinfo=UTC)
    )
    requests = list(data.run_requests)
    assert len(requests) == 1
    config = requests[0].run_config["ops"]["verify_dea"]["config"]
    assert config["run_date"] == "2026-11-23"
    assert requests[0].run_key == "verify-dea:2026-11-23"


@pytest.mark.db
def test_step_verify_dea_writes_rows(conn: Any, db_dsn: str, tmp_path: Path) -> None:
    seed_scenario(conn)
    result = steps.verify_dea(
        db_dsn,
        RUN_DATE,
        paths=Paths(data_root=tmp_path, log_root=tmp_path),
        opener=FakeWfs({0: "wfs_verify.json"}),
    )
    assert [(r.sensor, r.outcome) for r in result.rows] == [
        (NOAA20, "advisory"),
        (NOAA21, "pass"),
    ]
    assert len(_verify_rows(conn)) == 2


@pytest.mark.db
def test_op_succeeds_on_advisory_and_reports_outcomes(
    conn: Any, db_dsn: str, tmp_path: Path
) -> None:
    seed_scenario(conn)
    context = dg.build_op_context(
        resources={
            "database": Database(dsn=db_dsn),
            "paths": DataPaths(
                data_root=str(tmp_path / "data"), log_root=str(tmp_path / "logs")
            ),
            "opener": FakeWfs({0: "wfs_verify.json"}),
        }
    )
    definitions.verify_dea(context, definitions.VerifyDeaConfig(run_date="2026-11-16"))
    metadata = context.get_output_metadata("result")
    assert metadata["outcomes"].value == [
        {"window_start": "2026-11-09", "sensor": NOAA20, "outcome": "advisory"},
        {"window_start": "2026-11-09", "sensor": NOAA21, "outcome": "pass"},
    ]
    assert metadata["run_id"] == _verify_run_id(conn)


def _verify_run_id(conn: Any) -> str:
    row = conn.execute("SELECT run_id::text FROM meta.run").fetchone()
    return str(row[0])
