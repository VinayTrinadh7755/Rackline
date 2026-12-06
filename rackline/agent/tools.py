from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator
from pydantic_core import to_jsonable_python
from sqlalchemy import func, select

from rackline.models import Carrier, Invoice, Load, Product, Terminal
from rackline.rules.registry import REGISTRY
from rackline.services.reporting import carrier_scorecard, renewable_volume, rule_summary

MAX_CALLS = 6
ROW_LIMIT = 50


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DateRange(ToolInput):
    date_from: date
    date_to: date

    @model_validator(mode="after")
    def valid_range(self):
        if self.date_from > self.date_to:
            raise ValueError("date_from must be on or before date_to")
        return self


class SearchLoads(DateRange):
    carrier_code: str | None = None
    product_code: str | None = None


class ExceptionSummary(ToolInput):
    group_by: Literal["carrier", "rule_code", "terminal"]
    rule_code: str | None = None
    invoice_number: str | None = None


class CarrierScorecard(ToolInput):
    carrier_code: str | None = None


class RuleExplanation(ToolInput):
    rule_code: str


def bounded(rows, total=None, **metadata):
    total = len(rows) if total is None else total
    rows = rows[:ROW_LIMIT]
    return {"rows": rows, "total": total, "shown": len(rows), "notice": f"Showing {len(rows)} of {total}",
            **metadata}


def search_loads(db, args):
    stmt = (select(Load.bol_number, Load.load_date, Carrier.code.label("carrier"),
                   Product.code.label("product"), Terminal.code.label("terminal"), Load.net_gallons)
            .join(Carrier, Load.carrier_id == Carrier.id).join(Product, Load.product_id == Product.id)
            .join(Terminal, Load.terminal_id == Terminal.id)
            .where(Load.load_date.between(args.date_from, args.date_to)))
    if args.carrier_code:
        stmt = stmt.where(Carrier.code == args.carrier_code.upper())
    if args.product_code:
        stmt = stmt.where(Product.code == args.product_code.upper())
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(Load.load_date, Load.bol_number).limit(ROW_LIMIT)).mappings()
    return bounded([dict(row) for row in rows], total)


def exception_summary(db, args):
    number = args.invoice_number.upper() if args.invoice_number else None
    found = db.scalar(select(Invoice.id).where(Invoice.invoice_number == number)) if number else None
    code = args.rule_code.upper() if args.rule_code else None
    return bounded(rule_summary(db, args.group_by, code, number),
                   invoice_found=found is not None if number else None)


def get_carrier_scorecard(db, args):
    return bounded(carrier_scorecard(db, args.carrier_code))


def get_rule_explanation(db, args):
    code = args.rule_code.upper()
    rule = REGISTRY.get(code)
    return bounded([{"code": code, "description": rule.description,
                     "business_reason": rule.evaluate.__doc__}] if rule else [])


def get_renewable_volume(db, args):
    volumes = renewable_volume(db, args.date_from, args.date_to)
    return bounded([{"product": name, "net_gallons": gallons} for name, gallons in volumes.items()],
                   net_gallons=sum(volumes.values()), date_from=args.date_from, date_to=args.date_to)


@dataclass(frozen=True)
class Tool:
    schema: type[BaseModel]
    function: Callable
    description: str


TOOLS = {
    "search_loads": Tool(SearchLoads, search_loads, "Find accepted loads in a date range, with optional filters."),
    "get_exception_summary": Tool(ExceptionSummary, exception_summary,
                                  "Count open exceptions by carrier, rule, or terminal. Optionally filter rule or invoice."),
    "get_carrier_scorecard": Tool(CarrierScorecard, get_carrier_scorecard, "Read carrier reconciliation metrics."),
    "get_rule_explanation": Tool(RuleExplanation, get_rule_explanation, "Return the business reason for a rule."),
    "get_renewable_volume": Tool(DateRange, get_renewable_volume, "Sum accepted renewable-category net gallons."),
}


class ToolRunner:
    def __init__(self, db):
        self.db = db
        self.trace = []

    def call(self, name, arguments):
        if len(self.trace) >= MAX_CALLS:
            return {"error": "Tool call budget reached"}
        entry = {"tool": name, "arguments": {}, "result": {}}
        self.trace.append(entry)
        tool = TOOLS.get(name)
        if tool is None:
            result = {"error": "Unknown ledger tool"}
        else:
            try:
                typed = tool.schema.model_validate_json(arguments) if isinstance(arguments, str) else (
                    tool.schema.model_validate(arguments)
                )
            except ValidationError:
                result = {"error": "Tool arguments did not match the input schema"}
            else:
                entry["arguments"] = typed.model_dump(mode="json")
                result = to_jsonable_python(tool.function(self.db, typed))
        entry["result"] = result
        return result

    def provider_tools(self):
        return [{"type": "function", "name": name, "description": tool.description,
                 "parameters": tool.schema.model_json_schema(), "strict": False} for name, tool in TOOLS.items()]
