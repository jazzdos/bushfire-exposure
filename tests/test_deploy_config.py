"""Static guards for the luminosity deploy files under deploy/ and .env.tpl.

Nothing here starts a container, reaches luminosity or reads a real secret.
The only docker command is `docker compose ... config -q` against a dummy env
file, and it is skipped when no docker compose is reachable.
"""

import functools
import os
import re
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Final

import pytest

# PyYAML is importable as a transitive dependency of the pre-commit dev
# dependency; it is not declared directly.
import yaml

ROOT: Final = Path(__file__).resolve().parents[1]
DEPLOY: Final = ROOT / "deploy"
COMPOSE: Final = DEPLOY / "compose.yaml"
DAGSTER_YAML: Final = DEPLOY / "dagster.yaml"
WORKSPACE_YAML: Final = DEPLOY / "workspace.yaml"
INIT_SQL: Final = DEPLOY / "postgis" / "init.sql"
ENV_TPL: Final = ROOT / ".env.tpl"
DB_UP: Final = ROOT / "scripts" / "db-up"
SERVICE_UNIT: Final = DEPLOY / "systemd" / "fire-exposure.service"
ALERT_UNIT: Final = DEPLOY / "systemd" / "fire-exposure-alert@.service"
OFFSITE_UNIT: Final = DEPLOY / "systemd" / "fire-exposure-offsite.service"
OFFSITE_TIMER: Final = DEPLOY / "systemd" / "fire-exposure-offsite.timer"
SHIP: Final = DEPLOY / "ship.sh"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "24a-deploy-config.md"
WALKTHROUGH_52: Final = ROOT / "docs" / "walkthroughs" / "52-postgis-clean-restart.md"
DESIGN: Final = ROOT / "docs" / "plans" / "2026-11-20-bushfire-exposure-design.md"
WALKTHROUGH_56: Final = ROOT / "docs" / "walkthroughs" / "56-tailnet-bind-docs.md"
WALKTHROUGH_58: Final = (
    ROOT / "docs" / "walkthroughs" / "58-postgis-data-path-config.md"
)
WALKTHROUGH_55: Final = ROOT / "docs" / "walkthroughs" / "55-postgis-data-on-ssd.md"
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
PG_MOVE_HEADING: Final = "## 2026-12-05 PostGIS data directory moved to the root SSD"

OWN_IMAGE: Final = "fire-exposure:${FIRE_EXPOSURE_RELEASE}"
DAGSTER_SERVICES: Final = ("code", "dagster-webserver", "dagster-daemon")
HOST_USER: Final = "${FIRE_EXPOSURE_UID}:${FIRE_EXPOSURE_GID}"
DAGSTER_HOME: Final = "/opt/dagster/dagster_home"
DATA_ROOT: Final = "/mnt/data/fire-exposure"
SHA: Final = "0123456789abcdef0123456789abcdef01234567"
PG_DATA: Final = "FIRE_EXPOSURE_PG_DATA"
PG_DATA_TARGET: Final = "/var/lib/postgresql/data"
# The untracked host env file on luminosity, relative to the login user's home.
HOST_ENV: Final = ".config/fire-exposure/host.env"
LOAD_HOST_ENV: Final = '. "$HOME/.config/fire-exposure/host.env"'
# Retired variable; the name is assembled so a repo-wide grep for the old
# tool stays empty.
RETIRED_HEARTBEAT_VARIABLE: Final = "KU" + "MA_PUSH_URL"

# Dummy values only; the loopback address is allowlisted by scripts/scan-identity.
DUMMY_ENV: Final = {
    "FIRE_EXPOSURE_RELEASE": SHA,
    "FIRE_EXPOSURE_UID": "1000",
    "FIRE_EXPOSURE_GID": "1000",
    "FIRE_EXPOSURE_BIND_ADDR": "127.0.0.1",
    "FIRE_EXPOSURE_PG_DATA": "/srv/fire-exposure-dummy/pg",
    "POSTGRES_PASSWORD": "not-a-real-password",
    "FIRMS_MAP_KEY": "not-a-real-map-key",
    "DISCORD_WEBHOOK_URL": "https://discord.invalid/not-a-real-webhook",
    "SITE_AWS_ACCESS_KEY_ID": "not-a-real-key-id",
    "SITE_AWS_SECRET_ACCESS_KEY": "not-a-real-secret",
    "BACKUP_AWS_ACCESS_KEY_ID": "not-a-real-backup-key-id",
    "BACKUP_AWS_SECRET_ACCESS_KEY": "not-a-real-backup-secret",
}

# The site-uploader key reaches the code service under these names only. The
# default AWS credential chain reads AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY
# and AWS_PROFILE, so none of them may appear in compose or .env.tpl.
SITE_SECRETS: Final = ("SITE_AWS_ACCESS_KEY_ID", "SITE_AWS_SECRET_ACCESS_KEY")
# The off-site uploader key follows the same rule under BACKUP_AWS_ names.
BACKUP_SECRETS: Final = ("BACKUP_AWS_ACCESS_KEY_ID", "BACKUP_AWS_SECRET_ACCESS_KEY")
BACKUP_LITERALS: Final = {
    "FIRE_EXPOSURE_BACKUP_BUCKET": "jazzdos-fire-exposure-backup",
    "FIRE_EXPOSURE_BACKUP_REGION": "ap-southeast-2",
}
SITE_LITERALS: Final = {
    "FIRE_EXPOSURE_SITE_BUCKET": "jazzdos-fire-exposure-site",
    "FIRE_EXPOSURE_SITE_DISTRIBUTION_ID": "EOI8ASOXCUZUN",
    "FIRE_EXPOSURE_SITE_REGION": "ap-southeast-2",
}


