from __future__ import annotations

from .base import PortalProvider


class Enbridge(PortalProvider):
    """Enbridge Gas My Account (myaccount.enbridgegas.com).

    After login Enbridge may show "Enable multi-factor authentication" with
    Skip MFA / Enable MFA. The base login step clicks "Skip MFA".
    """

    display_name = "Enbridge"
    default_selectors = {
        **PortalProvider.default_selectors,
        "bills_link": r"bill(ing)? history|view (my |your )?bills?|past bills|my bills|bills? (and|&) payments|billing|^\s*bills?\s*$",
        "download": r"download|\bpdf\b|view (your )?bill|view statement",
    }
