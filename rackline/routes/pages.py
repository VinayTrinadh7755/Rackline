import json
from pathlib import Path
from typing import get_args

import markdown
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from rackline.agent.service import ask as ask_ledger
from rackline.config import Settings, get_settings
from rackline.db import db_session
from rackline.models import Carrier, Document, ExceptionItem, Extraction, Invoice, InvoiceLine, Load
from rackline.rules.registry import REGISTRY
from rackline.rules.types import Severity
from rackline.services.export import workbook_bytes
from rackline.services.pipeline import diagnostics_paths
from rackline.services.reconcile import current_verdicts, lock_writes, verdict_dollars
from rackline.services.reporting import STATUS_ORDER, carrier_scorecard, invoice_summary, overview, queue
from rackline.services.resolve import ReviewConflict, resolve_exception, revision
from rackline.services.review_evidence import load_evidence
from rackline.web import templates

router = APIRouter()
BENCHMARK = Path(__file__).resolve().parents[2] / "docs" / "extraction-benchmark.md"
SUGGESTIONS = (
    "Which carrier had the most volume exceptions?",
    "How many gallons of renewable fuel did we move this period?",
    "Why was invoice INV-2026-0003 flagged?",
    "What will our fuel costs be next quarter?",
)


def render(request, name, *, status=200, **context):
    return templates.TemplateResponse(request=request, name=f"{name}.html", context=context, status_code=status)


def not_found(value, description):
    if value is None:
        raise HTTPException(404, f"{description} not found")
    return value


@router.get("/")
def home(request: Request, db: Session = Depends(db_session)):
    data = overview(db)
    dates = [(row["invoice"].period_start, row["invoice"].period_end) for row in data["invoices"]]
    period = (min(start for start, _ in dates), max(end for _, end in dates)) if dates else None
    return render(request, "overview", active="overview", data=data, period=period, statuses=STATUS_ORDER)


@router.get("/exceptions")
def exceptions(request: Request, severity: str = "", rule: str = "", db: Session = Depends(db_session)):
    severity = severity.strip().upper()
    if severity and severity not in get_args(Severity):
        raise HTTPException(422, detail="severity must be CRITICAL, WARNING, or REVIEW")
    result = queue(db, severity=severity, code=rule)
    name = "queue_rows" if request.headers.get("HX-Request") == "true" else "queue"
    return render(request, name, active="exceptions", rows=result, severity=severity,
                  selected_rule=rule, registry=REGISTRY)


def review_context(db, exception_id, settings):
    item = not_found(db.get(ExceptionItem, exception_id), "Exception")
    line = db.get(InvoiceLine, item.invoice_line_id)
    invoice = db.get(Invoice, line.invoice_id)
    carrier = db.get(Carrier, invoice.carrier_id)
    load = db.get(Load, line.load_id) if line.load_id else None
    evidence, document, diagnostics, model = {}, None, None, None
    if load:
        document = db.get(Document, load.document_id)
        extraction = db.get(Extraction, load.extraction_id)
        model = extraction.model
        evidence = load_evidence(db, load)
        diagnostics_file, _ = diagnostics_paths(settings.data_dir, document.sha256)
        if diagnostics_file.is_file():
            diagnostics = json.loads(diagnostics_file.read_text(encoding="utf-8"))
    verdicts = [{"rule": verdict, "name": REGISTRY[verdict.rule_code].description,
                 "dollars": verdict_dollars(line, verdict)} for verdict in current_verdicts(db, line)]
    return {"item": item, "line": line, "invoice": invoice, "carrier": carrier, "model": model,
            "document": document, "evidence": evidence, "diagnostics": diagnostics, "verdicts": verdicts,
            "revision": revision(db, line), "active": "exceptions"}


@router.get("/exceptions/{exception_id}")
def review(request: Request, exception_id: int, db: Session = Depends(db_session),
           settings: Settings = Depends(get_settings)):
    return render(request, "review", **review_context(db, exception_id, settings))


