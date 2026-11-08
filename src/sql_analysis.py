import pandas as pd
def get_neighbourhood_performance(conn):
    #analyse listings, prices, and reviews by neighbourhood
    query = """
    WITH review_counts AS (
        -- Count reviews before joining to avoid duplicated listings
        SELECT
            listing_id,
            COUNT(*) AS review_count
        FROM reviews
        GROUP BY listing_id
    )

    SELECT
        n.neighbourhood,
        COUNT(l.id) AS total_listings,

        -- Count listings with recorded reviews
        SUM(
            CASE
                WHEN COALESCE(rc.review_count, 0) > 0 THEN 1
                ELSE 0
            END
        ) AS reviewed_listings,

        -- Count all recorded reviews
        COALESCE(SUM(rc.review_count), 0) AS total_reviews,

        -- Calculate average prices without flagged extremes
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

    LEFT JOIN listings l
        ON n.neighbourhood = l.neighbourhood_cleansed

    LEFT JOIN review_counts rc
        ON l.id = rc.listing_id

    GROUP BY n.neighbourhood
    ORDER BY total_reviews DESC, n.neighbourhood;
    """

    return pd.read_sql_query(query, conn)  #return SQL results as a DataFrame


def get_affordable_rooms_by_neighbourhood(
    conn,
    max_price=100,
    min_rating=4.5,
    min_days=30,
    top_n=2
):
    #Find affordable and highly rated private rooms
    query = """
    WITH eligible_rooms AS (
        SELECT
            id,
            neighbourhood_cleansed,
            price,
            review_scores_rating,
            availability_365
        FROM listings
        WHERE room_type = 'Private room'
            AND price IS NOT NULL
            AND price <= :max_price
            AND review_scores_rating >= :min_rating
            AND availability_365 >= :min_days
            AND is_extreme_price = 0
    ),

    ranked_rooms AS (
        SELECT
            id,
            neighbourhood_cleansed AS neighbourhood,
            ROUND(price, 2) AS price,
            ROUND(review_scores_rating, 2) AS rating,
            availability_365,

            -- Rank eligible listings within each neighbourhood
            ROW_NUMBER() OVER (
                PARTITION BY neighbourhood_cleansed
                ORDER BY price ASC, review_scores_rating DESC, id ASC
            ) AS price_rank

        FROM eligible_rooms
    )

    SELECT *
    FROM ranked_rooms
    WHERE price_rank <= :top_n
    ORDER BY neighbourhood, price_rank;
    """

    #Define adjustable SQL parameters
    params = {
        "max_price": max_price,
        "min_rating": min_rating,
        "min_days": min_days,
        "top_n": top_n
    }

    return pd.read_sql_query(
        query,
        conn,
        params=params  #pass parameters safely to SQLite
    )
