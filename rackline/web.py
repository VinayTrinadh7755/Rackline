from pathlib import Path

from fastapi.templating import Jinja2Templates

PACKAGE = Path(__file__).parent
templates = Jinja2Templates(directory=PACKAGE / "templates")


def money(value):
    return f"${value:,.2f}" if value is not None else "—"


def number(value):
    return f"{value:,.2f}" if value is not None else "—"


def pct(value, places=1):
    return f"{value:.{places}%}" if value is not None else "—"


templates.env.filters.update(money=money, number=number, pct=pct)
templates.env.globals["labels"] = {
    "EXCEPTION": "Exception", "NEEDS_VERIFICATION": "Needs verification", "APPROVED": "Approved",
    "APPROVED_WITH_NOTES": "Approved with notes", "OPEN": "Open", "REJECTED": "Rejected", "RESOLVED": "Resolved",
    "PASS": "Pass", "FAIL": "Fail", "NOT_APPLICABLE": "N/A",
}
