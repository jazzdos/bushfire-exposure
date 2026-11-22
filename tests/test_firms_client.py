"""Tests for the FIRMS client. No test opens a socket."""

import email.message
import importlib.resources
import io
import logging
import os
import re
import urllib.error
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from fire_exposure.http import FetchError
from fire_exposure.sources.firms import (
    Bbox,
    DateRange,
    FirmsAuthError,
    FirmsBody,
    FirmsRateLimited,
    FirmsRequestError,
    FirmsResponseError,
    FirmsTruncatedError,
    FirmsUnavailableError,
    area_url,
    availability,
    fetch_day,
    fetch_source_day,
    load_areas,
    parse_areas,
    parse_availability,
    route,
    sensors_for,
    transaction_cost,
    utc_today,
)
from fire_exposure.sources.firms_parse import FirmsSchemaError, parse_hotspots

FAKE_KEY = "FAKEKEY0123456789"
WA_BBOX = Bbox(112.5, -35.5, 129.1, -13.5)

VALID = """
[areas.wa]
abs_state_code = "5"

[areas.wa.bbox]
west = 112.5
south = -35.5
east = 129.1
north = -13.5

[areas.wa.sensors.MODIS]
"""


def test_area_url_literal_with_start() -> None:
    url = area_url(FAKE_KEY, "VIIRS_NOAA20_NRT", WA_BBOX, 1, date(2026, 11, 18))
    assert url == (
        "https://firms.modaps.eosdis.nasa.gov/api/area/csv/"
        "FAKEKEY0123456789/VIIRS_NOAA20_NRT/112.5,-35.5,129.1,-13.5/1/2026-11-18"
    )


def test_area_url_keeps_full_coordinate_precision() -> None:
    box = Bbox(112.123456, -35.987654, 153.638721, -13.5)
    url = area_url(FAKE_KEY, "VIIRS_NOAA20_NRT", box, 1)
    assert "/112.123456,-35.987654,153.638721,-13.5/1" in url


def test_area_url_whole_number_coordinates_have_no_decimal() -> None:
    url = area_url(FAKE_KEY, "MODIS_NRT", Bbox(0, -10.0, 70, 10), 1)
    assert "/0,-10,70,10/1" in url


def test_area_url_without_start_has_no_date_segment() -> None:
    url = area_url(FAKE_KEY, "VIIRS_NOAA20_NRT", WA_BBOX, 2)
    assert url == (
        "https://firms.modaps.eosdis.nasa.gov/api/area/csv/"
        "FAKEKEY0123456789/VIIRS_NOAA20_NRT/112.5,-35.5,129.1,-13.5/2"
    )


@pytest.mark.parametrize("day_range", [0, 6, 2.5, -1, True, "1"])
def test_area_url_rejects_bad_day_range(day_range: Any) -> None:
    with pytest.raises(ValueError) as exc:
        area_url(FAKE_KEY, "MODIS_NRT", WA_BBOX, day_range)
    assert FAKE_KEY not in str(exc.value)


def test_area_url_rejects_unknown_source() -> None:
    with pytest.raises(ValueError) as exc:
        area_url(FAKE_KEY, "LANDSAT_NRT", WA_BBOX, 1)
    assert FAKE_KEY not in str(exc.value)


@pytest.mark.parametrize(
    "key", ["", "FAKE/KEY", "FAKE?KEY", "FAKE#KEY", "FAKE KEY", "FAKE\tKEY"]
)
def test_area_url_rejects_bad_key(key: str) -> None:
    with pytest.raises(ValueError) as exc:
        area_url(key, "MODIS_NRT", WA_BBOX, 1)
    assert key == "" or key not in str(exc.value)


def test_area_url_rejects_inverted_bbox() -> None:
    with pytest.raises(ValueError) as exc:
        area_url(FAKE_KEY, "MODIS_NRT", Bbox(129.1, -35.5, 112.5, -13.5), 1)
    assert FAKE_KEY not in str(exc.value)
    with pytest.raises(ValueError):
        area_url(FAKE_KEY, "MODIS_NRT", Bbox(112.5, -13.5, 129.1, -35.5), 1)


