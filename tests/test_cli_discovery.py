"""Tests for CLI module discovery and the migrate command."""

import importlib
import subprocess
import sys
import textwrap
from pathlib import Path

import psycopg
import pytest
from typer.testing import CliRunner

import fire_exposure.cli
from fire_exposure.cli import build_app, group

runner = CliRunner()


def write_module(
    directory: Path, name: str, body: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    (directory / f"{name}.py").write_text(textwrap.dedent(body))
    monkeypatch.delitem(sys.modules, f"fire_exposure.cli.{name}", raising=False)


@pytest.fixture
def extra_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(
        fire_exposure.cli, "__path__", [*fire_exposure.cli.__path__, str(tmp_path)]
    )
    importlib.invalidate_caches()
    return tmp_path


def test_new_module_is_discovered(
    extra_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_module(
        extra_dir,
        "zz_probe",
        """
        def register(app):
            @app.command("zz-temp-probe")
            def probe() -> None:
                print("probe ran")
        """,
        monkeypatch,
    )
    result = runner.invoke(build_app(), ["--help"])
    assert result.exit_code == 0
    assert "zz-temp-probe" in result.output
    result = runner.invoke(build_app(), ["zz-temp-probe"])
    assert result.exit_code == 0
    assert "probe ran" in result.output


def test_underscore_modules_are_skipped(
    extra_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_module(extra_dir, "_helper", "raise RuntimeError('imported')", monkeypatch)
    result = runner.invoke(build_app(), ["--help"])
    assert result.exit_code == 0


def test_group_is_shared(extra_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for module, command in (("zz_one", "alpha"), ("zz_two", "beta")):
        write_module(
            extra_dir,
            module,
            f"""
            from fire_exposure.cli import group

            def register(app):
                @group(app, "ref").command("{command}")
                def run() -> None:
                    pass
            """,
            monkeypatch,
        )
    app = build_app()
    result = runner.invoke(app, ["ref", "--help"])
    assert result.exit_code == 0
    assert "alpha" in result.output
    assert "beta" in result.output
    assert group(app, "ref") is group(app, "ref")


def test_missing_register_raises(
    extra_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_module(extra_dir, "zz_noreg", "X = 1", monkeypatch)
    with pytest.raises(TypeError, match="zz_noreg"):
        build_app()


def test_migrate_in_help_and_help_exits_0() -> None:
    app = build_app()
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "migrate" in result.output
    result = runner.invoke(app, ["migrate", "--help"])
    assert result.exit_code == 0


def test_console_script_migrate_help() -> None:
    script = Path(sys.executable).parent / "fire-exposure"
    done = subprocess.run(
        [str(script), "migrate", "--help"], capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr


def test_failed_connection_does_not_print_dsn_password() -> None:
    script = Path(sys.executable).parent / "fire-exposure"
    dsn = "postgresql://user:s3cretpw@127.0.0.1:1/db?connect_timeout=2"
    done = subprocess.run(
        [str(script), "migrate", "--dsn", dsn], capture_output=True, text=True
    )
    assert done.returncode != 0
    assert "s3cretpw" not in done.stdout + done.stderr


@pytest.mark.db
def test_migrate_option_creates_schemas(db_dsn: str) -> None:
    result = runner.invoke(build_app(), ["migrate", "--dsn", db_dsn])
    assert result.exit_code == 0, result.output
    assert "applied 0001 base" in result.output
    assert db_dsn not in result.output
    with psycopg.connect(db_dsn) as conn:
        schemas = {
            row[0]
            for row in conn.execute(
                "SELECT schema_name FROM information_schema.schemata"
            ).fetchall()
        }
    assert {"meta", "core", "ref", "mart"} <= schemas


@pytest.mark.db
def test_migrate_reads_env_and_is_idempotent(db_dsn: str) -> None:
    env = {"FIRE_EXPOSURE_DSN": db_dsn}
    first = runner.invoke(build_app(), ["migrate"], env=env)
    assert first.exit_code == 0, first.output
    second = runner.invoke(build_app(), ["migrate"], env=env)
    assert second.exit_code == 0, second.output
    assert "no migrations to apply" in second.output
