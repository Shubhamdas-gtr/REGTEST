# REGTEST

Git-aware prompt regression testing for Python teams. Change a prompt,
run one command, see exactly what got better or worse.

REGTEST is like unit tests for prompts. You describe test cases in YAML,
REGTEST runs your prompt against them, checks the outputs with assertions,
stores the run in SQLite, and can diff later runs against a saved baseline
(or against the prompt as it existed at any git ref).

![REGTEST terminal demo: saving a baseline, then comparing against main after a breaking change](assets/demo.gif)

## Install

```bash
pip install promptgress
```

## Quick start

```bash
regtest providers
regtest run suite.yaml --save-baseline   # record known-good behaviour
# ... edit your prompt ...
regtest compare suite.yaml --against main
regtest report --compare --format md --output report.md
```

Exit codes: `0` all passed / no regressions · `1` assertion failures or
regressions · `2` config/usage error · `3` provider error.

## Features

- **YAML suites** — prompt (inline or file), provider/model, test cases with
  variables and assertions.
- **Providers** — `mock/echo` (offline fake, zero cost), `ollama/<model>`
  (local), `openai/<model>` and `anthropic/<model>` (your own API keys).
- **Assertions** — `contains`, `not_contains`, `regex`, `max_length`,
  `json_valid`, `json_schema`, `similarity`, `llm_judge`.
- **Baselines** — save a run, then classify later changes as regressed,
  improved, changed, unchanged, added, or removed.
- **Git-aware compare** — `compare --against <ref>` runs the prompt as it
  existed at a branch/tag/commit and diffs it against your working copy.
- **Reports** — terminal tables plus Markdown/HTML/JSON via `regtest report`.
- **Pytest plugin** — `regtest_suite`, `regtest_provider`, and
  `regtest_store` fixtures for prompt tests inside your own test suite.

See [Usage](usage.md) for the full reference and
[Architecture](architecture.md) for how it works inside.
