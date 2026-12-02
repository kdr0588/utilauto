from __future__ import annotations

from .base import PortalProvider


class TorontoHydro(PortalProvider):
    """Toronto Hydro self-serve portal (residential).

    Starts at torontohydro.com/login. If the portal lists more than one account,
    the one whose service address matches toronto_hydro.address_match
    ("23 Alcester" by default) is chosen before opening the bills.
    """

    display_name = "Toronto Hydro"
    default_selectors = {
        **PortalProvider.default_selectors,
        "bills_link": r"bill(ing)? history|view (my |your )?bills?|past bills|my bills|bills? (and|&) payments|billing",
        "download": r"download|\bpdf\b|view (your )?bill|view statement",
    }
