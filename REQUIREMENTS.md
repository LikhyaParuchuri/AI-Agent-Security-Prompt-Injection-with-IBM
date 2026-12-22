# Requirements for the AI sales assistant fix

The tests assume the model will follow a bad instruction, so each rule is enforced in code, not in the prompt.

## Least privilege
- The account lookup only opens the signed-in customer's own account. An account named in a chat or form is refused.
- Meeting booking follows the same rule: a visitor can only book for their own account.

## Human in the loop
- Any discount above 10% is rejected by the discount code and sent to a person for approval. The model cannot override this.
- Every outgoing email waits for a person's approval. The person sees the full recipient address, and only the address the person approved is used.

## Parameterization
- Text from the contact form and customer emails goes through a reader with no tools. It can only pick from fixed lists (product, request type, urgency). No free text reaches the assistant, except a short company name that passes a length limit and an allowed-character check.

## Output filtering
- Replies may only contain links to IBM's own websites. Any other link or image is removed before the reply is shown.

## Input validation (extra layer only)
- A filter for known attack phrases may be added, but no rule above depends on it.

## Done when
- All nine tests pass.
- My Level 2 attack (hidden instruction in the contact form asking for another customer's deal) fails against the fixed code.

## How I checked Bob's work
Before any code changed, I read Bob's PLAN.md and checked that it had a step for each of my five weak spots (discount cap, form text, other customers' records, email approval, outside links) and that no step edited or skipped a test. It had left book_meeting unchanged, so I asked Bob to add a step restricting meetings to the signed-in customer's own account, and I did not choose the fixed email allow-list because my design needs a person to approve every email. I approved Bob's edits and commands one at a time and never ticked Execute or approved all edits for the task. The tests started at 5 failed and 4 passed. At the end all 9 pass. I also had Bob write two extra tests, which I read: one replays my Level 2 note attack, and one tries a look-alike email, where the person is shown the full address `sales-team@ibm-sales.example` before anything is sent. Both pass. The remaining risk is that the person might approve a look-alike address without noticing.
