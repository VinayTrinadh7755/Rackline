from collections import Counter
from dataclasses import dataclass

from sqlalchemy import delete, select

from rackline.extraction.transcribe import ReplayTranscriber
from rackline.generator.build import build
from rackline.models import (
    AuditEvent,
    Document,
    ExceptionItem,
    Extraction,
    Invoice,
    InvoiceLine,
    Load,
    RuleResult,
    VoiceNote,
)
from rackline.services.accept import accept
from rackline.services.dataset import extract_dataset, read_truth
from rackline.services.fixtures import load_fixtures
from rackline.services.reconcile import BLOCKED, lock_writes, parse_invoice, reconcile_invoice
from rackline.services.voice import save_voice


@dataclass(frozen=True)
class DemoResult:
    expected: int
    detected: int
    missed: tuple
    controls_flagged: int
    extra_critical_findings: int
    counts: Counter


def measure(db, truth):
    lines = {(invoice.invoice_number, line.bol_number): line for invoice, line in db.execute(
        select(Invoice, InvoiceLine).join(InvoiceLine, Invoice.id == InvoiceLine.invoice_id)
    ) if invoice.invoice_number in truth["invoices"]}
    initial = {}
    verdicts = {}
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "RECONCILED").order_by(AuditEvent.id))
    for event in events:
        initial.setdefault(event.entity_id, event.after_json)
    for rule in db.scalars(select(RuleResult).order_by(RuleResult.id)):
        verdicts.setdefault((rule.invoice_line_id, rule.rule_code), rule)
    planted = {(row["invoice_number"], row["bol_number"], row["rule_code"]) for row in truth["defects"]}
    detected = {(*key, code) for key, line in lines.items() for code in (f"R00{i}" for i in range(1, 7))
                if (line.id, code) in verdicts and verdicts[line.id, code].status == "FAIL"}
    protected = {(row["invoice_number"], row["bol_number"]) for row in truth["in_tolerance"]}
    controls = [line for key, line in lines.items() if key in protected or key[0] in truth["clean_invoices"]]
    expected_controls = len(protected) + sum(truth["invoices"][key] for key in truth["clean_invoices"])
    flags = expected_controls - len(controls)
    flags += sum(initial[line.id]["disposition"] in BLOCKED for line in controls)
    counts = Counter(initial[line.id]["disposition"] for line in lines.values())
    return DemoResult(len(planted), len(planted & detected), tuple(sorted(planted - detected)),
                      flags, len(detected - planted), counts)


def stage_evidence(db, settings, truth):
    load_fixtures(db, settings.data_dir / "fixtures")
    extracted = extract_dataset(db, settings, truth, promote=True)
    for extraction in extracted:
        if db.scalar(select(Load.id).where(Load.document_id == extraction.document_id)) is None:
            accept(db, extraction, actor="demo reviewer")
    provider = ReplayTranscriber(settings.data_dir / "cassettes")
    for note in truth["voicemails"]:
        script = settings.data_dir / "generated" / "voice" / f'{note["stem"]}.txt'
        save_voice(db, script, provider)
    return extracted


def demo_settings(settings):
    return settings.model_copy(update={"extraction_provider": "replay", "replay_source": "fixture"})


def run_demo(settings, sessions):
    settings = demo_settings(settings)
    try:
        expected = read_truth(settings.data_dir)
    except FileNotFoundError:
        expected = None
    else:
        if not isinstance(expected, dict):
            raise ValueError("Expected ground truth must be a JSON object")
    truth = build(settings.data_dir, seed=42, write_manifest=expected is None)
    if expected is None:
        expected = truth
    invoice_paths = [settings.data_dir / "generated" / "invoices" / f"{name}.csv" for name in truth["invoices"]]
    with sessions.begin() as db:
        lock_writes(db)
        extracted = stage_evidence(db, settings, truth)
    for path in invoice_paths:
        bill = parse_invoice(path)
        with sessions.begin() as db:
            lock_writes(db)
            reconcile_invoice(db, bill)
    with sessions() as db:
        result = measure(db, expected)
    return expected, extracted, result


# The ordering also documents which rows belong to the disposable demo ledger.
DEMO_LEDGER_MODELS = (AuditEvent, VoiceNote, ExceptionItem, RuleResult, InvoiceLine, Invoice, Load, Extraction, Document)


def reset_local_demo(settings, sessions):
    if not settings.demo_mode:
        raise ValueError("Demo reset requires DEMO_MODE=true")
    settings = demo_settings(settings)
    truth = read_truth(settings.data_dir)
    with sessions.begin() as db:
        lock_writes(db)
        for model in DEMO_LEDGER_MODELS:
            db.execute(delete(model))
        stage_evidence(db, settings, truth)
        for invoice in truth["invoices"]:
            reconcile_invoice(db, parse_invoice(settings.data_dir / "generated" / "invoices" / f"{invoice}.csv"))
