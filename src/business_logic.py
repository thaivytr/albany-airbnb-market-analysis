"""Compare nightly prices with the full-market median for each room type."""

import pandas as pd


def classify_price(price, typical_price, is_extreme, tolerance=0.20):
    """Both endpoints of the typical price interval are inclusive."""
    if pd.isna(price):
        return "Missing price"
    if is_extreme:
        return "Extreme price"
    if pd.isna(typical_price):
        return "Insufficient data"

    # Round off binary floating-point noise without rounding to whole cents.
    lower = round(typical_price * (1 - tolerance), 8)
    upper = round(typical_price * (1 + tolerance), 8)
    if price < lower:
        return "Below typical"
    if price > upper:
        return "Above typical"
    return "Around typical"


def add_price_segments(listings, tolerance=0.20, min_group_size=5):
    """Classify once, before filtering, so a listing keeps its market benchmark."""
    df = listings.copy()
    regular = df["price"].notna() & ~df["is_extreme_price"]
    stats = df.loc[regular].groupby("room_type")["price"].agg(["count", "median"])
    benchmarks = stats.loc[stats["count"] >= min_group_size, "median"]
    reference = df["room_type"].map(benchmarks)

    df["price_segment"] = [
        classify_price(price, typical, extreme, tolerance)
        for price, typical, extreme in zip(df["price"], reference, df["is_extreme_price"])
    ]
    return df
