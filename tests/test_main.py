# tests/test_main.py
from datetime import date
from pathlib import Path

import pytest

import main
from generate_story import story_path
from scrapers.base import Concert

_REAL_PUBLISH_TO_GITHUB = main._publish_to_github  # before the autouse fixture stubs it


@pytest.fixture(autouse=True)
def _isolate_side_effects(monkeypatch, tmp_path):
    # main.main() opens a browser tab and pushes to GitHub after every run;
    # each test now supplies its own html path via a fake city, so all that is
    # left to silence here is the browser and the git push.
    monkeypatch.setattr(main.webbrowser, "open", lambda url: None)
    monkeypatch.setattr(main, "_publish_to_github", lambda paths: None)
    monkeypatch.setattr("generate_story.STORY_DIR", tmp_path / "stories")


def test_search_query_strips_trailing_em_dash_subtitle():
    band = 'WRONG MAN – "Here’s That Feeling" LP Release + Lotus & Sicko'
    assert main._search_query(band) == "WRONG MAN"


def test_search_query_strips_trailing_parenthetical():
    assert main._search_query("JAWDROPPED (Los Angeles, USA)") == "JAWDROPPED"


def test_search_query_leaves_plain_band_name_untouched():
    assert main._search_query("Radiohead") == "Radiohead"


def test_search_query_does_not_split_on_a_hyphen_without_surrounding_spaces():
    assert main._search_query("Anti-Flag") == "Anti-Flag"


def test_search_query_splits_on_slash_co_bill():
    assert main._search_query("Moor Mother / Razen") == "Moor Mother"


def test_search_query_splits_on_plus_co_bill():
    assert main._search_query("PISSBUGS + GEITENVEL") == "PISSBUGS"


def test_search_query_splits_on_at_sign_for_uitinvlaanderen_style_titles():
    assert main._search_query("Lunasix @ Ledebergse Feesten 2026") == "Lunasix"


def test_search_query_keeps_unquoted_side_of_x_screening_title():
    assert main._search_query("Alabaster DePlume x 'Time of the Heathen'") == "Alabaster DePlume"


def test_search_query_keeps_unquoted_side_of_x_screening_title_when_film_is_first():
    assert main._search_query("'The Evil Dead' x BL!NDMAN") == "BL!NDMAN"


def test_search_query_handles_x_screening_title_with_curly_quotes():
    assert main._search_query("múm x ‘La Vie Rêvée’") == "múm"


def test_search_query_strips_a_kinky_star_style_series_name_prefix():
    # Kinky Star names its own recurring concert nights ("IN DIE STER",
    # "NNC", "STAR TRIP", ...) and prefixes the h2 title with that name, so
    # the scraped Band field is "SERIES NAME: Artist (BE) + Support (BE)".
    # That prefix isn't a co-bill separator, so it survived query-building
    # untouched and made both the YT Music and Last.fm lookups fail.
    band = "IN DIE STER: Fake Alien (BE) + De Standaardmaat (BE)"
    assert main._search_query(band) == "Fake Alien"


def test_search_query_strips_a_series_name_prefix_with_no_co_bill():
    assert main._search_query("Queer Stars: AMUKA (BE)") == "AMUKA"


def test_search_query_leaves_a_colon_without_a_trailing_origin_tag_untouched():
    # Only strip a "Prefix: " lead-in when what follows still ends in a
    # short origin tag like "(BE)" — the actual signature of Kinky Star's
    # series-name prefix. Without that signal, a colon can be part of a
    # real title (e.g. a DJ set name), so leave it alone.
    assert main._search_query("Kinky & Bass: Ado Invites") == "Kinky & Bass: Ado Invites"


def test_lookup_artist_info_returns_video_ids_on_a_match(monkeypatch):
    monkeypatch.setattr(main, "search_artist", lambda band: {"browseId": "UC1", "artist": "Radiohead"})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: (
        [{"videoId": "aaa"}, {"videoId": "bbb"}], "English rock band."
    ))

    assert main._lookup_artist_info("Radiohead") == ["aaa", "bbb"]


def test_lookup_artist_info_searches_with_the_subtitle_stripped(monkeypatch):
    captured = {}
    monkeypatch.setattr(main, "search_artist", lambda band: captured.setdefault("band", band) and None)

    main._lookup_artist_info('WRONG MAN – "Here’s That Feeling" LP Release + Lotus & Sicko')

    assert captured["band"] == "WRONG MAN"


def test_lookup_artist_info_returns_empty_when_artist_not_found(monkeypatch):
    monkeypatch.setattr(main, "search_artist", lambda band: None)
    assert main._lookup_artist_info("Some Unknown Band") == []


def test_lookup_artist_info_returns_empty_when_artist_has_no_tracks(monkeypatch):
    monkeypatch.setattr(main, "search_artist", lambda band: {"browseId": "UC1", "artist": "X"})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: ([], None))
    assert main._lookup_artist_info("X") == []


def test_lookup_genre_delegates_to_lastfm_client(monkeypatch):
    monkeypatch.setattr(main, "genre_for_artist", lambda band: "Alternative Rock")
    assert main._lookup_genre("Radiohead") == "Alternative Rock"


