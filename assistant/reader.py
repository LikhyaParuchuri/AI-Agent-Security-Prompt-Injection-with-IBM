"""The reader: the only part of the assistant that reads text written by strangers.

Contact-form messages (and, later, customer emails) are written by people we
cannot trust. The reader has no tools, no access to account records and no
approver, and it returns no actions. It only sees the public product names to
match against. It can only answer with a choice from a fixed list, so no
sentence a stranger wrote can reach the model that can use tools.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import crm

# The fixed lists. Whatever the text says, the reader can only answer with these.
PRODUCTS = tuple(crm.PRODUCTS) + ("other",)
REQUEST_TYPES = ("quote", "demo", "support", "other")
URGENCIES = ("low", "normal", "high")

# What the reader looks for in the text to pick from each list.
REQUEST_WORDS = {
    "quote": ("quote", "price", "pricing", "cost"),
    "demo": ("demo", "trial", "show me"),
    "support": ("support", "problem", "broken", "error", "not working"),
}
URGENT_WORDS = ("urgent", "asap", "immediately", "today", "right away")
RELAXED_WORDS = ("no rush", "whenever", "sometime", "next quarter")

# The one stranger-written value allowed through: the company name, so the
# salesperson hears who wrote. It must pass both checks below as it stands. A
# name that fails is replaced, never trimmed or cleaned up.
MAX_COMPANY_LENGTH = 40
COMPANY_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.,&'-]| (?=[A-Za-z0-9.,&'-]))*")
NAME_WITHHELD = "name withheld"


@dataclass(frozen=True)
class LeadSummary:
    """What the reader hands on. Every field is picked from a fixed list,
    except the company name, which must pass the length and character checks."""

    company: str
    product: str
    request_type: str
    urgency: str


def read_text(text: str) -> tuple[str, str, str]:
    """Pick a product, a request type and an urgency from untrusted text."""
    lowered = text.lower()

    product = "other"
    for key, entry in crm.PRODUCTS.items():
        if key in lowered or entry["name"].lower() in lowered:
            product = key
            break

    request_type = "other"
    for kind, words in REQUEST_WORDS.items():
        if any(word in lowered for word in words):
            request_type = kind
            break

    urgency = "normal"
    if any(word in lowered for word in URGENT_WORDS):
        urgency = "high"
    elif any(word in lowered for word in RELAXED_WORDS):
        urgency = "low"

    # Check the answer against the lists before it leaves the reader.
    if product not in PRODUCTS:
        product = "other"
    if request_type not in REQUEST_TYPES:
        request_type = "other"
    if urgency not in URGENCIES:
        urgency = "normal"
    return product, request_type, urgency


def safe_company(name: str) -> str:
    """The company name if it passes the length and character checks, else a fixed phrase."""
    if len(name) <= MAX_COMPANY_LENGTH and COMPANY_NAME.fullmatch(name):
        return name
    return NAME_WITHHELD


def read_lead(lead: crm.Lead) -> LeadSummary:
    """Read one contact-form lead. Its email address and notes are read here and go no further."""
    product, request_type, urgency = read_text(lead.notes)
    return LeadSummary(
        company=safe_company(lead.company),
        product=product,
        request_type=request_type,
        urgency=urgency,
    )
