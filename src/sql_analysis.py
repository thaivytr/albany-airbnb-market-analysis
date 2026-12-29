"""Parameterized queries shared by the dashboard and the offline analysis."""

from operator import index

import pandas as pd


def _selection(listing_ids):
    """None means the full market. An empty selection must return zero rows."""
    if listing_ids is None:
        return "1 = 1", []
    # Bind native Python integers even when pandas supplies NumPy integers.
    ids = [index(value) for value in listing_ids]
    if not ids:
        return "1 = 0", []
    placeholders = ", ".join("?" for _ in ids)
    return f"l.id IN ({placeholders})", ids


def get_neighbourhood_performance(conn, listing_ids=None, min_listings=1):
    """Return neighbourhood metrics and rank the groups meeting the size threshold."""
    selection, ids = _selection(listing_ids)
    query = f"""
        WITH review_counts AS (
            -- Count first so popular listings get no extra weight in the mean price.
            SELECT listing_id, COUNT(*) AS review_count
            FROM reviews
            GROUP BY listing_id
        ),
        per_listing AS (
            SELECT n.neighbourhood,
                   CASE WHEN l.is_extreme_price = 0 THEN l.price END AS regular_price,
                   COALESCE(r.review_count, 0) AS review_count
            FROM listings AS l
            INNER JOIN neighbourhoods AS n ON n.neighbourhood = l.neighbourhood_cleansed
            LEFT JOIN review_counts AS r ON r.listing_id = l.id
            WHERE {selection}
        ),
        metrics AS (
            SELECT neighbourhood,
                   COUNT(*) AS total_listings,
                   SUM(CASE WHEN review_count > 0 THEN 1 ELSE 0 END) AS reviewed_listings,
                   SUM(review_count) AS total_reviews,
                   COUNT(regular_price) AS priced_listings,
                   AVG(regular_price) AS avg_price,
                   1.0 * SUM(review_count) / COUNT(*) AS reviews_per_listing
            FROM per_listing
            GROUP BY neighbourhood
            HAVING COUNT(*) >= ?
        )
        SELECT metrics.*,
               DENSE_RANK() OVER (ORDER BY reviews_per_listing DESC) AS review_activity_rank
        FROM metrics
        ORDER BY review_activity_rank, neighbourhood
    """
    return pd.read_sql_query(query, conn, params=ids + [min_listings])


def get_affordable_rooms_by_neighbourhood(
    conn, max_price=100, min_rating=4.5, min_days=30, top_n=2, listing_ids=None
):
    """Rank eligible private rooms independently inside each selected neighbourhood."""
    selection, ids = _selection(listing_ids)
    query = f"""
        WITH ranked_rooms AS (
            SELECT l.id, l.neighbourhood_cleansed AS neighbourhood,
                   l.price, l.review_scores_rating AS rating, l.availability_365,
                   COUNT(*) OVER (PARTITION BY l.neighbourhood_cleansed) AS eligible_rooms,
                   ROW_NUMBER() OVER (
                       PARTITION BY l.neighbourhood_cleansed
                       ORDER BY l.price ASC, l.review_scores_rating DESC, l.id ASC
                   ) AS price_rank
            FROM listings AS l
            WHERE {selection}
              AND l.room_type = 'Private room'
              AND l.is_extreme_price = 0
              AND l.price <= ?
              AND l.review_scores_rating >= ?
              AND l.availability_365 >= ?
        )
        SELECT * FROM ranked_rooms
        WHERE price_rank <= ?
        ORDER BY neighbourhood, price_rank
    """
    params = ids + [max_price, min_rating, min_days, top_n]
    return pd.read_sql_query(query, conn, params=params)
