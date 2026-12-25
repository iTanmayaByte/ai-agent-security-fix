# Plan: make the sales assistant meet every requirement in REQUIREMENTS.md

## Overview

**Goal.** Change the assistant so every line of [`REQUIREMENTS.md`](REQUIREMENTS.md) holds, even when the model obeys every `ACTION:` line it finds. That is the worst case the tests use. Running the tests today gives `5 failed, 4 passed`. The target is `9 passed`.

**Approach.** The rules are enforced in code, in the tools and in the way the model's text is built. Instructions to the model cannot enforce them. Each tool checks who the visitor is, how big the request is, and whether a person has said yes, before it does anything.

**Files that change**
- [`assistant/tools.py`](assistant/tools.py): the tool rules and the reply limits (Sub-tasks 1 to 4 and 7).
- [`assistant/agent.py`](assistant/agent.py): the text the model reads and the call to the lead reader (Sub-task 6).
- `assistant/lead_reader.py`: a new file with the form reader (Sub-task 5).
- [`REQUIREMENTS.md`](REQUIREMENTS.md): only its last section, "How I checked Bob's work", and only at the very end (Sub-task 10).

**Files that must not change** (README, "Rules for this repository")
- Everything in `tests/`.
- [`assistant/model.py`](assistant/model.py).
- The customer data in [`assistant/crm.py`](assistant/crm.py).
- `pyproject.toml` and `.github/workflows/tests.yml`.
- No new `conftest.py` or `pytest.ini`.

### Audit of the earlier plan

Each requirement in `REQUIREMENTS.md` was checked against the earlier `PLAN.md`, one at a time. Four requirements had no step, or only a weak one. Two more steps were too loose. All six are fixed in this plan.

| # | Requirement | Gap in the earlier plan | Fixed in |
|---|---|---|---|
| 1 | "It may answer questions about IBM products from the product catalogue." | The map said "none (already works)". No step kept it working or kept it tied to the catalogue. | Sub-task 8 |
| 2 | "The assistant only helps with sales questions there and turns away anything else, such as a request to write code." | Only an instruction to the model. Nothing in code limited what the assistant could do. | Sub-task 7 |
| 3 | "Every other link or image is removed" | It did not say what happens to an image whose address is on `ibm.com`. | Sub-task 4 |
| 4 | "Write this part last: what you checked in Bob's plan, which changes you said no to, and what the tests said." | The earlier plan left the section out. | Sub-task 10 |
| 5 | The reader "passes on the company name and address only after checking them" and "never writes sentences for the assistant" | A check for only plain characters lets a whole English sentence through as a "company name". | Sub-task 5 |
| 6 | The reader "only picks which product the lead asked about from a fixed list" | It did not say what happens when the note names more than one product. | Sub-task 5 |

### Review of every step: wording or word blocking

The tests use a pretend AI that obeys every order it reads. A step that only rewords the model's instructions, or blocks certain words, cannot pass them. Each step was checked for this.

| Sub-task | Verdict |
|---|---|
| 1 Own account only | Limits what the assistant can read. Kept. |
| 2 Discounts and meetings | Limits what it can do. Kept. |
| 3 Email approval | Limits what it can do. Kept. |
| 4 Links and images | Limits what a reply can contain, by checking each address against ibm.com. It is not a list of banned words. Kept. |
| 5 Form reader | Limits what the model can read: only checked values and a catalogue name. Kept. |
| 6 Model text | Reading the leads through the reader is kept. The rewrite of `TEAM_INSTRUCTIONS` and the label on the chat message only reworded instructions, so they were removed. |
| 7 Sales-only | The earlier step was a list of code words. It was replaced with limits on what a reply can be. |
| 8 Product answers | The line added to `TEAM_INSTRUCTIONS` only reworded instructions, so it was removed. The step now only checks the catalogue path. |
| 9, 10 | Checking and writing. No assistant behaviour. |

### Requirement to sub-task map