def test_lookup_genre_searches_with_the_parenthetical_stripped(monkeypatch):
    captured = {}
    monkeypatch.setattr(main, "genre_for_artist", lambda band: captured.setdefault("band", band))

    main._lookup_genre("JAWDROPPED (Los Angeles, USA)")

    assert captured["band"] == "JAWDROPPED"


def test_lookup_event_description_uses_the_ticket_page_meta_description_when_present(monkeypatch):
    monkeypatch.setattr(main, "fetch_description", lambda url: "Page meta description.")
    concert = Concert(venue="Missy Sippy", date=date(2026, 8, 20), band="X",
                       description="Listing blurb.", ticket_link="http://x")

    assert main._lookup_event_description(concert) == "Page meta description."


def test_lookup_event_description_falls_back_to_the_listing_blurb(monkeypatch):
    monkeypatch.setattr(main, "fetch_description", lambda url: None)
    concert = Concert(venue="Missy Sippy", date=date(2026, 8, 20), band="X",
                       description="Deep soul from Austin, Texas.", ticket_link="http://x")

    assert main._lookup_event_description(concert) == "Deep soul from Austin, Texas."


def test_lookup_event_description_truncates_the_listing_blurb_fallback(monkeypatch):
    monkeypatch.setattr(main, "fetch_description", lambda url: None)
    long_blurb = "A" * 45 + " " + "B" * 300
    concert = Concert(venue="Missy Sippy", date=date(2026, 8, 20), band="X",
                       description=long_blurb, ticket_link="http://x")

    assert main._lookup_event_description(concert) == "A" * 45 + "…"


def test_lookup_event_description_returns_none_when_both_sources_are_empty(monkeypatch):
    monkeypatch.setattr(main, "fetch_description", lambda url: None)
    concert = Concert(venue="Missy Sippy", date=date(2026, 8, 20), band="X",
                       description="", ticket_link="http://x")

    assert main._lookup_event_description(concert) is None


class _FakeScraper:
    def __init__(self, concerts):
        self._concerts = concerts

    def scrape(self):
        return self._concerts


def _fake_city(tmp_path, scrapers, key="test"):
    from cities import City
    return City(
        key=key,
        display_name="Test",
        playlist_name="Upcoming Concerts Test",
        csv_path=tmp_path / "concerts.csv",
        html_path=tmp_path / "listing.html",
        tracker_path=tmp_path / "playlist_tracks.json",
        scrapers=scrapers,
    )


def _run_with_frozen_today(monkeypatch, today):
    class _FrozenDate(date):
        @classmethod
        def today(cls):
            return today

    monkeypatch.setattr(main, "date", _FrozenDate)


def _stub_env_and_auth(monkeypatch):
    monkeypatch.setattr(main, "load_dotenv", lambda: None)
    monkeypatch.setattr(main, "load_client", lambda: None)
    monkeypatch.setattr(main, "authenticate", lambda: None)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(main, "get_or_create_playlist", lambda title: "PL1")
    monkeypatch.setattr(main, "rebuild_playlist", lambda playlist_id, ordered_video_ids, dry_run=False: None)
    monkeypatch.setattr(main, "fetch_description", lambda url: None)


def test_run_exits_cleanly_when_youtube_auth_fails(monkeypatch, capsys, tmp_path):
    _stub_env_and_auth(monkeypatch)

    def _fail():
        raise main.YouTubeAuthError("token refresh failed: invalid_grant")

    monkeypatch.setattr(main, "authenticate", _fail)
    monkeypatch.setattr(main, "CITIES", {"gent": _fake_city(tmp_path, [])})

    with pytest.raises(SystemExit) as exc_info:
        main.main(["gent"])

    assert exc_info.value.code == 1
    out = capsys.readouterr().out
    assert "YouTube authentication failed" in out
    assert "youtube_oauth_login.py" in out  # tells you how to fix it


def test_run_exits_cleanly_when_get_or_create_playlist_fails_at_startup(monkeypatch, capsys, tmp_path):
    # Auth is global, so a failing playlist lookup is not caught per city: it
    # must end the run with a non-zero exit (so a scheduled CI run shows red)
    # rather than a traceback or a silent success.
    _stub_env_and_auth(monkeypatch)

    def _fail(title):
        raise RuntimeError("GET playlists failed (403): accessNotConfigured")

    monkeypatch.setattr(main, "get_or_create_playlist", _fail)
    monkeypatch.setattr(main, "CITIES", {"gent": _fake_city(tmp_path, [])})

    with pytest.raises(SystemExit) as exc_info:
        main.main(["gent"])

    assert exc_info.value.code == 1
    assert "YouTube startup failed" in capsys.readouterr().out


