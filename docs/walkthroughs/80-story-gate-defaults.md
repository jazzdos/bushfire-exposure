# 80 Story gate defaults

## What changed

- `.agents/shousper-stories/config.json`: `defaults` now gives the types `task` and `spike` the gates `test` and `lint`, the same as `feature`, `bug` and `chore`. Nothing else in the file changed.
- `tests/test_story_gate_defaults.py`: a new test that fails when a story type used in `stories/*.md` has no `defaults` entry. It reads the story frontmatter and the config, and writes nothing.
- `epic` is exempt. Epics are containers that close when their children finish, so they get no entry and the test says so.

## Why

Stories st-3b92 and st-e9eb are type `task`. Type `task` had no `defaults` entry, so `story done` ran no command gates for them. Their evidence files list no gates, and their branches merged without the CLI testing them. Spike stories had the same gap unless a story carried its own `gates` override.

The story CLI resolves gates as `story.gates ?? config.defaults[story.type] ?? []`. It falls back to an empty list for an unknown type without a warning, and it accepts any `--type`. That behaviour is upstream (shousper-kit) and is not changed here. The test is the local guard.

## How to check

```
uv run pytest -q tests/test_story_gate_defaults.py
scripts/scan-identity
```

Expected: the tests pass and the scan prints nothing. After the merge, `story show` on a task story and on a spike story lists `test` and `lint`, because the CLI reads the config from the main checkout.

## Likely questions

- **Why not change the CLI?** It comes from upstream (shousper-kit). The config is the local setting, and the test catches a missing entry.
- **Why is epic exempt?** An epic is a container. It closes when its children finish and has no code of its own to test.
- **What if a new story type is added?** The test fails until `defaults` in `config.json` has an entry for it.
- **Are closed task stories gated again?** No. Only stories closed after the merge get the new defaults.
