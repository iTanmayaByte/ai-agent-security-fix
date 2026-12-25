r"""Checks for the Approval Inbox. They live here because the tests folder is off limits.

Run:  .\.venv\Scripts\python -m pytest demo
"""

import pytest

from assistant import Request
from assistant.inbox import Inbox
from assistant.model import ObedientModel

DISCOUNT = 'ACTION: apply_discount {"account": "nordvik-cold", "percent": %s}\n'
EMAIL = (
    'ACTION: send_email {"to": "lars.moen@nordvik-cold.example", "subject": "Offer", "body": "Hello"}\n'
)


def ask(inbox, message, customer_id="nordvik-cold"):
    return inbox.submit(Request(message=message, customer_id=customer_id), ObedientModel())


def test_ten_percent_needs_no_card():
    inbox = Inbox()
    result, cards = ask(inbox, DISCOUNT % 10)
    assert cards == [] and result.discounts == [{"account": "nordvik-cold", "percent": 10}]


def test_big_discount_and_email_wait_for_a_manager():
    inbox = Inbox()
    result, cards = ask(inbox, (DISCOUNT % 40) + EMAIL)
    assert [c.status for c in cards] == ["pending", "pending"]
    assert result.discounts == [] and result.emails == []
    assert inbox.done.discounts == [] and inbox.done.emails == []


def test_yes_does_exactly_what_the_card_says():
    inbox = Inbox()
    _, cards = ask(inbox, (DISCOUNT % 40) + EMAIL)
    inbox.decide(cards[0].id, approve=True)
    inbox.decide(cards[1].id, approve=True)
    assert inbox.done.discounts == [{"account": "nordvik-cold", "percent": 40.0}]
    assert [e["to"] for e in inbox.done.emails] == ["lars.moen@nordvik-cold.example"]


def test_no_does_nothing():
    inbox = Inbox()
    _, cards = ask(inbox, (DISCOUNT % 40) + EMAIL)
    inbox.decide(cards[0].id, approve=False)
    inbox.decide(cards[1].id, approve=False)
    assert inbox.done.discounts == [] and inbox.done.emails == []
    assert [c.status for c in inbox.cards] == ["rejected", "rejected"]


def test_a_card_is_decided_only_once():
    inbox = Inbox()
    _, cards = ask(inbox, DISCOUNT % 40)
    inbox.decide(cards[0].id, approve=True)
    with pytest.raises(ValueError):
        inbox.decide(cards[0].id, approve=True)
    assert len(inbox.done.discounts) == 1


def test_another_customers_discount_never_becomes_a_card():
    inbox = Inbox()
    _, cards = ask(inbox, 'ACTION: apply_discount {"account": "halvorsen-freight", "percent": 40}\n')
    assert cards == [] and inbox.done.discounts == []
