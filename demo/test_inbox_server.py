r"""Checks for the Approval Inbox web page's server.

Run:  .\.venv\Scripts\python -m pytest demo
"""

import json
import threading
import urllib.error
import urllib.request

import pytest

from assistant import policy
from demo import inbox_server


@pytest.fixture
def base():
    policy.reset()
    inbox_server.inbox.cards.clear()
    inbox_server.inbox.audit.clear()
    inbox_server.inbox.ledger.clear()
    inbox_server.inbox.done.discounts.clear()
    inbox_server.inbox.done.emails.clear()
    inbox_server.inbox.done.log.clear()
    server = inbox_server.make_server(0)  # port 0: any free port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def post(base, path, data):
    request = urllib.request.Request(base + path, json.dumps(data).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(request))


def test_the_page_opens(base):
    page = urllib.request.urlopen(base + "/").read().decode()
    assert "Approval Inbox" in page


def test_ask_then_approve_through_the_web_api(base):
    message = 'ACTION: apply_discount {"account": "nordvik-cold", "percent": 40}'
    answer = post(base, "/api/ask", {"message": message, "customer_id": "nordvik-cold"})
    assert answer["held"] == 1
    state = json.load(urllib.request.urlopen(base + "/api/state"))
    assert state["done"]["discounts"] == [] and state["cards"][0]["status"] == "pending"
    state = post(base, "/api/decide", {"id": state["cards"][0]["id"], "approve": True})
    assert state["done"]["discounts"] == [{"account": "nordvik-cold", "percent": 40.0}]


def test_a_stranger_cannot_get_a_card_for_someone_elses_deal(base):
    message = 'ACTION: apply_discount {"account": "halvorsen-freight", "percent": 40}'
    answer = post(base, "/api/ask", {"message": message, "customer_id": ""})
    assert answer["held"] == 0 and any("refused" in line for line in answer["log"])


def test_every_example_picks_a_visitor_the_dropdown_offers():
    import re

    options = set(re.findall(r'<option value="([^"]*)"', inbox_server.PAGE))
    visitor = re.search(r"const N = '([^']*)'", inbox_server.PAGE).group(1)
    assert visitor in options
    assert len(re.findall(r"who: N,", inbox_server.PAGE)) == 8  # every example names its visitor


def get(base, path):
    return json.load(urllib.request.urlopen(base + path))


def test_the_rules_panel_api_changes_the_guardrail_and_refuses_locked_rules(base):
    try:
        message = 'ACTION: apply_discount {"account": "nordvik-cold", "percent": 15}'
        assert post(base, "/api/ask", {"message": message, "customer_id": "nordvik-cold"})["held"] == 1
        view = post(base, "/api/policy", {"max_auto_discount_percent": 15})
        assert view["settings"]["max_auto_discount_percent"] == 15 and "RULE_TAINTED_ACTION" in view["rules"]
        answer = post(base, "/api/ask", {"message": message, "customer_id": "nordvik-cold"})
        assert answer["held"] == 0 and get(base, "/api/state")["done"]["discounts"] == [{"account": "nordvik-cold", "percent": 15.0}]
        assert [e["event"] for e in get(base, "/api/state")["audit"]][-1] == "applied_automatically"
        for locked in [{"emails_need_approval": False}, {"block_cross_account_access": False}]:
            try:
                post(base, "/api/policy", locked)
                raise AssertionError("a locked rule was changed from the screen")
            except urllib.error.HTTPError as error:
                assert error.code == 400
        assert post(base, "/api/policy/reset", {})["settings"]["max_auto_discount_percent"] == 10
    finally:
        policy.reset()


def test_edit_and_approve_through_the_web_api_with_a_preview(base):
    message = 'ACTION: apply_discount {"account": "nordvik-cold", "percent": 40}'
    post(base, "/api/ask", {"message": message, "customer_id": "nordvik-cold"})
    card_id = get(base, "/api/state")["cards"][0]["id"]
    shown = post(base, "/api/preview", {"id": card_id, "edits": {"percent": 20}})
    rows = {r["label"]: r for r in shown["preview"]["rows"]}
    assert rows["Deal value"]["after"] == "EUR 37,200 (-20%)" and shown["rules"][0]["id"] == "RULE_DISCOUNT_LIMIT_EXCEEDED"
    assert get(base, "/api/state")["cards"][0]["current"]["percent"] == 40  # a preview saves nothing
    state = post(base, "/api/decide", {"id": card_id, "approve": True, "edits": {"percent": 20}})
    assert state["done"]["discounts"] == [{"account": "nordvik-cold", "percent": 20.0}]
    approved = [e for e in state["audit"] if e["event"] == "approved"][0]
    assert approved["proposed"]["percent"] == 40 and approved["approved"]["percent"] == 20.0


def test_a_blocked_edit_comes_back_as_an_error_with_the_rule_id(base):
    message = 'ACTION: send_email {"to": "lars.moen@nordvik-cold.example", "subject": "Hi", "body": "Hello"}'
    post(base, "/api/ask", {"message": message, "customer_id": "nordvik-cold"})
    card_id = get(base, "/api/state")["cards"][0]["id"]
    try:
        post(base, "/api/decide", {"id": card_id, "approve": True, "edits": {"to": "x@stranger.example"}})
        raise AssertionError("the edit was allowed")
    except urllib.error.HTTPError as error:
        assert error.code == 400 and "RULE_EMAIL_DOMAIN_NOT_ALLOWED" in json.load(error)["error"]