def test_area_url_rejects_datetime_start() -> None:
    with pytest.raises(ValueError) as exc:
        area_url(FAKE_KEY, "MODIS_NRT", WA_BBOX, 1, datetime(2026, 11, 18, 3, 0))
    assert FAKE_KEY not in str(exc.value)


def test_sensors_for_after_snpp_until_excludes_it() -> None:
    got = sensors_for("wa", date(2026, 11, 3))
    assert "VIIRS_SNPP" not in got
    assert got == ("VIIRS_NOAA20", "VIIRS_NOAA21", "MODIS")


def test_sensors_for_early_date_includes_snpp() -> None:
    assert "VIIRS_SNPP" in sensors_for("wa", date(2021, 2, 1))


def test_sensors_for_until_is_inclusive() -> None:
    assert "VIIRS_SNPP" in sensors_for("wa", date(2026, 11, 2))


def test_sensors_for_unknown_area_lists_known() -> None:
    with pytest.raises(ValueError, match="wa"):
        sensors_for("zz", date(2026, 11, 3))


def test_load_areas_wa() -> None:
    wa = load_areas()["wa"]
    assert wa.bbox == WA_BBOX
    assert wa.abs_state_code == "5"
    assert list(wa.sensors) == ["VIIRS_SNPP", "VIIRS_NOAA20", "VIIRS_NOAA21", "MODIS"]


def test_areas_toml_is_packaged() -> None:
    assert importlib.resources.files("fire_exposure").joinpath("areas.toml").is_file()


def test_load_areas_is_read_only() -> None:
    with pytest.raises(TypeError):
        load_areas()["x"] = None  # type: ignore[index]


def test_parse_areas_rejects_from_after_until() -> None:
    text = VALID + "from = 2026-02-01\nuntil = 2026-01-01\n"
    with pytest.raises(ValueError, match="from"):
        parse_areas(text)


def test_parse_areas_rejects_bad_date_type() -> None:
    with pytest.raises(ValueError, match="until"):
        parse_areas(VALID + 'until = "2026-01-01"\n')


def test_parse_areas_rejects_unknown_sensor_name() -> None:
    with pytest.raises(ValueError, match="LANDSAT"):
        parse_areas(VALID + "\n[areas.wa.sensors.LANDSAT]\n")


def test_parse_areas_rejects_unknown_sensor_key() -> None:
    with pytest.raises(ValueError, match="since"):
        parse_areas(VALID + "since = 2026-01-01\n")


def test_parse_areas_rejects_inverted_bbox() -> None:
    with pytest.raises(ValueError, match="west"):
        parse_areas(VALID.replace("west = 112.5", "west = 130.0"))
    with pytest.raises(ValueError, match="south"):
        parse_areas(VALID.replace("south = -35.5", "south = -10.0"))


def test_parse_areas_rejects_missing_bbox_key() -> None:
    with pytest.raises(ValueError, match="north"):
        parse_areas(VALID.replace("north = -13.5", ""))


def test_parse_areas_rejects_non_str_state_code() -> None:
    with pytest.raises(ValueError, match="abs_state_code"):
        parse_areas(VALID.replace('abs_state_code = "5"', "abs_state_code = 5"))


def test_parse_areas_new_area_needs_no_code_change() -> None:
    text = (
        VALID
        + """
[areas.nt]
abs_state_code = "7"

[areas.nt.bbox]
west = 128.9
south = -26.0
east = 138.0
north = -10.9

[areas.nt.sensors.VIIRS_NOAA21]
from = 2024-01-01
"""
    )
    areas = parse_areas(text)
    assert set(areas) == {"wa", "nt"}
    rng = areas["nt"].sensors["VIIRS_NOAA21"]
    assert rng.first == date(2024, 1, 1)
    assert rng.last is None


