"""Generate synthetic ABS-style shapefiles used as loader test fixtures.

Usage: python make_shapes.py [OUT_DIR]

Writes a Mesh Block layer (OUT_DIR/mb) and a Postal Area layer (OUT_DIR/poa)
laid out like the ABS 2021 ASGS downloads. They contain invented data only; no
real ABS file is downloaded or embedded. The shapefiles are built with the
`ogr2ogr` CLI from inline WKT. One mesh block is a self-intersecting bow-tie
(invalid geometry), and one mesh block and one postal area carry no shape.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

# (MB_CODE21, MB_CAT21, STE_CODE21, AREASQKM21, WKT or None for a null shape).
# The four WA codes and categories equal WA_ROWS in make_workbooks.py.
MbRow = tuple[str, str, str, float, str | None]

MB_FIELDS = ["MB_CODE21", "MB_CAT21", "STE_CODE21", "AREASQKM21"]
MB_TYPES = ["String(11)", "String(30)", "String(1)", "Real"]

MB_WA_VALID = "50000010000"
MB_WA_BOW_TIE = "50000020000"
MB_WA_COMMERCIAL = "50000030000"
MB_WA_NO_SHAPE = "50000040000"
MB_OTHER_STATE = "20000010000"

MB_ROWS: list[MbRow] = [
    (
        MB_WA_VALID,
        "Residential",
        "5",
        0.0412,
        "POLYGON((129.00 -25.90, 129.01 -25.90, 129.01 -25.91, "
        "129.00 -25.91, 129.00 -25.90))",
    ),
    (
        MB_WA_BOW_TIE,
        "Residential",
        "5",
        0.1275,
        "POLYGON((121.40 -30.70, 121.42 -30.72, 121.42 -30.70, "
        "121.40 -30.72, 121.40 -30.70))",
    ),
    (
        MB_WA_COMMERCIAL,
        "Commercial",
        "5",
        0.0338,
        "POLYGON((121.45 -30.75, 121.46 -30.75, 121.46 -30.76, "
        "121.45 -30.76, 121.45 -30.75))",
    ),
    (MB_WA_NO_SHAPE, "Parkland", "5", 12.5, None),
    (
        MB_OTHER_STATE,
        "Residential",
        "2",
        0.05,
        "POLYGON((144.90 -37.80, 144.91 -37.80, 144.91 -37.81, "
        "144.90 -37.81, 144.90 -37.80))",
    ),
]

# (POA_CODE21, POA_NAME21, AREASQKM21, WKT or None for a null shape).
PoaRow = tuple[str, str, float, str | None]

POA_FIELDS = ["POA_CODE21", "POA_NAME21", "AREASQKM21"]
POA_TYPES = ["String(4)", "String(40)", "Real"]

POA_ROWS: list[PoaRow] = [
    (
        "0872",
        "0872",
        0.0412,
        "POLYGON((128.99 -25.89, 129.02 -25.89, 129.02 -25.92, "
        "128.99 -25.92, 128.99 -25.89))",
    ),
    (
        "6430",
        "6430",
        0.1613,
        "POLYGON((121.39 -30.69, 121.47 -30.69, 121.47 -30.77, "
        "121.39 -30.77, 121.39 -30.69))",
    ),
    ("9797", "Migratory - Offshore - Shipping (WA)", 12.5, None),
]

MB_PRJ = (
    'GEOGCS["GDA2020",DATUM["GDA2020",SPHEROID["GRS 1980",6378137,'
    '298.257222101,AUTHORITY["EPSG","7019"]],AUTHORITY["EPSG","1168"]],'
    'PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],'
    'UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],'
    'AUTHORITY["EPSG","7844"]]'
)

# The ESRI style CRS string with no authority clause, as the real POA file has.
POA_PRJ = (
    'GEOGCS["GCS_GDA2020",DATUM["GDA2020",SPHEROID["GRS_1980",6378137.0,'
    '298.257222101]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)

POA_METADATA = (
    "<metadata><Esri><DataProperties><coordRef><type>Geographic</type>"
    "<geogcsn>GCS_GDA2020</geogcsn><peXml><![CDATA["
    "<GeographicCoordinateSystem xsi:type='typens:GeographicCoordinateSystem'>"
    "<WKID>7844</WKID><LatestWKID>7844</LatestWKID>"
    "</GeographicCoordinateSystem>]]></peXml></coordRef>"
    "</DataProperties></Esri></metadata>\n"
)


def _require_ogr2ogr() -> str:
    path = shutil.which("ogr2ogr")
    if path is None:
        raise RuntimeError("ogr2ogr is not installed; run: brew install gdal")
    return path


def _write_shapefile(
    shp: Path,
    fields: Sequence[str],
    types: Sequence[str],
    rows: Sequence[Sequence[str | float | None]],
) -> None:
    """Convert ``rows`` (WKT first, then the fields) to a shapefile at ``shp``."""
    ogr2ogr = _require_ogr2ogr()
    shp.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "layer.csv"
        with source.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["WKT", *fields])
            writer.writerows([["" if v is None else v for v in row] for row in rows])
        source.with_suffix(".csvt").write_text(
            ",".join(f'"{t}"' for t in ["String", *types]) + "\n"
        )
        subprocess.run(
            [
                ogr2ogr,
                "-f",
                "ESRI Shapefile",
                str(shp),
                str(source),
                "-oo",
                "GEOM_POSSIBLE_NAMES=WKT",
                "-oo",
                "KEEP_GEOM_COLUMNS=NO",
                "-a_srs",
                "EPSG:7844",
                "-nlt",
                "MULTIPOLYGON",
                "-overwrite",
            ],
            check=True,
            capture_output=True,
            text=True,
        )


def write_fixtures(out_dir: Path) -> tuple[Path, Path]:
    """Write the mesh block and postal area shapefiles under ``out_dir``.

    Returns the two ``.shp`` paths, mesh blocks first.
    """
    mb = out_dir / "mb" / "MB_2021_AUST_GDA2020.shp"
    poa = out_dir / "poa" / "POA_2021_AUST_GDA2020.shp"
    _write_shapefile(
        mb,
        MB_FIELDS,
        MB_TYPES,
        [(wkt, code, cat, state, area) for code, cat, state, area, wkt in MB_ROWS],
    )
    _write_shapefile(
        poa,
        POA_FIELDS,
        POA_TYPES,
        [(wkt, code, name, area) for code, name, area, wkt in POA_ROWS],
    )
    mb.with_suffix(".prj").write_text(MB_PRJ)
    poa.with_suffix(".prj").write_text(POA_PRJ)
    poa.with_suffix(".shp.xml").write_text(POA_METADATA)
    return mb, poa


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "out_dir",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parent / "shp",
        help="directory to write the shp/mb and shp/poa layers into",
    )
    args = parser.parse_args(argv)
    for path in write_fixtures(args.out_dir):
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
