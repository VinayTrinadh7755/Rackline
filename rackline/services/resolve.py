from sqlalchemy import or_, select

from rackline.models import AuditEvent, ExceptionItem, Invoice, InvoiceLine, Load, now
from rackline.services.accept import LOAD_FIELDS, decimal_value, json_values, ledger_value
from rackline.services.reconcile import current_verdicts, evaluate_line
from rackline.services.review_evidence import load_evidence


class ReviewConflict(ValueError):
    pass


def revision(db, line):
    return max((verdict.id for verdict in current_verdicts(db, line)), default=0)


def apply_corrections(db, load, corrections, confirmed, actor):
    evidence = load_evidence(db, load)
    if (corrections.keys() | set(confirmed)) - evidence.keys():
        raise ValueError("The submission contains an unknown BOL field")
    changes = {}
    ledger_changes = {}
    for name, field in evidence.items():
        old = field["value"]
        submitted = corrections.get(name, old)
        new = submitted.strip() if isinstance(submitted, str) else None
        if new == old or (not new and old is None):
            if name in confirmed and old is not None and not field["confirmed"]:
                changes[name] = old
            continue
        if not new:
            raise ValueError(f"{name} cannot be blanked")
        if name in LOAD_FIELDS:
            ledger_changes[LOAD_FIELDS[name]] = ledger_value(db, name, new)
        elif name == "api_gravity":
            decimal_value(new, name, integer_digits=4)
        changes[name] = new
    if not changes:
        raise ValueError("Edit a field or select one to confirm before re-running")
    if "carrier_name" in changes or "scac" in changes:
        left = ledger_value(db, "carrier_name", changes.get("carrier_name", evidence["carrier_name"]["value"]))
        right = ledger_value(db, "scac", changes.get("scac", evidence["scac"]["value"]))
        if left != right:
            raise ValueError("Carrier name and SCAC must identify the same carrier")
    new_bol = ledger_changes.get("bol_number")
    if new_bol and db.scalar(select(Load.id).where(Load.bol_number == new_bol, Load.id != load.id)):
        raise ValueError(f"BOL {new_bol} already identifies another accepted load")
    before = {field: evidence[field]["value"] for field in changes}
    for attribute, value in ledger_changes.items():
        setattr(load, attribute, value)
    db.add(AuditEvent(actor=actor, action="LOAD_CORRECTED", entity_type="load", entity_id=load.id,
                      before_json={"fields": before}, after_json={"fields": json_values(changes)}))
    db.flush()


def resolve_exception(db, exception_id, action, corrections, note, *, confirmed=(), expected_revision=None,
                      actor="reviewer"):
    item = db.get(ExceptionItem, exception_id)
    if item is None:
        raise LookupError("Exception does not exist")
    if item.state != "OPEN":
        raise ReviewConflict("This exception has already been resolved")
    line = db.get(InvoiceLine, item.invoice_line_id)
    if expected_revision is not None and expected_revision != revision(db, line):
        raise ReviewConflict("This exception changed. Reload the review before submitting.")
    before = {"state": item.state, "disposition": line.disposition, "note": item.note}
    item.note = note.strip() or None
    if action == "correct":
        load = db.get(Load, line.load_id) if line.load_id else None
        if load is None:
            raise ValueError("There is no matched load to correct")
        old_bol = load.bol_number
        apply_corrections(db, load, corrections, confirmed, actor)
        affected = db.scalars(select(InvoiceLine).where(or_(
            InvoiceLine.load_id == load.id,
            InvoiceLine.bol_number.in_({old_bol, load.bol_number}),
        )).order_by(InvoiceLine.id)).all()
        for affected_line in affected:
            evaluate_line(db, db.get(Invoice, affected_line.invoice_id), affected_line, actor=actor)
    elif action in {"approve", "reject"}:
        item.state = "APPROVED" if action == "approve" else "REJECTED"
        line.disposition = item.state
        item.resolved_at = now()
    else:
        raise ValueError("Unknown review action")
    db.add(AuditEvent(actor=actor, action=f"REVIEW_{action.upper()}", entity_type="exception_item",
                      entity_id=item.id, before_json=before,
                      after_json={"state": item.state, "disposition": line.disposition, "note": item.note}))
    db.flush()
    return item
