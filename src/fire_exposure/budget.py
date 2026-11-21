"""Estimate download size with HEAD requests and refuse over a cap.

Units are decimal: 1 MB = 1,000,000 bytes. A HEAD is tried once with no retry.
A URL whose size cannot be read counts as over the cap, so an unsized download
is never started without an explicit override.
"""

import http.client
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Final

from fire_exposure.http import FetchError, redact

MB: Final = 1_000_000
DEFAULT_THRESHOLD_MB: Final = 200


@dataclass(frozen=True, slots=True)
class HeadResult:
    """Outcome of one HEAD request. `content_length` is None when unusable."""

    url: str
    status: int
    content_length: int | None


def _parse_length(value: object) -> int | None:
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    return None


def head(
    url: str,
    *,
    opener: Callable[..., Any] | None = None,
    timeout: float = 60,
) -> HeadResult:
    """HEAD a URL once and read its Content-Length.

    Args:
        url: The URL to probe.
        opener: Callable taking (request, timeout=...) and returning a context
            manager whose response has `status` and `headers`. Defaults to
            urllib's urlopen.
        timeout: Timeout in seconds.

    Raises:
        FetchError: The request failed. The message holds only the redacted URL
            and the HTTP status or exception type name.
    """
    request = urllib.request.Request(url, method="HEAD")
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(request, timeout=timeout) as response:
            status = int(response.status)
            length = _parse_length(response.headers.get("Content-Length"))
    except urllib.error.HTTPError as err:
        raise FetchError(
            f"HEAD {redact(url)} failed: HTTP {err.code}", status=err.code
        ) from None
    except (OSError, http.client.HTTPException) as err:
        raise FetchError(f"HEAD {redact(url)} failed: {type(err).__name__}") from None
    return HeadResult(url=url, status=status, content_length=length)


@dataclass(frozen=True, slots=True)
class Estimate:
    """Per-URL sizes in bytes, None where the size is unknown."""

    sizes: tuple[tuple[str, int | None], ...]

    @property
    def total_bytes(self) -> int:
        """Sum of the known sizes."""
        return sum(size for _, size in self.sizes if size is not None)

    @property
    def unknown(self) -> tuple[str, ...]:
        """URLs whose size is unknown."""
        return tuple(url for url, size in self.sizes if size is None)

    def over(self, threshold_bytes: int) -> bool:
        """True when any size is unknown or the total exceeds the threshold."""
        return bool(self.unknown) or self.total_bytes > threshold_bytes

    def report(self, threshold_mb: float) -> str:
        """One line per URL, then the total against the threshold."""
        lines = [
            f"  {redact(url)}  "
            + ("size unknown" if size is None else f"{size / MB:.1f} MB")
            for url, size in self.sizes
        ]
        if self.unknown:
            lines.append(
                "estimated download total unknown, counts as over the "
                f"threshold of {threshold_mb:g} MB"
            )
        else:
            lines.append(
                f"estimated download {self.total_bytes / MB:.1f} MB "
                f"(threshold {threshold_mb:g} MB)"
            )
        return "\n".join(lines)


_head = head


def estimate(
    urls: Iterable[str],
    *,
    head: Callable[[str], HeadResult] = _head,
) -> Estimate:
    """HEAD every URL and collect the sizes."""
    results = [head(url) for url in urls]
    return Estimate(sizes=tuple((r.url, r.content_length) for r in results))
