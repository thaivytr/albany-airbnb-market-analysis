"""Build and validate the SQLite copy of the cleaned Albany snapshot."""

import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd


# Create parent tables first so SQLite can enforce each foreign key on insert.
SCHEMA = {
    "neighbourhoods": """CREATE TABLE neighbourhoods (
        neighbourhood TEXT PRIMARY KEY NOT NULL
    )""",
    "listings": """CREATE TABLE listings (
        id INTEGER PRIMARY KEY,
        host_id INTEGER,
        neighbourhood_cleansed TEXT NOT NULL REFERENCES neighbourhoods(neighbourhood),
        room_type TEXT NOT NULL,
        price REAL CHECK (price IS NULL OR price > 0),
        accommodates INTEGER,
        minimum_nights INTEGER,
        number_of_reviews INTEGER,
        review_scores_rating REAL CHECK (review_scores_rating BETWEEN 1 AND 5),
        availability_365 INTEGER CHECK (availability_365 BETWEEN 0 AND 365),
        is_extreme_price INTEGER NOT NULL CHECK (is_extreme_price IN (0, 1))
    )""",
    "reviews": """CREATE TABLE reviews (
        review_id INTEGER PRIMARY KEY,
        listing_id INTEGER NOT NULL REFERENCES listings(id),
        date TEXT NOT NULL
    )""",
}


def _source_tables(listings, reviews, neighbourhoods):
    """Align columns and primary-key order with the schema for exact comparisons."""
    columns = [
        "id", "host_id", "neighbourhood_cleansed", "room_type", "price",
        "accommodates", "minimum_nights", "number_of_reviews",
        "review_scores_rating", "availability_365", "is_extreme_price",
    ]
    homes = listings[columns].sort_values("id")
    homes["is_extreme_price"] = homes["is_extreme_price"].astype(int)

    # Repeated listing-date pairs each need their own key in this snapshot.
    feedback = reviews[["listing_id", "date"]].copy()
    feedback.insert(0, "review_id", range(1, len(feedback) + 1))
    feedback["date"] = pd.to_datetime(feedback["date"]).dt.strftime("%Y-%m-%d")

    return {
        "neighbourhoods": neighbourhoods[["neighbourhood"]].sort_values("neighbourhood"),
        "listings": homes,
        "reviews": feedback,
    }


def _matches_snapshot(conn, tables):
    schema = dict(conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'"))
    if schema != SCHEMA or conn.execute("PRAGMA integrity_check").fetchone() != ("ok",):
        return False
    if conn.execute("PRAGMA foreign_key_check").fetchone():
        return False

    # This snapshot is small enough to compare every value, including exact IDs.
    for name, frame in tables.items():
        expected = frame.astype(object).where(frame.notna(), None)
        stored = conn.execute(f"SELECT * FROM {name} ORDER BY 1").fetchall()
        if stored != list(expected.itertuples(index=False, name=None)):
            return False
    return True


def ensure_database(db_path, listings, reviews, neighbourhoods, *, force=False):
    """Return (table counts, rebuilt). Replace the local cache only after validation."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tables = _source_tables(listings, reviews, neighbourhoods)
    counts = {name: len(frame) for name, frame in tables.items()}

    if path.exists() and not force:
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
                if _matches_snapshot(conn, tables):
                    return counts, False
        except sqlite3.DatabaseError as error:
            # Rebuild corrupt files, but propagate access errors such as a locked file.
            if error.sqlite_errorcode not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
                raise

    # A sibling directory keeps replacement on the same drive, including on Windows.
    with TemporaryDirectory(dir=path.parent) as temp:
        candidate = Path(temp) / path.name
        with closing(sqlite3.connect(candidate)) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            for name, frame in tables.items():
                conn.execute(SCHEMA[name])
                frame.to_sql(name, conn, if_exists="append", index=False)
            if not _matches_snapshot(conn, tables):
                raise ValueError("The rebuilt SQLite database does not match the cleaned snapshot.")
        candidate.replace(path)
    return counts, True
