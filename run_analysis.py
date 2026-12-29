"""Build the database and reproduce the full-market analysis without Streamlit."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from src import analysis as market, visualizations as viz
from src.database import ensure_database
from src.data_loader import DATA_DIR
from src.sql_analysis import get_affordable_rooms_by_neighbourhood, get_neighbourhood_performance

REPORTS = Path(__file__).resolve().parent / "reports"


def write_report(listings, reviews, db_path):
    REPORTS.mkdir(exist_ok=True)
    with closing(sqlite3.connect(db_path)) as conn:
        wards = get_neighbourhood_performance(conn)
        large = get_neighbourhood_performance(conn, min_listings=10)
        rooms = get_affordable_rooms_by_neighbourhood(conn)

    months = market.monthly_reviews(reviews)
    priced = market.regular(listings)
    sensitivity = market.price_sensitivity(listings)
    lines = [
        "# Albany Airbnb market analysis", "",
        f"Inside Airbnb release {market.RELEASE_DATE:%d %B %Y}. The listing field "
        f"last_scraped is {listings.last_scraped.max():%d %B %Y}.", "",
        f"{len(listings):,} listings in {len(wards)} neighbourhoods, {len(reviews):,} reviews "
        f"and {reviews.duplicated(['listing_id', 'date']).sum()} repeated rows beyond the first "
        "in each listing-date group. All reviews are retained.", "",
    ]

    def figure(name, plot, description):
        plot.savefig(REPORTS / f"{name}.png", dpi=150)
        lines.extend([f"![{description}]({name}.png)", ""])

    def table(frame):
        lines.extend(["~~~text", frame.round(3).to_string(index=False), "~~~", ""])

    lines.extend(["## 1. Nightly prices by room type and neighbourhood", "",
                  f"{listings.price.isna().sum()} missing prices and "
                  f"{listings.is_extreme_price.sum()} prices above the 99th percentile "
                  f"(USD {listings.price.quantile(.99):,.2f}) leave {len(priced)} regular prices. "
                  "The median changes less than the mean when these extreme prices are excluded. "
                  "These are advertised prices and do not establish amounts paid.", ""])
    table(sensitivity)
    room_summary = market.by_room(listings)
    table(room_summary[["room_type", "listings", "priced", "median_price", "mean_price"]])
    figure("01-prices", viz.plot_price_distribution(listings), "Regular nightly prices")
    figure("02-wards", viz.plot_neighbourhood_prices(listings), "Neighbourhood medians")
    lines.extend(["Orange marks groups below five regular prices. Within each room type with "
                  "at least five, the typical range extends 20% either side of the median.", ""])
    figure("03-segments", viz.plot_segments(listings), "Market price segments")

    def relationship(feature, file, interpretation):
        pairs, rho = market.price_relationship(listings, feature)
        lines.extend([f"Spearman ρ = {rho:.3f} across {len(pairs)} usable pairs. {interpretation}", ""])
        figure(file, viz.plot_relationship(pairs, feature, rho), f"Price and {feature}")

    lines.extend(["## 2. Price and availability", ""])
    relationship("availability_365", "04-price-availability",
                 "The association is weak. Hosts may block unavailable days for many reasons.")

    lines.extend(["## 3. Ratings and review activity", "",
                  f"{listings.review_scores_rating.count()} rated listings have mean rating "
                  f"{listings.review_scores_rating.mean():.2f} and median "
                  f"{listings.review_scores_rating.median():.2f}. "
                  f"Mean availability across all listings is {listings.availability_365.mean():.2f} days. "
                  "The single shared room cannot represent a broader market.", ""])
    table(room_summary[["room_type", "listings", "available_days", "rated", "mean_rating", "median_rating"]])
    figure("05-availability", viz.plot_room_comparison(listings, "availability_365"), "Available days")
    figure("06-ratings", viz.plot_room_comparison(listings, "review_scores_rating"), "Listing ratings")
    lines.extend([f"The monthly peak was {months.max():,} reviews in {months.idxmax():%B %Y}. "
                  f"Review dates end on {reviews.date.max():%d %B %Y}, so the final month is partial. "
                  "Only counts can be tracked over time. Each rating describes the current listing.", ""])
    figure("07-monthly", viz.plot_review_trend(months), "Review history")

    lines.extend(["## 4. Property characteristics and price", ""])
    relationship("accommodates", "08-capacity",
                 "Listings with higher guest capacity tend to have higher asking prices. "
                 "Room type and location can also influence prices.")
    figure("09-correlations", viz.plot_correlation_heatmap(listings), "Pairwise Spearman correlations")
    valid = priced[market.CORRELATION_FIELDS].notna().astype(int)
    sample_sizes = valid.T @ valid
    lines.extend(["All correlations start with regular prices. Missing ratings or minimum stays "
                  f"reduce pair counts to as few as {sample_sizes.min().min()}. "
                  "Associations cannot identify causes.", ""])
    table(sample_sizes.reset_index(names="Pair counts"))
    lines.extend([
                  "## SQL comparisons", "",
                  f"{len(wards)} neighbourhoods are shown. Orange marks fewer than ten listings. "
                  "Cumulative reviews depend in part on listing age and do not measure bookings.", ""])
    figure("10-ranking", viz.plot_ranking(wards), "Review activity per listing")
    table(wards)
    lines.extend([f"Requiring at least ten listings before ranking retains {len(large)} groups. "
                  "This check shows whether small neighbourhoods change the conclusions.", ""])
    table(large[["review_activity_rank", "neighbourhood", "total_listings", "reviews_per_listing"]])
    lines.extend([f"Up to two private rooms per neighbourhood at USD 100 or less, rated at least 4.5 "
                  f"and available for at least 30 days yield {len(rooms)} rooms across "
                  f"{rooms.neighbourhood.nunique()} neighbourhoods.", ""])
    table(rooms)
    path = REPORTS / "analysis.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Analysis and figures saved in {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true", help="Replace SQLite after validating the new copy.")
    parser.add_argument("--db-only", action="store_true", help="Skip report generation.")
    options = parser.parse_args()
    db_path = DATA_DIR / "processed" / "albany_airbnb.db"
    try:
        listings, reviews, wards = market.prepare_market()
        counts, built = ensure_database(db_path, listings, reviews, wards, force=options.rebuild)
        print("Database rebuilt" if built else "Database verified", counts)
        if not options.db_only:
            write_report(listings, reviews, db_path)
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Analysis stopped. {error}\n")


if __name__ == "__main__":
    main()
