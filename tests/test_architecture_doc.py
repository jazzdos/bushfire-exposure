"""Drift tests for docs/architecture.md; none of them needs the database.

Eight inventories are derived from the code (CLI commands, migrations, tables
and views, Dagster definitions, systemd units, compose services, environment
variables and Terraform resources). Each item must be named in the section of
the doc it belongs in, and a failure names the item and the section. A reverse
check fails when a backticked unit file, migration stem or CLI command in the
doc no longer exists, and a state check ties each Dagster schedule and sensor
to a dated reading in docs/ops-log.md.
"""

import ast
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest
import typer.core
import typer.main

# PyYAML is importable as a transitive dependency of the pre-commit dev
# dependency; it is not declared directly.
import yaml

from fire_exposure.cli import build_app
from fire_exposure.orchestration.definitions import defs

ROOT: Final = Path(__file__).resolve().parents[1]
DOC: Final = ROOT / "docs" / "architecture.md"
DESIGN_DOC: Final = ROOT / "docs" / "plans" / "2026-12-09-technical-docs-design.md"
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
SRC: Final = ROOT / "src"
MIGRATIONS: Final = SRC / "fire_exposure" / "sql" / "migrations"
SYSTEMD: Final = ROOT / "deploy" / "systemd"
COMPOSE: Final = ROOT / "deploy" / "compose.yaml"
ENV_TPL: Final = ROOT / ".env.tpl"
INFRA: Final = ROOT / "infra"

HEADINGS: Final = (
    "Overview",
    "Hosts",
    "Services",
    "Dagster",
    "Host timers",
    "Database",
    "CLI and config",
    "Paths",
    "Backups",
    "Alerts and publishing",
    "Infra",
    "Rules",
    "Runbooks",
)
EM_DASH: Final = "\N{EM DASH}"


@dataclass(frozen=True, slots=True)
class Item:
    """One thing the code defines and the doc must name in one section.

    With a `value`, the doc must also hold the name and the value on one line,
    so a value is not satisfied by an unrelated mention elsewhere.
    """

    kind: str
    name: str
    section: str
    value: str | None = None


def token(text: str) -> re.Pattern[str]:
    """Match `text` as a whole token, so `ref.building` is not `ref.building_v1`."""
    return re.compile(rf"(?<![\w.-]){re.escape(text)}(?!\w)")


def sections(text: str) -> dict[str, str]:
    """Split a doc into its H2 sections, keyed by heading text."""
    found: dict[str, str] = {}
    heading: str | None = None
    lines: list[str] = []
    for line in text.splitlines():
        match = re.fullmatch(r"## (.+?)\s*", line)
        if match:
            if heading is not None:
                found[heading] = "\n".join(lines)
            heading, lines = match.group(1), []
        elif heading is not None:
            lines.append(line)
    if heading is not None:
        found[heading] = "\n".join(lines)
    return found


def check_items(doc: str, items: list[Item]) -> list[str]:
    """One failure message per item that the doc does not name correctly."""
    by_section = sections(doc)
    failures: list[str] = []
    for item in items:
        body = by_section.get(item.section, "")
        name_pattern = token(item.name)
        if not name_pattern.search(body):
            failures.append(
                f"missing {item.kind} {item.name} "
                f'(add it to the "{item.section}" section of docs/architecture.md)'
            )
        elif item.value is not None:
            value_pattern = token(item.value)
            if not any(
                name_pattern.search(line) and value_pattern.search(line)
                for line in body.splitlines()
            ):
                failures.append(
                    f'{item.kind} {item.name} is not on one line with "{item.value}" '
                    f'(fix the "{item.section}" section of docs/architecture.md)'
                )
    return failures


# Inventories derived from the code.


def _leaf_paths(command: object, prefix: str) -> list[str]:
    if not isinstance(command, typer.core.TyperGroup):
        return [prefix.strip()]
    found: list[str] = []
    for name, sub in sorted(command.commands.items()):
        found.extend(_leaf_paths(sub, f"{prefix}{name} "))
    return found


def _root_group() -> typer.core.TyperGroup:
    root = typer.main.get_command(build_app())
    assert isinstance(root, typer.core.TyperGroup)
    return root


def command_paths() -> list[str]:
    """Every leaf command path of the registered app, such as `ref fetch-abs`."""
    return _leaf_paths(_root_group(), "")


def group_names() -> set[str]:
    """Names of the top-level command groups, such as `ref`."""
    return {
        name
        for name, sub in _root_group().commands.items()
        if isinstance(sub, typer.core.TyperGroup)
    }


def cli_inventory() -> list[Item]:
    return [Item("CLI command", path, "CLI and config") for path in command_paths()]


