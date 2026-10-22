# provides a reusable load_data() function to ensure consistent 
# data loading across the project
import pandas as pd
from pathlib import Path

# Define the project root directory
PROJECT_ROOT = Path(__file__).resolve().parent.parent

def load_data():
    # Define the dataset directory
    data_path = PROJECT_ROOT / "dataset"

    # Load the original datasets
    listings = pd.read_csv(
        data_path / "listings.csv.gz",
        compression="gzip"
    )

    reviews = pd.read_csv(
        data_path / "reviews.csv"
    )

    neighbourhoods = pd.read_csv(
        data_path / "neighbourhoods.csv"
    )

    # Return the three DataFrames
    return listings, reviews, neighbourhoods

