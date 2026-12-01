# Model requests: provenance, recording and replay

Every model request goes through the `research/` package (see [Architecture](ARCHITECTURE.md#model-access-research)). This page covers what is recorded about each request and how to record and replay them.

## Provenance

Every model-generated draft and eval brief stores `generation_meta`: the code version, plus, for each provider request, its purpose, model, reasoning setting, and SHA-256 hashes of the prompt, the full request, and the response. Set `ALIGNTRACE_CODE_VERSION` where the deployment has no Git checkout.

## Record and replay

Set `ALIGNTRACE_LLM_MODE=record` and `ALIGNTRACE_LLM_CASSETTE=path/to/run.jsonl` to append each model request and article fetch, with its response or error, to that file.

With `ALIGNTRACE_LLM_MODE=replay`, the same requests are answered from the file in recorded order without a provider key or network access. A request that is not in the recording fails instead of calling the provider, so a replay against the same workbook revision and code reproduces the same draft ID. Any change to the prompt, schema, model, or inputs needs a new recording.

```sh
ALIGNTRACE_LLM_MODE=record ALIGNTRACE_LLM_CASSETTE=runs/renewal.jsonl .venv/bin/python app.py ideate < briefs.jsonl
ALIGNTRACE_LLM_MODE=replay ALIGNTRACE_LLM_CASSETTE=runs/renewal.jsonl .venv/bin/python app.py ideate < briefs.jsonl
```

Recording appends, so start from a new file and record from a single process. Recordings contain request inputs; keep those made from private workspace content out of Git.

## Where the code lives

The model code lives in `research/`: `client` (provider transport), `cassette`, `provenance`, `prompts`, `schemas` (response validation), `tools`, and `pipelines`. The incident analyses are in `incidents`, `profile`, `classification` and `classification_judge`.