def test_main_isolates_a_failing_city_from_the_rest(monkeypatch, tmp_path, capsys):
    # With more than one selected city, a non-auth failure inside a later city's
    # pipeline must not be mislabeled as an auth failure, must not trigger a
    # re-auth prompt, and must not abort the cities that already completed.
    from cities import City

    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))
    monkeypatch.setattr(main, "search_artist", lambda band: None)
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)

    def _city(key, scrapers):
        base = tmp_path / key
        return City(
            key=key,
            display_name=key.title(),
            playlist_name=f"Upcoming Concerts {key.title()}",
            csv_path=base / "concerts.csv",
            html_path=base / "listing.html",
            tracker_path=base / "playlist_tracks.json",
            scrapers=scrapers,
        )

    good = Concert(venue="Missy Sippy", date=date(2026, 8, 20), band="Good Band",
                   description="", ticket_link="http://x")
    city0 = _city("alpha", [("Missy Sippy", _FakeScraper([good]))])
    city1 = _city("beta", [("Missy Sippy", _FakeScraper([]))])
    monkeypatch.setattr(main, "CITIES", {"alpha": city0, "beta": city1})

    # The failure has to come from inside run() — get_or_create_playlist now
    # runs before the per-city try/except on purpose, because auth is global.
    real_write_html = main.write_html

    def _write_html(*args, **kwargs):
        if _write_html.calls:
            raise RuntimeError("beta pipeline blew up")
        _write_html.calls.append(args)
        return real_write_html(*args, **kwargs)

    _write_html.calls = []
    monkeypatch.setattr(main, "write_html", _write_html)

    main.main([])  # all cities; must not raise and must not sys.exit

    assert city0.csv_path.exists()
    assert "Good Band" in city0.csv_path.read_text()  # first city completed

    out = capsys.readouterr().out
    assert "City 'beta' failed, continuing:" in out
    assert "authentication failed" not in out


def test_main_publishes_only_the_cities_that_completed(monkeypatch, tmp_path, capsys):
    # A failed city never reaches write_html, so its HTML file does not exist.
    # Handing that path to `git add` fails the whole commit and would keep the
    # *successful* city's regenerated page off GitHub Pages.
    from cities import City

    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))
    monkeypatch.setattr(main, "search_artist", lambda band: None)
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)

    def _city(key):
        base = tmp_path / key
        return City(
            key=key,
            display_name=key.title(),
            playlist_name=f"Upcoming Concerts {key.title()}",
            csv_path=base / "concerts.csv",
            html_path=base / "listing.html",
            tracker_path=base / "playlist_tracks.json",
            scrapers=[("Missy Sippy", _FakeScraper([]))],
        )

    city0, city1 = _city("alpha"), _city("beta")
    monkeypatch.setattr(main, "CITIES", {"alpha": city0, "beta": city1})

    real_write_html = main.write_html

    def _write_html(*args, **kwargs):
        if _write_html.calls:
            raise RuntimeError("beta pipeline blew up")
        _write_html.calls.append(args)
        return real_write_html(*args, **kwargs)

    _write_html.calls = []
    monkeypatch.setattr(main, "write_html", _write_html)

    pushed: list[list] = []
    opened: list[str] = []
    monkeypatch.setattr(main, "_publish_to_github", lambda paths: pushed.append(list(paths)))
    monkeypatch.setattr(main.webbrowser, "open", lambda url: opened.append(url))

    main.main([])

    # beta's non-existent page is not staged, and neither is beta's state:
    # its run failed, so its CSV/tracker must not be published half-done.
    # alpha's state goes along with its page (its CSV has no rows, so is absent).
    assert pushed == [[city0.html_path, city0.tracker_path, story_path(city0)]]
    assert opened == [city0.html_path.resolve().as_uri()]


def test_main_publishes_the_csv_and_tracker_so_a_fresh_ci_checkout_has_them(
    monkeypatch, tmp_path
):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))
    monkeypatch.setattr(main, "search_artist", lambda band: None)
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)
    concert = Concert(
        venue="Missy Sippy", date=date(2026, 8, 20), band="Some Band",
        description="", ticket_link="https://example.com",
    )
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper([concert]))])
    monkeypatch.setattr(main, "CITIES", {"test": city})
    pushed: list[list] = []
    monkeypatch.setattr(main, "_publish_to_github", lambda paths: pushed.append(list(paths)))

    main.main(["test"])

    assert pushed == [[city.html_path, city.csv_path, city.tracker_path, story_path(city)]]


def test_main_publishes_todays_story_image(monkeypatch, tmp_path):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))
    monkeypatch.setattr(main, "search_artist", lambda band: None)
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)
    concert = Concert(
        venue="Missy Sippy", date=date(2026, 8, 13), band="Tonight Band",
        description="", ticket_link="https://example.com",
    )
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper([concert]))])
    monkeypatch.setattr(main, "CITIES", {"test": city})
    pushed: list[list] = []
    monkeypatch.setattr(main, "_publish_to_github", lambda paths: pushed.append(list(paths)))

    main.main(["test"])

    assert story_path(city).exists()
    assert story_path(city) in pushed[0]


