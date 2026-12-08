"""The `offsite-sync` command: copy raw FIRMS files and the newest dump off site.

Credentials and the bucket come from the environment and are never printed.
The command only uploads: it never overwrites a key already in the bucket and
never deletes.

Exit codes: 0 on success, 1 on a storage error or when no dump was found (raw
files are still synced) and 2 when a required variable is missing.
"""

import os
from typing import Annotated, Final

import typer
from botocore.exceptions import BotoCoreError, ClientError

from fire_exposure.cli import hotspots
from fire_exposure.config import Paths
from fire_exposure.offsite import OffsiteStore, sync
from fire_exposure.s3 import BotoStore

ACCESS_KEY_ENV: Final = "BACKUP_AWS_ACCESS_KEY_ID"
SECRET_KEY_ENV: Final = "BACKUP_AWS_SECRET_ACCESS_KEY"
BUCKET_ENV: Final = "FIRE_EXPOSURE_BACKUP_BUCKET"
REGION_ENV: Final = "FIRE_EXPOSURE_BACKUP_REGION"
REQUIRED_ENV: Final = (ACCESS_KEY_ENV, SECRET_KEY_ENV, BUCKET_ENV, REGION_ENV)


def _usage_error(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=2)


def _fail_exit(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=1)


def open_store(access_key_id: str, secret_access_key: str, region: str) -> BotoStore:
    """Build the S3 client; tests replace this to avoid the network."""
    return BotoStore(
        access_key_id=access_key_id, secret_access_key=secret_access_key, region=region
    )


def register(app: typer.Typer) -> None:
    @app.command("offsite-sync")
    def offsite_sync(
        dry_run: Annotated[
            bool,
            typer.Option(
                "--dry-run", help="List what would be uploaded; upload nothing."
            ),
        ] = False,
    ) -> None:
        """Copy the raw FIRMS files and the newest dump to the backup bucket."""
        missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
        if missing:
            raise _usage_error(
                "missing required environment variable(s): " + ", ".join(missing)
            )
        access_key_id = os.environ[ACCESS_KEY_ENV]
        secret_access_key = os.environ[SECRET_KEY_ENV]
        bucket = os.environ[BUCKET_ENV]
        region = os.environ[REGION_ENV]
        secrets = [access_key_id, secret_access_key]
        paths = Paths.from_env()
        try:
            store: OffsiteStore = open_store(access_key_id, secret_access_key, region)
            result = sync(store, bucket, paths, dry_run=dry_run)
        except (BotoCoreError, ClientError, OSError) as err:
            raise _fail_exit(hotspots._scrub(err, secrets)) from None
        verb = "would upload" if dry_run else "uploaded"
        for key in result.uploaded:
            typer.echo(f"{verb} {key}")
        count = len(result.uploaded)
        if dry_run:
            typer.echo(
                f"dry run: {count} would be uploaded, {result.already_present} "
                "already present"
            )
        else:
            typer.echo(f"{count} uploaded, {result.already_present} already present")
        if result.dump_key is None:
            raise _fail_exit("no dump found under curated/pgdump")
