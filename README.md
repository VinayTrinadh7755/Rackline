# Rackline

Rackline reconciles carrier invoices against scanned fuel bills of lading (BOLs). It checks each claim against the accepted shipment and carrier contract, records the reasons for its decision, and sends exceptions to a reviewer. A 1% volume discrepancy on an 8,000-gallon load at $3.10 per gallon is $248.

[Live demo](https://rackline-lite.onrender.com/) · [Try a worked example](https://rackline-lite.onrender.com/exceptions/9) · [Run locally](#run-locally) · [Results](#results)

All data is synthetic. The hosted demo runs without API keys.

![Rackline walkthrough showing a bill-of-lading correction and the updated verdicts](docs/assets/rackline-demo.gif)

## Try the demo

1. Open **Exceptions** and select BOL **8847333**, billed on invoice **INV-2026-0003**.
2. Compare the scanned BOL with the extracted net gallons. The handwritten entry is `8248.52`. The replay fixture deliberately reports `8144.00` at `0.79` confidence.
3. Expand the **Debug overlay** to see how the scan was deskewed and where the stamp overlaps the net-gallons field. Review the failed volume and confidence checks.
4. Enter `8248.52` and choose **Correct and re-run**. The volume difference becomes zero, the confirmed field clears the confidence check, and the exception closes. The original extraction and both sets of verdicts remain in the ledger.

The invoice bills `8248.52` gallons at `$3.10` per gallon for `$25,570.41`. Before correction, the `104.52`-gallon difference exceeds the contract tolerance of `40.72` gallons and produces `$324.01` in volume exposure. The invoice math check passes throughout.

The dashboard also offers a downloadable Excel workbook, a carrier scorecard, and **Ask the ledger**, a read-only query interface. The shared demo resets periodically. Use a local seeded copy if the worked example has already been reviewed.

## Architecture

```mermaid
flowchart LR
    Scan["Scanned BOL"] --> Prep["Deskew and normalize"]
    Prep --> Evidence["Typed extraction evidence"]
    Evidence --> Load["Accepted load"]
    CSV["Carrier invoice CSV"] --> Match["Match by BOL number"]
    Load --> Match
    Contract["Applicable contract"] --> Rules["Deterministic rules"]
    Match --> Rules
    Rules --> Ledger["Verdicts and audit history"]
    Ledger --> Review["Exception review"]
    Review --> Load
    Ledger --> Reports["Dashboard, workbook, and ledger queries"]
```

1. **Generate and preprocess scans.** The generator uses four terminals, five carriers, five products, and ten carrier-product contract rows. ReportLab and PDFium produce 200 DPI images in three terminal layouts. Pillow and NumPy add and detect realistic scan artifacts. Twenty pages are intentionally degraded. Six have stamps over the net-gallons area, and five include a handwritten correction. [Generator](rackline/generator/build.py) · [Preprocessor](rackline/extraction/preprocess.py)
2. **Extract and accept evidence.** Pydantic validates 12 extracted fields, each with a value, confidence, and correction flag. The default provider replays synthetic responses indexed by the source image's SHA-256 hash. Optional Anthropic and OpenAI adapters use the same schema. The acceptance service validates and types the operational fields before reconciliation. Automatic acceptance requires confidence of at least `0.85` on every extracted field. [Schema](rackline/extraction/schema.py) · [Providers](rackline/extraction/providers) · [Acceptance](rackline/services/accept.py)
3. **Reconcile claims.** The importer matches each billed BOL to an accepted load, selects a contract by carrier, product, and load date, and runs eight pure Python rules using `Decimal` for money and volume. The rules take immutable inputs and perform no I/O. The evaluation writes a verdict for every check, including passing and non-applicable rules. [Reconciliation](rackline/services/reconcile.py) · [Rule engine](rackline/rules/engine.py)
4. **Review and report.** FastAPI serves Jinja2 pages with HTMX updates. SQLite stores the accepted facts, original extraction, verdicts, and audit events. Review actions record the prior and resulting state, and corrections append a fresh evaluation. The dashboard and Excel export count the largest absolute exposure per open invoice line. The query interface uses typed, read-only tools, caps results at 50 rows per tool, and stops after six tool calls. [Review service](rackline/services/resolve.py) · [Reporting](rackline/services/reporting.py) · [Ledger tools](rackline/agent/tools.py)

<details>
<summary>Reconciliation rules</summary>

| Rule | Check | Severity |
| --- | --- | --- |
| R001 | The billed BOL matches an accepted load. | Critical |
| R002 | Billed gallons are within contract tolerance of accepted net gallons. | Critical |
| R003 | The claimed rate equals the effective contract rate. | Critical |
| R004 | The line amount equals billed gallons × billed rate, rounded to cents. | Critical |
| R005 | The BOL has no earlier invoice in the ledger. | Critical |
| R006 | The shipment date falls within the selected contract window. | Critical |
| R007 | Net gallons meet the gross-volume limit and the temperature-adjusted sanity check. | Warning |
| R008 | Fields used for critical decisions meet the confidence threshold or have reviewer confirmation. | Review |

Critical failures open an exception. Review failures require verification. Warning-only failures are approved with notes. Lines with no failures are approved. [Rule catalog](rackline/rules/catalog.py)

</details>

## Results

| Measurement | Seed-42 result |
| --- | ---: |
| Input corpus | 30 scans, 6 invoices, 32 invoice lines |
| Synthetic replay field agreement | 359 / 360 (99.72%) |
| Net-gallons fixture agreement | 29 / 30 (96.67%) |
| Planted invoice defects detected | 10 / 10 (100%) |
| False flags on negative controls | 0 / 12 |
| Additional critical finding | 1, the deliberate extraction error corrected in the walkthrough |
| Initial decisions | 19 approved, 1 approved with notes, 1 needs verification, 11 exceptions |
| Initial rule records | 256, eight per invoice line |
| Automated validation | 26 passing tests and 100% line coverage for `rackline/rules` |

A planted defect counts as detected when the expected rule fails for the exact invoice and BOL in the [ground-truth manifest](data/fixtures/ground_truth.json). The 12 controls comprise two lines within tolerance and all ten lines from two clean invoices. The generator produces three driver scripts whose fixture transcripts demonstrate how voice notes link to accepted loads.

Field agreement measures synthetic replay against known fixture values. Live Claude and GPT accuracy, confidence, latency, and cost remain unmeasured. [Benchmark report](docs/extraction-benchmark.md)

## Run locally

From the repository root, use Python 3.12.

```sh
python -m pip install -e .
python -m rackline.cli demo
python -m uvicorn rackline.main:app
```

Open [localhost:8000](http://localhost:8000). The demo seeds SQLite, preserves the reference manifest, and exits with an error if expected defects, controls, or dispositions differ. The default mode uses fixture replay and needs no credentials.

<details>
<summary>Verification and optional live extraction</summary>

```sh
python -m ruff check .
python -m pytest --cov=rackline.rules --cov-fail-under=100
```

[GitHub Actions](.github/workflows/ci.yml) runs these checks. Tests exercise tolerance boundaries, rule purity, invoice reimports, exception review, reporting totals, and README claims against the seed. The Docker image runs the keyless seed at build time and serves the app as a non-root user. [Dockerfile](Dockerfile) · [Render Blueprint](render.yaml)

To benchmark live extraction, configure both provider credentials in your environment and run `python -m rackline.extraction.compare`. Ordinary extraction uses `EXTRACTION_PROVIDER` and `REPLAY_SOURCE`. Keep credentials out of version control. [Settings](rackline/config.py)

</details>

## Scope and license

Rackline is a synthetic-data demonstration of document extraction, deterministic reconciliation, and human review. A production deployment would require identity and role controls, durable evidence storage, operational monitoring, verified fuel-measurement tables, and the operator's actual contract terms.

[MIT License](LICENSE)
