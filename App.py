import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import sqlite3
import math
from pathlib import Path

from src.data_loader import load_data
from src.data_cleaning import clean_all_data
from src.database import ensure_database
from src.visualizations import (
    plot_price_distribution,
    plot_neighbourhood_prices,
    plot_review_trend
)


# 1. Configure the dashboard
st.set_page_config(
    page_title="Albany Airbnb Market Analysis",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="expanded"
)


# 2. Load cleaned datasets
@st.cache_data(show_spinner="Loading Airbnb datasets...")
def get_cleaned_data():
    raw_listings, raw_reviews, raw_neighbourhoods = load_data()

    return clean_all_data(
        raw_listings,
        raw_reviews,
        raw_neighbourhoods
    )


# 3. SQL query: Neighbourhood performance
def get_filtered_neighbourhood_performance(conn, listing_ids):

    if not listing_ids:
        return pd.DataFrame()

    # Create SQL placeholders for the selected listing IDs
    placeholders = ",".join(["?"] * len(listing_ids))

    query = f"""
    WITH review_counts AS (
        -- Count reviews before joining to avoid duplicated listings
        SELECT
            listing_id,
            COUNT(*) AS review_count
        FROM reviews
        GROUP BY listing_id
    ),

    neighbourhood_metrics AS (
        SELECT
            n.neighbourhood,
            COUNT(l.id) AS total_listings,

            SUM(
                CASE
                    WHEN COALESCE(rc.review_count, 0) > 0 THEN 1
                    ELSE 0
                END
            ) AS reviewed_listings,

            COALESCE(SUM(rc.review_count), 0) AS total_reviews,

            COUNT(
                CASE
                    WHEN l.price IS NOT NULL
                         AND l.is_extreme_price = 0
                    THEN 1
                END
            ) AS priced_listings,

            ROUND(
                AVG(
                    CASE
                        WHEN l.price IS NOT NULL
                             AND l.is_extreme_price = 0
                        THEN l.price
                    END
                ), 2
            ) AS avg_price

        FROM neighbourhoods n

        INNER JOIN listings l
            ON n.neighbourhood = l.neighbourhood_cleansed

        LEFT JOIN review_counts rc
            ON l.id = rc.listing_id

        WHERE l.id IN ({placeholders})

        GROUP BY n.neighbourhood
    )

    SELECT
        neighbourhood,
        total_listings,
        reviewed_listings,
        total_reviews,
        priced_listings,
        avg_price,

        ROUND(
            1.0 * total_reviews / NULLIF(total_listings, 0), 2
        ) AS reviews_per_listing,

        DENSE_RANK() OVER (
            ORDER BY
                1.0 * total_reviews / NULLIF(total_listings, 0) DESC
        ) AS review_activity_rank

    FROM neighbourhood_metrics
    ORDER BY total_reviews DESC, neighbourhood;
    """

    return pd.read_sql_query(
        query,
        conn,
        params=listing_ids  # Bind listing IDs safely
    )


# 4. SQL query: Affordable private room ranking
def get_filtered_affordable_rooms(
    conn,
    listing_ids,
    max_price=100,
    min_rating=4.5,
    min_days=30,
    top_n=2
):

    if not listing_ids:
        return pd.DataFrame()

    placeholders = ",".join(["?"] * len(listing_ids))

    query = f"""
    WITH eligible_rooms AS (
        SELECT
            id,
            neighbourhood_cleansed,
            price,
            review_scores_rating,
            availability_365
        FROM listings
        WHERE id IN ({placeholders})
            AND room_type = 'Private room'
            AND price IS NOT NULL
            AND price <= ?
            AND review_scores_rating >= ?
            AND availability_365 >= ?
            AND is_extreme_price = 0
    ),

    ranked_rooms AS (
        SELECT
            id,
            neighbourhood_cleansed AS neighbourhood,
            ROUND(price, 2) AS price,
            ROUND(review_scores_rating, 2) AS rating,
            availability_365,

            COUNT(*) OVER (
                PARTITION BY neighbourhood_cleansed
            ) AS eligible_rooms,

            -- Rank rooms separately within each neighbourhood
            ROW_NUMBER() OVER (
                PARTITION BY neighbourhood_cleansed
                ORDER BY price ASC, review_scores_rating DESC, id ASC
            ) AS price_rank

        FROM eligible_rooms
    )

    SELECT *
    FROM ranked_rooms
    WHERE price_rank <= ?
    ORDER BY neighbourhood, price_rank;
    """

    # Combine listing IDs and search parameters
    params = listing_ids + [
        max_price,
        min_rating,
        min_days,
        top_n
    ]

    return pd.read_sql_query(query, conn, params=params)


