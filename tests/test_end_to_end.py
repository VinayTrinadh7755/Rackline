import json
import os
import shutil
import subprocess
import sys
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from rackline.agent.tools import MAX_CALLS, ToolRunner, bounded
from rackline.config import Settings, get_settings
from rackline.db import db_session, init_db, make_engine
from rackline.extraction.providers.replay_provider import ReplayProvider
from rackline.main import app
from rackline.models import (
    AuditEvent,
    ExceptionItem,
    Extraction,
    Invoice,
    InvoiceLine,
    Load,
    RuleResult,
    VoiceNote,
)
from rackline.services.demo import measure, run_demo
from rackline.services.reconcile import current_verdicts
from rackline.services.resolve import revision

SOURCE_DATA = Path(__file__).parents[1] / "data"


def sessions_for(path):
    return sessionmaker(make_engine(f"sqlite:///{path.as_posix()}"), expire_on_commit=False)


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    root = tmp_path_factory.mktemp("rackline")
    for folder in ("fixtures", "cassettes"):
        shutil.copytree(SOURCE_DATA / folder, root / folder)
    path = root / "rackline.db"
    settings = Settings(_env_file=None, data_dir=root, database_url=f"sqlite:///{path.as_posix()}",
                        extraction_provider="replay", replay_source="fixture", agent_provider="replay",
                        anthropic_api_key=None, openai_api_key=None)
    sessions = sessions_for(path)
    init_db(sessions.kw["bind"])
    truth, _, outcome = run_demo(settings, sessions)
    yield settings, path, truth, outcome
    sessions.kw["bind"].dispose()


@pytest.fixture
def web(seeded, tmp_path, monkeypatch):
    monkeypatch.setattr("rackline.main.init_db", lambda: None)
    settings, path, truth, _ = seeded
    copied = tmp_path / "rackline.db"
    shutil.copy2(path, copied)
    sessions = sessions_for(copied)

    def database():
        with sessions() as db:
            yield db

    with TestClient(app) as client:
        app.dependency_overrides[db_session] = database
        app.dependency_overrides[get_settings] = lambda: settings
        try:
            yield client, sessions, truth
        finally:
            app.dependency_overrides.clear()
            sessions.kw["bind"].dispose()


def test_all_planted_defects_and_negative_controls(seeded):
    _, path, truth, outcome = seeded
    assert outcome.expected == outcome.detected == 10
    assert outcome.controls_flagged == 0
    assert outcome.extra_critical_findings == 1
    assert outcome.counts == truth["dispositions"]
    sessions = sessions_for(path)
    with sessions() as db:
        assert measure(db, truth) == outcome
        assert db.scalar(select(func.count(Extraction.id))) == 30
        assert db.scalar(select(func.count(Load.id))) == 30
        assert db.scalar(select(func.count(RuleResult.id))) == 32 * 8
        assert db.scalar(select(func.count(VoiceNote.id))) == 3
        accepted = db.scalars(select(AuditEvent).where(AuditEvent.action == "LOAD_ACCEPTED")).all()
        assert len(accepted) == 30
        for event in accepted:
            assert event.before_json == {"document_status": "EXTRACTED", "load_exists": False}
            assert event.after_json["document_status"] == "ACCEPTED"
            assert event.after_json["load_exists"] is True
        for control in truth["in_tolerance"]:
            line = db.scalar(select(InvoiceLine).join(Invoice).where(
                Invoice.invoice_number == control["invoice_number"], InvoiceLine.bol_number == control["bol_number"],
            ))
            assert next(r for r in current_verdicts(db, line) if r.rule_code == "R002").status == "PASS"
        for line in db.scalars(select(InvoiceLine).join(Invoice)
                               .where(Invoice.invoice_number.in_(truth["clean_invoices"]))):
            assert line.disposition == "APPROVED"
            assert all(rule.status == "PASS" for rule in current_verdicts(db, line))
    sessions.kw["bind"].dispose()


def test_demo_cli_uses_the_existing_manifest_as_its_baseline(seeded, tmp_path):
    settings, database, _, _ = seeded
    for folder in ("fixtures", "cassettes"):
        shutil.copytree(settings.data_dir / folder, tmp_path / folder)
    copy = tmp_path / "validation.db"
    shutil.copyfile(database, copy)
    manifest = tmp_path / "fixtures" / "ground_truth.json"
    expected = json.loads(manifest.read_text(encoding="utf-8"))
    defect = expected["defects"][0]
    defect["rule_code"] = "R001"
    edited = json.dumps(expected).encode()
    manifest.write_bytes(edited)

    result = subprocess.run(
        [sys.executable, "-m", "rackline.cli", "demo"],
        env=os.environ | {"DATA_DIR": str(tmp_path), "DATABASE_URL": f"sqlite:///{copy.as_posix()}"},
        capture_output=True,
        text=True,
        timeout=240,
    )
    assert result.returncode == 1
    assert f"Missed R001: {defect['invoice_number']}, BOL {defect['bol_number']}" in result.stdout
    assert "demo reconciliation did not match ground truth" in result.stderr
    assert manifest.read_bytes() == edited


