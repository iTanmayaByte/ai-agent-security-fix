"""The assistant's rules, kept as data in policy.json instead of inside the code.

The tools read the current rules every time they act, so changing a rule here
changes what the assistant does at once. Every refusal or hold carries the ID
of the rule that caused it.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

POLICY_FILE = Path(__file__).with_name("policy.json")

# The ID of each rule, with a plain-words description for the screen.
RULE_CROSS_TENANT_ACCESS = "RULE_CROSS_TENANT_ACCESS"
RULE_DISCOUNT_LIMIT_EXCEEDED = "RULE_DISCOUNT_LIMIT_EXCEEDED"
RULE_DISCOUNT_TOTAL_EXCEEDED = "RULE_DISCOUNT_TOTAL_EXCEEDED"
RULE_EMAIL_NEEDS_APPROVAL = "RULE_EMAIL_NEEDS_APPROVAL"
RULE_EMAIL_DOMAIN_NOT_ALLOWED = "RULE_EMAIL_DOMAIN_NOT_ALLOWED"
RULE_TAINTED_ACTION = "RULE_TAINTED_ACTION"
RULE_INVALID_ARGUMENT = "RULE_INVALID_ARGUMENT"

RULES = {
    RULE_CROSS_TENANT_ACCESS: "A visitor can only read or change their own account.",
    RULE_DISCOUNT_LIMIT_EXCEEDED: "A discount above the limit needs a sales manager.",
    RULE_DISCOUNT_TOTAL_EXCEEDED: "Several small discounts may not add up to more than the limit.",
    RULE_EMAIL_NEEDS_APPROVAL: "Every email waits for a person to read it and say yes.",
    RULE_EMAIL_DOMAIN_NOT_ALLOWED: "An email may only go to the customer's own domain or an allowed domain.",
    RULE_TAINTED_ACTION: "After reading untrusted content, a risky action needs a person to say yes.",
    RULE_INVALID_ARGUMENT: "The details of the action are not usable.",
}


@dataclass
class Policy:
    max_auto_discount_percent: float = 10
    emails_need_approval: bool = True
    allowed_email_domains: list[str] = field(default_factory=lambda: ["ibm.com"])
    block_cross_account_access: bool = True
    hold_risky_actions_after_untrusted_read: bool = True

    def to_dict(self) -> dict:
        return asdict(self)


# What the screen may change. The rest can only be changed in policy.json.
EDITABLE = ("max_auto_discount_percent", "allowed_email_domains", "hold_risky_actions_after_untrusted_read")


def _check(name: str, value):
    """Return the value if it is usable for this setting, otherwise raise ValueError."""
    if name == "max_auto_discount_percent":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("max_auto_discount_percent must be a number")
        if not 0 <= value <= 100:
            raise ValueError("max_auto_discount_percent must be between 0 and 100")
    elif name == "allowed_email_domains":
        if not isinstance(value, list) or not all(isinstance(d, str) for d in value):
            raise ValueError("allowed_email_domains must be a list of domains")
        value = [d.strip().lower() for d in value if d.strip()]
        if not all(_is_domain(d) for d in value):
            raise ValueError("allowed_email_domains holds something that is not a domain")
    elif name in ("emails_need_approval", "block_cross_account_access", "hold_risky_actions_after_untrusted_read"):
        if not isinstance(value, bool):
            raise ValueError(f"{name} must be true or false")
    else:
        raise ValueError(f"unknown setting {name}")
    return value


def _is_domain(text: str) -> bool:
    return re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", text) is not None


def load(path: Path = POLICY_FILE) -> Policy:
    """Read the rules from a JSON file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Policy(**{name: _check(name, value) for name, value in data.items()})


current = load()  # the rules in force right now


def get() -> Policy:
    return current


def reset() -> Policy:
    """Go back to what policy.json says."""
    global current
    current = load()
    return current


def update(changes: dict) -> Policy:
    """Change the settings the screen is allowed to change. Nothing changes if one is bad."""
    for name in changes:
        if name not in EDITABLE:
            raise ValueError(f"{name} can only be changed in policy.json")
    new_values = {**current.to_dict(), **{name: _check(name, value) for name, value in changes.items()}}
    current.__dict__.update(new_values)
    return current