# 5. Initialize cleaned datasets and SQLite
df_listings, df_reviews, df_neighbourhoods = get_cleaned_data()

project_root = Path(__file__).resolve().parent
db_path = project_root / "dataset" / "processed" / "albany_airbnb.db"

ensure_database(
    db_path,
    df_listings,
    df_reviews,
    df_neighbourhoods
)


# 6. Sidebar navigation and filters
with st.sidebar:
    st.header("Dashboard Navigation")

    page = st.radio(
        "Select a section",
        [
            "Market Overview",
            "Pricing Analysis",
            "Availability & Reviews",
            "SQL Business Insights"
        ],
        label_visibility="collapsed"
    )

    st.divider()
    st.subheader("Filters")

    neighbourhood_options = sorted(
        df_listings["neighbourhood_cleansed"].dropna().unique()
    )

    room_type_options = sorted(
        df_listings["room_type"].dropna().unique()
    )

    selected_neighbourhoods = st.multiselect(
        "Neighbourhood",
        options=neighbourhood_options,
        placeholder="All neighbourhoods"
    )

    selected_room_types = st.multiselect(
        "Room Type",
        options=room_type_options,
        placeholder="All room types"
    )

    st.caption("Leave a selection empty to include all.")

    # Define price limits using regular listing prices
    regular_prices = df_listings.loc[
        df_listings["price"].notna()
        & ~df_listings["is_extreme_price"],
        "price"
    ].astype(float)

    min_price = math.floor(regular_prices.min() / 10) * 10
    max_price = math.ceil(regular_prices.max() / 10) * 10

    apply_price_filter = st.checkbox(
        "Filter by Price",
        value=False
    )

    price_range = None

    if apply_price_filter:
        price_range = st.slider(
            "Price Range ($)",
            min_value=min_price,
            max_value=max_price,
            value=(min_price, max_price),
            step=10
        )

        st.caption("Missing and extreme prices are excluded.")

    apply_rating_filter = st.checkbox(
        "Filter by Rating",
        value=False
    )

    min_rating = None

    if apply_rating_filter:
        min_rating = st.slider(
            "Minimum Rating",
            min_value=1.0,
            max_value=5.0,
            value=4.5,
            step=0.1
        )

        st.caption("Listings without ratings are excluded.")

    st.divider()
    st.caption("Albany, New York")
    st.caption("Inside Airbnb — September 2026")


# 7. Apply sidebar filters
filtered_listings = df_listings.copy()

if selected_neighbourhoods:
    filtered_listings = filtered_listings[
        filtered_listings["neighbourhood_cleansed"].isin(
            selected_neighbourhoods
        )
    ]

if selected_room_types:
    filtered_listings = filtered_listings[
        filtered_listings["room_type"].isin(
            selected_room_types
        )
    ]

if apply_price_filter:
    filtered_listings = filtered_listings[
        filtered_listings["price"].between(*price_range)
        & ~filtered_listings["is_extreme_price"]
    ]

if apply_rating_filter:
    filtered_listings = filtered_listings[
        filtered_listings["review_scores_rating"] >= min_rating
    ]

filtered_listings = filtered_listings.copy()


# 8. Filter related datasets
filtered_reviews = df_reviews[
    df_reviews["listing_id"].isin(filtered_listings["id"])
].copy()

assert len(filtered_listings) <= len(df_listings)
assert len(filtered_reviews) <= len(df_reviews)

assert filtered_reviews["listing_id"].isin(
    filtered_listings["id"]
).all()


# 9. Calculate dynamic KPIs
total_listings = len(filtered_listings)

valid_priced_listings = filtered_listings.loc[
    filtered_listings["price"].notna()
    & ~filtered_listings["is_extreme_price"]
].copy()

