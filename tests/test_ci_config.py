"""Static guards for the GitHub Actions workflow in .github/workflows/test.yml.

The workflow cannot be run from here, so these tests pin the parts that must
not drift: the PostGIS image, action pinning, the quality command order, the
read-only token, and the database DSN the db tests connect to.
"""

import re
from pathlib import Path
from typing import Any

# PyYAML is importable as a transitive dependency of the pre-commit dev
# dependency; it is not declared directly.
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "test.yml"

USES_PINNED = re.compile(r"uses:\s*\S+@[0-9a-f]{40}(\s|$)")
VERSION_TAG = re.compile(r"v\d+\.\d+\.\d+")


def _text() -> str:
    return WORKFLOW.read_text()


def _workflow() -> dict[str, Any]:
    loaded = yaml.safe_load(_text())
    assert isinstance(loaded, dict)
    return loaded


def _job() -> dict[str, Any]:
    job = _workflow()["jobs"]["checks"]
    assert isinstance(job, dict)
    return job


def _postgres() -> dict[str, Any]:
    service = _job()["services"]["postgres"]
    assert isinstance(service, dict)
    return service


def _uses_lines() -> list[tuple[int, str]]:
    lines = _text().splitlines()
    return [(i, line) for i, line in enumerate(lines) if "uses:" in line]


def test_service_image_matches_db_up() -> None:
    match = re.search(
        r'^IMAGE="([^"]+)"$',
        (ROOT / "scripts" / "db-up").read_text(),
        re.MULTILINE,
    )
    assert match is not None
    assert _postgres()["image"] == match.group(1)


def test_every_uses_is_sha_pinned() -> None:
    uses = _uses_lines()
    assert len(uses) >= 2
    for _, line in uses:
        assert USES_PINNED.search(line), line


def test_every_uses_has_version_comment() -> None:
    lines = _text().splitlines()
    for index, line in _uses_lines():
        above = lines[index - 1].strip() if index > 0 else ""
        trailing = line.split("#", 1)[1] if "#" in line else ""
        above_ok = above.startswith("#") and VERSION_TAG.search(above) is not None
        trailing_ok = VERSION_TAG.search(trailing) is not None
        assert above_ok or trailing_ok, line


def test_quality_commands_run_through_uv_run() -> None:
    runs = [step["run"] for step in _job()["steps"] if "run" in step]
    commands = [
        "uv run --no-sync ruff check",
        "uv run --no-sync ruff format --check",
        "uv run --no-sync mypy",
        "uv run --no-sync pytest -q",
    ]
    assert "uv sync --locked" in runs
    positions = [runs.index(command) for command in commands]
    assert positions == sorted(positions)
    assert runs.index("uv sync --locked") < positions[0]


def test_live_tests_stay_deselected() -> None:
    text = _text()
    for forbidden in ("-m live", "secrets.", "FIRMS"):
        assert forbidden not in text, forbidden


def test_permissions_read_only() -> None:
    assert _workflow()["permissions"] == {"contents": "read"}


def test_service_port_and_trust_auth() -> None:
    service = _postgres()
    assert service["env"]["POSTGRES_HOST_AUTH_METHOD"] == "trust"
    assert "55432:5432" in service["ports"]
    assert "--health-cmd" in service["options"]
    assert "pg_isready" in service["options"]


def test_dsn_matches_conftest_default() -> None:
    match = re.search(
        r'^DEFAULT_DSN\s*=\s*"([^"]+)"$',
        (ROOT / "tests" / "conftest.py").read_text(),
        re.MULTILINE,
    )
    assert match is not None
    assert _job()["env"]["FIRE_EXPOSURE_TEST_DSN"] == match.group(1)


def test_osmium_installed_before_pytest() -> None:
    runs = [step["run"] for step in _job()["steps"] if "run" in step]
    installs = [i for i, run in enumerate(runs) if "osmium-tool" in run]
    assert len(installs) == 1
    assert installs[0] < runs.index("uv run --no-sync pytest -q")


def test_gdal_installed_before_pytest() -> None:
    runs = [step["run"] for step in _job()["steps"] if "run" in step]
    installs = [i for i, run in enumerate(runs) if "gdal-bin" in run]
    assert len(installs) == 1
    assert installs[0] < runs.index("uv run --no-sync pytest -q")