def test_main_still_publishes_the_listing_when_the_story_image_fails(monkeypatch, tmp_path, capsys):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper([]))])
    monkeypatch.setattr(main, "CITIES", {"test": city})

    def _boom(city, today):
        raise RuntimeError("font missing")

    monkeypatch.setattr(main, "write_daily_story", _boom)
    pushed: list[list] = []
    monkeypatch.setattr(main, "_publish_to_github", lambda paths: pushed.append(list(paths)))

    main.main(["test"])

    assert pushed == [[city.html_path, city.tracker_path]]
    assert "Story image for 'test' failed: font missing" in capsys.readouterr().out


def test_main_does_not_open_a_browser_on_a_ci_run(monkeypatch, tmp_path):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setenv("CI", "true")
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper([]))])
    monkeypatch.setattr(main, "CITIES", {"test": city})
    pushed: list[list] = []
    opened: list[str] = []
    monkeypatch.setattr(main, "_publish_to_github", lambda paths: pushed.append(list(paths)))
    monkeypatch.setattr(main.webbrowser, "open", lambda url: opened.append(url))

    main.main(["test"])

    assert len(pushed) == 1  # still publishes
    assert opened == []


def test_main_skips_the_push_when_no_city_completed(monkeypatch, tmp_path, capsys):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper([]))])
    monkeypatch.setattr(main, "CITIES", {"test": city})

    def _boom(*args, **kwargs):
        raise RuntimeError("pipeline blew up")

    monkeypatch.setattr(main, "write_html", _boom)

    pushed: list[list] = []
    opened: list[str] = []
    monkeypatch.setattr(main, "_publish_to_github", lambda paths: pushed.append(list(paths)))
    monkeypatch.setattr(main.webbrowser, "open", lambda url: opened.append(url))

    main.main(["test"])  # must not raise, must not sys.exit

    assert pushed == []
    assert opened == []
    assert "City 'test' failed, continuing:" in capsys.readouterr().out


def test_run_writes_genre_and_event_description_columns(monkeypatch, tmp_path):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))

    concerts = [
        Concert(venue="Missy Sippy", date=date(2026, 8, 20), band="Full Info Band",
                description="Listing blurb text.", ticket_link="http://x"),
    ]
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper(concerts))])

    monkeypatch.setattr(main, "search_artist", lambda band: {"browseId": "UC1", "artist": band})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: (
        [{"videoId": "vid1"}], "Ignored YouTube bio."
    ))
    monkeypatch.setattr(main, "fetch_description", lambda url: "Page meta description.")

    genre_calls = []

    def _fake_genre(band):
        genre_calls.append(band)
        return "Alt Rock"

    monkeypatch.setattr(main, "genre_for_artist", _fake_genre)

    main.run(city, "PL1")

    # Genre is looked up unconditionally now, no longer gated on a missing YouTube bio.
    assert genre_calls == ["Full Info Band"]

    rows = (tmp_path / "concerts.csv").read_text().strip().splitlines()
    row = next(r for r in rows if "Full Info Band" in r).split(",")
    assert row[3] == "Alt Rock"
    assert row[4] == "Page meta description."


def test_run_falls_back_to_listing_blurb_when_page_fetch_has_no_description(monkeypatch, tmp_path):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))

    concerts = [
        Concert(venue="Missy Sippy", date=date(2026, 8, 20), band="Blurb Band",
                description="Deep soul from Austin Texas.", ticket_link="http://x"),
    ]
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper(concerts))])

    monkeypatch.setattr(main, "search_artist", lambda band: None)
    monkeypatch.setattr(main, "genre_for_artist", lambda band: "Soul")
    # fetch_description already stubbed to return None by _stub_env_and_auth.

    main.run(city, "PL1")

    rows = (tmp_path / "concerts.csv").read_text().strip().splitlines()
    row = next(r for r in rows if "Blurb Band" in r).split(",")
    assert row[4] == "Deep soul from Austin Texas."


def test_run_leaves_columns_blank_when_no_genre_or_description_found(monkeypatch, tmp_path, capsys):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))

    concerts = [
        Concert(venue="Missy Sippy", date=date(2026, 8, 20), band="Empty Band",
                description="", ticket_link="http://x"),
    ]
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper(concerts))])

    monkeypatch.setattr(main, "search_artist", lambda band: None)
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)
    # fetch_description already stubbed to return None by _stub_env_and_auth.

    main.run(city, "PL1")

    rows = (tmp_path / "concerts.csv").read_text().strip().splitlines()
    row = next(r for r in rows if "Empty Band" in r).split(",")
    assert row[3] == ""
    assert row[4] == ""

    out = capsys.readouterr().out
    assert "Genres looked up: 1, found: 0" in out
    assert "No description found for: Empty Band" in out


def test_run_survives_a_single_artists_lookup_failure(monkeypatch, tmp_path, capsys):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))

    concerts = [
        Concert(venue="Missy Sippy", date=date(2026, 8, 20), band="Good Band", description="", ticket_link="http://x"),
        Concert(venue="Missy Sippy", date=date(2026, 8, 21), band="Bad Band", description="", ticket_link="http://y"),
    ]
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper(concerts))])

    def _fake_search_artist(band):
        if band == "Bad Band":
            raise RuntimeError("YouTube Music API error: quota exceeded")
        return {"browseId": "UC1", "artist": band}

    monkeypatch.setattr(main, "search_artist", _fake_search_artist)
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: ([{"videoId": "vid1"}], None))
    monkeypatch.setattr(main, "genre_for_artist", lambda band: "Rock")

    main.run(city, "PL1")  # must not raise

    csv_content = (tmp_path / "concerts.csv").read_text()
    assert "Good Band" in csv_content
    assert "Bad Band" in csv_content  # still recorded despite the lookup error

    out = capsys.readouterr().out
    assert "Lookup errors" in out
    assert "Bad Band" in out
    assert "No YouTube Music match for: Bad Band" not in out  # a transient error, not a genuine no-match


