"""HTTP GET with retry and secret redaction for the FIRMS MAP_KEY.

The FIRMS API carries its key in the URL path, so every message, log line and
exception built here uses the redacted URL, the HTTP status or the exception
type name. A urllib exception's own text can embed the raw URL and is never
used.
"""

# Adapted from accu-tracker/src/accu_tracker/ingest.py (http_fetch) at b576c85
# Adapted from swan-wetland-change/src/wetland_change/raster/retry.py at 4f20c85
# Adapted from env-health/dataplatform/core/http.py (redact_url) at 1756ff1

import http.client
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from typing import Any, Final

logger = logging.getLogger(__name__)

RETRY_AFTER_CAP: Final = 60.0
BODY_HEAD_BYTES: Final = 200
MASK: Final = "***"
SECRET_QUERY_PARAMS: Final = frozenset({"key", "map_key", "token", "access_token"})

_KEY_SEGMENT = re.compile(r"(/api/(?:area|data_availability)/csv/)([^/?#]+)")
_RETRY_AFTER_SECONDS = re.compile(r"\d+(?:\.\d+)?")


class FetchError(Exception):
    """A GET that failed for good.

    Args:
        message: Text built only from the redacted URL, status and error type.
        status: HTTP status of the last HTTP failure, or None for a network error.
        body_head: Redacted start of the last HTTP error body, else empty.
    """

    def __init__(
        self, message: str, *, status: int | None = None, body_head: str = ""
    ) -> None:
        super().__init__(message)
        self.status = status
        self.body_head = body_head


def _split_url(url: str) -> tuple[str, str | None, str]:
    """Split a URL into (before the query, query or None, fragment with its #)."""
    rest, hash_mark, fragment = url.partition("#")
    head, question_mark, query = rest.partition("?")
    return head, (query if question_mark else None), hash_mark + fragment


def _is_secret_param(part: str) -> bool:
    name = urllib.parse.unquote(part.partition("=")[0]).lower()
    return name in SECRET_QUERY_PARAMS


def redact(url: str) -> str:
    """Return the URL with the FIRMS key segment and secret query values masked.

    Query parts named key, map_key, token or access_token keep their name and lose
    their value. Everything else is returned unchanged.
    """
    head, query, fragment = _split_url(url)
    head = _KEY_SEGMENT.sub(rf"\1{MASK}", head)
    if query is None:
        return head + fragment
    parts = [
        f"{part.partition('=')[0]}=" if _is_secret_param(part) else part
        for part in query.split("&")
    ]
    return f"{head}?{'&'.join(parts)}{fragment}"


def _url_secrets(url: str) -> list[str]:
    """Secret values in the URL, longest first."""
    head, query, _ = _split_url(url)
    secrets: set[str] = set()
    match = _KEY_SEGMENT.search(head)
    if match:
        secrets.add(match.group(2))
    for part in (query or "").split("&"):
        if not _is_secret_param(part):
            continue
        value = part.partition("=")[2]
        secrets.update((value, urllib.parse.unquote(value)))
    return sorted((s for s in secrets if s), key=len, reverse=True)


def _scrub(text: str, secrets: Iterable[str]) -> str:
    for secret in secrets:
        text = text.replace(secret, MASK)
    return text


def _body_head(error: urllib.error.HTTPError, url: str) -> str:
    secrets = _url_secrets(url)
    # Read past the cut so a secret that straddles it is whole when scrubbed.
    margin = max((len(s.encode("utf-8")) for s in secrets), default=0)
    try:
        raw: bytes = error.read(BODY_HEAD_BYTES + margin)
    except Exception:  # an unreadable error body must not mask the HTTP status
        raw = b""
    scrubbed = _scrub(raw.decode("utf-8", errors="replace"), secrets)
    return scrubbed.encode("utf-8")[:BODY_HEAD_BYTES].decode("utf-8", errors="replace")


