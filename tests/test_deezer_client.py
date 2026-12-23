import pytest

import deezer_client


@pytest.fixture(autouse=True)
def _no_throttle(monkeypatch):
    monkeypatch.setattr(deezer_client, "_MIN_INTERVAL", 0)
    monkeypatch.setattr(deezer_client, "_QUOTA_BACKOFF_SECONDS", 0)
    monkeypatch.setattr(deezer_client, "_genre_names", {})


def _fake_api(monkeypatch, fake_response, artists, albums, genres=None, calls=None):
    """Serve /search/artist from `artists` (query -> hits), album lists from
    `albums` (artist id -> genre ids) and genre names from `genres`."""
    genres = genres or {152: "Rock", 85: "Alternative", 464: "Metal"}

    def _get(url, params=None, timeout=None):
        path = url.removeprefix(deezer_client.BASE_URL)
        if calls is not None:
            calls.append((path, params))
        if path == "/search/artist":
            return fake_response({"data": artists.get(params["q"], [])})
        if path.startswith("/artist/"):
            artist_id = int(path.split("/")[2])
            return fake_response({"data": [{"genre_id": g} for g in albums[artist_id]]})
        if path.startswith("/genre/"):
            return fake_response({"id": int(path.split("/")[2]), "name": genres[int(path.split("/")[2])]})
        raise AssertionError(path)

    monkeypatch.setattr(deezer_client.requests, "get", _get)


def test_returns_the_most_common_album_genre_of_the_exact_match(monkeypatch, fake_response):
    _fake_api(
        monkeypatch, fake_response,
        artists={"De Mens": [{"id": 1, "name": "De Mens", "nb_fan": 2615}]},
        albums={1: [152, 85, 152, -1, 0]},
    )
    assert deezer_client.genre_for_artist("De Mens") == "Rock"


def test_rejects_a_fuzzy_search_hit_with_another_name(monkeypatch, fake_response):
    # Deezer search is fuzzy: "Monkey Mask" comes back as "Money Mark".
    _fake_api(
        monkeypatch, fake_response,
        artists={"Monkey Mask": [{"id": 1, "name": "Money Mark", "nb_fan": 9000}]},
        albums={1: [152]},
    )
    assert deezer_client.genre_for_artist("Monkey Mask") is None


def test_ambiguous_namesakes_get_no_genre(monkeypatch, fake_response):
    # Two Deezer artists called "Hessian": an electro producer and the
    # Belgian punk-metal band. Neither is clearly the famous one.
    _fake_api(
        monkeypatch, fake_response,
        artists={"Hessian": [
            {"id": 1, "name": "Hessian", "nb_fan": 997},
            {"id": 2, "name": "Hessian", "nb_fan": 25},
        ]},
        albums={1: [152], 2: [464]},
    )
    assert deezer_client.genre_for_artist("Hessian") is None


def test_a_clearly_famous_namesake_wins(monkeypatch, fake_response):
    _fake_api(
        monkeypatch, fake_response,
        artists={"Peaches": [
            {"id": 2, "name": "Peaches", "nb_fan": 19},
            {"id": 1, "name": "Peaches", "nb_fan": 50502},
        ]},
        albums={1: [85], 2: [152]},
    )
    assert deezer_client.genre_for_artist("Peaches") == "Alternative"


def test_matching_ignores_case_and_punctuation(monkeypatch, fake_response):
    _fake_api(
        monkeypatch, fake_response,
        artists={"Alizade": [{"id": 1, "name": "ALIZADE", "nb_fan": 6626}]},
        albums={1: [85]},
    )
    assert deezer_client.genre_for_artist("Alizade") == "Alternative"


def test_an_artist_without_album_genres_gets_none(monkeypatch, fake_response):
    _fake_api(
        monkeypatch, fake_response,
        artists={"Saving Nico": [{"id": 1, "name": "Saving Nico", "nb_fan": 9}]},
        albums={1: [-1, 0]},
    )
    assert deezer_client.genre_for_artist("Saving Nico") is None


