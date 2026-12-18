# REGTEST: Project Brief and Agent Instructions

> Paste this whole file into your AI coding agent (Claude Code, Cursor, Copilot, etc.) at the start of a session, or save it in the repo root as `AGENTS.md` / `CLAUDE.md`.

---

## 1. What REGTEST is

REGTEST is an open-source, pip-installable Python CLI for **regression-testing LLM prompts**.

When a developer edits a prompt, they cannot easily tell whether outputs got better or worse. REGTEST fixes that: they describe test cases in YAML, run one command, and REGTEST runs the prompt against those cases, checks the outputs with assertions, and **compares the results to a saved baseline** (or to the prompt on the `main` git branch). It reports which cases regressed, improved, or stayed the same, and exits non-zero on regressions so CI can block the change.

**One-line pitch:** "Git-aware prompt regression testing for Python teams. Change a prompt, run one command, see exactly what got better or worse."

### Who it is for
Python developers building LLM features who want unit-test-style safety for prompts, locally and in CI, without paying for API calls during development.

### Differentiators (keep these in mind when making design decisions)
1. **Python-native** with a CLI first and a pytest plugin later.
2. **Baseline and git-aware comparison**: the core feature, not an add-on.
3. **Local-first and zero-cost**: works with Ollama; tests and CI use a built-in mock provider and need no API keys.
4. **CI-ready**: meaningful exit codes, machine-readable output, and a GitHub Action that comments on PRs.
5. **Extensible**: provider and assertion plugin registries so contributors can add one with a single file.

### Naming
- Brand / project name: **REGTEST**
- PyPI distribution name: **`promptgress`** (`pip install promptgress`). The name `regtest` is taken on PyPI by an unrelated package, so the brand and package names differ.
- Python import package: `promptgress`
- CLI commands: `regtest` (primary) and `promptgress` (alias), both registered in `pyproject.toml` under `[project.scripts]`.
- Before the first publish, confirm `promptgress` is still free on PyPI (and do a TestPyPI dry run).

---

## 2. Core concepts

| Concept | Meaning |
|---|---|
| **Suite** | A YAML file containing a prompt (or a path to one), a provider/model, and a list of test cases. |
| **Test case** | A set of variables plus a list of assertions. |
| **Provider** | An adapter that sends a prompt to a model and returns text, latency, and token counts (Mock, Ollama, OpenAI, Anthropic). |
| **Assertion** | A check on an output: `contains`, `not_contains`, `regex`, `max_length`, `json_valid`, `json_schema`, `similarity`, `llm_judge`. Returns pass/fail and an optional 0-1 score. |
| **Run** | One execution of a suite; stored in SQLite with every case result. |
| **Baseline** | A saved run that later runs are compared against. |
| **Comparison** | A per-case diff between two runs: `regressed` (pass to fail), `improved` (fail to pass), `changed` (score or output changed), `unchanged`. |

---

## 3. CLI surface (target for v0.1)

```
regtest init                          # create example suite + config
regtest run suite.yaml                # run all cases, print table, exit 1 on failures
regtest run suite.yaml --save-baseline
regtest compare suite.yaml            # run, then diff against the stored baseline
regtest compare suite.yaml --against main   # run the prompt as it exists on git branch main, then diff
regtest report --format md|html|json  # render the latest run/comparison
regtest providers                     # list available providers
```

Exit codes: `0` = all good, `1` = assertion failures or regressions, `2` = config or usage error, `3` = provider or runtime error.

---

## 4. Suite file format (YAML)

```yaml
name: summarizer
provider: ollama/llama3.2:3b        # or mock/echo, openai/gpt-4o-mini, anthropic/...
params:
  temperature: 0
prompt: |
  Summarize the following text in one sentence:
  {text}
# alternative: prompt_file: prompts/summarize.txt

tests:
  - id: short-sentence
    vars:
      text: "The cat sat on the mat."
    assert:
      - type: contains
        value: "cat"
      - type: max_length
        value: 120
  - id: json-output
    vars:
      text: "..."
    assert:
      - type: json_schema
        schema: { type: object, required: [summary] }
      - type: llm_judge
        criteria: "The summary is faithful and contains no new facts."
        threshold: 0.7
```

