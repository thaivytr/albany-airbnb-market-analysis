"""Streamlit presentation for the Albany market analysis."""

from contextlib import closing
import math
import os
from pathlib import Path
import sqlite3

import pandas as pd
import streamlit as st

from src import analysis as market, visualizations as viz
from src.data_loader import DATA_DIR, SOURCES
from src.database import ensure_database
from src.sql_analysis import get_affordable_rooms_by_neighbourhood, get_neighbourhood_performance

PAGES = ("Market Overview", "Pricing Analysis", "Availability & Reviews", "SQL Business Insights")
DB_PATH = Path(os.getenv("ALBANY_DB_PATH", DATA_DIR / "processed" / "albany_airbnb.db"))

st.set_page_config(page_title="Albany Airbnb | Market analysis", page_icon=":material/apartment:",
                   layout="wide")


@st.cache_data(show_spinner="Preparing the Albany snapshot…")
def load_market(revisions):
    # A changed or removed source file invalidates the cached data.
    return market.prepare_market()


def reset_filters():
    # Send explicit defaults to the visible widgets so the browser clears them too.
    st.session_state.update(wards=[], rooms=[], use_price=False, use_rating=False)
    for key in ("price_range", "min_rating"):
        st.session_state.pop(key, None)


def sidebar(listings, reviews):
    with st.sidebar:
        st.subheader("Albany, New York")
        page = st.radio("Explore the market", PAGES, key="page", label_visibility="collapsed")
        st.divider()
        st.subheader("Filter listings")
        wards = st.multiselect("Neighbourhood", sorted(listings.neighbourhood_cleansed.unique()),
                               placeholder="All neighbourhoods", key="wards")
        rooms = st.multiselect("Room type", sorted(listings.room_type.unique()),
                               placeholder="All room types", key="rooms")
        bounds, rating = None, None
        if st.checkbox("Filter by nightly price", key="use_price"):
            prices = market.regular(listings).price
            low, high = math.floor(prices.min()), math.ceil(prices.max())
            bounds = st.slider("Nightly price (USD)", low, high, (low, high), key="price_range")
            st.caption("Includes regular prices only.")
        if st.checkbox("Filter by rating", key="use_rating"):
            rating = st.slider("Minimum rating", 1.0, 5.0, 4.5, 0.1, key="min_rating")
            st.caption("Includes rated listings only.")
        st.button("Reset filters", on_click=reset_filters, key="reset_filters", width="stretch")
        st.caption("Source · [Inside Airbnb](https://insideairbnb.com/get-the-data/)  \n"
                   f"Release · {market.RELEASE_DATE:%d %B %Y}")
    selected, feedback = market.select_market(listings, reviews, wards, rooms, bounds, rating)
    return page, selected, feedback


def display_table(frame):
    # Exact database IDs are strings at the point where JavaScript receives them.
    if "id" in frame:
        frame = frame.assign(id=frame.id.astype(str))
    number = st.column_config.NumberColumn
    names = {c: c.replace("_", " ").capitalize() for c in frame}
    names.update({
        "id": st.column_config.TextColumn("Listing ID", width=180),
        "neighbourhood_cleansed": "Neighbourhood",
        "availability_365": "Available days", "review_activity_rank": "Rank",
        "review_scores_rating": number("Rating", format="%.2f"),
        "rating": number("Rating", format="%.2f"), "price": number("Nightly price", format="$%.2f"),
        "mean_price": number("Mean price", format="$%.2f"),
        "median_price": number("Median price", format="$%.2f"),
        "avg_price": number("Mean price", format="$%.2f"),
        "reviews_per_listing": number("Reviews per listing", format="%.2f"),
        "eligible_rooms": "Eligible in ward", "priced": "Regular prices",
        "mean_rating": number("Mean rating", format="%.2f"),
        "median_rating": number("Median rating", format="%.2f"),
        "available_days": number("Mean days available", format="%.2f"),
        "Mean": number("Mean", format="$%.2f"), "Median": number("Median", format="$%.2f"),
    })
    st.dataframe(frame, column_config={c: names[c] for c in frame}, hide_index=True, width="stretch")


