"""Structure tests for the runbooks in docs/runbooks/; none needs the database.

Each rule is a pure function that takes text and returns failure messages, so
the mutation tests can show that a rule fails on a bad sample. The real-file
tests then assert that each list is empty for the runbooks, the linking docs
and the walkthrough.
"""

import re
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Final

import pytest

from test_architecture_doc import command_paths, github_slug, group_names

ROOT: Final = Path(__file__).resolve().parents[1]
DOCS: Final = ROOT / "docs"
RUNBOOKS: Final = DOCS / "runbooks"
OPS_LOG: Final = DOCS / "ops-log.md"
ARCH: Final = DOCS / "architecture.md"
AGENTS: Final = ROOT / "AGENTS.md"
WALKTHROUGH: Final = DOCS / "walkthroughs" / "67-runbooks.md"

EXPECTED_FILES: Final = (
    "ship.md",
    "rollback.md",
    "restore-local.md",
    "restore-offsite.md",
    "failed-partition.md",
    "move-data-dir.md",
    "rotate-key.md",
    "alerts.md",
)
HEADINGS: Final = (
    "When to use",
    "Before you start",
    "Steps",
    "Check it worked",
    "Undo",
    "Last exercised",
)
WALKTHROUGH_HEADINGS: Final = (
    "What changed",
    "Why",
    "How to check",
    "Likely questions",
)
NOT_EXERCISED: Final = "not yet exercised"
EM_DASH: Final = "\N{EM DASH}"

LINK: Final = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
DATE: Final = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
SPAN: Final = re.compile(r"`([^`\n]+)`")
REPO_PATH: Final = re.compile(r"(?<![\w./<>$-])(?:deploy|scripts)/[\w./@-]+")
CITED_COMMAND: Final = re.compile(
    r"(?<![\w./-])(?<!-p )fire-exposure ([a-z][a-z-]*)(?: ([a-z][a-z-]*))?"
)
SSH_LUMINOSITY: Final = re.compile(r"ssh luminosity(?!\.)")
QUOTED_ARGUMENT: Final = re.compile(r"\s+['\"]")
IPV4: Final = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
TWELVE_DIGITS: Final = re.compile(r"\b\d{12}\b")
HOME_PATH: Final = re.compile(r"/(?:Users|home)/\w")
EMAIL: Final = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


# Text helpers.


def _is_fence(line: str) -> bool:
    return line.lstrip().startswith("```")


def split_fences(text: str) -> tuple[list[str], list[str]]:
    """Lines outside code fences and lines inside them (fence lines dropped)."""
    outside: list[str] = []
    inside: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if _is_fence(line):
            in_fence = not in_fence
        elif in_fence:
            inside.append(line)
        else:
            outside.append(line)
    return outside, inside


def code_texts(text: str) -> list[str]:
    """Backticked spans outside fences, plus every line inside a fence."""
    outside, inside = split_fences(text)
    spans = [span for line in outside for span in SPAN.findall(line)]
    return spans + inside


def h2_sections(text: str) -> list[tuple[str, str]]:
    """H2 headings outside fences with their bodies, in order."""
    found: list[tuple[str, list[str]]] = []
    in_fence = False
    for line in text.splitlines():
        if _is_fence(line):
            in_fence = not in_fence
        match = None if in_fence else re.fullmatch(r"## (.+?)\s*", line)
        if match:
            found.append((match.group(1), []))
        elif found:
            found[-1][1].append(line)
    return [(heading, "\n".join(lines)) for heading, lines in found]


def heading_slugs(text: str) -> set[str]:
    """Anchors of the H2 and H3 headings, with GitHub's -1, -2 duplicate suffixes."""
    outside, _ = split_fences(text)
    seen: dict[str, int] = {}
    slugs: set[str] = set()
    for line in outside:
        match = re.fullmatch(r"#{2,3} (.+?)\s*", line)
        if not match:
            continue
        base = github_slug(match.group(1))
        count = seen.get(base, 0)
        slugs.add(base if count == 0 else f"{base}-{count}")
        seen[base] = count + 1
    return slugs


def links(text: str) -> Iterator[tuple[str, str]]:
    """(text, target) for each relative markdown link outside fences."""
    outside, _ = split_fences(text)
    for line in outside:
        for label, target in LINK.findall(line):
            if not target.startswith(("http://", "https://", "mailto:")):
                yield label, target


def resolve(base: Path, target: str) -> tuple[Path, str]:
    """The file a link points at (relative to `base`) and its fragment."""
    path, _, fragment = target.partition("#")
    return (base / path).resolve() if path else base.resolve(), fragment


@cache
def ops_log_slugs() -> frozenset[str]:
    return frozenset(heading_slugs(OPS_LOG.read_text()))


@cache
def _paths() -> tuple[str, ...]:
    return tuple(command_paths())


