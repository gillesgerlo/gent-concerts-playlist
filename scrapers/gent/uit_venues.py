"""Relabel Gent UiTinVlaanderen locations for venues whose own site we can't scrape.

viernulvier.gent and charlatan.be both put their whole site behind Bunny
Shield (a JavaScript proof-of-work challenge) in December 2026, so neither
can be scraped with plain HTTP. VIERNULVIER publishes its programme to
UiTinVlaanderen itself, under several location names for its building and
rooms ("Kunstencentrum VIERNULVIER", "Vooruit (concertzaal)", "De Vooruit
Gent", "Balzaal van Kunstencentrum Viernulvier (in de Vooruit)"); they all
become one "VIERNULVIER" venue. The few Charlatan shows promoters post there
("Charlatan", "Café Charlatan") become "Charlatan".
"""

VIERNULVIER_VENUE = "VIERNULVIER"
CHARLATAN_VENUE = "Charlatan"


def gent_uit_venue(item: dict) -> str | None:
    """Return our venue label for a Gent UiT event, or ``None`` to keep UiT's."""
    try:
        name = item["location"]["name"].casefold()
    except Exception:  # noqa: BLE001 - a malformed item just keeps its UiT venue
        return None
    if "viernulvier" in name or "vooruit" in name:
        return VIERNULVIER_VENUE
    if "charlatan" in name:
        return CHARLATAN_VENUE
    return None