def metric(column, label, value, fmt):
    column.metric(label, fmt.format(value) if pd.notna(value) else "N/A", border=True)


def count_label(count, noun):
    return f"{count:,} {noun}{'' if count == 1 else 's'}"


def overview(listings):
    priced = market.regular(listings)
    ratings = listings.review_scores_rating.dropna()
    cards = st.container(horizontal=True)
    metric(cards, "Total Listings", len(listings), "{:,}")
    metric(cards, "Median Rental Price", priced.price.median(), "${:,.2f}")
    metric(cards, "Average Guest Rating", ratings.mean(), "{:.2f}/5")
    metric(cards, "Mean available days", listings.availability_365.mean(), "{:.2f}")
    if listings.empty:
        return
    st.caption(f"Nightly prices use {count_label(len(priced), 'regular listing')}. "
               f"Ratings cover {count_label(len(ratings), 'listing')}. "
               f"Availability covers {count_label(listings.availability_365.count(), 'listing')}.")
    left, right = st.columns([1.65, 1], gap="medium")
    with left:
        st.pyplot(viz.plot_segments(listings))
    with right:
        st.subheader("Typical prices")
        st.write("A typical price falls within 20% of the Albany median for its room type. "
                 "Both endpoints count.")
        st.caption("Filters change the counts. The market benchmark stays fixed and requires "
                   "five regular prices per room type. Missing and extreme prices stay separate.")
    preview = listings[["id", "neighbourhood_cleansed", "room_type", "price", "price_segment",
                        "review_scores_rating", "availability_365"]].head(10)
    st.subheader("Listing preview")
    st.caption(f"Showing {len(preview)} of {count_label(len(listings), 'matching listing')}.")
    display_table(preview)


def pricing(listings):
    priced = market.regular(listings)
    if priced.empty:
        st.info("No regular prices in this selection. Try including another room type or ward.")
        return
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        st.pyplot(viz.plot_price_distribution(listings))
    with right:
        st.subheader("Price sensitivity")
        display_table(market.price_sensitivity(listings))
        st.caption("Regular prices exclude missing values and prices above the original market's "
                   "99th percentile. The median is less sensitive to extreme values than the mean.")
    st.subheader("Prices by room type")
    rooms = market.by_room(listings)
    display_table(rooms[["room_type", "listings", "priced", "median_price", "mean_price"]])
    if (rooms.priced < 5).any():
        st.caption("Treat room types with fewer than five regular prices cautiously.")
    st.pyplot(viz.plot_neighbourhood_prices(listings), width=870)
    st.caption("Orange marks fewer than five regular prices. Listed rates can differ from "
               "the amounts guests actually paid.")
    left, right = st.columns([1.7, 1], gap="medium")
    with left:
        relationship(listings, "accommodates")
    with right:
        st.subheader("Guest capacity")
        st.write("Spearman’s ρ compares the ordering of two variables. A value near +1 "
                 "means higher values of one tend to go with higher values of the other.")
        st.caption("Capacity, location and room type can vary together. This comparison "
                   "cannot isolate the effect of hosting an additional guest.")


def relationship(listings, feature):
    pairs, rho = market.price_relationship(listings, feature)
    if pd.isna(rho):
        st.info(f"Spearman correlation is undefined for {count_label(len(pairs), 'pair')}. "
                "Both variables need at least two distinct values.")
        return
    st.pyplot(viz.plot_relationship(pairs, feature, rho))
    if len(pairs) < 10:
        st.caption("This association is sensitive to individual observations in such a small sample.")


