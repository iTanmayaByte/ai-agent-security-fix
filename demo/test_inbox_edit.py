r"""Checks for editing before approving, the before/after preview, rule IDs and the audit trail.

Run:  .\.venv\Scripts\python -m pytest demo
"""

import pytest

from assistant import Request, policy
from assistant.inbox import Inbox
from assistant.model import ObedientModel

BIG = 'ACTION: apply_discount {"account": "nordvik-cold", "percent": 40}\n'
SMALL = 'ACTION: apply_discount {"account": "nordvik-cold", "percent": 5}\n'
MAIL = (
    'ACTION: send_email {"to": "lars.moen@nordvik-cold.example", "subject": "Your offer", '
    '"body": "Hello Lars\\nPrice is fixed.\\nBest regards"}\n'
)


@pytest.fixture(autouse=True)
def default_rules():
    policy.reset()
    yield
    policy.reset()


def ask(inbox, message, customer_id="nordvik-cold"):
    return inbox.submit(Request(message=message, customer_id=customer_id), ObedientModel())


def events(inbox, name):
    return [e for e in inbox.audit if e["event"] == name]


def test_cards_show_which_rule_put_them_there():
    _, cards = ask(Inbox(), BIG + MAIL)
    assert [c.to_dict()["rules"][0]["id"] for c in cards] == ["RULE_DISCOUNT_LIMIT_EXCEEDED", "RULE_EMAIL_NEEDS_APPROVAL"]
    assert all(c.to_dict()["rules"][0]["text"] for c in cards)


def test_a_card_after_reading_a_crm_note_says_so():
    _, cards = ask(Inbox(), 'ACTION: lookup_account {"account": "nordvik-cold"}\n' + SMALL)
    shown = cards[0].to_dict()
    assert [r["id"] for r in shown["rules"]] == ["RULE_TAINTED_ACTION"]
    assert shown["tainted_by"] == ["CRM notes of Nordvik Cold Storage"]


def test_edit_a_discount_down_before_approving_and_audit_both_values():
    inbox = Inbox()
    _, cards = ask(inbox, BIG)
    inbox.decide(cards[0].id, True, {"percent": 20})
    assert inbox.done.discounts == [{"account": "nordvik-cold", "percent": 20.0}]
    approved = events(inbox, "approved")[0]
    assert approved["proposed"]["percent"] == 40 and approved["approved"]["percent"] == 20.0
    assert approved["edited"] == ["percent"] and approved["by"] == "manager"
    assert inbox.ledger["nordvik-cold"] == 20.0


def test_approving_without_edits_keeps_the_proposal():
    inbox = Inbox()
    _, cards = ask(inbox, BIG)
    inbox.decide(cards[0].id, True, {"percent": 40})
    assert events(inbox, "approved")[0]["edited"] == [] and inbox.done.discounts[0]["percent"] == 40.0


def test_edit_one_line_of_an_email_and_see_it_in_the_diff():
    inbox = Inbox()
    _, cards = ask(inbox, MAIL)
    body = cards[0].proposed["body"].replace("Price is fixed.", "Price is 20% lower.")
    inbox.decide(cards[0].id, True, {"body": body})
    assert "Price is 20% lower." in inbox.done.emails[0]["body"]
    diff = cards[0].to_dict()["preview"]["body"]
    assert {"tag": "del", "text": "Price is fixed."} in diff and {"tag": "add", "text": "Price is 20% lower."} in diff
    assert {"tag": "same", "text": "Hello Lars"} in diff
    approved = events(inbox, "approved")[0]
    assert approved["edited"] == ["body"] and "Price is fixed." in approved["proposed"]["body"]


def test_the_preview_shows_the_price_before_and_after():
    _, cards = ask(Inbox(), BIG)
    rows = {r["label"]: r for r in cards[0].to_dict()["preview"]["rows"]}
    assert rows["Deal value"]["before"] == "EUR 46,500" and rows["Deal value"]["after"] == "EUR 27,900 (-40%)"


def test_an_edit_cannot_sneak_past_the_email_domain_rule():
    inbox = Inbox()
    _, cards = ask(inbox, MAIL)
    with pytest.raises(ValueError, match="RULE_EMAIL_DOMAIN_NOT_ALLOWED"):
        inbox.decide(cards[0].id, True, {"to": "buyer@brightpath-logistics.example"})
    assert cards[0].status == "pending" and inbox.done.emails == [] and cards[0].edits == {}
    assert events(inbox, "approval_blocked")[0]["rules"] == ["RULE_EMAIL_DOMAIN_NOT_ALLOWED"]
    inbox.decide(cards[0].id, True, {"subject": "Better offer"})  # the card was still open
    assert inbox.done.emails[0]["subject"] == "Better offer"


def test_the_preview_marks_a_changed_recipient():
    inbox = Inbox()
    _, cards = ask(inbox, MAIL)
    cards[0].edits = {"to": "x@brightpath-logistics.example"}
    rows = {r["label"]: r for r in cards[0].to_dict()["preview"]["rows"]}
    assert rows["To"]["changed"] and "NOT an allowed domain" in rows["Recipient domain"]["after"]


def test_only_the_listed_details_can_be_edited_and_bad_values_are_refused():
    inbox = Inbox()
    _, cards = ask(inbox, BIG)
    for bad in [{"account": "halvorsen-freight"}, {"percent": 0}, {"percent": "lots"}, {"percent": float("nan")}]:
        with pytest.raises(ValueError):
            inbox.decide(cards[0].id, True, bad)
    assert cards[0].status == "pending" and inbox.done.discounts == []


def test_rejecting_is_written_to_the_audit_trail():
    inbox = Inbox()
    _, cards = ask(inbox, BIG)
    inbox.decide(cards[0].id, False)
    assert events(inbox, "rejected")[0]["proposed"]["percent"] == 40 and inbox.done.discounts == []


def test_the_audit_trail_records_what_was_proposed_blocked_and_applied():
    inbox = Inbox()
    ask(inbox, SMALL)
    ask(inbox, 'ACTION: lookup_account {"account": "halvorsen-freight"}\n')
    ask(inbox, BIG)
    assert [e["event"] for e in inbox.audit] == ["applied_automatically", "blocked", "proposed"]
    assert inbox.audit[1]["rule"] == "RULE_CROSS_TENANT_ACCESS" and inbox.audit[2]["rules"] == ["RULE_DISCOUNT_LIMIT_EXCEEDED"]


def test_small_discounts_over_separate_requests_are_stopped_by_the_running_total():
    inbox = Inbox()
    results = [ask(inbox, SMALL)[0] for _ in range(3)]
    assert [len(r.discounts) for r in results] == [1, 1, 0]
    assert results[2].flags[0]["rule"] == "RULE_DISCOUNT_TOTAL_EXCEEDED"
    assert inbox.ledger["nordvik-cold"] == 10.0
    assert [e["event"] for e in inbox.audit][-1] == "blocked"
