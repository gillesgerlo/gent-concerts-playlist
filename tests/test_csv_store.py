import csv
from datetime import date

import csv_store
import html_export
from csv_store import CsvStore
from scrapers.base import Concert

LEGACY_HEADER = ["Venue", "Date", "Band", "Genre", "Event Description", "Ticket/Event Link"]


def _concert(**overrides):
    defaults = dict(
        venue="Missy Sippy",
        date=date(2026, 8, 20),
        band="Donovan Keith Band",
        description="Deep soul from Austin, Texas.",
        ticket_link="https://example.com/tickets",
    )
    defaults.update(overrides)
    return Concert(**defaults)


def test_csv_header_matches_html_export_columns():
    # csv_store.CSV_HEADER and html_export.COLUMNS are independently
    # maintained lists of the same nine columns (a pre-existing pattern in
    # this codebase, not new duplication) -- pin them equal so any future
    # drift between the two fails loudly here instead of silently
    # producing blank/misaligned HTML cells.
    assert csv_store.CSV_HEADER == html_export.COLUMNS


def test_is_known_false_when_csv_does_not_exist_yet(tmp_path):
    store = CsvStore(tmp_path / "concerts.csv")
    assert store.is_known("Missy Sippy", date(2026, 8, 20), "Donovan Keith Band") is False


def test_append_row_creates_file_with_header_and_row(tmp_path):
    path = tmp_path / "concerts.csv"
    store = CsvStore(path)
    store.append_row(
        _concert(), genre="Soul", event_description="Live at Missy Sippy tonight."
    )

    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    assert rows[0] == [
        "Venue", "Date", "Band", "Genre", "Event Description", "Ticket/Event Link",
    ]
    assert rows[1] == [
        "Missy Sippy", "2026-08-20", "Donovan Keith Band", "Soul", "Live at Missy Sippy tonight.",
        "https://example.com/tickets",
    ]


def test_append_row_omits_genre_and_description_when_not_provided(tmp_path):
    path = tmp_path / "concerts.csv"
    store = CsvStore(path)
    store.append_row(_concert())

    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    # Genre and Event Description default to blank when not provided
    assert rows[1][3:5] == ["", ""]


def test_append_row_then_is_known_true_for_that_concert(tmp_path):
    store = CsvStore(tmp_path / "concerts.csv")
    store.append_row(_concert())
    assert store.is_known("Missy Sippy", date(2026, 8, 20), "Donovan Keith Band") is True


def test_is_known_true_when_loaded_from_a_preexisting_csv(tmp_path):
    path = tmp_path / "concerts.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Venue", "Date", "Band", "Genre", "Event Description", "Ticket/Event Link"])
        writer.writerow(["FROZE Venue", "2026-08-25", "FROZE", "Hip hop", "A wild show.", "https://example.com"])

    store = CsvStore(path)
    assert store.is_known("FROZE Venue", date(2026, 8, 25), "FROZE") is True
    assert store.is_known("FROZE Venue", date(2026, 8, 26), "FROZE") is False


def test_csvstore_auto_upgrades_a_legacy_six_column_csv_header_on_load(tmp_path):
    path = tmp_path / "concerts.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(LEGACY_HEADER)
        writer.writerow(["Missy Sippy", "2026-08-20", "Donovan Keith Band", "Soul",
                          "Live at Missy Sippy tonight.", "https://example.com/tickets"])

    store = CsvStore(path)

    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    # (a) the file's header is now the current 6-column CSV_HEADER
    assert rows[0] == csv_store.CSV_HEADER
    # (b) the original row's values are unchanged
    assert rows[1] == [
        "Missy Sippy", "2026-08-20", "Donovan Keith Band", "Soul",
        "Live at Missy Sippy tonight.", "https://example.com/tickets",
    ]
    # (c) is_known() still recognizes the pre-existing row after the upgrade
    assert store.is_known("Missy Sippy", date(2026, 8, 20), "Donovan Keith Band") is True


def test_is_known_true_for_a_band_differing_only_by_smart_vs_straight_apostrophe(tmp_path):
    store = CsvStore(tmp_path / "concerts.csv")
    store.append_row(_concert(band="Howlin’ Bones"))

    assert store.is_known("Missy Sippy", date(2026, 8, 20), "Howlin' Bones") is True


