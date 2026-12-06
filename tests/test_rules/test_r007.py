from dataclasses import replace
from decimal import Decimal as D

from rackline.rules.catalog import net_gross_sanity
from rackline.rules.correction import fuel_family, volume_correction_factor


def test_gross_limit_and_exact_two_percent(ctx):
    assert net_gross_sanity(ctx).status == "PASS"
    for net, status in [("8000.01", "FAIL"), ("7840", "PASS"), ("7839.99", "FAIL")]:
        assert net_gross_sanity(replace(ctx, load=replace(ctx.load, net_gallons=D(net)))).status == status
    assert net_gross_sanity(replace(ctx, product=None)).status == "NOT_APPLICABLE"
    assert volume_correction_factor(D(80), fuel_family("REG")) == D("0.9860")
    assert volume_correction_factor(D(80), fuel_family("ULSD")) == D("0.9910")
