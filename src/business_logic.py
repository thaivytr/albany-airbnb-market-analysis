import pandas as pd


def classify_price(price, typical_price, is_extreme, tolerance=0.20):
    #Classify the price of a single listing

    if pd.isna(price):  #check if the price is missing
        return "Missing price"

    elif is_extreme:  #check the existing extreme-price flag
        return "Extreme price"

    elif pd.isna(typical_price):  #check if a reference median exists
        return "Insufficient data"

    elif price < typical_price * (1 - tolerance):  #below 80% of median
        return "Below typical"

    elif price > typical_price * (1 + tolerance):  #above 120% of median
        return "Above typical"

    else:
        return "Around typical"


def add_price_segments(listings, tolerance=0.20, min_group_size=5):
    #Create a copy to protect the original DataFrame
    df = listings.copy()

    #Select valid prices without flagged extreme values
    reference_data = df.loc[
        df["price"].notna() & ~df["is_extreme_price"]
    ]

    #Calculate median prices and counts by room type
    room_stats = (
        reference_data.groupby("room_type")["price"]
        .agg(["count", "median"])
    )

    #Keep reference medians for room types with enough data
    typical_prices = room_stats.loc[
        room_stats["count"] >= min_group_size, "median"
    ].to_dict()  #map each room type to median

    #Store the classification for each listing
    segments = []

    for _, row in df.iterrows():  #process one listing at a time
        typical_price = typical_prices.get(
            row["room_type"], None  #use None if the room type is unavailable
        )

        segment = classify_price(
            row["price"],
            typical_price,
            row["is_extreme_price"],
            tolerance
        )

        segments.append(segment)  #add the result to the list

    #Add a new business category column
    df["price_segment"] = segments

    return df