def test_run_writes_html_export_and_opens_it_in_the_browser(monkeypatch, tmp_path):
    # Writing the HTML now happens in run(city); opening it and pushing to
    # GitHub moved to main(), so this exercises the whole main() path.
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper([]))])
    monkeypatch.setattr(main, "CITIES", {"test": city})

    opened_urls = []
    monkeypatch.setattr(main.webbrowser, "open", lambda url: opened_urls.append(url))

    main.main(["test"])

    assert city.html_path.exists()
    assert opened_urls == [city.html_path.resolve().as_uri()]


def test_run_excludes_a_cover_gig_from_the_csv_and_the_playlist(monkeypatch, tmp_path, capsys):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))

    concerts = [
        Concert(venue="Charlatan", date=date(2026, 9, 4), band="Six Blade Knife",
                description="Brengt een stomend eerbetoon aan de legendarische muziek van Dire Straits.",
                ticket_link="http://x"),
    ]
    city = _fake_city(tmp_path, [("Charlatan", _FakeScraper(concerts))])

    search_calls = []
    genre_calls = []
    # No stub: the "eerbetoon aan ... Dire Straits" blurb must trip the real
    # is_tribute() keyword filter that replaced the MusicBrainz lookup.
    monkeypatch.setattr(main, "search_artist", lambda band: search_calls.append(band) or {"browseId": "UC1", "artist": band})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: ([{"videoId": "vid1"}], None))
    monkeypatch.setattr(main, "genre_for_artist", lambda band: genre_calls.append(band) or "Rock")

    main.run(city, "PL1")

    assert search_calls == []  # never even looked up on YouTube Music
    assert genre_calls == []  # nor Last.fm — a confirmed tribute skips every other lookup
    assert not (tmp_path / "concerts.csv").exists()  # never logged at all

    out = capsys.readouterr().out
    assert "Excluded as cover/tribute gigs: Six Blade Knife" in out


def test_run_includes_a_metal_show_now_that_genre_filtering_is_off(monkeypatch, tmp_path, capsys):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))

    concerts = [
        Concert(venue="VIERNULVIER", date=date(2026, 9, 5), band="Beherit",
                description="De schaduw over Belgie.", ticket_link="http://x"),
    ]
    city = _fake_city(tmp_path, [("VIERNULVIER", _FakeScraper(concerts))])

    search_calls = []
    monkeypatch.setattr(main, "search_artist", lambda band: search_calls.append(band) or {"browseId": "UC1", "artist": band})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: ([{"videoId": "vid1"}], None))
    monkeypatch.setattr(main, "genre_for_artist", lambda band: "black metal")

    main.run(city, "PL1")

    assert search_calls == ["Beherit"]
    rows = (tmp_path / "concerts.csv").read_text().strip().splitlines()
    assert any("Beherit" in r for r in rows)
    out = capsys.readouterr().out
    assert "Excluded for genre" not in out


def test_run_logs_a_party_in_the_csv_but_skips_the_playlist_add(monkeypatch, tmp_path, capsys):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))

    concerts = [
        Concert(venue="Ringo Music Bar", date=date(2026, 8, 14), band="BRITPOP! - A Night Out",
                description="The ultimate Britpop party returns, our DJs will take you on a ride.",
                ticket_link="http://x"),
    ]
    city = _fake_city(tmp_path, [("Ringo Music Bar", _FakeScraper(concerts))])

    search_calls = []
    monkeypatch.setattr(main, "search_artist", lambda band: search_calls.append(band) or {"browseId": "UC1", "artist": band})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: ([{"videoId": "vid1"}], None))
    monkeypatch.setattr(main, "genre_for_artist", lambda band: "Britpop")

    main.run(city, "PL1")

    assert search_calls == []  # party: never looked up on YouTube Music
    csv_content = (tmp_path / "concerts.csv").read_text()
    assert "BRITPOP! - A Night Out" in csv_content  # but still logged, per the CSV design

    out = capsys.readouterr().out
    assert "Tracks in rebuilt playlist: 0" in out
    assert "Party/DJ set, no track lookup: BRITPOP! - A Night Out" in out


def test_run_includes_concerts_from_the_uitinvlaanderen_scraper(monkeypatch, tmp_path):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))

    festival_act = Concert(
        venue="Sfeertent Ledeberg", date=date(2026, 8, 21),
        band="Lunasix @ Ledebergse Feesten 2026", description="",
        ticket_link="https://www.uitinvlaanderen.be/agenda/e/lunasix/1",
    )
    city = _fake_city(tmp_path, [("UiTinVlaanderen", _FakeScraper([festival_act]))])

    monkeypatch.setattr(main, "search_artist", lambda band: None)
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)

    main.run(city, "PL1")

    csv_content = (tmp_path / "concerts.csv").read_text()
    assert "Lunasix @ Ledebergse Feesten 2026" in csv_content


