# Rackline - Agent Working Agreement

Rackline is an internal tool for a fuel logistics company. It reads scanned Bills of
Lading with a vision model and reconciles them against carrier invoices using a
deterministic rules engine. Only exceptions reach a human.

## The rule that cannot be broken
The rackline/rules/ package is PURE. It must not import any AI client, HTTP library,
database session, filesystem module, or anything that does I/O. It takes frozen
dataclasses in and returns verdicts out. A test enforces this by walking the AST.
Never weaken that test. AI extracts; rules decide.

## Stack (fixed, do not substitute)
FastAPI, Jinja2, HTMX, Tailwind via CDN, SQLAlchemy 2.0 over SQLite, ReportLab,
Pillow, NumPy, anthropic and openai SDKs, openpyxl, pytest, hypothesis, ruff.
No Docker for development. No Celery, no Redis, no Alembic, no separate frontend build.

## Conventions
- Money and gallons are Decimal, never float. Timestamps are timezone-aware UTC.
- Business logic never lives in a route handler. Routes call services.
- Config via pydantic-settings. Secrets only from env, never committed.
- Every rule has a code, a docstring stating the BUSINESS reason, and tests covering
  pass, fail and the exact boundary.

## When uncertain
Ask before inventing business logic or changing the schema. State the ambiguity and
propose two options rather than guessing.

## Out of scope
Auth, multi-tenancy, real EDI, payment execution, cloud infrastructure.
