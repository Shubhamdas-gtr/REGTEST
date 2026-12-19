# Architecture

## The problem

Prompt edits fail silently: the model still returns fluent text, just the
wrong text. Manual re-checking doesn't scale, and a single green/red run
can't say whether a change made things *worse*. REGTEST automates both
checks and baseline diffing, with exit codes CI can gate on.

## Flow

```text
CLI (Typer)
  -> load_suite (Pydantic validation, friendly SuiteError)
  -> resolve + render prompt per test case
  -> provider via registry (mock / Ollama / OpenAI / Anthropic)
       optional response-cache lookup on `run`
  -> assertions via registry (8 check types)
  -> SuiteRunResult
       -> SQLite store (history + baselines, .regtest/regtest.db)
       -> terminal / Markdown / HTML / JSON reporters
  -> compare_runs vs stored baseline or vs a git ref
```

## Key modules

| Module | Responsibility |
|---|---|
| `cli.py` | Commands `run`, `compare`, `report`, `providers`; exit-code mapping |
| `config.py` | Suite models + YAML loader (also parses in-memory text for git refs) |
| `runner.py` | Prompt resolution/rendering, bounded-concurrency execution |
| `gitutil.py` | `git show <ref>:<path>` reads + repo-root discovery (no shell, no checkout) |
| `store.py` | SQLite schema/migrations, run/baseline/cache persistence |
| `compare.py` | Pure per-case diff classification |
| `cache.py` | Canonical SHA-256 cache keys over prompt+provider+model+params |
| `providers/` | ABC + registry; Mock, Ollama, OpenAI, Anthropic adapters (raw httpx) |
| `assertions/` | ABC + registry; contains/regex/length/JSON/similarity/llm_judge |
| `reporters/` | Terminal, Markdown, HTML, JSON renderers over the same data |
| `pytest_plugin.py` | `regtest_suite`/`regtest_provider`/`regtest_store` fixtures |

## Design decisions

- **Registries everywhere.** Providers and assertions are name → class
  registries with a factory (`get_provider(suite)`). Adapters register
  explicitly — no circular imports, no import side effects.
- **Async core, sync CLI.** Providers/assertions are `async` (the judge
  needs model calls); the CLI bridges with `asyncio.run`. Case execution
  is bounded by `asyncio.Semaphore` and results keep suite order.
- **Deterministic by default.** The mock provider is exact (prompt echoed),
  tests mock every network/model boundary, and comparisons key on test ids —
  so CI results are reproducible and free.
- **Unknown is not zero.** Token counts and cloud costs propagate as
  `None`/"unknown" when a provider can't report them; totals never sum
  partial data.
- **Errors by exit code.** Config → 2, provider/runtime → 3, assertions/
  regressions → 1, success → 0. Expected failures print readable messages
  to stderr, never tracebacks.
- **SQLite via stdlib only**, with transactional run saves and a
  `PRAGMA table_info` migration when columns are added — local-first, no
  server to administer.
- **Secrets via environment only.** Keys are read at provider
  construction (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`), sent solely as
  auth headers, and excluded from error messages by construction.