def _retry_after_seconds(error: urllib.error.HTTPError) -> float | None:
    value = error.headers.get("Retry-After") if error.headers is not None else None
    if not isinstance(value, str) or not _RETRY_AFTER_SECONDS.fullmatch(value.strip()):
        return None
    return min(float(value.strip()), RETRY_AFTER_CAP)


def _is_retryable_status(status: int) -> bool:
    return status == 429 or status >= 500


def fetch(
    url: str,
    *,
    opener: Callable[..., Any] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    attempts: int = 5,
    timeout: float = 60,
) -> bytes:
    """GET a URL, retrying 429, 5xx and network failures with backoff.

    Args:
        url: The URL to fetch. It may carry a secret; it is never logged raw.
        opener: Callable taking (url, timeout=...) and returning a context
            manager whose response has read(). Defaults to urllib's urlopen.
        sleep: Called with the delay between attempts.
        attempts: Total attempts, at least 1.
        timeout: Per-attempt timeout in seconds.

    Returns:
        The response body.

    Raises:
        ValueError: If attempts is below 1.
        FetchError: On a non-retryable HTTP status at once, otherwise after the
            last attempt fails.
    """
    if attempts < 1:
        raise ValueError(f"attempts must be at least 1, got {attempts}")
    open_url = opener if opener is not None else urllib.request.urlopen
    safe_url = redact(url)
    status: int | None = None
    body_head = ""
    failure = ""
    for attempt in range(1, attempts + 1):
        logger.debug("GET %s attempt %d/%d", safe_url, attempt, attempts)
        delay = 1.0 * 2 ** (attempt - 1)
        try:
            with open_url(url, timeout=timeout) as response:
                data: bytes = response.read()
                return data
        except urllib.error.HTTPError as err:
            status = err.code
            failure = f"HTTP {status}"
            body_head = _body_head(err, url)
            if not _is_retryable_status(status):
                raise FetchError(
                    f"GET {safe_url} failed: {failure}",
                    status=status,
                    body_head=body_head,
                ) from None
            retry_after = _retry_after_seconds(err)
            if retry_after is not None:
                delay = retry_after
        except (OSError, http.client.HTTPException) as err:
            status = None
            body_head = ""
            failure = type(err).__name__
        if attempt < attempts:
            logger.warning(
                "GET %s attempt %d/%d failed: %s; retrying in %.1fs",
                safe_url,
                attempt,
                attempts,
                failure,
                delay,
            )
            sleep(delay)
    raise FetchError(
        f"GET {safe_url} failed after {attempts} attempts: {failure}",
        status=status,
        body_head=body_head,
    )


class SecretFilter(logging.Filter):
    """Logging filter that masks secret values in records.

    Args:
        secrets: Values to mask. Empty values are dropped.
    """

    def __init__(self, secrets: Iterable[str]) -> None:
        super().__init__()
        self._secrets = sorted({s for s in secrets if s}, key=len, reverse=True)

    def _scrub_arg(self, arg: object) -> object:
        if isinstance(arg, str):
            return _scrub(arg, self._secrets)
        try:
            text = str(arg)
        except Exception:  # an arg whose str() fails is left for logging to handle
            return arg
        scrubbed = _scrub(text, self._secrets)
        return arg if scrubbed == text else scrubbed

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _scrub(record.msg, self._secrets)
        args = record.args
        if isinstance(args, tuple):
            record.args = tuple(self._scrub_arg(arg) for arg in args)
        elif isinstance(args, dict):
            record.args = {key: self._scrub_arg(value) for key, value in args.items()}
        if record.exc_text is None and record.exc_info:
            # Handler filters run before Formatter.format fills exc_text.
            try:
                record.exc_text = logging.Formatter().formatException(record.exc_info)
            except Exception:  # an unformattable exc_info is left for logging
                pass
        if isinstance(record.exc_text, str):
            record.exc_text = _scrub(record.exc_text, self._secrets)
        if isinstance(record.stack_info, str):
            record.stack_info = _scrub(record.stack_info, self._secrets)
        return True
