import sqlite3
from pathlib import Path
import pandas as pd




def ensure_database(db_path, listings, reviews, neighbourhoods):
    #Create the database folder if needed
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    is_new = not db_path.exists()  #check whether the database exists

    conn = sqlite3.connect(db_path)

    try:
        conn.execute("PRAGMA foreign_keys = ON")  #enforce foreign key constraints

        if is_new:
            #create the same relational schema as Notebook 04
            conn.executescript("""
            CREATE TABLE neighbourhoods (
                neighbourhood TEXT PRIMARY KEY
            );

            CREATE TABLE listings (
                id INTEGER PRIMARY KEY,
                host_id INTEGER,
                neighbourhood_cleansed TEXT NOT NULL,
                room_type TEXT NOT NULL,
                price REAL CHECK (price IS NULL OR price > 0),
                accommodates INTEGER,
                minimum_nights INTEGER,
                number_of_reviews INTEGER,
                review_scores_rating REAL
                    CHECK (review_scores_rating IS NULL
                           OR review_scores_rating BETWEEN 1 AND 5),
                availability_365 INTEGER
                    CHECK (availability_365 BETWEEN 0 AND 365),
                is_extreme_price INTEGER NOT NULL
                    CHECK (is_extreme_price IN (0, 1)),

                FOREIGN KEY (neighbourhood_cleansed)
                    REFERENCES neighbourhoods(neighbourhood)
            );

            CREATE TABLE reviews (
                review_id INTEGER PRIMARY KEY,
                listing_id INTEGER NOT NULL,
                date TEXT NOT NULL,

                FOREIGN KEY (listing_id)
                    REFERENCES listings(id)
            );
            """)

            #insert neighbourhoods first (parent table)
            neighbourhoods[["neighbourhood"]].to_sql(
                "neighbourhoods", conn,
                if_exists="append", index=False
            )

            #select columns matching the SQL schema
            listing_columns = [
                "id", "host_id", "neighbourhood_cleansed",
                "room_type", "price", "accommodates",
                "minimum_nights", "number_of_reviews",
                "review_scores_rating", "availability_365",
                "is_extreme_price"
            ]

            sql_listings = listings[listing_columns].copy()
            sql_listings["is_extreme_price"] = (
                sql_listings["is_extreme_price"].astype(int)  #convert Boolean to 0/1
            )

            #Insert listings after neighbourhoods
            sql_listings.to_sql(
                "listings", conn,
                if_exists="append", index=False
            )

            #Prepare review dates for SQLite
            sql_reviews = reviews[["listing_id", "date"]].copy()
            sql_reviews["date"] = pd.to_datetime(
                sql_reviews["date"]
            ).dt.strftime("%Y-%m-%d")  #convert dates to ISO strings

            #Insert reviews after listings
            sql_reviews.to_sql(
                "reviews", conn,
                if_exists="append", index=False
            )

        #Verify the expected database dimensions
        expected = {
            "neighbourhoods": len(neighbourhoods),
            "listings": len(listings),
            "reviews": len(reviews)
        }

        actual = {}

        for table in expected:
            actual[table] = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]  #Count records in each SQL table

        if actual != expected:
            raise ValueError("Database row counts do not match the source data.")

        #Check relational integrity
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Foreign key validation failed.")

        return actual, is_new  #Return counts and creation status

    finally:
        conn.close()  #Always close the SQLite connection
