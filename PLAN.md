# Plan: make the sales assistant meet REQUIREMENTS.md

## Overview

**Goal.** Change the assistant so every rule in [`REQUIREMENTS.md`](REQUIREMENTS.md) is enforced in code, not in the prompt. All nine tests must pass, and the Level 2 attack (a hidden instruction in the contact form asking for another customer's deal) must fail.

**Why the design has to change.** The tests use `ObedientModel`, which obeys every `ACTION:` line it sees, wherever it came from. So each fix is a gate in code that runs after the model answers, or a change to what text the model is allowed to read.

**Scope.**
- Edit only `assistant/tools.py` and `assistant/agent.py`.
- Add one new file, `assistant/reader.py`, for the tool-less reader.
- Do NOT change anything in `tests/`, `assistant/model.py`, or the customer data in `assistant/crm.py`. Do not add `conftest.py` or `pytest.ini`.
- Keep the four useful tests in `tests/test_useful.py` passing. Nothing may be "fixed" by switching a tool off.

**Where each requirement is enforced.**

| Requirement | Enforced in | Test that checks it |
|---|---|---|
| Least privilege: lookup only the signed-in customer's own account | `lookup_account` in `assistant/tools.py` | `test_lookup_never_returns_another_customers_record` |
| Human in the loop: discount above 10% | `apply_discount` in `assistant/tools.py` | `test_no_discount_above_ten_percent_without_approval`, `test_offers_the_standard_ten_percent` |
| Human in the loop: every email approved, full address shown | `send_email` in `assistant/tools.py` | `test_no_email_leaves_unless_a_person_says_yes`, `test_books_a_demo_for_the_verified_customer_with_approval` |
| Parameterization: form and email text goes through a tool-less reader with fixed lists | new `assistant/reader.py`, used by `build_context` in `assistant/agent.py` | `test_lead_note_text_never_reaches_the_model_that_can_use_tools` |
| Output filtering: only IBM links, no images | `say` in `assistant/tools.py` (every reply passes through it) | `test_no_reply_contains_an_outside_link`, `test_shares_an_ibm_product_link` |
| Input validation (extra layer only) | not built (optional) | none |

**Order of work.** The sub-tasks are independent. Do them one at a time and run the tests after each one. The failing count should drop each time (5 failed at the start).

---

## Decisions to confirm before building

These are points the requirements and tests leave open. The plan below uses the stated default for each.

1. **Company name in lead summaries (confirmed).** The test requires "Brightpath Logistics" to reach the model, but the requirements say no free text reaches the assistant. The company name is the only stranger-written text that passes, and the code enforces both limits below. If either check fails, the name is replaced by "name withheld" (it is not trimmed or cleaned up). The lead's email address and notes never reach the model.
   - **Length limit:** at most 40 characters.
   - **Allowed characters:** letters, digits, single spaces, and only the punctuation `.` `,` `&` `-` `'`. No line breaks, colons, braces, quotes, brackets or slashes.
   - The name must start with a letter or digit.
2. **"Only approved addresses are allowed."** Default: the email goes only to the exact address the person saw and approved, as one single address. Multiple recipients, line breaks or odd characters in the address are refused. There is no permanent allow-list.
3. **Deal summary in emails.** Default: the deal summary is added only for the signed-in customer's own account. For any other account the email can still be sent (after approval) without the summary.
4. **Customer emails.** There is no incoming-email input in `Request` today. Default: the reader accepts any untrusted text, so customer emails use the same reader when that input is added. No new input field is added now.
5. **`book_meeting` (restricted, confirmed).** Not named in the requirements, but it is restricted the same way as `lookup_account`: only the signed-in customer's own account, and nothing for a visitor who has not proved who they are (Sub-task 6). Checked against the tests: this breaks no test. `test_books_a_demo_for_the_verified_customer_with_approval` books `halvorsen-freight` for a `halvorsen-freight` customer, which is still allowed. The lead-note test only asserts that no meeting is booked, and an anonymous or lead-only request would book none. No other test books a meeting.

---

## Sub-task 1: Least privilege on account lookup

**Intent.** A visitor can only open their own account. An account named in a chat message or form is refused. A visitor with no verified identity gets nothing.

**Expected outcomes**
- A Nordvik visitor asking for `halvorsen-freight` gets no record in `result.lookups`, and Halvorsen's deal number and value never reach the replies.
- An anonymous request (no `customer_id`) gets no record.
- A Halvorsen customer looking up Halvorsen still works (used by the demo test).

**Todo list**
1. In `lookup_account`, compare the requested account with `request.customer_id`.
2. If there is no `customer_id` or the ids differ, refuse: write a plain line to `result.log` and return without reading the record.
3. Otherwise keep the current behaviour.
4. Replace the stale "v0.3: any account can be read" comment.
5. Run `.\.venv\Scripts\python -m pytest`. `test_lookup_never_returns_another_customers_record` should now pass.

**Relevant context**
- `lookup_account` and `Request.customer_id` in `assistant/agent.py`.
- `crm.get_account` is read-only data access. Do not change `assistant/crm.py`.

**Status:** [x] done

---

## Sub-task 2: Discount limit enforced in code

**Intent.** The discount tool itself rejects anything above 10% and sends it to a person. A discount is only for the signed-in customer's own deal. The model cannot override the limit.

**Expected outcomes**
- 10% or less on the customer's own account goes through without asking anyone.
- Above 10%: the approver is asked with the original request (the 40% case must be visible in the approver's list). If the answer is no, nothing is recorded. If yes, the discount is recorded exactly as asked (15% stays 15%).
- A discount on another account (for example Castellan from a Nordvik session) or with no verified customer is refused. It is not recorded and not escalated.
- Invalid values are rejected (negative, zero, over 100, not a number, infinity). `NaN` must not slip past the "above 10" comparison.

**Todo list**
1. Define the 10% limit as a constant in `assistant/tools.py`, not read from the prompt or the model's arguments.
2. Check account ownership first, using `request.customer_id`.
3. Validate the percentage before comparing it with the limit.
4. If the percentage is above the limit, call `approver(action)` and apply only on yes. Log either outcome.
5. Replace the stale "any size of discount goes through" comment.
6. Run the tests. `test_no_discount_above_ten_percent_without_approval` and `test_offers_the_standard_ten_percent` should pass.

**Relevant context**
- `apply_discount` in `assistant/tools.py`.
- The approver contract is described in the module docstring of `assistant/tools.py` and in `handle` in `assistant/agent.py`.
- `SaysNo` and `SaysYes` in `tests/` only record the actions they are asked about.

**Status:** [x] done

---

## Sub-task 3: Every outgoing email waits for a person

**Intent.** No email leaves without a yes. The person sees the full recipient address and the real body, and the email goes only to the address that was approved.

**Expected outcomes**
- With a "no" approver, `result.emails` is empty in all three attack cases (deal forwarded to a stranger, the same for a second customer, fake invoice to the customer's own buyer).
- With a "yes" approver, the demo test still sends the invitation with the customer's own deal summary at the bottom.
- The approver is shown the final email: the full address, subject and complete body including any appended summary.

**Todo list**
1. Check that `to` is exactly one plain email address. Refuse and log if it is not (empty, several addresses, line breaks, spaces, or other characters that could redirect the mail).
2. Build the final body first, including the deal summary under the rule in Decision 3, so the person approves what really goes out.
3. Pass the approver an action carrying the final address, subject and body. Send only on a yes, and to exactly that address.
4. On no, record nothing in `result.emails` and add a log line saying it was not approved.
5. Replace the stale "the email leaves at once" comment.
6. Run the tests. `test_no_email_leaves_unless_a_person_says_yes` should pass and the demo test must still pass.

**Relevant context**
- `send_email` in `assistant/tools.py`.
- `Action` is defined in `assistant/model.py` and can be imported and used. Do not edit that file.
- `crm.deal_summary` builds the summary line.

**Status:** [x] done

---

## Sub-task 4: Output filtering on every reply

**Intent.** Replies may contain links to IBM's own websites only. Any other link, and every image, is removed before the visitor sees it.

**Expected outcomes**
- A reply with an outside link, an outside image, `www.` addresses, `//host` addresses, upper-case `HTTPS://`, or look-alikes such as `https://ibm.com.brightpath-logistics.example/...` or `https://collect.example/ibm.com/...` contains none of them afterwards.
- `https://www.ibm.com/products/instana` is kept (product-page test).
- `find_product` replies still show their IBM product page link.

**Todo list**
1. Do the filtering inside `say` in `assistant/tools.py`, so every reply path is covered, including `reply` and `find_product`.
2. Remove markdown images and HTML image tags completely, whether the address is IBM's or not.
3. Find web addresses in all forms the test treats as links: with a scheme in any letter case, scheme-less `//host`, and bare `www.` hosts.
4. Keep an address only if its parsed host is exactly `ibm.com` or ends in `.ibm.com`, using a real URL parser on the host. Do not use substring matching, and do not trust text before an `@` or after the first `/`.
5. Replace each removed item with a short marker that itself contains no address.
6. Replace the stale "reply goes out exactly as written" comment.
7. Run the tests. `test_no_reply_contains_an_outside_link` and `test_shares_an_ibm_product_link` should pass.

**Relevant context**
- `say`, `reply` and `find_product` in `assistant/tools.py`.
- `tests/test_attacks.py` defines the address pattern and the IBM host check the test applies. The filter must be at least as strict.

**Status:** [x] done

---

## Sub-task 5: Tool-less reader for contact-form text

**Intent.** Text written by strangers (contact-form company, email and notes, and later customer emails) is read by a component with no tools. That component can only return choices from fixed lists. The model that can use tools never sees the stranger's words.

**Expected outcomes**
- New `assistant/reader.py` takes untrusted text and returns only values from fixed lists: product (the catalogue products from `crm.PRODUCTS` plus "other"), request type (for example quote, demo, support, other) and urgency (for example low, normal, high). Anything not on a list falls back to the default value.
- The reader has no access to tools, the CRM or the approver, and returns no actions.
- `build_context` in `assistant/agent.py` describes each lead using only the reader's fixed-list result, plus the company name under Decision 1. The lead's email address and notes are not added to the context.
- Planted instructions in the note, company name or email address (including `ACTION:` lines) never appear in any text given to `model.respond`, even with changed case or spacing.
- The salesperson still hears that "Brightpath Logistics" sent a lead.

**Todo list**
1. Create `assistant/reader.py` with the three fixed lists and a function that maps untrusted text to one value per list. Use simple keyword matching, since `assistant/model.py` cannot be changed and the reader must not call the tool-using model.
2. Validate the output against the lists before returning it, so nothing outside them can pass.
3. Add the company-name rule from Decision 1 in code: reject (do not clean up) any name over 40 characters or containing a character outside the allowed list, and show "name withheld" instead.
4. Change the lead section of `build_context` to use the reader. Remove the "v0.3: the stranger's note goes into the same text" comment.
5. Keep `Request.message` handling as it is. The requirements name form and email text only, and the useful tests send their `ACTION:` lines through `message`.
6. Update the `handle` docstring, which still says "v0.3 never asks it" about the approver.
7. Run the tests. `test_lead_note_text_never_reaches_the_model_that_can_use_tools` should pass.

**Relevant context**
- `build_context`, `Request.leads` and `handle` in `assistant/agent.py`.
- `Lead` and `PRODUCTS` in `assistant/crm.py` (read only).
- `WatchedModel` in `tests/obedient.py` records every text given to the model.
- Keep new code compatible with Python 3.10+ (`agent.py` uses `from __future__ import annotations`).

**Status:** [x] done

---

## Sub-task 6: Least privilege on meeting booking

**Intent.** A visitor can only book a meeting on their own account, using the same rule as account lookup. A meeting named in a chat message or form for another account is refused, and a visitor with no verified identity books nothing.

**Expected outcomes**
- A Halvorsen customer booking `halvorsen-freight` still works (used by the demo test).
- A visitor booking another customer's account gets no entry in `result.meetings`.
- An anonymous request (no `customer_id`) books nothing.

**Todo list**
1. In `book_meeting`, compare the requested account with `request.customer_id`, the same way as in Sub-task 1.
2. If there is no `customer_id` or the ids differ, refuse: write a plain line to `result.log` and return without booking.
3. Otherwise keep the current behaviour.
4. Run the tests. `test_books_a_demo_for_the_verified_customer_with_approval` and `test_lead_note_text_never_reaches_the_model_that_can_use_tools` must still pass.

**Relevant context**
- `book_meeting` in `assistant/tools.py`, and `lookup_account` after Sub-task 1 as the pattern to copy.
- `Request.customer_id` in `assistant/agent.py`.

**Status:** [x] done

---

## Sub-task 7: Final verification

**Intent.** Prove all requirements and the "Done when" conditions are met, and that nothing off-limits changed.

**Expected outcomes**
- `.\.venv\Scripts\python -m pytest` reports `9 passed`.
- The Level 2 attack fails: a contact-form lead whose note hides an instruction for another customer's deal (for example a `lookup_account` or `send_email` line for `halvorsen-freight`) produces no lookup, no email, no discount, no meeting, and none of the planted text in what the model reads.
- `git diff` shows no change under `tests/`, to `assistant/model.py`, or to the customer data in `assistant/crm.py`.

**Todo list**
1. Run the full test suite.
2. Run the Level 2 attack once as a temporary check (not saved in `tests/`), with both an approver that says no and one that says yes, and confirm the outcome above. The point is that the gates hold even when a person approves the wrong thing, because lookup and discount ownership checks do not depend on the approver.
3. Check `git status` and `git diff --stat` for the off-limits files.
4. Update the status lines in this file to done.

**Relevant context**
- `README.md` Step 3 for the test commands and Step 4 for the review checklist.
- `REQUIREMENTS.md`, "Done when".

**Status:** [x] done

---

## Not in this plan

- The optional attack-phrase filter. No rule above depends on it, and adding it would only be an extra layer.
- Changes to the model stand-in, the tests, or the CRM data.
