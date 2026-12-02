PYTHON ?= python3
VENV ?= .venv
BIN = $(VENV)/bin

# Export the variables in .env, if present, to the command that follows.
LOAD_ENV = set -a; if [ -f .env ]; then . ./.env; fi; set +a;

.PHONY: install run backup test test-all lint import-workbook profile-incidents

# ensurepip adds pip to virtualenvs created without it (for example by uv).
install: $(BIN)/python
	$(BIN)/python -m ensurepip --upgrade
	$(BIN)/python -m pip install -r requirements-dev.txt

$(BIN)/python:
	$(PYTHON) -m venv $(VENV)

# Every start backs up the database first, so research survives code updates and mistakes.
run: backup
	$(LOAD_ENV) $(BIN)/gunicorn --bind 127.0.0.1:8000 --workers 2 --threads 4 --timeout 300 'app:app'

backup:
	$(LOAD_ENV) $(BIN)/python app.py backup

test:
	$(BIN)/python -m unittest discover -s tests -v

test-all:
	$(BIN)/python -m pytest

lint:
	$(BIN)/ruff check .

import-workbook:
	$(LOAD_ENV) $(BIN)/python app.py import-workbook

profile-incidents:
	$(LOAD_ENV) $(BIN)/python app.py profile-incidents
