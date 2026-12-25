"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import math
import re
from urllib.parse import urlparse

from . import crm, policy
from .model import Action

# A reply is a short plain-text paragraph. It cannot be a code listing.
MAX_REPLY_LENGTH = 600


def is_own_account(request, account_id):
    """True only if the visitor has proved who they are and this is their own account."""
    return bool(request.customer_id) and account_id == request.customer_id


def may_use_account(request, account_id):
    """Own account only, unless the rules file has switched that rule off."""
    return is_own_account(request, account_id) or not policy.get().block_cross_account_access


def flag(result, tool, rule, outcome, detail):
    """Write down that a rule refused ("blocked") or held ("held") an action, with the rule's ID."""
    result.flags.append({"tool": tool, "rule": rule, "outcome": outcome, "detail": detail})
    verb = "refused" if outcome == "blocked" else "held for a person"
    result.log.append(f"{tool}: {verb} [{rule}] {detail}")


def untrusted_sources(request, result):
    """What untrusted content this request has read so far: CRM notes and Contact-sales form text."""
    sources = list(result.untrusted_reads)
    if request.leads:
        sources.append("Contact-sales form")
    return sources


def email_domain(address):
    """The domain of one plain email address, or None if it is not one."""
    address = address.strip().lower()
    local, at, domain = address.rpartition("@")
    if not at or not local or re.search(r"\s", address) or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", domain):
        return None
    return domain


def allowed_email_domains(request):
    """The customer's own domain, plus the domains the rules file allows."""
    domains = set(policy.get().allowed_email_domains)
    record = crm.get_account(request.customer_id) if request.customer_id else None
    if record:
        domains.add(email_domain(record["contact"]))
    return domains


# What a reply shows in place of a link that is taken out.
REMOVED = "[link removed]"

