import os
import re
import subprocess
import sys
import webbrowser
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

import config
from content_filters import is_party, is_tribute
from csv_store import CsvStore
from event_description import fetch_description, truncate_at_word_boundary
from filtering import filter_new, filter_upcoming
from generate_story import write_daily_story
from html_export import write_html
from deezer_client import genre_for_artist
from cities import CITIES, City
from scrapers.base import Concert
from ytmusic_client import get_artist_info, load_client, search_artist
from youtube_data_client import (
    YouTubeAuthError,
    authenticate,
    get_or_create_playlist,
    rebuild_playlist,
)
from playlist_tracker import PlaylistTracker

_SUBTITLE_SEPARATOR_RE = re.compile(r"\s+[–\-/+@]\s+")
_X_SEPARATOR_RE = re.compile(r"\s+x\s+", re.IGNORECASE)
_TRAILING_PARENTHETICAL_RE = re.compile(r"\s*\([^)]*\)\s*$")
_QUOTE_CHARS = "'\"‘’“”"

# Kinky Star names its own recurring concert nights ("IN DIE STER", "NNC",
# "STAR TRIP", ...) and prefixes its listing titles with that name, e.g.
# "IN DIE STER: Fake Alien (BE) + De Standaardmaat (BE)". That prefix isn't
# a co-bill separator or trailing qualifier, so it survives into the search
# query untouched otherwise. Only strip it when what follows still ends in a
# short origin tag like "(BE)"/"(DE/BR)" — the actual signature of this
# pattern — so an unrelated colon (e.g. a DJ set name) is left alone.
_SERIES_PREFIX_RE = re.compile(
    r"^[^:()]{1,40}:\s+(?=.*\([A-Za-z]{2,4}(?:/[A-Za-z]{2,4})?\)\s*$)"
)


def _is_quoted(segment: str) -> bool:
    segment = segment.strip()
    return bool(segment) and segment[0] in _QUOTE_CHARS


def _search_query(band: str) -> str:
    # Some venues (e.g. Trefpunt) render "ARTIST – release/support-act blurb"
    # as a single title string with no HTML separating the two, others
    # (e.g. Charlatan, VIERNULVIER) join co-billed acts with "/" or "+", and
    # others (e.g. Ringo, Missy Sippy) append "(City, Country)"/"(US)" origin
    # tags. All of this is useful in the displayed band name but makes YT
    # Music/Deezer artist search return zero results, so strip it for
    # search only, keeping just the first act.
    #
    # VIERNULVIER also runs "ARTIST x 'Film Title'" screening/AV events,
    # sometimes with the film title first instead ("'Film Title' x ARTIST"),
    # so for an " x " split we keep whichever side isn't quote-wrapped
    # rather than always taking the first part.
    #
    # UiTinVlaanderen-sourced listings (scrapers/uit.py) use
    # "ActName @ FestivalName YYYY" for per-act festival entries, so "@" is
    # included in the separator set above too.
    text = band
    x_parts = _X_SEPARATOR_RE.split(text, maxsplit=1)
    if len(x_parts) == 2 and _is_quoted(x_parts[0]) != _is_quoted(x_parts[1]):
        text = x_parts[1] if _is_quoted(x_parts[0]) else x_parts[0]

    query = _SUBTITLE_SEPARATOR_RE.split(text, maxsplit=1)[0]
    query = _SERIES_PREFIX_RE.sub("", query, count=1)
    query = _TRAILING_PARENTHETICAL_RE.sub("", query)
    return query.strip()


def _lookup_artist_info(band: str) -> list[str]:
    artist = search_artist(_search_query(band))
    if artist is None:
        return []
    songs, _description = get_artist_info(artist["browseId"], track_limit=2)
    # Unavailable songs come back with videoId None; they can't be played or
    # added to a playlist.
    return [s["videoId"] for s in songs if s.get("videoId")]


def _lookup_genre(band: str) -> str | None:
    return genre_for_artist(_search_query(band))


def _warn(message: str) -> None:
    """Print a warning; under GitHub Actions also raise it as an annotation,
    so a failing venue or lookup service shows on the run page instead of
    only in the log of an otherwise green run."""
    print(f"Warning: {message}")
    if os.environ.get("GITHUB_ACTIONS"):
        flat = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::warning::{flat}")


def _lookup_event_description(concert: Concert) -> str | None:
    description = fetch_description(concert.ticket_link)
    if description:
        return description
    if concert.description:
        return truncate_at_word_boundary(concert.description)
    return None


