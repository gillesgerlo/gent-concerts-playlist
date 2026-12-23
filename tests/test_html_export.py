import csv
from datetime import date

from html_export import load_upcoming_rows, render_html, write_html

HEADER = ["Venue", "Date", "Band", "Genre", "Event Description", "Ticket/Event Link"]


def _write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        writer.writerows(rows)


def test_load_upcoming_rows_excludes_past_dates(tmp_path):
    path = tmp_path / "concerts.csv"
    _write_csv(path, [
        ["Missy Sippy", "2026-08-01", "Past Band", "", "", "http://past"],
        ["Missy Sippy", "2026-08-20", "Future Band", "", "", "http://future"],
    ])

    rows = load_upcoming_rows(path, today=date(2026, 8, 13))

    bands = [row["Band"] for row in rows]
    assert bands == ["Future Band"]


def test_load_upcoming_rows_sorts_by_date_ascending(tmp_path):
    path = tmp_path / "concerts.csv"
    _write_csv(path, [
        ["Missy Sippy", "2026-09-01", "Later Band", "", "", "http://later"],
        ["Missy Sippy", "2026-08-20", "Sooner Band", "", "", "http://sooner"],
    ])

    rows = load_upcoming_rows(path, today=date(2026, 8, 13))

    bands = [row["Band"] for row in rows]
    assert bands == ["Sooner Band", "Later Band"]


def test_load_upcoming_rows_returns_empty_list_when_csv_does_not_exist(tmp_path):
    rows = load_upcoming_rows(tmp_path / "missing.csv", today=date(2026, 8, 13))
    assert rows == []


def test_render_html_includes_band_name_genre_and_ticket_link():
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Future Band",
        "Genre": "Soul", "Event Description": "A great show.",
        "Ticket/Event Link": "http://future",
    }]

    html = render_html(rows, "Gent")

    assert "Future Band" in html
    assert "Soul" in html
    assert "A great show." in html
    assert 'href="http://future"' in html


def test_render_html_escapes_band_name_to_prevent_injection():
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "<script>alert(1)</script>",
        "Genre": "", "Event Description": "",
        "Ticket/Event Link": "http://future",
    }]

    html = render_html(rows, "Gent")

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def _datalist_html(html: str, list_id: str) -> str:
    start = html.index(f'<datalist id="{list_id}">')
    end = html.index("</datalist>", start)
    return html[start:end]


def test_render_html_includes_venue_filter_options_for_distinct_venues():
    rows = [
        {
            "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Band A",
            "Genre": "Soul", "Event Description": "",
            "Ticket/Event Link": "http://a",
        },
        {
            "Venue": "VIERNULVIER", "Date": "2026-08-21", "Band": "Band B",
            "Genre": "Jazz", "Event Description": "",
            "Ticket/Event Link": "http://b",
        },
    ]

    html = render_html(rows, "Gent")

    venue_options = _datalist_html(html, "venue-options")

    assert '<input id="venue-filter" type="search" list="venue-options"' in html
    assert '<option value="Missy Sippy"></option>' in venue_options
    assert '<option value="VIERNULVIER"></option>' in venue_options


def test_render_html_includes_genre_filter_options_for_distinct_genres():
    rows = [
        {
            "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Band A",
            "Genre": "Soul", "Event Description": "",
            "Ticket/Event Link": "http://a",
        },
        {
            "Venue": "VIERNULVIER", "Date": "2026-08-21", "Band": "Band B",
            "Genre": "Jazz", "Event Description": "",
            "Ticket/Event Link": "http://b",
        },
    ]

    html = render_html(rows, "Gent")

    genre_options = _datalist_html(html, "genre-options")

    assert '<input id="genre-filter" type="search" list="genre-options"' in html
    assert '<option value="Soul"></option>' in genre_options
    assert '<option value="Jazz"></option>' in genre_options


def test_render_html_genre_filter_excludes_blank_values():
    rows = [
        {
            "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Band A",
            "Genre": "", "Event Description": "",
            "Ticket/Event Link": "http://a",
        },
        {
            "Venue": "VIERNULVIER", "Date": "2026-08-21", "Band": "Band B",
            "Genre": "Jazz", "Event Description": "",
            "Ticket/Event Link": "http://b",
        },
    ]

    html = render_html(rows, "Gent")

    genre_options = _datalist_html(html, "genre-options")

    assert '<option value=""></option>' not in genre_options
    assert genre_options.count("<option") == 1


def test_write_html_writes_upcoming_rows_to_html_path(tmp_path):
    csv_path = tmp_path / "concerts.csv"
    html_path = tmp_path / "concerts.html"
    _write_csv(csv_path, [
        ["Missy Sippy", "2026-08-01", "Past Band", "", "", "http://past"],
        ["Missy Sippy", "2026-08-20", "Future Band", "", "", "http://future"],
    ])

    write_html(csv_path, html_path, "Gent", today=date(2026, 8, 13))

    content = html_path.read_text(encoding="utf-8")
    assert "Future Band" in content
    assert "Past Band" not in content


def test_render_html_puts_the_city_name_in_the_title_and_heading():
    html = render_html([], "Brugge")
    assert "Brugge" in html
    assert "<title>" in html and "Brugge" in html.split("<title>", 1)[1].split("</title>", 1)[0]


def test_render_html_renders_cross_links_to_other_pages():
    html = render_html([], "Gent", other_pages=[("Brugge", "brugge.html")])
    assert 'href="brugge.html"' in html
    assert ">Switch to Brugge<" in html


