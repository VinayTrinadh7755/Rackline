from dataclasses import dataclass
from typing import Callable

from .types import RuleContext, Severity, Verdict


@dataclass(frozen=True)
class Rule:
    code: str
    severity: Severity
    description: str
    evaluate: Callable[[RuleContext], Verdict]


REGISTRY: dict[str, Rule] = {}


def rule(code: str, severity: Severity, description: str):
    def register(function):
        REGISTRY[code] = Rule(code, severity, description, function)
        return function

    return register