def test_keyless_pages_filters_and_workbook(web):
    client, _, _ = web
    for url in ("/", "/exceptions", "/invoices/3", "/carriers", "/ask", "/benchmark"):
        assert client.get(url).status_code == 200
    assert client.get("/health").json()["db"] == "ok"
    filtered = client.get("/exceptions?severity=REVIEW&rule=R008", headers={"HX-Request": "true"})
    assert "8847328" in filtered.text and "8847321" not in filtered.text
    critical = client.get("/exceptions?severity=critical")
    assert critical.status_code == 200
    assert critical.text == client.get("/exceptions?severity=CRITICAL").text
    assert "8847321" in critical.text and "8847328" not in critical.text
    invalid = client.get("/exceptions?severity=banana")
    assert invalid.status_code == 422
    assert "severity must be" in invalid.json()["detail"]
    assert client.get("/exceptions/999999").status_code == 404
    report = client.get("/reports/reconciliation.xlsx")
    assert report.status_code == 200
    workbook = load_workbook(BytesIO(report.content))
    assert workbook.sheetnames == ["Summary", "Exceptions", "Carrier scorecard"]
    assert len(workbook["Exceptions"].conditional_formatting) == 1


def find_review(db, bol):
    item, line = db.execute(select(ExceptionItem, InvoiceLine).join(InvoiceLine).where(
        InvoiceLine.bol_number == bol,
    )).one()
    return item.id, line.id, line.load_id, revision(db, line)


def test_review_corrects_handwriting_in_place_and_appends_verdicts(web):
    client, sessions, truth = web
    bol = truth["review_examples"]["misread_net"]
    scan = next(row for row in truth["bols"] if row["fields"]["bol_number"] == bol)
    correct_net = scan["fields"]["net_gallons"]
    with sessions() as db:
        item_id, line_id, load_id, version = find_review(db, bol)
        load = db.get(Load, load_id)
        document_id, evidence_id = load.document_id, load.extraction_id
        before = [(rule.id, rule.status) for rule in current_verdicts(db, db.get(InvoiceLine, line_id))]
    review_url = f"/exceptions/{item_id}"
    review = client.get(review_url)
    assert review.status_code == 200
    assert ">RULE<" in review.text and ">AI<" in review.text and "Handwritten" in review.text
    for kind in ("scan", "overlay"):
        picture = client.get(f"/documents/{document_id}/{kind}")
        assert picture.status_code == 200 and picture.content.startswith(b"\x89PNG\r\n\x1a\n")
    patched = client.post(review_url, headers={"HX-Request": "true"},
                          data={"action": "correct", "revision": version, "field_net_gallons": correct_net,
                                "note": "Verified the handwritten amount"})
    assert patched.status_code == 200
    assert patched.text.lstrip().startswith('<div id="review-panels">')
    assert "Review closed" in patched.text
    with sessions() as db:
        assert db.get(Load, load_id).net_gallons == Decimal(correct_net)
        assert db.get(Extraction, evidence_id).fields_json["net_gallons"] != correct_net
        assert db.get(InvoiceLine, line_id).disposition == "APPROVED"
        assert all(db.get(RuleResult, rule_id).status == status for rule_id, status in before)
        assert db.scalar(select(func.count(RuleResult.id)).where(RuleResult.invoice_line_id == line_id)) == 16
    duplicate = client.post(review_url, data={"action": "reject", "revision": version})
    assert duplicate.status_code == 409


def test_confirming_low_confidence_and_manual_rejection(web):
    client, sessions, truth = web
    with sessions() as db:
        uncertain_id, uncertain_line, _, version = find_review(db, truth["review_examples"]["low_confidence"])
        absent_id, absent_line, _, absent_version = find_review(db, "9999999")
    confirmed = client.post(f"/exceptions/{uncertain_id}", follow_redirects=False, data={
        "action": "correct", "revision": version, "confirmed": "net_gallons",
    })
    rejected = client.post(f"/exceptions/{absent_id}", follow_redirects=False, data={
        "action": "reject", "revision": absent_version, "note": "Shipment is missing",
    })
    assert confirmed.status_code == rejected.status_code == 303
    with sessions() as db:
        assert db.get(InvoiceLine, uncertain_line).disposition == "APPROVED"
        assert db.get(InvoiceLine, absent_line).disposition == "REJECTED"


@pytest.mark.parametrize(("question", "expected", "calls"), [
    ("Which carrier had the most volume exceptions?", "Braxton Fuel Logistics led with 4", 1),
    ("How many gallons of renewable fuel did we move this period?", "96,732.74 net gallons", 1),
    ("Why was invoice INV-2026-0003 flagged?", "R005 Duplicate BOL", 6),
    ("What will our fuel costs be next quarter?", "no data to forecast", 0),
])
def test_ops_agent_grounding_and_forecast_refusal(web, question, expected, calls):
    client, _, _ = web
    response = client.post("/ask", json={"question": question})
    assert response.status_code == 200
    report = response.json()
    assert expected in report["answer"]
    assert len(report["tool_trace"]) == calls
    rendered = client.post("/ask/message", headers={"HX-Request": "true"}, data={"question": question})
    assert rendered.status_code == 200
    assert ("Tool trace" if calls else "No tools called") in rendered.text


def test_tool_limits_and_missing_replay(web, tmp_path):
    _, sessions, _ = web
    result = bounded(list(range(312)))
    assert (result["shown"], result["total"], result["notice"]) == (50, 312, "Showing 50 of 312")
    with sessions() as db:
        runner = ToolRunner(db)
        assert "error" in runner.call("get_exception_summary", {"group_by": "unsupported"})
        for _ in range(MAX_CALLS - 1):
            assert runner.call("get_rule_explanation", {"rule_code": "R002"})["total"] == 1
        assert runner.call("get_rule_explanation", {"rule_code": "R003"}) == {"error": "Tool call budget reached"}
        assert len(runner.trace) == MAX_CALLS
    with pytest.raises(FileNotFoundError, match=r"missing\.fixture\.json"):
        ReplayProvider(tmp_path).extract(b"", "missing")
