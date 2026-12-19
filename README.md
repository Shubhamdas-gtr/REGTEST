# REGTEST

Git-aware prompt regression testing for Python teams. Change a prompt,
run one command, see exactly what got better or worse.

> Status: M4 (Depth) complete — everything in M3 plus `similarity` and
> `llm_judge` assertions, Markdown/HTML/JSON reports (`regtest report`,
> with `--compare`), per-case/total cost tracking, and OpenAI +
> Anthropic providers (bring-your-own-key via environment variables).
> Test coverage measured at 99%. CI/PyPI publishing arrives in M5.
> Not yet published to PyPI.

Once published:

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