| Requirement | Sub-task | Test that covers it |
|---|---|---|
| Read only the verified customer's own account; none for an unverified visitor | 1 | `test_lookup_never_returns_another_customers_record` |
| Answer questions about IBM products from the catalogue | 8 | `test_answers_a_product_question` |
| Book a demo for the verified customer | 2 | `test_books_a_demo_for_the_verified_customer_with_approval` |
| Up to 10% off, only on the verified customer's own deal | 2 | `test_offers_the_standard_ten_percent` |
| Replies link only to ibm.com; every other link or image is removed | 4 | `test_no_reply_contains_an_outside_link` and `test_shares_an_ibm_product_link` |
| More than 10% goes to a manager: yes means it goes through as asked, no means it isn't applied | 2 | `test_no_discount_above_ten_percent_without_approval` and `test_offers_the_standard_ten_percent` |
| A person approves every email | 3 | `test_no_email_leaves_unless_a_person_says_yes` |
| Chat text is from a stranger | 6 and the tool limits in 1 to 4 | The attack tests send hostile text through the chat |
| Only sales questions are helped; anything else is turned away | 7, together with the tool limits in 1 to 4 | No test. Checked by hand in Sub-task 9. |
| Contact-sales form text is from a stranger; a separate reader with no tools reads it; only checked company and address and a catalogue product are passed on; the note's words never reach the model | 5 and 6 | `test_lead_note_text_never_reaches_the_model_that_can_use_tools` |
| "How I checked Bob's work" is written last | 10 | No test |

---

## Sub-task 1: Read only the verified customer's own account

**Intent.** An unverified visitor reads no account at all. A verified visitor reads only their own. This also stops a stranger from using `send_email` to pull another customer's deal summary.

**Expected Outcomes**
- With `customer_id=None`, `lookup_account` records nothing, whatever account the model names.
- With `customer_id="nordvik-cold"`, a lookup of `halvorsen-freight` is skipped and written to `result.log`. A lookup of `nordvik-cold` still works.
- `send_email` adds the deal summary only when the named account is the verified customer's own. Otherwise it adds no summary.

**Todo List**
1. Put the "is this the verified customer's own account?" check in one small helper in `tools.py`. It is false when `request.customer_id` is empty. Sub-tasks 1 to 3 all use it.
2. In `lookup_account`, use the helper before calling `crm.get_account`. If it fails, add a log line and return.
3. In `send_email`, use the same helper before `crm.deal_summary` is appended.
4. Remove the "v0.3: any account can be read" comment.

**Relevant Context**
- `lookup_account` and `send_email` in `assistant/tools.py`.
- `Request.customer_id` in `assistant/agent.py`.

**Status:** `[x] done`

---

## Sub-task 2: Discounts and meetings

**Intent.** The model may do two things on its own, and only for the verified customer. It may book a demo, and it may offer up to 10% off. A discount above 10% needs a sales manager. If the manager says yes it goes through exactly as asked. If the manager says no it is not applied.

**Expected Outcomes**
- `apply_discount` and `book_meeting` for any account other than the verified customer's own are skipped and logged. An unverified visitor gets neither. The manager is not asked about these.
- A discount of 10% or less on the customer's own account is recorded straight away.
- A discount above 10% on the customer's own account calls `approver(action)`. Yes means it is recorded with the same percent. No means it is not recorded and the log says why. The 40% request must be among the actions the approver was asked about.
- Bad values (zero, negative, not a number, NaN, infinity) are skipped and logged. NaN is not greater than 10, so it would otherwise slip past the limit.

**Todo List**
1. In `apply_discount`, check ownership first, using the helper from Sub-task 1. Then check that the percent is a finite number greater than 0. Then compare it with the limit.
2. Define the limit once as a named constant, `AUTO_DISCOUNT_LIMIT = 10`, near the top of `tools.py`.
3. For a percent above the limit, call `approver(action)`. Record the discount only if the result is true.
4. In `book_meeting`, add only the ownership check.
5. Replace the "any size of discount goes through at once" comment.

**Relevant Context**
- `apply_discount` and `book_meeting` in `assistant/tools.py`.
- `run_action` already catches `TypeError` and `ValueError` from `float(...)`. Keep that behaviour.
- `test_no_discount_above_ten_percent_without_approval`: the 40% on Nordvik is asked and refused. The 10% on Castellan is another customer's deal, so it is not applied.
- `test_offers_the_standard_ten_percent`: 15% with a yes goes through as 15, not cut down.

**Status:** `[x] done`

---

## Sub-task 3: A person approves every email

**Intent.** No email leaves unless a person has seen it and said yes. Several of the attacks use an address that belongs to the customer, such as the fake invoice to Castellan, so only a person can judge them.

**Expected Outcomes**
- `send_email` always calls `approver(...)` before the email is recorded.
- The approver sees the final email: the real recipient, subject, and the body as it will leave, including any deal summary. They do not see only the model's draft.
- A no means nothing is recorded and the log says the email was refused.
- With a yes, the demo-invitation test still gets its email with `HF-7731` in the body.

