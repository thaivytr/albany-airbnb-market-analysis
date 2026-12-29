"""Shared market measures for the dashboard and the command-line report."""

import numpy as np
import pandas as pd

from .business_logic import add_price_segments
from .data_cleaning import clean_all_data
from .data_loader import load_data, DATA_DIR

RELEASE_DATE = pd.Timestamp("2026-09-14")
CORRELATION_FIELDS = ["price", "accommodates", "availability_365", "minimum_nights",
                      "number_of_reviews", "review_scores_rating"]
SEGMENTS = ["Below typical", "Around typical", "Above typical",
            "Insufficient data", "Missing price", "Extreme price"]


def prepare_market(data_dir=DATA_DIR):
    listings, reviews, wards = clean_all_data(*load_data(data_dir))
    return add_price_segments(listings), reviews, wards


def regular(listings):
    """Use only observed prices below or equal to the original P99 cutoff."""
    return listings.loc[listings.price.notna() & ~listings.is_extreme_price]


def select_market(listings, reviews, wards=(), rooms=(), price_range=None, min_rating=None):
    """Filter once at listing level, then propagate exact matching keys to reviews."""
    selected = listings
    if wards:
        selected = selected[selected.neighbourhood_cleansed.isin(wards)]
    if rooms:
        selected = selected[selected.room_type.isin(rooms)]
    if price_range is not None:
        selected = regular(selected)
        selected = selected[selected.price.between(*price_range)]
    if min_rating is not None:
        selected = selected[selected.review_scores_rating >= min_rating]
    return selected, reviews[reviews.listing_id.isin(selected.id)]


def segment_counts(listings):
    return listings.price_segment.value_counts().reindex(SEGMENTS, fill_value=0)


def price_sensitivity(listings):
    """Compare the same selection before and after the extreme-price exclusion."""
    samples = {
        "All observed prices": listings.price.dropna(),
        "Regular prices": regular(listings).price,
    }
    return pd.DataFrame([
        {"Sample": label, "Listings": len(prices), "Mean": prices.mean(),
         "Median": prices.median()} for label, prices in samples.items()
    ])


def by_room(listings):
    """Each column uses its own eligible sample, including non-price observations."""
    room = listings.groupby("room_type")
    summary = room.agg(
        listings=("id", "size"),
        available_days=("availability_365", "mean"),
        rated=("review_scores_rating", "count"),
        mean_rating=("review_scores_rating", "mean"),
        median_rating=("review_scores_rating", "median"),
    )
    prices = regular(listings).groupby("room_type").price.agg(
        priced="count", median_price="median", mean_price="mean"
    )
    result = summary.join(prices)
    result["priced"] = result.priced.fillna(0).astype(int)
    return result.reset_index()


def by_ward(listings):
    return (regular(listings).groupby("neighbourhood_cleansed")
            .price.agg(listings="count", median="median")
            .sort_values("median", ascending=False))


def price_relationship(listings, feature):
    """Spearman's rho is Pearson correlation of average ranks, including ties."""
    pairs = regular(listings)[[feature, "price", "room_type"]].dropna(subset=[feature])
    ranks = pairs[[feature, "price"]].rank(method="average")
    if len(ranks) < 2 or ranks.nunique().min() < 2:
        return pairs, np.nan
    return pairs, float(np.corrcoef(ranks.to_numpy().T)[0, 1])


def monthly_reviews(reviews):
    """Keep intervening zero months. September 2026 is only partially observed."""
    if reviews.empty:
        return pd.Series(dtype=int, index=pd.DatetimeIndex([]), name="reviews")
    return reviews.resample("MS", on="date").size().rename("reviews")


def price_correlations(listings):
    # DataFrame.corr uses pairwise complete observations for each coefficient.
    return regular(listings)[CORRELATION_FIELDS].corr(method="spearman")
