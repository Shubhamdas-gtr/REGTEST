# Development

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

Calling `.\.venv\Scripts\python` directly avoids venv activation.

## Test and lint

```powershell
.\.venv\Scripts\python -m pytest tests/ -q
.\.venv\Scripts\python -m pytest tests/ -q --cov=promptgress --cov-report=term
.\.venv\Scripts\python -m ruff check src tests
.\.venv\Scripts\python -m ruff format --check src tests
```

The suite is deterministic and offline: mock provider, fake
embedders/judges, mocked `httpx` transports, temporary git repos and
databases. No test needs an API key or a running Ollama server.

CI runs the same commands on GitHub Actions (lint job plus a
Python 3.10/3.12/3.14 test matrix).

## A quick manual smoke test

```powershell
.\.venv\Scripts\regtest providers
.\.venv\Scripts\regtest run examples\summarizer.yaml --save-baseline
.\.venv\Scripts\regtest compare examples\summarizer.yaml --against main
```

## Docs

```powershell
.\.venv\Scripts\python -m pip install -e ".[docs]"
.\.venv\Scripts\python -m mkdocs build --strict
.\.venv\Scripts\python -m mkdocs serve
```

## Releasing

Releases are published from GitHub Releases via trusted publishing
(no stored PyPI tokens): the `publish.yml` workflow builds the
sdist/wheel, and the `pypi` environment job uploads them after manual
approval. TestPyPI rehearsals run the same workflow with the
`testpypi` target. Version lives in `pyproject.toml`; the GitHub
Release tag must match it (e.g. `v0.1.0`).
