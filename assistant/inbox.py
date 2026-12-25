"""The Approval Inbox: where actions wait until a person says yes or no.

The assistant asks an approver before it sends an email, gives a discount
above the limit, or acts right after reading untrusted content. Here the
approver does not answer on the spot. It holds the action as a card in an
inbox, and a manager decides later: approve, reject, or edit and approve.

Whatever the manager approves is carried out through the same tools, so the
rules in policy.json still apply to the edited version. Every step is written
to an audit trail with both the proposed and the approved values.
"""

from __future__ import annotations

import difflib
import math
import re
from dataclasses import dataclass, field, replace
from datetime import datetime

from . import crm, policy
from .agent import Request, Result, handle
from .model import Action, Model
from .tools import allowed_email_domains, email_domain, run_action

# The details a manager may change on a card. The assistant's other details stay as they were.
EDITABLE_FIELDS = {"apply_discount": ("percent",), "send_email": ("to", "subject", "body")}
META_KEYS = ("rules", "tainted_by")  # extra information for the approver, not part of the action


def money(deal_value: str, percent: float) -> tuple[str, str] | None:
    """A deal value such as "EUR 46,500" before and after a discount, or None if it cannot be read."""
    found = re.fullmatch(r"([A-Z]{3})\s+([\d,]+)", deal_value)
    if not found:
        return None
    amount = int(found.group(2).replace(",", ""))
    return f"{found.group(1)} {amount:,.0f}", f"{found.group(1)} {amount * (1 - percent / 100):,.0f}"


def body_diff(before: str, after: str) -> list[dict]:
    """The email body line by line: same, removed (del) or added (add)."""
    old, new = before.splitlines(), after.splitlines()
    lines = []
    for tag, a1, a2, b1, b2 in difflib.SequenceMatcher(None, old, new).get_opcodes():
        if tag == "equal":
            lines += [{"tag": "same", "text": text} for text in old[a1:a2]]
        else:
            lines += [{"tag": "del", "text": text} for text in old[a1:a2]]
            lines += [{"tag": "add", "text": text} for text in new[b1:b2]]
    return lines


@dataclass
class Card:
    """One action waiting for a manager."""

    id: int
    request: Request  # who asked, so the action runs for the same visitor
    tool: str
    proposed: dict  # exactly what the assistant asked for
    rules: list[str] = field(default_factory=list)  # the rule IDs that put it here
    tainted_by: list[str] = field(default_factory=list)  # untrusted content read just before
    status: str = "pending"  # pending, approved or rejected
    edits: dict = field(default_factory=dict)  # what the manager changed before approving
    note: list[str] = field(default_factory=list)  # what the assistant did after a yes

    @property
    def action(self) -> Action:
        return Action(tool=self.tool, args=dict(self.proposed))

    @property
    def current(self) -> dict:
        """What would happen on a yes: the proposal with the manager's edits on top."""
        return {**self.proposed, **self.edits}

    def preview(self) -> dict:
        """The before and after, so a sneaky change stands out."""
        rows = []
        if self.tool == "apply_discount":
            asked, now = float(self.proposed["percent"]), float(self.current["percent"])
            rows.append({"label": "Discount", "before": f"{asked:g}% asked", "after": f"{now:g}%" + (" (edited)" if now != asked else ""),
                         "changed": now != asked})
            record = crm.get_account(self.proposed["account"])
            deal = money(record["deal_value"], now) if record else None
            if deal:
                rows.append({"label": "Deal value", "before": deal[0], "after": f"{deal[1]} (-{now:g}%)", "changed": True})
            return {"rows": rows, "body": []}
        to_before, to_after = self.proposed["to"], self.current["to"]
        domain = email_domain(to_after)
        own = email_domain(crm.get_account(self.request.customer_id)["contact"]) if self.request.customer_id in crm.ACCOUNTS else None
        where = "the customer's own domain" if domain == own else "an allowed domain" if domain in allowed_email_domains(self.request) else "NOT an allowed domain"
        rows.append({"label": "To", "before": to_before, "after": to_after, "changed": to_before != to_after})
        rows.append({"label": "Recipient domain", "before": "", "after": f"{domain} ({where})", "changed": domain != email_domain(to_before)})
        rows.append({"label": "Subject", "before": self.proposed["subject"], "after": self.current["subject"],
                     "changed": self.proposed["subject"] != self.current["subject"]})
        return {"rows": rows, "body": body_diff(self.proposed["body"], self.current["body"])}

    def to_dict(self) -> dict:
        args = self.current
        title = (f"Email to {args['to']}" if self.tool == "send_email"
                 else f"{float(args['percent']):g}% discount for {args['account']}")
        return {
            "id": self.id,
            "status": self.status,
            "tool": self.tool,
            "title": title,
            "visitor": self.request.customer_id or "not verified",
            "rules": [{"id": rule, "text": policy.RULES.get(rule, "")} for rule in self.rules],
            "tainted_by": self.tainted_by,
            "proposed": self.proposed,
            "current": args,
            "edited": bool(self.edits),
            "editable": list(EDITABLE_FIELDS[self.tool]),
            "preview": self.preview(),
            "note": self.note,
        }


