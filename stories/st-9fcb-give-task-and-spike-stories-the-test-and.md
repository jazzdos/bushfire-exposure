---
id: st-9fcb
title: Give task and spike stories the test and lint gates
type: chore
priority: P1
depends_on: []
discovered_from: st-e9eb
touches: [.agents/shousper-stories/config.json, docs/walkthroughs/80-story-gate-defaults.md, tests/test_story_gate_defaults.py]
exclusive: false
created: 2026-12-11
updated: 2026-12-11
---

## Description

The story CLI picks gates from the story's gates field, then config.json defaults[type], then an empty list, and it accepts any --type without checking it. .agents/shousper-stories/config.json has defaults for feature, bug and chore only. Stories of type task (st-3b92, st-e9eb) therefore closed through story done with no command gates: their evidence files list no gates and their branches merged to main untested by the CLI. Spike stories get no gates either unless they carry a gates override. Out of scope for st-e9eb, which only changed restore code and docs. The CLI's silent fallback is upstream (shousper-kit) and is not changed here.

## Acceptance Criteria

- [ ] config.json defaults gives task and spike the same gates as feature
- [ ] bug and chore (test and lint)
- [ ] A test fails when a story type used in stories/*.md other than epic has no defaults entry in config.json
- [ ] story show on a task story and on a spike story lists the test and lint gates

## Implementation Plan

## Verified against the worktree
- `.agents/shousper-stories/config.json` has `defaults` for feature, bug, chore only (each `["test","lint"]`); `gates` defines `test` and `lint` command gates. Matches the story.
- `stories/*.md` frontmatter `type:` values on this branch: bug, chore, epic, feature, spike, task (96 files, no non-story files in `stories/`). Matches the context.
- No `yaml` module in the system python; the repo test style uses `pathlib` and `re` only. The new test parses frontmatter with a regex and the config with `json`.
- Next free walkthrough number is 80 (highest on this branch and main is 79; no other local branch has 80 or above: checked story/st-191c, story/st-d8eb, chore/st-1fb0-identity-gate, feature/technical-docs).
- Nothing in `tests/` currently reads `stories/` or `config.json`.

## Steps (TDD)
1. Add `tests/test_story_gate_defaults.py` first and see it fail (task and spike have no defaults entry).
   - Constants: `ROOT = Path(__file__).resolve().parents[1]`, `CONFIG = ROOT/".agents/shousper-stories/config.json"`, `STORIES = ROOT/"stories"`, `EXEMPT_TYPES = frozenset({"epic"})`, `EXPECTED_GATES = ["test","lint"]`.
   - `story_types() -> dict[str, list[str]]`: for each `stories/*.md`, read the frontmatter block (text between the first two `---` lines) and take the line matching `^type:\s*(\S+)\s*$`; return type -> sorted story filenames. Read-only; never writes under `stories/`.
   - `types_without_defaults(types, defaults) -> list[str]`: the sorted types not in `EXEMPT_TYPES` and not keys of `defaults`.
   - `resolve_gates(story_gates, story_type, config)`: Python mirror of upstream `story.gates ?? (config.defaults ?? {})[story.type] ?? []`, so the in-worktree proof of AC 3 does not need the CLI.
   - Test `test_every_non_epic_story_type_has_a_defaults_entry`: asserts `types_without_defaults(story_types(), config["defaults"]) == []`, with a message that names the missing types and example stories. Proves AC 3 of the story (coverage test).
   - Test `test_coverage_check_catches_a_missing_type`: feeds the pure function a synthetic types dict containing `"widget"` and the real defaults and asserts it returns `["widget"]`; and that `epic` alone returns `[]`. Proves the check can fail and that epic is exempt.
   - Test `test_story_types_are_found`: asserts the types set is non-empty and contains `feature` (guards against a vacuous pass if the glob or regex breaks).
   - Test parametrized over `feature, bug, chore, task, spike`: `config["defaults"][t] == ["test","lint"]` and `resolve_gates(None, t, config) == ["test","lint"]`. Proves AC 1 and 2 and the resolution semantics that `story show` uses (AC 4 in-worktree proxy).
   - Test `test_default_gates_are_defined_command_gates`: every gate name in every `defaults` list exists in `config["gates"]`, so no default names an undefined gate.
   - Test `test_epic_has_no_defaults_entry`: `"epic" not in defaults` (epics are containers and get no gates; pins the exemption so a later edit is deliberate).
2. Edit `.agents/shousper-stories/config.json`: add `"task": ["test","lint"]` and `"spike": ["test","lint"]` to `defaults`, formatted like the existing entries (2-space indent, one gate per line). Do not touch `gates`, `gateLock`, `budgets`, anything under `stories/` or `.agents/shousper-stories/local/`. Re-run the new tests: green.
3. Add `docs/walkthroughs/80-story-gate-defaults.md` with title line `# 80 Story gate defaults` and exactly the H2s `What changed`, `Why`, `How to check`, `Likely questions` in order. Content: config defaults now cover task and spike (test and lint); st-3b92 and st-e9eb closed with no gates because type task had no entry; the new test fails when a non-epic story type has no entry; epic exempt; the CLI's silent fallback is upstream (shousper-kit) and unchanged; `story show` on a task or spike story lists test and lint only once the change is on main (the CLI reads the main checkout's config), so that check is made after merge. How to check: `uv run pytest -q tests/test_story_gate_defaults.py` and `scripts/scan-identity`. No em dashes, no home paths, IPs or emails, no 12-digit numbers. Optionally add a walkthrough-shape test in the same test file (starts with `# 80 `, H2 list equals the four headings, no em dash) following `tests/test_readme_walkthrough.py`.
4. Run the gates: `uv run pytest -q`; `uv run ruff check && uv run ruff format --check && uv run mypy`; `scripts/scan-identity`. Fix anything they report (the test file is typed: `Final`, return annotations, as in other tests). Run full suites via `~/Documents/standards/scripts/suite-lock.sh` if the project's convention requires it. Nothing runs on luminosity.

## After merge (orchestrator, not the implementer)
Run `story show` on the task story and the spike story from the main checkout and confirm gates list test and lint (AC 4).

## Implementation Notes

- 2026-12-11T01:20:25.199Z: Acceptance lines 1 and 2 are one criterion that the CLI split at a comma (list flags are comma-separated): config.json defaults gives task and spike the same gates as feature, bug and chore, namely test and lint.
- 2026-12-11T02:59:52.655Z: AC 4 check after merge: story show prints the story file and lists gates only when a story has a gates override in its frontmatter, so it cannot show defaults. Checked instead with the CLI's own resolveGates (stories 0.6.0 lib/gates.mjs) against main's config.json at ff4ea26: type task gives [test, lint], type spike with no override gives [test, lint], epic gives []. story done st-9fcb itself ran test and lint, both passed.

## Questions
