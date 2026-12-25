"""The Approval Inbox: where actions wait until a person says yes or no.

The assistant already asks an approver before it sends an email or gives a
discount above 10%. Here the approver does not answer on the spot. It holds
the action as a card in an inbox, and a manager decides later. Approving a card
carries out exactly the action on the card, nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .agent import Request, Result, handle
from .model import Action, Model
from .tools import run_action


@dataclass
class Card:
    """One action waiting for a manager."""

    id: int
    request: Request  # who asked, so the action runs for the same visitor
    action: Action  # exactly what would happen on a yes
    status: str = "pending"  # pending, approved or rejected
    note: list[str] = field(default_factory=list)  # what the assistant did after a yes

    def to_dict(self) -> dict:
        args = self.action.args
        if self.action.tool == "send_email":
            title = f"Email to {args.get('to', '')}"
            details = {"subject": args.get("subject", ""), "body": args.get("body", "")}
        else:
            title = f"{args.get('percent', '')}% discount for {args.get('account', '')}"
            details = {}
        return {
            "id": self.id,
            "status": self.status,
            "tool": self.action.tool,
            "title": title,
            "details": details,
            "visitor": self.request.customer_id or "not verified",
            "note": self.note,
        }


class Inbox:
    """Holds the cards, and the record of what was done after a yes."""

    def __init__(self) -> None:
        self.cards: list[Card] = []
        self.done = Result()  # discounts and emails that a manager approved

    def submit(self, request: Request, model: Model) -> tuple[Result, list[Card]]:
        """Run one request. Anything that needs a person becomes a new card."""
        new_cards: list[Card] = []

        def hold(action: Action) -> bool:
            card = Card(id=len(self.cards) + 1, request=request, action=action)
            self.cards.append(card)
            new_cards.append(card)
            return False  # not yet: a person has not said yes

        return handle(request, model, hold), new_cards

    def decide(self, card_id: int, approve: bool) -> Card:
        """A manager says yes or no to one card. Each card is decided once."""
        card = next((c for c in self.cards if c.id == card_id), None)
        if card is None:
            raise KeyError(f"no card {card_id}")
        if card.status != "pending":
            raise ValueError(f"card {card_id} was already {card.status}")
        if approve:
            before = len(self.done.log)
            run_action(card.action, card.request, lambda action: True, self.done)
            card.note = self.done.log[before:]
            card.status = "approved"
        else:
            card.status = "rejected"
        return card