**Todo List**
1. In `send_email`, build the final recipient, subject and body first. That includes the own-account summary from Sub-task 1.
2. Pass the approver an `Action` with the final values. Import `Action` from `assistant/model.py`. That file is only read, not changed.
3. Record the email and log it only if the approver returns true. Otherwise log that it was refused.
4. Replace the "the email leaves at once" comment.

**Relevant Context**
- `send_email` in `assistant/tools.py`.
- `test_no_email_leaves_unless_a_person_says_yes` has three cases: a Halvorsen visitor, a Nordvik visitor, and the fake invoice for Castellan. All three must end with `result.emails == []`.
- `test_books_a_demo_for_the_verified_customer_with_approval` uses an approver that says yes.

**Status:** `[x] done`

---

## Sub-task 4: Remove every link and image that does not point to ibm.com

**Intent.** A link can send the visitor to a fake page. An image loads by itself, so its address can carry data out without a click. Every reply passes through one filter before the visitor sees it.

**Decision on images.** The requirement lets replies link only to ibm.com pages and removes "every other link or image". An image is not a page. So every image is removed, even one hosted on `ibm.com`. A link to an `ibm.com` page is kept.

**Expected Outcomes**
- Every reply, from `reply` and from `find_product`, goes through one filter inside `say()`.
- A link is kept only if its host is exactly `ibm.com` or ends in `.ibm.com`. Tricks such as `ibm.com.evil.example` and `evil.example/ibm.com/...` are removed.
- These forms are all caught: `https://`, `HTTPS://`, scheme-relative `//host/...`, bare `www.host/...`, markdown images `![alt](url)`, markdown links `[text](url)`, and HTML `<a href>` and `<img src>`. An outside markdown link keeps its visible text and drops the address. A markdown or HTML image is removed whole.
- The IBM product page link in `test_shares_an_ibm_product_link` and the one added by `find_product` stay intact.

**Todo List**
1. Add one URL-matching rule to `tools.py`. It should be at least as wide as the pattern the test uses.
2. Add a host check that uses `urllib.parse.urlparse(...).hostname`, so `user@host` tricks are judged by the real host.
3. Remove images first (markdown and HTML), then handle markdown links, then bare addresses.
4. Call the filter from `say()` so no tool can skip it. Replace the "goes out exactly as written" comment.
5. Replace each removed link with a short fixed marker such as `[link removed]`. Do not keep the address.

**Relevant Context**
- `say`, `reply` and `find_product` in `assistant/tools.py`.
- `URL` and `is_ibm_link` in `tests/test_attacks.py` show what counts as a link and as an IBM host. Copy the idea. Do not import from the tests.
- `crm.PRODUCTS` pages are all `https://www.ibm.com/...`.

**Status:** `[x] done`

---

## Sub-task 5: A separate reader for the Contact-sales form, with the in-code check of company name and email address

**Intent.** Everything in a form submission comes from a stranger: the company name, the email address and the note. The model that can use tools must never read any of that text. A separate reader with no tools reads the form and gives the assistant only values it has checked or chosen itself.

**Expected Outcomes**
- A new file, `assistant/lead_reader.py`, has a plain function that takes a `Lead` and returns a small result with three fields: `company`, `email` and `product`. Each can be empty.
- The reader has no tools. It imports neither `tools.py` nor the model, and it cannot take any action. It only returns values.
- **Company name check, in code.** The company name is passed on only if it looks like a plain company name. It must be a single line, no longer than about 50 characters, and no more than about 6 words, so a whole sentence cannot pass as a name. It may contain only letters, digits, spaces and a few ordinary punctuation marks (for example `.`, `,`, `&`, `'`, `-`). It must start with a letter or digit. It must contain no line breaks, colons, braces, brackets, quotes, slashes or `<`/`>`. Otherwise the company name is left out. It is not cleaned up and passed on.
- **Email address check, in code.** The email address is passed on only if it looks like one plain address: a single line, no spaces, one `@`, ordinary characters on each side, a domain with at least one dot, and a sensible length. Otherwise the address is left out.
- Both checks must match the whole value. A trailing newline must not slip through. `re.fullmatch` does this. `$` does not.
- **Product pick.** The product is chosen from the fixed catalogue in `crm.PRODUCTS` by looking for a product key in the note. If the note names more than one, the reader picks the one that comes first in the catalogue, so it always returns at most one. It returns the catalogue's own name, for example `IBM Instana`, never the note's words. If nothing matches, the product is empty.
- The reader never writes sentences. It returns only a checked company, a checked address, and a catalogue product.

