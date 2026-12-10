"""Structure and drift tests for docs/method.md; none needs the database.

Each rule is a pure function that takes text and returns failure messages, so
the mutation tests can show that a rule fails on a bad sample. The real-file
tests then assert that each list is empty for the method document and its
walkthrough. The numbers the document quotes are compared with the live
configuration, and the relations, paths and links it cites must exist.
"""

import re
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Final, NamedTuple

import pytest

from fire_exposure.exposure import ExposureConfig, load_config
from fire_exposure.heat_mask import (
    CELL_SIZE_M,
    WINDOW_DAYS,
    HeatMaskConfig,
    load_heat_mask_config,
)
from fire_exposure.publish.site import LAYOUT_FILES
from test_architecture_doc import relation_names
from test_runbooks import (
    check_style,
    code_texts,
    h2_sections,
    heading_slugs,
    links,
    resolve,
)

ROOT: Final = Path(__file__).resolve().parents[1]
DOCS: Final = ROOT / "docs"
DOC: Final = DOCS / "method.md"
WALKTHROUGH: Final = DOCS / "walkthroughs" / "69-method.md"

HEADINGS: Final = (
    "Summary",
    "Inputs",
    "Distance bands and buffers",
    "Mesh blocks to postcodes",
    "Buildings and dwellings",
    "Static heat-source mask",
    "Reported and final figures",
    "Lineage",
    "Known limits",
)
WALKTHROUGH_HEADINGS: Final = (
    "What changed",
    "Why",
    "How to check",
    "Likely questions",
)
EM_DASH: Final = "\N{EM DASH}"

SECTION_BANDS: Final = "Distance bands and buffers"
SECTION_INPUTS: Final = "Inputs"
SECTION_MASK: Final = "Static heat-source mask"
SECTION_LINEAGE: Final = "Lineage"
SRID: Final = 9473
PROFILES_FILE: Final = "src/fire_exposure/profiles.toml"
HEAT_MASK_FILE: Final = "src/fire_exposure/heat_mask.py"
REQUIRED_LINKS: Final = (
    "architecture.md",
    "decisions/0003-epsg-9473-for-storage-and-distance.md",
    "decisions/0004-publish-per-postcode-aggregates-only.md",
)
LINEAGE_FILES: Final = (
    *(name for name in LAYOUT_FILES if name.startswith("data/")),
    "data/history/",
)
LINEAGE_RELATIONS: Final = (
    "mart.exposure_current",
    "mart.exposure_daily",
    "core.hotspot",
    "core.hotspot_slice",
    "ref.building",
    "ref.building_version",
    "ref.mesh_block",
    "ref.postal_area",
    "ref.static_heat_source",
)

RELATION_TOKEN: Final = re.compile(
    r"(?<![\w./-])(meta|core|ref|mart)\.([a-z_][a-z0-9_]*)(?![\w(])"
)
PATH_TOKEN: Final = re.compile(r"(?:src|docs|tests|deploy|scripts)/[\w./*-]+")


@cache
def _config() -> ExposureConfig:
    return load_config()


@cache
def _mask_config() -> HeatMaskConfig:
    return load_heat_mask_config()


@cache
def _known() -> frozenset[str]:
    return frozenset(relation_names())


# Rules. Each returns a list of failure messages.


def check_headings(text: str) -> list[str]:
    failures: list[str] = []
    first = next((line for line in text.splitlines() if line.strip()), "")
    if not first.startswith("# "):
        failures.append("the first non-blank line is not an H1 (start with '# ')")
    found = tuple(heading for heading, _ in h2_sections(text))
    if found != HEADINGS:
        failures.append(f"H2 headings are {list(found)}, expected {list(HEADINGS)}")
    return failures


def check_relations(text: str, known: frozenset[str] | set[str]) -> list[str]:
    tokens = [match.group(0) for match in RELATION_TOKEN.finditer(text)]
    if not tokens:
        return ["no schema.name relation is cited (cite at least one, in backticks)"]
    return [
        f"relation {token} is not defined by a migration (fix the name)"
        for token in dict.fromkeys(tokens)
        if token not in known
    ]


class Spec(NamedTuple):
    key: str
    convert: Callable[[str], object]
    expected: list[object]


