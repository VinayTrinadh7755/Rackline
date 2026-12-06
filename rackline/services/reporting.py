from collections import Counter, defaultdict
from decimal import Decimal

from sqlalchemy import select

from rackline.models import AuditEvent, Carrier, ExceptionItem, Invoice, InvoiceLine, Load, Product, Terminal
from rackline.rules.registry import REGISTRY
from rackline.services.reconcile import BLOCKED, ZERO, current_verdicts, dispositions, dollars_at_risk

PASSING = frozenset({"APPROVED", "APPROVED_WITH_NOTES"})
STATUS_ORDER = ("EXCEPTION", "NEEDS_VERIFICATION", "APPROVED_WITH_NOTES", "APPROVED", "REJECTED")


def invoice_summary(db, invoice, carrier):
    lines = db.scalars(select(InvoiceLine).where(InvoiceLine.invoice_id == invoice.id)
                       .order_by(InvoiceLine.id)).all()
    counts = dispositions(lines)
    status = next((status for status in ("EXCEPTION", "NEEDS_VERIFICATION", "REJECTED", "APPROVED_WITH_NOTES")
                   if counts[status]), "APPROVED")
    return {"invoice": invoice, "carrier": carrier, "lines": lines, "status": status, "counts": counts,
            "payable": sum((line.claimed_amount for line in lines if line.disposition in PASSING), ZERO)}


def queue(db, *, severity=None, code=None):
    stmt = (select(ExceptionItem, InvoiceLine, Invoice, Carrier)
            .join(InvoiceLine, InvoiceLine.id == ExceptionItem.invoice_line_id)
            .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
            .join(Carrier, Carrier.id == Invoice.carrier_id)
            .where(ExceptionItem.state == "OPEN").order_by(ExceptionItem.id))
    result = []
    for item, line, invoice, carrier in db.execute(stmt):
        rules = current_verdicts(db, line)
        failed = [rule for rule in rules if rule.status == "FAIL"]
        visible = [rule for rule in failed if (not severity or rule.severity == severity)
                   and (not code or rule.rule_code == code)]
        if not visible:
            continue
        load = db.get(Load, line.load_id) if line.load_id else None
        terminal = db.get(Terminal, load.terminal_id) if load else None
        result.append({"item": item, "line": line, "invoice": invoice, "carrier": carrier,
                       "terminal": terminal, "rules": visible, "risk": dollars_at_risk(line, rules)})
    return result


def renewable_volume(db, date_from=None, date_to=None):
    stmt = select(Load, Product).join(Product, Load.product_id == Product.id).where(Product.is_renewable)
    if date_from:
        stmt = stmt.where(Load.load_date >= date_from)
    if date_to:
        stmt = stmt.where(Load.load_date <= date_to)
    volume = defaultdict(lambda: ZERO)
    for load, product in db.execute(stmt):
        # For demo reporting a gallon of B20 is a gallon of renewable-category
        # blend moved. It is not a gallon of neat renewable feedstock.
        volume[product.name] += load.net_gallons
    return dict(sorted(volume.items()))


def overview(db):
    invoices = [invoice_summary(db, invoice, carrier) for invoice, carrier in db.execute(
        select(Invoice, Carrier).join(Carrier, Carrier.id == Invoice.carrier_id).order_by(Invoice.invoice_number)
    )]
    lines = [line for entry in invoices for line in entry["lines"]]
    pending = queue(db)
    opened = set()
    automatic = 0
    for event in db.scalars(select(AuditEvent).where(AuditEvent.action == "RECONCILED").order_by(AuditEvent.id)):
        if event.entity_id not in opened:
            opened.add(event.entity_id)
            automatic += event.after_json["disposition"] in PASSING
    return {"invoices": invoices, "open_count": len(pending), "risk": sum((row["risk"] for row in pending), ZERO),
            "rate": Decimal(automatic) / len(opened) if opened else None, "lines": len(lines),
            "renewable": sum(renewable_volume(db).values(), ZERO),
            "dispositions": dispositions(lines), "total": sum((entry["invoice"].total_amount for entry in invoices),
                                                             ZERO)}


def carrier_scorecard(db, code=None):
    carriers = select(Carrier).order_by(Carrier.name)
    if code:
        carriers = carriers.where(Carrier.code == code.upper())
    stats = []
    for carrier in db.scalars(carriers):
        lines = db.scalars(select(InvoiceLine).join(Invoice, Invoice.id == InvoiceLine.invoice_id)
                           .where(Invoice.carrier_id == carrier.id)).all()
        pending = [line for line in lines if line.disposition in BLOCKED]
        variances = []
        for line in lines:
            load = db.get(Load, line.load_id) if line.load_id else None
            if load and load.net_gallons:
                variances.append(abs(line.claimed_gallons - load.net_gallons) / load.net_gallons)
        ci_weighted = sum((load.net_gallons * product.ci_gco2e_per_mj for load, product in db.execute(
            select(Load, Product).join(Product, Load.product_id == Product.id).where(Load.carrier_id == carrier.id)
        )), ZERO)
        stats.append({"carrier": carrier.name, "carrier_code": carrier.code, "scac": carrier.scac,
                      "lines": len(lines), "open_exceptions": len(pending),
                      "exception_rate": Decimal(len(pending)) / len(lines) if lines else None,
                      "mean_volume_variance": sum(variances, ZERO) / len(variances) if variances else None,
                      "dollars_disputed": sum((dollars_at_risk(line, current_verdicts(db, line))
                                               for line in pending), ZERO), "ci_weighted_gallons": ci_weighted})
    return stats


def rule_summary(db, group_by, rule_code=None, invoice_number=None):
    table = queue(db, code=rule_code)
    if invoice_number:
        table = [item for item in table if item["invoice"].invoice_number == invoice_number]
    counts = Counter()
    for row in table:
        if group_by == "carrier":
            counts[row["carrier"].name] += 1
        elif group_by == "terminal":
            counts[row["terminal"].name if row["terminal"] else "Unmatched terminal"] += 1
        else:
            counts.update(verdict.rule_code for verdict in row["rules"])
    return [{"group": key, "count": count, "description": REGISTRY[key].description if key in REGISTRY else None}
            for key, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]