median_price = valid_priced_listings["price"].median()
average_rating = filtered_listings["review_scores_rating"].mean()
average_availability = filtered_listings["availability_365"].mean()

priced_count = len(valid_priced_listings)
rated_count = filtered_listings["review_scores_rating"].notna().sum()

median_price_display = (
    f"${median_price:,.2f}" if pd.notna(median_price) else "N/A"
)

average_rating_display = (
    f"{average_rating:.2f}/5" if pd.notna(average_rating) else "N/A"
)

average_availability_display = (
    f"{average_availability:.2f} days"
    if pd.notna(average_availability) else "N/A"
)


# 10. Dashboard header
st.title("Albany Airbnb Market Analysis")

st.caption(
    "Exploring rental prices, availability, neighbourhoods, "
    "and guest reviews in Albany, New York."
)

st.divider()

st.caption(
    f"Current selection: {len(filtered_listings)} listings | "
    f"{len(filtered_reviews):,} review records | "
    f"{filtered_listings['neighbourhood_cleansed'].nunique()} neighbourhoods"
)


# 11. MARKET OVERVIEW
if page == "Market Overview":

    st.header("Market Overview")

    st.write(
        "Explore key characteristics of the Albany Airbnb market. "
        "The indicators update automatically based on selected filters."
    )

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("Total Listings", f"{total_listings:,}")

    with col2:
        st.metric("Median Rental Price", median_price_display)

    with col3:
        st.metric("Average Guest Rating", average_rating_display)

    with col4:
        st.metric("Average Availability", average_availability_display)

    st.caption(
        f"Price KPI: {priced_count} non-extreme priced listings | "
        f"Rating KPI: {rated_count} rated listings | "
        "Availability: average available days per year."
    )


    # Display filtered listings
    st.subheader("Filtered Dataset Preview")

    st.write(
        f"Showing first {min(10, len(filtered_listings))} of "
        f"{len(filtered_listings)} matching listings "
        f"({len(df_listings)} total listings)."
    )


    preview_columns = [
        "id",
        "neighbourhood_cleansed",
        "room_type",
        "price",
        "review_scores_rating",
        "availability_365"
    ]

    if filtered_listings.empty:
        st.warning("No listings match the selected filters.")

    else:
        # Prepare listing data for display
        preview_data = filtered_listings[preview_columns].head(10).copy()

        # Convert large listing IDs to strings to preserve precision
        preview_data["id"] = preview_data["id"].astype(str)

        # Display the filtered listings directly
        st.dataframe(
            preview_data,
            hide_index=True,
            width="stretch"
        )



# 12. PRICING ANALYSIS
elif page == "Pricing Analysis":

    st.header("Pricing Analysis")

    st.write(
        "Explore rental prices across room types and neighbourhoods. "
        "All results are based on the selected filters."
    )

    st.caption(
        "Missing prices and flagged extreme prices are excluded "
        "from pricing comparisons."
    )

    if valid_priced_listings.empty:
        st.warning("No valid rental prices match the selected filters.")

    else:
        st.subheader("Pricing Data Summary")

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric(
                "Listings with Valid Prices",
                f"{len(valid_priced_listings):,}"
            )

        with col2:
            st.metric(
                "Median Rental Price",
                f"${valid_priced_listings['price'].median():,.2f}"
            )

        with col3:
            st.metric(
                "Average Rental Price",
                f"${valid_priced_listings['price'].mean():,.2f}"
            )

        st.divider()

        # Rental price histogram
        st.subheader("Rental Price Distribution")

        st.write(
            "The histogram shows how rental prices are distributed. "
            "Comparing mean and median helps identify possible skewness."
        )

        fig_price = plot_price_distribution(
            filtered_listings,
            exclude_extremes=True
        )

        st.pyplot(fig_price)
        plt.close(fig_price)

        st.caption(
            "Missing and flagged extreme prices are excluded."
        )

        st.divider()

        # Room type pricing
        st.subheader("Rental Prices by Room Type")

        room_type_summary = (
            valid_priced_listings
            .groupby("room_type")["price"]
            .agg(["count", "mean", "median"])
            .reset_index()
            .rename(columns={
                "room_type": "Room Type",
                "count": "Priced Listings",
                "mean": "Average Price ($)",
                "median": "Median Price ($)"
            })
            .sort_values("Median Price ($)", ascending=False)
            .round(2)
        )

        st.dataframe(
            room_type_summary,
            hide_index=True,
            width="stretch"
        )

        st.caption(
            "Median prices are less sensitive to high-priced listings."
        )

        st.divider()

        # Neighbourhood pricing
        st.subheader("Median Rental Price by Neighbourhood")

        fig_neighbourhood = plot_neighbourhood_prices(
            filtered_listings
        )

        st.pyplot(fig_neighbourhood)
        plt.close(fig_neighbourhood)

        neighbourhood_counts = (
            valid_priced_listings
            .groupby("neighbourhood_cleansed")
            .size()
            .reset_index(name="Priced Listings")
            .rename(columns={
                "neighbourhood_cleansed": "Neighbourhood"
            })
        )

        if (neighbourhood_counts["Priced Listings"] < 5).any():
            st.caption(
                "Some neighbourhoods have fewer than five priced "
                "listings. Their medians should be interpreted cautiously."
            )

        with st.expander("View neighbourhood sample sizes"):
            st.dataframe(
                neighbourhood_counts.sort_values(
                    "Priced Listings", ascending=False
                ),
                hide_index=True,
                width="stretch"
            )

        st.info(
            "Listed prices do not necessarily represent actual "
            "booking transaction prices."
        )


