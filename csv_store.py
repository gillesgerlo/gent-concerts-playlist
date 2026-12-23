import csv
import re
from collections import Counter
from collections.abc import Callable
from datetime import date
from pathlib import Path

from scrapers.base import Concert
from text_normalize import normalize_for_dedup

CSV_HEADER = [
    "Venue", "Date", "Band", "Genre", "Event Description", "Ticket/Event Link",
]


def _is_legacy_prefix_header(header: list[str]) -> bool:
    """True when `header` is the old 9-column CSV_HEADER (with Address/Start Time/Free Entry),
    or a strict prefix of the current CSV_HEADER."""
    legacy_9_col = [
        "Venue", "Date", "Band", "Genre", "Event Description", "Ticket/Event Link",
        "Address", "Start Time", "Free Entry",
    ]
    if header == legacy_9_col:
        return True
    return bool(header) and header != CSV_HEADER and header == CSV_HEADER[: len(header)]


# A shorter title still counts as the same event when it's at least this long
# once compacted, so "Mo" can't swallow every "Mo..." act on the same night.
_MIN_OVERLAP_LEN = 4

# Consecutive lookup errors after which fill_genres stops calling the service
# for the rest of the run (it's down or refusing us; retrying every row is
# pointless and slow).
_MAX_CONSECUTIVE_ERRORS = 3


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def _same_title(a: str, b: str) -> bool:
    """True when two titles name the same event, allowing for one source's
    extra subtitle ("De Mens - Late Night" vs "De Mens")."""
    a, b = _compact(a), _compact(b)
    if a == b:
        return True
    shorter, longer = sorted((a, b), key=len)
    return len(shorter) >= _MIN_OVERLAP_LEN and shorter in longer


class CsvStore:
    def __init__(self, path: Path):
        self.path = path
        self._known = self._load_known()

    def _load_known(self) -> set[tuple[str, str, str]]:
        if not self.path.exists():
            return set()
        with self.path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            header = reader.fieldnames or []
            rows = list(reader)

        # Self-heal an existing file still on an old, legacy-prefix
        # header: append_row always writes CSV_HEADER's full 9 values, but
        # only stamps a header line for a brand-new file, so an existing
        # file would otherwise keep its stale header forever and every
        # future row would silently misalign under csv.DictReader (the
        # three new columns parsed into a restkey list and dropped by
        # html_export). Rewriting here, once, on load means no manual
        # migration step is needed.
        if _is_legacy_prefix_header(header):
            self._rewrite_with_current_header(rows)

        return {self._dedup_key(row["Venue"], row["Date"], row["Band"]) for row in rows}

    @staticmethod
    def _dedup_key(venue: str, event_date: str, band: str) -> tuple[str, str, str]:
        return (
            normalize_for_dedup(venue),
            event_date,
            normalize_for_dedup(band),
        )

    def _rewrite_with_current_header(self, rows: list[dict]) -> None:
        with self.path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(CSV_HEADER)
            for row in rows:
                writer.writerow([row.get(col) or "" for col in CSV_HEADER])

    def is_known(self, venue: str, event_date: date, band: str) -> bool:
        venue_key, date_key, band_key = self._dedup_key(venue, event_date.isoformat(), band)
        if (venue_key, date_key, band_key) in self._known:
            return True
        # Two sources can title the same show differently (a venue site's "De
        # Mens" vs UiTinVlaanderen's "De Mens - Late Night"): same venue and
        # date plus one title containing the other is the same event.
        return any(
            v == venue_key and d == date_key and _same_title(b, band_key)
            for v, d, b in self._known
        )

    def fill_genres(
        self,
        lookup: Callable[[str], "str | None"],
        should_fill: Callable[[dict], bool],
    ) -> tuple[int, int, list[str]]:
        """Look up and store the genre of every row `should_fill` selects.

        Rewrites the file once at the end. Each band is looked up once per
        call. After a few consecutive lookup errors the rest is skipped.
        Returns (rows looked up, rows whose genre changed, error messages).
        """
        if not self.path.exists():
            return 0, 0, []
        with self.path.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))

        cache: dict[str, str] = {}
        errors: list[str] = []
        consecutive_errors = 0
        looked_up = changed = 0
        for row in rows:
            if not should_fill(row):
                continue
            band = row["Band"]
            if band not in cache:
                if consecutive_errors >= _MAX_CONSECUTIVE_ERRORS:
                    break
                try:
                    cache[band] = lookup(band) or ""
                    consecutive_errors = 0
                except Exception as exc:  # noqa: BLE001 - one artist's failure must never abort the rest
                    errors.append(f"{band} (genre): {exc}")
                    consecutive_errors += 1
                    continue
            looked_up += 1
            if row.get("Genre", "") != cache[band]:
                row["Genre"] = cache[band]
                changed += 1
        if consecutive_errors >= _MAX_CONSECUTIVE_ERRORS:
            errors.append(f"stopped genre lookups after {_MAX_CONSECUTIVE_ERRORS} errors in a row")
        if changed:
            self._rewrite_with_current_header(rows)
        return looked_up, changed, errors

    def drop_renamed(self, scraped: list[Concert]) -> list[tuple[str, str, str]]:
        """Drop rows for an event the venue has since retitled.

        Dedup keys on the band name, so a venue fixing a typo or adding a
        support act ("The Tubs" -> "The Tubs + Stoop Kid") made the same event
        look new and it was listed twice. A ticket link the venue uses for
        only one scraped show identifies that event: any stored row with the
        same venue, date and link but another title is stale and is removed,
        so the current title gets recorded (and looked up) afresh.

        Links shared between shows (a venue's generic agenda page) are
        skipped. Returns the removed (venue, date, band) triples.
        """
        link_counts = Counter(
            (normalize_for_dedup(c.venue), c.ticket_link) for c in scraped if c.ticket_link
        )
        current: dict[tuple[str, str, str], set[str]] = {}
        for c in scraped:
            venue = normalize_for_dedup(c.venue)
            if c.ticket_link and link_counts[(venue, c.ticket_link)] == 1:
                key = (venue, c.date.isoformat(), c.ticket_link)
                current.setdefault(key, set()).add(normalize_for_dedup(c.band))
        if not current or not self.path.exists():
            return []

        with self.path.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        kept: list[dict] = []
        removed: list[tuple[str, str, str]] = []
        for row in rows:
            key = (normalize_for_dedup(row["Venue"]), row["Date"], row.get("Ticket/Event Link") or "")
            titles = current.get(key)
            if titles is not None and normalize_for_dedup(row["Band"]) not in titles:
                removed.append((row["Venue"], row["Date"], row["Band"]))
            else:
                kept.append(row)
        if removed:
            self._rewrite_with_current_header(kept)
            self._known = {self._dedup_key(r["Venue"], r["Date"], r["Band"]) for r in kept}
        return removed

    def append_row(
        self,
        concert: Concert,
        genre: str = "",
        event_description: str = "",
    ) -> None:
        is_new_file = not self.path.exists()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if is_new_file:
                writer.writerow(CSV_HEADER)
            writer.writerow([
                concert.venue,
                concert.date.isoformat(),
                concert.band,
                genre,
                event_description,
                concert.ticket_link,
            ])
        self._known.add(self._dedup_key(concert.venue, concert.date.isoformat(), concert.band))
