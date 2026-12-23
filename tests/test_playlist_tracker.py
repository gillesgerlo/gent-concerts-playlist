from datetime import date

from playlist_tracker import PlaylistTracker


def _tracker(tmp_path, data):
    t = PlaylistTracker(tmp_path / "playlist_tracks.json")
    t.data = dict(data)
    return t


def test_key_date_parses_the_iso_date_between_the_first_two_pipes(tmp_path):
    t = _tracker(tmp_path, {})
    assert t._key_date("Missy Sippy|2026-09-20|Some Band") == date(2026, 9, 20)


def test_key_date_is_unaffected_by_a_pipe_in_the_band_name(tmp_path):
    t = _tracker(tmp_path, {})
    assert t._key_date("Charlatan|2026-01-05|A|B (split bill)") == date(2026, 1, 5)


def test_prune_past_drops_entries_before_today_and_keeps_today_and_later(tmp_path):
    t = _tracker(tmp_path, {
        "V|2026-09-05|Yesterday Band": ["a1"],
        "V|2026-09-07|Today Band": ["b1", "b2"],
        "V|2026-09-09|Future Band": ["c1"],
    })

    t.prune_past(date(2026, 9, 7))

    assert t.data == {
        "V|2026-09-07|Today Band": ["b1", "b2"],
        "V|2026-09-09|Future Band": ["c1"],
    }


def test_prune_past_on_already_current_data_is_a_no_op(tmp_path):
    data = {"V|2026-12-01|Band": ["x1"]}
    t = _tracker(tmp_path, data)

    t.prune_past(date(2026, 9, 7))

    assert t.data == data


def test_ordered_video_ids_sorts_entries_by_concert_date(tmp_path):
    t = _tracker(tmp_path, {
        "V|2026-09-09|Later": ["late1", "late2"],
        "V|2026-09-05|Earlier": ["early1"],
    })

    assert t.ordered_video_ids() == ["early1", "late1", "late2"]


def test_ordered_video_ids_keeps_a_concerts_own_ids_in_recorded_order_and_adjacent(tmp_path):
    t = _tracker(tmp_path, {
        "V|2026-09-05|A": ["a1", "a2"],
        "V|2026-09-06|B": ["b1", "b2"],
    })

    assert t.ordered_video_ids() == ["a1", "a2", "b1", "b2"]


def test_ordered_video_ids_is_stable_for_same_date_entries(tmp_path):
    # Two concerts on the same date keep the dict's insertion order.
    t = _tracker(tmp_path, {
        "V|2026-09-05|First Inserted": ["f1"],
        "V|2026-09-05|Second Inserted": ["s1"],
    })

    assert t.ordered_video_ids() == ["f1", "s1"]


def test_ordered_video_ids_on_empty_data_returns_an_empty_list(tmp_path):
    assert _tracker(tmp_path, {}).ordered_video_ids() == []


def test_ordered_video_ids_drops_a_duplicate_id_keeping_the_earliest_dated_occurrence(tmp_path):
    # The same act recorded under two venue/title spellings (~8% of live data)
    # shares a video ID; the wholesale rebuild must not list it twice.
    t = _tracker(tmp_path, {
        "Charlatan|2026-09-20|Act (BE)": ["shared", "early_only"],
        "Missy Sippy|2026-10-05|Act": ["shared", "late_only"],
    })

    assert t.ordered_video_ids() == ["shared", "early_only", "late_only"]


def test_get_tracks_finds_entry_recorded_with_a_differently_quoted_band_name(tmp_path):
    # Two sources scraping the same concert can spell an apostrophe
    # differently (curly vs. straight); the key must still line up.
    t = _tracker(tmp_path, {})
    t.record_tracks("Zaal Goedleven", "2026-09-25", "Howlin’ Bones", ["v1", "v2"])

    assert t.get_tracks("Zaal Goedleven", "2026-09-25", "Howlin' Bones") == ["v1", "v2"]


def test_load_failed_is_false_for_an_absent_tracker_file(tmp_path):
    t = PlaylistTracker(tmp_path / "nope.json")
    assert t.load_failed is False
    assert t.data == {}


def test_load_failed_is_false_for_a_valid_tracker_file(tmp_path):
    path = tmp_path / "playlist_tracks.json"
    path.write_text('{"V|2026-09-20|Band": ["v1"]}')

    t = PlaylistTracker(path)

    assert t.load_failed is False
    assert t.data == {"V|2026-09-20|Band": ["v1"]}


def test_load_failed_is_true_and_data_empty_for_a_corrupt_tracker_file(tmp_path):
    path = tmp_path / "playlist_tracks.json"
    path.write_text("{not json at all")

    t = PlaylistTracker(path)

    assert t.load_failed is True
    assert t.data == {}


def test_ordered_video_ids_skips_empty_ids_recorded_by_older_runs(tmp_path):
    t = _tracker(tmp_path, {
        "MaZ|2026-10-31|The Dead": [None, None],
        "MaZ|2026-11-01|Other": ["v1", ""],
    })

    assert t.ordered_video_ids() == ["v1"]


def test_remove_drops_the_entry_for_a_concert(tmp_path):
    tracker = _tracker(tmp_path, {
        "Snuffel Hostel|2027-01-21|Hopeless Fantatics": ["a"],
        "Snuffel Hostel|2027-01-21|Hopeless Fanatics": ["b"],
    })
    tracker.remove("Snuffel Hostel", "2027-01-21", "Hopeless Fantatics")
    tracker.remove("Snuffel Hostel", "2027-01-21", "Not Tracked")
    assert tracker.data == {"Snuffel Hostel|2027-01-21|Hopeless Fanatics": ["b"]}