def _specs(config: ExposureConfig, mask: HeatMaskConfig) -> dict[str, list[Spec]]:
    profile = config.profiles["default"]
    return {
        SECTION_BANDS: [
            Spec("radii_m", int, list(config.radii_m)),
            Spec("srid", int, [SRID]),
        ],
        SECTION_INPUTS: [
            Spec("viirs_confidence", str, list(profile.viirs_confidence)),
            Spec(
                "modis_min_confidence_pct",
                float,
                [float(profile.modis_min_confidence_pct)],
            ),
            Spec("sp_excluded_types", int, list(profile.sp_excluded_types)),
        ],
        SECTION_MASK: [
            Spec("min_days", int, [mask.min_days]),
            Spec("min_months", int, [mask.min_months]),
            Spec("window_days", int, [WINDOW_DAYS]),
            Spec("cell_size_m", int, [CELL_SIZE_M]),
        ],
    }


def _bullet_values(body: str, key: str) -> list[str] | None:
    pattern = re.compile(rf"^- `{re.escape(key)}` = (.+?)\s*$", re.MULTILINE)
    match = pattern.search(body)
    return match.group(1).split(", ") if match else None


def check_numbers(
    text: str, config: ExposureConfig, mask_config: HeatMaskConfig
) -> list[str]:
    sections = dict(h2_sections(text))
    failures: list[str] = []
    for section, specs in _specs(config, mask_config).items():
        if section not in sections:
            failures.append(f'section "{section}" is missing')
            continue
        body = sections[section]
        for spec in specs:
            values = _bullet_values(body, spec.key)
            if values is None:
                failures.append(
                    f'"{section}" has no bullet "- `{spec.key}` = ..." (add it)'
                )
                continue
            try:
                got = [spec.convert(value) for value in values]
            except ValueError:
                got = []
            if got != spec.expected:
                failures.append(
                    f'"{section}" gives {spec.key} = {", ".join(values)}, '
                    f"expected {spec.expected} (match profiles.toml and the code)"
                )
        required = (
            (PROFILES_FILE, HEAT_MASK_FILE)
            if section == SECTION_MASK
            else (PROFILES_FILE,)
        )
        failures.extend(
            f'"{section}" does not cite {name}' for name in required if name not in body
        )
    return failures


def check_links(text: str, base: Path) -> list[str]:
    failures: list[str] = []
    resolved: set[Path] = set()
    for _, target in links(text):
        path, fragment = resolve(base, target)
        resolved.add(path)
        if not path.exists():
            failures.append(f"link {target} does not resolve to a file")
        elif fragment and path.suffix == ".md":
            if fragment not in heading_slugs(path.read_text()):
                failures.append(f"link {target} names no heading in {path.name}")
    for name in REQUIRED_LINKS:
        if (DOCS / name).resolve() not in resolved:
            failures.append(f"docs/{name} is not linked (add a link to it)")
    return failures


def check_paths(text: str, root: Path) -> list[str]:
    failures: list[str] = []
    for code in code_texts(text):
        for match in PATH_TOKEN.finditer(code):
            token = match.group(0).rstrip(".,):")
            if "*" in token:
                if not list(root.glob(token)):
                    failures.append(f"cited pattern {token} matches no file")
            elif not (root / token).exists():
                failures.append(f"cited path {token} does not exist")
    return failures


def _names_token(body: str, name: str) -> bool:
    tail = "" if name.endswith("/") else r"(?!\w)"
    return re.search(rf"(?<![\w.-]){re.escape(name)}{tail}", body) is not None


def check_lineage(text: str) -> list[str]:
    bodies = [body for heading, body in h2_sections(text) if heading == SECTION_LINEAGE]
    if len(bodies) != 1:
        return [f'expected one "{SECTION_LINEAGE}" section, found {len(bodies)}']
    return [
        f'"{SECTION_LINEAGE}" does not name {name}'
        for name in (*LINEAGE_FILES, *LINEAGE_RELATIONS)
        if not _names_token(bodies[0], name)
    ]


def check_doc(text: str) -> list[str]:
    return (
        check_headings(text)
        + check_relations(text, _known())
        + check_numbers(text, _config(), _mask_config())
        + check_links(text, DOC.parent)
        + check_paths(text, ROOT)
        + check_lineage(text)
        + [f"style: {failure}" for failure in check_style(text)]
    )


# Mutation tests: in-memory samples, independent of the real document.