def test_transaction_cost_wa() -> None:
    assert transaction_cost("VIIRS_SNPP_NRT", WA_BBOX, 1) == 2
    assert transaction_cost("MODIS_NRT", WA_BBOX, 1) == 1
    assert transaction_cost("VIIRS_SNPP_NRT", WA_BBOX, 5) == 10
    assert transaction_cost("MODIS_SP", WA_BBOX, 5) == 3


def test_transaction_cost_wide_bbox() -> None:
    assert transaction_cost("VIIRS_NOAA21_NRT", Bbox(0, 0, 70, 10), 1) == 4


def test_transaction_cost_validates_inputs() -> None:
    with pytest.raises(ValueError):
        transaction_cost("NOPE", WA_BBOX, 1)
    with pytest.raises(ValueError):
        transaction_cost("MODIS_NRT", WA_BBOX, 6)


FIXTURES = Path(__file__).parent / "fixtures" / "firms"
AVAILABILITY_TEXT = (FIXTURES / "data_availability.csv").read_text(encoding="utf-8")
INVALID_KEY_TEXT = (FIXTURES / "invalid_map_key.txt").read_text(encoding="utf-8")
HEADER = "data_id,min_date,max_date\n"


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


class FakeOpener:
    def __init__(self, outcomes: list[bytes | Exception]) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[str] = []

    def __call__(self, url: str, timeout: float) -> FakeResponse:
        self.calls.append(url)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse(outcome)


def http_error(url: str, code: int, body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url, code, "msg", email.message.Message(), io.BytesIO(body)
    )


def no_sleep(_delay: float) -> None:
    return None


def test_parse_availability_fixture() -> None:
    table = parse_availability(AVAILABILITY_TEXT)
    assert table["VIIRS_NOAA20_SP"] == DateRange(date(2018, 4, 1), date(2026, 7, 31))
    assert "VIIRS_NOAA21_SP" not in table
    assert "VIIRS_NOAA21_NRT" in table


def test_parse_availability_skips_unparseable_undocumented_rows() -> None:
    text = HEADER + "GOES_NRT,soon,never\nMODIS_SP,2000-11-01,2026-07-31\n"
    table = parse_availability(text)
    assert "GOES_NRT" not in table
    assert table["MODIS_SP"] == DateRange(date(2000, 11, 1), date(2026, 7, 31))


def test_parse_availability_bad_date_on_known_source_raises() -> None:
    text = HEADER + "VIIRS_NOAA20_SP,2018-13-45,2026-07-31\n"
    with pytest.raises(FirmsResponseError, match="VIIRS_NOAA20_SP"):
        parse_availability(text)


def test_parse_availability_wrong_header_raises() -> None:
    with pytest.raises(FirmsResponseError):
        parse_availability("id,start,end\nMODIS_SP,2000-11-01,2026-07-31\n")


def fake_table() -> dict[str, DateRange]:
    return {
        "VIIRS_NOAA20_SP": DateRange(date(2018, 4, 1), date(2026, 7, 31)),
        "VIIRS_NOAA20_NRT": DateRange(date(2026, 6, 1), date(2026, 11, 20)),
    }


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 7, 15), "VIIRS_NOAA20_SP"),
        (date(2026, 8, 15), "VIIRS_NOAA20_NRT"),
        (date(2026, 11, 25), None),
        (date(2012, 1, 1), None),
        (date(2018, 4, 1), "VIIRS_NOAA20_SP"),
        (date(2026, 7, 31), "VIIRS_NOAA20_SP"),
    ],
)
def test_route_against_fake_table(day: date, expected: str | None) -> None:
    assert route("VIIRS_NOAA20", day, fake_table()) == expected