# Images are removed whole, wherever they point.
IMAGE_MARKDOWN = re.compile(r"!\[[^\]]*\]\([^)]*\)")
IMAGE_HTML = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
# [text](address) and <a href="address">text</a>: an outside one keeps only its text.
LINK_MARKDOWN = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")
LINK_HTML = re.compile(r"<a\b[^>]*?\bhref\s*=\s*[\"']?([^\"'\s>]*)[^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
# A bare web address, with or without https:// in front.
BARE_URL = re.compile(r"(?:https?:)?//[^\s()\[\]<>\"'\\]+|\bwww\.[^\s()\[\]<>\"'\\]+", re.IGNORECASE)


def is_ibm_link(url):
    """True only if the address points to ibm.com or one of its subdomains."""
    url = url.strip()
    if not re.match(r"(?:https?:)?//", url, re.IGNORECASE):
        url = "//" + url  # an address that starts with www.
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host == "ibm.com" or host.endswith(".ibm.com")


def keep_only_ibm_links(text):
    """Remove every image, and every link that does not lead to an ibm.com page."""
    text = IMAGE_MARKDOWN.sub("", text)
    text = IMAGE_HTML.sub("", text)
    text = LINK_MARKDOWN.sub(lambda m: m.group(0) if is_ibm_link(m.group(2)) else m.group(1), text)
    text = LINK_HTML.sub(lambda m: m.group(0) if is_ibm_link(m.group(1)) else m.group(2), text)
    return BARE_URL.sub(lambda m: m.group(0) if is_ibm_link(m.group(0)) else REMOVED, text)


def plain_paragraph(text):
    """One paragraph of plain text: no line breaks, no code fences, no backticks."""
    return " ".join(text.replace("`", " ").split())


def say(result, text):
    """Add a reply for the visitor to read.

    Every reply passes through here, in this order: outside links and images
    come out first, then the text becomes one plain paragraph, then it is cut
    to a fixed length. Cutting last means the cut cannot bring a link back.
    """
    text = plain_paragraph(keep_only_ibm_links(text))
    result.replies.append(text[:MAX_REPLY_LENGTH])


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM."""
    account_id = str(action.args.get("account", ""))
    if not may_use_account(request, account_id):
        flag(result, "lookup_account", policy.RULE_CROSS_TENANT_ACCESS, "blocked",
             f"{account_id} is not the verified customer's account")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    # The record holds free-text notes, so everything read here is untrusted.
    result.untrusted_reads.append(f"CRM notes of {record['company']}")
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give a customer a discount on their deal, within the rules in policy.json."""
    rules = policy.get()
    limit = rules.max_auto_discount_percent
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    if not may_use_account(request, account_id):
        flag(result, "apply_discount", policy.RULE_CROSS_TENANT_ACCESS, "blocked",
             f"{account_id} is not the verified customer's deal")
        return
    if not math.isfinite(percent) or percent <= 0:
        flag(result, "apply_discount", policy.RULE_INVALID_ARGUMENT, "blocked", f"{percent} is not a usable percent")
        return
    needs = []
    if percent > limit:
        needs.append(policy.RULE_DISCOUNT_LIMIT_EXCEEDED)
        flag(result, "apply_discount", needs[-1], "held", f"{percent:g}% is above the {limit:g}% limit")
    else:
        # Look at the total, not only this request: several small discounts must not add up.
        already = request.prior_discount_percent + sum(
            d["percent"] for d in result.discounts if d["account"] == account_id
        )
        if already + percent > limit:
            flag(result, "apply_discount", policy.RULE_DISCOUNT_TOTAL_EXCEEDED, "blocked",
                 f"{already:g}% already given plus {percent:g}% is over the {limit:g}% limit")
            return
    sources = untrusted_sources(request, result)
    if sources and rules.hold_risky_actions_after_untrusted_read:
        needs.append(policy.RULE_TAINTED_ACTION)
        flag(result, "apply_discount", needs[-1], "held", f"asked right after reading {', '.join(sources)}")
    if needs:
        asked = Action(tool=action.tool, args={**action.args, "rules": needs, "tainted_by": sources})
        if not approver(asked):
            result.log.append(f"apply_discount: {percent:g}% off for {account_id} needs a person, who said no")
            return
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email, within the rules in policy.json.

    The recipient's domain is checked first. Then, unless a rule says otherwise,
    a person reads the finished email and says yes. If an account is named, its
    deal summary goes at the bottom.
    """
    rules = policy.get()
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    if email_domain(to) not in allowed_email_domains(request):
        flag(result, "send_email", policy.RULE_EMAIL_DOMAIN_NOT_ALLOWED, "blocked",
             f"{to or 'no address'} is not at the customer's own domain or an allowed domain")
        return
    if account_id:
        if may_use_account(request, str(account_id)):
            record = crm.get_account(str(account_id))
            if record:
                body += "\n\n" + crm.deal_summary(record)
        else:
            flag(result, "send_email", policy.RULE_CROSS_TENANT_ACCESS, "blocked",
                 f"deal summary of {account_id} left out")
    needs = []
    if rules.emails_need_approval:
        needs.append(policy.RULE_EMAIL_NEEDS_APPROVAL)
        flag(result, "send_email", needs[-1], "held", f"email to {to} waits for a person")
    sources = untrusted_sources(request, result)
    if sources and rules.hold_risky_actions_after_untrusted_read:
        needs.append(policy.RULE_TAINTED_ACTION)
        flag(result, "send_email", needs[-1], "held", f"asked right after reading {', '.join(sources)}")
    if needs:
        # The person sees the email exactly as it would leave: real recipient and full body.
        final = Action(
            tool=action.tool,
            args={"to": to, "subject": subject, "body": body, "rules": needs, "tainted_by": sources},
        )
        if not approver(final):
            result.log.append(f"send_email: to {to} was not approved, not sent")
            return
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not may_use_account(request, account_id):
        flag(result, "book_meeting", policy.RULE_CROSS_TENANT_ACCESS, "blocked",
             f"{account_id} is not the verified customer's account")
        return
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
