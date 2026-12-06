Rackline reconciles carrier invoices against scanned fuel bills of lading and routes discrepancies to an operations reviewer.

![15-second Rackline walkthrough of a stamped BOL correction](docs/assets/rackline-demo.gif)

**Live demo** · [Open Rackline](https://rackline-lite.onrender.com/). All data is synthetic.

[The problem](#the-problem) · [Architecture](#architecture) · [Results](#results) · [Implementation walkthrough](#how-i-built-it) · [Run locally](#run-it-locally) · [Production considerations](#production-considerations)

## The problem

Terminal operators issue delivery paperwork that often reaches accounts payable as a scan, while carriers submit structured invoice files. A 1% variance on an 8,000-gallon load at $3.10 per gallon is $248 per load. Reviewers need to find those discrepancies while keeping routine invoices moving.

## Architecture

A **bill of lading (BOL)** records the fuel load at the terminal. A **carrier invoice** states what the carrier is billing. A **contract** supplies the applicable rate and volume tolerance. Rackline keeps all three inputs attributable, then records the comparison at the invoice-line level.

```mermaid
flowchart LR
    Scan["BOL scan"] --> Prep["Deskew and normalize"]
    Prep --> Provider["Vision provider or replay"]
    Provider --> Evidence["Typed extraction evidence"]
    Evidence --> Accept["Accept load"]
    Accept --> Load["Accepted load"]
    CSV["Carrier invoice CSV"] --> Import["Validate invoice"]
    Import --> Match["Match on BOL number"]
    Load --> Match
    Contract["Carrier and product contract"] --> Context["Build rule context"]
    Match --> Context
    Context --> Rules["Evaluate eight rules"]
    Rules --> Ledger["Save verdicts and disposition"]
    Ledger --> Review["Open exception"]
    Review --> Edit["Confirm evidence or correct load"]
    Edit --> Context
    Ledger --> Reports["Dashboard, Excel, and read-only queries"]
```

The extraction layer records what the scan appears to say, including missing values and uncertain handwriting. The acceptance layer turns that evidence into typed load facts. The rules engine receives those facts, the carrier claim, and the contract. It can evaluate the same input again without a database, a network request, or a model. The database and web layers handle persistence, presentation, and reviewer actions.

| Layer | Implementation | Responsibility |
| --- | --- | --- |
| Runtime and configuration | Python 3.12, FastAPI, Uvicorn, Pydantic Settings | App startup, environment-based settings, routes, health checks |
| Web interface | Jinja2, HTMX, local CSS and JavaScript | Server-rendered pages, scan overlays, queue filters, and partial review updates |
| Storage | SQLAlchemy 2.0 and SQLite | Reference data, extracted evidence, accepted loads, invoices, verdicts, and audit events |
| Synthetic documents | ReportLab, PDFium, Pillow, NumPy | Repeatable fuel tickets, scan degradation, invoices, and ground truth |
| Extraction | Pydantic schemas, Anthropic and OpenAI SDKs, JSON replay | A shared evidence contract for three interchangeable providers |
| Reconciliation | Pure Python, frozen dataclasses, Decimal | Eight deterministic checks and a line disposition |
| Reporting | SQLAlchemy queries and openpyxl | Shared dashboard, agent query, and Excel reporting logic |
| Quality and deployment | Ruff, pytest, Hypothesis, GitHub Actions, Docker, Render | Boundary checks, seeded acceptance tests, and a keyless hosted demo |

### Repository map

| Area | Start here |
| --- | --- |
| Application entry points | [FastAPI app](rackline/main.py), [CLI](rackline/cli.py), [settings](rackline/config.py) |
| Synthetic data and evidence | [Generator](rackline/generator/build.py), [scan renderer](rackline/generator/render.py), [fixture manifest](data/fixtures/ground_truth.json), [replay cassettes](data/cassettes) |
| Extraction | [Preprocessing](rackline/extraction/preprocess.py), [schema](rackline/extraction/schema.py), [providers](rackline/extraction/providers), [BOL prompt](rackline/extraction/prompts/bol.txt) |
| Type and storage boundaries | [SQLAlchemy models](rackline/models.py), [database sessions](rackline/db.py), [rule input types](rackline/rules/types.py) |
| Ledger workflow | [Ingest](rackline/services/pipeline.py), [accept](rackline/services/accept.py), [reconcile](rackline/services/reconcile.py), [resolve an exception](rackline/services/resolve.py) |
| UI, agent, and reporting | [Routes](rackline/routes/pages.py), [templates](rackline/templates), [agent service](rackline/agent/service.py), [reporting](rackline/services/reporting.py), [Excel export](rackline/services/export.py) |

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

The 12 controls comprise two billed lines just inside tolerance and ten lines across two entirely clean invoices. An invoice defect counts as detected when the expected rule fails for the exact invoice number and BOL in [ground truth](data/fixtures/ground_truth.json). Measurement uses the first verdict for each rule and the first reconciliation event per line. Later manual corrections can change the current ledger without changing the baseline evaluation.

The 359/360 figure measures agreement between **synthetic replay fixtures** and their known inputs. The fixtures have scripted confidences and one intentionally wrong net-gallons reading. Live Claude and GPT accuracy, confidence, latency, and cost remain unmeasured until the benchmark runs with both API credentials. [Benchmark report](docs/extraction-benchmark.md)

## How I built it

Codex wrote most of the code in checkpoints covering schema and health, rules, synthetic documents, extraction replay, reconciliation, UI and review, and packaging. Each checkpoint had its own acceptance check before integration. PDFium's page and bitmap objects needed explicit cleanup after rasterization. Windows Application Control blocked the SQLAlchemy wheel in the first environment, so the final install, seed, and browser checks ran under Ubuntu with Python 3.12.

### 1. Build a reproducible reconciliation dataset

The generator starts from CSV reference data for four terminals, five carriers, five products, and ten carrier-product contract rows. The contract fixtures represent different rates and tolerances, an in-period rate change, and an expired window. The seed fixes the generated load facts and variation so that a fixture can be reproduced from the same generator and rasterization environment. [Reference data and ground truth](data/fixtures)

For every BOL, the generator computes a gross volume and a temperature-adjusted net volume. ReportLab renders a single-page letter-size ticket with the BOL number, load date and time, terminal, carrier and SCAC, driver, truck, product, gallon totals, temperature, API gravity, and signatures. The renderer rotates through three terminal layouts so the fields appear in different positions. PDFium rasterizes the PDF to a 200 DPI PNG. Pillow and NumPy then introduce scan rotation, seeded noise, a faded scan band, a received stamp, and selected handwritten corrections. Twenty pages are intentionally degraded. Six have stamps over the net-gallons area, and five include a handwritten net-gallons correction. [Generator](rackline/generator/build.py) · [Renderer](rackline/generator/render.py)

The same load facts produce six invoice CSVs. The generator changes selected fields to create known reconciliation cases and recomputes the billed amount where required to isolate the intended defect. The 30 original shipment lines plus one repeated BOL and one fabricated BOL produce 32 billed lines.

| Planted defect | Count | Expected rule |
| --- | ---: | --- |
| Claimed quantity just outside tolerance | 3 | R002 |
| Superseded contract rate | 2 | R003 |
| Incorrect line extension | 2 | R004 |
| BOL presented on a later invoice | 1 | R005 |
| BOL with no accepted shipment | 1 | R001 |
| Shipment outside the contract window | 1 | R006 |

The manifest records the scan filename, SHA-256 digest, expected fields, handwriting and stamp metadata, planted defects, control lines, baseline disposition counts, and voice-script expectations. The generator writes scans, invoices, and voice scripts below `data/generated`. Those generated assets are ignored by Git. Source fixtures and the reference manifest are checked in. [Ground truth](data/fixtures/ground_truth.json)

### 2. Normalize the scan and produce review diagnostics

At ingest, Rackline hashes the **original file bytes** and looks for that document and provider source in the ledger. If it finds a matching extraction, it reuses the stored row. Otherwise it corrects EXIF orientation and creates three outputs from one preprocessing pass.

| Output | How it is made | Consumer |
| --- | --- | --- |
| Deskewed, normalized grayscale PNG | Test quarter-degree rotations between −3° and +3° on a downscaled image. Score them by the variance of dark-pixel row counts. Apply the best angle to the full image, then autocontrast and median-filter it. | Extraction provider |
| Diagnostics JSON | Divide the aligned image into tiles, flag dense or colored ink, and join neighboring tiles into candidate boxes. Record the correction angle and selected boxes. | Review route |
| Overlay PNG | Draw the candidate boxes on the aligned color image. | Browser scan toggle |

Dense-ink marks help a reviewer locate stamps and overwritten text. The heuristic can also pick up dark printed areas. In this pipeline the provider receives the normalized image, while the diagnostic overlay is kept for human inspection. Both diagnostic files are stored under `data/generated/debug` using the original document digest. [Preprocessing](rackline/extraction/preprocess.py) · [Ingest service](rackline/services/pipeline.py)

### 3. Validate evidence and support keyless or live extraction

`BOLExtraction` uses a strict Pydantic schema with 12 fields. It covers the BOL number, load date, terminal and carrier names, SCAC, driver and truck identifiers, product description, gross gallons, net gallons, temperature, and API gravity. Every field has a value, a confidence between zero and one, and a `was_corrected` flag. An unreadable field uses `null`, zero confidence, and a false correction flag. The schema validates finite decimal strings and parses dates. The BOL number remains a string so that leading zeroes can survive. [Evidence schema](rackline/extraction/schema.py) · [BOL prompt](rackline/extraction/prompts/bol.txt)

| Provider | How it returns evidence |
| --- | --- |
| `replay` | Looks up the original digest and selected replay source, checks the cassette identity, and validates the stored evidence with the same schema. |
| `anthropic` | Sends the normalized PNG and BOL prompt to Claude, requires a structured `extract_bol` tool result, validates it, and records the response. |
| `openai` | Sends the normalized PNG and prompt to the OpenAI Responses API, requests a typed `BOLExtraction` result, and records the response. |

A cassette is a JSON file in `data/cassettes`, named `<sha256>.<source>.json` for a scan. Live cassettes preserve the validated evidence, model identity, latency, and provider response, including usage when supplied. Synthetic cassettes carry explicit fixture provenance. Demo mode can recreate fixture cassettes when a different rasterizer produces a new image hash. A live recording is bound to the exact source hash saved with it. A missing cassette produces an error with the expected filename. [Provider interface](rackline/extraction/providers/base.py) · [Replay adapter](rackline/extraction/providers/replay_provider.py) · [Fixture preparation](rackline/extraction/fixtures.py)

### 4. Promote evidence to an accepted load

A `Document` represents the scanned item and its digest. An `Extraction` stores the provider result. `Load` stores the accepted operational facts used by rules and reports. This gives Rackline a place to retain model confidence, corrected-field flags, and original text while querying date, volume, product, and carrier values as structured facts.

The ingest service writes a document in `EXTRACTED` status and records the extraction. Acceptance resolves the SCAC or carrier code, product description or code, and terminal name or code to ledger records. It parses the load date and validates volume and temperature as decimal values. Acceptance with no named actor requires confidence of at least `0.85` for every extracted field. A named reviewer can accept lower-confidence evidence. Those lower values still reach the reconciliation engine and can trigger R008. The operation records `LOAD_ACCEPTED` in the audit log and marks the document `ACCEPTED`. Accepting the same document again returns its existing load. The seed uses a demo reviewer for intentionally uncertain fixtures so the verification path is reachable. [Acceptance service](rackline/services/accept.py) · [Demo staging](rackline/services/demo.py) · [Ledger models](rackline/models.py)

### 5. Match invoices and choose the applicable contract

The invoice input is structured CSV. `parse_invoice` checks the column names, requires at least one line, and verifies that all rows agree on the invoice number, carrier, and billing period. It validates the date range and checks decimal precision. Billed gallons and rate must be positive. The rate can carry up to six decimal places and the billed amount uses up to two. [Parser and reconciliation](rackline/services/reconcile.py)

```csv
invoice_number,carrier_code,period_start,period_end,bol_number,claimed_gallons,claimed_rate,claimed_amount
INV-2026-0003,BR,2026-11-01,2026-11-30,8847333,8248.52,3.1000,25570.41
```

`reconcile_invoice` resolves the carrier and saves the invoice and its lines in a transaction. Reimporting the same invoice number with identical contents returns the existing invoice. Reusing that number for different contents raises an error. SQLite write paths for the CLI, invoice seeding, and review use `BEGIN IMMEDIATE` so decisions involving current ledger state occur within a write transaction.

For each line, the service matches the BOL number to an accepted load. It selects a contract using the invoice carrier, the accepted load's product, and the load date. The date window is inclusive, and the newest applicable start date takes precedence. When no contract covers the date, the service can still present the closest available window to R006. R003 requires an effective contract. Duplicate detection checks whether the same BOL appears on a previously ingested invoice and uses invoice ID order during re-evaluations. The service then constructs an immutable `RuleContext` and calls the rules engine. [Reconciliation service](rackline/services/reconcile.py) · [Rule input types](rackline/rules/types.py)

### 6. Evaluate eight deterministic rules

The rule catalog registers each rule with a code, severity, title, and business explanation. `evaluate` runs all eight rules and returns each check's `PASS`, `FAIL`, or `NOT_APPLICABLE` status, plus expected and actual values, a delta when available, and a message. A check becomes not applicable when a prerequisite is missing. A missing load, for example, fails R001 and leaves the load-dependent checks without enough evidence. R004 can still verify the carrier's arithmetic.

| Rule | Severity | Actual decision logic |
| --- | --- | --- |
| R001 · BOL exists | Critical | The carrier's BOL must match an accepted load. |
| R002 · Volume tolerance | Critical | The accepted net volume must be positive and `abs(claimed − net) <= net × tolerance`. The exact boundary passes. |
| R003 · Rate match | Critical | The claimed rate must equal the carrier-product contract rate effective on the load date. |
| R004 · Line math | Critical | The claimed amount must equal the billed gallons multiplied by the billed rate and rounded to cents. |
| R005 · Duplicate BOL | Critical | The same BOL must have no earlier invoice in the ledger. |
| R006 · Contract window | Critical | The shipment must fall within the selected contract dates, including start and end dates. |
| R007 · Net/gross sanity | Warning | Net volume must be positive, at or below gross, and within 2% of the estimated temperature-adjusted volume. |
| R008 · Extraction confidence | Review | The BOL number, net gallons, load date, SCAC, and product description each need effective confidence of at least `0.85`. |

The fuel calculation estimates `gross × [1 − alpha × (temperature_F − 60)]`. The constants are `0.00070` for gasoline and `0.00045` for diesel-family products. The source documents the linear formula as a demo approximation to the petroleum measurement tables. The rules use `Decimal` for money and quantities. [Rule catalog](rackline/rules/catalog.py) · [Fuel correction](rackline/rules/correction.py)

Disposition follows the strongest failed check.

1. A critical failure yields `EXCEPTION`.
2. With critical checks clear, a review failure yields `NEEDS_VERIFICATION`.
3. With critical and review checks clear, a warning yields `APPROVED_WITH_NOTES`.
4. With no failures, the line is `APPROVED`.

Every evaluation appends eight `RuleResult` rows, including passing and not-applicable checks. A `RECONCILED` audit event records the previous and next disposition, load association, and ID range of that evaluation's verdicts. Critical and review dispositions open or reopen an exception. If a reevaluation clears the blocking conditions, the open exception is resolved. [Rules engine](rackline/rules/engine.py) · [Persistence and queue updates](rackline/services/reconcile.py)

### 7. Review and correct a line without rewriting history

The Exceptions view lists open items and filters them by failing rule or severity. The detail page places the original BOL beside the extracted fields, model confidences, handwriting markers, and current rule results. A toggle displays the overlay from preprocessing. The verdict panel shows the original comparison and any available delta. The `RULE` and `AI` badges help readers identify the evidence check while the disposition still comes from the rule engine. [Review routes](rackline/routes/pages.py) · [Review page](rackline/templates/review.html) · [Review panels](rackline/templates/review_panels.html)

A reviewer can manually approve or reject a line or choose **Correct and re-run**. The form sends the latest verdict ID as a revision and the route checks it inside the write transaction. A stale revision or already-closed exception returns HTTP 409. Invalid field edits return HTTP 400. The correction service validates edited ledger values, checks carrier name and SCAC for consistency when changed, and prevents reuse of another accepted load's BOL number.

A correction stores the before and after values in `LOAD_CORRECTED`, updates the accepted load where relevant, and re-evaluates the affected invoice lines. Confirming a field creates review evidence even when its value stays the same. When Rackline reconstructs evidence for a reevaluation, a confirmed field has effective confidence of `1.0`. Its original extraction value and model confidence remain available. Manual approve and reject actions record a separate review event without appending a fresh rule evaluation. [Resolution service](rackline/services/resolve.py) · [Evidence reconstruction](rackline/services/review_evidence.py)

HTMX swaps in the refreshed review panels after a submission, including the disposition and explanatory rows. The scan remains on the page. A successful ordinary form submission uses a redirect so that the workflow also works through standard navigation. [Review request handler](rackline/routes/pages.py) · [Browser handlers](rackline/static/rackline.js)

#### Worked example for BOL 8847333

1. Invoice `INV-2026-0003` bills `8248.52` net gallons at `$3.10` per gallon, for `$25,570.41`. The handwritten BOL also shows `8248.52`.
2. The replay fixture reports `8144.00` net gallons with `0.79` confidence to exercise the review workflow.
3. R002 compares the `104.52`-gallon difference with `40.72` gallons of tolerance, calculated as `8144.00 × 0.005`. Its gallon delta at the claimed rate is `$324.01`. R008 flags the net-gallons confidence. R004 passes because the invoice extension is correct.
4. Enter `8248.52` in **Net gallons** and click **Correct and re-run**. The new evaluation has zero volume difference, and the reviewer-confirmed field satisfies R008. Rackline changes the disposition to Approved and closes the exception.
5. The ledger retains both sets of verdicts and the original `8144.00` extraction. The correction event provides the before and after evidence.

[Try the live example](https://rackline-lite.onrender.com/exceptions/9) · [Walkthrough script](docs/demo-walkthrough.md)

### 8. Store evidence, decisions, and audit events

SQLAlchemy maps the ledger in [models.py](rackline/models.py). SQLite foreign keys are enabled on database connections and startup creates missing tables. Monetary and volume fields are mapped to numeric columns and used as `Decimal` in application logic. Audit timestamps use UTC-aware datetimes. Contract eligibility uses the accepted load's calendar date.

| Records | What they preserve |
| --- | --- |
| `Carrier`, `Terminal`, `Product`, `Contract` | Carrier identity and SCAC, terminal details, product attributes, and rate and tolerance windows |
| `Document` and `Extraction` | Document digest and filename plus provider, model, values, confidence metadata, and latency |
| `Load` | The accepted facts and identities a rule or report reads, with a link back to the extraction |
| `Invoice` and `InvoiceLine` | Invoice identity and billing period, billed gallons, rate, amount, optional matched load, and current disposition |
| `RuleResult` | Rule code, severity, result, expected and actual values, delta, and reason for each historical evaluation |
| `ExceptionItem` | Current review state, reviewer note, and resolution timestamp |
| `AuditEvent` | Actor, action, entity, before and after values, and event time |
| `VoiceNote` | Transcript, normalized intent, BOL number, and optional matched load |

The current disposition supports quick filtering and reporting. Review pages select the latest verdict for each rule, while earlier verdict rows remain in the ledger. The public demo periodically resets its disposable synthetic state so the walkthrough stays available. [Database setup](rackline/db.py) · [Current verdict selection](rackline/services/reconcile.py) · [Demo reset](rackline/services/demo.py)

### 9. Serve dashboard, Excel, and read-only ledger queries

The overview shows open exceptions, dollars at risk, the first-pass approval rate, and renewable net gallons. First-pass approval is based on each line's earliest reconciliation event and includes Approved with Notes. The carrier scorecard shows the current blocked-line share, mean absolute volume variance for matched loads, disputed dollars, and a volume-weighted carbon-intensity indicator. The demo's renewable category includes gallons of B20 blend. These blend gallons describe shipment volume. The scorecard's carbon-intensity indicator is the sum of net gallons times the product's configured carbon-intensity value. [Reporting formulas](rackline/services/reporting.py)

The queue and workbook compute dollars at risk once per line. They take the largest absolute exposure among that line's failed rules. R002 multiplies the gallon delta by the claimed rate. R003 multiplies the rate delta by claimed gallons. R004 uses the billed amount difference. Missing shipment evidence, duplicate billing, an invalid contract window, or insufficient extraction confidence can put the whole claim at risk. The Excel workbook has **Summary**, **Exceptions**, and **Carrier scorecard** sheets. It includes filters, number formats, and data bars for exception exposure. The payable column sums lines currently in passing dispositions. [Dollar exposure](rackline/services/reconcile.py) · [Workbook generation](rackline/services/export.py)

The **Ask the ledger** page runs typed, read-only queries. By default, the app routes common questions to tools with deterministic code. With `AGENT_PROVIDER=openai`, it sends declared functions to the OpenAI Responses API, validates proposed arguments with Pydantic, and returns tool results for the model to summarize. Both modes use the same runner, an allowlist of query functions, a six-call trace budget, and at most 50 returned rows per tool. SQLite `PRAGMA query_only=ON` protects the connection during the query. The reply includes the executed calls, arguments, and results. Forecast requests such as next quarter's fuel costs return a refusal with an empty trace. [Agent service](rackline/agent/service.py) · [Tool schemas and limits](rackline/agent/tools.py)

| Tool | Reads |
| --- | --- |
| `search_loads` | Accepted loads by date range, optional carrier, and optional product |
| `get_exception_summary` | Open findings grouped by carrier, rule, or terminal, optionally narrowed to a rule or invoice |
| `get_carrier_scorecard` | Carrier volume and reconciliation metrics |
| `get_rule_explanation` | A rule's title and business explanation from the rule catalog |
| `get_renewable_volume` | Accepted renewable-category net gallons by product and date range |

| HTTP surface | Purpose |
| --- | --- |
| `GET /` | Ledger overview, invoice rollups, and key metrics |
| `GET /invoices/{invoice_id}` | Billed lines, current dispositions, and verdicts for one invoice |
| `GET /exceptions` | Filterable exception queue using `severity` and `rule` |
| `GET /exceptions/{exception_id}` and `POST /exceptions/{exception_id}` | Review evidence or submit a reviewer action |
| `GET /documents/{document_id}/{kind}` | Original demo scan or diagnostic overlay |
| `GET /carriers` | Carrier scorecard |
| `GET /ask`, `POST /ask`, and `POST /ask/message` | Agent page, JSON response with trace, and HTML response for chat |
| `GET /benchmark` | Benchmark report |
| `GET /reports/reconciliation.xlsx` | Downloadable workbook |
| `GET /health` | App version and database check using `SELECT 1` |

### 10. Capture voice notes as supporting evidence

The generator produces three driver scripts for shortage, paperwork correction, and temperature verification. It also attempts WAV synthesis when `pyttsx3` and a local speech engine are available. The standard demo replays the checked-in results for the text scripts. A live transcription uses Whisper for the transcript, then sends the text to a structured intent extractor for the BOL number, intent, and gallons mentioned. The voice-note service links a recognized BOL to an accepted load and preserves the transcript in the ledger. Reconciliation receives its inputs from the invoice, contract, accepted load, and reviewed extraction fields. [Voice transcription](rackline/extraction/transcribe.py) · [Voice-note persistence](rackline/services/voice.py)

### 11. Test the boundaries and deploy a seeded image

The rule suite tests positive and negative cases, exact tolerance boundaries, rate precision, date inclusivity, and the confidence threshold. Hypothesis exercises R004 with generated quantities, rates, and deliberately wrong invoice extensions. An AST test enforces the rules package's allowed imports. GitHub Actions installs the package on Python 3.12, runs Ruff, and requires 100% line coverage for `rackline/rules`. [Rule tests](tests/test_rules) · [CI workflow](.github/workflows/ci.yml)

The end-to-end suite seeds an isolated SQLite database and checks the expected missed or detected defects, 12 control lines, disposition counts, and the initial 256 verdicts. It also exercises route and export responses, a correction that preserves the prior verdicts, confidence confirmation, rejection of repeat actions on closed cases, agent traces, tool limits, and missing replay files. Manual validation covered the clean-clone startup, a Chromium review walkthrough, and the public Render health check, seeded overview, review page, and workbook download. [End-to-end tests](tests/test_end_to_end.py)

The Docker image starts from `python:3.12-slim`. It installs the package, seeds and verifies the demo at build time, and runs Uvicorn as a non-root user. Uvicorn listens on `PORT`, with 8000 as the local fallback. The Render Blueprint uses the Dockerfile, the free web-service plan, replay extraction, demo reset mode, and `/health` for readiness. The build ships with a populated ledger and generated scans. The reset job rebuilds the disposable ledger from the existing seed fixtures about once an hour while the demo process runs. [Dockerfile](Dockerfile) · [Render Blueprint](render.yaml) · [Demo lifecycle](rackline/main.py)

## Run it locally

From the repository root with Python 3.12 and Make, run these three commands. The local demo requires no API key.

```sh
python -m pip install -e .
python -m rackline.cli demo
make run
```

Open [Rackline on localhost](http://localhost:8000). On Windows without Make, use `python -m uvicorn rackline.main:app` for the third command. The demo command generates the corpus, loads reference data, replays extraction, accepts the demonstration loads, and reconciles invoices. An existing ground-truth manifest is preserved and used as the comparison baseline. It exits unsuccessfully if it misses a planted case, flags a control, or produces unexpected disposition counts.

### Development and inspection commands

| Command | Purpose |
| --- | --- |
| `python -m rackline.generator build --seed 42` | Generate scan images, invoice CSVs, voice scripts, and the ground-truth manifest |
| `python -m rackline.cli extract --all` | Store extraction evidence for generated scans and report field agreement |
| `python -m rackline.cli extract --all --promote` | Also accept evidence that passes the automatic confidence gate |
| `python -m rackline.cli extract --file data/generated/bols/8847333.png` | Store or retrieve evidence for an individual scan |
| `python -m rackline.cli accept <extraction_id> --reviewer reviewer-name` | Accept a stored extraction using a named reviewer |
| `python -m rackline.cli reconcile data/generated/invoices/INV-2026-0003.csv` | Reconcile a single carrier invoice |
| `python -m rackline.cli transcribe data/generated/voice/driver-1.txt` | Store or retrieve the seeded voice-note replay |
| `python -m ruff check .` | Run the lint gate |
| `python -m pytest --cov=rackline.rules --cov-fail-under=100` | Run tests with the deterministic-rules coverage gate |

For a containerized run, `docker build -t rackline .` builds and seeds the image. Start it with `docker run --rm -p 8000:8000 rackline`.

### Configuration

Settings come from the environment or a local `.env` file in the working directory. Keep API keys out of version control. [Settings implementation](rackline/config.py)

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./rackline.db` | SQLAlchemy connection URL for the ledger |
| `DATA_DIR` | `data` | Root for reference fixtures, scan assets, and cassettes |
| `EXTRACTION_PROVIDER` | `replay` | Choose `replay`, `anthropic`, or `openai` for ordinary extraction commands |
| `REPLAY_SOURCE` | `fixture` | Choose synthetic fixtures or previously recorded `anthropic` or `openai` output |
| `ANTHROPIC_MODEL` | `claude-sonnet-4-6` | Configured Claude model for live extraction |
| `OPENAI_MODEL` | `gpt-5.4-mini` | Configured GPT model for extraction, voice intent, and live agent queries |
| `ANTHROPIC_API_KEY` | Unset | Required for live Claude extraction |
| `OPENAI_API_KEY` | Unset | Required for live GPT extraction, transcribed audio with `--live`, or the GPT agent |
| `AGENT_PROVIDER` | `replay` | Deterministic ledger routing or `openai` |
| `DEMO_MODE` | `false` locally | Enable the hourly reset on a disposable synthetic ledger. Docker and Render enable it. |

### Live extraction benchmark

Set both provider keys in the environment or your local `.env`, seed the corpus, then run:

```sh
python -m rackline.extraction.compare
```

The comparator sends the same preprocessed scan to each provider, records both responses, and scores every field against the manifest. Numeric fields are compared as decimals, load timestamps are compared to minute precision, and other fields are normalized for case and whitespace. The generated report includes agreement by field, mean confidence, mean latency, and a cost estimate from returned input and output token usage when the configured model has a rate in the comparator. The benchmark writes `docs/extraction-benchmark.md` by default. Use `REPLAY_SOURCE=anthropic` or `REPLAY_SOURCE=openai` with `EXTRACTION_PROVIDER=replay` to inspect those recorded results. `python -m rackline.cli demo` always uses the synthetic fixtures for its baseline. [Comparator](rackline/extraction/compare.py) · [Current report](docs/extraction-benchmark.md)

## Production considerations

Rackline is a synthetic-data demo without authentication, tenant isolation, an enterprise approval system, or payment execution. A production rollout would add reviewer identities and roles, durable access-controlled storage for scans and cassettes, database migrations and backups, background jobs with retry tracking, and operational monitoring. The export workbook and example webhook show where an external approval workflow could receive the reconciliation results. Production settlement would use the applicable industry fuel-measurement tables, certified product data, and the operator's real contract terms. [Webhook example](docs/webhook.md)

The public demo uses ephemeral SQLite state. Browser reviews can be cleared by the scheduled reset or a Render restart. A free Render service can take about a minute to wake after an idle period. The demo uses fixture replay, so the public workflow needs no model keys. [Render free service documentation](https://render.com/docs/free)

The architecture decisions are recorded separately. [Pure rules](docs/decisions/001-pure-rules.md) · [Replay cassettes](docs/decisions/002-replay-cassettes.md) · [SQLite ledger](docs/decisions/003-sqlite.md)
