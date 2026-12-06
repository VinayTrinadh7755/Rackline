Rackline reconciles carrier invoices against scanned fuel bills of lading and routes discrepancies to an operations reviewer.

![15-second Rackline walkthrough of a stamped BOL correction](docs/assets/rackline-demo.gif)

**Live demo:** [Open Rackline](https://rackline-lite.onrender.com/). All data is synthetic.

## The problem

Terminal operators issue delivery paperwork that often reaches accounts payable as a scan, while carriers submit structured invoice files. A 1% variance on an 8,000-gallon load at $3.10 per gallon is $248 per load. Reviewers need to find those discrepancies while keeping routine invoices moving.

## Architecture

FastAPI serves Jinja pages and HTMX interactions over a SQLite ledger. Pillow and NumPy deskew the scanned BOL and mark ink-dense regions. A vision provider extracts fields, confidence scores, and handwriting flags into a typed evidence record. A separate acceptance step promotes that evidence to a load.

Carrier CSVs are parsed deterministically. The rules engine takes frozen facts and returns eight verdicts. The rules package imports no AI client because payment decisions must be reproducible from ledger values, contract terms, and review actions. An AST test enforces the package's import boundary. A correction appends a new evaluation and preserves the original extraction and verdicts.

The keyless demo uses committed **synthetic replay fixtures** keyed by each scan's SHA-256. The live Claude and GPT adapters record their actual responses in separate provider-specific cassettes when credentials are supplied. The ops agent uses typed read-only tools, returns a visible trace, and stops after six calls. Keyless mode uses deterministic routing for the sample questions.

## Results

| Measurement | Seed-42 result |
| --- | ---: |
| Synthetic replay field agreement | 359 / 360 (99.72%) |
| Planted invoice defects detected | 10 / 10 (100%) |
| False flags on in-tolerance lines and clean invoices | 0 / 12 |
| Other critical flags | 1, a scripted extraction error that resolves after review |
| Dispositions at seed | 19 approved, 1 approved with notes, 1 needs verification, 11 exceptions |

The synthetic replay agreement checks the pipeline and the deliberately wrong fixture field. Claude and GPT require live credentials to measure accuracy, confidence, latency, and cost. The benchmark page currently reports both models as unmeasured. [Benchmark report](docs/extraction-benchmark.md)

The 12 controls comprise two in-tolerance lines and ten lines across the two clean invoices. The extra R002 finding comes from the stamped BOL used in the correction walkthrough.

## How I built it

Codex wrote most of the code in checkpoints covering the schema, rules, synthetic documents, extraction replay, reconciliation, and the UI. I validated each checkpoint before integrating the next.

Two concrete corrections were needed. PDFium page and bitmap objects require explicit cleanup, so the renderer now closes both after rasterization. Windows Application Control blocked the SQLAlchemy wheel during the first health check, so I moved validation to Ubuntu with Python 3.12 and repeated the health and test checks there.

## Run it locally

From the repository root with Python 3.12 and Make, run these three commands. The demo requires no API key.

```sh
python -m pip install -e .
python -m rackline.cli demo
make run
```

Open [Rackline on localhost](http://localhost:8000). On Windows without Make, the third command is `python -m uvicorn rackline.main:app`.

- **Try the correction.** Open Exceptions, then BOL **8847333**. The scan shows **8248.52** net gallons and the replay extracted **8144.00**. Enter **8248.52** and choose **Correct and re-run**. R002 and R008 pass in the updated panel. [Demo walkthrough](docs/demo-walkthrough.md)
- **Check the rules.** Run `python -m ruff check .` and `python -m pytest --cov=rackline.rules --cov-fail-under=100`.
- **Run the live benchmark.** Set `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` in the environment, then run `python -m rackline.extraction.compare` after seeding. Use `REPLAY_SOURCE=anthropic` or `REPLAY_SOURCE=openai` for those recorded extractions.
- **Run the container.** Build with `docker build -t rackline .` and start with `docker run --rm -p 8000:8000 rackline`. The image already contains the demo ledger.

## Production considerations

The demo runs without authentication, tenant isolation, a job queue, AWS infrastructure, Azure, Power Platform, or Teams integration. The Excel export and example webhook define two places to connect an approval workflow. A production rollout would add identity, reviewer roles, durable document storage, migrations, retryable jobs, monitoring, and a fuel contract model aligned with the operator's actual tolerances and corrections. The linear fuel correction and demo CI lookups are suitable for testing the ledger flow. Production settlement would use the applicable industry tables and certified fuel pathways. [Webhook example](docs/webhook.md)

The Docker image enables hourly demo resets. The Render Blueprint uses a free synthetic-data service, which can take about a minute to wake after it goes idle. SQLite changes on the free service are ephemeral. [Render free service documentation](https://render.com/docs/free)