def migration_inventory() -> list[Item]:
    return [
        Item("migration", path.stem, "Database")
        for path in sorted(MIGRATIONS.glob("*.sql"))
    ]


def _strip_sql_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)
    return re.sub(r"--[^\n]*", "", sql)


CREATE_RELATION: Final = re.compile(
    r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:TABLE|VIEW)\s+(?:IF\s+NOT\s+EXISTS\s+)?"
    r"([a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*)",
    re.IGNORECASE,
)
PARTITION_CHILD: Final = re.compile(r"ref\.building_v\d+")


def relation_names() -> list[str]:
    names: set[str] = set()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        for match in CREATE_RELATION.finditer(_strip_sql_comments(path.read_text())):
            name = match.group(1).lower()
            if not PARTITION_CHILD.fullmatch(name):
                names.add(name)
    return sorted(names)


def table_inventory() -> list[Item]:
    return [Item("table or view", name, "Database") for name in relation_names()]


def dagster_inventory() -> list[Item]:
    repository = defs.get_repository_def()
    items: list[Item] = []
    for key in sorted(repository.assets_defs_by_key, key=lambda k: k.to_user_string()):
        items.append(Item("Dagster asset", key.to_user_string(), "Dagster"))
    for name in sorted(repository.job_names):
        if not name.startswith("__"):
            items.append(Item("Dagster job", name, "Dagster"))
    for schedule in sorted(repository.schedule_defs, key=lambda s: s.name):
        cron = schedule.cron_schedule
        assert isinstance(cron, str)
        items.append(Item("Dagster schedule", schedule.name, "Dagster", cron))
    for sensor in sorted(repository.sensor_defs, key=lambda s: s.name):
        if not sensor.name.startswith("__"):
            items.append(Item("Dagster sensor", sensor.name, "Dagster"))
    return items


def systemd_inventory() -> list[Item]:
    items: list[Item] = []
    for path in sorted(SYSTEMD.iterdir()):
        if path.suffix == ".timer":
            match = re.search(r"^OnCalendar=(.+)$", path.read_text(), re.MULTILINE)
            assert match, f"{path.name} has no OnCalendar"
            items.append(
                Item("systemd unit", path.name, "Host timers", match.group(1).strip())
            )
        else:
            items.append(Item("systemd unit", path.name, "Host timers"))
    return items


def compose_inventory() -> list[Item]:
    services = yaml.safe_load(COMPOSE.read_text())["services"]
    return [
        Item("compose service", name, "Services", str(service["mem_limit"]))
        for name, service in services.items()
    ]


def _string_constant(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def python_env_names(tree: ast.AST) -> set[str]:
    """Environment variable names that one module reads or declares."""
    names: set[str] = set()
    candidates: list[ast.expr | None] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id.endswith("_ENV") for t in targets):
                candidates.append(node.value)
        elif isinstance(node, ast.Call):
            func = ast.unparse(node.func)
            if node.args and (
                func in {"os.getenv", "os.environ.get"}
                or func.rsplit(".", 1)[-1] == "EnvVar"
            ):
                candidates.append(node.args[0])
            candidates.extend(
                keyword.value for keyword in node.keywords if keyword.arg == "envvar"
            )
        elif (
            isinstance(node, ast.Subscript) and ast.unparse(node.value) == "os.environ"
        ):
            candidates.append(node.slice)
    for candidate in candidates:
        value = None if candidate is None else _string_constant(candidate)
        if value is not None:
            names.add(value)
    return names


def env_names() -> list[str]:
    names: set[str] = set()
    for path in sorted(SRC.rglob("*.py")):
        names |= python_env_names(ast.parse(path.read_text()))
    names |= set(re.findall(r"^([A-Z][A-Z0-9_]*)=op://", ENV_TPL.read_text(), re.M))
    names |= set(re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)", COMPOSE.read_text()))
    return sorted(names)


def env_inventory() -> list[Item]:
    return [Item("environment variable", n, "CLI and config") for n in env_names()]


def terraform_inventory() -> list[Item]:
    names: list[str] = []
    for path in sorted(INFRA.glob("*.tf")):
        names.extend(
            f"{kind}.{name}"
            for kind, name in re.findall(
                r'^resource\s+"([^"]+)"\s+"([^"]+)"', path.read_text(), re.M
            )
        )
    return [Item("Terraform resource", name, "Infra") for name in sorted(names)]


INVENTORIES: Final[dict[str, Callable[[], list[Item]]]] = {
    "cli": cli_inventory,
    "migrations": migration_inventory,
    "tables": table_inventory,
    "dagster": dagster_inventory,
    "systemd": systemd_inventory,
    "compose": compose_inventory,
    "env": env_inventory,
    "terraform": terraform_inventory,
}