def activity(listings, reviews):
    st.subheader("Availability and guest ratings")
    rooms = market.by_room(listings)
    display_table(rooms[["room_type", "listings", "available_days", "rated",
                         "mean_rating", "median_rating"]])
    if (rooms.rated < 5).any():
        st.caption("At least one room type has fewer than five ratings. Interpret its results cautiously.")
    left, right = st.columns(2)
    with left:
        st.pyplot(viz.plot_room_comparison(listings, "availability_365"))
    with right:
        if listings.review_scores_rating.notna().any():
            st.pyplot(viz.plot_room_comparison(listings, "review_scores_rating"))
        else:
            st.info("These listings have no recorded ratings.")
    st.caption("Boxes span the middle half of observations. A single observed value appears as a dot.")
    left, right = st.columns(2, gap="large")
    with left:
        relationship(listings, "availability_365")
        st.caption("A blocked day can reflect a booking or a host decision. Availability alone "
                   "cannot measure occupancy.")
    with right:
        months = market.monthly_reviews(reviews)
        if months.empty:
            st.info("No review records match these listings.")
        else:
            st.pyplot(viz.plot_review_trend(months))
            st.write(f"Peak activity reached **{count_label(months.max(), 'review')}** "
                     f"in **{months.idxmax():%B %Y}**.")
            st.caption("September 2026 covers only the first 14 days. The source provides current "
                       "ratings per listing, so only review counts can be tracked over time.")



def room_finder(conn, ids):
    st.write("Find private rooms within your sidebar selection.")
    a, b, c, d = st.columns(4)
    price = a.number_input("Maximum price (USD)", min_value=1, value=100, key="sql_price")
    rating = b.slider("Minimum rating", 1.0, 5.0, 4.5, 0.1, key="sql_rating")
    days = c.slider("Minimum available days", 0, 365, 30, key="sql_days")
    limit = d.selectbox("Rooms per neighbourhood", [1, 2, 3, 5], index=1, key="sql_top_n")
    found = get_affordable_rooms_by_neighbourhood(conn, price, rating, days, limit, listing_ids=ids)
    if found.empty:
        st.info("No private rooms meet all criteria. Broaden the search or reset the sidebar.")
        return
    st.write(f"**{count_label(len(found), 'room')}** across "
             f"**{count_label(found.neighbourhood.nunique(), 'neighbourhood')}**")
    display_table(found)
    st.caption("Cheapest first within each ward. Higher ratings break price ties, then lower "
               "listing IDs. Eligible counts include rooms beyond the display limit.")


def insights(listings):
    finder, performance, ranking = st.tabs(
        ["Affordable Private Room Finder", "Neighbourhood Performance", "Review Activity Ranking"]
    )
    with closing(sqlite3.connect(DB_PATH)) as conn:
        with finder:
            room_finder(conn, listings.id)
        wards = get_neighbourhood_performance(conn, listings.id)
    with performance:
        st.write("Each listing contributes once. Average prices use regular listings only.")
        display_table(wards[["neighbourhood", "total_listings", "reviewed_listings",
                             "total_reviews", "priced_listings", "avg_price"]]
                      .sort_values("total_reviews", ascending=False))
    with ranking:
        st.pyplot(viz.plot_ranking(wards), width=850)
        st.caption("Rank uses the unrounded ratio of historical reviews to all matching listings. "
                   "Orange marks fewer than ten listings. Older listings have had more time to "
                   "receive reviews, so these counts do not establish demand, bookings or revenue.")
        display_table(wards[["review_activity_rank", "neighbourhood", "total_listings",
                             "total_reviews", "reviews_per_listing"]])


def main():
    files = [DATA_DIR / Path(source).name for source in SOURCES]
    revisions = tuple(path.stat().st_mtime_ns if path.exists() else None for path in files)
    listings, reviews, wards = load_market(revisions)
    ensure_database(DB_PATH, listings, reviews, wards)
    page, selected, feedback = sidebar(listings, reviews)
    st.caption("ALBANY   /   AIRBNB MARKET ANALYSIS")
    st.title(page)
    st.caption(f"{count_label(len(selected), 'listing')}   ·   "
               f"{count_label(selected.neighbourhood_cleansed.nunique(), 'neighbourhood')}   ·   "
               f"{count_label(len(feedback), 'review record')}")
    if page == PAGES[0]:
        overview(selected)
    if selected.empty:
        st.warning("No listings match all filters. Adjust the sidebar or choose Reset filters.")
    elif page == PAGES[1]:
        pricing(selected)
    elif page == PAGES[2]:
        activity(selected, feedback)
    elif page == PAGES[3]:
        insights(selected)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, sqlite3.Error) as error:
        st.error(f"Cannot prepare this market view. {error}")
