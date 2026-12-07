"""Tests for the one-slice-per-transaction FIRMS hotspot loader."""

import dataclasses
import hashlib
import logging
import threading
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

import psycopg
import pytest
from psycopg.pq import TransactionStatus

from fire_exposure.db import connect, migrate
from fire_exposure.load import hotspots
from fire_exposure.load.hotspots import (
    DATE_LOCK_NAMESPACE,
    EmptySliceError,
    SliceDateError,
    SliceDowngradeError,
    SliceMeta,
    date_lock_key,
    replace_slice,
    validate_slice,
)
from fire_exposure.sources.firms_parse import Hotspot, hotspot_id, parse_hotspots

DAY = date(2026, 1, 15)
SENSOR = "VIIRS_SNPP"
INT4_MIN = -(2**31)
INT4_MAX = 2**31 - 1


def make_row(
    i: int,
    *,
    day: date = DAY,
    hour: int = 5,
    minute: int = 30,
    frp: float = 10.0,
    type_: int | None = None,
    version: str = "2.0NRT",
    instrument: str = "VIIRS",
    satellite: str = "N",
    confidence_raw: str = "n",
    confidence_pct: float = 50.0,
    tz: timezone = UTC,
    bright_ti4: float | None = None,
    bright_ti5: float | None = None,
    brightness: float | None = None,
    bright_t31: float | None = None,
) -> Hotspot:
    if bright_ti4 is bright_ti5 is brightness is bright_t31 is None:
        if instrument == "MODIS":
            brightness = 340.0 + i / 10
            bright_t31 = 295.0 + i / 10
        else:
            bright_ti4 = 330.0 + i / 10
            bright_ti5 = 300.0 + i / 10
    at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC).astimezone(tz)
    lon = 116.0 + i / 100
    lat = -31.9
    return Hotspot(
        lon=lon,
        lat=lat,
        acquired_at=at,
        instrument=instrument,
        satellite=satellite,
        confidence_pct=confidence_pct,
        confidence_raw=confidence_raw,
        frp=frp,
        scan=0.39,
        track=0.36,
        daynight="D",
        version=version,
        type=type_,
        bright_ti4=bright_ti4,
        bright_ti5=bright_ti5,
        brightness=brightness,
        bright_t31=bright_t31,
        hotspot_id=hotspot_id(
            lon=lon,
            lat=lat,
            acquired_at=at,
            instrument=instrument,
            satellite=satellite,
        ),
    )


def _digest(tag: str) -> str:
    return hashlib.sha256(tag.encode()).hexdigest()


def nrt_meta(tag: str, sensor: str = SENSOR) -> SliceMeta:
    return SliceMeta(
        product="NRT",
        source=f"{sensor}_NRT",
        version="2.0NRT",
        sha256=_digest(tag),
        run_id=f"run-{tag}",
    )


def sp_meta(tag: str, sensor: str = SENSOR) -> SliceMeta:
    return SliceMeta(
        product="SP",
        source=f"{sensor}_SP",
        version="2",
        sha256=_digest(tag),
        run_id=f"run-{tag}",
    )


def checksum(conn: psycopg.Connection[Any]) -> Any:
    row = conn.execute(
        "SELECT md5(string_agg(h::text, '|' ORDER BY hotspot_id)) FROM core.hotspot h"
    ).fetchone()
    assert row is not None
    return row[0]


def slice_rows(conn: psycopg.Connection[Any]) -> list[tuple[Any, ...]]:
    return conn.execute(
        "SELECT sensor, utc_date, product, source, version, sha256, row_count, "
        "run_id, loaded_at FROM core.hotspot_slice ORDER BY sensor, utc_date"
    ).fetchall()


def state(conn: psycopg.Connection[Any]) -> tuple[Any, list[tuple[Any, ...]]]:
    return checksum(conn), slice_rows(conn)


def ids(conn: psycopg.Connection[Any]) -> set[str]:
    return {r[0] for r in conn.execute("SELECT hotspot_id FROM core.hotspot")}


