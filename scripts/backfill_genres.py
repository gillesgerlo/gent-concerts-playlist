"""Recompute the Genre column of every city's concerts.csv from Deezer.

One-off (re-runnable) backfill for the switch from Last.fm to Deezer on
2026-12-23, so every row's genre comes from the same source and vocabulary.
Past rows are included; the daily run then only fills upcoming rows that
are still missing a genre.

    python scripts/backfill_genres.py [city ...]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cities import CITIES
from csv_store import CsvStore
from deezer_client import genre_for_artist


def main(argv: list[str]) -> None:
    keys = argv or list(CITIES)
    for key in keys:
        city = CITIES[key]
        looked_up, changed, errors = CsvStore(city.csv_path).fill_genres(
            genre_for_artist, lambda row: True
        )
        print(f"{city.display_name}: {looked_up} rows looked up, {changed} genres changed")
        for error in errors:
            print(f"  error: {error}")


if __name__ == "__main__":
    main(sys.argv[1:])