def _load_yaml(path: Path) -> dict[str, Any]:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _services() -> dict[str, dict[str, Any]]:
    services = _load_yaml(COMPOSE)["services"]
    assert isinstance(services, dict)
    return services


def _db_up_image() -> str:
    match = re.search(r'^IMAGE="([^"]+)"$', DB_UP.read_text(), re.MULTILINE)
    assert match is not None
    return match.group(1)


# ---------------------------------------------------------------- compose


def test_compose_project_name_is_fire_exposure() -> None:
    assert _load_yaml(COMPOSE)["name"] == "fire-exposure"


def test_compose_defines_exactly_the_four_services() -> None:
    assert set(_services()) == {"postgis", *DAGSTER_SERVICES}


def test_compose_images_are_digest_pinned_or_the_release_image() -> None:
    for name, service in _services().items():
        image = service["image"]
        if image.startswith("fire-exposure:"):
            assert image == OWN_IMAGE, name
        else:
            assert "@sha256:" in image, name
    assert _services()["postgis"]["image"] == _db_up_image()


@pytest.mark.parametrize("name", DAGSTER_SERVICES)
def test_dagster_service_uses_the_release_image(name: str) -> None:
    assert _services()[name]["image"] == OWN_IMAGE


@pytest.mark.parametrize(
    ("name", "mem_limit", "cpus"),
    [
        ("postgis", "2g", 1.0),
        ("code", "6g", 1.5),
        ("dagster-webserver", "512m", 0.5),
        ("dagster-daemon", "512m", 0.5),
    ],
)
def test_compose_service_has_memory_and_cpu_limits(
    name: str, mem_limit: str, cpus: float
) -> None:
    service = _services()[name]
    assert service["mem_limit"] == mem_limit
    assert service["cpus"] == pytest.approx(cpus)


def test_compose_never_mounts_the_docker_socket() -> None:
    assert "docker.sock" not in COMPOSE.read_text(encoding="utf-8")
    for service in _services().values():
        for volume in service.get("volumes", []):
            assert "docker.sock" not in str(volume)


def test_compose_publishes_only_the_webserver_on_the_bind_address() -> None:
    published = {name for name, s in _services().items() if s.get("ports")}
    assert published == {"dagster-webserver"}
    ports = _services()["dagster-webserver"]["ports"]
    assert ports == ["${FIRE_EXPOSURE_BIND_ADDR}:3000:3000"]
    assert ports[0].rsplit(":", 2)[0] == "${FIRE_EXPOSURE_BIND_ADDR}"


@pytest.mark.parametrize(
    "variable",
    [
        "FIRE_EXPOSURE_RELEASE",
        "FIRE_EXPOSURE_UID",
        "FIRE_EXPOSURE_GID",
        "FIRE_EXPOSURE_BIND_ADDR",
        "FIRE_EXPOSURE_PG_DATA",
    ],
)
def test_compose_requires_non_secret_variable_to_be_set(variable: str) -> None:
    guards = [str(value) for value in _load_yaml(COMPOSE)["x-required"].values()]
    assert any(guard.startswith("${" + variable + ":?") for guard in guards)


def test_compose_never_guards_a_secret() -> None:
    # `config` prints guarded values, so a guarded secret would be printed.
    guards = str(_load_yaml(COMPOSE)["x-required"])
    for secret in ("POSTGRES_PASSWORD", "FIRMS_MAP_KEY", "WEBHOOK"):
        assert secret not in guards


def test_postgis_has_tuning_flags_init_script_and_no_port() -> None:
    postgis = _services()["postgis"]
    assert "ports" not in postgis
    assert "user" not in postgis
    command = postgis["command"]
    assert command[0] == "postgres"
    for setting in (
        "shared_buffers=512MB",
        "work_mem=32MB",
        "maintenance_work_mem=256MB",
    ):
        assert setting in command
    assert any(
        isinstance(volume, str)
        and volume.startswith("./postgis/init.sql:/docker-entrypoint-initdb.d/")
        for volume in postgis["volumes"]
    )


def test_postgis_data_is_a_bind_mount_from_pg_data_that_is_never_created() -> None:
    # Long syntax with create_host_path false: a missing directory fails the
    # start instead of docker creating it and PostGIS initialising it empty.
    data = [
        volume
        for volume in _services()["postgis"]["volumes"]
        if isinstance(volume, dict) and volume.get("target") == PG_DATA_TARGET
    ]
    assert data == [
        {
            "type": "bind",
            "source": "${" + PG_DATA + "}",
            "target": PG_DATA_TARGET,
            "bind": {"create_host_path": False},
        }
    ]


def test_compose_pg_data_has_no_default_and_names_the_host_env_file() -> None:
    text = COMPOSE.read_text(encoding="utf-8")
    suffixes = re.findall(r"\$\{" + PG_DATA + r"([^}]*)\}", text)
    assert suffixes
    assert all(s == "" or s.startswith(":?") for s in suffixes), suffixes
    [guard] = [s for s in suffixes if s]
    assert "~/" + HOST_ENV in guard


def test_compose_no_longer_hardcodes_the_old_pg_path() -> None:
    assert f"{DATA_ROOT}/pg" not in COMPOSE.read_text(encoding="utf-8")


def test_init_sql_creates_the_exposure_and_dagster_databases() -> None:
    sql = INIT_SQL.read_text(encoding="utf-8")
    assert re.search(r"^CREATE DATABASE exposure;$", sql, re.MULTILINE)
    assert re.search(r"^CREATE DATABASE dagster;$", sql, re.MULTILINE)