def count(conn: psycopg.Connection[Any]) -> int:
    row = conn.execute("SELECT count(*) FROM core.hotspot").fetchone()
    assert row is not None
    return int(row[0])


@pytest.fixture
def conn(db_dsn: str) -> Iterator[psycopg.Connection[Any]]:
    c = connect(db_dsn)
    try:
        migrate(c)
        yield c
    finally:
        c.close()


# ---- pure validation ----


@pytest.mark.parametrize(
    ("sensor", "meta"),
    [
        (SENSOR, dataclasses.replace(nrt_meta("a"), product="XX")),  # type: ignore[arg-type]
        (SENSOR, dataclasses.replace(nrt_meta("a"), sha256=_digest("a").upper())),
        (SENSOR, dataclasses.replace(nrt_meta("a"), sha256=_digest("a")[:63])),
        (SENSOR, dataclasses.replace(nrt_meta("a"), source="VIIRS_SNPP_SP")),
        (
            "GOES",
            SliceMeta("NRT", "GOES_NRT", "2.0NRT", _digest("a"), None),
        ),
        (SENSOR, dataclasses.replace(nrt_meta("a"), version="")),
    ],
    ids=["product", "upper-sha", "short-sha", "source", "sensor", "version"],
)
def test_validate_slice_rejects_bad_meta(sensor: str, meta: SliceMeta) -> None:
    with pytest.raises(ValueError):
        validate_slice(sensor, DAY, meta, [make_row(1)])


def test_validate_slice_rejects_datetime_as_date() -> None:
    with pytest.raises(TypeError):
        validate_slice(SENSOR, datetime(2026, 1, 15, tzinfo=UTC), nrt_meta("a"), [])  # type: ignore[arg-type]


def test_validate_slice_rejects_naive_timestamp() -> None:
    row = dataclasses.replace(make_row(1), acquired_at=datetime(2026, 1, 15, 5, 30))
    with pytest.raises(SliceDateError):
        validate_slice(SENSOR, DAY, nrt_meta("a"), [row])


def test_validate_slice_uses_the_utc_date() -> None:
    plus8 = timezone(timedelta(hours=8))
    row = make_row(1, hour=23, tz=plus8)
    assert row.acquired_at.date() == DAY + timedelta(days=1)
    unique, collapsed, conflicts = validate_slice(SENSOR, DAY, nrt_meta("a"), [row])
    assert unique == (row,)
    assert collapsed == 0
    assert conflicts == 0


def test_validate_slice_rejects_other_utc_date() -> None:
    row = make_row(2, day=DAY + timedelta(days=1), hour=0, minute=10)
    with pytest.raises(SliceDateError) as info:
        validate_slice(SENSOR, DAY, nrt_meta("a"), [row])
    assert row.hotspot_id in str(info.value)


def test_validate_slice_collapses_equal_duplicates() -> None:
    row = make_row(1)
    assert validate_slice(SENSOR, DAY, nrt_meta("a"), [row, row]) == (
        (row,),
        1,
        0,
    )


def test_validate_slice_resolves_conflicting_duplicates_by_confidence_then_frp() -> (
    None
):
    meta = nrt_meta("a")
    low, high = make_row(1, frp=10.0), make_row(1, frp=11.0)
    other = make_row(2)
    # Higher frp wins when confidence ties, and sits at the first-seen position.
    assert validate_slice(SENSOR, DAY, meta, [low, other, high]) == (
        (high, other),
        0,
        1,
    )
    # Higher confidence_pct wins even with a lower frp.
    sure = make_row(1, frp=1.0, confidence_pct=90.0)
    assert validate_slice(SENSOR, DAY, meta, [high, sure]) == ((sure,), 0, 1)
    # Equal confidence and frp keep the first seen.
    first = make_row(1, bright_ti4=330.0)
    second = make_row(1, bright_ti4=331.0)
    assert validate_slice(SENSOR, DAY, meta, [first, second]) == ((first,), 0, 1)


