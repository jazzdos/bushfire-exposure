"""The `ref load-abs` command: load the ABS mesh blocks and Postal Areas."""

from pathlib import Path
from typing import Annotated

import typer

from fire_exposure.cli import group
from fire_exposure.config import Paths
from fire_exposure.load.abs import (
    DEFAULT_EDITION,
    AbsLoadError,
    load_abs,
)
from fire_exposure.sources.abs import DATASETS, AbsDataset
from fire_exposure.sources.abs_workbooks import AbsLayoutError
from fire_exposure.sources.firms import load_areas

_DATASET_BY_NAME = {d.dataset: d for d in DATASETS}


def _newest_landed(raw: Path, dataset: AbsDataset) -> Path | None:
    """Path of the file in the newest as_of directory, or None if there is none."""
    root = raw / dataset.dataset
    if not root.is_dir():
        return None
    stamps = sorted(p.name for p in root.iterdir() if p.is_dir())
    if not stamps:
        return None
    path = root / stamps[-1] / dataset.filename
    return path if path.is_file() else None


def _fail(message: str, code: int) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=code)


def _resolve(override: Path | None, name: str, raw: Path) -> Path:
    if override is not None:
        if not override.exists():
            raise _fail(f"file not found: {override}", 1)
        return override
    dataset = _DATASET_BY_NAME[name]
    found = _newest_landed(raw, dataset)
    if found is None:
        raise _fail(
            f"no landed {dataset.filename} under {raw / name}; "
            "run `ref fetch-abs` first or pass the path explicitly",
            1,
        )
    return found


def register(app: typer.Typer) -> None:
    @group(app, "ref").command("load-abs")
    def load_abs_command(
        area: Annotated[
            str,
            typer.Option(help="Area key from the area table to load."),
        ] = "wa",
        edition: Annotated[
            str,
            typer.Option(help="Edition name recorded with the load."),
        ] = DEFAULT_EDITION,
        mb: Annotated[
            Path | None,
            typer.Option(help="Mesh Block shapefile or zip; default: newest landed."),
        ] = None,
        poa: Annotated[
            Path | None,
            typer.Option(help="Postal Area shapefile or zip; default: newest landed."),
        ] = None,
        counts: Annotated[
            Path | None,
            typer.Option(help="Mesh Block counts workbook; default: newest landed."),
        ] = None,
        allocation: Annotated[
            Path | None,
            typer.Option(help="Postal Area allocation workbook; default: newest."),
        ] = None,
        dsn: Annotated[
            str | None,
            typer.Option(
                envvar="FIRE_EXPOSURE_DSN",
                help="PostgreSQL DSN; defaults to the FIRE_EXPOSURE_DSN env var.",
            ),
        ] = None,
    ) -> None:
        """Load ABS mesh blocks, counts and Postal Areas into the ref schema."""
        areas = load_areas()
        if area not in areas:
            known = ", ".join(sorted(areas))
            raise _fail(f"unknown area {area!r}; known areas: {known}", 2)
        if not dsn:
            raise _fail(
                "a database DSN is required: pass --dsn or set FIRE_EXPOSURE_DSN", 2
            )
        paths = Paths.from_env()
        mb_path = _resolve(mb, "abs_mb_2021", paths.raw)
        poa_path = _resolve(poa, "abs_poa_2021", paths.raw)
        counts_path = _resolve(counts, "abs_mb_counts_2021", paths.raw)
        allocation_path = _resolve(allocation, "abs_mb_poa_2021", paths.raw)
        try:
            result = load_abs(
                dsn,
                area_key=area,
                mb_shapefile=mb_path,
                poa_shapefile=poa_path,
                counts_workbook=counts_path,
                allocation_workbook=allocation_path,
                edition=edition,
                workdir=paths.interim / "abs",
            )
        except (AbsLoadError, AbsLayoutError, ValueError) as exc:
            raise _fail(str(exc), 1) from exc
        skipped = ", ".join(result.postal_areas_skipped) or "none"
        typer.echo(
            f"{result.action} edition {result.edition} state {result.state_code}"
        )
        typer.echo(
            f"mesh blocks: {result.mesh_blocks} "
            f"({result.mesh_blocks_null_geom} without geometry)"
        )
        typer.echo(
            f"postal areas: loaded {result.postal_areas_loaded} of "
            f"{result.postal_areas_selected} selected; skipped: {skipped}"
        )
        typer.echo(f"geometry repairs: {result.repairs}")
