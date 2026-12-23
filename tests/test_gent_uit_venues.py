import pytest

from scrapers.gent.uit_venues import gent_uit_venue


@pytest.mark.parametrize("location, expected", [
    ("Kunstencentrum VIERNULVIER", "VIERNULVIER"),
    ("Vooruit (concertzaal)", "VIERNULVIER"),
    ("De Vooruit Gent", "VIERNULVIER"),
    ("Balzaal van Kunstencentrum Viernulvier (in de Vooruit)", "VIERNULVIER"),
    ("Café Charlatan", "Charlatan"),
    ("Charlatan", "Charlatan"),
    ("Handelsbeurs Concertzaal", None),
])
def test_gent_uit_venue(location, expected):
    assert gent_uit_venue({"location": {"name": location}}) == expected


def test_a_malformed_item_keeps_its_uit_venue():
    assert gent_uit_venue({}) is None