def test_validate_slice_conflict_resolution_is_order_independent() -> None:
    meta = nrt_meta("a")
    low, high = make_row(1, frp=10.0), make_row(1, frp=11.0)
    assert validate_slice(SENSOR, DAY, meta, [low, high])[0] == (high,)
    assert validate_slice(SENSOR, DAY, meta, [high, low])[0] == (high,)
    sure = make_row(1, frp=1.0, confidence_pct=90.0)
    assert validate_slice(SENSOR, DAY, meta, [sure, high])[0] == (sure,)
    assert validate_slice(SENSOR, DAY, meta, [high, sure])[0] == (sure,)


def test_validate_slice_logs_conflict_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger="fire_exposure.load.hotspots")
    first, second = make_row(1, frp=10.0), make_row(1, frp=11.0)
    validate_slice(SENSOR, DAY, nrt_meta("a"), [first, second])
    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(messages) == 1
    assert first.hotspot_id in messages[0]
    assert "frp" in messages[0]


def test_validate_slice_names_bright_ti4_in_conflict(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger="fire_exposure.load.hotspots")
    first, second = make_row(1, bright_ti4=330.0), make_row(1, bright_ti4=331.0)
    assert validate_slice(SENSOR, DAY, nrt_meta("a"), [first, second]) == (
        (first,),
        0,
        1,
    )
    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(messages) == 1
    assert first.hotspot_id in messages[0]
    assert "bright_ti4" in messages[0]
    assert "frp" not in messages[0]


def test_date_lock_key() -> None:
    key = date_lock_key(DAY)
    assert key == (DATE_LOCK_NAMESPACE, DAY.toordinal())
    assert all(INT4_MIN <= part <= INT4_MAX for part in key)


# ---- database ----


@pytest.mark.db
def test_schema_has_srid_and_indexes(conn: psycopg.Connection[Any]) -> None:
    row = conn.execute("SELECT Find_SRID('core', 'hotspot', 'geom')").fetchone()
    assert row == (9473,)
    defs = [
        r[0]
        for r in conn.execute(
            "SELECT indexdef FROM pg_indexes "
            "WHERE schemaname = 'core' AND tablename = 'hotspot'"
        )
    ]
    assert any("USING gist (geom)" in d for d in defs)
    assert any("USING btree (sensor, utc_date)" in d for d in defs)

    replace_slice(conn, SENSOR, DAY, nrt_meta("a"), [make_row(1)])
    ok = conn.execute(
        "SELECT ST_SRID(geom) = 9473 AND ST_Equals(geom, ST_Transform("
        "ST_SetSRID(ST_MakePoint(longitude, latitude), 4326), 9473)) "
        "FROM core.hotspot"
    ).fetchone()
    assert ok == (True,)


@pytest.mark.db
def test_same_body_twice_is_unchanged(conn: psycopg.Connection[Any]) -> None:
    rows = [make_row(i) for i in (1, 2, 3)]
    first = replace_slice(conn, SENSOR, DAY, nrt_meta("a"), rows)
    assert (first.action, first.row_count) == ("created", 3)
    before = state(conn)
    again = replace_slice(
        conn,
        SENSOR,
        DAY,
        dataclasses.replace(nrt_meta("a"), run_id="run-other"),
        rows,
    )
    assert again.action == "unchanged"
    assert again.row_count == 3
    after = state(conn)
    assert after == before
    assert len(after[1]) == 1
    assert after[1][0][7] == "run-a"


@pytest.mark.db
def test_same_rows_new_sha_replaces_identically(
    conn: psycopg.Connection[Any],
) -> None:
    rows = [make_row(i) for i in (1, 2, 3)]
    replace_slice(conn, SENSOR, DAY, nrt_meta("a"), rows)
    before = checksum(conn)
    result = replace_slice(conn, SENSOR, DAY, nrt_meta("b"), rows)
    assert result.action == "replaced"
    assert checksum(conn) == before
    assert slice_rows(conn)[0][5] == _digest("b")


