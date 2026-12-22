.PHONY: setup test api demo web build types

PY := .venv/bin/python

setup:
	cd backend && python3 -m venv .venv && $(PY) -m pip install -r requirements.lock -e .
	cd frontend && npm ci

test:
	cd backend && $(PY) -m ruff check . && $(PY) -m mypy && $(PY) -m pytest
	cd frontend && npm run lint && npm test && npm run build

api:
	cd backend && $(PY) -m host.api

demo:
	cd backend && $(PY) -m host.demo

web:
	cd frontend && npm run dev

build:
	cd frontend && npm run build

# After any change to the API: refresh the frontend's types.
types:
	cd backend && $(PY) -m host.export_openapi ../frontend/openapi.json
	cd frontend && npm run gen:api
