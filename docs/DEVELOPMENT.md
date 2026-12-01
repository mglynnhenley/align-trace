# Development

Tests, linting and continuous integration. For setup, see the [README](../README.md#quick-start).

## Make targets

| Target | Runs |
|---|---|
| `make install` | Creates `.venv` and installs `requirements-dev.txt` (the app requirements plus pytest and ruff). |
| `make run` | The server, with `.env` loaded. See [Deployment](DEPLOYMENT.md#serve-the-app). |
| `make test` | The workflow tests: `.venv/bin/python -m unittest discover -s tests -v`. |
| `make test-all` | `pytest` over the paths set in `pyproject.toml`: `tests/` plus the taxonomy build and Vals evaluation tests. |
| `make lint` | `ruff check .` (Pyflakes and import-sorting rules, configured in `pyproject.toml`). |
| `make import-workbook` | `app.py import-workbook`, with `.env` loaded. |
| `make profile-incidents` | `app.py profile-incidents`, with `.env` loaded. See [Processing incidents](PROCESSING.md#profile-every-unprofiled-incident). |

## Tests

The test suite needs no credentials or network access. To run a single file with pytest, for example `.venv/bin/python -m pytest tests/test_workflow.py`, or without the dev requirements installed, `uv run --with pytest pytest tests/test_workflow.py`.

The taxonomy data has its own tests and reproduction commands; see the [Vals evaluation protocol](../taxonomy/alignment_incidents/vals_evaluation/PROTOCOL.md) and the [external catalogs README](../taxonomy/alignment_incidents/external/README.md).

## Continuous integration

GitHub Actions (`.github/workflows/tests.yml`) runs on pull requests and on pushes to `main`. It installs `requirements-dev.txt`, runs the workflow tests, and then runs the taxonomy tests with pytest.
