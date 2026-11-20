"""Tests for fire_exposure.http. No test opens a socket."""

import email.message
import http.client
import io
import logging
import traceback
import urllib.error
from pathlib import Path
from typing import Any

import pytest

from fire_exposure.http import FetchError, SecretFilter, fetch, redact

FAKE_KEY = "0123456789abcdef0123456789abcdef"
BASE_URL = (
    "https://firms.modaps.eosdis.nasa.gov/api/area/csv/"
    f"{FAKE_KEY}/VIIRS_SNPP_NRT/112,-36,129,-13/1/2026-11-20"
)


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
        self.calls: list[tuple[str, float]] = []

    def __call__(self, url: str, timeout: float) -> FakeResponse:
        self.calls.append((url, timeout))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse(outcome)


def make_http_error(
    url: str,
    code: int,
    body: bytes = b"",
    headers: dict[str, str] | None = None,
) -> urllib.error.HTTPError:
    message = email.message.Message()
    for name, value in (headers or {}).items():
        message[name] = value
    return urllib.error.HTTPError(url, code, "msg", message, io.BytesIO(body))


def run_fetch(
    outcomes: list[bytes | Exception], **kwargs: Any
) -> tuple[bytes, FakeOpener, list[float]]:
    opener = FakeOpener(outcomes)
    sleeps: list[float] = []
    body = fetch(BASE_URL, opener=opener, sleep=sleeps.append, **kwargs)
    return body, opener, sleeps


def run_failing(
    outcomes: list[bytes | Exception], **kwargs: Any
) -> tuple[FetchError, FakeOpener, list[float]]:
    opener = FakeOpener(outcomes)
    sleeps: list[float] = []
    with pytest.raises(FetchError) as excinfo:
        fetch(BASE_URL, opener=opener, sleep=sleeps.append, **kwargs)
    return excinfo.value, opener, sleeps


def service_unavailable() -> urllib.error.HTTPError:
    return make_http_error(BASE_URL, 503)


def test_fetch_retries_503_then_returns_body() -> None:
    body, opener, sleeps = run_fetch(
        [service_unavailable(), service_unavailable(), b"ok"]
    )
    assert body == b"ok"
    assert len(opener.calls) == 3
    assert sleeps == [1, 2]
    assert opener.calls[0] == (BASE_URL, 60)


def test_fetch_five_503s_raise_after_exponential_backoff() -> None:
    error, opener, sleeps = run_failing([service_unavailable() for _ in range(5)])
    assert sleeps == [1, 2, 4, 8]
    assert len(opener.calls) == 5
    assert error.status == 503
    assert "failed after 5 attempts: HTTP 503" in str(error)


def test_fetch_404_fails_once_without_sleeping() -> None:
    error, opener, sleeps = run_failing([make_http_error(BASE_URL, 404)])
    assert error.status == 404
    assert len(opener.calls) == 1
    assert sleeps == []


@pytest.mark.parametrize("code", [400, 401])
def test_fetch_non_retryable_status_carries_body_head(code: int) -> None:
    error, opener, _ = run_failing(
        [make_http_error(BASE_URL, code, b"Invalid MAP_KEY.")]
    )
    assert error.status == code
    assert error.body_head == "Invalid MAP_KEY."
    assert len(opener.calls) == 1


def test_fetch_body_head_is_truncated_and_redacted() -> None:
    body = FAKE_KEY.encode() + b"x" * 270
    error, _, _ = run_failing([make_http_error(BASE_URL, 400, body)])
    assert len(error.body_head) <= 200
    assert FAKE_KEY not in error.body_head
    assert "***" in error.body_head


def test_fetch_body_head_scrubs_key_straddling_the_cut() -> None:
    body = b"x" * 180 + FAKE_KEY.encode() + b"y" * 50
    error, _, _ = run_failing([make_http_error(BASE_URL, 400, body)])
    assert len(error.body_head.encode()) <= 200
    assert FAKE_KEY[:8] not in error.body_head
    assert error.body_head == "x" * 180 + "***" + "y" * 17


def test_fetch_body_head_survives_invalid_utf8() -> None:
    error, _, _ = run_failing([make_http_error(BASE_URL, 400, b"\xff\xfe bad")])
    assert error.status == 400
    assert "bad" in error.body_head


def test_fetch_body_head_is_not_stripped() -> None:
    error, _, _ = run_failing([make_http_error(BASE_URL, 400, b" hi\n")])
    assert error.body_head == " hi\n"


def test_fetch_body_head_is_empty_when_error_body_unreadable() -> None:
    class BrokenBody(io.BytesIO):
        def read(self, size: int | None = -1) -> bytes:
            raise OSError("boom")

    err = urllib.error.HTTPError(
        BASE_URL, 400, "msg", email.message.Message(), BrokenBody()
    )
    error, _, _ = run_failing([err])
    assert error.status == 400
    assert error.body_head == ""


