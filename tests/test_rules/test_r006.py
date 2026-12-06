from dataclasses import replace
from datetime import timedelta

from rackline.rules.catalog import contract_window


def test_inclusive_window(ctx):
    assert contract_window(ctx).status == "PASS"
    assert contract_window(replace(ctx, contract=replace(ctx.contract, valid_to=None))).status == "PASS"
    for offset in (-1, 1):
        outside = replace(ctx.load, load_date=ctx.load.load_date + timedelta(days=offset))
        assert contract_window(replace(ctx, load=outside)).status == "FAIL"
    assert contract_window(replace(ctx, contract=None)).status == "FAIL"
    assert contract_window(replace(ctx, load=None)).status == "NOT_APPLICABLE"
