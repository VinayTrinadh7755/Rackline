from dataclasses import dataclass

from . import catalog as _catalog  # noqa: F401
from .registry import REGISTRY
from .types import Disposition, RuleContext, Verdict


@dataclass(frozen=True)
class RuleRun:
    verdicts: tuple[Verdict, ...]
    disposition: Disposition


def evaluate(ctx: RuleContext) -> RuleRun:
    verdicts = tuple(rule.evaluate(ctx) for rule in REGISTRY.values())
    failures = {result.severity for result in verdicts if result.status == "FAIL"}
    if "CRITICAL" in failures:
        disposition = "EXCEPTION"
    elif "REVIEW" in failures:
        disposition = "NEEDS_VERIFICATION"
    elif "WARNING" in failures:
        disposition = "APPROVED_WITH_NOTES"
    else:
        disposition = "APPROVED"
    return RuleRun(verdicts, disposition)