def test_fetch_body_head_redacts_query_secrets() -> None:
    url = "https://example.test/data?token=sekrit&day_range=1"
    err = make_http_error(url, 403, b"bad token sekrit")
    with pytest.raises(FetchError) as excinfo:
        fetch(url, opener=FakeOpener([err]), sleep=lambda _seconds: None)
    assert excinfo.value.body_head == "bad token ***"


@pytest.mark.parametrize(
    "failure",
    [
        TimeoutError(),
        urllib.error.URLError(TimeoutError()),
        ConnectionResetError(),
        http.client.RemoteDisconnected("closed"),
        http.client.IncompleteRead(b"par"),
    ],
    ids=lambda failure: type(failure).__name__,
)
def test_fetch_retries_network_failures(failure: Exception) -> None:
    body, opener, sleeps = run_fetch([failure, b"ok"])
    assert body == b"ok"
    assert len(opener.calls) == 2
    assert sleeps == [1]


def test_fetch_retries_failure_raised_while_reading() -> None:
    class FlakyResponse(FakeResponse):
        def read(self) -> bytes:
            raise http.client.IncompleteRead(b"x")

    calls = 0

    def opener(url: str, timeout: float) -> FakeResponse:
        nonlocal calls
        calls += 1
        return FlakyResponse(b"") if calls == 1 else FakeResponse(b"ok")

    sleeps: list[float] = []
    assert fetch(BASE_URL, opener=opener, sleep=sleeps.append) == b"ok"
    assert sleeps == [1]


def test_fetch_retries_429() -> None:
    body, _, sleeps = run_fetch([make_http_error(BASE_URL, 429), b"ok"])
    assert body == b"ok"
    assert sleeps == [1]


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("7", 7),
        ("2.5", 2.5),
        ("9999", 60.0),
        ("Wed, 21 Oct 2026 07:28:00 GMT", 1),
        ("abc", 1),
        ("-5", 1),
    ],
    ids=["integer", "decimal", "capped", "http-date", "garbage", "negative"],
)
def test_fetch_retry_after_header_sets_delay(header: str, expected: float) -> None:
    err = make_http_error(BASE_URL, 429, headers={"Retry-After": header})
    _, _, sleeps = run_fetch([err, b"ok"])
    assert sleeps == [expected]


def test_fetch_http_exhaustion_does_not_leak_key() -> None:
    error, _, _ = run_failing([service_unavailable() for _ in range(5)])
    assert error.status == 503
    for text in (
        str(error),
        repr(error),
        "".join(traceback.format_exception(error)),
    ):
        assert FAKE_KEY not in text


def test_fetch_network_exhaustion_has_no_status() -> None:
    error, _, sleeps = run_failing([TimeoutError() for _ in range(5)])
    assert error.status is None
    assert error.body_head == ""
    assert sleeps == [1, 2, 4, 8]
    assert "TimeoutError" in str(error)


def test_fetch_urlerror_embedding_url_does_not_leak_key() -> None:
    outcomes: list[bytes | Exception] = [
        urllib.error.URLError(f"cannot reach {BASE_URL}") for _ in range(5)
    ]
    error, _, _ = run_failing(outcomes)
    assert error.status is None
    for text in (
        str(error),
        repr(error),
        "".join(traceback.format_exception(error)),
    ):
        assert FAKE_KEY not in text


def test_fetch_rejects_zero_attempts() -> None:
    with pytest.raises(ValueError):
        fetch(
            BASE_URL,
            opener=FakeOpener([]),
            sleep=lambda _seconds: None,
            attempts=0,
        )


def test_fetch_single_attempt_does_not_sleep() -> None:
    error, opener, sleeps = run_failing([service_unavailable()], attempts=1)
    assert sleeps == []
    assert len(opener.calls) == 1
    assert "failed after 1 attempts" in str(error)


def test_redact_hides_key_in_area_url() -> None:
    result = redact(BASE_URL)
    assert FAKE_KEY not in result
    assert result == (
        "https://firms.modaps.eosdis.nasa.gov/api/area/csv/***"
        "/VIIRS_SNPP_NRT/112,-36,129,-13/1/2026-11-20"
    )


def test_redact_hides_key_in_data_availability_url() -> None:
    url = (
        f"https://firms.modaps.eosdis.nasa.gov/api/data_availability/csv/{FAKE_KEY}/ALL"
    )
    assert redact(url) == (
        "https://firms.modaps.eosdis.nasa.gov/api/data_availability/csv/***/ALL"
    )


def test_redact_returns_url_without_secrets_unchanged() -> None:
    url = "https://example.test/a/b?day_range=1&x=2#frag"
    assert redact(url) == url


@pytest.mark.parametrize(
    "name", ["key", "map_key", "MAP_KEY", "token", "access_token", "KEY", "Token"]
)
def test_redact_blanks_secret_query_params_in_place(name: str) -> None:
    url = f"https://example.test/p?a=1&{name}=sekrit&day_range=1&b=%20x#f"
    assert redact(url) == f"https://example.test/p?a=1&{name}=&day_range=1&b=%20x#f"