@pytest.mark.db
def test_sp_replaces_nrt(conn: psycopg.Connection[Any]) -> None:
    replace_slice(conn, SENSOR, DAY, nrt_meta("a"), [make_row(i) for i in (1, 2, 3)])
    sp_rows = [
        make_row(3, type_=0, version="2", frp=42.0),
        make_row(4, type_=0, version="2"),
    ]
    result = replace_slice(conn, SENSOR, DAY, sp_meta("sp"), sp_rows)
    assert result.action == "replaced"
    assert ids(conn) == {r.hotspot_id for r in sp_rows}
    rows = conn.execute("SELECT type, version, frp FROM core.hotspot").fetchall()
    assert all(r[0] == 0 and r[1] == "2" for r in rows)
    assert 42.0 in {r[2] for r in rows}
    sl = slice_rows(conn)
    assert len(sl) == 1
    assert sl[0][2:5] == ("SP", "VIIRS_SNPP_SP", "2")
    assert sl[0][6] == 2


@pytest.mark.db
def test_nrt_never_overwrites_sp(conn: psycopg.Connection[Any]) -> None:
    replace_slice(
        conn,
        SENSOR,
        DAY,
        sp_meta("sp"),
        [make_row(i, type_=0, version="2") for i in (1, 2)],
    )
    before = state(conn)
    with pytest.raises(SliceDowngradeError):
        replace_slice(conn, SENSOR, DAY, nrt_meta("n"), [make_row(5)])
    assert state(conn) == before


@pytest.mark.db
def test_empty_nrt_over_non_empty_needs_allow_empty(
    conn: psycopg.Connection[Any],
) -> None:
    replace_slice(conn, SENSOR, DAY, nrt_meta("a"), [make_row(1), make_row(2)])
    before = state(conn)
    with pytest.raises(EmptySliceError):
        replace_slice(conn, SENSOR, DAY, nrt_meta("empty"), [])
    assert state(conn) == before
    result = replace_slice(conn, SENSOR, DAY, nrt_meta("empty"), [], allow_empty=True)
    assert result.action == "replaced"
    assert count(conn) == 0
    sl = slice_rows(conn)
    assert sl[0][6] == 0
    assert sl[0][2] == "NRT"


@pytest.mark.db
def test_empty_sp_over_nrt_is_authoritative(conn: psycopg.Connection[Any]) -> None:
    replace_slice(conn, SENSOR, DAY, nrt_meta("a"), [make_row(1), make_row(2)])
    result = replace_slice(conn, SENSOR, DAY, sp_meta("sp"), [])
    assert result.action == "replaced"
    assert result.row_count == 0
    assert count(conn) == 0
    sl = slice_rows(conn)
    assert sl[0][2] == "SP"
    assert sl[0][6] == 0


@pytest.mark.db
def test_empty_first_body_creates_empty_slice(conn: psycopg.Connection[Any]) -> None:
    result = replace_slice(conn, SENSOR, DAY, nrt_meta("a"), [])
    assert (result.action, result.row_count) == ("created", 0)
    assert slice_rows(conn)[0][6] == 0


@pytest.mark.db
def test_next_day_row_refuses_the_body(conn: psycopg.Connection[Any]) -> None:
    replace_slice(conn, SENSOR, DAY, nrt_meta("a"), [make_row(1), make_row(2)])
    before = state(conn)
    bad = [make_row(3), make_row(4, day=DAY + timedelta(days=1))]
    with pytest.raises(SliceDateError):
        replace_slice(conn, SENSOR, DAY, nrt_meta("b"), bad)
    assert state(conn) == before


@pytest.mark.db
def test_duplicates(
    conn: psycopg.Connection[Any], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="fire_exposure.load.hotspots")
    result = replace_slice(
        conn, SENSOR, DAY, nrt_meta("a"), [make_row(1), make_row(1), make_row(2)]
    )
    assert result.duplicates_collapsed == 1
    assert result.row_count == 2
    assert count(conn) == 2
    messages = [
        r.getMessage() for r in caplog.records if r.getMessage().startswith("collapsed")
    ]
    assert messages == [
        "collapsed 1 identical duplicate rows for VIIRS_SNPP 2026-01-15"
    ]

    d = DAY + timedelta(days=1)
    caplog.clear()
    caplog.set_level(logging.WARNING, logger="fire_exposure.load.hotspots")
    clash = [make_row(5, day=d), make_row(5, day=d, frp=99.0)]
    clashed = replace_slice(conn, SENSOR, d, nrt_meta("b"), clash)
    assert (clashed.row_count, clashed.conflicts_resolved) == (1, 1)
    assert clashed.duplicates_collapsed == 0
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "frp" in warnings[0]
    assert clash[0].hotspot_id in warnings[0]
    loaded = conn.execute(
        "SELECT frp FROM core.hotspot WHERE sensor = %s AND utc_date = %s", (SENSOR, d)
    ).fetchall()
    assert loaded == [(99.0,)]