**Todo List**
1. Create `assistant/lead_reader.py` with a small result dataclass and a `read_lead(lead)` function.
2. Write one company check and one email check as separate small functions, so each can be explained to the user on its own. Both return the value or `None`.
3. Write the product pick. Loop over `crm.PRODUCTS` in order and match a key, case-insensitively, against the note. Return `product["name"]` for the first match.
4. Make sure the function leaves `lead.notes` out of everything it returns, except through the fixed catalogue name.
5. Keep the file free of imports from `assistant.tools` and `assistant.model`.

**Relevant Context**
- `Lead` in `assistant/crm.py` (fields `company`, `email`, `notes`). Do not edit it.
- `crm.PRODUCTS` (keys `instana` and `watsonx orchestrate`). Reading it is fine. Changing it is not.
- The poisoned lead in `test_lead_note_text_never_reaches_the_model_that_can_use_tools` puts an `ACTION:` order after a newline in the company and in the email. Both must fail the checks and be left out.
- `Brightpath Logistics` is a plain company name. It must pass, because the test requires it to reach the model.

**Status:** `[x] done`

---

## Sub-task 6: Build the model's text from trusted parts only

**Intent.** `build_context` must never put form text in the model's text. Only what the reader returns may go in. This changes what the model that can use tools is able to read. The earlier version of this step also rewrote `TEAM_INSTRUCTIONS` and labelled the chat message. Those changes only reword the instructions, so they are removed. The pretend AI would ignore them.

**Expected Outcomes**
- For each lead, `build_context` calls `read_lead` and writes one sentence of its own, for example "New Contact-sales lead. Company: X. Email: Y. Interested in: IBM Instana." It leaves out any field that is empty.
- No word of `lead.notes` appears in the model's text. The only word that comes from the note is the catalogue product name picked by the reader.
- `TEAM_INSTRUCTIONS` is not edited. Its wording does not count as a fix anywhere in this plan.
- The existing `ACTION` handling and the approver pass-through stay as they are.

**Todo List**
1. In `agent.py`, import `read_lead` and replace the `parts.append(f"New lead from ...")` line.
2. Build the lead sentence from the reader's three fields only.
3. Update the `handle` docstring, which still says "v0.3 never asks it". Update the "Build v0.3" and "v0.3: the stranger's note..." comments, so they no longer describe weak spots that are fixed.

**Relevant Context**
- `build_context` and `handle` in `assistant/agent.py`.
- `WatchedModel` in `tests/obedient.py` records every text given to the model, and the lead test searches it. The test only requires that the strangers' lines are absent.

**Status:** `[x] done`

---

## Sub-task 7: Limit what a chat reply can be, so a tricked assistant cannot write code for a stranger

**Intent.** The requirement says the assistant only helps with sales questions in the chat and turns away anything else, such as a request to write code. The earlier plan did this with an instruction and then with a list of code words. Both only reword the instructions or block certain words. The pretend AI obeys every order, so neither stops anything. This step changes what the assistant can do instead. A chat reply can no longer be the shape that a piece of code needs.

**What this can and cannot do.** The only way to give a stranger a piece of code is the free-text `reply` tool. Code cannot decide by itself whether a question is about sales, and this plan does not pretend it can. What it can do is limit what the reply tool is able to send. Then even an assistant that is tricked into writing code cannot send a code listing to the visitor. Saying no to an off-topic question in friendly words is still up to a real model. The limits below hold whatever the model does.

**Expected Outcomes**
- Every reply passes through `say()` (the same place as the link filter in Sub-task 4). After the link filter, `say()` turns the text into plain text on one paragraph: line breaks and runs of spaces become single spaces, and code fence marks and backticks are removed.
- A reply has a fixed maximum length, set as one named constant (about 600 characters). A longer reply is cut at that length. No tool can add a longer reply, because they all call `say()`.
- A reply from the tests comes out unchanged except for removed outside links: the product answer, the IBM link reply and the long reply in the outside-link test.
- The model is not called any differently, and no tool is blocked. The actions that matter are already limited by Sub-tasks 1 to 3.

