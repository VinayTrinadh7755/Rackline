from dataclasses import replace

from rackline.rules.catalog import bol_exists


def test_exact_match_required(ctx):
    assert bol_exists(ctx).status == "PASS"
    assert bol_exists(replace(ctx, load=None)).status == "FAIL"
    assert bol_exists(replace(ctx, line=replace(ctx.line, bol_number="08847321"))).status == "FAIL"
