"""Cross-check the published seed-42 claims against a disposable seeded ledger."""

import os
from collections import Counter
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from test_end_to_end import seeded, sessions_for  # noqa: F401

from rackline.cli import extraction_report
from rackline.models import (
    Carrier,
    Contract,
    Document,
    ExceptionItem,
    Extraction,
    Invoice,
    InvoiceLine,
    Load,
    Product,
    RuleResult,
    Terminal,
    VoiceNote,
)
from rackline.services.dataset import read_truth
from rackline.services.demo import measure
from rackline.services.reconcile import current_verdicts, verdict_dollars
from rackline.services.review_evidence import load_evidence

README = Path(__file__).resolve().parents[1] / "README.md"


def readme_value(text, label):
    for line in text.splitlines():
        parts = [part.strip() for part in line.strip("|").split("|")]
        if len(parts) == 2 and parts[0] == label:
            return parts[1]
    raise AssertionError(f"Missing README metric row: {label}")


def format_agreement(matches, count):
    return f"{matches} / {count} ({Decimal(matches) / count:.2%})"


def test_readme_numbers_against_seeded_ledger(request):
    """Derive documented quantities from actual rows, evidence, and generated artifacts."""
    existing = os.environ.get("RACKLINE_CLAIMS_DB")
    if existing:
        path = Path(existing).resolve()
        root = Path(os.environ["RACKLINE_CLAIMS_DATA"]).resolve()
        text = Path(os.environ["RACKLINE_CLAIMS_README"]).read_text(encoding="utf-8")
        truth = read_truth(root)
    else:
        settings, path, truth, _ = request.getfixturevalue("seeded")
        root = settings.data_dir
        text = README.read_text(encoding="utf-8")

    sessions = sessions_for(path)
    try:
        with sessions() as db:
            def count(model):
                return db.scalar(select(func.count()).select_from(model))

            scans = len(list((root / "generated" / "bols").glob("*.png")))
            csvs = len(list((root / "generated" / "invoices").glob("*.csv")))
            invoice_lines = count(InvoiceLine)
            assert scans == count(Document) == count(Extraction) == count(Load) == 30
            assert csvs == count(Invoice) == 6
            assert invoice_lines == 32
            assert readme_value(text, "Input corpus") == f"{scans} scans, {csvs} invoices, {invoice_lines} invoice lines"

            extraction_by_filename = {
                filename: extraction for filename, extraction in db.execute(
                    select(Document.filename, Extraction).join(Extraction, Document.id == Extraction.document_id)
                )
            }
            extractions = [extraction_by_filename[item["filename"]] for item in truth["bols"]]
            matched, total = extraction_report(extractions, truth)
            assert (matched, total) == (359, 360)
            assert readme_value(text, "Synthetic replay field agreement") == format_agreement(matched, total)
            net_misses = [
                row["fields"]["bol_number"]
                for extraction, row in zip(extractions, truth["bols"], strict=True)
                if Decimal(extraction.fields_json["net_gallons"]) != Decimal(row["fields"]["net_gallons"])
            ]
            assert net_misses == ["8847333"]
            assert readme_value(text, "Net-gallons fixture agreement") == format_agreement(30 - len(net_misses), 30)

            result = measure(db, truth)
            assert result.missed == () and result.controls_flagged == 0
            assert (result.detected, result.expected, result.extra_critical_findings) == (10, 10, 1)
            assert readme_value(text, "Planted invoice defects detected") == (
                f"{result.detected} / {result.expected} ({Decimal(result.detected) / result.expected:.0%})"
            )
            controls = len(truth["in_tolerance"]) + sum(truth["invoices"][n] for n in truth["clean_invoices"])
            assert controls == 12
            assert readme_value(text, "False flags on negative controls") == f"{result.controls_flagged} / {controls}"
            assert readme_value(text, "Additional critical finding").split(",", 1)[0] == str(result.extra_critical_findings)
            names = {
                "APPROVED": "approved",
                "APPROVED_WITH_NOTES": "approved with notes",
                "NEEDS_VERIFICATION": "needs verification",
                "EXCEPTION": "exceptions",
            }
            assert result.counts == Counter(APPROVED=19, APPROVED_WITH_NOTES=1, NEEDS_VERIFICATION=1, EXCEPTION=11)
            assert readme_value(text, "Initial decisions") == ", ".join(
                f"{result.counts[key]} {label}" for key, label in names.items()
            )
            rules_by_line = Counter(db.scalars(select(RuleResult.invoice_line_id)))
            assert len(rules_by_line) == 32 and set(rules_by_line.values()) == {8}
            assert count(RuleResult) == 256
            assert readme_value(text, "Initial rule records").split(",", 1)[0] == str(count(RuleResult))

            shape = (count(Terminal), count(Carrier), count(Product), count(Contract))
            assert shape == (4, 5, 5, 10)
            assert "four terminals, five carriers, five products, and ten carrier-product contract rows" in text
            degraded = sum(item["skew"] != 0 for item in truth["bols"])
            stamped = sum(item["stamp_over_net"] for item in truth["bols"])
            handwritten = sum("net_gallons" in item["was_corrected"] for item in truth["bols"])
            assert (degraded, stamped, handwritten) == (20, 6, 5)
            assert "Twenty pages are intentionally degraded. Six have stamps over the net-gallons area, and five" in text
            assert count(VoiceNote) == len(list((root / "generated" / "voice").glob("*.txt"))) == 3
            assert "The generator produces three driver scripts" in text

            item = db.get(ExceptionItem, 9)
            line = db.get(InvoiceLine, item.invoice_line_id)
            invoice = db.get(Invoice, line.invoice_id)
            evidence = load_evidence(db, db.get(Load, line.load_id))["net_gallons"]
            verdicts = {verdict.rule_code: verdict for verdict in current_verdicts(db, line)}
            assert (invoice.invoice_number, line.bol_number) == ("INV-2026-0003", "8847333")
            assert (line.claimed_gallons, line.claimed_rate, line.claimed_amount) == (
                Decimal("8248.52"), Decimal("3.1000"), Decimal("25570.41")
            )
            assert evidence["value"] == "8144.00" and evidence["confidence"] == 0.79
            assert Decimal(verdicts["R002"].delta) == Decimal("104.52")
            assert verdict_dollars(line, verdicts["R002"]) == Decimal("324.01")
            assert verdicts["R008"].status == "FAIL" and verdicts["R004"].status == "PASS"
            for published in ("8248.52", "$3.10", "$25,570.41", "8144.00", "0.79", "104.52", "40.72", "$324.01"):
                assert published in text
    finally:
        sessions.kw["bind"].dispose()
