# ADR 002 · Extraction replay

**Decision** Give live providers and replay the same typed interface. Store responses by source-image hash and provider. Use labeled synthetic cassettes for a zero-credential demo and keep genuine recordings separate.

**Consequence** An auditor can inspect the evidence a run received. A changed scan requires a new live recording. Synthetic fixtures can be regenerated for the demo on different rasterizer platforms.
