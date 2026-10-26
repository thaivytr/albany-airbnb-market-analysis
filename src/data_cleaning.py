import pandas as pd




def clean_listings(listings):
    #Create an independent copy
    df = listings.copy()

    #Convert text prices to numeric values
    if not pd.api.types.is_numeric_dtype(df["price"]):
        price_text = (
            df["price"]
            .astype("string")
            .str.replace("$", "", regex=False)
            .str.replace(",", "", regex=False)
        )

        df["price"] = pd.to_numeric(
            price_text,
            errors="coerce"
        )

    #Flag prices above the 99th percentile
    price_threshold = df["price"].quantile(0.99)

    df["is_extreme_price"] = (
        (df["price"] > price_threshold)
        .fillna(False)
        .astype(bool)
    )

    #Remove completely empty columns
    empty_columns = df.columns[df.isna().all()]
    df = df.drop(columns=empty_columns)

    #Convert relevant date columns
    date_columns = [
        "last_scraped",
        "first_review",
        "last_review"
    ]

    for col in date_columns:
        df[col] = pd.to_datetime(
            df[col],
            format="%Y-%m-%d",
            errors="coerce"
        )

    return df


def clean_reviews(reviews):
    #Create an independent copy
    df = reviews.copy()

    #Convert review dates to datetime
    df["date"] = pd.to_datetime(
        df["date"],
        format="%Y-%m-%d",
        errors="coerce"
    )

    # Keep repeated listing-date records
    return df


def clean_neighbourhoods(neighbourhoods):
    # Create an independent copy
    df = neighbourhoods.copy()

    # Remove the completely empty column
    df = df.drop(columns=["neighbourhood_group"])

    # Remove rows without a neighbourhood name
    df = df.dropna(
        subset=["neighbourhood"]
    ).copy()

    return df


def clean_all_data(listings, reviews, neighbourhoods):
    # Apply the cleaning functions to all datasets
    cleaned_listings = clean_listings(listings)
    cleaned_reviews = clean_reviews(reviews)
    cleaned_neighbourhoods = clean_neighbourhoods(neighbourhoods)

    # Return all cleaned DataFrames
    return cleaned_listings, cleaned_reviews, cleaned_neighbourhoods