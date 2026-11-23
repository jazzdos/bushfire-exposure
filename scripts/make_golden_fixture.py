"""Extract the golden Wooroloo fixture from luminosity, read-only.

Writes tests/fixtures/golden_wooroloo: FIRMS-shaped hotspot CSVs, gzipped
reference extracts (buildings, mesh blocks, Postal Areas, static heat cells)
and a manifest. Output is deterministic: every query has an ORDER BY on a
unique key, gzip headers carry no name or mtime, and the manifest has sorted
keys and no timestamps. `--check` regenerates into a temp dir and compares
sha256 of every file against `--out`.

Transport: `docker -H ssh://luminosity exec -i <container> psql ...` against the
PostGIS container, which publishes no port. The flag is `-i`, not `-T`: `-T`
belongs to `docker compose exec` and plain `docker exec` rejects it with
"unknown shorthand flag: T". The session is forced read-only with
PGOPTIONS, and only SELECT inside COPY ... TO STDOUT is ever sent.

Do not run between 02:10Z and 04:00Z: luminosity's nightly jobs run then.

Usage: uv run python scripts/make_golden_fixture.py [--out DIR] [--check]
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import gzip
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path, PurePosixPath
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO_ROOT / "tests" / "fixtures" / "golden_wooroloo"


class Bbox(NamedTuple):
    west: float
    east: float
    south: float
    north: float


# Clip: EPSG:4326 degrees around the Wooroloo fire, 2021-01-31 to 2021-02-06.
BBOX = Bbox(west=116.20, east=116.45, south=-31.90, north=-31.70)
FIRST_DATE = date(2021, 1, 31)
LAST_DATE = date(2021, 2, 6)
DATES: tuple[date, ...] = tuple(
    FIRST_DATE + timedelta(days=n) for n in range((LAST_DATE - FIRST_DATE).days + 1)
)
FIRMS_SOURCES: tuple[str, ...] = ("VIIRS_SNPP_SP", "VIIRS_NOAA20_SP", "MODIS_SP")

DOCKER_HOST_URL = "ssh://luminosity"
CONTAINER = "fire-exposure-postgis-1"
DB_NAME = "exposure"
DB_USER = "postgres"
READ_ONLY_ENV = "PGOPTIONS=-cdefault_transaction_read_only=on"
SEGMENT_DEGREES = 0.005
TIMEOUT_SECONDS = 300

# Newest loaded building version, as the pipeline picks it.
NEWEST_VERSION = (
    "SELECT version_id FROM ref.building_version WHERE row_count IS NOT NULL "
    "ORDER BY extract_date DESC, version_id DESC LIMIT 1"
)

_VIIRS_COLUMNS = (
    "latitude",
    "longitude",
    "bright_ti4",
    "scan",
    "track",
    "acq_date",
    "acq_time",
    "satellite",
    "instrument",
    "confidence",
    "version",
    "bright_ti5",
    "frp",
    "daynight",
    "type",
)
_MODIS_COLUMNS = (
    "latitude",
    "longitude",
    "brightness",
    "scan",
    "track",
    "acq_date",
    "acq_time",
    "satellite",
    "instrument",
    "confidence",
    "version",
    "bright_t31",
    "frp",
    "daynight",
    "type",
)
_DERIVED_COLUMNS = {
    "acq_date": "to_char(acquired_at AT TIME ZONE 'UTC', 'YYYY-MM-DD')",
    "acq_time": "to_char(acquired_at AT TIME ZONE 'UTC', 'HH24MI')",
}


class ExtractionError(RuntimeError):
    """The docker or ssh transport, or the query, failed."""


def sensor_of(source: str) -> str:
    """core.hotspot.sensor for a FIRMS source, e.g. VIIRS_SNPP_SP -> VIIRS_SNPP."""
    if source not in FIRMS_SOURCES:
        raise ValueError(f"unknown source {source!r}; known: {list(FIRMS_SOURCES)}")
    return source.removesuffix("_SP")


def hotspot_columns(source: str) -> tuple[str, ...]:
    """FIRMS column names, in file order, for `source`."""
    return _MODIS_COLUMNS if sensor_of(source) == "MODIS" else _VIIRS_COLUMNS


def envelope_sql(bbox: Bbox) -> str:
    """The clip envelope in EPSG:9473, segmentized so edges follow the projection."""
    return (
        f"ST_Transform(ST_Segmentize(ST_MakeEnvelope({bbox.west}, {bbox.south}, "
        f"{bbox.east}, {bbox.north}, 4326), {SEGMENT_DEGREES}), 9473)"
    )


def select_hotspots(source: str, day: date, bbox: Bbox) -> str:
    select_list = ", ".join(
        f"{_DERIVED_COLUMNS[c]} AS {c}" if c in _DERIVED_COLUMNS else c
        for c in hotspot_columns(source)
    )
    return (
        f"SELECT {select_list} FROM core.hotspot "
        f"WHERE sensor = '{sensor_of(source)}' AND utc_date = DATE '{day.isoformat()}' "
        f"AND longitude BETWEEN {bbox.west} AND {bbox.east} "
        f"AND latitude BETWEEN {bbox.south} AND {bbox.north} "
        "ORDER BY acquired_at, hotspot_id"
    )


def select_building(bbox: Bbox) -> str:
    return (
        "SELECT osm_type, osm_id, building, mb_code_2021, "
        "encode(ST_AsBinary(geom), 'hex') AS geom_wkb_hex FROM ref.building "
        f"WHERE version_id = ({NEWEST_VERSION}) "
        f"AND ST_Intersects(geom, {envelope_sql(bbox)}) "
        "ORDER BY osm_type, osm_id"
    )


def select_mesh_block(bbox: Bbox) -> str:
    return (
        "SELECT mb_code_2021, mb_category, state_code, dwellings, persons, "
        "poa_code_2021, encode(ST_AsBinary(geom), 'hex') AS geom_wkb_hex "
        f"FROM ref.mesh_block WHERE ST_Intersects(geom, {envelope_sql(bbox)}) "
        "ORDER BY mb_code_2021"
    )


def select_postal_area(bbox: Bbox) -> str:
    return (
        "SELECT poa_code_2021, encode(ST_AsBinary(geom), 'hex') AS geom_wkb_hex "
        f"FROM ref.postal_area WHERE ST_Intersects(geom, {envelope_sql(bbox)}) "
        "ORDER BY poa_code_2021"
    )


def select_static_heat_source(bbox: Bbox) -> str:
    # built_at is left out on purpose: it would make the output time-dependent.
    return (
        "SELECT cell_id, reason, encode(ST_AsBinary(geom), 'hex') AS geom_wkb_hex "
        f"FROM ref.static_heat_source WHERE ST_Intersects(geom, {envelope_sql(bbox)}) "
        "ORDER BY cell_id"
    )


def select_building_version() -> str:
    return (
        "SELECT extract_date, source_sha256, filtered_sha256 "
        f"FROM ref.building_version WHERE version_id = ({NEWEST_VERSION}) "
        "ORDER BY version_id"
    )


def select_abs_edition() -> str:
    return "SELECT edition, state_code FROM ref.abs_edition ORDER BY edition"


def psql_command(select: str) -> list[str]:
    """The docker argument list that runs `select` as a read-only COPY."""
    return [
        "docker",
        "-H",
        DOCKER_HOST_URL,
        "exec",
        "-i",
        "-e",
        READ_ONLY_ENV,
        CONTAINER,
        "psql",
        "-U",
        DB_USER,
        "-X",
        "-q",
        "-v",
        "ON_ERROR_STOP=1",
        "-c",
        f"COPY ({select}) TO STDOUT WITH (FORMAT csv, HEADER true)",
        DB_NAME,
    ]


def run_copy(select: str) -> bytes:
    """Run `select` on luminosity and return the CSV bytes, header included."""
    try:
        proc = subprocess.run(
            psql_command(select),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=TIMEOUT_SECONDS,
        )
    except FileNotFoundError:
        raise ExtractionError("docker is not on PATH") from None
    except subprocess.TimeoutExpired:
        raise ExtractionError(
            f"timed out after {TIMEOUT_SECONDS}s talking to {DOCKER_HOST_URL}"
        ) from None
    if proc.returncode != 0:
        detail = proc.stderr.decode(errors="replace").strip()[-500:]
        raise ExtractionError(
            f"docker exec via {DOCKER_HOST_URL} failed with exit "
            f"{proc.returncode}: {detail}"
        )
    return proc.stdout


def csv_rows(data: bytes) -> list[list[str]]:
    """Parsed rows of a CSV body, header first."""
    return list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))


def row_count(data: bytes) -> int:
    """Data rows in a CSV body, not counting the header."""
    return max(len(csv_rows(data)) - 1, 0)


def write_gzip(path: Path, data: bytes) -> None:
    """Write `data` gzipped with no filename and mtime 0, so bytes are stable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(
            filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9
        ) as zipped:
            zipped.write(data)


