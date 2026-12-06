from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from rackline.generator.build import FIELDS, rows
from rackline.models import (
    AuditEvent,
    Carrier,
    Contract,
    ExceptionItem,
    Invoice,
    InvoiceLine,
    Load,
    Product,
    RuleResult,
    Terminal,
    now,
)
from rackline.rules.correction import fuel_family
from rackline.rules.engine import evaluate
from rackline.rules.types import (
    ContractFacts,
    FieldConfidence,
    InvoiceLineFacts,
    LoadFacts,
    ProductFacts,
    RuleContext,
)
from rackline.services.accept import decimal_value
from rackline.services.review_evidence import load_evidence

BLOCKED = frozenset({"EXCEPTION", "NEEDS_VERIFICATION"})
ZERO = Decimal("0.00")


@dataclass(frozen=True)
class BillingRow:
    bol_number: str
    claimed_gallons: Decimal
    claimed_rate: Decimal
    claimed_amount: Decimal

    def columns(self):
        return vars(self)


@dataclass(frozen=True)
class Bill:
    invoice_number: str
    carrier_code: str
    period_start: date
    period_end: date
    lines: tuple[BillingRow, ...]


def parse_invoice(path):
    entries = rows(path)
    if not entries:
        raise ValueError(f"{path.name}: invoice has no lines")
    if any(set(row) != set(FIELDS) or any(value is None for value in row.values()) for row in entries):
        raise ValueError(f"{path.name}: malformed invoice columns")
    identities = {tuple(row[name].strip() for name in FIELDS[:4]) for row in entries}
    if len(identities) != 1:
        raise ValueError(f"{path.name}: invoice metadata differs across lines")
    invoice, carrier, start, end = identities.pop()
    start, end = date.fromisoformat(start), date.fromisoformat(end)
    if not invoice or not carrier or start > end:
        raise ValueError(f"{path.name}: invoice number, carrier and a valid period are required")
    lines = []
    for line in entries:
        bol = line["bol_number"].strip()
        if not bol:
            raise ValueError(f"{path.name}: every invoice line needs a BOL number")
        lines.append(BillingRow(bol, decimal_value(line["claimed_gallons"], "claimed_gallons", positive=True),
                                decimal_value(line["claimed_rate"], "claimed_rate", positive=True,
                                              places=6, integer_digits=6),
                                decimal_value(line["claimed_amount"], "claimed_amount", integer_digits=14)))
    return Bill(invoice, carrier, start, end, tuple(lines))


def lock_writes(db):
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def contract_facts(db, invoice, load):
    available = db.scalars(select(Contract).where(Contract.carrier_id == invoice.carrier_id,
                                                 Contract.product_id == load.product_id)
                           .order_by(Contract.valid_from.desc())).all()
    if not available:
        return None
    contract = next((row for row in available if row.valid_from <= load.load_date
                     and (row.valid_to is None or load.load_date <= row.valid_to)), None)
    if contract is None:
        contract = next((row for row in available if row.valid_from <= load.load_date), available[-1])
    return ContractFacts(contract.rate_per_gallon, contract.tolerance_pct, contract.valid_from, contract.valid_to)


def context_for(db, invoice, line, load):
    line_facts = InvoiceLineFacts(line.bol_number, line.claimed_gallons, line.claimed_rate, line.claimed_amount,
                                 invoice.invoice_number, invoice.period_start, invoice.period_end)
    billed_before = db.scalar(select(InvoiceLine.id).where(
        InvoiceLine.bol_number == line.bol_number, InvoiceLine.invoice_id < invoice.id,
    ).limit(1))
    prior = frozenset({line.bol_number} if billed_before else ())
    if load is None:
        return RuleContext(None, line_facts, None, None, FieldConfidence({}), prior)
    product = db.get(Product, load.product_id)
    carrier = db.get(Carrier, load.carrier_id)
    terminal = db.get(Terminal, load.terminal_id)
    facts = LoadFacts(load.bol_number, product.code, load.gross_gallons, load.net_gallons, load.temperature_f,
                      load.load_date, carrier.code, terminal.code)
    confidence = {name: item["effective_confidence"] for name, item in load_evidence(db, load).items()}
    return RuleContext(facts, line_facts, contract_facts(db, invoice, load),
                       ProductFacts(product.code, product.is_renewable, fuel_family(product.code)),
                       FieldConfidence(confidence), prior)


