from dataclasses import replace
from decimal import Decimal as D

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from rackline.rules.catalog import line_math


def test_exact_cent_and_half_cent(ctx):
    assert line_math(ctx).status == "PASS"
    line = replace(ctx.line, claimed_gallons=D("1"), claimed_rate=D("1.005"), claimed_amount=D("1.00"))
    assert line_math(replace(ctx, line=line)).status == "PASS"
    assert line_math(replace(ctx, line=replace(line, claimed_amount=D("1.01")))).status == "FAIL"


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.decimals(0, 20000, places=2), st.decimals(0, 20, places=6),
       st.integers(-100, 100).filter(bool))
def test_incorrect_extension_never_passes(ctx, gallons, rate, cents):
    amount = round(gallons * rate, 2) + D(cents).scaleb(-2)
    line = replace(ctx.line, claimed_gallons=gallons, claimed_rate=rate, claimed_amount=amount)
    assert line_math(replace(ctx, line=line)).status != "PASS"