def _publish_to_github(paths: list[Path]) -> None:
    """Commit and push the updated page(s) and city state to GitHub."""
    try:
        for path in paths:
            if path.exists():
                subprocess.run(["git", "add", str(path)], check=True, capture_output=True)
            else:
                # A removed file (e.g. no story today) stages as a deletion;
                # --ignore-unmatch keeps a never-committed one from failing.
                subprocess.run(
                    ["git", "rm", "--cached", "--quiet", "--ignore-unmatch", str(path)],
                    check=True, capture_output=True,
                )
        subprocess.run(
            ["git", "commit", "-m", "Update concert listing"],
            check=True, capture_output=True,
        )
        # Scheduled CI runs and local runs both commit here: rebase onto
        # whichever pushed last instead of having the push rejected.
        subprocess.run(["git", "pull", "--rebase", "--autostash"], check=True, capture_output=True)
        subprocess.run(["git", "push"], check=True, capture_output=True)
        print("Published to GitHub Pages")
    except subprocess.CalledProcessError as exc:
        if b"nothing to commit" not in exc.stderr:
            print(f"Warning: Failed to push to GitHub: {exc.stderr.decode().strip()}")
    except Exception as exc:  # noqa: BLE001
        print(f"Warning: Could not push to GitHub: {exc}")


def run(city: City, playlist_id: str, dry_run: bool = False) -> None:
    store = CsvStore(city.csv_path)
    tracker = PlaylistTracker(city.tracker_path)

    today = date.today()

    all_concerts: list[Concert] = []
    scrape_failures: list[str] = []
    for venue_name, scraper in city.scrapers:
        print(f"Scraping {venue_name}...")
        try:
            all_concerts.extend(scraper.scrape())
        except Exception as exc:  # noqa: BLE001 - a single venue must never abort the run
            scrape_failures.append(f"{type(scraper).__name__}: {exc}")

    # Before the new-concert check: a retitled event's old row would
    # otherwise stay next to the new title as a duplicate.
    renamed = store.drop_renamed(all_concerts)
    for venue, event_date, band in renamed:
        tracker.remove(venue, event_date, band)
    if renamed:
        print(f"Retitled by the venue, old rows replaced: {', '.join(b for _, _, b in renamed)}")

    upcoming = filter_upcoming(all_concerts, config.WINDOW_DAYS, today)
    new_concerts = filter_new(upcoming, store)
    print(f"Found {len(upcoming)} concerts, {len(new_concerts)} new.")

    rows_written = 0
    no_track_match: list[str] = []
    no_description_match: list[str] = []
    lookup_errors: list[str] = []
    excluded_cover: list[str] = []
    excluded_party: list[str] = []
    for i, concert in enumerate(new_concerts, start=1):
        print(f"[{i}/{len(new_concerts)}] {concert.band} @ {concert.venue} ({concert.date})")
        # Keyword-only tribute/cover-act check against the band name and the
        # venue listing blurb. Cheap and local: it replaced a per-concert
        # MusicBrainz disambiguation lookup whose endpoint routinely tarpitted
        # the whole run at ~10s/concert. It runs before any network lookup so
        # an obvious tribute still skips every other call.
        if is_tribute(concert.band, concert.description):
            excluded_cover.append(concert.band)
            continue

        event_description_value: str | None = None
        description_errored = False
        try:
            event_description_value = _lookup_event_description(concert)
        except Exception as exc:  # noqa: BLE001 - one artist's failure must never abort the run
            lookup_errors.append(f"{concert.band} (event description): {exc}")
            description_errored = True

        detection_text = f"{concert.description} {event_description_value or ''}"

        is_party_event = is_party(concert.band, detection_text)

        track_ids: list[str] = []
        tracks_errored = False
        if not is_party_event:
            try:
                track_ids = _lookup_artist_info(concert.band)
            except Exception as exc:  # noqa: BLE001 - one artist's failure must never abort the run
                lookup_errors.append(f"{concert.band} (artist info): {exc}")
                tracks_errored = True

        if track_ids:
            tracker.record_tracks(
                concert.venue, concert.date.isoformat(), concert.band, track_ids
            )
        elif is_party_event:
            excluded_party.append(concert.band)
        elif not tracks_errored:
            no_track_match.append(concert.band)

        if not event_description_value and not description_errored:
            no_description_match.append(concert.band)

        # Genre is filled in below, together with older rows still missing one.
        store.append_row(concert, event_description=event_description_value or "")
        rows_written += 1

    # Every upcoming row without a genre, new or not, gets a (cheap) Deezer
    # lookup each run: a failed lookup heals itself the next day, and an act
    # that's new on Deezer gets its genre once it shows up there.
    genres_checked, genres_filled, genre_errors = store.fill_genres(
        _lookup_genre,
        lambda row: row["Date"] >= today.isoformat() and not row.get("Genre"),
    )
    lookup_errors.extend(genre_errors)

    if tracker.load_failed:
        # A corrupt/unreadable tracker file loaded as {}. Rebuilding from
        # that would wipe the live playlist; saving would clobber the file
        # with {}. Skip both this run and let the next run recover.
        print(
            f"Warning: could not read {tracker.tracker_path}; "
            f"skipping playlist rebuild and tracker save this run"
        )
        ordered_video_ids: list[str] = []
    else:
        tracker.prune_past(today)
        ordered_video_ids = tracker.ordered_video_ids()
        try:
            rebuild_playlist(playlist_id, ordered_video_ids, dry_run=dry_run)
        except Exception as exc:  # noqa: BLE001 - a rebuild failure must never abort the rest of the run
            print(f"Warning: failed to rebuild playlist: {exc}")
        tracker.save()

    other_pages = [
        (c.display_name, c.html_path.name)
        for c in CITIES.values()
        if c.key != city.key
    ]
    write_html(
        city.csv_path, city.html_path, city.display_name,
        playlist_id=playlist_id, other_pages=other_pages, track_lookup=tracker.data,
    )

    print(f"Concerts found in next {config.WINDOW_DAYS} days: {len(upcoming)}")
    print(f"New concerts recorded: {rows_written}")
    print(f"Tracks in rebuilt playlist: {len(ordered_video_ids)}")
    if no_track_match:
        print(f"No YouTube Music match for: {', '.join(no_track_match)}")
    print(f"Genres looked up: {genres_checked}, found: {genres_filled}")
    if no_description_match:
        print(f"No description found for: {', '.join(no_description_match)}")
    if excluded_cover:
        print(f"Excluded as cover/tribute gigs: {', '.join(excluded_cover)}")
    if excluded_party:
        print(f"Party/DJ set, no track lookup: {', '.join(excluded_party)}")
    if lookup_errors:
        print(f"Lookup errors: {'; '.join(lookup_errors)}")
    if genre_errors:
        _warn(f"{city.display_name}: genre lookups failed: {'; '.join(genre_errors[-3:])}")
    if scrape_failures:
        _warn(f"{city.display_name}: venue scrape failures: {'; '.join(scrape_failures)}")


