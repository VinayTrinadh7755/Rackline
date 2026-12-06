# Rackline walkthrough

| Time | Screen | What to show |
| --- | --- | --- |
| 0–10 s | Overview | Open exceptions, dollars at risk, and first-pass approvals. |
| 10–25 s | Exceptions | Filter to R002 and open BOL 8847333. |
| 25–45 s | Review | Toggle the debug overlay. Compare the handwritten 8248.52 gallons to the 8144.00 extracted value. Identify the RULE and AI badges. |
| 45–60 s | Review | Enter 8248.52, click **Correct and re-run**, and show the disposition update in place. |

## Two-minute narration

**0–20 seconds**

Carriers send invoices as structured CSV. The proof of each shipment is a bill of lading that can arrive as a skewed, stamped scan. At 8,000 gallons and $3.10 per gallon, even a one-percent variance is $248 per load.

**20–50 seconds**

The vision interface records what the BOL appears to say, with confidence and handwriting flags. The carrier file goes straight to a parser. Eight deterministic rules compare accepted BOL facts to the invoice and contract. Each comparison becomes a permanent verdict, even when it passes.

**50–100 seconds**

Open BOL 8847333 in the exception queue. The overlay marks dense ink near the net gallons. The receipt shows 8248.52, and the replay extracted 8144.00. Volume tolerance failed under R002, and the evidence confidence failed under R008. Edit the field, then re-run. Both checks pass and the new evaluation appears without refreshing the page.

**100–120 seconds**

The seed found all ten planted invoice defects and kept all twelve controls clear. With live credentials, run the comparative extraction benchmark on the same scans. For production, add reviewer identity, durable evidence storage, and a workflow that sends exceptions to the existing approval system.