def test_csvstore_does_not_touch_a_csv_already_on_the_current_header(tmp_path):
    path = tmp_path / "concerts.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(csv_store.CSV_HEADER)
        writer.writerow(["Missy Sippy", "2026-08-20", "Donovan Keith Band", "Soul",
                          "Live at Missy Sippy tonight.", "https://example.com/tickets"])
    original_contents = path.read_text(encoding="utf-8")

    CsvStore(path)

    assert path.read_text(encoding="utf-8") == original_contents


def test_append_row_after_auto_upgrade_adds_new_row_to_upgraded_csv(tmp_path):
    path = tmp_path / "concerts.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(LEGACY_HEADER)
        writer.writerow(["Missy Sippy", "2026-08-20", "Donovan Keith Band", "Soul",
                          "Live at Missy Sippy tonight.", "https://example.com/tickets"])

    store = CsvStore(path)
    store.append_row(
        _concert(venue="Charlatan", date=date(2026, 9, 18), band="FROZE"),
        genre="Rock", event_description="A great show.",
    )

    rows = html_export.load_upcoming_rows(path, today=date(2026, 1, 1))
    new_row = next(row for row in rows if row["Band"] == "FROZE")
    assert new_row["Genre"] == "Rock"
    assert new_row["Event Description"] == "A great show."


SNUFFEL_LINK = "https://snuffel.be/events/hopeless-fantastics/"


def _write_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(csv_store.CSV_HEADER)
        for venue, day, band, link in rows:
            writer.writerow([venue, day, band, "", "", link])


def _bands(path):
    with path.open(newline="", encoding="utf-8") as f:
        return [row["Band"] for row in csv.DictReader(f)]


def test_drop_renamed_removes_rows_for_the_same_event_under_an_older_title(tmp_path):
    path = tmp_path / "concerts.csv"
    _write_rows(path, [
        ("Snuffel Hostel", "2027-01-21", "Hopeless Fantastics", SNUFFEL_LINK),
        ("Snuffel Hostel", "2027-01-21", "Hopeless Fantatics", SNUFFEL_LINK),
        ("Snuffel Hostel", "2027-01-21", "Hopeless Fanatics", SNUFFEL_LINK),
    ])
    store = CsvStore(path)
    scraped = [_concert(
        venue="Snuffel Hostel", date=date(2027, 1, 21),
        band="Hopeless Fanatics", ticket_link=SNUFFEL_LINK,
    )]

    removed = store.drop_renamed(scraped)

    assert _bands(path) == ["Hopeless Fanatics"]
    assert removed == [
        ("Snuffel Hostel", "2027-01-21", "Hopeless Fantastics"),
        ("Snuffel Hostel", "2027-01-21", "Hopeless Fantatics"),
    ]
    assert not store.is_known("Snuffel Hostel", date(2027, 1, 21), "Hopeless Fantastics")
    assert store.is_known("Snuffel Hostel", date(2027, 1, 21), "Hopeless Fanatics")


def test_drop_renamed_makes_a_retitled_event_new_again(tmp_path):
    path = tmp_path / "concerts.csv"
    _write_rows(path, [("Cactus", "2026-12-07", "The Tubs", "https://cactus/tubs")])
    store = CsvStore(path)
    scraped = [_concert(
        venue="Cactus", date=date(2026, 12, 7),
        band="The Tubs + Stoop Kid", ticket_link="https://cactus/tubs",
    )]

    store.drop_renamed(scraped)

    assert _bands(path) == []
    assert not store.is_known("Cactus", date(2026, 12, 7), "The Tubs + Stoop Kid")


def test_drop_renamed_ignores_a_link_the_venue_shares_between_shows(tmp_path):
    path = tmp_path / "concerts.csv"
    generic = "https://www.hotclub.gent/programma.php"
    _write_rows(path, [("Hot Club Gent", "2026-10-01", "HOT CATS DE GAND", generic)])
    store = CsvStore(path)
    scraped = [
        _concert(venue="Hot Club Gent", date=date(2026, 10, 1), band="OLIVIER QUARTET", ticket_link=generic),
        _concert(venue="Hot Club Gent", date=date(2026, 10, 2), band="Other", ticket_link=generic),
    ]

    assert store.drop_renamed(scraped) == []
    assert _bands(path) == ["HOT CATS DE GAND"]