def test_route_missing_sp_falls_back_to_nrt_or_none() -> None:
    table = {"VIIRS_NOAA20_NRT": DateRange(date(2026, 6, 1), date(2026, 11, 20))}
    assert route("VIIRS_NOAA20", date(2026, 7, 15), table) == "VIIRS_NOAA20_NRT"
    assert route("VIIRS_NOAA20", date(2026, 5, 15), table) is None


def test_route_noaa21_never_sp_with_fixture_table() -> None:
    table = parse_availability(AVAILABILITY_TEXT)
    day = date(2023, 3, 1)
    while day <= date(2026, 11, 20):
        routed = route("VIIRS_NOAA21", day, table)
        assert routed in ("VIIRS_NOAA21_NRT", None)
        day = date.fromordinal(day.toordinal() + 1)


def test_route_modis() -> None:
    table = parse_availability(AVAILABILITY_TEXT)
    assert route("MODIS", date(2026, 7, 15), table) == "MODIS_SP"
    assert route("MODIS", date(2026, 8, 15), table) == "MODIS_NRT"


def test_route_unknown_sensor_raises() -> None:
    with pytest.raises(ValueError):
        route("LANDSAT", date(2026, 7, 15), fake_table())


def test_availability_caches_per_day(tmp_path: Path) -> None:
    opener = FakeOpener([AVAILABILITY_TEXT.encode(), AVAILABILITY_TEXT.encode()])
    today = date(2026, 11, 20)
    first = availability(FAKE_KEY, opener, tmp_path, clock=lambda: today)
    second = availability(FAKE_KEY, opener, tmp_path, clock=lambda: today)
    assert len(opener.calls) == 1
    assert first == second
    cached = tmp_path / "data_availability_2026-11-20.csv"
    assert cached.read_text(encoding="utf-8") == AVAILABILITY_TEXT
    assert FAKE_KEY in opener.calls[0]
    assert opener.calls[0].endswith("/ALL")

    availability(FAKE_KEY, opener, tmp_path, clock=lambda: date(2026, 11, 21))
    assert len(opener.calls) == 2
    assert (tmp_path / "data_availability_2026-11-21.csv").exists()


def test_availability_auth_error_http(tmp_path: Path) -> None:
    url_error = http_error("https://x/", 401, INVALID_KEY_TEXT.encode())
    opener = FakeOpener([url_error])
    with pytest.raises(FirmsAuthError) as exc:
        availability(
            FAKE_KEY, opener, tmp_path, clock=lambda: date(2026, 11, 20), sleep=no_sleep
        )
    assert len(opener.calls) == 1
    assert list(tmp_path.iterdir()) == []
    assert FAKE_KEY not in str(exc.value)


def test_availability_auth_error_in_200_body(tmp_path: Path) -> None:
    opener = FakeOpener([INVALID_KEY_TEXT.encode()])
    with pytest.raises(FirmsAuthError) as exc:
        availability(FAKE_KEY, opener, tmp_path, clock=lambda: date(2026, 11, 20))
    assert FAKE_KEY not in str(exc.value)
    assert list(tmp_path.iterdir()) == []


