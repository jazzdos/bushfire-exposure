"""The `ref load-osm` command: load a filtered OSM buildings PBF into `ref.building`."""

from pathlib import Path
from typing import Annotated

import psycopg
import typer

from fire_exposure.cli import group
from fire_exposure.config import Paths
from fire_exposure.load.abs import OgrError
from fire_exposure.load.buildings import BuildingLoadError, load_buildings
from fire_exposure.sources.osm import DATASET

PBF_GLOB = "*-buildings.osm.pbf"


def _newest_landed(raw: Path) -> Path | None:
    """Last matching file in the newest as_of directory, or None if there is none."""
    root = raw / DATASET
    if not root.is_dir():
        return None
    stamps = sorted(p.name for p in root.iterdir() if p.is_dir())
    if not stamps:
        return None
    files = sorted(p for p in (root / stamps[-1]).glob(PBF_GLOB) if p.is_file())
    return files[-1] if files else None


def _fail(message: str, code: int) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=code)


def _resolve(override: Path | None, raw: Path) -> Path:
    if override is not None:
        if not override.exists():
            raise _fail(f"file not found: {override}", 1)
        return override
    found = _newest_landed(raw)
    if found is None:
        raise _fail(
            f"no landed {PBF_GLOB} under {raw / DATASET}; "
            "run `ref fetch-osm` first or pass the path explicitly",
            1,
        )
    return found


def register(app: typer.Typer) -> None:
    @group(app, "ref").command("load-osm")
    def load_osm_command(
        pbf: Annotated[
            Path | None,
            typer.Option(help="Filtered buildings PBF; default: newest landed."),
        ] = None,
        dsn: Annotated[
            str | None,
            typer.Option(
                envvar="FIRE_EXPOSURE_DSN",
                help="PostgreSQL DSN; defaults to the FIRE_EXPOSURE_DSN env var.",
            ),
        ] = None,
    ) -> None:
        """Load the OSM buildings PBF into a per-version ref.building partition."""
        if not dsn:
            raise _fail(
                "a database DSN is required: pass --dsn or set FIRE_EXPOSURE_DSN", 2
            )
        pbf_path = _resolve(pbf, Paths.from_env().raw)
        try:
            result = load_buildings(dsn, pbf=pbf_path)
        except (BuildingLoadError, OgrError, psycopg.Error) as exc:
            raise _fail(str(exc), 1) from exc
        typer.echo(f"{result.action} building version {result.version_id}")
        typer.echo(
            f"buildings: {result.row_count} "
            f"({result.polygons} polygons, {result.points} points)"
        )
        typer.echo(f"without mesh block: {result.without_mesh_block}")