@cache
def _groups() -> frozenset[str]:
    return frozenset(group_names())


# Rules. Each returns a list of failure messages.


def check_headings(text: str) -> list[str]:
    failures: list[str] = []
    first = next((line for line in text.splitlines() if line.strip()), "")
    if not first.startswith("# "):
        failures.append("the first non-blank line is not an H1")
    found = tuple(heading for heading, _ in h2_sections(text))
    if found != HEADINGS:
        failures.append(f"H2 headings are {list(found)}, expected {list(HEADINGS)}")
    return failures


def check_links(text: str, base: Path, slugs: frozenset[str]) -> list[str]:
    failures: list[str] = []
    for _, target in links(text):
        path, fragment = resolve(base, target)
        if not path.exists():
            failures.append(f"link {target} does not resolve to a file")
        elif path == OPS_LOG.resolve():
            if not fragment:
                failures.append(f"link {target} to the ops log has no #heading")
            elif fragment not in slugs:
                failures.append(f"link {target} names no ops-log heading")
    return failures


def check_last_exercised(text: str, base: Path, slugs: frozenset[str]) -> list[str]:
    bodies = [body for heading, body in h2_sections(text) if heading == HEADINGS[-1]]
    if len(bodies) != 1:
        return [f'expected one "{HEADINGS[-1]}" section, found {len(bodies)}']
    body = bodies[0].strip()
    if body == NOT_EXERCISED:
        return []
    failures: list[str] = []
    if NOT_EXERCISED in body:
        failures.append(f'"{NOT_EXERCISED}" appears next to other text')
    if not DATE.search(body):
        failures.append(
            f'"{HEADINGS[-1]}" is neither "{NOT_EXERCISED}" nor holds a YYYY-MM-DD date'
        )
    resolved = (resolve(base, target) for _, target in links(body))
    if not any(path == OPS_LOG.resolve() and frag in slugs for path, frag in resolved):
        failures.append(f'"{HEADINGS[-1]}" links to no existing ops-log heading')
    return failures


def _cited_paths(text: str) -> list[str]:
    return [
        match.group(0).rstrip(".,:)")
        for code in code_texts(text)
        for match in REPO_PATH.finditer(code)
    ]


def check_repo_paths(text: str, root: Path = ROOT) -> list[str]:
    return [
        f"cited path {path} does not exist"
        for path in _cited_paths(text)
        if not (root / path).exists()
    ]


def check_commands(
    text: str,
    paths: tuple[str, ...] | None = None,
    groups: frozenset[str] | None = None,
) -> list[str]:
    paths = _paths() if paths is None else paths
    groups = _groups() if groups is None else groups
    top_level = {path.split()[0] for path in paths}
    failures: list[str] = []
    for code in code_texts(text):
        for match in CITED_COMMAND.finditer(code):
            first, second = match.group(1), match.group(2)
            if first not in top_level:
                failures.append(f"fire-exposure {first} is not a command")
            elif first in groups and f"{first} {second}" not in paths:
                failures.append(
                    f"fire-exposure {first} {second or ''}".rstrip()
                    + " is not a command"
                )
    return failures


def check_style(text: str) -> list[str]:
    failures: list[str] = []
    if EM_DASH in text:
        failures.append("contains an em dash")
    for address in IPV4.findall(text):
        if address != "127.0.0.1":
            failures.append(f"contains the IPv4 address {address}")
    if TWELVE_DIGITS.search(text):
        failures.append("contains a 12-digit number")
    if HOME_PATH.search(text):
        failures.append("contains a home path")
    if EMAIL.search(text):
        failures.append("contains an email address")
    return failures


def check_ssh(text: str) -> list[str]:
    return [
        f"ssh luminosity at offset {match.start()} is not followed by a quoted command"
        for match in SSH_LUMINOSITY.finditer(text)
        if not QUOTED_ARGUMENT.match(text, match.end())
    ]


def check_runbook_links(text: str, base: Path) -> list[str]:
    linked = {resolve(base, target)[0] for _, target in links(text)}
    return [
        f"{name} is not linked"
        for name in EXPECTED_FILES
        if (RUNBOOKS / name).resolve() not in linked
    ]


def check_runbook(text: str, base: Path = RUNBOOKS) -> list[str]:
    return (
        check_headings(text)
        + check_last_exercised(text, base, ops_log_slugs())
        + check_links(text, base, ops_log_slugs())
        + check_repo_paths(text)
        + check_commands(text)
        + check_style(text)
        + check_ssh(text)
    )


# Mutation tests: in-memory samples, independent of the real files.

GOOD_SLUGS: Final = frozenset({"ship-1-2026-12-02"})
GOOD_LINK: Final = "[ship](../ops-log.md#ship-1-2026-12-02)"