# Reverse check: what the doc backticks must exist.

UNIT_NAME: Final = re.compile(r"[\w@.-]+\.(?:service|timer)")
MIGRATION_STEM: Final = re.compile(r"(\d{4}_[a-z0-9_]+)(?:\.sql)?")
CLI_USE: Final = re.compile(r"fire-exposure (\S.*)")


def check_reverse(doc: str) -> list[str]:
    units = {path.name for path in SYSTEMD.iterdir()}
    stems = {path.stem for path in MIGRATIONS.glob("*.sql")}
    leaves = set(command_paths())
    groups = group_names()
    top_level = {path.split()[0] for path in leaves}
    failures: list[str] = []
    for span in re.findall(r"`([^`\n]+)`", doc):
        if UNIT_NAME.fullmatch(span):
            if span not in units:
                failures.append(f"`{span}` is not a file in deploy/systemd")
            continue
        stem = MIGRATION_STEM.fullmatch(span)
        if stem:
            if stem.group(1) not in stems:
                failures.append(
                    f"`{span}` is not a migration in src/fire_exposure/sql/migrations"
                )
            continue
        use = CLI_USE.fullmatch(span)
        if use:
            words = use.group(1).split()
            if words[0] not in top_level:
                failures.append(f"`{span}` does not start with a registered command")
            elif words[0] in groups and (
                len(words) < 2 or f"{words[0]} {words[1]}" not in leaves
            ):
                failures.append(f"`{span}` is not a registered `{words[0]}` subcommand")
    return failures


# Dagster state lines.


def github_slug(heading: str) -> str:
    """The anchor GitHub gives a heading: lowercase, word characters, spaces and
    hyphens kept, spaces turned into hyphens."""
    kept = re.sub(r"[^\w\s-]", "", heading.lower())
    return kept.replace(" ", "-")


def ops_log_slugs() -> set[str]:
    return {
        github_slug(match.group(1))
        for match in re.finditer(r"^#{2,3} (.+?)\s*$", OPS_LOG.read_text(), re.M)
    }


def check_dagster_state(doc: str, slugs: set[str]) -> list[str]:
    """Each schedule and sensor needs a line with a state, a date and a log link."""
    repository = defs.get_repository_def()
    names = sorted(
        {s.name for s in repository.schedule_defs}
        | {s.name for s in repository.sensor_defs}
    )
    body = sections(doc).get("Dagster", "")
    failures: list[str] = []
    for name in names:
        if name.startswith("__"):
            continue
        pattern = token(name)
        problems: list[str] = []
        found = False
        for line in body.splitlines():
            if not pattern.search(line):
                continue
            has_state = re.search(r"\b(?:RUNNING|STOPPED)\b", line, re.IGNORECASE)
            has_date = re.search(r"\b\d{4}-\d{2}-\d{2}\b", line)
            link = re.search(r"docs/ops-log\.md#([a-z0-9-]+)", line)
            if has_state and has_date and link:
                if link.group(1) in slugs:
                    found = True
                    break
                problems.append(f"slug {link.group(1)} is not an ops-log heading")
        if not found:
            detail = f" ({'; '.join(problems)})" if problems else ""
            failures.append(
                f"no state line for Dagster {name}: it needs RUNNING or STOPPED, a "
                f"YYYY-MM-DD date and a docs/ops-log.md#<slug> link on one line in "
                f'the "Dagster" section of docs/architecture.md{detail}'
            )
    return failures


# Tests.


@pytest.fixture(scope="module")
def doc() -> str:
    assert DOC.is_file(), "docs/architecture.md does not exist"
    return DOC.read_text()


@pytest.mark.parametrize("inventory", list(INVENTORIES))
def test_inventory_is_not_empty(inventory: str) -> None:
    assert INVENTORIES[inventory]()


@pytest.mark.parametrize("inventory", list(INVENTORIES))
def test_doc_names_every_item_of_the_inventory(inventory: str, doc: str) -> None:
    assert check_items(doc, INVENTORIES[inventory]()) == []


# One known item per inventory. For a paired item the value token is removed.
MUTATIONS: Final = [
    pytest.param("cli", "ref fetch-abs", id="cli"),
    pytest.param("migrations", "0801_landing", id="migrations"),
    pytest.param("tables", "core.hotspot", id="tables"),
    pytest.param("dagster", "daily_refresh", id="dagster"),
    pytest.param("systemd", "fire-exposure-offsite.timer", id="systemd"),
    pytest.param("compose", "postgis", id="compose"),
    pytest.param("env", "FIRE_EXPOSURE_DSN", id="env"),
    pytest.param("terraform", "aws_s3_bucket.site", id="terraform"),
]