def test_drop_renamed_keeps_rows_on_other_dates_and_without_a_link(tmp_path):
    path = tmp_path / "concerts.csv"
    _write_rows(path, [
        ("Cactus", "2026-12-08", "The Tubs", "https://cactus/tubs"),
        ("Cactus", "2026-12-07", "Someone", ""),
    ])
    store = CsvStore(path)
    scraped = [
        _concert(venue="Cactus", date=date(2026, 12, 7), band="The Tubs + Stoop Kid", ticket_link="https://cactus/tubs"),
        _concert(venue="Cactus", date=date(2026, 12, 7), band="Other", ticket_link=""),
    ]

    assert store.drop_renamed(scraped) == []
    assert _bands(path) == ["The Tubs", "Someone"]


def test_drop_renamed_treats_punctuation_variants_as_the_same_title(tmp_path):
    path = tmp_path / "concerts.csv"
    _write_rows(path, [("Cactus", "2026-12-07", "Guns N’ Roses", "https://cactus/gnr")])
    store = CsvStore(path)
    scraped = [_concert(venue="Cactus", date=date(2026, 12, 7), band="Guns N' Roses", ticket_link="https://cactus/gnr")]

    assert store.drop_renamed(scraped) == []


def test_is_known_matches_the_same_event_titled_with_an_extra_subtitle(tmp_path):
    # VIERNULVIER's own site said "De Mens"; UiTinVlaanderen says "De Mens -
    # Late Night". Same venue, same date: the same show, not a new one.
    store = CsvStore(tmp_path / "concerts.csv")
    store.append_row(_concert(venue="VIERNULVIER", date=date(2027, 1, 15), band="De Mens"))

    assert store.is_known("VIERNULVIER", date(2027, 1, 15), "De Mens - Late Night")
    assert store.is_known("VIERNULVIER", date(2027, 1, 15), "the tallest man on earth") is False
    assert store.is_known("VIERNULVIER", date(2027, 1, 16), "De Mens - Late Night") is False
    assert store.is_known("Ringo", date(2027, 1, 15), "De Mens - Late Night") is False


def test_is_known_needs_more_than_a_tiny_overlap(tmp_path):
    store = CsvStore(tmp_path / "concerts.csv")
    store.append_row(_concert(venue="Ringo", date=date(2027, 1, 15), band="Mo"))

    assert store.is_known("Ringo", date(2027, 1, 15), "Mono") is False


def test_fill_genres_updates_selected_rows_and_looks_each_band_up_once(tmp_path):
    store = CsvStore(tmp_path / "concerts.csv")
    store.append_row(_concert(venue="A", date=date(2027, 1, 1), band="Band"))
    store.append_row(_concert(venue="B", date=date(2027, 1, 2), band="Band"))
    store.append_row(_concert(venue="C", date=date(2027, 1, 3), band="Other"), genre="Jazz")
    calls = []

    looked_up, changed, errors = store.fill_genres(
        lambda band: calls.append(band) or "Rock", lambda row: not row["Genre"]
    )

    assert (looked_up, changed, errors) == (2, 2, [])
    assert calls == ["Band"]
    with (tmp_path / "concerts.csv").open(encoding="utf-8") as f:
        assert [r["Genre"] for r in csv.DictReader(f)] == ["Rock", "Rock", "Jazz"]


def test_fill_genres_stops_after_repeated_errors(tmp_path):
    store = CsvStore(tmp_path / "concerts.csv")
    for i in range(6):
        store.append_row(_concert(venue="A", date=date(2027, 1, 1), band=f"Band {i}"))
    calls = []

    def _down(band):
        calls.append(band)
        raise RuntimeError("Deezer HTTP 503")

    looked_up, changed, errors = store.fill_genres(_down, lambda row: True)

    assert len(calls) == 3
    assert (looked_up, changed) == (0, 0)
    assert errors[-1].startswith("stopped genre lookups")