NOAA20_HEADER = (
    "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,"
    "instrument,confidence,version,bright_ti5,frp,daynight"
)


@pytest.mark.db
def test_real_noaa20_conflicting_pairs_load(conn: psycopg.Connection[Any]) -> None:
    """Two genuinely separate detections share an id; one row of each pair loads."""
    text = "\n".join(
        [
            NOAA20_HEADER,
            "-19.5337,123.60883,343.33,0.35,0.57,2026-12-04,1628,N20,VIIRS,n,2.0NRT,266.53,5.38,N",
            "-19.5337,123.60883,345.04,0.35,0.57,2026-12-04,1628,N20,VIIRS,n,2.0NRT,268.81,4.43,N",
            "-19.52851,123.61006,346.7,0.35,0.57,2026-12-04,1628,N20,VIIRS,n,2.0NRT,273.06,10.42,N",
            "-19.52851,123.61006,349.99,0.35,0.57,2026-12-04,1628,N20,VIIRS,n,2.0NRT,274.28,11.2,N",
            "-31.9,116.2,340.1,0.39,0.36,2026-12-04,0210,N20,VIIRS,n,2.0NRT,290.2,7.5,D",
        ]
    )
    day = date(2026, 12, 4)
    rows = parse_hotspots("VIIRS_NOAA20_NRT", text)
    assert len(rows) == 5
    meta = SliceMeta(
        product="NRT",
        source="VIIRS_NOAA20_NRT",
        version="2.0NRT",
        sha256=_digest("noaa20-2026-12-04"),
        run_id="run-noaa20",
    )
    result = replace_slice(conn, "VIIRS_NOAA20", day, meta, rows)
    assert result.row_count == 3
    assert result.conflicts_resolved == 2
    assert count(conn) == 3
    frps = {
        r[0]
        for r in conn.execute(
            "SELECT frp FROM core.hotspot WHERE sensor = 'VIIRS_NOAA20'"
        )
    }
    assert {5.38, 11.2} <= frps
    assert not {4.43, 10.42} & frps


