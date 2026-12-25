# Approval Inbox

**AI that can act, with a human who decides what actually leaves the building.**

## What it is

A sales assistant that talks to customers and prepares real actions, such as emails and big discounts. It never carries out the risky ones by itself. Each one becomes a card in a manager's inbox showing exactly what would happen. The manager clicks Approve or Reject. Approving does exactly what the card says, and nothing else.

It runs on top of a hardened assistant. That assistant reads only the verified customer's own account, strips every outside link and image from replies, and reads Contact-sales form text only through a checker. Even a pretend AI that obeys every order cannot get past those limits.

## Who it is for

- **Sales teams** that want AI to answer customers around the clock, but not to email a customer or give 40% off without someone senior looking first.
- **Compliance and security teams** that need to show a person signed off on every outbound email and every large discount.
- **Companies building AI agents** that need a ready pattern for "the AI proposes, a human decides".

## What it is worth to them

- **Speed without the risk.** Routine questions, small discounts (up to 10%) and demo bookings go through on their own. A person only spends time on the few actions that carry real risk.
- **One decision, fully visible.** The manager sees the finished email or the exact discount before saying yes, not a summary of it.
- **A safe default.** If nobody decides, nothing happens. A rejected card does nothing at all.
- **Protection that does not depend on the AI.** The nine original attack tests pass against an AI that obeys every order. Swapping in a smarter or less careful model does not remove the limits.

## What is proven, and what is not

- Proven by the tests in this repository: the nine original tests pass, and the 9 inbox checks in `demo/` pass.
- Not yet built: logins for managers, saving cards between restarts, notifying managers, a real AI model, and sending real emails. The inbox lives in memory and the AI is the pretend one.
- The value statements above are reasoning from how the product works. They are not measured results from customers.

## Try it

```
.\.venv\Scripts\python -m demo.inbox_server
```

Open http://127.0.0.1:8000. Press **Ask for 40% off**, then **Send**, and watch the card appear on the right. The command-line version is `python -m demo.inbox_cli`.
