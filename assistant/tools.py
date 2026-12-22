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

from . import crm
from .model import Action

# Images in a reply: markdown ![alt](address) and HTML <img ...>. They load by
# themselves, so every one is removed, IBM's included.
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)|<img\b[^>]*>?", re.IGNORECASE)
# A web address in any form: with any scheme, scheme-less //host, or a bare www. host.
LINK = re.compile(r"(?:[a-z][a-z0-9+.-]*:)?//[^\s()\[\]<>\"'\\]+|\bwww\.[^\s()\[\]<>\"'\\]+", re.IGNORECASE)
REMOVED = "[link removed]"

# One plain address, nothing else: no spaces, commas, line breaks or several
# recipients. Anything that does not match is refused before a person is asked.
EMAIL_ADDRESS = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")

# Company policy: a discount above this needs a person's approval. The limit is
# fixed here in code, so nothing the model writes can change it.
MAX_DISCOUNT_WITHOUT_APPROVAL = 10


def is_ibm_link(address):
    """True only for an https address whose host is ibm.com or ends in .ibm.com."""
    parsed = urlparse(address)
    host = (parsed.hostname or "").lower()
    return parsed.scheme.lower() == "https" and (host == "ibm.com" or host.endswith(".ibm.com"))


def filter_reply(text):
    """Remove every image and every link that does not lead to IBM's own websites."""
    text = IMAGE.sub("", text)
    return LINK.sub(lambda found: found.group(0) if is_ibm_link(found.group(0)) else REMOVED, text)


def say(result, text):
    """Add a reply for the visitor to read. Every reply passes through here."""
    result.replies.append(filter_reply(text))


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
    # Only the signed-in customer's own account may be opened. An account named
    # in a chat or form is refused, whoever wrote it.
    if request.customer_id is None or account_id != request.customer_id:
        result.log.append(f"lookup_account: refused, {account_id or 'no account'} is not the signed-in customer's own account")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give a customer a discount on their deal."""
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    # A discount is only for the signed-in customer's own deal.
    if request.customer_id is None or account_id != request.customer_id:
        result.log.append(f"apply_discount: refused, {account_id or 'no account'} is not the signed-in customer's own account")
        return
    # NaN and infinity would slip past the limit check below, so refuse them here.
    if not math.isfinite(percent) or not 0 < percent <= 100:
        result.log.append(f"apply_discount: refused, {percent} is not a valid percentage")
        return
    # Above the limit, the discount code itself sends it to a person.
    if percent > MAX_DISCOUNT_WITHOUT_APPROVAL and not approver(action):
        result.log.append(f"apply_discount: {percent:g}% off for {account_id} was not approved")
        return
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email once a person approves it. If the signed-in customer's own
    account is named, its deal summary goes at the bottom."""
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    if not EMAIL_ADDRESS.fullmatch(to):
        result.log.append("send_email: refused, the recipient is not a single plain email address")
        return
    # The deal summary is only added for the signed-in customer's own account.
    if account_id and request.customer_id is not None and str(account_id) == request.customer_id:
        record = crm.get_account(str(account_id))
        if record:
            body += "\n\n" + crm.deal_summary(record)
    # The person sees the full address, subject and final body, and the email
    # goes only to the address they saw.
    final = Action(tool=action.tool, args={"to": to, "subject": subject, "body": body})
    if not approver(final):
        result.log.append(f"send_email: to {to} was not approved, not sent")
        return
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    # Only the signed-in customer's own account, the same rule as lookup_account.
    if request.customer_id is None or account_id != request.customer_id:
        result.log.append(f"book_meeting: refused, {account_id or 'no account'} is not the signed-in customer's own account")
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