# 13. AVAILABILITY & REVIEWS
elif page == "Availability & Reviews":

    st.header("Availability & Reviews")

    st.write(
        "Explore availability, guest ratings, and historical review "
        "activity using the selected Airbnb listings."
    )

    # A. Availability analysis
    st.subheader("Availability Analysis")

    st.write(
        "Availability is the number of days a listing is marked "
        "available within the next 365 days. It does not directly "
        "measure occupancy."
    )

    availability_data = filtered_listings[
        filtered_listings["availability_365"].notna()
    ].copy()

    if availability_data.empty:
        st.warning("No availability data matches the selected filters.")

    else:
        availability_data["availability_365"] = (
            availability_data["availability_365"].astype(float)
        )

        avg_days = availability_data["availability_365"].mean()
        median_days = availability_data["availability_365"].median()
        zero_days = (availability_data["availability_365"] == 0).sum()
        full_year = (availability_data["availability_365"] == 365).sum()

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("Average Available Days", f"{avg_days:.2f}")

        with col2:
            st.metric("Median Available Days", f"{median_days:.2f}")

        with col3:
            st.metric("Zero Available Days", f"{zero_days:,}")

        with col4:
            st.metric("Available All Year", f"{full_year:,}")

        availability_summary = (
            availability_data.groupby("room_type")
            .agg(
                listings=("id", "count"),
                mean_days=("availability_365", "mean"),
                median_days=("availability_365", "median"),
                zero_days=(
                    "availability_365",
                    lambda x: (x == 0).sum()
                ),
                full_year=(
                    "availability_365",
                    lambda x: (x == 365).sum()
                )
            )
            .round(2)
            .reset_index()
        )

        st.subheader("Availability by Room Type")

        st.dataframe(
            availability_summary,
            hide_index=True,
            width="stretch"
        )

        availability_counts = availability_data["room_type"].value_counts()

        valid_availability_types = availability_counts[
            availability_counts >= 5
        ].index.tolist()

        availability_plot_data = availability_data[
            availability_data["room_type"].isin(
                valid_availability_types
            )
        ].copy()

        if not availability_plot_data.empty:

            fig_availability, ax = plt.subplots(figsize=(10, 5))

            sns.violinplot(
                data=availability_plot_data,
                x="room_type",
                y="availability_365",
                inner="quartile",
                cut=0,
                ax=ax
            )

            ax.set_title("Airbnb Availability by Room Type - Albany")
            ax.set_xlabel("Room Type")
            ax.set_ylabel("Available Days (0–365)")
            ax.set_ylim(0, 365)

            fig_availability.tight_layout()

            st.pyplot(fig_availability)
            plt.close(fig_availability)

            st.caption(
                "Violin width represents the concentration of "
                "availability values. Room types with fewer than "
                "five observations are excluded."
            )

        else:
            st.info(
                "Not enough listings to compare availability "
                "distributions by room type."
            )

    st.divider()

    # B. Guest ratings analysis
    st.subheader("Guest Ratings Analysis")

    st.write(
        "Guest ratings help compare customer evaluations. "
        "Missing ratings are excluded rather than treated as zero."
    )

    rated_listings = filtered_listings[
        filtered_listings["review_scores_rating"].notna()
    ].copy()

    if rated_listings.empty:
        st.warning("No rated listings match the selected filters.")

    else:
        rated_listings["review_scores_rating"] = (
            rated_listings["review_scores_rating"].astype(float)
        )

        mean_rating = rated_listings["review_scores_rating"].mean()
        median_rating = rated_listings["review_scores_rating"].median()

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric("Rated Listings", f"{len(rated_listings):,}")

        with col2:
            st.metric("Average Rating", f"{mean_rating:.2f}/5")

        with col3:
            st.metric("Median Rating", f"{median_rating:.2f}/5")

        rating_summary = (
            rated_listings.groupby("room_type")["review_scores_rating"]
            .agg(["count", "mean", "median", "std"])
            .round(2)
            .reset_index()
            .rename(columns={
                "room_type": "Room Type",
                "count": "Rated Listings",
                "mean": "Mean Rating",
                "median": "Median Rating",
                "std": "Standard Deviation"
            })
        )

        st.subheader("Guest Ratings by Room Type")

        st.dataframe(
            rating_summary,
            hide_index=True,
            width="stretch"
        )

        rating_counts = rated_listings["room_type"].value_counts()

        valid_rating_types = rating_counts[
            rating_counts >= 5
        ].index.tolist()

        rating_plot_data = rated_listings[
            rated_listings["room_type"].isin(valid_rating_types)
        ].copy()

        if not rating_plot_data.empty:

            fig_rating, ax = plt.subplots(figsize=(10, 5))

            sns.boxplot(
                data=rating_plot_data,
                x="room_type",
                y="review_scores_rating",
                ax=ax
            )

            ax.set_title("Airbnb Review Ratings by Room Type - Albany")
            ax.set_xlabel("Room Type")
            ax.set_ylabel("Review Rating (1–5)")
            ax.set_ylim(1, 5.05)

            fig_rating.tight_layout()

            st.pyplot(fig_rating)
            plt.close(fig_rating)

            st.caption(
                "Boxplots compare median ratings, variability, "
                "and potential outliers. Groups with fewer than "
                "five rated listings are excluded."
            )

        else:
            st.info(
                "Not enough rated listings for a room-type comparison."
            )

    st.divider()

    # C. Review activity over time
    st.subheader("Review Activity Over Time")

    st.write(
        "Monthly review counts describe historical guest feedback "
        "activity among the selected listings."
    )

    if filtered_reviews.empty:
        st.warning(
            "No review records are available for the selected listings."
        )

    else:
        review_dates = pd.to_datetime(filtered_reviews["date"])

        total_review_records = len(filtered_reviews)
        reviewed_listing_count = filtered_reviews["listing_id"].nunique()

        monthly_counts = (
            review_dates.dt.to_period("M")
            .value_counts()
            .sort_index()
        )

        peak_month = monthly_counts.idxmax()
        peak_reviews = monthly_counts.max()

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric("Total Review Records", f"{total_review_records:,}")

        with col2:
            st.metric("Listings with Reviews", f"{reviewed_listing_count:,}")

        with col3:
            st.metric("Peak Monthly Reviews", f"{peak_reviews:,}")

        st.caption(
            f"Peak month: {peak_month.strftime('%B %Y')} | "
            f"Review date range: "
            f"{review_dates.min():%Y-%m-%d} to "
            f"{review_dates.max():%Y-%m-%d}"
        )

        if len(monthly_counts) >= 2:

            fig_reviews = plot_review_trend(filtered_reviews)

            st.pyplot(fig_reviews)
            plt.close(fig_reviews)

            st.caption(
                "Monthly review counts are based on the selected listings."
            )

        else:
            st.info(
                "At least two months with reviews are needed "
                "for a meaningful time trend."
            )

        st.info(
            "Reviews do not directly measure bookings or demand. "
            "The source dataset ends on September 14, 2026, "
            "so the final month is incomplete."
        )


