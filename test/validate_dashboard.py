"""Run all data, SQL and dashboard checks with python -m test.validate_dashboard."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.data_cleaning import clean_all_data
from src.data_loader import load_data

ROOT = Path(__file__).resolve().parents[1]
WARD = "neighbourhood_cleansed"


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.listings, cls.reviews, _ = clean_all_data(*load_data())

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=ROOT))
        self.db = Path(folder) / "dashboard.db"
        self.enterContext(patch.dict(os.environ, ALBANY_DB_PATH=str(self.db)))
        self.app = AppTest.from_file(str(ROOT / "App.py"), default_timeout=120)
        self.refresh()

    def refresh(self):
        self.app.run()
        self.assertFalse(self.app.exception, self.app.exception)
        self.assertFalse(self.app.error, self.app.error)

    def visit(self, page):
        self.app.radio(key="page").set_value(page)
        self.refresh()
        self.assertEqual(self.app.radio(key="page").value, page)

    def metric(self, label):
        return {item.label: item.value for item in self.app.metric}[label]

    def table(self, container, *columns):
        # Match by contents so layout changes do not break a valid dashboard.
        tables = [t.value for t in container.dataframe]
        matches = [df for df in tables if set(columns).issubset(df.columns)]
        self.assertEqual(len(matches), 1, f"Expected one table containing {columns}")
        return matches[0]

    def check_overview(self, rows):
        regular = rows.loc[~rows.is_extreme_price, "price"].dropna()
        self.assertEqual(self.metric("Total Listings"), str(len(rows)))
        self.assertEqual(self.metric("Median Rental Price"), f"${regular.median():,.2f}")
        rating = rows.review_scores_rating.mean()
        available = rows.availability_365.mean()
        self.assertEqual(self.metric("Average Guest Rating"), f"{rating:.2f}/5")
        self.assertEqual(self.metric("Mean available days"), f"{available:.2f}")
        preview = self.table(self.app, "id", WARD, "room_type", "price")
        self.assertEqual(preview.id.tolist(), rows.id.head(10).astype(str).tolist())

    def test_overview_and_optional_filters(self):
        self.check_overview(self.listings)
        self.app.checkbox(key="use_price").check()
        self.refresh()
        self.assertEqual(self.metric("Total Listings"), "462")

        self.app.checkbox(key="use_price").uncheck()
        self.app.checkbox(key="use_rating").check()
        self.refresh()
        self.app.slider(key="min_rating").set_value(1.0)
        self.refresh()
        self.assertEqual(self.metric("Total Listings"), "449")

    def test_intersection_large_ids_and_reset(self):
        self.app.multiselect(key="wards").select("SIXTH WARD")
        self.refresh()
        sixth = self.listings[self.listings[WARD] == "SIXTH WARD"]
        self.assertEqual(self.metric("Total Listings"), "116")
        self.check_overview(sixth)

        self.app.multiselect(key="rooms").select("Private room")
        self.app.checkbox(key="use_price").check()
        self.app.checkbox(key="use_rating").check()
        self.refresh()
        self.app.slider(key="price_range").set_value((60, 100))
        self.app.slider(key="min_rating").set_value(4.5)
        self.refresh()
        subset = sixth[
            (sixth.room_type == "Private room")
            & sixth.price.between(60, 100)
            & (sixth.review_scores_rating >= 4.5)
        ]
        self.assertEqual(len(subset), 7)
        self.assertTrue((subset.id > 2**53 - 1).any())
        self.check_overview(subset)

        self.app.button(key="reset_filters").click()
        self.refresh()
        self.check_overview(self.listings)
        for key in ("wards", "rooms"):
            self.assertEqual(self.app.multiselect(key=key).value, [])
        for key in ("use_price", "use_rating"):
            self.assertFalse(self.app.checkbox(key=key).value)
        self.assertEqual(len(self.app.slider), 0)

        # A new selection after reset must not inherit the previous filters.
        self.app.multiselect(key="rooms").select("Entire home/apt")
        self.refresh()
        self.check_overview(self.listings[self.listings.room_type == "Entire home/apt"])

    def test_navigation_single_listing_and_no_matches(self):
        pages = ("Pricing Analysis", "Availability & Reviews", "Market Overview")
        for page in pages:
            self.visit(page)
        self.app.multiselect(key="rooms").select("Shared room")
        self.refresh()
        self.assertEqual(self.metric("Total Listings"), "1")
        self.check_overview(self.listings[self.listings.room_type == "Shared room"])
        for page in pages:
            self.visit(page)

        self.app.checkbox(key="use_rating").check()
        self.refresh()
        self.app.slider(key="min_rating").set_value(5.0)
        self.refresh()
        self.assertEqual(self.metric("Total Listings"), "0")
        for page in (*pages, "SQL Business Insights"):
            self.visit(page)
            for table in self.app.dataframe:
                self.assertTrue(table.value.empty, f"Unexpected results on {page}")

    def check_finder(self, rows, price, rating, days, limit, expected_counts):
        tabs = {tab.label: tab for tab in self.app.tabs}
        found = self.table(tabs["Affordable Private Room Finder"], "id", "price_rank")
        self.assertEqual((len(found), found.neighbourhood.nunique()), expected_counts)
        eligible = rows[
            (rows.room_type == "Private room")
            & ~rows.is_extreme_price
            & (rows.price <= price)
            & (rows.review_scores_rating >= rating)
            & (rows.availability_365 >= days)
        ].sort_values(
            [WARD, "price", "review_scores_rating", "id"],
            ascending=[True, True, False, True],
        )
        expected = eligible.groupby(WARD).head(limit)
        self.assertEqual(found.id.tolist(), expected.id.astype(str).tolist())
        expected_ranks = expected.groupby(WARD).cumcount() + 1
        self.assertEqual(found.price_rank.tolist(), expected_ranks.tolist())
        self.assertTrue((found.price <= price).all())
        self.assertTrue((found.rating >= rating).all())
        self.assertTrue((found.availability_365 >= days).all())

    def test_finder_and_filtered_rankings(self):
        self.visit("SQL Business Insights")
        self.assertTrue(self.db.is_file())
        self.check_finder(self.listings, 100, 4.5, 30, 2, (20, 12))

        self.app.number_input(key="sql_price").set_value(91)
        self.app.slider(key="sql_rating").set_value(4.6)
        self.app.slider(key="sql_days").set_value(358)
        self.app.selectbox(key="sql_top_n").set_value(3)
        self.refresh()
        self.check_finder(self.listings, 91, 4.6, 358, 3, (13, 7))

        # Keep the four-listing ward and recompute ranks within the selection.
        wards = ["SIXTH WARD", "TWELFTH WARD"]
        self.app.multiselect(key="wards").set_value(wards)
        self.refresh()
        rows = self.listings[self.listings[WARD].isin(wards)]
        self.check_finder(rows, 91, 4.6, 358, 3, (1, 1))
        tabs = {tab.label: tab for tab in self.app.tabs}
        performance = tabs["Neighbourhood Performance"]
        stats = self.table(performance, "reviewed_listings", "avg_price")
        ranks = self.table(tabs["Review Activity Ranking"], "review_activity_rank")
        self.assertCountEqual(stats.neighbourhood, wards)
        self.assertCountEqual(ranks.neighbourhood, wards)
        stats = stats.set_index("neighbourhood").loc[wards]
        ranks = ranks.set_index("neighbourhood").loc[wards]
        self.assertEqual(stats.total_listings.tolist(), [116, 4])
        self.assertEqual(ranks.total_reviews.tolist(), [8787, 25])
        self.assertEqual(ranks.reviews_per_listing.tolist(), [75.75, 6.25])
        self.assertEqual(ranks.review_activity_rank.tolist(), [1, 2])


def load_tests(loader, tests, pattern):
    """Include the independent data and database tests in the same command."""
    tests.addTests(loader.discover(str(ROOT / "test"), top_level_dir=str(ROOT)))
    return tests


if __name__ == "__main__":
    unittest.main(verbosity=2)
