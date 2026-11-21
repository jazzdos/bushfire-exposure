"""Tests for fire_exposure.budget. No test opens a socket."""

import email.message
import http.client
import io
import urllib.error
import urllib.request
from typing import Any

import pytest

from fire_exposure.budget import (
    DEFAULT_THRESHOLD_MB,
    MB,
    Estimate,
    HeadResult,
    estimate,
    head,
)
from fire_exposure.http import FetchError

URL = "https://example.invalid/file.zip"
SECRET_URL = "https://example.invalid/x?token=SECRETVALUE"


class FakeHeadResponse:
    def __init__(self, headers: dict[str, str], status: int = 200) -> None:
        self.status = status
        self.headers = headers

    def __enter__(self) -> "FakeHeadResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class FakeHeadOpener:
    def __init__(self, outcome: dict[str, str] | Exception) -> None:
        self.outcome = outcome
        self.calls: list[tuple[str, str]] = []

    def __call__(self, target: Any, timeout: float) -> FakeHeadResponse:
        assert isinstance(target, urllib.request.Request)
        self.calls.append((target.get_method(), target.full_url))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return FakeHeadResponse(self.outcome)


def make_http_error(url: str, code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url, code, "msg", email.message.Message(), io.BytesIO(b"")
    )


def test_constants() -> None:
    assert MB == 1_000_000
    assert DEFAULT_THRESHOLD_MB == 200


def test_head_reads_content_length_and_sends_head() -> None:
    opener = FakeHeadOpener({"Content-Length": "1234"})
    result = head(URL, opener=opener)
    assert result == HeadResult(url=URL, status=200, content_length=1234)
    assert opener.calls == [("HEAD", URL)]


@pytest.mark.parametrize(
    "headers",
    [{}, {"Content-Length": "abc"}, {"Content-Length": "-5"}, {"Content-Length": ""}],
)
def test_head_unusable_content_length_is_none(headers: dict[str, str]) -> None:
    assert head(URL, opener=FakeHeadOpener(headers)).content_length is None


@pytest.mark.parametrize(
    "error",
    [
        make_http_error(SECRET_URL, 404),
        OSError("boom SECRETVALUE"),
        http.client.HTTPException("bad SECRETVALUE"),
    ],
)
def test_head_failures_become_fetch_error_without_secrets(error: Exception) -> None:
    with pytest.raises(FetchError) as info:
        head(SECRET_URL, opener=FakeHeadOpener(error))
    assert "SECRETVALUE" not in str(info.value)
    assert "HEAD" in str(info.value)


def test_head_http_error_keeps_status() -> None:
    with pytest.raises(FetchError) as info:
        head(URL, opener=FakeHeadOpener(make_http_error(URL, 404)))
    assert info.value.status == 404
    assert "HTTP 404" in str(info.value)


def test_estimate_total_and_unknown() -> None:
    est = Estimate(sizes=(("a", 10), ("b", None), ("c", 5)))
    assert est.total_bytes == 15
    assert est.unknown == ("b",)


def test_over_is_strict_at_threshold() -> None:
    est = Estimate(sizes=(("a", 100), ("b", 100)))
    assert not est.over(200)
    assert est.over(199)
    assert Estimate(sizes=(("a", 201),)).over(200)


def test_unknown_size_counts_as_over() -> None:
    est = Estimate(sizes=(("a", 1), ("b", None), ("c", 1)))
    assert est.over(200 * MB)
    report = est.report(200)
    assert "size unknown" in report
    assert (
        "estimated download total unknown, counts as over the threshold of 200 MB"
        in report
    )


def test_report_known_sizes() -> None:
    sizes = (
        ("https://example.invalid/a", 100_000_000),
        ("https://example.invalid/b?token=SECRETVALUE", 200_000_000),
    )
    report = Estimate(sizes=sizes).report(200)
    lines = report.splitlines()
    assert lines[0] == "  https://example.invalid/a  100.0 MB"
    assert "SECRETVALUE" not in report
    assert lines[-1] == "estimated download 300.0 MB (threshold 200 MB)"


def test_estimate_uses_injected_head() -> None:
    sizes = {"u1": 5, "u2": None}

    def fake_head(url: str) -> HeadResult:
        return HeadResult(url=url, status=200, content_length=sizes[url])

    est = estimate(["u1", "u2"], head=fake_head)
    assert est.sizes == (("u1", 5), ("u2", None))
