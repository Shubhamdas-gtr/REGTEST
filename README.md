# REGTEST

Git-aware prompt regression testing for Python teams. Change a prompt,
run one command, see exactly what got better or worse.

> Status: M3 (Baselines) complete — everything in M2 plus SQLite run
> storage (`.regtest/regtest.db`), `--save-baseline`, `regtest compare`
> against the saved baseline (regressed/improved/changed/unchanged),
> and a provider response cache. Similarity/`llm_judge` assertions,
> reports, and cloud providers arrive in M4.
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
```

Runs are stored in `.regtest/regtest.db` (use `--db-path` to override).
Identical requests are served from the response cache on `run`;
`compare` always executes fresh. On `compare`, exit `1` means at
least one case regressed versus the baseline.

Exit codes: `0` all passed · `1` assertion failures · `2` config/usage
error · `3` provider error.

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest tests/ -q
.\.venv\Scripts\python -m ruff check src tests
```

(No venv activation needed when calling `.\.venv\Scripts\python` directly.)