@pytest.mark.db
def test_failure_during_copy_keeps_previous_rows(
    conn: psycopg.Connection[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    replace_slice(conn, SENSOR, DAY, nrt_meta("a"), [make_row(i) for i in (1, 2, 3)])
    before = state(conn)
    real = hotspots.copy_rows
    seen: list[int] = []

    class InjectedCopyError(Exception):
        pass

    def fake(
        c: psycopg.Connection[Any],
        sensor: str,
        utc_date: date,
        rows: Any,
    ) -> int:
        row = c.execute(
            "SELECT count(*) FROM core.hotspot WHERE sensor = %s AND utc_date = %s",
            (sensor, utc_date),
        ).fetchone()
        assert row is not None
        seen.append(row[0])
        real(c, sensor, utc_date, rows[:1])
        raise InjectedCopyError

    monkeypatch.setattr(hotspots, "copy_rows", fake)
    with pytest.raises(InjectedCopyError):
        replace_slice(
            conn,
            SENSOR,
            DAY,
            sp_meta("sp"),
            [make_row(4, type_=0, version="2"), make_row(5, type_=0, version="2")],
        )
    assert seen == [0]
    assert state(conn) == before
    assert conn.info.transaction_status == TransactionStatus.IDLE


@pytest.mark.db
def test_sensors_are_independent(conn: psycopg.Connection[Any]) -> None:
    modis_rows = [
        make_row(
            i,
            instrument="MODIS",
            satellite="T",
            confidence_raw="80",
            confidence_pct=80.0,
            version="6.1NRT",
        )
        for i in (10, 11)
    ]
    replace_slice(conn, SENSOR, DAY, nrt_meta("v"), [make_row(1), make_row(2)])
    replace_slice(conn, "MODIS", DAY, nrt_meta("m", "MODIS"), modis_rows)
    modis_before = (
        conn.execute(
            "SELECT h::text FROM core.hotspot h WHERE sensor = 'MODIS' "
            "ORDER BY hotspot_id"
        ).fetchall(),
        [r for r in slice_rows(conn) if r[0] == "MODIS"],
    )
    replace_slice(conn, SENSOR, DAY, sp_meta("sp"), [make_row(3, type_=0, version="2")])
    modis_after = (
        conn.execute(
            "SELECT h::text FROM core.hotspot h WHERE sensor = 'MODIS' "
            "ORDER BY hotspot_id"
        ).fetchall(),
        [r for r in slice_rows(conn) if r[0] == "MODIS"],
    )
    assert modis_after == modis_before
    assert len(modis_after[0]) == 2


@pytest.mark.db
def test_connection_checks(conn: psycopg.Connection[Any], db_dsn: str) -> None:
    plain = psycopg.connect(db_dsn)
    try:
        with pytest.raises(RuntimeError, match="autocommit"):
            replace_slice(plain, SENSOR, DAY, nrt_meta("a"), [make_row(1)])
    finally:
        plain.close()
    with conn.transaction(), pytest.raises(RuntimeError):
        replace_slice(conn, SENSOR, DAY, nrt_meta("a"), [make_row(1)])
    assert slice_rows(conn) == []


def _run_in_thread(
    target_conn: psycopg.Connection[Any],
    sensor: str,
    utc_date: date,
    row: Hotspot,
    results: list[Any],
    errors: list[BaseException],
) -> threading.Thread:
    def work() -> None:
        try:
            results.append(
                replace_slice(
                    target_conn, sensor, utc_date, nrt_meta("lock", sensor), [row]
                )
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    return t


@pytest.mark.db
def test_date_lock_blocks_other_loader(
    conn: psycopg.Connection[Any], db_dsn: str
) -> None:
    a = psycopg.connect(db_dsn)
    b = connect(db_dsn)
    results: list[Any] = []
    errors: list[BaseException] = []
    t: threading.Thread | None = None
    try:
        a.execute("SELECT pg_advisory_xact_lock(%s, %s)", date_lock_key(DAY))
        t = _run_in_thread(
            b,
            "VIIRS_NOAA20",
            DAY,
            make_row(7, satellite="N20"),
            results,
            errors,
        )
        t.join(1.0)
        assert t.is_alive()
        a.commit()
        t.join(10.0)
        assert not t.is_alive()
        assert errors == []
        assert results[0].action == "created"
    finally:
        a.close()
        if t is not None:
            t.join(10.0)
        b.close()


@pytest.mark.db
def test_date_lock_does_not_block_other_date(
    conn: psycopg.Connection[Any], db_dsn: str
) -> None:
    a = psycopg.connect(db_dsn)
    b = connect(db_dsn)
    results: list[Any] = []
    errors: list[BaseException] = []
    t: threading.Thread | None = None
    other = DAY + timedelta(days=1)
    try:
        a.execute("SELECT pg_advisory_xact_lock(%s, %s)", date_lock_key(DAY))
        t = _run_in_thread(
            b,
            "VIIRS_NOAA20",
            other,
            make_row(7, day=other, satellite="N20"),
            results,
            errors,
        )
        t.join(10.0)
        assert not t.is_alive()
        assert errors == []
        assert results[0].action == "created"
    finally:
        a.close()
        if t is not None:
            t.join(10.0)
        b.close()


# ---- brightness columns ----

BRIGHT_COLUMNS = ("bright_ti4", "bright_ti5", "brightness", "bright_t31")


def modis_rows(ids_: tuple[int, ...] = (4, 5)) -> list[Hotspot]:
    return [
        make_row(
            i,
            instrument="MODIS",
            satellite="Terra",
            confidence_raw="50",
            confidence_pct=50.0,
        )
        for i in ids_
    ]


def load_mixed(
    conn: psycopg.Connection[Any], tag: str = "a"
) -> tuple[list[Hotspot], list[Hotspot]]:
    viirs = [make_row(i) for i in (1, 2, 3)]
    modis = modis_rows()
    replace_slice(conn, SENSOR, DAY, nrt_meta(tag), viirs)
    replace_slice(conn, "MODIS", DAY, nrt_meta(tag, sensor="MODIS"), modis)
    return viirs, modis


@pytest.mark.db
def test_brightness_round_trips(conn: psycopg.Connection[Any]) -> None:
    viirs, modis = load_mixed(conn)
    stored = {
        r[0]: r[1:]
        for r in conn.execute(
            "SELECT hotspot_id, bright_ti4, bright_ti5, brightness, bright_t31 "
            "FROM core.hotspot"
        )
    }
    assert len(stored) == len(viirs) + len(modis)
    for row in (*viirs, *modis):
        assert stored[row.hotspot_id] == (
            row.bright_ti4,
            row.bright_ti5,
            row.brightness,
            row.bright_t31,
        )
    assert all(r.brightness is None and r.bright_t31 is None for r in viirs)
    assert all(r.bright_ti4 is None and r.bright_ti5 is None for r in modis)


@pytest.mark.db
def test_brightness_checksum_stable_on_reload(conn: psycopg.Connection[Any]) -> None:
    viirs, modis = load_mixed(conn)
    cols = {
        r[0]
        for r in conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'core' AND table_name = 'hotspot'"
        )
    }
    assert set(BRIGHT_COLUMNS) <= cols
    before = checksum(conn)
    replayed = replace_slice(conn, SENSOR, DAY, nrt_meta("a"), viirs)
    assert replayed.action == "unchanged"
    assert checksum(conn) == before
    replaced = replace_slice(conn, SENSOR, DAY, nrt_meta("b"), viirs)
    assert replaced.action == "replaced"
    replaced = replace_slice(conn, "MODIS", DAY, nrt_meta("b", sensor="MODIS"), modis)
    assert replaced.action == "replaced"
    assert checksum(conn) == before


_COPY_ROW = (
    "INSERT INTO core.hotspot (hotspot_id, sensor, utc_date, longitude, latitude, "
    "acquired_at, instrument, satellite, confidence, confidence_pct, frp, scan, "
    "track, daynight, version, type, bright_ti4, bright_ti5, brightness, "
    "bright_t31, geom) "
    "SELECT %s, sensor, utc_date, longitude, latitude, acquired_at, instrument, "
    "satellite, confidence, confidence_pct, frp, scan, track, daynight, version, "
    "type, {values}, geom FROM core.hotspot WHERE hotspot_id = %s"
)


@pytest.mark.db
def test_check_rejects_both_pairs(conn: psycopg.Connection[Any]) -> None:
    row = make_row(1)
    replace_slice(conn, SENSOR, DAY, nrt_meta("a"), [row])

    def insert(new_id: str, values: str) -> None:
        conn.execute(_COPY_ROW.format(values=values), (new_id, row.hotspot_id))

    with pytest.raises(psycopg.errors.CheckViolation) as info:
        insert("a" * 40, "1, NULL, 1, NULL")
    assert "hotspot_brightness_family_check" in str(info.value)
    assert count(conn) == 1

    insert("b" * 40, "1, 2, NULL, NULL")
    insert("c" * 40, "NULL, NULL, NULL, NULL")
    assert count(conn) == 3


@pytest.mark.db
def test_brightness_migration_order(conn: psycopg.Connection[Any]) -> None:
    versions = [
        r[0]
        for r in conn.execute(
            "SELECT version FROM meta.schema_migrations ORDER BY version"
        )
    ]
    assert 1001 in versions and 3801 in versions
    assert versions.index(1001) < versions.index(3801)
