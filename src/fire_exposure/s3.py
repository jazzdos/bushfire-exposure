"""Thin S3 and CloudFront client on boto3, injectable so tests use a fake.

Bucket, keys and distribution id are arguments, so the site sync and the
backup upload share this module. ``BotoStore`` is built from explicit
credentials only: it never reads the default credential chain or a profile.
Nothing here logs or prints a credential.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Final, Protocol

import boto3
from botocore.config import Config

DELETE_BATCH: Final = 1000
SHORT_CACHE: Final = "public, max-age=60"
HISTORY_CACHE: Final = "public, max-age=3600"
INVALIDATION_PATHS: Final = (
    "/index.html",
    "/status.*",
    "/data/*_latest.*",
    "/data/postal_areas.geojson",
)

_CONTENT_TYPES: Final = {
    ".html": "text/html; charset=utf-8",
    ".json": "application/json",
    ".csv": "text/csv; charset=utf-8",
    ".geojson": "application/geo+json",
}
_SHORT_CACHE_NAMES: Final = frozenset(
    {"index.html", "status.json", "status.html", "data/postal_areas.geojson"}
)


class SyncError(Exception):
    """The tree to sync is not a complete site, so nothing was touched."""


class ObjectStore(Protocol):
    def list_etags(self, bucket: str) -> dict[str, str]:
        """Return key to etag (quotes stripped) for every object in the bucket."""
        ...

    def put_object(
        self,
        bucket: str,
        key: str,
        body: bytes,
        *,
        content_type: str,
        cache_control: str,
    ) -> None: ...

    def delete_objects(self, bucket: str, keys: Sequence[str]) -> None: ...

    def create_invalidation(
        self, distribution_id: str, paths: Sequence[str], caller_reference: str
    ) -> None: ...


class BotoStore:
    """ObjectStore on boto3 with explicit credentials."""

    def __init__(
        self, *, access_key_id: str, secret_access_key: str, region: str
    ) -> None:
        session = boto3.session.Session(
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name=region,
        )
        config = Config(
            retries={"max_attempts": 3, "mode": "standard"},
            connect_timeout=10,
            read_timeout=60,
        )
        self._s3 = session.client("s3", config=config)
        self._cloudfront = session.client("cloudfront", config=config)
        self._region = region

    def __repr__(self) -> str:
        return f"BotoStore(region={self._region!r})"

    def list_etags(self, bucket: str) -> dict[str, str]:
        etags: dict[str, str] = {}
        paginator = self._s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=bucket):
            for item in page.get("Contents", []):
                etags[item["Key"]] = item["ETag"].strip('"')
        return etags

    def put_object(
        self,
        bucket: str,
        key: str,
        body: bytes,
        *,
        content_type: str,
        cache_control: str,
    ) -> None:
        self._s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=body,
            ContentType=content_type,
            CacheControl=cache_control,
        )

    def upload_file(self, bucket: str, key: str, path: Path) -> None:
        with path.open("rb") as handle:
            self._s3.put_object(Bucket=bucket, Key=key, Body=handle)

    def delete_objects(self, bucket: str, keys: Sequence[str]) -> None:
        for start in range(0, len(keys), DELETE_BATCH):
            batch = keys[start : start + DELETE_BATCH]
            response = self._s3.delete_objects(
                Bucket=bucket,
                Delete={"Objects": [{"Key": key} for key in batch], "Quiet": True},
            )
            errors = response.get("Errors", [])
            if errors:
                raise RuntimeError(f"S3 failed to delete {len(errors)} object(s)")

    def create_invalidation(
        self, distribution_id: str, paths: Sequence[str], caller_reference: str
    ) -> None:
        self._cloudfront.create_invalidation(
            DistributionId=distribution_id,
            InvalidationBatch={
                "Paths": {"Quantity": len(paths), "Items": list(paths)},
                "CallerReference": caller_reference,
            },
        )


def content_type_for(rel: str) -> str:
    suffix = PurePosixPath(rel).suffix
    try:
        return _CONTENT_TYPES[suffix]
    except KeyError:
        raise ValueError(f"no content type for {rel!r}") from None


def cache_control_for(rel: str) -> str:
    path = PurePosixPath(rel)
    parts = path.parts
    if rel in _SHORT_CACHE_NAMES:
        return SHORT_CACHE
    if len(parts) == 2 and parts[0] == "data" and "_latest." in path.name:
        return SHORT_CACHE
    if len(parts) == 3 and parts[:2] == ("data", "history") and path.suffix == ".csv":
        return HISTORY_CACHE
    raise ValueError(f"unexpected site path {rel!r}")


@dataclass(frozen=True)
class SyncResult:
    uploaded: tuple[str, ...]
    unchanged: tuple[str, ...]
    deleted: tuple[str, ...]


def _tree_files(directory: Path) -> dict[str, Path]:
    return {
        path.relative_to(directory).as_posix(): path
        for path in sorted(directory.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }


def sync_tree(store: ObjectStore, bucket: str, directory: Path) -> SyncResult:
    """Make the bucket match the directory: upload changed files, then delete extras.

    Refuses an empty tree or one without index.html before any store call, and
    resolves every file's headers first so an unexpected file stops the sync
    before anything is uploaded.
    """
    files = _tree_files(directory)
    if "index.html" not in files:
        raise SyncError(f"{directory} is empty or has no index.html; nothing synced")
    headers = {
        rel: (content_type_for(rel), cache_control_for(rel)) for rel in sorted(files)
    }
    etags = store.list_etags(bucket)
    uploaded: list[str] = []
    unchanged: list[str] = []
    for rel in sorted(files):
        body = files[rel].read_bytes()
        if etags.get(rel) == hashlib.md5(body, usedforsecurity=False).hexdigest():
            unchanged.append(rel)
            continue
        content_type, cache_control = headers[rel]
        store.put_object(
            bucket, rel, body, content_type=content_type, cache_control=cache_control
        )
        uploaded.append(rel)
    stale = sorted(set(etags) - set(files))
    if stale:
        store.delete_objects(bucket, stale)
    return SyncResult(tuple(uploaded), tuple(unchanged), tuple(stale))


def invalidate(
    store: ObjectStore, distribution_id: str, *, caller_reference: str
) -> None:
    store.create_invalidation(distribution_id, INVALIDATION_PATHS, caller_reference)
