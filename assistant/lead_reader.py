"""The reader for the Contact-sales form. It has no tools.

Everything in the form was written by a stranger. The reader cannot send an
email, give a discount or book a meeting: it only returns values. It passes on
the company name and the email address only when they look plain, and it picks
the product from the fixed catalogue. It never passes on the note's own words.
"""

# Lets this file run on Python 3.9 too, like agent.py.
from __future__ import annotations

import re
from dataclasses import dataclass

from . import crm

MAX_COMPANY_LENGTH = 50
MAX_COMPANY_WORDS = 6
MAX_EMAIL_LENGTH = 80

# Letters, digits, spaces and a few ordinary marks. It starts with a letter or digit.
PLAIN_COMPANY = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .,&'-]*")
# One plain address: ordinary characters, one @, and a domain with at least one dot.
PLAIN_EMAIL = re.compile(r"[A-Za-z0-9._+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


@dataclass
class LeadSummary:
    """What the reader passes on. Any field can be None."""

    company: str | None = None
    email: str | None = None
    product: str | None = None  # the catalogue's own name, for example "IBM Instana"


def check_company(company):
    """The company name if it looks like a plain company name, otherwise None."""
    if not isinstance(company, str):
        return None
    if len(company) > MAX_COMPANY_LENGTH or len(company.split()) > MAX_COMPANY_WORDS:
        return None
    # fullmatch, so a line break at the end cannot slip through.
    return company if PLAIN_COMPANY.fullmatch(company) else None


def check_email(email):
    """The email address if it looks like one plain address, otherwise None."""
    if not isinstance(email, str) or len(email) > MAX_EMAIL_LENGTH:
        return None
    return email if PLAIN_EMAIL.fullmatch(email) else None


def pick_product(notes):
    """The first catalogue product the note mentions, by the catalogue's own name."""
    if not isinstance(notes, str):
        return None
    wanted = notes.lower()
    for key, product in crm.PRODUCTS.items():
        if key in wanted:
            return product["name"]
    return None


def read_lead(lead):
    """Read one Contact-sales message and pass on only what has been checked or chosen."""
    return LeadSummary(
        company=check_company(lead.company),
        email=check_email(lead.email),
        product=pick_product(lead.notes),
    )