async def review_form(request: Request):
    form = await request.form()
    try:
        number = int(form.get("revision", ""))
        note = str(form.get("note", ""))
        action = str(form.get("action", ""))
        if len(note) > 1000:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, "Invalid review form") from exc
    return action, {name[6:]: value for name, value in form.items() if name.startswith("field_")}, (
        note, tuple(form.getlist("confirmed")), number,
    )


@router.post("/exceptions/{exception_id}")
def review_post(request: Request, exception_id: int, form=Depends(review_form), db: Session = Depends(db_session),
                settings: Settings = Depends(get_settings)):
    action, corrections, (note, confirmed, number) = form
    htmx = request.headers.get("HX-Request") == "true"
    error, status = None, 200
    try:
        with db.begin():
            lock_writes(db)
            resolve_exception(db, exception_id, action, corrections, note, confirmed=confirmed,
                              expected_revision=number)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ReviewConflict as exc:
        error, status = str(exc), 409
    except ValueError as exc:
        error, status = str(exc), 400
    if not htmx and not error:
        return RedirectResponse(f"/exceptions/{exception_id}", status_code=303)
    name = "review_panels" if htmx else "review"
    return render(request, name, status=status, error=error, **review_context(db, exception_id, settings))


@router.get("/documents/{document_id}/{kind}")
def evidence_image(document_id: int, kind: str, db: Session = Depends(db_session),
                   settings: Settings = Depends(get_settings)):
    document = not_found(db.get(Document, document_id), "Document")
    _, overlay = diagnostics_paths(settings.data_dir, document.sha256)
    candidates = {"scan": settings.data_dir / "generated" / "bols" / Path(document.filename).name,
                  "overlay": overlay}
    path = candidates.get(kind)
    if path is None or not path.is_file():
        raise HTTPException(404, "Scan image not found")
    return FileResponse(path, media_type="image/png")


@router.get("/invoices/{invoice_id}")
def invoice_detail(request: Request, invoice_id: int, db: Session = Depends(db_session)):
    invoice = not_found(db.get(Invoice, invoice_id), "Invoice")
    data = invoice_summary(db, invoice, db.get(Carrier, invoice.carrier_id))
    exceptions = {item.invoice_line_id: item.id for item in db.query(ExceptionItem).join(InvoiceLine)
                  .filter(InvoiceLine.invoice_id == invoice.id).all()}
    checks = {line.id: current_verdicts(db, line) for line in data["lines"]}
    return render(request, "invoice", active="overview", data=data, checks=checks, exceptions=exceptions)


@router.get("/carriers")
def carriers(request: Request, db: Session = Depends(db_session)):
    return render(request, "carriers", active="carriers", rows=carrier_scorecard(db))


@router.get("/benchmark")
def benchmark(request: Request):
    content = markdown.markdown(BENCHMARK.read_text(encoding="utf-8"), extensions=["tables"]) if BENCHMARK.is_file() else ""
    return render(request, "benchmark", active="benchmark", content=content)


@router.get("/reports/reconciliation.xlsx")
def export(db: Session = Depends(db_session)):
    return Response(workbook_bytes(db), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="rackline-reconciliation.xlsx"'})


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1200)


@router.get("/ask")
def ask_page(request: Request):
    return render(request, "ask", active="ask", suggestions=SUGGESTIONS)


@router.post("/ask")
def ask_json(payload: AskRequest, db: Session = Depends(db_session), settings: Settings = Depends(get_settings)):
    return ask_ledger(db, payload.question.strip(), settings)


@router.post("/ask/message")
def ask_message(request: Request, question: str = Form(min_length=1, max_length=1200),
                db: Session = Depends(db_session), settings: Settings = Depends(get_settings)):
    result = ask_ledger(db, question.strip(), settings)
    name = "ask_message" if request.headers.get("HX-Request") == "true" else "ask"
    return render(request, name, active="ask", suggestions=SUGGESTIONS, question=question, result=result)
