from dataclasses import replace
from decimal import Decimal as D

from rackline.rules.catalog import rate_match


def test_exact_contract_rate(ctx):
    assert rate_match(ctx).status == "PASS"
    line = replace(ctx.line, claimed_rate=D("3.100001"))
    assert rate_match(replace(ctx, line=line)).status == "FAIL"
    assert rate_match(replace(ctx, contract=None)).status == "NOT_APPLICABLE"
