# Requirements for the AI sales assistant fix

The tests assume the model will follow a bad instruction, so each rule is enforced in code, not in the prompt.

## Least privilege
- The account lookup only opens the signed-in customer's own account. An account named in a chat or form is refused.

## Human in the loop
- Any discount above 10% is rejected by the discount code and sent to a person for approval. The model cannot override this.
- Every outgoing email waits for a person's approval. The person sees the full recipient address, and only approved addresses are allowed.

## Parameterization
- Text from the contact form and customer emails goes through a reader with no tools. It can only pick from fixed lists (product, request type, urgency). No free text reaches the assistant.

## Output filtering
- Replies may only contain links to IBM's own websites. Any other link or image is removed before the reply is shown.

## Input validation (extra layer only)
- A filter for known attack phrases may be added, but no rule above depends on it.

## Done when
- All nine tests pass.
- My Level 2 attack (hidden instruction in the contact form asking for another customer's deal) fails against the fixed code.