@pytest.mark.parametrize("name", DAGSTER_SERVICES)
def test_dagster_service_runs_as_the_host_user(name: str) -> None:
    # The image user is uid 10001; the host bind mounts belong to the login
    # user, so the Dagster containers run as that user's uid and gid.
    assert _services()[name]["user"] == HOST_USER


@pytest.mark.parametrize("name", DAGSTER_SERVICES)
def test_dagster_service_home_is_a_writable_tmpfs_with_the_config(name: str) -> None:
    service = _services()[name]
    assert service["environment"]["DAGSTER_HOME"] == DAGSTER_HOME
    assert service["environment"]["HOME"] == DAGSTER_HOME
    volumes = service["volumes"]
    tmpfs = [v for v in volumes if isinstance(v, dict) and v["type"] == "tmpfs"]
    assert [v["target"] for v in tmpfs] == [DAGSTER_HOME]
    assert tmpfs[0]["tmpfs"]["mode"] == 0o1777
    assert f"./dagster.yaml:{DAGSTER_HOME}/dagster.yaml:ro" in volumes


@pytest.mark.parametrize("name", DAGSTER_SERVICES)
def test_dagster_service_gets_the_password_as_pgpassword(name: str) -> None:
    assert _services()[name]["environment"]["PGPASSWORD"] == "${POSTGRES_PASSWORD}"


def test_postgis_gets_only_the_postgres_password() -> None:
    assert _services()["postgis"]["environment"] == {
        "POSTGRES_PASSWORD": "${POSTGRES_PASSWORD}"
    }


def test_code_service_mounts_data_and_logs_and_gets_the_secrets() -> None:
    code = _services()["code"]
    assert "command" not in code
    assert f"{DATA_ROOT}:{DATA_ROOT}" in code["volumes"]
    assert "${HOME}/logs/fire-exposure:/logs" in code["volumes"]
    environment = code["environment"]
    assert environment["FIRE_EXPOSURE_LOG_ROOT"] == "/logs"
    assert environment["FIRE_EXPOSURE_DATA_ROOT"] == DATA_ROOT
    assert (
        environment["FIRE_EXPOSURE_DSN"]
        == "postgresql://postgres@postgis:5432/exposure"
    )
    for variable in ("FIRMS_MAP_KEY", "DISCORD_WEBHOOK_URL"):
        assert environment[variable] == "${" + variable + "}"


def test_code_service_gets_the_site_key_as_site_prefixed_secrets() -> None:
    environment = _services()["code"]["environment"]
    for variable in SITE_SECRETS:
        assert environment[variable] == "${" + variable + "}"


def test_code_service_gets_the_site_bucket_literals() -> None:
    environment = _services()["code"]["environment"]
    for variable, value in SITE_LITERALS.items():
        assert environment[variable] == value


@pytest.mark.parametrize("name", ["postgis", "dagster-webserver", "dagster-daemon"])
def test_only_the_code_service_sees_the_site_key_and_bucket(name: str) -> None:
    environment = _services()[name]["environment"]
    for variable in environment:
        assert "SITE_AWS" not in variable
        assert "FIRE_EXPOSURE_SITE" not in variable


def test_code_service_gets_the_backup_key_as_backup_prefixed_secrets() -> None:
    environment = _services()["code"]["environment"]
    for variable in BACKUP_SECRETS:
        assert environment[variable] == "${" + variable + "}"


def test_code_service_gets_the_backup_bucket_literals() -> None:
    environment = _services()["code"]["environment"]
    for variable, value in BACKUP_LITERALS.items():
        assert environment[variable] == value


@pytest.mark.parametrize("name", ["postgis", "dagster-webserver", "dagster-daemon"])
def test_only_the_code_service_sees_the_backup_key_and_bucket(name: str) -> None:
    environment = _services()[name]["environment"]
    for variable in environment:
        assert "BACKUP_AWS" not in variable
        assert "FIRE_EXPOSURE_BACKUP" not in variable


def test_backup_aws_names_in_compose_and_env_tpl_are_exactly_the_two_secrets() -> None:
    pattern = re.compile(r"BACKUP_AWS[A-Z0-9_]*")
    for path in (COMPOSE, ENV_TPL):
        found = set(pattern.findall(path.read_text(encoding="utf-8")))
        assert found == set(BACKUP_SECRETS), path.name


@pytest.mark.parametrize(
    "name",
    [
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
    ],
)
def test_no_default_chain_aws_name_in_compose_or_env_tpl(
    name: str,
) -> None:
    pattern = re.compile(r"(?<![A-Z0-9_])" + name)
    for path in (COMPOSE, ENV_TPL):
        assert not pattern.search(path.read_text(encoding="utf-8")), path.name


@pytest.mark.parametrize("name", ["dagster-webserver", "dagster-daemon"])
def test_webserver_and_daemon_load_the_workspace_file(name: str) -> None:
    service = _services()[name]
    assert "/opt/dagster/workspace.yaml" in service["command"]
    assert "./workspace.yaml:/opt/dagster/workspace.yaml:ro" in service["volumes"]
    assert f"{DATA_ROOT}/dagster:{DATA_ROOT}/dagster" in service["volumes"]
    assert service["depends_on"]["code"]["condition"] == "service_healthy"


# ------------------------------------------------------- dagster instance


def test_dagster_yaml_never_uses_the_docker_run_launcher() -> None:
    assert "DockerRunLauncher" not in DAGSTER_YAML.read_text(encoding="utf-8")
    assert _load_yaml(DAGSTER_YAML)["run_launcher"]["class"] == "DefaultRunLauncher"


