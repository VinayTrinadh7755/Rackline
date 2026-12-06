import hashlib
from dataclasses import asdict

from sqlalchemy import select

from rackline.extraction.preprocess import preprocess
from rackline.extraction.providers.base import write_json
from rackline.models import Document, Extraction


def diagnostics_paths(data_dir, sha256):
    debug = data_dir / "generated" / "debug"
    return debug / f"{sha256}.json", debug / f"{sha256}.png"


def ingest(db, image_path, provider, data_dir):
    raw = image_path.read_bytes()
    sha256 = hashlib.sha256(raw).hexdigest()
    document = db.scalar(select(Document).where(Document.sha256 == sha256))
    name = provider.name if provider.name != "replay" else f"replay:{provider.source}"
    if document:
        existing = db.scalar(select(Extraction).where(Extraction.document_id == document.id,
                                                        Extraction.provider == name).order_by(Extraction.id.desc()))
        if existing:
            return existing
    processed, diagnostics, overlay = preprocess(raw)
    result = provider.extract(processed, sha256)
    diagnostics_file, overlay_file = diagnostics_paths(data_dir, sha256)
    write_json(diagnostics_file, asdict(diagnostics))
    overlay_file.write_bytes(overlay)
    if document is None:
        document = Document(filename=image_path.name, sha256=sha256, doc_type="BOL", status="EXTRACTED")
        db.add(document)
        db.flush()
    extraction = Extraction(document_id=document.id, provider=name, model=result.model,
                            fields_json=result.fields, confidence_json={
                                name: {"confidence": value, "was_corrected": result.corrections[name]}
                                for name, value in result.confidences.items()
                            }, latency_ms=result.latency_ms)
    db.add(extraction)
    db.flush()
    return extraction