def sha256_tree(root: Path) -> dict[str, str]:
    """sha256 of every file under `root`, keyed by posix path relative to it."""
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def single_row(data: bytes, what: str) -> dict[str, str]:
    rows = csv_rows(data)
    if len(rows) != 2:
        raise ExtractionError(f"expected exactly one {what} row, got {len(rows) - 1}")
    return dict(zip(rows[0], rows[1], strict=True))


def build(out: Path) -> None:
    """Extract every file into `out`, which must be an empty directory."""
    counts: dict[str, int] = {}

    for source in FIRMS_SOURCES:
        for day in DATES:
            body = run_copy(select_hotspots(source, day, BBOX))
            rows = row_count(body)
            if rows == 0:
                continue
            rel = f"firms/{source}_{day.isoformat()}.csv"
            (out / "firms").mkdir(exist_ok=True)
            (out / rel).write_bytes(body)
            counts[rel] = rows

    gz_tables = {
        "ref_building.csv.gz": select_building(BBOX),
        "ref_mesh_block.csv.gz": select_mesh_block(BBOX),
        "ref_postal_area.csv.gz": select_postal_area(BBOX),
        "ref_static_heat_source.csv.gz": select_static_heat_source(BBOX),
    }
    for rel, select in gz_tables.items():
        body = run_copy(select)
        write_gzip(out / rel, body)
        counts[rel] = row_count(body)

    version = single_row(run_copy(select_building_version()), "building_version")
    edition = single_row(run_copy(select_abs_edition()), "abs_edition")
    manifest = {
        "abs_edition": edition["edition"],
        "bbox": {
            "east": BBOX.east,
            "north": BBOX.north,
            "south": BBOX.south,
            "west": BBOX.west,
        },
        "building_version": version,
        "dates": [d.isoformat() for d in DATES],
        "firms_sources": list(FIRMS_SOURCES),
        "row_counts": counts,
        "state_code": edition["state_code"],
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def is_generated(rel: str) -> bool:
    """True for the files this script owns: manifest.json, ref_*.csv.gz, firms/*.csv.

    Anything else under the output directory (NOTICE.md, strays) is never
    written or deleted by this script.
    """
    parts = PurePosixPath(rel).parts
    if len(parts) == 1:
        return rel == "manifest.json" or fnmatch.fnmatchcase(rel, "ref_*.csv.gz")
    return len(parts) == 2 and parts[0] == "firms" and parts[1].endswith(".csv")


def check_out_dir(out: Path) -> None:
    """Refuse an --out that is not a fixture directory.

    A missing or empty directory is fine, and so is one holding only NOTICE.md.
    Otherwise it must already hold manifest.json, so a wrong --out is never
    mistaken for a fixture.
    """
    if not out.exists():
        return
    if not out.is_dir():
        raise ExtractionError(f"--out {out} is not a directory")
    others = [rel for rel in sha256_tree(out) if rel != "NOTICE.md"]
    if others and not (out / "manifest.json").is_file():
        raise ExtractionError(
            f"refusing --out {out}: it holds files but no manifest.json, so it "
            "does not look like a golden fixture directory"
        )


def install(staged: Path, out: Path) -> None:
    """Replace the generated files in `out` with those in `staged`."""
    if out.exists():
        for rel in sha256_tree(out):
            if is_generated(rel):
                (out / rel).unlink()
        firms = out / "firms"
        if firms.is_dir() and not any(firms.iterdir()):
            firms.rmdir()
    for rel in sha256_tree(staged):
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(staged / rel, target)


def differences(staged: Path, out: Path) -> list[str]:
    fresh = sha256_tree(staged)
    have = {k: v for k, v in sha256_tree(out).items() if is_generated(k)}
    return sorted(k for k in fresh.keys() | have.keys() if fresh.get(k) != have.get(k))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output dir")
    parser.add_argument(
        "--check",
        action="store_true",
        help="regenerate into a temp dir and compare sha256 with --out",
    )
    args = parser.parse_args(argv)
    out: Path = args.out

    if not args.check:
        try:
            check_out_dir(out)
        except ExtractionError as exc:
            print(f"make_golden_fixture: {exc}", file=sys.stderr)
            return 2

    with tempfile.TemporaryDirectory(prefix="golden_fixture_") as tmp:
        staged = Path(tmp)
        try:
            build(staged)
        except ExtractionError as exc:
            print(f"make_golden_fixture: {exc}", file=sys.stderr)
            return 2
        if args.check:
            differing = differences(staged, out)
            if differing:
                print("make_golden_fixture: differs from the live data:")
                for rel in differing:
                    print(f"  {rel}")
                return 1
            print("make_golden_fixture: fixture matches the live data")
            return 0
        install(staged, out)
    for rel, digest in sorted(sha256_tree(out).items()):
        print(f"{digest}  {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