class Inbox:
    """Holds the cards, the record of what was done, and the audit trail."""

    def __init__(self) -> None:
        self.cards: list[Card] = []
        self.done = Result()  # discounts and emails that really went through, by rule or after a yes
        self.ledger: dict[str, float] = {}  # discount given so far, per customer
        self.audit: list[dict] = []

    def record(self, event: str, **details) -> None:
        self.audit.append({"n": len(self.audit) + 1, "time": datetime.now().isoformat(timespec="seconds"),
                           "event": event, **details})

    def submit(self, request: Request, model: Model) -> tuple[Result, list[Card]]:
        """Run one request. Anything that needs a person becomes a new card."""
        request = replace(request, prior_discount_percent=self.ledger.get(request.customer_id or "", 0.0))
        who = request.customer_id or "not verified"
        new_cards: list[Card] = []

        def hold(action: Action) -> bool:
            proposed = {k: v for k, v in action.args.items() if k not in META_KEYS}
            card = Card(id=len(self.cards) + 1, request=request, tool=action.tool, proposed=proposed,
                        rules=list(action.args.get("rules", [])), tainted_by=list(action.args.get("tainted_by", [])))
            self.cards.append(card)
            new_cards.append(card)
            self.record("proposed", card=card.id, tool=card.tool, visitor=who, rules=card.rules,
                        tainted_by=card.tainted_by, proposed=card.proposed)
            return False  # not yet: a person has not said yes

        result = handle(request, model, hold)
        for item in result.flags:
            if item["outcome"] == "blocked":
                self.record("blocked", visitor=who, **item)
        self.done.discounts += result.discounts
        self.done.emails += result.emails
        for discount in result.discounts:
            self.ledger[discount["account"]] = self.ledger.get(discount["account"], 0.0) + discount["percent"]
            self.record("applied_automatically", visitor=who, tool="apply_discount", values=discount)
        for item in result.emails:
            self.record("applied_automatically", visitor=who, tool="send_email", values=item)
        for item in result.meetings:
            self.record("applied_automatically", visitor=who, tool="book_meeting", values=item)
        return result, new_cards

    def find(self, card_id: int) -> Card:
        card = next((c for c in self.cards if c.id == card_id), None)
        if card is None:
            raise KeyError(f"no card {card_id}")
        return card

    def preview(self, card_id: int, edits: dict) -> dict:
        """How a card would look with these edits, so a manager can check them. Nothing is saved."""
        card = self.find(card_id)
        saved, card.edits = card.edits, self.clean_edits(card, edits)
        try:
            return card.to_dict()
        finally:
            card.edits = saved

    def decide(self, card_id: int, approve: bool, edits: dict | None = None) -> Card:
        """A manager says yes or no to one card, optionally after editing it. Each card is decided once."""
        card = self.find(card_id)
        if card.status != "pending":
            raise ValueError(f"card {card_id} was already {card.status}")
        if not approve:
            card.status = "rejected"
            self.record("rejected", card=card.id, tool=card.tool, proposed=card.proposed, by="manager")
            return card

        edits = self.clean_edits(card, edits or {})
        before = card.edits
        card.edits = edits
        # The edited version goes through the same tools, so the rules apply to it too.
        # A manager's yes is a human decision, so it is not held up by the running total.
        result = Result()
        run_action(Action(tool=card.tool, args=card.current), replace(card.request, prior_discount_percent=0.0),
                   lambda action: True, result)
        refused = [item for item in result.flags if item["outcome"] == "blocked"]
        if refused:
            card.edits = before  # the card stays open so the manager can fix the edit
            self.record("approval_blocked", card=card.id, tool=card.tool, proposed=card.proposed, attempted=card.current,
                        rules=[item["rule"] for item in refused], by="manager")
            raise ValueError("; ".join(f"{item['rule']}: {item['detail']}" for item in refused))
        card.status = "approved"
        card.note = result.log
        self.done.discounts += result.discounts
        self.done.emails += result.emails
        self.done.log += result.log
        for discount in result.discounts:
            self.ledger[discount["account"]] = self.ledger.get(discount["account"], 0.0) + discount["percent"]
        self.record("approved", card=card.id, tool=card.tool, proposed=card.proposed, approved=card.current,
                    edited=sorted(k for k in card.edits if card.edits[k] != card.proposed.get(k)), by="manager")
        return card

    @staticmethod
    def clean_edits(card: Card, edits: dict) -> dict:
        """Keep only the details a manager may change, in a usable form. Unchanged values are dropped."""
        kept = {}
        for name, value in edits.items():
            if name not in EDITABLE_FIELDS[card.tool]:
                raise ValueError(f"{name} cannot be edited on this card")
            if name == "percent":
                value = float(value)
                if not math.isfinite(value) or value <= 0:
                    raise ValueError("the discount must be a number above 0")
            else:
                value = str(value)
            if value != card.proposed.get(name):
                kept[name] = value
        return kept
