import json
import re
from decimal import Decimal
from pathlib import Path

from openai import OpenAI
from sqlalchemy import select

from rackline.agent.tools import MAX_CALLS, ToolRunner
from rackline.models import Invoice

FORECAST = re.compile(r"\b(forecast|predict|prediction|future cost|will .*cost|costs? .*next (quarter|month|year))\b",
                      re.IGNORECASE)
DECLINE = "I can report recorded ledger activity. This ledger has no data to forecast future fuel costs."
OUTSIDE = "The available ledger tools could not answer that question. Try a load, invoice, carrier, rule, or volume query."


def latest_period(db):
    invoice = db.scalar(select(Invoice).order_by(Invoice.period_end.desc(), Invoice.id.desc()).limit(1))
    return (invoice.period_start.isoformat(), invoice.period_end.isoformat()) if invoice else None


def money_or_gallons(value):
    return f"{Decimal(value):,.2f}"


def offline_answer(runner, question, period):
    lower = question.lower()
    invoice = re.search(r"\bINV-\d{4}-\d+\b", question, re.IGNORECASE)
    rule = re.search(r"\bR00[1-8]\b", question, re.IGNORECASE)
    if invoice:
        number = invoice.group().upper()
        result = runner.call("get_exception_summary", {"group_by": "rule_code", "invoice_number": number})
        if not result["invoice_found"]:
            return f"I couldn't find {number} in the ledger."
        if not result["rows"]:
            return f"{number} has no open reconciliation exceptions."
        reasons = []
        for row in result["rows"][:MAX_CALLS - 1]:
            explanation = runner.call("get_rule_explanation", {"rule_code": row["group"]})["rows"][0]
            reasons.append(f'{row["group"]} {row["description"]} ({row["count"]}): {explanation["business_reason"]}')
        extra = f' The trace lists all {result["total"]} flagged rule codes.' if result["total"] > len(reasons) else ""
        return f"{number} has open findings. " + " ".join(reasons) + extra
    if rule and any(word in lower for word in ("why", "explain", "what")):
        row = runner.call("get_rule_explanation", {"rule_code": rule.group()})["rows"][0]
        return f'{row["code"]} {row["description"]}. {row["business_reason"]}'
    if "volume" in lower and "exception" in lower and "carrier" in lower:
        result = runner.call("get_exception_summary", {"group_by": "carrier", "rule_code": "R002"})
        if not result["rows"]:
            return "No carriers have open volume exceptions."
        most = result["rows"][0]["count"]
        carriers = ", ".join(row["group"] for row in result["rows"] if row["count"] == most)
        return f"{carriers} led with {most} open R002 volume exceptions."
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", question)
    bounds = dates[:2] if len(dates) >= 2 else period
    if "renewable" in lower and any(term in lower for term in ("volume", "gallon", "fuel", "move")):
        if not bounds:
            return "There is no recorded billing period in the ledger."
        result = runner.call("get_renewable_volume", {"date_from": bounds[0], "date_to": bounds[1]})
        if "error" in result:
            return "Please provide a valid start and end date."
        return (f'We moved {money_or_gallons(result["net_gallons"])} net gallons of renewable-category fuel '
                f'from {result["date_from"]} through {result["date_to"]}.')
    if "scorecard" in lower:
        result = runner.call("get_carrier_scorecard", {})
        names = ", ".join(row["carrier"] for row in result["rows"])
        return f'{result["notice"]} carrier scorecards. {names}.' if names else "No carrier scorecards are available."
    if "load" in lower and bounds:
        result = runner.call("search_loads", {"date_from": bounds[0], "date_to": bounds[1]})
        if "error" in result:
            return "Please provide a valid start and end date."
        return f'{result["notice"]} accepted loads from {bounds[0]} through {bounds[1]}.'
    if "exception" in lower:
        group = "terminal" if "terminal" in lower else "rule_code"
        result = runner.call("get_exception_summary", {"group_by": group})
        labels = ", ".join(f'{row["group"]}: {row["count"]}' for row in result["rows"])
        return f'{result["notice"]} groups of open exceptions. {labels}.' if labels else "No open exceptions."
    return OUTSIDE


def live_answer(runner, question, period, settings):
    if settings.openai_api_key is None:
        raise ValueError("OPENAI_API_KEY is required for the live ops agent")
    client = OpenAI(api_key=settings.openai_api_key.get_secret_value(), timeout=35)
    instructions = Path(__file__).with_name("prompt.txt").read_text(encoding="utf-8")
    instructions += f"\nThe last billing window in the ledger is {period}."
    tools = runner.provider_tools()
    previous = None
    inputs = question
    for _ in range(MAX_CALLS + 1):
        remaining = MAX_CALLS - len(runner.trace)
        response = client.responses.create(model=settings.openai_model, instructions=instructions,
                                           input=inputs, previous_response_id=previous,
                                           tools=tools if remaining else [], parallel_tool_calls=False,
                                           max_output_tokens=1400)
        calls = [event for event in response.output if event.type == "function_call"]
        if not calls:
            return response.output_text if runner.trace and response.output_text else OUTSIDE
        if len(calls) > remaining:
            return "The lookup reached its six-call limit. Narrow the question and try again."
        inputs = [{"type": "function_call_output", "call_id": call.call_id,
                   "output": json.dumps(runner.call(call.name, call.arguments))} for call in calls]
        previous = response.id
    return OUTSIDE


def ask(db, question, settings):
    if FORECAST.search(question):
        return {"answer": DECLINE, "tool_trace": []}
    connection = db.connection()
    connection.exec_driver_sql("PRAGMA query_only=ON")
    runner = ToolRunner(db)
    try:
        period = latest_period(db)
        answer = (live_answer(runner, question, period, settings) if settings.agent_provider == "openai"
                  else offline_answer(runner, question, period))
    finally:
        connection.exec_driver_sql("PRAGMA query_only=OFF")
    return {"answer": answer, "tool_trace": runner.trace}
