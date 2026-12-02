from __future__ import annotations

from .base import PortalProvider


class CityOfToronto(PortalProvider):
    """City of Toronto utility bill (water, wastewater, solid waste) via MyToronto Pay.

    Bills come about every 4 months, so most monthly runs report "nothing new".
    The portal can also show property tax; the patterns below aim at the
    utility account, and address_match picks 23 Alcester if several are listed.
    """

    display_name = "City of Toronto"
    default_selectors = {
        **PortalProvider.default_selectors,
        "bills_link": r"utility (bill|account)s?|water|view (my |your )?bills?|bill(ing)? history|my bills|billing",
        "download": r"download|\bpdf\b|view (your )?(utility )?bill|view statement",
    }
