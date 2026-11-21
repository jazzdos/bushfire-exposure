"""Tests for the OSM XML fixture and the osmium helpers."""

import subprocess
from pathlib import Path

from osm_helpers import make_pbf, opl_ids, require_osmium

HEADER_OPTION = "header.option.osmosis_replication_timestamp"


def _header_value(pbf: Path) -> str:
    result = subprocess.run(
        [require_osmium(), "fileinfo", "-g", HEADER_OPTION, str(pbf)],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def test_pbf_carries_replication_timestamp(tmp_path: Path) -> None:
    assert _header_value(make_pbf(tmp_path)) == "2026-11-19T20:21:22Z"


def test_pbf_without_header_has_empty_timestamp(tmp_path: Path) -> None:
    pbf = make_pbf(tmp_path, with_header=False, name="bare.osm.pbf")
    assert _header_value(pbf) == ""


def test_unfiltered_pbf_holds_every_fixture_object(tmp_path: Path) -> None:
    ids = opl_ids(make_pbf(tmp_path))
    assert {"w101", "w102", "w103", "w104", "w105", "w106", "w107"} <= ids
    assert {"r201", "n301"} <= ids


def test_fixture_is_sorted_and_complete(tmp_path: Path) -> None:
    pbf = make_pbf(tmp_path)
    info = subprocess.run(
        [require_osmium(), "fileinfo", "-e", "-g", "data.objects_ordered", str(pbf)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert info.stdout.strip() == "yes"
    subprocess.run([require_osmium(), "check-refs", "-r", str(pbf)], check=True)