def sample(**overrides: str) -> str:
    bodies = {
        "When to use": "Always.",
        "Before you start": "Nothing.",
        "Steps": "1. Go.",
        "Check it worked": "It did.",
        "Undo": "Stop.",
        "Last exercised": NOT_EXERCISED,
    }
    bodies.update({key.replace("_", " "): value for key, value in overrides.items()})
    parts = ["# Sample", ""]
    for heading in HEADINGS:
        parts += [f"## {heading}", "", bodies[heading], ""]
    return "\n".join(parts)


def test_sample_is_clean() -> None:
    assert check_headings(sample()) == []
    assert check_last_exercised(sample(), RUNBOOKS, GOOD_SLUGS) == []


def test_missing_heading_fails() -> None:
    text = sample().replace("## Undo", "### Undo")
    assert check_headings(text)


def test_swapped_heading_order_fails() -> None:
    text = sample().replace("## Steps", "## @@")
    text = text.replace("## Check it worked", "## Steps").replace(
        "## @@", "## Check it worked"
    )
    assert check_headings(text)


def test_extra_h2_fails() -> None:
    assert check_headings(sample() + "\n## Extra\n")


def test_h2_in_fence_is_ignored() -> None:
    text = sample(Steps="```\n## Not a heading\n```")
    assert check_headings(text) == []


def test_missing_h1_fails() -> None:
    assert check_headings(sample().replace("# Sample", "Sample", 1))


def test_last_exercised_date_without_link_fails() -> None:
    text = sample(Last_exercised="Run on 2026-12-02.")
    assert check_last_exercised(text, RUNBOOKS, GOOD_SLUGS)


def test_last_exercised_link_to_missing_slug_fails() -> None:
    text = sample(Last_exercised="2026-12-02, [ship](../ops-log.md#no-such-heading).")
    assert check_last_exercised(text, RUNBOOKS, GOOD_SLUGS)


def test_last_exercised_date_and_phrase_fails() -> None:
    text = sample(Last_exercised=f"2026-12-02 {GOOD_LINK}, {NOT_EXERCISED}.")
    assert check_last_exercised(text, RUNBOOKS, GOOD_SLUGS)


def test_last_exercised_date_and_link_passes() -> None:
    text = sample(Last_exercised=f"2026-12-02, {GOOD_LINK}.")
    assert check_last_exercised(text, RUNBOOKS, GOOD_SLUGS) == []


def test_link_to_missing_file_fails() -> None:
    assert check_links("[x](nope.md)", RUNBOOKS, GOOD_SLUGS)


def test_ops_log_link_needs_existing_fragment() -> None:
    assert check_links("[x](../ops-log.md)", RUNBOOKS, GOOD_SLUGS)
    assert check_links("[x](../ops-log.md#nope)", RUNBOOKS, GOOD_SLUGS)


def test_external_links_are_skipped() -> None:
    assert check_links("[x](https://example.org/a)", RUNBOOKS, GOOD_SLUGS) == []


def test_duplicate_heading_slugs_get_suffixes() -> None:
    slugs = heading_slugs(
        "## A\n\n### Acceptance criteria\n\n## B\n\n### Acceptance criteria\n"
    )
    assert {"acceptance-criteria", "acceptance-criteria-1"} <= slugs


def test_ops_log_has_duplicate_acceptance_criteria() -> None:
    assert "acceptance-criteria-1" in ops_log_slugs()


def test_ssh_luminosity_needs_a_quoted_command() -> None:
    assert check_ssh("ssh luminosity date -u")
    assert check_ssh("ssh luminosity")
    assert check_ssh("ssh luminosity 'date -u'") == []
    assert check_ssh('ssh luminosity "date -u"') == []
    assert check_ssh("ssh luminosity.local") == []


def test_unknown_command_fails() -> None:
    assert check_commands("`fire-exposure bogus`")


def test_unknown_group_subcommand_fails() -> None:
    assert check_commands("`fire-exposure ref bogus`")
    assert check_commands("`fire-exposure ref`")


def test_known_commands_pass() -> None:
    assert check_commands("`fire-exposure ref fetch-abs`") == []
    assert check_commands("`fire-exposure migrate`") == []


def test_commands_in_fences_are_checked() -> None:
    assert check_commands("```\nfire-exposure bogus\n```")


def test_command_lookalikes_are_not_flagged() -> None:
    text = (
        "`fire-exposure-tf`, `fire-exposure.service`, "
        "`fire-exposure-alert@.service`, `docker compose -p fire-exposure exec x`, "
        "and fire-exposure Dagster stack outside backticks"
    )
    assert check_commands(text) == []


def test_missing_repo_path_fails() -> None:
    assert check_repo_paths("`deploy/no-such-file.sh`")
    assert check_repo_paths("```\nscripts/no-such-script\n```")


def test_existing_repo_path_passes() -> None:
    assert check_repo_paths("`deploy/systemd/`, `scripts/scan-identity`.") == []


