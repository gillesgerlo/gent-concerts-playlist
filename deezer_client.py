"""Artist genre lookup via Deezer's public API (no key needed).

Replaced Last.fm on 2026-12-23: since 2026-12-01 Last.fm answers every read
call with HTTP 403 / error 33 ("Pro Required") unless the key owner pays for
Pro. Deezer has no per-artist genre, so the artist's genre is the most common
genre across their albums. Deezer's genres are a small fixed vocabulary
("Rock", "Alternative", "Rap/Hip Hop", "Electro", ...), which keeps the page's
genre filter clean.
"""

import re
import time
from collections import Counter

import requests

BASE_URL = "https://api.deezer.com"
TIMEOUT = 10

# Deezer allows 50 requests / 5 s per IP; stay a little under it.
_MIN_INTERVAL = 0.12
_QUOTA_ERROR_CODE = 4
_QUOTA_RETRIES = 3
_QUOTA_BACKOFF_SECONDS = 5
_ALBUM_LIMIT = 10

# Several Deezer artists can share a name (two "Hessian"s: an electro producer
# and the Belgian punk-metal band). Deezer can't tell which one is playing, so
# a shared name only resolves when one namesake is clearly the famous one.
_DOMINANT_MIN_FANS = 5000
_DOMINANT_FAN_RATIO = 20

_last_request_at = 0.0
_genre_names: dict[int, str | None] = {}


class DeezerError(RuntimeError):
    pass


# Separators between co-billed acts on a shared bill (e.g. "PISSBUGS +
# GEITENVEL") or between an artist and a work they're performing (e.g. "múm x
# 'La Vie Rêvée'"). Only the first (headline) segment is looked up.
_BILL_SEPARATOR_RE = re.compile(r"\s+[+/x×|]\s+", re.IGNORECASE)

# A quoted subtitle/work title following the artist name, e.g. the "'Time of
# the Heathen'" half of "Alabaster DePlume x 'Time of the Heathen'". Requires
# a preceding space so it doesn't fire on an apostrophe inside a name, e.g.
# "Humo's Rock Rally".
_QUOTED_SUBTITLE_RE = re.compile(r"\s+['‘’\"].*$")

_TRAILING_PARENTHETICAL_RE = re.compile(r"\s*\([^)]*\)\s*$")

# Kinky Star prefixes its listing titles with the name of its own concert
# night, e.g. "IN DIE STER: Fake Alien (BE) + De Standaardmaat (BE)". Only
# strip it when what follows still ends in a short origin tag like "(BE)" --
# the signature of this pattern -- so an unrelated colon is left alone.
_SERIES_PREFIX_RE = re.compile(
    r"^[^:()]{1,40}:\s+(?=.*\([A-Za-z]{2,4}(?:/[A-Za-z]{2,4})?\)\s*$)"
)

# Fallback-only splits, tried when the cleaned name itself has no exact match:
# a label before ":" or ">" ("CONCERT: Oriana Ikomo", "Cinematis > THE
# ODYSSEY"), and a duo joined by "&"/"en"/"and"/"," ("Lore Graulus & Olivier
# Vander Bauwede"), whose first name is then looked up.
_LABEL_PREFIX_RE = re.compile(r"^.*[:>]\s*")
_DUO_SEPARATOR_RE = re.compile(r"\s+(?:&|en|and|met|with)\s+|,\s+", re.IGNORECASE)


def _normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.casefold())


def _primary_artist_name(band: str) -> str:
    # Split on the co-bill separator first, before touching parentheticals:
    # the series-prefix strip needs the headline segment's own trailing
    # origin tag ("Fake Alien (BE)") still in place as its signal.
    name = _BILL_SEPARATOR_RE.split(band, maxsplit=1)[0]
    name = _SERIES_PREFIX_RE.sub("", name, count=1)
    name = _TRAILING_PARENTHETICAL_RE.sub("", name)
    stripped = _QUOTED_SUBTITLE_RE.sub("", name)
    if stripped.strip():
        name = stripped
    return name.strip()


def _candidate_names(band: str) -> list[str]:
    """Names to try, most to least specific; the first exact Deezer match wins."""
    primary = _primary_artist_name(band)
    candidates = [primary]
    after_label = _LABEL_PREFIX_RE.sub("", primary).strip()
    if after_label and after_label != primary:
        candidates.append(after_label)
    # Split the most-stripped name only, and only a real duo ("Lore Graulus &
    # Olivier Vander Bauwede"): a one-word side is usually part of a title
    # ("Meet & Greet ...").
    parts = _DUO_SEPARATOR_RE.split(candidates[-1], maxsplit=1)
    if len(parts) == 2 and len(parts[0].split()) >= 2 and len(parts[1].split()) >= 2:
        candidates.append(parts[0].strip())
    seen: set[str] = set()
    unique = []
    for name in candidates:
        key = _normalize_name(name)
        if key and key not in seen:
            seen.add(key)
            unique.append(name)
    return unique


def _get(path: str, params: dict | None = None) -> dict:
    global _last_request_at
    for attempt in range(_QUOTA_RETRIES + 1):
        wait = _MIN_INTERVAL - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()
        response = requests.get(f"{BASE_URL}{path}", params=params, timeout=TIMEOUT)
        if response.status_code >= 400:
            raise DeezerError(f"Deezer HTTP {response.status_code}")
        body = response.json()
        error = body.get("error") if isinstance(body, dict) else None
        if not error:
            return body
        # Deezer reports errors as HTTP 200 with an "error" object.
        if error.get("code") == _QUOTA_ERROR_CODE and attempt < _QUOTA_RETRIES:
            time.sleep(_QUOTA_BACKOFF_SECONDS)
            continue
        raise DeezerError(f"Deezer error {error.get('code')}: {error.get('message')}")
    raise AssertionError("unreachable")


def _find_artist(name: str) -> dict | None:
    hits = _get("/search/artist", {"q": name, "limit": 10}).get("data") or []
    # Deezer search is fuzzy; only trust an exact (normalized) name match so a
    # small local act never inherits a bigger namesake-ish artist's genre
    # ("Monkey Mask" -> "Money Mark").
    wanted = _normalize_name(name)
    exact = [a for a in hits if _normalize_name(a.get("name", "")) == wanted]
    if not exact:
        return None
    exact.sort(key=lambda a: a.get("nb_fan") or 0, reverse=True)
    if len(exact) == 1:
        return exact[0]
    top, runner_up = (a.get("nb_fan") or 0 for a in exact[:2])
    if top >= _DOMINANT_MIN_FANS and top >= _DOMINANT_FAN_RATIO * max(runner_up, 1):
        return exact[0]
    return None  # ambiguous namesakes: no genre beats a wrong one


def _genre_name(genre_id: int) -> str | None:
    if genre_id not in _genre_names:
        _genre_names[genre_id] = _get(f"/genre/{genre_id}").get("name")
    return _genre_names[genre_id]


def genre_for_artist(band: str) -> str | None:
    for name in _candidate_names(band):
        artist = _find_artist(name)
        if artist is None:
            continue
        albums = _get(f"/artist/{artist['id']}/albums", {"limit": _ALBUM_LIMIT}).get("data") or []
        counts = Counter(
            album["genre_id"] for album in albums if (album.get("genre_id") or 0) > 0
        )
        if not counts:
            return None  # the right artist, but no genre on Deezer
        return _genre_name(counts.most_common(1)[0][0])
    return None