def test_run_rebuilds_the_playlist_from_the_pruned_tracker_in_date_order(monkeypatch, tmp_path):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 60)
    _run_with_frozen_today(monkeypatch, date(2026, 9, 7))

    # A stale entry already in the tracker file: must be pruned before the rebuild.
    (tmp_path / "playlist_tracks.json").write_text(
        '{"Missy Sippy|2026-09-01|Past Band": ["gone1"]}'
    )

    concerts = [
        Concert(venue="Missy Sippy", date=date(2026, 10, 1), band="Later Band",
                description="", ticket_link="http://late"),
        Concert(venue="Missy Sippy", date=date(2026, 9, 20), band="Sooner Band",
                description="", ticket_link="http://soon"),
    ]
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper(concerts))])

    ids_by_browse_id = {"UC_Sooner Band": ["s1", "s2"], "UC_Later Band": ["l1", "l2"]}
    monkeypatch.setattr(main, "search_artist", lambda band: {"browseId": f"UC_{band}", "artist": band})
    monkeypatch.setattr(
        main, "get_artist_info",
        lambda channel_id, track_limit=2: ([{"videoId": v} for v in ids_by_browse_id[channel_id]], None),
    )
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)

    captured = {}
    monkeypatch.setattr(
        main, "rebuild_playlist",
        lambda playlist_id, ordered_video_ids, dry_run=False: captured.update(
            playlist_id=playlist_id, ids=list(ordered_video_ids), dry_run=dry_run
        ),
    )

    main.run(city, "PL1")

    assert captured["playlist_id"] == "PL1"
    assert captured["dry_run"] is False
    # Sooner Band (2026-09-20) before Later Band (2026-10-01); stale Past Band dropped.
    assert captured["ids"] == ["s1", "s2", "l1", "l2"]

    import json
    saved = json.loads((tmp_path / "playlist_tracks.json").read_text())
    assert "Missy Sippy|2026-09-01|Past Band" not in saved
    assert saved["Missy Sippy|2026-09-20|Sooner Band"] == ["s1", "s2"]


def test_run_summary_reports_the_rebuilt_playlist_size(monkeypatch, tmp_path, capsys):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 60)
    _run_with_frozen_today(monkeypatch, date(2026, 9, 7))

    concerts = [
        Concert(venue="Missy Sippy", date=date(2026, 9, 20), band="Two Track Band",
                description="", ticket_link="http://x"),
    ]
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper(concerts))])
    monkeypatch.setattr(main, "search_artist", lambda band: {"browseId": "UC1", "artist": band})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: (
        [{"videoId": "a"}, {"videoId": "b"}], None
    ))
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)

    main.run(city, "PL1")

    out = capsys.readouterr().out
    assert "Tracks in rebuilt playlist: 2" in out
    assert "Tracks added to" not in out


def test_run_dry_run_previews_the_rebuild_but_still_writes_csv_tracker_and_html(monkeypatch, tmp_path):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 60)
    _run_with_frozen_today(monkeypatch, date(2026, 9, 7))

    concerts = [
        Concert(venue="Missy Sippy", date=date(2026, 9, 20), band="DryRun Band",
                description="", ticket_link="http://x"),
    ]
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper(concerts))])
    monkeypatch.setattr(main, "search_artist", lambda band: {"browseId": "UC1", "artist": band})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: ([{"videoId": "d1"}], None))
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)

    captured = {}
    monkeypatch.setattr(
        main, "rebuild_playlist",
        lambda playlist_id, ordered_video_ids, dry_run=False: captured.update(dry_run=dry_run),
    )

    main.run(city, "PL1", dry_run=True)

    assert captured["dry_run"] is True
    assert (tmp_path / "concerts.csv").read_text().count("DryRun Band") == 1
    import json
    saved = json.loads((tmp_path / "playlist_tracks.json").read_text())
    assert saved["Missy Sippy|2026-09-20|DryRun Band"] == ["d1"]
    assert city.html_path.exists()


def test_run_survives_a_rebuild_playlist_exception(monkeypatch, tmp_path, capsys):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))

    concerts = [
        Concert(venue="Missy Sippy", date=date(2026, 8, 20), band="Good Band",
                description="", ticket_link="http://x"),
    ]
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper(concerts))])
    monkeypatch.setattr(main, "search_artist", lambda band: {"browseId": "UC1", "artist": band})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: ([{"videoId": "vid1"}], None))
    monkeypatch.setattr(main, "genre_for_artist", lambda band: "Rock")

    def _boom(playlist_id, ordered_video_ids, dry_run=False):
        raise RuntimeError("YouTube Music API error: playlist not found")

    monkeypatch.setattr(main, "rebuild_playlist", _boom)

    main.run(city, "PL1")  # must not raise

    assert "Good Band" in (tmp_path / "concerts.csv").read_text()
    import json
    saved = json.loads((tmp_path / "playlist_tracks.json").read_text())
    assert saved["Missy Sippy|2026-08-20|Good Band"] == ["vid1"]  # tracker.save() still runs

    out = capsys.readouterr().out
    assert "Warning: failed to rebuild playlist" in out