def _select_cities(argv: list[str]) -> list[City]:
    if not argv:
        return list(CITIES.values())
    key = argv[0]
    if key not in CITIES:
        valid = ", ".join(sorted(CITIES))
        print(f"Unknown city '{key}'. Valid: {valid}")
        sys.exit(1)
    return [CITIES[key]]


def _run_all(selected: list[City], dry_run: bool = False) -> list[City]:
    """Run every selected city; return the ones that completed successfully."""
    load_client()
    authenticate()
    completed: list[City] = []
    for city in selected:
        # Auth is global: a playlist lookup failure here (revoked token,
        # API disabled) would fail every city the same way, so this call is
        # deliberately left OUTSIDE the per-city try/except and aborts the run.
        playlist_id = get_or_create_playlist(city.playlist_name)
        try:
            run(city, playlist_id, dry_run)
        except Exception as exc:  # noqa: BLE001 - one city must never abort the others
            print(f"City '{city.key}' failed, continuing: {exc}")
            continue
        completed.append(city)
    return completed


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    load_dotenv()

    dry_run = "--dry-run" in argv
    argv = [arg for arg in argv if arg != "--dry-run"]
    selected = _select_cities(argv)

    try:
        completed = _run_all(selected, dry_run)
    except YouTubeAuthError as exc:
        print(f"YouTube authentication failed: {exc}")
        print("Fix: run `python scripts/youtube_oauth_login.py` and update YOUTUBE_REFRESH_TOKEN.")
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001 - a global YouTube failure must exit non-zero, not traceback
        print(f"YouTube startup failed: {exc}")
        sys.exit(1)

    # Only cities that got all the way through write_html have an HTML file on
    # disk; `git add` on a missing path aborts the whole commit, which would
    # keep a *successful* city's regenerated page off GitHub Pages.
    written = [city.html_path for city in completed]
    state = [
        path
        for city in completed
        for path in (city.csv_path, city.tracker_path)
        if path.exists()
    ]
    if not written:
        return
    stories = []
    for city in completed:
        try:
            stories.append(write_daily_story(city, date.today()))
        except Exception as exc:  # noqa: BLE001 - a story image must never block the listing push
            print(f"Story image for '{city.key}' failed: {exc}")
    if dry_run:
        # --dry-run is a full local run: scrape, look things up, regenerate the
        # page(s) on disk and preview the playlist rebuild -- but touch nothing
        # off this machine. Skip the commit/push to the remote and the browser.
        print(
            f"[dry-run] regenerated {len(written)} page(s) locally; "
            f"skipping git push and browser open"
        )
        return
    _publish_to_github(written + state + stories)
    if os.environ.get("CI"):
        return  # headless scheduled run: no browser to open
    for path in written:
        webbrowser.open(path.resolve().as_uri())


if __name__ == "__main__":
    main()