@pytest.mark.parametrize(("inventory", "name"), MUTATIONS)
def test_removing_an_item_from_the_doc_names_it_in_a_failure(
    inventory: str, name: str, doc: str
) -> None:
    items = INVENTORIES[inventory]()
    (item,) = [i for i in items if i.name == name]
    removed = item.value if item.value is not None else item.name
    mutated = token(removed).sub("", doc)
    assert mutated != doc
    failures = check_items(mutated, items)
    assert any(name in failure for failure in failures)
    assert any(item.section in failure for failure in failures)


def test_a_value_on_another_line_does_not_satisfy_a_paired_item(doc: str) -> None:
    items = [Item("systemd unit", "fire-exposure-offsite.timer", "Host timers", "zzz")]
    split = doc.replace(
        "fire-exposure-offsite.timer", "fire-exposure-offsite.timer\nzzz"
    )
    assert check_items(split, items) != []
    joined = doc.replace(
        "fire-exposure-offsite.timer", "fire-exposure-offsite.timer zzz"
    )
    assert check_items(joined, items) == []


def test_token_match_rejects_a_longer_name() -> None:
    assert not token("ref.building").search("see ref.building_current here")
    assert token("ref.building").search("see `ref.building`, and more")


def test_doc_has_the_h2_headings_in_order_and_a_mermaid_diagram(doc: str) -> None:
    headings = re.findall(r"^## (.+?)\s*$", doc, re.MULTILINE)
    assert headings == list(HEADINGS)
    assert "```mermaid" in sections(doc)["Overview"]


def test_every_backticked_unit_migration_and_command_exists(doc: str) -> None:
    assert check_reverse(doc) == []


def test_reverse_check_reports_a_fake_unit_stem_and_commands(doc: str) -> None:
    mutated = (
        doc
        + "\n`fire-exposure-fake.timer` `9999_fake_stem` `fire-exposure bogus`"
        + " `fire-exposure ref bogus`\n"
    )
    failures = check_reverse(mutated)
    for fake in ("fire-exposure-fake.timer", "9999_fake_stem"):
        assert any(fake in f for f in failures)
    assert any("`fire-exposure bogus`" in f for f in failures)
    assert any("`fire-exposure ref bogus`" in f for f in failures)
    assert len(failures) == 4


def test_reverse_check_ignores_names_that_only_look_like_commands() -> None:
    sample = "`fire-exposure-tf` `fire-exposure.service` `fire-exposure ref fetch-abs`"
    assert check_reverse(sample) == []


def test_github_slug_drops_punctuation_and_hyphenates_spaces() -> None:
    assert (
        github_slug("2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded")
        == "2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded"
    )
    assert github_slug("H4: S3 and `CloudFront`") == "h4-s3-and-cloudfront"


def test_every_schedule_and_sensor_has_a_dated_state_line(doc: str) -> None:
    assert check_dagster_state(doc, ops_log_slugs()) == []


def test_state_lines_fail_when_the_ops_log_heading_is_unknown(doc: str) -> None:
    failures = check_dagster_state(doc, set())
    assert any("daily_refresh" in f for f in failures)
    assert any("run_failure_alert" in f for f in failures)


def test_new_docs_hold_no_em_dash() -> None:
    for path in (DOC, DESIGN_DOC):
        assert EM_DASH not in path.read_text(), path.name


# AGENTS.md and the walkthrough of the story that added the architecture doc.

AGENTS: Final = ROOT / "AGENTS.md"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "66-architecture.md"
WALKTHROUGH_HEADINGS: Final = (
    "What changed",
    "Why",
    "How to check",
    "Likely questions",
)
STALE_AGENTS_TEXT: Final = (
    "M0 (in progress)",
    "not present until that merges",
    "Once S01 lands",
)


def test_agents_md_has_no_stale_status_and_links_the_architecture_doc() -> None:
    text = AGENTS.read_text()
    for stale in STALE_AGENTS_TEXT:
        assert stale not in text, stale
    assert "docs/architecture.md" in text


def test_architecture_walkthrough_has_the_four_headings_and_no_em_dash() -> None:
    assert WALKTHROUGH.is_file(), "docs/walkthroughs/66-architecture.md does not exist"
    text = WALKTHROUGH.read_text()
    assert tuple(re.findall(r"^## (.+?)\s*$", text, re.MULTILINE)) == (
        WALKTHROUGH_HEADINGS
    )
    assert EM_DASH not in text
