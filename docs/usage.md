# Usage

## Suite files

A suite is a YAML file describing one prompt and its test cases:

```yaml
name: summarizer
provider: ollama/llama3.2:3b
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
```

Rules enforced at load time: `provider` must be `<provider>/<model>`;
exactly one of `prompt`/`prompt_file`; test ids unique; unknown fields
rejected. `prompt_file` paths resolve relative to the suite file.

## Commands

```bash
regtest run suite.yaml                 # execute + terminal table, saves history
regtest run suite.yaml --save-baseline # also flag this run as the baseline
regtest compare suite.yaml             # run fresh, diff vs stored baseline
regtest compare suite.yaml --against main   # diff vs suite as of a git ref
regtest report                         # latest run as Markdown (stdout)
regtest report --format json --output report.json
regtest report --compare --format html --output report.html
regtest providers                      # list registered providers
```

Common options: `--max-concurrency N` (default 5), `--db-path PATH`
(default `.regtest/regtest.db`).

Exit codes: `0` passed/no regressions · `1` assertion failures or
regressions · `2` config/usage · `3` provider/runtime.

## Providers and API keys

You choose the provider per suite; REGTEST never picks for you and ships
no model weights.

| Provider | Needs |
|---|---|
| `mock/echo` | Nothing — deterministic fake, ideal for tests/CI |
| `ollama/<model>` | Local Ollama server with the model pulled |
| `openai/<model>` | Your `OPENAI_API_KEY` environment variable |
| `anthropic/<model>` | Your `ANTHROPIC_API_KEY` environment variable |

Keys are read from the environment at runtime — never from suite files,
never logged. `.env` files are not loaded automatically.

## Assertions

| Assertion | Rule |
|---|---|
| `contains` / `not_contains` | Exact substring present/absent (`value`) |
| `regex` | `value` pattern matches anywhere (`re.search`) |
| `max_length` | Output length in characters <= `value` |
| `json_valid` | Output parses as JSON |
| `json_schema` | Parsed output validates against `schema` |
| `similarity` | Cosine similarity to `value` text >= `threshold` (default 0.8); needs `promptgress[similarity]` |
| `llm_judge` | Judge model scores output vs `criteria` >= `threshold` (default 0.7) |

A test case passes only if **all** its assertions pass. Malformed
assertions (bad types, invalid regex/schema, unparseable judge replies)
fail with an explanatory detail instead of crashing the run.

## Baselines and compare

`--save-baseline` flags the current run as the suite's baseline. Later,
`regtest compare` executes the suite fresh (bypassing the response cache)
and classifies each case:

- **regressed** — passed in baseline, fails now (exit 1)
- **improved** — failed in baseline, passes now
- **changed** — same verdict, different output or assertion scores
- **unchanged** — identical outcome
- **added / removed** — present on only one side

With `--against <ref>`, the baseline side is the suite and prompt *as of
that git ref*, executed fresh — no database involved.

## Cache and storage

Identical `run` requests (rendered prompt + provider/model/params) are
served from the SQLite response cache, so repeat runs are free and
instant. Runs, results, and assertion outcomes persist in
`.regtest/regtest.db` for reporting and later comparisons.

## Pytest plugin

Installing `promptgress` also registers pytest fixtures:

```python
@pytest.mark.parametrize("regtest_suite", ["suite.yaml"], indirect=True)
def test_prompt(regtest_suite, regtest_provider):
    ...
```

`--regtest-db-path PATH` controls where the `regtest_store` fixture's
database lives.
