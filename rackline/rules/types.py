from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import MappingProxyType
from typing import Literal, Mapping

Severity = Literal["CRITICAL", "WARNING", "REVIEW"]
Status = Literal["PASS", "FAIL", "NOT_APPLICABLE"]
Disposition = Literal["EXCEPTION", "NEEDS_VERIFICATION", "APPROVED_WITH_NOTES", "APPROVED"]


@dataclass(frozen=True)
class LoadFacts:
    bol_number: str
    product_code: str
    gross_gallons: Decimal
    net_gallons: Decimal
    temperature_f: Decimal
    load_date: date
    carrier_code: str
    terminal_code: str


@dataclass(frozen=True)
class InvoiceLineFacts:
    bol_number: str
    claimed_gallons: Decimal
    claimed_rate: Decimal
    claimed_amount: Decimal
    invoice_number: str
    period_start: date
    period_end: date


@dataclass(frozen=True)
class ContractFacts:
    rate_per_gallon: Decimal
    tolerance_pct: Decimal
    valid_from: date
    valid_to: date | None

    def covers(self, on_date: date) -> bool:
        return self.valid_from <= on_date and (self.valid_to is None or on_date <= self.valid_to)


@dataclass(frozen=True)
class ProductFacts:
    code: str
    is_renewable: bool
    fuel_family: Literal["GASOLINE", "DIESEL"]


@dataclass(frozen=True)
class FieldConfidence:
    values: Mapping[str, float]

    def __post_init__(self):
        object.__setattr__(self, "values", MappingProxyType(dict(self.values)))


@dataclass(frozen=True)
class RuleContext:
    load: LoadFacts | None
    line: InvoiceLineFacts
    contract: ContractFacts | None
    product: ProductFacts | None
    confidence: FieldConfidence
    already_billed_bols: frozenset[str]


@dataclass(frozen=True)
class Verdict:
    rule_code: str
    status: Status
    severity: Severity
    expected: str | Decimal | None
    actual: str | Decimal | None
    delta: Decimal | None
    message: str