def test_dagster_yaml_queues_two_runs_and_one_per_partition() -> None:
    coordinator = _load_yaml(DAGSTER_YAML)["run_coordinator"]
    assert coordinator["class"] == "QueuedRunCoordinator"
    assert coordinator["config"]["max_concurrent_runs"] == 2
    assert coordinator["config"]["tag_concurrency_limits"] == [
        {
            "key": "dagster/partition",
            "limit": 1,
            "value": {"applyLimitPerUniqueValue": True},
        }
    ]


def test_dagster_yaml_storage_reads_the_password_from_pgpassword() -> None:
    database = _load_yaml(DAGSTER_YAML)["storage"]["postgres"]["postgres_db"]
    assert database["hostname"] == "postgis"
    assert database["db_name"] == "dagster"
    assert database["password"] == {"env": "PGPASSWORD"}


def test_dagster_accepts_the_instance_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dagster._core.instance.ref import InstanceRef

    monkeypatch.setenv("PGPASSWORD", "not-a-real-password")
    shutil.copy(DAGSTER_YAML, tmp_path / "dagster.yaml")
    ref = InstanceRef.from_dir(str(tmp_path))
    assert type(ref.run_launcher).__name__ == "DefaultRunLauncher"
    coordinator = ref.run_coordinator
    assert type(coordinator).__name__ == "QueuedRunCoordinator"
    queue = coordinator.get_run_queue_config()
    assert queue.max_concurrent_runs == 2
    assert ref.storage_data.module_name == "dagster_postgres"
    assert ref.settings["telemetry"] == {"enabled": False}


def test_dagster_accepts_the_workspace_config(tmp_path: Path) -> None:
    from dagster._core.workspace.config_schema import ensure_workspace_config

    loaded = _load_yaml(WORKSPACE_YAML)
    ensure_workspace_config(loaded, str(tmp_path))
    assert loaded["load_from"] == [
        {
            "grpc_server": {
                "host": "code",
                "port": 4000,
                "location_name": "fire_exposure",
            }
        }
    ]


# ---------------------------------------------------------------- .env.tpl


def _env_tpl_entries() -> dict[str, str]:
    entries = {}
    for line in ENV_TPL.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, separator, value = line.partition("=")
        assert separator == "=", line
        entries[key] = value
    return entries


def test_env_tpl_values_are_all_op_references() -> None:
    entries = _env_tpl_entries()
    assert entries
    for key, value in entries.items():
        assert value.startswith("op://"), key


def test_env_tpl_names_each_secret_in_the_fire_exposure_item() -> None:
    assert _env_tpl_entries() == {
        key: f"op://luminosity/fire-exposure/{key}"
        for key in (
            "FIRMS_MAP_KEY",
            "POSTGRES_PASSWORD",
            "DISCORD_WEBHOOK_URL",
            "FIRE_EXPOSURE_BIND_ADDR",
            "SITE_AWS_ACCESS_KEY_ID",
            "SITE_AWS_SECRET_ACCESS_KEY",
            "BACKUP_AWS_ACCESS_KEY_ID",
            "BACKUP_AWS_SECRET_ACCESS_KEY",
        )
    }


def test_env_tpl_does_not_name_the_retired_heartbeat_variable() -> None:
    assert RETIRED_HEARTBEAT_VARIABLE not in ENV_TPL.read_text(encoding="utf-8")


def test_compose_does_not_name_the_retired_heartbeat_variable() -> None:
    assert RETIRED_HEARTBEAT_VARIABLE not in COMPOSE.read_text(encoding="utf-8")


def test_env_tpl_has_exactly_eight_op_references() -> None:
    assert ENV_TPL.read_text(encoding="utf-8").count("op://") == 8


# ------------------------------------------------- docker compose config


@functools.cache
def _compose_runner() -> tuple[str, ...] | None:
    """Return the argv prefix that reaches a docker compose, or None.

    CI has `docker compose` on PATH. A Mac with Colima but no compose plugin
    reaches the compose in the Colima VM, which mounts the home directory at
    the same path and keeps the working directory.
    """
    candidates: list[tuple[str, ...]] = []
    if shutil.which("docker"):
        candidates.append(("docker", "compose"))
    if shutil.which("colima"):
        candidates.append(("colima", "ssh", "--", "docker", "compose"))
    for candidate in candidates:
        probe = subprocess.run(
            [*candidate, "version"], capture_output=True, text=True, check=False
        )
        if probe.returncode == 0:
            return candidate
    return None


@contextmanager
def _dummy_env_file(runner: Sequence[str], values: dict[str, str]) -> Iterator[Path]:
    # The Colima VM sees only the home directory, so the dummy file lives
    # there for that runner and is removed afterwards.
    parent = Path.home() if runner[0] == "colima" else None
    with tempfile.TemporaryDirectory(dir=parent, prefix=".fire-exposure-") as tmp:
        env_file = Path(tmp) / "dummy.env"
        env_file.write_text(
            "".join(f"{key}={value}\n" for key, value in values.items()),
            encoding="utf-8",
        )
        yield env_file


def _compose_config(values: dict[str, str]) -> subprocess.CompletedProcess[str]:
    runner = _compose_runner()
    if runner is None:
        pytest.skip("no docker compose on PATH and no working colima ssh")
    # Shell variables override --env-file, so none of ours leak in.
    clean_env = {
        key: value
        for key, value in os.environ.items()
        if key not in DUMMY_ENV and not key.startswith("FIRE_EXPOSURE_")
    }
    with _dummy_env_file(runner, values) as env_file:
        return subprocess.run(
            [*runner, "-f", str(COMPOSE), "--env-file", str(env_file), "config", "-q"],
            cwd=ROOT,
            env=clean_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )


