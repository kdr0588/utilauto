from __future__ import annotations

from .base import PortalProvider


class Distributel(PortalProvider):
    """Distributel MyAccount (myaccount.distributel.ca).

    Distributel's help centre describes the bill history page as a list of
    documents by date, each with a Download icon. That is what this targets.
    """

    display_name = "Distributel"
    # Seen on the first live run: Billing & Payment > View bills & other documents.
    default_bills_url = "https://myaccount.distributel.ca/Distributel_Portal/#/billingPayment/viewInvoices"
    default_selectors = {
        **PortalProvider.default_selectors,
        "bills_link": r"bill(ing)? history|view (my |your )?bills?|my bills|billing|invoices?|statements?",
        "download": r"download|\bpdf\b|view (your )?bill|view invoice",
    }
