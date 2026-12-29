"""Prepare the complete snapshot before applying any dashboard filters."""

import pandas as pd


def clean_listings(listings):
    """Keep missing values and flag prices strictly above the market-wide P99."""
    df = listings.dropna(axis="columns", how="all").copy()
    prices = (
        df["price"].astype("string")
        .str.replace("$", "", regex=False)
        .str.replace(",", "", regex=False)
    )
    df["price"] = pd.to_numeric(prices).astype("float64")
    threshold = df["price"].quantile(0.99, interpolation="linear")
    df["is_extreme_price"] = df["price"] > threshold

    for column in ["last_scraped", "first_review", "last_review"]:
        df[column] = pd.to_datetime(df[column], format="%Y-%m-%d")
    return df


def clean_reviews(reviews):
    """Retain repeated listing-date pairs because they can be different reviews."""
    df = reviews.copy()
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
    return df


def clean_neighbourhoods(neighbourhoods):
    """The release contains an empty group column and a row without a name."""
    return neighbourhoods[["neighbourhood"]].dropna().copy()


def clean_all_data(listings, reviews, neighbourhoods):
    """Check that the cleaned lookup keys cover all listings and reviews."""
    listings = clean_listings(listings)
    reviews = clean_reviews(reviews)
    neighbourhoods = clean_neighbourhoods(neighbourhoods)

    if not listings["id"].is_unique or not neighbourhoods["neighbourhood"].is_unique:
        raise ValueError("Listing IDs and neighbourhood names must be unique.")
    if not listings["neighbourhood_cleansed"].isin(neighbourhoods["neighbourhood"]).all():
        raise ValueError("Some listings refer to unknown neighbourhoods.")
    if not reviews["listing_id"].isin(listings["id"]).all():
        raise ValueError("Some reviews refer to unknown listings.")
    return listings, reviews, neighbourhoods
