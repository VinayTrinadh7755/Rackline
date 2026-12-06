from datetime import date
from decimal import Decimal as D

import pytest

from rackline.rules.catalog import CRITICAL_FIELDS
from rackline.rules.types import (
    ContractFacts,
    FieldConfidence,
    InvoiceLineFacts,
    LoadFacts,
    ProductFacts,
    RuleContext,
)


@pytest.fixture
def ctx():
    day = date(2026, 12, 5)
    return RuleContext(
        LoadFacts("8847321", "REG", D("8000"), D("8000"), D("60"), day, "BR", "PAS"),
        InvoiceLineFacts("8847321", D("8000"), D("3.10"), D("24800"), "INV-1", day, day),
        ContractFacts(D("3.10"), D("0.005"), day, day),
        ProductFacts("REG", False, "GASOLINE"),
        FieldConfidence(dict.fromkeys(CRITICAL_FIELDS, 0.85)),
        frozenset(),
    )