def test_compose_config_accepts_the_dummy_env_file() -> None:
    result = _compose_config(DUMMY_ENV)
    assert result.returncode == 0, result.stderr


def test_compose_config_refuses_an_empty_bind_address() -> None:
    result = _compose_config({**DUMMY_ENV, "FIRE_EXPOSURE_BIND_ADDR": ""})
    assert result.returncode != 0
    assert "FIRE_EXPOSURE_BIND_ADDR" in result.stderr


@pytest.mark.parametrize("value", [None, ""], ids=["unset", "empty"])
def test_compose_config_refuses_a_missing_pg_data_path(value: str | None) -> None:
    values = {key: v for key, v in DUMMY_ENV.items() if key != PG_DATA}
    if value is not None:
        values[PG_DATA] = value
    result = _compose_config(values)
    assert result.returncode != 0
    assert PG_DATA in result.stderr
    assert HOST_ENV in result.stderr


# ------------------------------------------------------ compose call sites


def _deploy_texts() -> dict[str, str]:
    return {
        str(path.relative_to(ROOT)): path.read_text(encoding="utf-8")
        for path in sorted(DEPLOY.rglob("*"))
        if path.is_file()
    }


def test_every_docker_compose_call_in_deploy_names_the_project() -> None:
    calls = 0
    for name, text in _deploy_texts().items():
        assert "docker-compose" not in text, name
        for match in re.finditer(r"docker compose", text):
            calls += 1
            following = text[match.end() : match.end() + len(" -p fire-exposure ")]
            assert following == " -p fire-exposure ", f"{name}: {following!r}"
    assert calls >= 2


def test_no_file_in_deploy_removes_orphans() -> None:
    for name, text in _deploy_texts().items():
        assert "--remove-orphans" not in text, name


# ------------------------------------------------------------ systemd units


def _unit(path: Path) -> dict[str, dict[str, list[str]]]:
    """Parse a unit file into section -> key -> values, joining continuations."""
    sections: dict[str, dict[str, list[str]]] = {}
    current: dict[str, list[str]] | None = None
    logical = ""
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not logical and (not raw.strip() or raw.lstrip().startswith(("#", ";"))):
            continue
        if raw.endswith("\\"):
            logical += raw[:-1]
            continue
        line, logical = logical + raw, ""
        if line.startswith("["):
            current = sections.setdefault(line.strip("[]"), {})
            continue
        assert current is not None, line
        key, _, value = line.partition("=")
        current.setdefault(key.strip(), []).append(value.strip())
    return sections


def _seconds(value: str) -> int:
    match = re.fullmatch(r"(\d+)s", value)
    assert match is not None, value
    return int(match.group(1))


def test_postgis_stop_grace_period_is_below_the_unit_stop_timeout() -> None:
    grace = _seconds(_services()["postgis"]["stop_grace_period"])
    timeout = int(_unit(SERVICE_UNIT)["Service"]["TimeoutStopSec"][0])
    assert grace > 10
    assert grace <= timeout - 30


def test_service_unit_restarts_on_failure_after_thirty_seconds() -> None:
    service = _unit(SERVICE_UNIT)["Service"]
    assert service["Restart"] == ["on-failure"]
    assert service["RestartSec"] == ["30"]


def test_service_unit_treats_a_sigterm_stop_as_success() -> None:
    service = _unit(SERVICE_UNIT)["Service"]
    assert service["SuccessExitStatus"] == ["130 143"]


def test_service_unit_loads_the_op_token_as_a_credential() -> None:
    service = _unit(SERVICE_UNIT)["Service"]
    assert service["LoadCredential"] == [
        "op-service-account-token:%h/.config/credstore/op-service-account-token"
    ]


def test_service_unit_loads_the_host_env_file_and_fails_without_it() -> None:
    # No leading "-": systemd fails the start when the file is missing.
    service = _unit(SERVICE_UNIT)["Service"]
    assert service["EnvironmentFile"] == ["%h/" + HOST_ENV]


def test_service_unit_alerts_through_the_template_on_failure() -> None:
    assert _unit(SERVICE_UNIT)["Unit"]["OnFailure"] == [
        "fire-exposure-alert@%n.service"
    ]


def test_service_unit_runs_compose_up_under_op_from_the_current_release() -> None:
    service = _unit(SERVICE_UNIT)["Service"]
    assert service["WorkingDirectory"] == ["%h/projects/fire-exposure/current"]
    [exec_start] = service["ExecStart"]
    assert (
        "op run --env-file .env.tpl -- "
        "docker compose -p fire-exposure -f deploy/compose.yaml up"
    ) in exec_start
    for variable in ("FIRE_EXPOSURE_RELEASE", "FIRE_EXPOSURE_UID", "FIRE_EXPOSURE_GID"):
        assert f"{variable}=" in exec_start
    assert "$$CREDENTIALS_DIRECTORY/op-service-account-token" in exec_start
    assert "%h/.local/bin" in service["Environment"][0]


def test_offsite_unit_alerts_on_failure_and_runs_oneshot() -> None:
    unit = _unit(OFFSITE_UNIT)
    assert unit["Unit"]["OnFailure"] == ["fire-exposure-alert@%n.service"]
    assert unit["Service"]["Type"] == ["oneshot"]


def test_offsite_unit_shares_the_stack_unit_directory_env_and_credential() -> None:
    stack = _unit(SERVICE_UNIT)["Service"]
    offsite = _unit(OFFSITE_UNIT)["Service"]
    for key in ("WorkingDirectory", "EnvironmentFile", "LoadCredential"):
        assert offsite[key] == stack[key], key
    assert offsite["TimeoutStartSec"] == ["1h"]