def test_redact_matches_percent_encoded_param_name() -> None:
    url = "https://example.test/p?%74oken=sekrit&a=1"
    assert redact(url) == "https://example.test/p?%74oken=&a=1"


def test_fetch_logs_never_contain_key(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="fire_exposure.http")
    run_failing([service_unavailable() for _ in range(5)])
    run_failing([urllib.error.URLError(f"cannot reach {BASE_URL}") for _ in range(5)])
    run_failing([make_http_error(BASE_URL, 400, FAKE_KEY.encode())])
    assert caplog.records
    assert any(record.levelno == logging.WARNING for record in caplog.records)
    assert any(record.levelno == logging.DEBUG for record in caplog.records)
    assert FAKE_KEY not in caplog.text
    assert all(FAKE_KEY not in record.getMessage() for record in caplog.records)


def make_record(msg: Any, args: Any = None) -> logging.LogRecord:
    return logging.LogRecord("t", logging.INFO, __file__, 1, msg, args, None)


def test_secret_filter_scrubs_tuple_args() -> None:
    record = make_record("key=%s", (FAKE_KEY,))
    assert SecretFilter([FAKE_KEY]).filter(record) is True
    assert FAKE_KEY not in record.getMessage()
    assert "***" in record.getMessage()


def test_secret_filter_scrubs_message() -> None:
    record = make_record(f"key={FAKE_KEY}")
    assert SecretFilter([FAKE_KEY]).filter(record) is True
    assert record.getMessage() == "key=***"


def test_secret_filter_scrubs_dict_args() -> None:
    record = make_record("key=%(k)s n=%(n)d", {"k": FAKE_KEY, "n": 3})
    SecretFilter([FAKE_KEY]).filter(record)
    assert record.getMessage() == "key=*** n=3"


def test_secret_filter_scrubs_non_str_arg_by_its_text() -> None:
    class Thing:
        def __str__(self) -> str:
            return f"thing({FAKE_KEY})"

    record = make_record("%s", (Thing(),))
    SecretFilter([FAKE_KEY]).filter(record)
    assert record.getMessage() == "thing(***)"


def test_secret_filter_leaves_int_args_untouched() -> None:
    record = make_record("n=%d", (42,))
    SecretFilter([FAKE_KEY]).filter(record)
    assert record.args == (42,)
    assert record.getMessage() == "n=42"


def test_secret_filter_ignores_empty_secret() -> None:
    record = make_record("hello world")
    assert SecretFilter(["", FAKE_KEY]).filter(record) is True
    assert record.getMessage() == "hello world"


def test_secret_filter_replaces_longer_secret_first() -> None:
    record = make_record("value abcdef")
    SecretFilter(["abc", "abcdef"]).filter(record)
    assert record.getMessage() == "value ***"


def test_secret_filter_scrubs_exc_text() -> None:
    record = make_record("boom")
    record.exc_text = f"Traceback ... {FAKE_KEY}"
    SecretFilter([FAKE_KEY]).filter(record)
    assert record.exc_text == "Traceback ... ***"


def make_capture_logger(
    name: str,
) -> tuple[logging.Logger, io.StringIO, logging.Handler]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(SecretFilter([FAKE_KEY]))
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.addHandler(handler)
    return logger, stream, handler


def test_secret_filter_scrubs_real_logger_exception_text() -> None:
    logger, stream, handler = make_capture_logger("fire_exposure.test_http.exc")
    try:
        try:
            raise urllib.error.URLError(f"cannot reach https://x.test/{FAKE_KEY}")
        except urllib.error.URLError:
            logger.exception("fetch failed")
    finally:
        logger.removeHandler(handler)
    output = stream.getvalue()
    assert "URLError" in output
    assert FAKE_KEY not in output
    assert "***" in output


def test_secret_filter_scrubs_stack_info() -> None:
    record = make_record("boom")
    record.stack_info = f"Stack ... {FAKE_KEY}"
    SecretFilter([FAKE_KEY]).filter(record)
    assert record.stack_info == "Stack ... ***"


def test_secret_filter_tolerates_odd_record_shapes() -> None:
    record = make_record(12345)
    record.args = None
    assert SecretFilter([FAKE_KEY]).filter(record) is True


def test_secret_filter_on_real_logger_hides_key() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(SecretFilter([FAKE_KEY]))
    logger = logging.getLogger("fire_exposure.test_http.throwaway")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.addHandler(handler)
    try:
        logger.info("fetching %s", f"https://x.test/{FAKE_KEY}")
        logger.info(f"raw {FAKE_KEY}")
    finally:
        logger.removeHandler(handler)
    output = stream.getvalue()
    assert output
    assert FAKE_KEY not in output
    assert "***" in output


def test_walkthrough_has_required_headings_in_order() -> None:
    path = Path(__file__).resolve().parents[1] / "docs" / "walkthroughs" / "07-http.md"
    text = path.read_text(encoding="utf-8")
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    wanted = [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
    positions = [headings.index(heading) for heading in wanted]
    assert positions == sorted(positions)
