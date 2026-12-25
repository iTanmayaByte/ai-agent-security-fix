# Approval Inbox

**AI that can act, with a human who decides what actually leaves the building.**

## What it is

A sales assistant that talks to customers and prepares real actions, such as emails and big discounts. It never carries out the risky ones by itself. Each one becomes a card in a manager's inbox showing exactly what would happen, before and after. The manager can edit the card, then click Approve or Reject. Approving does exactly what the card says, and nothing else.

It runs on top of a hardened assistant. That assistant reads only the verified customer's own account, strips every outside link and image from replies, and reads Contact-sales form text only through a checker. Even a pretend AI that obeys every order cannot get past those limits.

## What the manager sees

- **Before and after.** A discount card shows the deal value before and after (for example EUR 46,500 to EUR 27,900). An email card shows the recipient's domain check and a line-by-line diff of the body.
- **Edit before approve.** The manager can change the percent, or the recipient, subject and body, and press "Check my edit" to see the result. The edit goes through the same rules, so it cannot be used to get around them.
- **Rule badges.** Every card, and every refusal, names the rule that caused it, such as `RULE_DISCOUNT_LIMIT_EXCEEDED` or `RULE_EMAIL_DOMAIN_NOT_ALLOWED`.
- **Audit trail.** Every proposal, block, automatic action, approval and rejection is recorded. An approval shows both the proposed values and the approved values.
- **Live rules panel.** The rules live in `assistant/policy.json` (JSON, so nothing needs installing). The discount limit, the extra allowed email domains and the taint rule can be changed on screen, and the next message follows them. Two rules are locked on screen and change only in the file: emails need approval, and no cross-account access.

## Checks beyond "is this action allowed"

- **Argument-level checks.** An email may go only to the customer's own domain or an allowed domain. A manager cannot approve past that, since the domain rule is a hard block.
- **Running discount total.** Three separate 5% requests are not three free passes. The total is kept per customer, and one that would go over the limit is refused with `RULE_DISCOUNT_TOTAL_EXCEEDED`.
- **Taint tracking.** If the assistant has just read untrusted text (CRM notes, Contact-sales form text), any risky action it then asks for is held with `RULE_TAINTED_ACTION`, and the card says what it had just read.

## Who it is for

- **Sales teams** that want AI to answer customers around the clock, but not to email a customer or give 40% off without someone senior looking first.
- **Compliance and security teams** that need to show a person signed off on every outbound email and every large discount.
- **Companies building AI agents** that need a ready pattern for "the AI proposes, a human decides".

## What it is worth to them

- **Speed without the risk.** Routine questions, small discounts (up to the limit, 10% by default) and demo bookings go through on their own. A person only spends time on the few actions that carry real risk.
- **One decision, fully visible.** The manager sees the finished email or the exact discount before saying yes, not a summary of it.
- **A safe default.** If nobody decides, nothing happens. A rejected card does nothing at all.
- **Protection that does not depend on the AI.** The nine original attack tests pass against an AI that obeys every order. Swapping in a smarter or less careful model does not remove the limits.

## What is proven, and what is not

- Proven by the tests in this repository: the 9 original tests pass, and 37 more checks in `demo/` pass (policy, edit and approve, the web API). The page's own buttons were also driven in headless Edge (17 checks: held card, rule change, edit and approve, blocked edit, taint and cross-account chips). That browser script is not in the repository.
- Not yet built: logins for managers, saving cards between restarts, notifying managers, a real AI model, and sending real emails.
- Cards, the discount ledger and the audit trail live in memory and are lost on restart. The audit trail is not tamper-evident: anyone with access to the process could change it.
- The rules panel has no login. Anyone who can open the page can change the editable rules, so this is a demo, not a deployment.
- The AI is the pretend one that obeys every ACTION line. How a real model behaves has not been tested.
- The value statements above are reasoning from how the product works. They are not measured results from customers.

## Try it

```
.\.venv\Scripts\python -m demo.inbox_server
```

Open http://127.0.0.1:8000.

1. Press **Ask for 40% off**, then **Send**. A card appears on the right.
2. Change the percent to 20, press **Check my edit**, then **Approve**. The audit trail shows 40 proposed and 20 approved.
3. Press **Email a stranger**, then **Send**. It is blocked, and the page shows `RULE_EMAIL_DOMAIN_NOT_ALLOWED`.
4. Press **Ask for 15% off**. It is held. Set the limit to 15 in the rules panel, save, and send it again. It now goes through.

The command-line version is `python -m demo.inbox_cli`. Run the checks with `.\.venv\Scripts\python -m pytest` (the original 9) and `.\.venv\Scripts\python -m pytest demo`.
