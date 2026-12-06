from decimal import Decimal

# ASTM D1250 / API MPMS 11.1 is the industry basis. These two fixed coefficients
# are a simplified linear demo approximation to the petroleum measurement tables.
# https://store.astm.org/standards/d1250
ALPHA = {"GASOLINE": Decimal("0.00070"), "DIESEL": Decimal("0.00045")}
GASOLINE_CODES = frozenset({"REG", "PREM"})


def fuel_family(product_code):
    return "GASOLINE" if product_code in GASOLINE_CODES else "DIESEL"


def volume_correction_factor(temperature_f: Decimal, family: str) -> Decimal:
    return 1 - ALPHA[family] * (temperature_f - 60)