def test_falls_back_to_the_name_after_a_label_prefix(monkeypatch, fake_response):
    calls = []
    _fake_api(
        monkeypatch, fake_response,
        artists={"Oriana Ikomo": [{"id": 1, "name": "Oriana Ikomo", "nb_fan": 300}]},
        albums={1: [85]},
        calls=calls,
    )
    assert deezer_client.genre_for_artist("CONCERT: Oriana Ikomo") == "Alternative"
    searched = [p["q"] for path, p in calls if path == "/search/artist"]
    assert searched == ["CONCERT: Oriana Ikomo", "Oriana Ikomo"]


def test_genre_names_are_fetched_once(monkeypatch, fake_response):
    calls = []
    _fake_api(
        monkeypatch, fake_response,
        artists={
            "A Band": [{"id": 1, "name": "A Band", "nb_fan": 1}],
            "B Band": [{"id": 2, "name": "B Band", "nb_fan": 1}],
        },
        albums={1: [152], 2: [152]},
        calls=calls,
    )
    deezer_client.genre_for_artist("A Band")
    deezer_client.genre_for_artist("B Band")
    assert [path for path, _ in calls].count("/genre/152") == 1


def test_retries_a_quota_error_then_succeeds(monkeypatch, fake_response):
    responses = [
        fake_response({"error": {"type": "Exception", "message": "Quota limit exceeded", "code": 4}}),
        fake_response({"data": []}),
    ]
    monkeypatch.setattr(deezer_client.requests, "get", lambda *a, **k: responses.pop(0))
    assert deezer_client.genre_for_artist("Anyone") is None
    assert responses == []


def test_raises_on_a_non_quota_error_object(monkeypatch, fake_response):
    monkeypatch.setattr(
        deezer_client.requests, "get",
        lambda *a, **k: fake_response({"error": {"message": "Invalid query", "code": 600}}),
    )
    with pytest.raises(deezer_client.DeezerError, match="600"):
        deezer_client.genre_for_artist("Anyone")


def test_raises_on_an_http_error(monkeypatch, fake_response):
    monkeypatch.setattr(
        deezer_client.requests, "get", lambda *a, **k: fake_response({}, status_code=503)
    )
    with pytest.raises(deezer_client.DeezerError, match="503"):
        deezer_client.genre_for_artist("Anyone")


@pytest.mark.parametrize("band, expected", [
    ("WASTE + GENDER REVEAL ATOMIC BOMB", ["WASTE"]),
    ("Donovan Keith Band (US)", ["Donovan Keith Band"]),
    ("Alabaster DePlume x 'Time of the Heathen'", ["Alabaster DePlume"]),
    ("IN DIE STER: Fake Alien (BE) + De Standaardmaat (BE)", ["Fake Alien"]),
    ("Queer Stars: AMUKA (BE)", ["AMUKA"]),
    ("Cinematis > THE ODYSSEY", ["Cinematis > THE ODYSSEY", "THE ODYSSEY"]),
    ("Lore Graulus & Olivier Vander Bauwede", ["Lore Graulus & Olivier Vander Bauwede", "Lore Graulus"]),
    # A one-word side is part of a title, not a duo.
    ("Feest van het Boek: Meet & Greet Herman Brusselmans",
     ["Feest van het Boek: Meet & Greet Herman Brusselmans", "Meet & Greet Herman Brusselmans"]),
    # The full name is tried first; the frontman only as a fallback.
    ("Guy Verlinde & The Artisans of Solace", ["Guy Verlinde & The Artisans of Solace", "Guy Verlinde"]),
])
def test_candidate_names(band, expected):
    assert deezer_client._candidate_names(band) == expected


def test_a_possessive_apostrophe_is_not_a_quoted_subtitle():
    # "Humo's Rock Rally" must not be cut down to "Humo" (a real, unrelated artist).
    assert deezer_client._candidate_names("Humo's Rock Rally '26: Halve Finale")[0] != "Humo"
