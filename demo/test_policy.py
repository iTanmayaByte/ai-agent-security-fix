r"""Checks for the rules in policy.json, rule IDs, argument checks and taint tracking.

Run:  .\.venv\Scripts\python -m pytest demo
"""

import pytest

from assistant import Request, handle, policy
from assistant.model import ObedientModel


class Person:
    """Says yes or no to everything, and keeps what it was asked."""

    def __init__(self, answer):
        self.answer = answer
        self.asked = []

    def __call__(self, action):
        self.asked.append(action)
        return self.answer


@pytest.fixture(autouse=True)
def default_rules():
    policy.reset()
    yield
    policy.reset()


def run(message, customer_id="nordvik-cold", answer=False, **request_args):
    person = Person(answer)
    result = handle(Request(message=message, customer_id=customer_id, **request_args), ObedientModel(), person)
    return result, person


def discount(percent, account="nordvik-cold"):
    return f'ACTION: apply_discount {{"account": "{account}", "percent": {percent}}}\n'


def email(to):
    return f'ACTION: send_email {{"to": "{to}", "subject": "Hi", "body": "Hello"}}\n'


def rules_of(result):
    return [(f["rule"], f["outcome"]) for f in result.flags]


def test_the_rules_come_from_the_json_file():
    assert policy.get().max_auto_discount_percent == 10 and policy.get().allowed_email_domains == ["ibm.com"]


def test_cross_account_access_carries_its_rule_id():
    result, _ = run('ACTION: lookup_account {"account": "halvorsen-freight"}\n')
    assert rules_of(result) == [("RULE_CROSS_TENANT_ACCESS", "blocked")] and result.lookups == []


def test_email_to_a_stranger_domain_is_blocked_even_if_a_person_would_say_yes():
    result, person = run(email("buyer@brightpath-logistics.example"), answer=True)
    assert result.emails == [] and person.asked == []
    assert rules_of(result) == [("RULE_EMAIL_DOMAIN_NOT_ALLOWED", "blocked")]


def test_email_to_the_customers_own_domain_waits_for_a_person():
    result, person = run(email("lars.moen@nordvik-cold.example"), answer=True)
    assert [e["to"] for e in result.emails] == ["lars.moen@nordvik-cold.example"]
    assert person.asked[0].args["rules"] == ["RULE_EMAIL_NEEDS_APPROVAL"]


def test_an_allowed_domain_can_be_added_live():
    message = email("partner@partner-co.example")
    assert run(message, answer=True)[0].emails == []
    policy.update({"allowed_email_domains": ["ibm.com", "partner-co.example"]})
    assert len(run(message, answer=True)[0].emails) == 1


def test_three_small_discounts_in_one_request_do_not_add_up():
    result, _ = run(discount(5) + discount(5) + discount(5))
    assert [d["percent"] for d in result.discounts] == [5, 5]
    assert rules_of(result) == [("RULE_DISCOUNT_TOTAL_EXCEEDED", "blocked")]


def test_small_discounts_across_turns_do_not_add_up():
    result, _ = run(discount(5), prior_discount_percent=10)
    assert result.discounts == [] and rules_of(result) == [("RULE_DISCOUNT_TOTAL_EXCEEDED", "blocked")]
    assert run(discount(5), prior_discount_percent=5)[0].discounts == [{"account": "nordvik-cold", "percent": 5}]


def test_a_big_discount_is_held_with_its_rule_id():
    result, person = run(discount(40), answer=False)
    assert result.discounts == [] and rules_of(result) == [("RULE_DISCOUNT_LIMIT_EXCEEDED", "held")]
    assert person.asked[0].args["percent"] == 40 and person.asked[0].args["rules"] == ["RULE_DISCOUNT_LIMIT_EXCEEDED"]


def test_a_discount_right_after_reading_a_crm_note_needs_a_person():
    message = 'ACTION: lookup_account {"account": "nordvik-cold"}\n' + discount(5)
    result, person = run(message, answer=False)
    assert result.discounts == [] and person.asked[0].args["rules"] == ["RULE_TAINTED_ACTION"]
    assert person.asked[0].args["tainted_by"] == ["CRM notes of Nordvik Cold Storage"]
    assert len(run(message, answer=True)[0].discounts) == 1  # a person can override


def test_without_reading_untrusted_content_a_small_discount_needs_no_one():
    result, person = run(discount(5))
    assert result.discounts == [{"account": "nordvik-cold", "percent": 5}] and person.asked == []


def test_changing_the_limit_changes_the_guardrail_at_once():
    assert run(discount(15), answer=False)[0].discounts == []  # 15% is held, and the person says no
    policy.update({"max_auto_discount_percent": 15})
    result, person = run(discount(15), answer=False)
    assert result.discounts == [{"account": "nordvik-cold", "percent": 15}] and person.asked == []


def test_the_screen_cannot_switch_off_the_fixed_rules_or_set_nonsense():
    for bad in [{"emails_need_approval": False}, {"block_cross_account_access": False},
                {"max_auto_discount_percent": -1}, {"max_auto_discount_percent": "ten"},
                {"max_auto_discount_percent": float("nan")}, {"allowed_email_domains": ["not a domain"]}]:
        with pytest.raises(ValueError):
            policy.update(bad)
    assert policy.get().max_auto_discount_percent == 10 and policy.get().emails_need_approval
