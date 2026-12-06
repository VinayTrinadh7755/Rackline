PYTHON ?= python

.PHONY: run test lint seed
run:
	$(PYTHON) -m uvicorn rackline.main:app
test:
	$(PYTHON) -m pytest
lint:
	$(PYTHON) -m ruff check .
seed:
	$(PYTHON) -m rackline.cli demo