def _bullet(key: str, values: list[object]) -> str:
    return f"- `{key}` = " + ", ".join(str(value) for value in values)


def sample(**overrides: str) -> str:
    """A minimal valid document; overrides replace a section body by heading."""
    profile = _config().profiles["default"]
    mask = _mask_config()
    bodies = {
        "Summary": "\n".join(f"[x]({name})" for name in REQUIRED_LINKS),
        SECTION_INPUTS: "\n".join(
            [
                _bullet("viirs_confidence", list(profile.viirs_confidence)),
                _bullet("modis_min_confidence_pct", [profile.modis_min_confidence_pct]),
                _bullet("sp_excluded_types", list(profile.sp_excluded_types)),
                f"Source: `{PROFILES_FILE}`.",
            ]
        ),
        SECTION_BANDS: "\n".join(
            [
                _bullet("radii_m", list(_config().radii_m)),
                _bullet("srid", [SRID]),
                f"Source: `{PROFILES_FILE}`.",
            ]
        ),
        "Mesh blocks to postcodes": "Text.",
        "Buildings and dwellings": "Text.",
        SECTION_MASK: "\n".join(
            [
                _bullet("min_days", [mask.min_days]),
                _bullet("min_months", [mask.min_months]),
                _bullet("window_days", [WINDOW_DAYS]),
                _bullet("cell_size_m", [CELL_SIZE_M]),
                f"Source: `{PROFILES_FILE}` and `{HEAT_MASK_FILE}`.",
            ]
        ),
        "Reported and final figures": "Text.",
        SECTION_LINEAGE: "\n".join(
            f"- `{name}`" for name in (*LINEAGE_FILES, *LINEAGE_RELATIONS)
        ),
        "Known limits": "Text.",
    }
    bodies.update({key.replace("_", " "): value for key, value in overrides.items()})
    parts = ["# Sample", ""]
    for heading in HEADINGS:
        parts += [f"## {heading}", "", bodies[heading], ""]
    return "\n".join(parts)


def test_sample_is_clean() -> None:
    assert check_doc(sample()) == []


def test_swapped_heading_order_fails() -> None:
    text = sample().replace("## Inputs", "## @@")
    text = text.replace("## Lineage", "## Inputs").replace("## @@", "## Lineage")
    assert check_headings(text)


def test_missing_heading_fails() -> None:
    assert check_headings(sample().replace("## Known limits", "### Known limits"))


def test_extra_h2_fails() -> None:
    assert check_headings(sample() + "\n## Extra\n")


def test_h2_in_fence_is_ignored() -> None:
    text = sample(Known_limits="```\n## Not a heading\n```")
    assert check_headings(text) == []


def test_missing_h1_fails() -> None:
    assert check_headings(sample().replace("# Sample", "Sample", 1))


def test_misspelt_relation_is_named() -> None:
    text = sample().replace("mart.exposure_daily", "mart.exposure_dayly")
    failures = check_relations(text, _known())
    assert any("mart.exposure_dayly" in failure for failure in failures)


def test_relation_followed_by_paren_is_not_a_relation() -> None:
    assert check_relations("`mart.exposure_current` and `core.nope()`", _known()) == []


def test_no_relation_fails() -> None:
    assert check_relations("nothing cited", _known())


def test_wrong_radii_value_fails() -> None:
    radii = _bullet("radii_m", list(_config().radii_m))
    failures = check_numbers(
        sample().replace(radii, _bullet("radii_m", [1, 2, 3])),
        _config(),
        _mask_config(),
    )
    assert any("radii_m" in failure for failure in failures)


def test_missing_bullet_fails() -> None:
    srid = _bullet("srid", [SRID])
    failures = check_numbers(sample().replace(srid, ""), _config(), _mask_config())
    assert any("srid" in failure for failure in failures)


def test_unparsable_bullet_value_fails() -> None:
    srid = _bullet("srid", [SRID])
    text = sample().replace(srid, "- `srid` = nine")
    assert check_numbers(text, _config(), _mask_config())


def test_wrong_mask_value_fails() -> None:
    bullet = _bullet("cell_size_m", [CELL_SIZE_M])
    text = sample().replace(bullet, _bullet("cell_size_m", [CELL_SIZE_M + 1]))
    assert check_numbers(text, _config(), _mask_config())


