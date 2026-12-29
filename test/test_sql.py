"""Exercise the database and compare SQL results with independent pandas calculations."""

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from src.data_cleaning import clean_all_data
from src.data_loader import load_data
from src.database import ensure_database
from src.sql_analysis import (
    get_affordable_rooms_by_neighbourhood,
    get_neighbourhood_performance,
)


class TestSQL(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = clean_all_data(*load_data())
        cls.listings, cls.reviews, cls.wards = cls.snapshot

    def setUp(self):
        # Use the same drive and file permissions as a local build.
        folder = self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1]))
        self.path = Path(folder) / "processed" / "test.db"

    def test_build_reuse_rebuild_and_exact_ids(self):
        counts = {"listings": 500, "reviews": 30251, "neighbourhoods": 15}
        self.assertEqual(ensure_database(self.path, *self.snapshot), (counts, True))
        self.assertEqual(ensure_database(self.path, *self.snapshot), (counts, False))
        self.assertEqual(ensure_database(self.path, *self.snapshot, force=True), (counts, True))
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            ids = conn.execute("SELECT id FROM listings ORDER BY id").fetchall()
            self.assertEqual([row[0] for row in ids], sorted(self.listings["id"]))
            records = conn.execute("SELECT listing_id, date FROM reviews ORDER BY review_id")
            dates = self.reviews["date"].dt.strftime("%Y-%m-%d")
            self.assertEqual(records.fetchall(), list(zip(self.reviews["listing_id"], dates)))

    def test_repair_stale_incomplete_and_corrupt_files(self):
        ensure_database(self.path, *self.snapshot)
        for statement in (
            "UPDATE listings SET price = 3.14 WHERE price IS NOT NULL",
            "UPDATE reviews SET date = '2000-01-01' WHERE review_id = 1",
            "DROP TABLE reviews",
        ):
            with closing(sqlite3.connect(self.path)) as conn:
                conn.execute(statement)
                conn.commit()
            self.assertTrue(ensure_database(self.path, *self.snapshot)[1])
        self.path.write_bytes(b"interrupted import")
        self.assertTrue(ensure_database(self.path, *self.snapshot)[1])
        self.assertFalse(ensure_database(self.path, *self.snapshot)[1])

    def test_failed_import_preserves_working_database(self):
        ensure_database(self.path, *self.snapshot)
        original = self.path.read_bytes()
        orphan = self.reviews.copy()
        orphan.loc[orphan.index[0], "listing_id"] = -1
        with self.assertRaises(sqlite3.IntegrityError):
            ensure_database(self.path, self.listings, orphan, self.wards, force=True)
        self.assertEqual(self.path.read_bytes(), original)

    def test_performance_and_ranking(self):
        ensure_database(self.path, *self.snapshot)
        homes = self.listings
        reviews = self.reviews["listing_id"].value_counts()
        for subset, minimum in (
            (homes, 1),
            (homes, 10),
            (homes[homes["room_type"] == "Private room"], 1),
            (homes[homes["review_scores_rating"].isna()], 1),
        ):
            ids = None if subset is homes else subset["id"].to_numpy()
            with closing(sqlite3.connect(self.path)) as conn:
                result = get_neighbourhood_performance(conn, ids, minimum)

            data = subset.copy()
            data["records"] = data["id"].map(reviews).fillna(0).astype(int)
            data["reviewed"] = data["records"] > 0
            data["regular"] = data["price"].mask(data["is_extreme_price"])
            expected = data.groupby("neighbourhood_cleansed").agg(
                total_listings=("id", "size"),
                reviewed_listings=("reviewed", "sum"),
                total_reviews=("records", "sum"),
                priced_listings=("regular", "count"),
                avg_price=("regular", "mean"),
                reviews_per_listing=("records", "mean"),
            )
            expected = expected[expected["total_listings"] >= minimum]
            expected["review_activity_rank"] = expected["reviews_per_listing"].rank(
                method="dense", ascending=False
            ).astype(int)
            expected.index.name = "neighbourhood"
            pd.testing.assert_frame_equal(result.set_index("neighbourhood").sort_index(), expected)

    def test_finder_and_sidebar_intersection(self):
        ensure_database(self.path, *self.snapshot)
        homes = self.listings
        sixth = homes[homes["neighbourhood_cleansed"] == "SIXTH WARD"]
        for subset, price, rating, days, limit, sizes in (
            (homes, 100, 4.5, 30, 2, (20, 12)),
            (homes, 91, 4.6, 358, 3, (13, 7)),
            (sixth, 100, 4.5, 30, 2, (2, 1)),
        ):
            with closing(sqlite3.connect(self.path)) as conn:
                result = get_affordable_rooms_by_neighbourhood(
                    conn, price, rating, days, limit, subset["id"]
                )
            self.assertEqual((len(result), result["neighbourhood"].nunique()), sizes)
            matches = subset[
                (subset["room_type"] == "Private room")
                & ~subset["is_extreme_price"]
                & (subset["price"] <= price)
                & (subset["review_scores_rating"] >= rating)
                & (subset["availability_365"] >= days)
            ].rename(columns={"neighbourhood_cleansed": "neighbourhood", "review_scores_rating": "rating"})
            matches = matches.sort_values(
                ["neighbourhood", "price", "rating", "id"], ascending=[True, True, False, True]
            )
            groups = matches.groupby("neighbourhood")
            matches["eligible_rooms"] = groups["id"].transform("size")
            matches["price_rank"] = groups.cumcount() + 1
            expected = matches.loc[matches["price_rank"] <= limit, result.columns]
            pd.testing.assert_frame_equal(result, expected.reset_index(drop=True), check_exact=True)

    def test_no_matches(self):
        ensure_database(self.path, *self.snapshot)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertTrue(get_neighbourhood_performance(conn, []).empty)
            self.assertTrue(get_affordable_rooms_by_neighbourhood(conn, listing_ids=[]).empty)

    def test_rank_ties_precision_and_room_tiebreaks(self):
        # 1/20 and 1/21 both display as 0.05. Only the two groups of 20 should tie.
        homes = self.listings.sort_values("id").head(62).reset_index(drop=True)
        homes["neighbourhood_cleansed"] = ["A"] * 20 + ["B"] * 21 + ["C"] * 20 + ["D"]
        homes["room_type"], homes["price"], homes["availability_365"] = "Private room", 80, 90
        homes["is_extreme_price"], homes["review_scores_rating"] = False, 4.6
        homes.loc[[1, 2], "review_scores_rating"] = 4.9
        records = pd.DataFrame({"listing_id": homes.loc[[0, 20, 41, 61], "id"], "date": "2026-01-01"})
        wards = pd.DataFrame({"neighbourhood": list("ABCD")})
        ensure_database(self.path, homes, records, wards)
        with closing(sqlite3.connect(self.path)) as conn:
            all_groups = get_neighbourhood_performance(conn)
            large = get_neighbourhood_performance(conn, min_listings=10)
            rooms = get_affordable_rooms_by_neighbourhood(conn, top_n=3)
        self.assertEqual(all_groups["neighbourhood"].tolist(), list("DACB"))
        self.assertEqual(all_groups["review_activity_rank"].tolist(), [1, 2, 2, 3])
        self.assertEqual(large["review_activity_rank"].tolist(), [1, 1, 2])
        self.assertEqual(rooms["id"].head(3).tolist(), homes.loc[[1, 2, 0], "id"].tolist())


if __name__ == "__main__":
    unittest.main()
