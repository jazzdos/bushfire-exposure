"""Dagster resources: the database, keys, alert URLs, data paths and the opener.

The secret fields (`Database.dsn`, `FirmsKey.map_key`, `Alerts.webhook_url`
and `Alerts.kuma_push_url`) are supplied as `dg.EnvVar`, so their values
never enter run config, which the login-less webserver shows.
The opener is a plain callable resource that tests replace; production
leaves it as None so the library uses real urllib.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import dagster as dg
import psycopg

from fire_exposure import db
from fire_exposure.config import Paths

Opener = Callable[..., Any]


class Database(dg.ConfigurableResource["Database"]):
    """The PostGIS database; supply `dsn` as `dg.EnvVar` (see the module docstring)."""

    dsn: str

    def open_connection(self) -> psycopg.Connection[Any]:
        """Open an autocommit connection, as `db.connect` does."""
        return db.connect(self.dsn)


class FirmsKey(dg.ConfigurableResource["FirmsKey"]):
    """The FIRMS MAP_KEY; supply `map_key` as `dg.EnvVar` (see the module docstring)."""

    map_key: str


class Alerts(dg.ConfigurableResource["Alerts"]):
    """Alert endpoints; supply both URLs as `dg.EnvVar` (see the module docstring)."""

    webhook_url: str
    kuma_push_url: str

    def secrets(self) -> list[str]:
        """The non-empty URLs, for masking in errors and logs."""
        return [url for url in (self.webhook_url, self.kuma_push_url) if url]


class DataPaths(dg.ConfigurableResource["DataPaths"]):
    """Data and log roots; each unset field falls back to the environment value."""

    data_root: str | None = None
    log_root: str | None = None

    def get_paths(self) -> Paths:
        """Resolve the roots, using `Paths.from_env` for any unset field."""
        env = Paths.from_env()
        return Paths(
            data_root=env.data_root
            if self.data_root is None
            else Path(self.data_root).expanduser(),
            log_root=env.log_root
            if self.log_root is None
            else Path(self.log_root).expanduser(),
        )