def serialize(value):
    return str(value) if value is not None else None


def evaluate_line(db, invoice, line, *, actor="system"):
    load = db.scalar(select(Load).where(Load.bol_number == line.bol_number))
    old = {"disposition": line.disposition, "load_id": line.load_id}
    line.load_id = load.id if load else None
    run = evaluate(context_for(db, invoice, line, load))
    line.disposition = run.disposition
    verdicts = [RuleResult(invoice_line_id=line.id, rule_code=item.rule_code, severity=item.severity,
                           status=item.status, expected=serialize(item.expected), actual=serialize(item.actual),
                           delta=serialize(item.delta), message=item.message) for item in run.verdicts]
    db.add_all(verdicts)
    db.flush()
    item = db.scalar(select(ExceptionItem).where(ExceptionItem.invoice_line_id == line.id))
    if run.disposition in BLOCKED:
        if item is None:
            db.add(ExceptionItem(invoice_line_id=line.id, state="OPEN"))
        else:
            item.state, item.resolved_at = "OPEN", None
    elif item and item.state == "OPEN":
        item.state, item.resolved_at = "RESOLVED", now()
    db.add(AuditEvent(actor=actor, action="RECONCILED", entity_type="invoice_line", entity_id=line.id,
                      before_json=old, after_json={"disposition": run.disposition, "load_id": line.load_id,
                                                   "first_verdict_id": verdicts[0].id,
                                                   "last_verdict_id": verdicts[-1].id}))
    return run


def reconcile_invoice(db, bill):
    carrier = db.scalar(select(Carrier).where(Carrier.code == bill.carrier_code))
    if carrier is None:
        raise ValueError(f"Unknown carrier {bill.carrier_code}")
    existing = db.scalar(select(Invoice).where(Invoice.invoice_number == bill.invoice_number))
    if existing:
        ledger = db.scalars(select(InvoiceLine).where(InvoiceLine.invoice_id == existing.id)
                            .order_by(InvoiceLine.id))
        old = (existing.carrier_id, existing.period_start, existing.period_end,
               tuple(BillingRow(line.bol_number, line.claimed_gallons, line.claimed_rate, line.claimed_amount)
                     for line in ledger))
        if old != (carrier.id, bill.period_start, bill.period_end, bill.lines):
            raise ValueError(f"Invoice {bill.invoice_number} already exists with different contents")
        return existing
    invoice = Invoice(invoice_number=bill.invoice_number, carrier_id=carrier.id,
                      period_start=bill.period_start, period_end=bill.period_end,
                      total_amount=sum((row.claimed_amount for row in bill.lines), ZERO))
    db.add(invoice)
    db.flush()
    for row in bill.lines:
        line = InvoiceLine(invoice_id=invoice.id, disposition="PENDING", **row.columns())
        db.add(line)
        db.flush()
        evaluate_line(db, invoice, line)
    db.add(AuditEvent(actor="system", action="INVOICE_IMPORTED", entity_type="invoice", entity_id=invoice.id,
                      after_json={"invoice_number": invoice.invoice_number, "line_count": len(bill.lines)}))
    return invoice


def current_verdicts(db, line):
    newest = {}
    for result in db.scalars(select(RuleResult).where(RuleResult.invoice_line_id == line.id)
                             .order_by(RuleResult.id.desc())):
        newest.setdefault(result.rule_code, result)
        if len(newest) == 8:
            break
    return [newest[code] for code in sorted(newest)]


def verdict_dollars(line, verdict):
    if verdict.status != "FAIL":
        return ZERO
    delta = Decimal(verdict.delta) if verdict.delta is not None else ZERO
    if verdict.rule_code == "R002":
        return round(delta * line.claimed_rate, 2)
    if verdict.rule_code == "R003":
        return round(delta * line.claimed_gallons, 2)
    if verdict.rule_code == "R004":
        return delta
    if verdict.rule_code in {"R001", "R005", "R006", "R008"}:
        return line.claimed_amount
    return ZERO


def dollars_at_risk(line, verdicts):
    return max((abs(verdict_dollars(line, rule)) for rule in verdicts), default=ZERO)


def dispositions(lines):
    return Counter(line.disposition for line in lines)
