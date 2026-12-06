# Example exception webhook

An integration worker could emit this payload after the invoice transaction commits. It carries an event ID for consumer deduplication and a ledger ID for reviewer navigation. Integrators can authenticate deliveries and retry failures using the same event ID.

```json
{
  "type": "rackline.exception.opened",
  "event_id": "evt_demo_8847333",
  "invoice_number": "INV-2026-0003",
  "bol_number": "8847333",
  "exception_id": 9,
  "state": "OPEN",
  "disposition": "EXCEPTION",
  "failed_rules": ["R002", "R008"],
  "occurred_at": "2026-11-30T18:21:02Z"
}
```

The example is a payload contract for a future consumer. The running demo exports the current queue through Excel.