def test_missing_source_file_fails() -> None:
    text = sample().replace(HEAT_MASK_FILE, "elsewhere")
    failures = check_numbers(text, _config(), _mask_config())
    assert any(HEAT_MASK_FILE in failure for failure in failures)


def test_link_to_missing_file_fails() -> None:
    assert check_links(sample() + "\n[x](nope.md)\n", DOCS)


def test_link_with_bad_fragment_fails() -> None:
    assert check_links(sample() + "\n[x](architecture.md#no-such-heading)\n", DOCS)


def test_required_link_missing_is_named() -> None:
    text = sample().replace(f"[x]({REQUIRED_LINKS[2]})", "")
    failures = check_links(text, DOCS)
    assert failures == [f"docs/{REQUIRED_LINKS[2]} is not linked (add a link to it)"]


def test_external_links_are_skipped() -> None:
    assert check_links(sample() + "\n[x](https://example.org/a)\n", DOCS) == []


def test_missing_code_span_path_fails() -> None:
    assert check_paths("`src/fire_exposure/no_such_file.py`", ROOT)
    assert check_paths("```\nscripts/no-such-script\n```", ROOT)


def test_existing_code_span_path_passes() -> None:
    assert check_paths(f"`{PROFILES_FILE}`, and `docs/architecture.md`.", ROOT) == []


def test_path_glob_needs_a_match() -> None:
    assert check_paths("`src/fire_exposure/sql/migrations/*.sql`", ROOT) == []
    assert check_paths("`src/fire_exposure/sql/migrations/*.nope`", ROOT)


def test_path_outside_code_is_skipped() -> None:
    assert check_paths("see src/no_such_file.py in prose", ROOT) == []


def test_lineage_missing_file_fails() -> None:
    text = sample().replace("data/exposure_latest.csv", "data/other.csv")
    failures = check_lineage(text)
    assert any("data/exposure_latest.csv" in failure for failure in failures)


def test_lineage_prefix_of_longer_name_fails() -> None:
    text = sample().replace("ref.building_version", "ref.building_versions")
    failures = check_lineage(text)
    assert any("ref.building_version" in failure for failure in failures)


def test_lineage_history_directory_may_be_followed_by_a_pattern() -> None:
    text = sample().replace("data/history/", "data/history/YYYY-MM-DD.csv")
    assert check_lineage(text) == []


def test_lineage_section_is_required() -> None:
    assert check_lineage("# Sample\n\n## Other\n\ntext\n")


def test_em_dash_fails_the_style_rule() -> None:
    failures = check_doc(sample() + f"\na {EM_DASH} b\n")
    assert "style: contains an em dash" in failures


@pytest.mark.parametrize(
    "bad",
    [
        "mail someone" + "@" + "example.org",
        "host " + ".".join(("192", "0", "2", "7")),
        "at /" + "Users" + "/someone/x",
    ],
    ids=["email", "ipv4", "home-path"],
)
def test_style_failures_are_prefixed(bad: str) -> None:
    failures = check_doc(sample() + "\n" + bad)
    assert any(failure.startswith("style: ") for failure in failures)


# Real files.


@cache
def doc_text() -> str:
    assert DOC.is_file(), "docs/method.md does not exist"
    return DOC.read_text()


def test_doc_headings() -> None:
    assert check_headings(doc_text()) == []


def test_doc_relations() -> None:
    assert check_relations(doc_text(), _known()) == []


def test_doc_numbers() -> None:
    assert check_numbers(doc_text(), _config(), _mask_config()) == []


def test_doc_links() -> None:
    assert check_links(doc_text(), DOC.parent) == []


def test_doc_cited_paths_exist() -> None:
    assert check_paths(doc_text(), ROOT) == []


def test_doc_lineage() -> None:
    assert check_lineage(doc_text()) == []


def test_doc_style() -> None:
    assert check_style(doc_text()) == []


def test_walkthrough_headings() -> None:
    assert WALKTHROUGH.is_file(), "docs/walkthroughs/69-method.md does not exist"
    found = tuple(heading for heading, _ in h2_sections(WALKTHROUGH.read_text()))
    assert found == WALKTHROUGH_HEADINGS


def test_walkthrough_style() -> None:
    assert WALKTHROUGH.is_file(), "docs/walkthroughs/69-method.md does not exist"
    assert check_style(WALKTHROUGH.read_text()) == []
