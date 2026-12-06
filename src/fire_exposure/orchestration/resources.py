"""Dagster resources: the database, keys, alert URLs, site store, data paths and opener.

The secret fields (`Database.dsn`, `FirmsKey.map_key`, `Alerts.webhook_url` and
the two `Site` credentials) are supplied as `dg.EnvVar`, so their values
never enter run config, which the login-less webserver shows.
The opener is a plain callable resource that tests replace; production
leaves it as None so the library uses real urllib.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import dagster as dg
import psycopg

from fire_exposure import db, s3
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
    """Alert endpoint; supply `webhook_url` as `dg.EnvVar` (see module docstring)."""

    webhook_url: str

    def secrets(self) -> list[str]:
        """The webhook URL when non-empty, for masking in errors and logs."""
        return [self.webhook_url] if self.webhook_url else []


class Site(dg.ConfigurableResource["Site"]):
    """The site bucket, its CloudFront distribution and the upload credentials.

    Supply every field as `dg.EnvVar` (see the module docstring): the bucket and
    distribution are not secret, but the key pair is and must stay out of run config.
    """

    bucket: str
    distribution_id: str
    region: str
    access_key_id: str
    secret_access_key: str

    def secrets(self) -> list[str]:
        """The non-empty key id and secret, for masking in errors and logs."""
        return [v for v in (self.access_key_id, self.secret_access_key) if v]

    def open_store(self) -> s3.BotoStore:
        """A boto3 store built from this resource's fields only."""
        return s3.BotoStore(
            access_key_id=self.access_key_id,
            secret_access_key=self.secret_access_key,
            region=self.region,
        )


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
