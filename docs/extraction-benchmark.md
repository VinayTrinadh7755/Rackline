# Extraction benchmark

## Seed-42 synthetic replay

The replay fixtures are derived from generated BOL ground truth and include one deliberate net-gallons misread. Field agreement verifies the replay and ledger pipeline.

| Field group | Matching | Total | Agreement |
| --- | ---: | ---: | ---: |
| All 12 fields across 30 documents | 359 | 360 | 99.72% |
| Net gallons | 29 | 30 | 96.67% |
| Each of the other 11 fields | 30 | 30 | 100% |

The run used zero paid API calls. Fixture confidence values are scripted and cannot measure model calibration.

## Claude and GPT comparison

| Metric | Claude | GPT |
| --- | --- | --- |
| Field accuracy | Unmeasured | Unmeasured |
| Mean confidence | Unmeasured | Unmeasured |
| Mean latency | Unmeasured | Unmeasured |
| Estimated cost per document | Unmeasured | Unmeasured |

Set both live API credentials and run `python -m rackline.extraction.compare` to replace this report with measured results and record provider-specific cassettes for all 30 scans.