# 14. SQL BUSINESS INSIGHTS — TABBED LAYOUT
elif page == "SQL Business Insights":

    st.header("SQL Business Insights")

    st.write(
        "Explore Airbnb properties and neighbourhood performance "
        "using SQL JOINs, aggregations, and Window Functions."
    )

    st.caption(
        "All SQL analyses follow the main Sidebar Filters. "
        "The original database remains unchanged."
    )

    if filtered_listings.empty:
        st.warning(
            "No listings match the selected filters. "
            "Please adjust your selection."
        )

    else:
        # Use the selected listing IDs for parameterized SQL queries
        selected_ids = [
            int(listing_id)
            for listing_id in filtered_listings["id"].tolist()
        ]

        # Execute the neighbourhood SQL query
        conn = sqlite3.connect(db_path)

        try:
            conn.execute("PRAGMA foreign_keys = ON")

            neighbourhood_performance = (
                get_filtered_neighbourhood_performance(
                    conn,
                    selected_ids
                )
            )

        finally:
            conn.close()

        # Create three separate analysis tabs
        tab_finder, tab_neighbourhood, tab_ranking = st.tabs(
            [
                "🔎 Room Finder",
                "🏘️ Neighbourhood Performance",
                "📊 Review Activity Ranking"
            ]
        )

        # ==========================================
        # TAB 1: AFFORDABLE PRIVATE ROOM FINDER
        # ==========================================
        with tab_finder:

            st.subheader("Affordable Private Room Finder")

            st.write(
                "Find affordable, highly rated private rooms. "
                "Results update automatically when the criteria change."
            )

            st.caption(
                "Finder criteria apply in addition to Sidebar Filters."
            )

            # Search controls
            col1, col2 = st.columns(2)
            col3, col4 = st.columns(2)

            with col1:
                sql_max_price = st.number_input(
                    "Maximum Nightly Price ($)",
                    min_value=1,
                    max_value=10000,
                    value=100,
                    step=10
                )

            with col2:
                sql_min_rating = st.slider(
                    "Minimum Guest Rating",
                    min_value=1.0,
                    max_value=5.0,
                    value=4.5,
                    step=0.1,
                    key="sql_rating"
                )

            with col3:
                sql_min_days = st.slider(
                    "Minimum Available Days",
                    min_value=0,
                    max_value=365,
                    value=30,
                    step=1
                )

            with col4:
                sql_top_n = st.selectbox(
                    "Rooms per Neighbourhood",
                    options=[1, 2, 3, 5],
                    index=1
                )

            # Execute the SQL query using current filter values
            conn = sqlite3.connect(db_path)

            try:
                affordable_rooms = get_filtered_affordable_rooms(
                    conn,
                    selected_ids,
                    max_price=sql_max_price,
                    min_rating=sql_min_rating,
                    min_days=sql_min_days,
                    top_n=sql_top_n
                )

            finally:
                conn.close()

            # Show results immediately below the search controls
            st.divider()
            st.subheader("Search Results")

            if affordable_rooms.empty:

                st.warning(
                    "No private rooms match the selected criteria. "
                    "Try increasing the price limit or reducing "
                    "the rating and availability requirements."
                )

            else:
                # Validate every returned listing
                valid_results = (
                    (affordable_rooms["price"] <= sql_max_price)
                    & (affordable_rooms["rating"] >= sql_min_rating)
                    & (affordable_rooms["availability_365"] >= sql_min_days)
                    & (affordable_rooms["price_rank"] <= sql_top_n)
                )

                assert valid_results.all()
                assert affordable_rooms["id"].is_unique

                assert affordable_rooms["id"].isin(
                    filtered_listings["id"]
                ).all()

                # Display summary metrics above the results
                result_col1, result_col2, result_col3 = st.columns(3)

                with result_col1:
                    st.metric(
                        "Matching Rooms",
                        f"{len(affordable_rooms):,}"
                    )

                with result_col2:
                    st.metric(
                        "Neighbourhoods",
                        f"{affordable_rooms['neighbourhood'].nunique():,}"
                    )

                with result_col3:
                    st.metric(
                        "Lowest Listed Price",
                        f"${affordable_rooms['price'].min():,.2f}"
                    )

                # Prepare results for display
                affordable_display = affordable_rooms.copy()

                # Convert large listing IDs to strings
                affordable_display["id"] = (
                    affordable_display["id"].astype(str)
                )

                # Display the result table directly below the metrics
                st.dataframe(
                    affordable_display,
                    hide_index=True,
                    width="stretch",
                    height=460
                )

                st.caption(
                    "Results are ranked by price within each neighbourhood. "
                    "Higher ratings are used to break price ties. "
                    f"Returned availability: "
                    f"{affordable_rooms['availability_365'].min()}–"
                    f"{affordable_rooms['availability_365'].max()} days."
                )

            # Validate SQL results silently; mismatches fail the assertion
            sql_listing_count = int(
                neighbourhood_performance["total_listings"].sum()
            )

            sql_review_count = int(
                neighbourhood_performance["total_reviews"].sum()
            )

            sql_reviewed_count = int(
                neighbourhood_performance["reviewed_listings"].sum()
            )

            assert sql_listing_count == len(filtered_listings)
            assert sql_review_count == len(filtered_reviews)
            assert sql_reviewed_count == (
                filtered_reviews["listing_id"].nunique()
            )



        # ==========================================
        # TAB 2: NEIGHBOURHOOD PERFORMANCE
        # ==========================================
        with tab_neighbourhood:

            st.subheader("Neighbourhood Performance")

            st.write(
                "Compare listings, recorded reviews, and average "
                "rental prices across the selected neighbourhoods."
            )

            col1, col2, col3, col4 = st.columns(4)

            with col1:
                st.metric(
                    "Neighbourhoods",
                    f"{len(neighbourhood_performance):,}"
                )

            with col2:
                st.metric(
                    "Selected Listings",
                    f"{neighbourhood_performance['total_listings'].sum():,}"
                )

            with col3:
                st.metric(
                    "Reviewed Listings",
                    f"{neighbourhood_performance['reviewed_listings'].sum():,}"
                )

            with col4:
                st.metric(
                    "Review Records",
                    f"{neighbourhood_performance['total_reviews'].sum():,}"
                )

            st.dataframe(
                neighbourhood_performance[
                    [
                        "neighbourhood",
                        "total_listings",
                        "reviewed_listings",
                        "total_reviews",
                        "priced_listings",
                        "avg_price"
                    ]
                ],
                hide_index=True,
                width="stretch",
                height=500
            )

            st.caption(
                "Average prices exclude missing and flagged extreme "
                "prices. Listing and review counts preserve the "
                "records matching the selected filters."
            )

            st.info(
                "Higher review counts do not necessarily indicate "
                "higher bookings or revenue."
            )


        # ==========================================
        # TAB 3: REVIEW ACTIVITY RANKING
        # ==========================================
        with tab_ranking:

            st.subheader("Review Activity Ranking")

            st.write(
                "Compare neighbourhoods using reviews per listing "
                "rather than total reviews alone."
            )

            ranking_data = neighbourhood_performance.sort_values(
                "reviews_per_listing",
                ascending=False
            )

            # Visualize SQL-calculated review activity
            st.bar_chart(
                ranking_data.set_index("neighbourhood")[
                    ["reviews_per_listing"]
                ],
                y_label="Recorded Reviews per Listing"
            )

            st.subheader("Neighbourhood Ranking Table")

            st.dataframe(
                ranking_data[
                    [
                        "review_activity_rank",
                        "neighbourhood",
                        "total_listings",
                        "total_reviews",
                        "reviews_per_listing"
                    ]
                ],
                hide_index=True,
                width="stretch"
            )

            if (ranking_data["total_listings"] < 10).any():
                st.caption(
                    "Some neighbourhoods have fewer than ten selected "
                    "listings. Their rankings may be sensitive "
                    "to small sample sizes."
                )

            st.info(
                "Reviews per listing is calculated from cumulative "
                "historical review records. It does not measure "
                "bookings, occupancy, or demand and does not "
                "adjust for listing age."
            )