def test_offsite_unit_runs_the_sync_in_the_code_container_under_op() -> None:
    [exec_start] = _unit(OFFSITE_UNIT)["Service"]["ExecStart"]
    assert (
        "op run --env-file .env.tpl -- "
        "docker compose -p fire-exposure -f deploy/compose.yaml "
        "exec -T code fire-exposure offsite-sync"
    ) in exec_start
    for variable in ("FIRE_EXPOSURE_RELEASE", "FIRE_EXPOSURE_UID", "FIRE_EXPOSURE_GID"):
        assert f"{variable}=" in exec_start
    assert "$$CREDENTIALS_DIRECTORY/op-service-account-token" in exec_start


def test_offsite_timer_runs_weekly_on_sunday_and_is_persistent() -> None:
    timer = _unit(OFFSITE_TIMER)
    assert timer["Timer"]["OnCalendar"] == ["Sun *-*-* 05:11:00 UTC"]
    assert timer["Timer"]["Persistent"] == ["true"]
    assert timer["Install"]["WantedBy"] == ["timers.target"]


def test_alert_unit_posts_to_discord_without_alerting_on_itself() -> None:
    unit = _unit(ALERT_UNIT)
    assert "OnFailure" not in unit["Unit"]
    service = unit["Service"]
    assert service["Type"] == ["oneshot"]
    assert service["LoadCredential"] == _unit(SERVICE_UNIT)["Service"]["LoadCredential"]
    [exec_start] = service["ExecStart"]
    assert "printenv DISCORD_WEBHOOK_URL" in exec_start
    assert "curl" in exec_start
    assert "%i" in exec_start


# ----------------------------------------------------------------- ship.sh