def test_render_html_tolerates_a_row_dict_missing_the_newer_columns():
    # Simulates a CSV row read before the Address/Start Time/Free Entry
    # columns existed -- render_html must not KeyError on it.
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Future Band",
        "Genre": "Soul", "Event Description": "A great show.",
        "Ticket/Event Link": "http://future",
    }]

    html = render_html(rows, "Gent")

    assert "Future Band" in html


def test_render_html_groups_listing_rows_under_a_day_heading():
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Future Band",
        "Genre": "", "Event Description": "",
        "Ticket/Event Link": "http://future",
    }]

    html = render_html(rows, "Gent", today=date(2026, 8, 13))

    assert '<section class="day-group" data-date="2026-08-20">' in html
    assert "<h3 class=\"day\">Thursday 20 August</h3>" in html


def test_render_html_labels_the_ticket_link_as_event():
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Future Band",
        "Genre": "", "Event Description": "",
        "Ticket/Event Link": "http://future",
    }]

    html = render_html(rows, "Gent")

    assert '<a class="btn" href="http://future" target="_blank">Event</a>' in html


def test_render_html_adds_a_listen_link_when_track_lookup_has_a_matching_entry():
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Future Band",
        "Genre": "", "Event Description": "",
        "Ticket/Event Link": "http://future",
    }]
    track_lookup = {"Missy Sippy|2026-08-20|Future Band": ["abc123", "def456"]}

    html = render_html(rows, "Gent", track_lookup=track_lookup, playlist_id="PL1")

    assert (
        '<a class="btn btn--play" href="https://music.youtube.com/watch?v=abc123&amp;list=PL1" '
        'target="_blank">▶ Listen</a>'
    ) in html
    assert "def456" not in html


def test_render_html_adds_a_listen_link_when_row_band_has_a_smart_quote_the_tracker_key_lacks():
    # The tracker key is normalized (straight apostrophe) by PlaylistTracker,
    # but the CSV's displayed Band text can still carry the scraped source's
    # own punctuation (e.g. a curly apostrophe) -- the lookup must line up.
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Howlin’ Bones",
        "Genre": "", "Event Description": "",
        "Ticket/Event Link": "http://future",
    }]
    track_lookup = {"Missy Sippy|2026-08-20|Howlin' Bones": ["abc123"]}

    html = render_html(rows, "Gent", track_lookup=track_lookup, playlist_id="PL1")

    assert (
        '<a class="btn btn--play" href="https://music.youtube.com/watch?v=abc123&amp;list=PL1" '
        'target="_blank">▶ Listen</a>'
    ) in html


def test_render_html_omits_the_listen_link_when_track_lookup_has_no_matching_entry():
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Future Band",
        "Genre": "", "Event Description": "",
        "Ticket/Event Link": "http://future",
    }]

    html = render_html(rows, "Gent", track_lookup={}, playlist_id="PL1")

    assert "▶ Listen" not in html


def test_render_html_listen_link_omits_list_param_without_a_playlist_id():
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Future Band",
        "Genre": "", "Event Description": "",
        "Ticket/Event Link": "http://future",
    }]
    track_lookup = {"Missy Sippy|2026-08-20|Future Band": ["abc123"]}

    html = render_html(rows, "Gent", track_lookup=track_lookup)

    assert '<a class="btn btn--play" href="https://music.youtube.com/watch?v=abc123" target="_blank">▶ Listen</a>' in html


def test_render_html_omits_the_swimlane_section():
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Future Band",
        "Genre": "Soul", "Event Description": "", "Ticket/Event Link": "http://future",
    }]

    html = render_html(rows, "Gent", today=date(2026, 8, 13))

    assert 'class="tonight"' not in html
    assert 'class="gig"' not in html
    assert 'class="lane"' not in html
    assert "Tonight in" not in html
    assert "This week in" not in html


def test_render_html_includes_the_past_day_pruning_hook():
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Future Band",
        "Genre": "Soul", "Event Description": "", "Ticket/Event Link": "http://future",
    }]

    html = render_html(rows, "Gent", today=date(2026, 8, 13))

    assert ".day-group.is-past" in html
    assert 'timeZone: "Europe/Brussels"' in html
    assert "prunePastDays" in html


def test_render_html_emits_a_hidden_empty_fallback_when_rows_exist():
    rows = [{
        "Venue": "Missy Sippy", "Date": "2026-08-20", "Band": "Future Band",
        "Genre": "Soul", "Event Description": "", "Ticket/Event Link": "http://future",
    }]

    html = render_html(rows, "Gent", today=date(2026, 8, 13))

    assert '<p class="empty" id="empty-state" hidden>' in html




def test_render_html_links_the_privacy_policy():
    # Google's OAuth consent screen requires the homepage to link its privacy policy.
    assert '<a href="privacy.html">privacy policy</a>' in render_html([], "Gent")


def test_render_html_includes_goatcounter_script():
    from html_export import GOATCOUNTER_SCRIPT

    page = render_html([], "Gent")
    assert GOATCOUNTER_SCRIPT in page
    assert page.index(GOATCOUNTER_SCRIPT) < page.index("</head>")


def test_privacy_page_discloses_goatcounter_but_is_not_counted():
    from pathlib import Path

    from html_export import GOATCOUNTER_SCRIPT

    privacy = (Path(__file__).parent.parent / "privacy.html").read_text(encoding="utf-8")
    assert GOATCOUNTER_SCRIPT not in privacy
    assert "GoatCounter" in privacy
