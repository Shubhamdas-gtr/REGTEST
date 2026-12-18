# REGTEST

Git-aware prompt regression testing for Python teams. Change a prompt,
run one command, see exactly what got better or worse.

> Status: M2 (Run) complete — suite config/YAML loader, `MockProvider` +
> `OllamaProvider`, assertions (`contains`, `not_contains`, `regex`,
> `max_length`, `json_valid`, `json_schema`), async runner with bounded
> concurrency, and the `regtest run` CLI with Rich table + exit codes.
> Baselines, comparison, and SQLite storage arrive in M3.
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
```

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