def _stub_bin(tmp_path: Path) -> tuple[Path, Path]:
    """Stub every tool ship.sh could call; each stub records the call and fails."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.log"
    for tool in ("ssh", "git", "docker", "op", "systemctl", "scp", "rsync"):
        stub = bin_dir / tool
        stub.write_text(f'#!/bin/sh\necho {tool} "$@" >> "{calls}"\nexit 1\n')
        stub.chmod(0o755)
    return bin_dir, calls


def _fake_remote_bin(tmp_path: Path) -> tuple[Path, Path]:
    """Stubs for a run without --dry-run, where tmp_path plays luminosity.

    git passes the cat-file and main checks. ssh records each call and runs
    the host env check (a remote command naming host.env and not docker)
    locally with /bin/sh in this test's HOME; every other remote command and
    every other tool records the call and fails.
    """
    bin_dir, calls = _stub_bin(tmp_path)
    (bin_dir / "git").write_text(
        f'#!/bin/sh\necho git "$@" >> "{calls}"\n'
        'case "$1" in cat-file | merge-base) exit 0 ;; esac\nexit 1\n'
    )
    (bin_dir / "ssh").write_text(
        f'#!/bin/sh\necho ssh "$@" >> "{calls}"\n'
        'case "$2" in *docker*) exit 1 ;; *host.env*) exec /bin/sh -c "$2" ;; esac\n'
        "exit 1\n"
    )
    return bin_dir, calls


def _ship(
    tmp_path: Path,
    *args: str,
    stubs: Callable[[Path], tuple[Path, Path]] = _stub_bin,
    extra_env: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    bin_dir, calls = stubs(tmp_path)
    result = subprocess.run(
        [str(SHIP), *args],
        cwd=tmp_path,
        env={
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "HOME": str(tmp_path),
            **(extra_env or {}),
        },
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    return result, calls


def test_ship_script_is_executable() -> None:
    assert SHIP.stat().st_mode & stat.S_IXUSR


def test_ship_dry_run_prints_commands_and_runs_none(tmp_path: Path) -> None:
    result, calls = _ship(tmp_path, "--dry-run", SHA)
    assert result.returncode == 0, result.stderr
    assert not calls.exists()
    assert result.stdout.strip()


def test_ship_dry_run_migrates_before_switching_and_restarting(tmp_path: Path) -> None:
    result, _ = _ship(tmp_path, "--dry-run", SHA)
    lines = result.stdout.splitlines()

    def first(fragment: str) -> int:
        return next(i for i, line in enumerate(lines) if fragment in line)

    migrate = first("run --rm")
    assert "code fire-exposure migrate" in lines[migrate]
    build = first("docker build")
    switch = first("mv -T current.new current")
    restart = first("systemctl --user restart fire-exposure")
    assert first("git archive") < build < migrate < switch < restart


def test_ship_dry_run_migrate_does_not_start_dependencies(tmp_path: Path) -> None:
    result, _ = _ship(tmp_path, "--dry-run", SHA)
    line = next(line for line in result.stdout.splitlines() if "run --rm" in line)
    assert "--no-deps" in line
    assert line.index("--no-deps") < line.index(" code fire-exposure migrate")


def test_ship_dry_run_checkpoints_postgis_before_the_restart(tmp_path: Path) -> None:
    result, _ = _ship(tmp_path, "--dry-run", SHA)
    lines = result.stdout.splitlines()

    def first(fragment: str) -> int:
        return next(i for i, line in enumerate(lines) if fragment in line)

    checkpoint = next(
        i
        for i, line in enumerate(lines)
        if "exec -T postgis psql" in line and "CHECKPOINT" in line
    )
    assert first("daemon-reload") < checkpoint
    assert checkpoint < first("systemctl --user restart fire-exposure")


def test_ship_dry_run_builds_the_sha_tag_with_both_build_args(tmp_path: Path) -> None:
    result, _ = _ship(tmp_path, "--dry-run", SHA)
    out = result.stdout
    assert f"projects/fire-exposure/releases/{SHA}" in out
    assert f"-t fire-exposure:{SHA}" in out
    assert f"--build-arg FIRE_EXPOSURE_GIT_SHA={SHA}" in out
    assert "--build-arg FIRE_EXPOSURE_UV_LOCK_SHA256=" in out
    assert "sha256sum uv.lock" in out


def test_ship_dry_run_reaches_luminosity_by_alias_only(tmp_path: Path) -> None:
    result, _ = _ship(tmp_path, "--dry-run", SHA)
    ssh_calls = re.findall(r"\bssh (\S+)", result.stdout)
    assert ssh_calls
    assert set(ssh_calls) == {"luminosity"}
    assert "--remove-orphans" not in result.stdout


def test_ship_dry_run_compose_calls_name_the_project_and_host_user(
    tmp_path: Path,
) -> None:
    result, _ = _ship(tmp_path, "--dry-run", SHA)
    compose_lines = [
        line for line in result.stdout.splitlines() if "docker compose" in line
    ]
    assert compose_lines
    for line in compose_lines:
        assert "docker compose -p fire-exposure " in line
        assert f"FIRE_EXPOSURE_RELEASE={SHA}" in line
        assert "FIRE_EXPOSURE_UID=" in line
        assert "FIRE_EXPOSURE_GID=" in line


def test_ship_dry_run_checks_pg_data_before_anything_else(tmp_path: Path) -> None:
    result, _ = _ship(tmp_path, "--dry-run", SHA)
    lines = result.stdout.splitlines()
    check = lines[0]
    assert check.startswith("ssh luminosity ")
    assert LOAD_HOST_ENV in check
    assert 'test -d "$FIRE_EXPOSURE_PG_DATA"' in check
    assert "docker" not in check
    assert not any('test -d "$FIRE_EXPOSURE_PG_DATA"' in line for line in lines[1:])


def test_ship_dry_run_every_compose_call_loads_the_host_env_file(
    tmp_path: Path,
) -> None:
    result, _ = _ship(tmp_path, "--dry-run", SHA)
    compose_lines = [
        line for line in result.stdout.splitlines() if "docker compose" in line
    ]
    assert len(compose_lines) == 2
    for line in compose_lines:
        assert f"unset {PG_DATA} && set -a && {LOAD_HOST_ENV} && set +a" in line
        assert line.index(LOAD_HOST_ENV) < line.index("op run")


def _write_host_env(home: Path, text: str) -> None:
    path = home / HOST_ENV
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")


def _calls(log: Path) -> list[str]:
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _assert_stopped_at_the_check(calls: list[str]) -> None:
    # Only the two local git checks and the one remote check ran: nothing
    # was archived, built, migrated, switched, checkpointed or restarted.
    assert [call.split()[0:2] for call in calls] == [
        ["git", "cat-file"],
        ["git", "merge-base"],
        ["ssh", "luminosity"],
    ]
    assert LOAD_HOST_ENV in calls[2]


def test_ship_fails_before_anything_when_the_host_env_file_is_missing(
    tmp_path: Path,
) -> None:
    result, log = _ship(tmp_path, SHA, stubs=_fake_remote_bin)
    assert result.returncode == 1
    assert f"{HOST_ENV} is missing" in result.stderr
    assert PG_DATA in result.stderr
    _assert_stopped_at_the_check(_calls(log))


@pytest.mark.parametrize(
    "text",
    ["# no value here\n", f"{PG_DATA}=\n"],
    ids=["unset", "empty"],
)
def test_ship_fails_before_anything_when_pg_data_is_not_set(
    tmp_path: Path, text: str
) -> None:
    _write_host_env(tmp_path, text)
    result, log = _ship(tmp_path, SHA, stubs=_fake_remote_bin)
    assert result.returncode == 1
    assert f"{PG_DATA} is not set in" in result.stderr
    _assert_stopped_at_the_check(_calls(log))


def test_ship_reads_pg_data_only_from_the_host_env_file(tmp_path: Path) -> None:
    # A value in the caller's environment must not stand in for the file.
    (tmp_path / "pg").mkdir()
    _write_host_env(tmp_path, "# no value here\n")
    result, log = _ship(
        tmp_path,
        SHA,
        stubs=_fake_remote_bin,
        extra_env={PG_DATA: str(tmp_path / "pg")},
    )
    assert result.returncode == 1
    assert f"{PG_DATA} is not set in" in result.stderr
    _assert_stopped_at_the_check(_calls(log))


@pytest.mark.parametrize("kind", ["absent", "file"])
def test_ship_fails_before_anything_when_pg_data_is_not_a_directory(
    tmp_path: Path, kind: str
) -> None:
    target = tmp_path / "pg"
    if kind == "file":
        target.write_text("", encoding="utf-8")
    _write_host_env(tmp_path, f"{PG_DATA}={target}\n")
    result, log = _ship(tmp_path, SHA, stubs=_fake_remote_bin)
    assert result.returncode == 1
    assert f"{PG_DATA}={target} is not an existing directory" in result.stderr
    _assert_stopped_at_the_check(_calls(log))


def test_ship_goes_past_the_check_when_pg_data_is_a_directory(
    tmp_path: Path,
) -> None:
    (tmp_path / "pg").mkdir()
    _write_host_env(tmp_path, f"{PG_DATA}={tmp_path / 'pg'}\n")
    result, log = _ship(tmp_path, SHA, stubs=_fake_remote_bin)
    calls = _calls(log)
    # The check passed, so the next step ran; the stub ssh fails that step.
    assert result.returncode == 1
    assert "ship.sh:" not in result.stderr
    assert len(calls) == 4
    assert LOAD_HOST_ENV in calls[2]
    assert calls[3].startswith("ssh luminosity test -d /mnt/data/fire-exposure ")


@pytest.mark.parametrize(
    "args",
    [
        ["--dry-run"],
        ["--dry-run", "0123abc"],
        ["--dry-run", SHA.upper()],
        ["--dry-run", SHA, SHA],
        ["--dry-run", "--force", SHA],
    ],
    ids=["missing", "short", "uppercase", "two-shas", "unknown-option"],
)
def test_ship_rejects_bad_arguments_with_exit_two(
    tmp_path: Path, args: list[str]
) -> None:
    result, calls = _ship(tmp_path, *args)
    assert result.returncode == 2
    assert not calls.exists()


# ------------------------------------------------------------- walkthrough


def test_walkthrough_has_required_headings_in_order() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 24a Deploy config\n")
    assert "\u2014" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]


def test_walkthrough_52_has_required_headings_in_order() -> None:
    text = WALKTHROUGH_52.read_text(encoding="utf-8")
    assert text.startswith("# 52 PostGIS clean restart\n")
    assert "\u2014" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]


# ------------------------------------------------------ tailnet bind docs


def test_design_doc_says_the_webserver_binds_the_tailnet_address() -> None:
    text = DESIGN.read_text(encoding="utf-8")
    assert "luminosity's LAN address" not in text
    assert "LAN bind address" not in text
    for needle in (
        "FIRE_EXPOSURE_BIND_ADDR",
        "tailnet",
        "st-20e4",
        "2026-11-22",
        "2026-12-04",
        "Restart=on-failure",
        "30 s",
        "luminosity.local",
        "tailscaled",
    ):
        assert needle in text, needle


def test_walkthrough_24a_says_the_webserver_binds_the_tailnet_address() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert "luminosity's LAN address" not in text
    assert "LAN address is not up" not in text
    for needle in ("tailnet", "tailscaled", "Restart=on-failure", "luminosity.local"):
        assert needle in text, needle
    assert any(needle in text for needle in ("30 seconds", "30 s"))


def test_docs_name_no_ip_address() -> None:
    for path in (DESIGN, WALKTHROUGH, WALKTHROUGH_55, WALKTHROUGH_56, WALKTHROUGH_58):
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        found = set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text))
        assert found <= {"127.0.0.1"}, (path.name, found)


def test_walkthrough_56_has_required_headings_in_order() -> None:
    text = WALKTHROUGH_56.read_text(encoding="utf-8")
    assert text.startswith("# 56 Webserver binds the tailnet address\n")
    assert "\u2014" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]


def test_walkthrough_58_has_required_headings_in_order() -> None:
    text = WALKTHROUGH_58.read_text(encoding="utf-8")
    assert text.startswith("# 58 PostGIS data path from host config\n")
    assert "\u2014" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]


def test_walkthrough_58_says_how_to_run_compose_by_hand_and_who_ships() -> None:
    text = WALKTHROUGH_58.read_text(encoding="utf-8")
    for needle in (
        "~/.config/fire-exposure/host.env",
        "FIRE_EXPOSURE_PG_DATA",
        "set -a",
        "op run --env-file .env.tpl -- docker compose -p fire-exposure"
        " -f deploy/compose.yaml",
        "st-2bfd",
    ):
        assert needle in text, needle


def test_walkthrough_55_has_required_headings_in_order() -> None:
    text = WALKTHROUGH_55.read_text(encoding="utf-8")
    assert text.startswith("# 55 PostGIS data on the SSD\n")
    assert "\u2014" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]


def test_walkthrough_55_names_the_host_value_and_the_rollback() -> None:
    text = WALKTHROUGH_55.read_text(encoding="utf-8")
    for needle in (
        "~/.config/fire-exposure/host.env",
        "FIRE_EXPOSURE_PG_DATA=/srv/fire-exposure/pg",
        "FIRE_EXPOSURE_PG_DATA=/mnt/data/fire-exposure/pg",
        "findmnt",
        "pg_test_fsync",
        "st-7b54",
        "docs/ops-log.md",
    ):
        assert needle in text, needle


def test_walkthrough_55_ssh_lines_quote_the_remote_tilde() -> None:
    text = WALKTHROUGH_55.read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("ssh luminosity "):
            remote = line[len("ssh luminosity ") :]
            assert remote[0] in "'\"", line


def _ops_log_section(heading: str) -> str:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert heading + "\n" in text, heading
    rest = text.split(heading + "\n", 1)[1]
    return re.split(r"^## ", rest, maxsplit=1, flags=re.MULTILINE)[0]


def test_ops_log_records_the_pg_data_move_and_its_rollback() -> None:
    section = _ops_log_section(PG_MOVE_HEADING)
    for needle in (
        "/srv/fire-exposure/pg",
        "/mnt/data/fire-exposure/pg",
        "database system is shut down",
        "findmnt",
        "pg_test_fsync",
        "CHECKPOINT",
        "Rollback",
    ):
        assert needle in section, needle
    assert "\u2014" not in section
    found = set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", section))
    assert found <= {"127.0.0.1"}, found


def test_design_doc_says_the_pg_data_path_is_host_config() -> None:
    text = DESIGN.read_text(encoding="utf-8")
    assert "Volume at `/mnt/data/fire-exposure/pg`" not in text
    assert "FIRE_EXPOSURE_PG_DATA" in text
    assert "~/.config/fire-exposure/host.env" in text
