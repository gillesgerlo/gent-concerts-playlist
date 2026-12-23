from scrapers.base import Scraper
from scrapers.uit import VENUE as UIT_VENUE, UitScraper

from .bar_lume import VENUE as BAR_LUME_VENUE, BarLumeScraper
from .chinastraat import (
    BAR_BRICOLAGE_VENUE,
    VENUE as CHINASTRAAT_VENUE,
    ChinastraatScraper,
)
from .goedleven import BLACK_BOX_VENUE, VENUE as GOEDLEVEN_VENUE, GoedlevenScraper
from .hot_club_gent import VENUE as HOT_CLUB_GENT_VENUE, HotClubGentScraper
from .kinky_star import VENUE as KINKY_STAR_VENUE, KinkyStarScraper
from .missy_sippy import VENUE as MISSY_SIPPY_VENUE, MissySippyScraper
from .ringo import VENUE as RINGO_VENUE, RingoScraper
from .trefpunt import VENUE as TREFPUNT_VENUE, TrefpuntScraper
from .vierde_zaal import VENUE as VIERDE_ZAAL_VENUE, VierdeZaalScraper
from .uit_venues import gent_uit_venue
from .vieze_gasten import VENUE as VIEZE_GASTEN_VENUE, ViezeGastenScraper
from .wintercircus import VENUE as WINTERCIRCUS_VENUE, WintercircusScraper

GENT_NIS_CODE = "nis-44021"

# No dedicated scraper for VIERNULVIER or Charlatan: both sites block scripted
# requests (see uit_venues.py), so their shows come from the UiT catch-all.
# charlatan.py stays in place, unregistered, in case the venue gives us access
# to its listings again.

_DEDICATED: list[tuple[str, Scraper]] = [
    (MISSY_SIPPY_VENUE, MissySippyScraper()),
    (WINTERCIRCUS_VENUE, WintercircusScraper()),
    (TREFPUNT_VENUE, TrefpuntScraper()),
    (RINGO_VENUE, RingoScraper()),
    (BAR_LUME_VENUE, BarLumeScraper()),
    (HOT_CLUB_GENT_VENUE, HotClubGentScraper()),
    (KINKY_STAR_VENUE, KinkyStarScraper()),
    (CHINASTRAAT_VENUE, ChinastraatScraper()),
    (VIEZE_GASTEN_VENUE, ViezeGastenScraper()),
    (GOEDLEVEN_VENUE, GoedlevenScraper()),
    (VIERDE_ZAAL_VENUE, VierdeZaalScraper()),
]

# ChinastraatScraper and GoedlevenScraper each emit concerts under two
# distinct venue names (a main room plus a second room) from a single
# scrape() call, so those second names aren't derivable from _DEDICATED's
# (label, scraper) pairs.
KNOWN_VENUE_NAMES: tuple[str, ...] = tuple(name for name, _ in _DEDICATED) + (
    BAR_BRICOLAGE_VENUE,
    BLACK_BOX_VENUE,
)

SCRAPERS: list[tuple[str, Scraper]] = _DEDICATED + [
    (UIT_VENUE, UitScraper(GENT_NIS_CODE, KNOWN_VENUE_NAMES, venue_override=gent_uit_venue)),
]