Validation must be strict (Pydantic) with clear, human-friendly error messages that point to the offending field.

---

## 5. Architecture

```
CLI (Typer)
  -> Config loader (Pydantic models, YAML parsing)
  -> Runner (asyncio, bounded concurrency via semaphore)
       -> Provider adapters (registry)
       -> Cache (key = hash of prompt + vars + model + params)
       -> Assertion engine (registry)
  -> Result store (SQLite via stdlib sqlite3)
  -> Comparator (diff two runs)
  -> Reporters (Rich terminal, Markdown, HTML, JSON)
```

### Planned layout

```
regtest/
├── pyproject.toml              # hatchling build, entry points `regtest` and `promptgress`
├── README.md
├── AGENTS.md
├── src/promptgress/
│   ├── __init__.py
│   ├── cli.py                  # Typer app
│   ├── config.py               # Pydantic models + YAML loader
│   ├── runner.py               # async execution
│   ├── cache.py
│   ├── store.py                # SQLite schema + queries
│   ├── compare.py              # run-vs-run diff logic
│   ├── gitutil.py              # read files from a git ref (subprocess `git show`)
│   ├── providers/              # base.py, mock.py, ollama.py, openai.py, anthropic.py, registry.py
│   ├── assertions/             # base.py, contains.py, regex.py, json_schema.py, similarity.py, judge.py, registry.py
│   └── reporters/              # terminal.py, markdown.py, html.py, json_.py
├── tests/
├── examples/
├── docs/                       # MkDocs Material
└── .github/workflows/          # ci.yml, publish.yml
```

### Data model (SQLite)
- `runs(id, suite_name, prompt_hash, provider, model, git_ref, is_baseline, created_at, total_cost, total_latency_ms)`
- `results(id, run_id, test_id, output, passed, score, latency_ms, tokens_in, tokens_out, cached)`
- `assertion_results(id, result_id, type, passed, score, detail)`
- `cache(key, response, created_at)`

Store the database at `.regtest/regtest.db` in the project directory (add `.regtest/` to `.gitignore` by default via `regtest init`).

---

## 6. Technical decisions (already made; do not change without asking)

- **Python 3.10+**, `src/` layout, `hatchling` build backend.
- **Dependencies:** `typer`, `pydantic>=2`, `pyyaml`, `rich`, `httpx`. Dev: `pytest`, `pytest-asyncio`, `pytest-cov`, `ruff`. Optional extras: `openai`, `anthropic`, `sentence-transformers` (for similarity). **Do not add other runtime dependencies without asking.**
- **Async** via `asyncio` + `httpx.AsyncClient`.
- **Storage:** stdlib `sqlite3`. No ORM.
- **Plugin registries:** simple decorator-based registries (`@register_provider("ollama")`, `@register_assertion("contains")`). Entry-point based third-party plugins come later.
- **Type hints everywhere**; `ruff` for linting and formatting.

---

## 7. Hard constraints

1. **Zero cost.** Development and CI must never require a paid API or API key. All automated tests use `MockProvider` (deterministic). Ollama is used for manual local runs only. OpenAI/Anthropic providers are optional, bring-your-own-key, and never called in CI.
2. **No secrets in the repo.** Keys come from environment variables. Never log them.
3. **Deterministic tests.** No network calls in the test suite; mock `httpx` where needed.
4. **Backwards-compatible YAML**: once v0.1.0 is released, avoid breaking the suite format.
5. **Clear errors over stack traces.** Users should see a readable message and an exit code, not a traceback, unless `--debug` is passed.

---

## 8. Roadmap and milestones

