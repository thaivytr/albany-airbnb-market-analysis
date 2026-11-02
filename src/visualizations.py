import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
def plot_price_distribution(listings, exclude_extremes=True):
    #Select listings with valid prices
    data = listings.loc[listings["price"].notna()].copy()

    if exclude_extremes:
        data = data.loc[~data["is_extreme_price"]]  #exclude flagged prices

    if data.empty:
        raise ValueError("No valid prices available.")

    prices = data["price"].astype(float)

    #Create the histogram
    fig, ax = plt.subplots(figsize=(10, 5))  #create a figure and axes

    sns.histplot(prices, bins=30, ax=ax)

    ax.axvline(
        prices.mean(), linestyle="--",
        label=f"Mean: ${prices.mean():.2f}"
    )

    ax.axvline(
        prices.median(), linestyle=":",
        label=f"Median: ${prices.median():.2f}"
    )

    ax.set_title("Airbnb Rental Price Distribution")
    ax.set_xlabel("Rental Price ($)")
    ax.set_ylabel("Number of Listings")
    ax.legend()


    fig.tight_layout()
    return fig  #return the figure for reuse


def plot_neighbourhood_prices(listings):
    #Select valid prices without extreme values
    data = listings.loc[
        listings["price"].notna() & ~listings["is_extreme_price"]
    ].copy()

    if data.empty:
        raise ValueError("No valid prices available.")

    #Calculate median price for each neighbourhood
    summary = (
        data.groupby("neighbourhood_cleansed")["price"]
        .median()
        .astype(float)
        .sort_values(ascending=False)  #rank by typical price
        .reset_index(name="median_price")
    )

    #Create the bar chart
    fig, ax = plt.subplots(figsize=(11, 7))

    sns.barplot(
        data=summary,
        x="median_price",
        y="neighbourhood_cleansed",
        ax=ax
    )

    for container in ax.containers:
        ax.bar_label(container, fmt="$%.2f", padding=3)  #+ labels

    ax.set_xlim(0, summary["median_price"].max() * 1.2)
    ax.set_title("Median Rental Price by Neighbourhood")
    ax.set_xlabel("Median Rental Price ($)")
    ax.set_ylabel("Neighbourhood")

    fig.tight_layout()
    return fig


def plot_review_trend(reviews):
    # Group review records by month
    monthly_reviews = (
        reviews.set_index("date")
        .resample("MS")  #group by calendar month
        .size() #count reviews per month
        .reset_index(name="review_count")
    )

    if monthly_reviews.empty:
        raise ValueError("No reviews available.")

    # Create the line chart
    fig, ax = plt.subplots(figsize=(12, 6))

    sns.lineplot(
        data=monthly_reviews,
        x="date",
        y="review_count",
        ax=ax
    )

    ax.set_title("Monthly Airbnb Review Activity")
    ax.set_xlabel("Review Date")
    ax.set_ylabel("Number of Reviews")
    ax.grid(axis="y", alpha=0.3)

    fig.autofmt_xdate()  #improve date label readability
    fig.tight_layout()
    return fig


def plot_correlation_heatmap(listings):
    #Select numerical variables
    columns = [
        "price",
        "accommodates",
        "availability_365",
        "minimum_nights",
        "number_of_reviews",
        "review_scores_rating"
    ]

    #Exclude flagged extreme prices
    data = listings.loc[
        ~listings["is_extreme_price"], columns
    ].astype(float)

    #Calculate Spearman correlation matrix
    correlation = data.corr(method="spearman")#rank-based correlation

    #Create the heatmap
    fig, ax = plt.subplots(figsize=(10, 7))

    sns.heatmap(
        correlation,
        annot=True,#display correlation coefficients
        fmt=".2f",
        cmap="coolwarm",
        vmin=-1,
        vmax=1,
        center=0,
        square=True,
        ax=ax
    )

    ax.set_title("Spearman Correlation Heatmap - Albany Airbnb")
    ax.tick_params(axis="x", labelrotation=45)

    fig.tight_layout()
    return fig