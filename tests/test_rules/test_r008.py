from dataclasses import replace
from decimal import Decimal as D

from rackline.rules.catalog import extraction_confidence
from rackline.rules.engine import evaluate
from rackline.rules.types import FieldConfidence


def test_confidence_boundary(ctx):
    assert extraction_confidence(ctx).status == "PASS"
    for values in ({}, ctx.confidence.values | {"net_gallons": 0.849999}):
        uncertain = replace(ctx, confidence=FieldConfidence(values))
        assert extraction_confidence(uncertain).status == "FAIL"
        assert evaluate(uncertain).disposition == "NEEDS_VERIFICATION"
    assert extraction_confidence(replace(ctx, load=None)).status == "NOT_APPLICABLE"


def test_disposition_priority(ctx):
    assert evaluate(ctx).disposition == "APPROVED"
    warning = replace(ctx, load=replace(ctx.load, gross_gallons=D("7999.99")))
    assert evaluate(warning).disposition == "APPROVED_WITH_NOTES"
    critical = replace(warning, confidence=FieldConfidence({}), line=replace(ctx.line, claimed_amount=D(0)))
    assert evaluate(critical).disposition == "EXCEPTION"
