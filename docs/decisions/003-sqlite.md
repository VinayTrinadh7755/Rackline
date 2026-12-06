# ADR 003 · SQLite demo ledger

**Decision** Run the application and its relational ledger in one process using SQLite and SQLAlchemy 2.0.

**Consequence** A clean checkout needs no database server. Invoice imports and exception resolutions are transactional. A multi-worker production system would move to managed PostgreSQL and add migrations and durable document storage.
