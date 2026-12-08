"""Weekly off-site copy of the raw FIRMS files and the newest database dump.

The raw tree is append-only and irreplaceable, so every FIRMS file under it is
copied to a private backup bucket, together with the newest nightly dump and its
counts sidecar. A key already in the bucket is never uploaded again and nothing
is ever deleted, so the bucket only grows. The store is injected; this module
holds no credentials.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from fire_exposure.config import Paths

FIRMS_DATASET_GLOB: Final = "firms_*"
DUMP_DIRECTORY: Final = "pgdump"
_DUMP_NAME: Final = re.compile(r"^\d{4}-\d{2}-\d{2}\.dump$")


class OffsiteStore(Protocol):
    def list_etags(self, bucket: str) -> dict[str, str]:
        """Return key to etag for every object in the bucket."""
        ...

    def upload_file(self, bucket: str, key: str, path: Path) -> None:
        """Stream the file to the bucket under the key."""
        ...


@dataclass(frozen=True, slots=True)
class Upload:
    """One file to copy and the bucket key it is stored under."""

    key: str
    path: Path


@dataclass(frozen=True, slots=True)
class SyncResult:
    """What a sync did, or with a dry run what it would do.

    Args:
        uploaded: Keys uploaded, or that would be, in upload order.
        already_present: Candidates skipped because the bucket held the key.
        dump_key: Key of the newest dump, or None when there is none.
    """

    uploaded: tuple[str, ...]
    already_present: int
    dump_key: str | None


@dataclass(frozen=True, slots=True)
class _Plan:
    candidates: tuple[Upload, ...]
    dump_key: str | None


def _key_for(path: Path, paths: Paths) -> str:
    return path.relative_to(paths.data_root).as_posix()


def _raw_uploads(paths: Paths) -> list[Upload]:
    if not paths.raw.is_dir():
        return []
    files = (
        path
        for dataset in paths.raw.glob(FIRMS_DATASET_GLOB)
        if dataset.is_dir() and not dataset.is_symlink()
        for path in dataset.rglob("*")
        if path.is_file() and not path.is_symlink() and not path.name.startswith(".")
    )
    return sorted(
        (Upload(_key_for(path, paths), path) for path in files),
        key=lambda upload: upload.key,
    )


def _dump_uploads(paths: Paths) -> list[Upload]:
    directory = paths.curated / DUMP_DIRECTORY
    if not directory.is_dir():
        return []
    dumps = sorted(
        path.name
        for path in directory.iterdir()
        if _DUMP_NAME.match(path.name) and path.is_file() and not path.is_symlink()
    )
    if not dumps:
        return []
    newest = directory / dumps[-1]
    uploads = [Upload(_key_for(newest, paths), newest)]
    counts = newest.with_suffix(".counts")
    if counts.is_file() and not counts.is_symlink():
        uploads.append(Upload(_key_for(counts, paths), counts))
    return uploads


def _plan_candidates(paths: Paths) -> _Plan:
    raw = _raw_uploads(paths)
    dump = _dump_uploads(paths)
    return _Plan(
        candidates=(*raw, *dump),
        dump_key=dump[0].key if dump else None,
    )


def plan(client: OffsiteStore, bucket: str, paths: Paths) -> SyncResult:
    """List the bucket once and work out what a sync would upload."""
    return _run(client, bucket, paths, dry_run=True)


def sync(
    client: OffsiteStore, bucket: str, paths: Paths, *, dry_run: bool = False
) -> SyncResult:
    """Upload the raw FIRMS files and newest dump that the bucket lacks.

    Never overwrites a key already present and never deletes. With `dry_run`
    nothing is uploaded.
    """
    return _run(client, bucket, paths, dry_run=dry_run)


def _run(
    client: OffsiteStore, bucket: str, paths: Paths, *, dry_run: bool
) -> SyncResult:
    wanted = _plan_candidates(paths)
    present = client.list_etags(bucket)
    missing = [upload for upload in wanted.candidates if upload.key not in present]
    if not dry_run:
        for upload in missing:
            client.upload_file(bucket, upload.key, upload.path)
    return SyncResult(
        uploaded=tuple(upload.key for upload in missing),
        already_present=len(wanted.candidates) - len(missing),
        dump_key=wanted.dump_key,
    )