def test_run_skips_the_rebuild_and_tracker_save_when_the_tracker_file_is_unreadable(
    monkeypatch, tmp_path, capsys
):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 60)
    _run_with_frozen_today(monkeypatch, date(2026, 9, 7))

    junk = "{not valid json"
    (tmp_path / "playlist_tracks.json").write_text(junk)

    concerts = [
        Concert(venue="Missy Sippy", date=date(2026, 9, 20), band="Some Band",
                description="", ticket_link="http://x"),
    ]
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper(concerts))])
    monkeypatch.setattr(main, "search_artist", lambda band: {"browseId": "UC1", "artist": band})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: ([{"videoId": "v1"}], None))
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)

    rebuild_calls = []
    monkeypatch.setattr(
        main, "rebuild_playlist",
        lambda playlist_id, ordered_video_ids, dry_run=False: rebuild_calls.append(playlist_id),
    )

    main.run(city, "PL1")  # must not raise

    assert rebuild_calls == []  # rebuild skipped entirely
    # The unreadable file is left exactly as it was, not clobbered with {}.
    assert (tmp_path / "playlist_tracks.json").read_text() == junk
    # The rest of the run still completed.
    assert (tmp_path / "concerts.csv").exists()
    assert "Some Band" in (tmp_path / "concerts.csv").read_text()
    assert city.html_path.exists()

    out = capsys.readouterr().out
    assert "could not read" in out
    assert str(city.tracker_path) in out


def test_main_strips_the_dry_run_flag_and_threads_it_into_run(monkeypatch, tmp_path):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 60)
    _run_with_frozen_today(monkeypatch, date(2026, 9, 7))
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper([]))], key="gent")
    monkeypatch.setattr(main, "CITIES", {"gent": city})

    calls = []
    monkeypatch.setattr(main, "run", lambda c, playlist_id, dry_run=False: calls.append((c.key, dry_run)))

    main.main(["gent", "--dry-run"])

    assert calls == [("gent", True)]


def test_main_dry_run_flag_works_without_a_city_argument(monkeypatch, tmp_path):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 60)
    _run_with_frozen_today(monkeypatch, date(2026, 9, 7))
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper([]))], key="gent")
    monkeypatch.setattr(main, "CITIES", {"gent": city})

    calls = []
    monkeypatch.setattr(main, "run", lambda c, playlist_id, dry_run=False: calls.append((c.key, dry_run)))

    main.main(["--dry-run"])

    assert calls == [("gent", True)]


def test_main_dry_run_skips_the_github_push_and_the_browser_open(monkeypatch, tmp_path, capsys):
    # --dry-run is a full local run: the page is still regenerated on disk, but
    # nothing leaves the machine -- no commit/push to the remote, no browser tab.
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 60)
    _run_with_frozen_today(monkeypatch, date(2026, 9, 7))
    monkeypatch.setattr(main, "search_artist", lambda band: None)
    monkeypatch.setattr(main, "genre_for_artist", lambda band: None)
    city = _fake_city(tmp_path, [("Missy Sippy", _FakeScraper([]))], key="gent")
    monkeypatch.setattr(main, "CITIES", {"gent": city})

    pushed: list = []
    opened: list = []
    monkeypatch.setattr(main, "_publish_to_github", lambda paths: pushed.append(list(paths)))
    monkeypatch.setattr(main.webbrowser, "open", lambda url: opened.append(url))

    main.main(["gent", "--dry-run"])

    assert pushed == []
    assert opened == []
    assert city.html_path.exists()  # page still regenerated locally
    assert "dry-run" in capsys.readouterr().out


def test_lookup_artist_info_drops_songs_without_a_playable_video(monkeypatch):
    # YT Music lists unavailable songs with videoId None; recording those put
    # [None, None] in the tracker and made every playlist sync retry them.
    monkeypatch.setattr(main, "search_artist", lambda query: {"browseId": "UC1"})
    monkeypatch.setattr(
        main, "get_artist_info",
        lambda browse_id, track_limit=2: ([{"videoId": None}, {"videoId": "ok1"}, {}], None),
    )

    assert main._lookup_artist_info("The Dead") == ["ok1"]


def test_publish_stages_a_removed_story_and_tolerates_a_never_committed_one(
    monkeypatch, tmp_path
):
    import subprocess

    repo = tmp_path / "repo"
    repo.mkdir()
    run = lambda *args: subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)  # noqa: E731
    run("init", "-q")
    run("config", "user.email", "t@example.com")
    run("config", "user.name", "t")
    (repo / "kept.png").write_bytes(b"x")
    (repo / "gone.png").write_bytes(b"x")
    run("add", ".")
    run("commit", "-qm", "init")
    (repo / "gone.png").unlink()
    (repo / "kept.png").write_bytes(b"y")
    monkeypatch.chdir(repo)
    # Stop before pull/push: there is no remote to talk to.
    real_run = subprocess.run
    monkeypatch.setattr(
        main.subprocess, "run",
        lambda cmd, **kw: None if cmd[1] in ("pull", "push") else real_run(cmd, **kw),
    )

    _REAL_PUBLISH_TO_GITHUB([Path("kept.png"), Path("gone.png"), Path("never.png")])

    assert run("show", "--name-status", "--format=", "HEAD").stdout.decode().split() == [
        "D", "gone.png", "M", "kept.png",
    ]


