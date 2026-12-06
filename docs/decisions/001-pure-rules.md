# ADR 001 · Pure reconciliation rules

**Decision** Use frozen facts and deterministic Decimal arithmetic in an I/O-free Python package. Register each rule with its business purpose and enforce the boundary with an AST import allowlist.

**Consequence** The same ledger inputs produce the same verdicts. Services own matching, database access, and human corrections. Each re-run appends a fresh evaluation.
