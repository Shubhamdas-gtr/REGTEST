# REGTEST

Git-aware prompt regression testing for Python teams. Change a prompt,
run one command, see exactly what got better or worse.

![REGTEST terminal demo: saving a baseline, then comparing against main after a breaking change](docs/assets/demo.gif)

> Status: **M6 (Polish) code complete** — git-aware
> `compare --against <ref>`, a PR regression-comment workflow (dogfooded
> on this repo), a pytest plugin, MkDocs documentation, and a terminal
> demo GIF. The next release (`0.2.0`) ships these features and
> refreshes the PyPI page; until then PyPI serves `0.1.0` (M5) and this
> README describes the upcoming release. Docs:
> https://shubhamdas-gtr.github.io/REGTEST/

## Install

```bash
pip install promptgress
regtest run suite.yaml
```

## Usage (from source)

```powershell
.\.venv\Scripts\regtest providers
.\.venv\Scripts\regtest run examples\summarizer.yaml
.\.venv\Scripts\regtest run examples\summarizer.yaml --max-concurrency 2

# Save the current run as the suite's baseline, then compare later runs:
.\.venv\Scripts\regtest run examples\summarizer.yaml --save-baseline
.\.venv\Scripts\regtest compare examples\summarizer.yaml
# Or compare against the suite as of a git ref (no baseline needed):
.\.venv\Scripts\regtest compare examples\summarizer.yaml --against main

# Render the latest saved run (or its baseline comparison) as a report:
.\.venv\Scripts\regtest report
.\.venv\Scripts\regtest report --format html --output report.html
.\.venv\Scripts\regtest report --compare --format json
```

Runs are stored in `.regtest/regtest.db` (use `--db-path` to override).
Identical requests are served from the response cache on `run`;
`compare` always executes fresh. On `compare`, exit `1` means at
least one case regressed versus the baseline.

Providers: `mock/echo` (offline fake), `ollama/<model>` (local),
`openai/<model>` and `anthropic/<model>` (your own API keys via the
`OPENAI_API_KEY` / `ANTHROPIC_API_KEY` environment variables — never
in suite files). Cloud providers report token counts; their cost
stays "unknown" rather than using invented pricing. The `similarity`
assertion needs the optional extra: `pip install promptgress[similarity]`.

Exit codes: `0` all passed · `1` assertion failures · `2` config/usage
error · `3` provider error.

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest tests/ -q
.\.venv\Scripts\python -m pytest tests/ -q --cov=promptgress --cov-report=term
.\.venv\Scripts\python -m ruff check src tests
```

(No venv activation needed when calling `.\.venv\Scripts\python` directly.)
