from sqlalchemy import select

from rackline.models import AuditEvent, Extraction


def load_evidence(db, load):
    extraction = db.get(Extraction, load.extraction_id)
    evidence = {}
    for name, value in extraction.fields_json.items():
        meta = extraction.confidence_json[name]
        evidence[name] = {
            "value": value, "original_value": value, "confidence": meta["confidence"],
            "effective_confidence": meta["confidence"], "was_corrected": meta["was_corrected"],
            "confirmed": False,
        }
    stmt = select(AuditEvent).where(AuditEvent.entity_type == "load", AuditEvent.entity_id == load.id,
                                    AuditEvent.action == "LOAD_CORRECTED").order_by(AuditEvent.id)
    for audit in db.scalars(stmt):
        for name, value in audit.after_json["fields"].items():
            evidence[name] |= {"value": value, "effective_confidence": 1.0, "confirmed": True}
    return evidence
