"""Independent checks for the Albany snapshot and its business rules."""

import csv
import gzip
from io import BytesIO
from pathlib import Path
from statistics import correlation, mean, median
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from src import analysis as market
from src.business_logic import add_price_segments, classify_price
from src.data_cleaning import clean_all_data, clean_listings
from src.data_loader import BASE_URL, DATA_DIR, load_data


class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = load_data()
        cls.listings, cls.reviews, cls.wards = clean_all_data(*cls.raw)
        cls.regular = cls.listings.loc[
            cls.listings["price"].notna() & ~cls.listings["is_extreme_price"]
        ]

    def test_snapshot_and_exact_ids(self):
        self.assertEqual((len(self.listings), len(self.reviews), len(self.wards)), (500, 30251, 15))
        self.assertTrue(self.listings["last_scraped"].eq("2026-09-16").all())
        with gzip.open(DATA_DIR / "listings.csv.gz", "rt", encoding="utf-8", newline="") as file:
            ids = [int(row["id"]) for row in csv.DictReader(file)]
        with (DATA_DIR / "reviews.csv").open(encoding="utf-8", newline="") as file:
            review_ids = [int(row["listing_id"]) for row in csv.DictReader(file)]
        self.assertGreater(max(ids), 2**53 - 1)
        self.assertEqual(self.listings["id"].tolist(), ids)
        self.assertEqual(self.reviews["listing_id"].tolist(), review_ids)

    def test_regular_prices_and_p99(self):
        df = self.listings
        self.assertEqual(df["price"].isna().sum(), 33)
        self.assertAlmostEqual(df["price"].quantile(0.99), 4822.60)
        self.assertEqual(df.loc[df["is_extreme_price"], "price"].tolist(), [11680] * 5)
        self.assertEqual(len(self.regular), 462)
        self.assertEqual(median(self.regular["price"]), 143.25)
        self.assertEqual(round(mean(self.regular["price"]), 2), 169.35)
        by_type = self.regular.groupby("room_type")["price"].median()
        self.assertEqual(by_type["Entire home/apt"], 167)
        self.assertEqual(by_type["Private room"], 75)
        # When all prices equal P99, no price is strictly above P99.
        same_price = self.raw[0].assign(price="$10.00")
        self.assertFalse(clean_listings(same_price)["is_extreme_price"].any())

    def test_ratings_and_activity(self):
        ratings = self.listings["review_scores_rating"]
        self.assertEqual((ratings.isna().sum(), ratings.count()), (51, 449))
        self.assertTrue(ratings.isna().equals(self.listings["number_of_reviews"].eq(0)))
        self.assertEqual(round(mean(ratings.dropna()), 2), 4.74)
        self.assertEqual(median(ratings.dropna()), 4.87)
        self.assertEqual(self.reviews.duplicated(["listing_id", "date"]).sum(), 9)
        self.assertEqual(self.reviews.duplicated(["listing_id", "date"], keep=False).sum(), 18)
        self.assertEqual(self.reviews["date"].max(), pd.Timestamp("2026-09-14"))
        monthly = self.reviews["date"].dt.to_period("M").value_counts()
        self.assertEqual((str(monthly.idxmax()), monthly.max()), ("2026-08", 742))
        observed = market.monthly_reviews(self.reviews)
        expected = monthly.sort_index().reindex(observed.index.to_period("M"), fill_value=0)
        self.assertEqual(observed.tolist(), expected.tolist())
        self.assertEqual(observed.sum(), len(self.reviews))

    def test_availability_and_spearman(self):
        self.assertEqual(round(mean(self.listings["availability_365"]), 2), 251.64)
        for column, expected in [("availability_365", -0.057), ("accommodates", 0.723)]:
            rho = correlation(self.regular["price"], self.regular[column], method="ranked")
            self.assertEqual(round(rho, 3), expected)
            pairs, actual = market.price_relationship(self.listings, column)
            self.assertEqual(len(pairs), 462)
            self.assertAlmostEqual(actual, rho)
        matrix = market.price_correlations(self.listings)
        self.assertAlmostEqual(matrix.loc["availability_365", "number_of_reviews"],
                               correlation(self.regular.availability_365,
                                           self.regular.number_of_reviews, method="ranked"))

    def test_selected_reviews_and_fixed_benchmarks(self):
        classified = add_price_segments(self.listings)
        sixth, reviews = market.select_market(classified, self.reviews, ["SIXTH WARD"])
        self.assertEqual((len(sixth), len(reviews)), (116, 8787))
        self.assertEqual(set(reviews.listing_id), set(sixth[sixth.number_of_reviews > 0].id))
        selected, reviews = market.select_market(classified, self.reviews, ["SIXTH WARD"],
                                                 ["Private room"], (60, 100), 4.5)
        self.assertEqual(len(selected), 7)
        self.assertTrue(selected.price_segment.equals(classified.loc[selected.index, "price_segment"]))
        self.assertEqual(reviews.shape[0], selected.number_of_reviews.sum())
        empty, no_feedback = market.select_market(classified, self.reviews,
                                                   rooms=["Shared room"], min_rating=5.0)
        self.assertTrue(empty.empty and no_feedback.empty)
        self.assertTrue(market.monthly_reviews(no_feedback).empty)
        self.assertTrue(pd.isna(market.price_relationship(selected.head(1), "accommodates")[1]))

    def test_segments(self):
        counts = add_price_segments(self.listings)["price_segment"].value_counts()
        self.assertEqual(counts.to_dict(), {
            "Below typical": 140, "Around typical": 157, "Above typical": 164,
            "Missing price": 33, "Extreme price": 5, "Insufficient data": 1,
        })
        self.assertNotIn("price_segment", self.listings)
        self.assertEqual(classify_price(None, None, True), "Missing price")
        self.assertEqual(classify_price(500, None, True), "Extreme price")
        self.assertEqual(classify_price(65, None, False), "Insufficient data")
        for price in [60, 90]:
            self.assertEqual(classify_price(price, 75, False), "Around typical")

    def test_reference_requires_five_regular_prices(self):
        rooms = pd.DataFrame({
            "room_type": ["Private room"] * 7,
            "price": [59.99, 60, 75, 90, 90.01, 1000, None],
            "is_extreme_price": [False] * 5 + [True, False],
        })
        self.assertEqual(add_price_segments(rooms)["price_segment"].tolist(), [
            "Below typical", "Around typical", "Around typical", "Around typical",
            "Above typical", "Extreme price", "Missing price",
        ])
        small = add_price_segments(rooms.iloc[1:])
        self.assertTrue(small.iloc[:4]["price_segment"].eq("Insufficient data").all())


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_data()  # Ensure the originals are available for the simulated download.

    @patch("src.data_loader.urlopen")
    def test_download_once_then_reuse(self, request):
        request.side_effect = lambda url, timeout: BytesIO((DATA_DIR / Path(url).name).read_bytes())
        with TemporaryDirectory(dir=DATA_DIR.parent) as folder:
            cache = Path(folder) / "dataset"
            load_data(cache)
            self.assertEqual([call.args[0] for call in request.call_args_list], [
                BASE_URL + "data/listings.csv.gz",
                BASE_URL + "visualisations/reviews.csv",
                BASE_URL + "visualisations/neighbourhoods.csv",
            ])
            request.reset_mock()
            load_data(cache)
            request.assert_not_called()
            (cache / "reviews.csv").unlink()
            load_data(cache)
            request.assert_called_once()
            self.assertEqual(request.call_args.args[0], BASE_URL + "visualisations/reviews.csv")

    @patch("src.data_loader.urlopen")
    def test_failed_or_wrong_download_is_never_cached(self, request):
        with TemporaryDirectory(dir=DATA_DIR.parent) as folder:
            request.side_effect = [OSError("offline"), BytesIO(b"<html>"), BytesIO(gzip.compress(b"wrong"))]
            for _ in range(3):
                with self.assertRaisesRegex(RuntimeError, "listings.csv.gz") as error:
                    load_data(folder)
                self.assertIn(str(Path(folder) / "listings.csv.gz"), str(error.exception))
                self.assertFalse(list(Path(folder).iterdir()))

    @patch("src.data_loader.urlopen")
    def test_invalid_local_file_is_preserved(self, request):
        with TemporaryDirectory(dir=DATA_DIR.parent) as folder:
            path = Path(folder) / "listings.csv.gz"
            path.write_bytes(b"bad")
            with self.assertRaisesRegex(RuntimeError, "listings.csv.gz"):
                load_data(folder)
            self.assertEqual(path.read_bytes(), b"bad")
            request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
