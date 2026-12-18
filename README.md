# REGTEST

Git-aware prompt regression testing for Python teams. Change a prompt,
run one command, see exactly what got better or worse.

> Status: M1 (Foundation) complete — suite config models, YAML loader,
> provider base, `MockProvider`, `OllamaProvider`, and provider registry,
> all covered by tests. The async runner and CLI arrive in M2.
> Not yet published to PyPI.

```bash
pip install promptgress
regtest run suite.yaml
```

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest tests/ -q
.\.venv\Scripts\python -m ruff check src tests
```

(No venv activation needed when calling `.\.venv\Scripts\python` directly.)
