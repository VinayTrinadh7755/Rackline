from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Evidence(StrictModel):
    value: str | None
    confidence: Annotated[float, Field(ge=0, le=1)]
    was_corrected: bool

    @model_validator(mode="after")
    def validate_unknown(self):
        if self.value is None and (self.confidence != 0 or self.was_corrected):
            raise ValueError("Missing evidence requires zero confidence and no correction flag")
        if self.value is not None and not self.value.strip():
            raise ValueError("Use null when evidence is missing")
        return self


NUMERIC_FIELDS = {"gross_gallons", "net_gallons", "temperature_f", "api_gravity"}


def parse_load_date(value: str) -> date:
    return datetime.fromisoformat(value).date() if "T" in value or " " in value else date.fromisoformat(value)


class BOLExtraction(StrictModel):
    bol_number: Evidence
    load_date: Evidence
    terminal_name: Evidence
    carrier_name: Evidence
    scac: Evidence
    driver_name: Evidence
    truck_number: Evidence
    product_description: Evidence
    gross_gallons: Evidence
    net_gallons: Evidence
    temperature_f: Evidence
    api_gravity: Evidence

    @model_validator(mode="after")
    def validate_values(self):
        for name in NUMERIC_FIELDS:
            value = getattr(self, name).value
            if value is not None:
                try:
                    number = Decimal(value)
                except InvalidOperation as exc:
                    raise ValueError(f"{name} must be a decimal string") from exc
                if not number.is_finite():
                    raise ValueError(f"{name} must be finite")
        if self.load_date.value:
            parse_load_date(self.load_date.value)
        return self
