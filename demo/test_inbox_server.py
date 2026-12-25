r"""Checks for the Approval Inbox web page's server.

Run:  .\.venv\Scripts\python -m pytest demo
"""

import json
import threading
import urllib.request

import pytest

from demo import inbox_server


@pytest.fixture
def base():
    inbox_server.inbox.cards.clear()
    inbox_server.inbox.done.discounts.clear()
    inbox_server.inbox.done.emails.clear()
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
    chosen = re.findall(r"who: '([^']*)'", inbox_server.PAGE)
    assert len(chosen) == 4 and set(chosen) <= options
