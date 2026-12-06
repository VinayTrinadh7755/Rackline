from decimal import Decimal

from .correction import volume_correction_factor
from .registry import REGISTRY, rule
from .types import Verdict

CRITICAL_FIELDS = ("bol_number", "net_gallons", "load_date", "scac", "product_description")
CONFIDENCE_THRESHOLD = Decimal("0.85")


def verdict(code, passed, message, expected=None, actual=None, delta=None):
    status = "NOT_APPLICABLE" if passed is None else ("PASS" if passed else "FAIL")
    return Verdict(code, status, REGISTRY[code].severity, expected, actual, delta, message)


@rule("R001", "CRITICAL", "BOL exists")
def bol_exists(ctx):
    """Require accepted terminal evidence before paying a carrier for a shipment."""
    found = ctx.load is not None and ctx.load.bol_number == ctx.line.bol_number
    return verdict("R001", found, "Match an accepted load", ctx.line.bol_number,
                   ctx.load.bol_number if ctx.load else None)


@rule("R002", "CRITICAL", "Volume tolerance")
def volume_tolerance(ctx):
    """Allow ordinary meter drift while routing material quantity discrepancies to review."""
    if ctx.load is None or ctx.contract is None:
        return verdict("R002", None, "Accepted load and contract required")
    net = ctx.load.net_gallons
    spread = ctx.line.claimed_gallons - net
    allowed = net * ctx.contract.tolerance_pct
    return verdict("R002", net > 0 and abs(spread) <= allowed, f"Allowed variance: ±{allowed:.4f} gal",
                   net, ctx.line.claimed_gallons, spread)


@rule("R003", "CRITICAL", "Rate match")
def rate_match(ctx):
    """Pay the rate agreed on the load date, even when the rate changes within a billing period."""
    if ctx.load is None or ctx.contract is None or not ctx.contract.covers(ctx.load.load_date):
        return verdict("R003", None, "Effective contract required")
    expected = ctx.contract.rate_per_gallon
    actual = ctx.line.claimed_rate
    return verdict("R003", actual == expected, "Compare the billed and effective rates", expected,
                   actual, actual - expected)


@rule("R004", "CRITICAL", "Line math")
def line_math(ctx):
    """Catch extension errors so the line charge agrees with the units and rate invoiced."""
    expected = round(ctx.line.claimed_gallons * ctx.line.claimed_rate, 2)
    actual = ctx.line.claimed_amount
    return verdict("R004", actual == expected, "Check the invoice extension", expected, actual,
                   actual - expected)


@rule("R005", "CRITICAL", "Duplicate BOL")
def duplicate_bol(ctx):
    """Prevent two invoices from charging for the same terminal shipment."""
    duplicate = ctx.line.bol_number in ctx.already_billed_bols
    return verdict("R005", not duplicate, "Check other invoices", "First billing",
                   "Previously billed" if duplicate else "First billing")


@rule("R006", "CRITICAL", "Contract window")
def contract_window(ctx):
    """Hold charges for loads outside a signed rate window until coverage can be verified."""
    if ctx.load is None:
        return verdict("R006", None, "Accepted load required")
    actual = ctx.load.load_date.isoformat()
    if ctx.contract is None:
        return verdict("R006", False, "No contract exists for this carrier and product", "Valid contract", actual)
    window = f"{ctx.contract.valid_from} to {ctx.contract.valid_to or 'open'}"
    return verdict("R006", ctx.contract.covers(ctx.load.load_date), "Check effective dates", window, actual)


@rule("R007", "WARNING", "Net/gross sanity")
def net_gross_sanity(ctx):
    """Surface a suspect temperature correction for a reviewer without blocking payment."""
    if ctx.load is None or ctx.product is None:
        return verdict("R007", None, "Accepted load and fuel family required")
    gross, net = ctx.load.gross_gallons, ctx.load.net_gallons
    expected = gross * volume_correction_factor(ctx.load.temperature_f, ctx.product.fuel_family)
    passed = expected > 0 and 0 < net <= gross and abs(net - expected) <= expected * Decimal("0.02")
    return verdict("R007", passed, "Check temperature-adjusted volume and the gross limit", expected, net,
                   net - expected)


@rule("R008", "REVIEW", "Extraction confidence")
def extraction_confidence(ctx):
    """Ask a reviewer to confirm uncertain scan evidence before relying on it for payment."""
    if ctx.load is None:
        return verdict("R008", None, "Accepted load required")
    low = [field for field in CRITICAL_FIELDS
           if Decimal(str(ctx.confidence.values.get(field, 0))) < CONFIDENCE_THRESHOLD]
    return verdict("R008", not low, "Confirm evidence used by critical rules", "≥ 0.85 per field",
                   ", ".join(low) or "All critical fields meet threshold")