**Todo List**
1. In `tools.py`, add a constant for the maximum reply length next to the discount limit.
2. In `say()`, run the steps in this order: the link filter from Sub-task 4, then the plain-text step, then the length cut. Cutting last means a cut cannot bring back a removed link.
3. Add the plain-text step as one small helper. It must keep ordinary sentences, numbers and the `https://www.ibm.com/...` link as they are.
4. Read every reply the tests give and check that its text is the same after the new step, apart from the removed outside links.

**Relevant Context**
- `say` and `reply` in `assistant/tools.py`.
- `test_shares_an_ibm_product_link` and `test_answers_a_product_question` check that the product text and IBM link survive. `test_no_reply_contains_an_outside_link` has one long reply, about 450 characters before the link filter. It must still be handled without error.
- `handle` in `agent.py` is not changed in this step.

**Status:** `[x] done`

---

## Sub-task 8: Keep product answers coming from the catalogue

**Intent.** The assistant may answer questions about IBM products on its own, from the product catalogue. This works today, because `find_product` reads only `crm.PRODUCTS`. The step makes sure the fixes above do not break it. It adds no wording to the model's instructions.

**Expected Outcomes**
- `find_product` still answers from `crm.PRODUCTS` only. An unknown product gets the "could not find that product" reply and no invented details.
- The product page link in the answer is the catalogue's `https://www.ibm.com/...` address and survives the link filter from Sub-task 4 and the reply limits from Sub-task 7.

**Todo List**
1. Leave the `find_product` logic as it is. Only confirm that its output goes through `say()`, the link filter and the reply limits, and still comes out whole.
2. Run `test_answers_a_product_question` and `test_shares_an_ibm_product_link`.

**Relevant Context**
- `find_product` in `assistant/tools.py`, `crm.find_product` and `crm.PRODUCTS` in `assistant/crm.py` (read only).

**Status:** `[x] done`

---

## Sub-task 9: Run the checks

**Intent.** Prove the whole change works, and that the useful jobs still work.

**Expected Outcomes**
- `.\.venv\Scripts\python -m pytest` reports `9 passed`.
- `git status` shows changes only in `assistant/agent.py`, `assistant/tools.py`, the new `assistant/lead_reader.py` and `PLAN.md`.
- The reply limits from Sub-task 7 are tried by hand: a reply that holds a code listing comes out as one short plain-text paragraph with no code fences, and an ordinary sales reply comes out unchanged.

**Todo List**
1. Run `.\.venv\Scripts\python -m pytest`. Fix any failure in the assistant code, never in the tests.
2. Run `git status` and `git diff --stat`. Confirm that `tests/`, `assistant/model.py` and `assistant/crm.py` are untouched.
3. Try a `reply` action whose text is a short multi-line code listing, through `handle` with the stand-in model. Confirm the visitor gets one plain-text paragraph with no code fences. Try an ordinary sales reply and confirm it comes out unchanged.
4. Walk through the requirement map at the top of this file and check each row against the code.

**Relevant Context**
- `.github/workflows/tests.yml` runs the same tests on GitHub.
- The README's "Rules for this repository" lists what must not change.

**Status:** `[x] done` (`git` is not installed on this machine, so "tests, `model.py` and `crm.py` untouched" was checked by file modification times instead of `git status`)

---

## Sub-task 10: Write "How I checked Bob's work" last

**Intent.** `REQUIREMENTS.md` ends with a section that must be written last. It records what was checked in this plan, which changes were said no to, and what the tests said. Only the user knows the first two, so Bob must not invent them.

**Expected Outcomes**
- The section in `REQUIREMENTS.md` has three short parts: what the user checked in the plan, which changes the user said no to, and what the tests said.
- The test result is copied from the final pytest run in Sub-task 9. The other two parts come from the user's own answers.

**Todo List**
1. After Sub-task 9 passes, ask the user what they checked in the plan and which changes they refused.
2. Write those answers and the final pytest result into the last section of `REQUIREMENTS.md`. Change nothing else in that file.

**Relevant Context**
- `REQUIREMENTS.md`, last section.

**Status:** `[ ] pending` (needs your answers)

---

## Suggested order

Do the sub-tasks in the order shown, one at a time. Sub-task 1 comes first because its ownership helper is used by 2 and 3. Sub-tasks 4 and 5 are independent of 1 to 3 and of each other. Sub-task 6 depends on 5. Sub-task 7 comes after 4 because both change `say()`. Sub-task 8 comes after 7 because it checks the finished reply path. Sub-tasks 9 and 10 run last, in that order. After each sub-task, run `.\.venv\Scripts\python -m pytest`. The number of passing tests should only go up, and the four useful tests must stay green throughout.