def test_repo_path_inside_release_tree_is_skipped() -> None:
    text = "`$RELEASE/deploy/nope` and `releases/<sha>/deploy/nope`"
    assert check_repo_paths(text) == []


def test_repo_path_outside_code_is_skipped() -> None:
    assert check_repo_paths("see deploy/no-such-file.sh in prose") == []


@pytest.mark.parametrize(
    "bad",
    [
        "mail someone" + "@" + "example.org",
        "host " + ".".join(("192", "0", "2", "7")),
        "account " + "1234" + "5678" + "9012",
        "at /" + "Users" + "/someone/x",
        "at /" + "home" + "/someone/x",
        f"a {EM_DASH} b",
    ],
)
def test_style_violations_fail(bad: str) -> None:
    assert check_style(bad)


def test_style_allows_loopback_and_template_unit() -> None:
    assert check_style("127.0.0.1 and fire-exposure-alert@.service") == []


def test_unlinked_runbook_is_named() -> None:
    text = "\n".join(f"[x](runbooks/{name})" for name in EXPECTED_FILES[1:])
    failures = check_runbook_links(text, DOCS)
    assert failures == [f"{EXPECTED_FILES[0]} is not linked"]


def test_runbook_link_in_a_fence_does_not_count() -> None:
    text = "```\n" + "\n".join(f"[x](runbooks/{n})" for n in EXPECTED_FILES) + "\n```"
    assert len(check_runbook_links(text, DOCS)) == len(EXPECTED_FILES)


def test_all_runbooks_linked_passes() -> None:
    text = "\n".join(f"[x](runbooks/{name})" for name in EXPECTED_FILES)
    assert check_runbook_links(text, DOCS) == []


# Real files.


def read_runbook(name: str) -> str:
    path = RUNBOOKS / name
    assert path.is_file(), f"docs/runbooks/{name} does not exist"
    return path.read_text()


def test_runbook_directory_holds_exactly_the_expected_files() -> None:
    assert RUNBOOKS.is_dir(), "docs/runbooks does not exist"
    assert sorted(p.name for p in RUNBOOKS.iterdir()) == sorted(EXPECTED_FILES)


@pytest.mark.parametrize("name", EXPECTED_FILES)
def test_runbook_headings(name: str) -> None:
    assert check_headings(read_runbook(name)) == []


@pytest.mark.parametrize("name", EXPECTED_FILES)
def test_runbook_last_exercised(name: str) -> None:
    assert check_last_exercised(read_runbook(name), RUNBOOKS, ops_log_slugs()) == []


@pytest.mark.parametrize("name", ["restore-offsite.md", "rotate-key.md"])
def test_unexercised_runbooks_are_pinned(name: str) -> None:
    bodies = [b for h, b in h2_sections(read_runbook(name)) if h == HEADINGS[-1]]
    assert [body.strip() for body in bodies] == [NOT_EXERCISED]


@pytest.mark.parametrize("name", EXPECTED_FILES)
def test_runbook_links_resolve(name: str) -> None:
    assert check_links(read_runbook(name), RUNBOOKS, ops_log_slugs()) == []


@pytest.mark.parametrize("name", EXPECTED_FILES)
def test_runbook_cited_paths_exist(name: str) -> None:
    assert check_repo_paths(read_runbook(name)) == []


@pytest.mark.parametrize("name", EXPECTED_FILES)
def test_runbook_cited_commands_exist(name: str) -> None:
    assert check_commands(read_runbook(name)) == []


@pytest.mark.parametrize("name", EXPECTED_FILES)
def test_runbook_style(name: str) -> None:
    assert check_style(read_runbook(name)) == []


@pytest.mark.parametrize("name", EXPECTED_FILES)
def test_runbook_ssh_commands_are_quoted(name: str) -> None:
    assert check_ssh(read_runbook(name)) == []


@pytest.mark.parametrize("doc", [ARCH, AGENTS], ids=["architecture", "agents"])
def test_doc_links_every_runbook(doc: Path) -> None:
    assert check_runbook_links(doc.read_text(), doc.parent) == []


def test_architecture_has_a_runbooks_section() -> None:
    headings = [heading for heading, _ in h2_sections(ARCH.read_text())]
    assert "Runbooks" in headings


def test_walkthrough_headings() -> None:
    assert WALKTHROUGH.is_file(), "docs/walkthroughs/67-runbooks.md does not exist"
    found = tuple(heading for heading, _ in h2_sections(WALKTHROUGH.read_text()))
    assert found == WALKTHROUGH_HEADINGS


def test_walkthrough_style() -> None:
    if not WALKTHROUGH.is_file():
        pytest.skip("docs/walkthroughs/67-runbooks.md does not exist yet")
    assert check_style(WALKTHROUGH.read_text()) == []
