"""Helpers for the OSM tests: build a PBF from the XML fixture and read it back.

The tests that use these fail, never skip, when osmium-tool is missing, the
same way the db tests fail when PostGIS is unreachable.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

OSM_XML = Path(__file__).parent / "fixtures" / "osm" / "buildings.osm"
HEADER_TIMESTAMP = "2026-11-19T20:21:22Z"


def require_osmium() -> str:
    """Return the osmium path, failing the test when it is not installed."""
    path = shutil.which("osmium")
    if path is None:
        pytest.fail(
            "osmium-tool is not installed; run: brew install osmium-tool",
            pytrace=False,
        )
    return path


def make_pbf(
    tmp_path: Path, *, with_header: bool = True, name: str = "fixture.osm.pbf"
) -> Path:
    """Convert the XML fixture to a PBF, optionally with a replication timestamp."""
    out = tmp_path / name
    cmd = [require_osmium(), "cat", str(OSM_XML), "-o", str(out), "--overwrite"]
    if with_header:
        cmd.append(f"--output-header=osmosis_replication_timestamp={HEADER_TIMESTAMP}")
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return out


def opl_ids(pbf: Path) -> set[str]:
    """Return the `w101`-style ids of every object in a PBF."""
    result = subprocess.run(
        [require_osmium(), "cat", "-f", "opl", str(pbf), "-o", "-"],
        check=True,
        capture_output=True,
        text=True,
    )
    return {line.split(" ", 1)[0] for line in result.stdout.splitlines() if line}
