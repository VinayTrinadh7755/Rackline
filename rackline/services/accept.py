from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select

from rackline.extraction.schema import parse_load_date
from rackline.models import AuditEvent, Carrier, Document, Load, Product, Terminal

THRESHOLD = 0.85
LOAD_FIELDS = {
    "bol_number": "bol_number", "load_date": "load_date", "gross_gallons": "gross_gallons",
    "net_gallons": "net_gallons", "temperature_f": "temperature_f", "scac": "carrier_id",
    "product_description": "product_id", "terminal_name": "terminal_id", "carrier_name": "carrier_id",
}


def decimal_value(value, field, *, positive=False, places=2, integer_digits=12):
    try:
        number = Decimal(str(value).replace(",", "").strip())
        step = Decimal(1).scaleb(-places)
        if (not number.is_finite() or abs(number) >= Decimal(10) ** integer_digits
                or number.quantize(step) != number or (positive and number <= 0)):
            raise ValueError
    except (InvalidOperation, ValueError) as exc:
        minimum = " positive" if positive else ""
        raise ValueError(f"{field} requires a{minimum} decimal with at most {places} decimal places") from exc
    return number


def lookup(db, model, columns, value):
    normalized = value.strip().lower()
    for column in columns:
        row = db.scalar(select(model).where(func.lower(column) == normalized))
        if row is not None:
            return row.id
    raise ValueError(f'Unknown {model.__name__.lower()} "{value}"')


def ledger_value(db, name, value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} is required to accept a load")
    value = value.strip()
    if name in {"gross_gallons", "net_gallons"}:
        return decimal_value(value, name, positive=True)
    if name == "temperature_f":
        return decimal_value(value, name, integer_digits=6)
    if name == "load_date":
        return parse_load_date(value)
    if name == "scac":
        return lookup(db, Carrier, (Carrier.scac, Carrier.code), value)
    if name == "carrier_name":
        return lookup(db, Carrier, (Carrier.name,), value)
    if name == "product_description":
        return lookup(db, Product, (Product.name, Product.code), value)
    if name == "terminal_name":
        return lookup(db, Terminal, (Terminal.name, Terminal.code), value)
    return value


def json_values(fields):
    return {key: str(value) if isinstance(value, (Decimal, date)) else value for key, value in fields.items()}


def accept(db, extraction, actor=None):
    already = db.scalar(select(Load).where(Load.document_id == extraction.document_id))
    if already:
        return already
    if not actor and not all(extraction.confidence_json.get(name, {}).get("confidence", 0) >= THRESHOLD
                             for name in extraction.fields_json):
        return None
    values = {attribute: ledger_value(db, field, extraction.fields_json.get(field))
              for field, attribute in LOAD_FIELDS.items() if field != "carrier_name"}
    load = Load(**values, document_id=extraction.document_id, extraction_id=extraction.id,
                accepted_by=actor or "auto")
    db.add(load)
    document = db.get(Document, extraction.document_id)
    before = {"document_status": document.status, "load_exists": False}
    document.status = "ACCEPTED"
    db.flush()
    db.add(AuditEvent(actor=load.accepted_by, action="LOAD_ACCEPTED", entity_type="load",
                      entity_id=load.id, before_json=before,
                      after_json=json_values(values) | {"document_status": document.status, "load_exists": True}))
    return load
