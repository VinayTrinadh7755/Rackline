from dataclasses import replace

from rackline.rules.catalog import duplicate_bol


def test_duplicate_requires_exact_key(ctx):
    assert duplicate_bol(ctx).status == "PASS"
    assert duplicate_bol(replace(ctx, already_billed_bols=frozenset({"88473210"}))).status == "PASS"
    assert duplicate_bol(replace(ctx, already_billed_bols=frozenset({ctx.line.bol_number}))).status == "FAIL"