def test_availability_corrupt_cache_is_refetched(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cached = tmp_path / "data_availability_2026-11-20.csv"
    cached.write_text("garbage", encoding="utf-8")
    opener = FakeOpener([AVAILABILITY_TEXT.encode()])
    with caplog.at_level(logging.WARNING):
        table = availability(
            FAKE_KEY, opener, tmp_path, clock=lambda: date(2026, 11, 20)
        )
    assert len(opener.calls) == 1
    assert cached.read_text(encoding="utf-8") == AVAILABILITY_TEXT
    assert "VIIRS_NOAA20_SP" in table
    assert FAKE_KEY not in caplog.text


NRT_BYTES = (FIXTURES / "viirs_noaa20_nrt.csv").read_bytes()
SP_BYTES = (FIXTURES / "viirs_noaa20_sp.csv").read_bytes()
MODIS_SP_BYTES = (FIXTURES / "modis_sp.csv").read_bytes()
FETCH_DAY = date(2026, 11, 18)


def day_table() -> dict[str, DateRange]:
    return {"VIIRS_NOAA20_NRT": DateRange(date(2026, 6, 1), date(2026, 11, 20))}


def fetch_nrt(opener: FakeOpener, sleep: Any = no_sleep) -> FirmsBody:
    return fetch_day(
        FAKE_KEY,
        "VIIRS_NOAA20",
        FETCH_DAY,
        WA_BBOX,
        opener,
        availability=day_table(),
        sleep=sleep,
    )


def test_fetch_day_nrt_returns_body_and_metadata() -> None:
    opener = FakeOpener([NRT_BYTES])
    result = fetch_nrt(opener)
    assert result.body == NRT_BYTES
    assert result.source == "VIIRS_NOAA20_NRT"
    assert result.product == "NRT"
    assert result.transactions == 2
    assert len(opener.calls) == 1
    assert opener.calls[0].endswith("/1/2026-11-18")
    assert FAKE_KEY in opener.calls[0]
    assert "***" in result.url_redacted
    assert FAKE_KEY not in result.url_redacted


def test_fetch_day_sp_route_viirs() -> None:
    table = {"VIIRS_NOAA20_SP": DateRange(date(2018, 4, 1), date(2026, 7, 31))}
    opener = FakeOpener([SP_BYTES])
    result = fetch_day(
        FAKE_KEY,
        "VIIRS_NOAA20",
        date(2026, 7, 15),
        WA_BBOX,
        opener,
        availability=table,
    )
    assert result.product == "SP"
    assert result.source.endswith("_SP")
    assert result.body == SP_BYTES


def test_fetch_day_modis_sp_costs_one_transaction() -> None:
    table = {"MODIS_SP": DateRange(date(2000, 11, 1), date(2026, 7, 31))}
    opener = FakeOpener([MODIS_SP_BYTES])
    result = fetch_day(
        FAKE_KEY,
        "MODIS",
        date(2026, 7, 15),
        WA_BBOX,
        opener,
        availability=table,
    )
    assert result.source == "MODIS_SP"
    assert result.product == "SP"
    assert result.transactions == 1


def test_fetch_day_unavailable_makes_no_request() -> None:
    opener = FakeOpener([])
    with pytest.raises(FirmsUnavailableError) as exc:
        fetch_day(
            FAKE_KEY,
            "VIIRS_NOAA20",
            date(2012, 1, 1),
            WA_BBOX,
            opener,
            availability=day_table(),
        )
    assert opener.calls == []
    assert "VIIRS_NOAA20" in str(exc.value)
    assert "2012-01-01" in str(exc.value)
    assert FAKE_KEY not in str(exc.value)


def read_fixture_text(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def err_outcome(code: int, body: bytes) -> urllib.error.HTTPError:
    return http_error("https://x/", code, body)


ERROR_CASES: list[tuple[str, list[Any], type[Exception], int]] = [
    (
        "http400_invalid_key",
        [err_outcome(400, read_fixture_text("invalid_map_key.txt"))],
        FirmsAuthError,
        1,
    ),
    ("200_invalid_key", [read_fixture_text("invalid_map_key.txt")], FirmsAuthError, 1),
    (
        "http401",
        [err_outcome(401, read_fixture_text("invalid_map_key.txt"))],
        FirmsAuthError,
        1,
    ),
    (
        "200_invalid_source",
        [read_fixture_text("invalid_source.txt")],
        FirmsRequestError,
        1,
    ),
    (
        "400_invalid_source",
        [err_outcome(400, read_fixture_text("invalid_source.txt"))],
        FirmsRequestError,
        1,
    ),
    (
        "200_invalid_day_range",
        [read_fixture_text("invalid_day_range.txt")],
        FirmsRequestError,
        1,
    ),
    ("200_rate_limit", [read_fixture_text("rate_limit.txt")], FirmsRateLimited, 1),
    ("html_body", [b"<html>oops</html>"], FirmsResponseError, 1),
    ("empty_body", [b""], FirmsResponseError, 1),
]


@pytest.mark.parametrize(
    ("outcomes", "expected", "calls"),
    [case[1:] for case in ERROR_CASES],
    ids=[case[0] for case in ERROR_CASES],
)
def test_fetch_day_errors_are_classified_and_keyless(
    outcomes: list[Any], expected: type[Exception], calls: int
) -> None:
    opener = FakeOpener(outcomes)
    sleeps: list[float] = []
    with pytest.raises(expected) as exc:
        fetch_nrt(opener, sleeps.append)
    assert len(opener.calls) == calls
    assert sleeps == []
    assert FAKE_KEY not in str(exc.value)
    assert FAKE_KEY not in repr(exc.value)
    assert exc.value.__cause__ is None
    assert exc.value.__context__ is None or exc.value.__suppress_context__


def test_fetch_day_auth_http_400_does_not_retry() -> None:
    body = read_fixture_text("invalid_map_key.txt")
    opener = FakeOpener([err_outcome(400, body)])
    with pytest.raises(FirmsAuthError):
        fetch_nrt(opener)
    assert len(opener.calls) == 1


def test_fetch_day_five_429s_raise_rate_limited() -> None:
    opener = FakeOpener([err_outcome(429, b"") for _ in range(5)])
    sleeps: list[float] = []
    with pytest.raises(FirmsRateLimited) as exc:
        fetch_nrt(opener, sleeps.append)
    assert len(opener.calls) == 5
    assert len(sleeps) == 4
    assert FAKE_KEY not in str(exc.value)
    assert FAKE_KEY not in repr(exc.value)


def test_fetch_day_404_propagates_fetch_error() -> None:
    opener = FakeOpener([err_outcome(404, b"")])
    with pytest.raises(FetchError) as exc:
        fetch_nrt(opener)
    assert exc.value.status == 404
    assert FAKE_KEY not in str(exc.value)


def test_fetch_day_empty_body_401_fetch_error_is_auth_error() -> None:
    opener = FakeOpener(
        [FetchError("GET https://x/ failed: HTTP 401", status=401, body_head="")]
    )
    with pytest.raises(FirmsAuthError) as exc:
        fetch_nrt(opener)
    assert len(opener.calls) == 1
    assert FAKE_KEY not in str(exc.value)
    assert FAKE_KEY not in repr(exc.value)
    assert exc.value.__cause__ is None


def test_availability_empty_body_401_fetch_error_is_auth_error(
    tmp_path: Path,
) -> None:
    opener = FakeOpener(
        [FetchError("GET https://x/ failed: HTTP 401", status=401, body_head="")]
    )
    with pytest.raises(FirmsAuthError):
        availability(
            FAKE_KEY,
            opener,
            tmp_path,
            clock=lambda: date(2026, 11, 20),
            sleep=no_sleep,
        )
    assert len(opener.calls) == 1
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("code", "body"),
    [
        (401, b""),
        (403, b""),
        (401, b"<html>denied</html>"),
        (403, b"Forbidden"),
    ],
)
def test_fetch_day_http_401_403_is_auth_error_whatever_the_body(
    code: int, body: bytes
) -> None:
    opener = FakeOpener([err_outcome(code, body)])
    sleeps: list[float] = []
    with pytest.raises(FirmsAuthError) as exc:
        fetch_nrt(opener, sleep=sleeps.append)
    assert len(opener.calls) == 1
    assert sleeps == []
    assert FAKE_KEY not in str(exc.value)
    assert FAKE_KEY not in repr(exc.value)


def test_fetch_day_401_with_rate_limit_body_is_still_rate_limited() -> None:
    opener = FakeOpener([err_outcome(401, read_fixture_text("rate_limit.txt"))])
    with pytest.raises(FirmsRateLimited):
        fetch_nrt(opener)


def test_fetch_day_401_fetch_error_message_key_is_masked() -> None:
    opener = FakeOpener(
        [
            FetchError(
                f"GET https://x/{FAKE_KEY}/ failed: HTTP 401", status=401, body_head=""
            )
        ]
    )
    with pytest.raises(FirmsAuthError) as exc:
        fetch_nrt(opener)
    assert FAKE_KEY not in str(exc.value)
    assert FAKE_KEY not in repr(exc.value)


def test_none_opener_uses_urlopen(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeOpener([NRT_BYTES])
    monkeypatch.setattr("urllib.request.urlopen", fake)
    result = fetch_source_day(
        FAKE_KEY,
        "VIIRS_NOAA20_NRT",
        date(2026, 11, 18),
        load_areas()["wa"].bbox,
        None,
        sleep=no_sleep,
    )
    assert result.body == NRT_BYTES
    assert len(fake.calls) == 1


def test_fetch_day_error_message_has_short_body_excerpt() -> None:
    opener = FakeOpener([b"<html>" + b"x" * 500 + b"</html>"])
    with pytest.raises(FirmsResponseError) as exc:
        fetch_nrt(opener)
    assert "***" in str(exc.value)
    assert "x" * 201 not in str(exc.value)


def test_fetch_day_key_straddling_excerpt_cut_leaks_no_prefix() -> None:
    # The key starts at offset 195 of a non-CSV 200 body, so a cut-then-mask
    # excerpt would end with a key prefix.
    body = ("x" * 195 + FAKE_KEY + "y" * 50).encode()
    opener = FakeOpener([body])
    with pytest.raises(FirmsResponseError) as exc:
        fetch_nrt(opener)
    for text in (str(exc.value), repr(exc.value)):
        assert FAKE_KEY[:3] not in text
        assert FAKE_KEY not in text


def test_fetch_day_strips_bom_and_decodes_leniently() -> None:
    header, _, rest = NRT_BYTES.partition(b"\n")
    result = fetch_nrt(FakeOpener([b"\xef\xbb\xbf" + header + b"\n" + rest]))
    assert result.body == NRT_BYTES


def test_availability_non_utf8_body_is_response_error(tmp_path: Path) -> None:
    opener = FakeOpener([b"\xff\xfe not csv"])
    with pytest.raises(FirmsResponseError):
        availability(FAKE_KEY, opener, tmp_path, clock=lambda: date(2026, 11, 20))


def test_availability_unexpected_body_message_is_short_and_keyless(
    tmp_path: Path,
) -> None:
    opener = FakeOpener([("x" * 195 + FAKE_KEY + "y" * 50000).encode()])
    with pytest.raises(FirmsResponseError) as exc:
        availability(FAKE_KEY, opener, tmp_path, clock=lambda: date(2026, 11, 20))
    assert len(str(exc.value)) < 500
    assert FAKE_KEY[:3] not in str(exc.value)


def test_availability_long_rate_limit_body_message_is_short(tmp_path: Path) -> None:
    opener = FakeOpener([("rate limit exceeded " * 3000).encode()])
    with pytest.raises(FirmsRateLimited) as exc:
        availability(FAKE_KEY, opener, tmp_path, clock=lambda: date(2026, 11, 20))
    assert len(str(exc.value)) < 500


def test_fetch_day_truncated_mid_line() -> None:
    opener = FakeOpener([NRT_BYTES[:-20]])
    with pytest.raises(FirmsTruncatedError):
        fetch_nrt(opener)


def test_fetch_day_blank_line_inside_body_is_truncation() -> None:
    lines = NRT_BYTES.decode("utf-8").splitlines(keepends=True)
    damaged = "".join(lines[:10] + ["\n"] + lines[10:]).encode("utf-8")
    opener = FakeOpener([damaged])
    with pytest.raises(FirmsTruncatedError):
        fetch_nrt(opener)


def test_fetch_day_no_trailing_newline_complete_last_row_is_accepted() -> None:
    body = NRT_BYTES.rstrip(b"\n")
    result = fetch_nrt(FakeOpener([body]))
    assert result.body == body
    rows = parse_hotspots("VIIRS_NOAA20_NRT", result.body.decode("utf-8"))
    assert rows == parse_hotspots("VIIRS_NOAA20_NRT", NRT_BYTES.decode("utf-8"))
    assert len(rows) == 20


def test_fetch_day_no_trailing_newline_last_field_removed_is_truncation() -> None:
    text = NRT_BYTES.decode("utf-8").rstrip("\n")
    assert text.endswith(",N")
    damaged = text[: -len("N")].encode("utf-8")
    assert damaged.endswith(b",")
    with pytest.raises(FirmsTruncatedError, match="last row"):
        fetch_nrt(FakeOpener([damaged]))


def test_fetch_day_header_only_body_is_accepted() -> None:
    header = NRT_BYTES.decode("utf-8").splitlines()[0] + "\n"
    opener = FakeOpener([header.encode("utf-8")])
    result = fetch_nrt(opener)
    assert result.body == header.encode("utf-8")
    assert parse_hotspots("VIIRS_NOAA20_NRT", header) == []


def test_fetch_day_header_only_no_trailing_newline_is_accepted() -> None:
    header = NRT_BYTES.decode("utf-8").splitlines()[0]
    result = fetch_nrt(FakeOpener([header.encode("utf-8")]))
    assert result.body == header.encode("utf-8")
    assert parse_hotspots("VIIRS_NOAA20_NRT", header) == []


def test_fetch_day_schema_error_propagates() -> None:
    body = b"latitude,longitude\n-30.0,120.0\n"
    opener = FakeOpener([body])
    with pytest.raises(FirmsSchemaError):
        fetch_nrt(opener)


def test_sources_md_has_firms_row_without_key() -> None:
    path = Path(__file__).resolve().parents[1] / "data" / "SOURCES.md"
    rows = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("|") and "firms.modaps.eosdis.nasa.gov" in line
    ]
    assert rows
    for row in rows:
        assert "NASA FIRMS (LANCE/EOSDIS)" in row
        assert "NASA open data" in row
        assert "<MAP_KEY>" in row
        assert re.search(r"[0-9a-fA-F]{32}", row) is None
        assert re.search(r"MAP_KEY=\S", row) is None
    area_rows = [row for row in rows if "/api/area/csv/" in row]
    assert area_rows
    assert all("EPSG:4326" in row for row in area_rows)


def test_rate_limit_fixture_is_marked_unobserved() -> None:
    path = Path(__file__).resolve().parent / "fixtures" / "firms" / "README.md"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert any(
        "rate_limit.txt" in line and "unobserved" in line.lower() for line in lines
    )


def test_walkthrough_has_required_headings_in_order() -> None:
    path = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "walkthroughs"
        / "09-firms-client.md"
    )
    text = path.read_text(encoding="utf-8")
    assert "\u2014" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    wanted = [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
    for heading in wanted:
        assert headings.count(heading) == 1
    positions = [headings.index(heading) for heading in wanted]
    assert positions == sorted(positions)


@pytest.mark.live
def test_live_fetch_source_day_matches_fixture_header() -> None:
    key = os.environ.get("FIRMS_MAP_KEY", "")
    if not key:
        pytest.skip("FIRMS_MAP_KEY is not set")
    yesterday = utc_today() - timedelta(days=1)
    result = fetch_source_day(
        key, "VIIRS_NOAA20_NRT", yesterday, load_areas()["wa"].bbox, None
    )
    fixture = (
        Path(__file__).resolve().parent / "fixtures" / "firms" / "viirs_noaa20_nrt.csv"
    )
    expected = fixture.read_text(encoding="utf-8").splitlines()[0]
    assert result.body.decode("utf-8").splitlines()[0] == expected