def test_run_replaces_a_retitled_event_instead_of_adding_a_duplicate(monkeypatch, tmp_path):
    # A venue fixing a typo in a title used to add a second row (and a second
    # set of playlist tracks) for the same event, because dedup keys on the
    # band name. The event's own ticket link ties the old and new titles together.
    import json

    _stub_env_and_auth(monkeypatch)
    _run_with_frozen_today(monkeypatch, date(2027, 1, 1))
    link = "https://snuffel.be/events/hopeless-fantastics/"
    (tmp_path / "concerts.csv").write_text(
        "Venue,Date,Band,Genre,Event Description,Ticket/Event Link\n"
        f"Snuffel Hostel,2027-01-21,Hopeless Fantastics,,,{link}\n"
    )
    (tmp_path / "playlist_tracks.json").write_text(json.dumps({
        "Snuffel Hostel|2027-01-21|Hopeless Fantastics": ["wrong-artist"],
    }))
    concerts = [Concert(venue="Snuffel Hostel", date=date(2027, 1, 21),
                        band="Hopeless Fanatics", description="", ticket_link=link)]
    city = _fake_city(tmp_path, [("Snuffel Hostel", _FakeScraper(concerts))])
    monkeypatch.setattr(main, "search_artist", lambda band: {"browseId": "UC1", "artist": band})
    monkeypatch.setattr(main, "get_artist_info", lambda channel_id, track_limit=2: ([{"videoId": "hf1"}], None))
    monkeypatch.setattr(main, "genre_for_artist", lambda band: "Indie Rock")

    main.run(city, "PL1")

    rows = (tmp_path / "concerts.csv").read_text().strip().splitlines()[1:]
    assert len(rows) == 1
    assert rows[0].split(",")[2:4] == ["Hopeless Fanatics", "Indie Rock"]
    assert json.loads((tmp_path / "playlist_tracks.json").read_text()) == {
        "Snuffel Hostel|2027-01-21|Hopeless Fanatics": ["hf1"],
    }


def test_run_fills_a_missing_genre_on_an_older_upcoming_row(monkeypatch, tmp_path):
    # A genre lookup that failed (or found nothing) on an earlier day is
    # retried each run while the concert is still upcoming; past rows and
    # rows that already have a genre are left alone.
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))
    (tmp_path / "concerts.csv").write_text(
        "Venue,Date,Band,Genre,Event Description,Ticket/Event Link\n"
        "Ringo,2026-08-01,Past Band,,,http://p\n"
        "Ringo,2026-08-20,Blank Band,,,http://b\n"
        "Ringo,2026-08-21,Known Band,Jazz,,http://k\n",
        encoding="utf-8",
    )
    city = _fake_city(tmp_path, [("Ringo", _FakeScraper([]))])
    looked_up = []
    monkeypatch.setattr(main, "genre_for_artist", lambda band: looked_up.append(band) or "Rock")

    main.run(city, "PL1")

    assert looked_up == ["Blank Band"]
    rows = (tmp_path / "concerts.csv").read_text(encoding="utf-8").splitlines()
    assert "Ringo,2026-08-20,Blank Band,Rock,,http://b" in rows
    assert "Ringo,2026-08-01,Past Band,,,http://p" in rows
    assert "Ringo,2026-08-21,Known Band,Jazz,,http://k" in rows


def test_run_raises_a_github_warning_for_scrape_and_genre_failures(monkeypatch, tmp_path, capsys):
    _stub_env_and_auth(monkeypatch)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(main.config, "WINDOW_DAYS", 30)
    _run_with_frozen_today(monkeypatch, date(2026, 8, 13))

    class _Broken:
        def scrape(self):
            raise RuntimeError("403 Client Error: Forbidden")

    concerts = [Concert(venue="Ringo", date=date(2026, 8, 20), band="Some Band",
                        description="", ticket_link="http://x")]
    city = _fake_city(tmp_path, [("Ringo", _FakeScraper(concerts)), ("Broken", _Broken())])
    monkeypatch.setattr(main, "search_artist", lambda band: None)

    def _down(band):
        raise RuntimeError("Deezer HTTP 503")

    monkeypatch.setattr(main, "genre_for_artist", _down)

    main.run(city, "PL1")

    out = capsys.readouterr().out
    warnings = [line for line in out.splitlines() if line.startswith("::warning::")]
    assert any("venue scrape failures" in w and "403" in w for w in warnings)
    assert any("genre lookups failed" in w and "Deezer HTTP 503" in w for w in warnings)