| Milestone | Scope |
|---|---|
| **M1: Foundation** | Repo scaffold, `pyproject.toml`, Pydantic config models, YAML loader, `Provider` base class, `MockProvider`, `OllamaProvider`, first tests |
| **M2: Run** | Async runner, assertions (`contains`, `not_contains`, `regex`, `max_length`, `json_valid`, `json_schema`), `regtest run` with Rich table and exit codes |
| **M3: Baselines** | SQLite store, `--save-baseline`, comparator, `regtest compare`, response cache |
| **M4: Depth** | `similarity` and `llm_judge` assertions, Markdown/HTML/JSON reports, cost and latency tracking, OpenAI/Anthropic providers, 80%+ coverage |
| **M5: Ship** | CI workflow, TestPyPI dry run, Trusted Publishing to PyPI, `v0.1.0` release |
| **M6: Polish** | Git-aware `--against <ref>`, GitHub Action with PR comments, pytest plugin, MkDocs site on GitHub Pages, README GIF, dogfood on LITMUS, launch posts |

---

## 9. Out of scope for v0.1

Web dashboard, hosted service, multi-user features, prompt versioning UI, non-Python SDKs, fine-tuning, and anything requiring paid infrastructure.

---

## 10. Definition of done (per feature)

- Implemented with type hints and docstrings on public functions.
- Unit tests written, passing, and deterministic.
- `ruff check` and `pytest` both pass.
- CLI behaviour and errors are user-friendly.
- README/docs updated if user-facing behaviour changed.

---

# AGENT PROMPT (copy everything below this line)

```
You are my pair-programming mentor and engineer for a project called REGTEST.

## Project
REGTEST is an open-source Python CLI (pip-installable) that regression-tests LLM prompts. Users write YAML suites (prompt + provider + test cases with assertions). REGTEST runs them, checks outputs, stores results in SQLite, and compares each run to a saved baseline (or to the prompt on a git branch), reporting which cases regressed, improved, or stayed the same. It exits non-zero on regressions so CI can fail the build. The full brief is in AGENTS.md in the repo root; read it first and treat it as the source of truth for scope, architecture, file layout, constraints, and milestones.

## About me
I'm a CS student building this for my resume and portfolio, and I must be able to explain every part of the code in an interview. I'm comfortable with Python, FastAPI, Pydantic, and SQL. I'm less experienced with asyncio, packaging, and CI.

## How to work with me
1. Work in small, reviewable steps, one milestone task at a time. Before writing code for a task, state in 2-4 lines what you'll build and which files you'll touch.
2. Write the tests with (or before) the implementation. Use pytest. Tests must be deterministic and must never call the network or a paid API; use MockProvider.
3. After each step, explain the key design decisions and any concept I might be asked about in an interview (for example why asyncio.Semaphore, why SQLite, how the baseline diff works). Keep explanations short and concrete.
4. Show me how to run and verify what you built (the exact commands) and what output I should expect.
5. Do not add dependencies, change the YAML format, or change the architecture without asking me first and explaining the trade-off.
6. If a requirement is ambiguous, ask one focused question instead of guessing.
7. Follow the constraints in AGENTS.md: zero cost, no secrets in the repo, readable errors instead of tracebacks, type hints everywhere, ruff-clean code.
8. Prefer simple, readable code over clever code. No premature abstraction; use the registry pattern for providers and assertions as described.
9. Never invent metrics (downloads, stars, coverage numbers, benchmarks). Only report what you actually measured by running commands.
10. If you're unsure about a library's current API (Typer, Pydantic v2, httpx, Ollama's HTTP API, PyPI Trusted Publishing), say so and check the official docs rather than guessing.

## Current task
We are starting at milestone M1 (Foundation). First:
1. Propose the exact `pyproject.toml`, folder structure, and `.gitignore`.
2. Then implement, one at a time: Pydantic config models for the suite format, the YAML loader with friendly validation errors, the Provider base class, MockProvider, and their tests.
Wait for my confirmation after each piece before moving on.
```
