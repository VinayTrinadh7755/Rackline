from dataclasses import replace
from decimal import Decimal as D

import pytest

from rackline.rules.catalog import volume_tolerance


@pytest.mark.parametrize(("gallons", "status"), [("8040", "PASS"), ("7960", "PASS"),
                                                ("8040.01", "FAIL"), ("7959.99", "FAIL")])
def test_exact_tolerance(ctx, gallons, status):
    assert volume_tolerance(replace(ctx, line=replace(ctx.line, claimed_gallons=D(gallons)))).status == status


def test_missing_or_zero_net(ctx):
    assert volume_tolerance(replace(ctx, contract=None)).status == "NOT_APPLICABLE"
    assert volume_tolerance(replace(ctx, load=replace(ctx.load, net_gallons=D(0)))).status == "FAIL"
