# Python&SQL Project - Albany Airbnb Market Analysis

**Author** Thai Vy Tran · University of Warsaw · Faculty of Economic Sciences  

**Instructor** Dr Ewa Weychert

What should a host in Albany, New York, use as a starting point for a nightly rate? This project compares asking prices across neighbourhoods and room types, then examines capacity, calendar availability and guest feedback. The analysis covers 500 listings and 30,251 review records across 15 wards.

**[Streamlit dashboard](https://albany-airbnb-market-analysis.streamlit.app/)**

The dashboard and standalone report use the same data and calculations.

## Run locally

Run the commands below in **VS Code’s integrated terminal**.

1. Extract the ZIP file if needed.
2. In VS Code, choose **File → Open Folder** and open the folder containing `App.py`, `run_analysis.py` and `requirements.txt`.
3. Choose **Terminal → New Terminal**. Use either **PowerShell** or **Git Bash** and run each command in order from the project folder.

### Set up the environment

Check that `python --version` reports **Python 3.12.x**. The commands use the virtual environment directly without activating it.

~~~sh
python --version
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe -m pip check
~~~

Internet access is needed to install packages and download the [source files](#fixed-data-release). The report and dashboard both prepare the data, verify the SQLite database and reuse valid local files. The project folder must be writable.

### Generate the report and run the tests

~~~sh
./.venv/Scripts/python.exe run_analysis.py
./.venv/Scripts/python.exe -m test.validate_dashboard
~~~

In VS Code, open `reports/analysis.md` and press **Ctrl+Shift+V** to preview the tables and 10 Matplotlib figures. The test suite should report `Ran 21 tests` followed by `OK`.

### Launch the dashboard

~~~sh
./.venv/Scripts/python.exe -m streamlit run App.py
~~~

Open the **Local URL** shown in the VS Code terminal. Press **Ctrl+C** in the terminal to stop the server. You can also launch the dashboard immediately after setup, before generating the report.

### Optional commands

| Task | Command in the VS Code terminal |
|---|---|
| Create or verify the database without generating figures | `./.venv/Scripts/python.exe run_analysis.py --db-only` |
| Rebuild the database and validate the replacement | `./.venv/Scripts/python.exe run_analysis.py --rebuild --db-only` |
| Run only the data and SQL tests | `./.venv/Scripts/python.exe -m unittest test.test_data test.test_sql` |

## Fixed data release

The project uses the [Inside Airbnb Albany release](https://insideairbnb.com/get-the-data/) dated **14 September 2026**. The detailed listings record **16 September** in `last_scraped`. Historical review dates span 1 July 2014 through 14 September 2026. September 2026 is incomplete.

| Direct download | Purpose |
|---|---|
| [listings.csv.gz](https://data.insideairbnb.com/united-states/ny/albany/2026-09-14/data/listings.csv.gz) | Detailed listing attributes, guest capacity, asking price, available days and rating |
| [reviews.csv](https://data.insideairbnb.com/united-states/ny/albany/2026-09-14/visualisations/reviews.csv) | One record per reported review with listing ID and date |
| [neighbourhoods.csv](https://data.insideairbnb.com/united-states/ny/albany/2026-09-14/visualisations/neighbourhoods.csv) | Lookup for Albany's wards |

The loader fetches only missing files into `dataset/`. It checks SHA-256 digests after decompression and line-ending normalization. If a download fails, put the original files from these links in `dataset/` under the exact names shown. Leave the listings file compressed. Move a damaged or mismatched file aside before retrying. Neither a newer snapshot nor similarly named summary listings will reproduce the results.

## Questions and findings

These findings describe the full release. Dashboard filters recalculate results for the selected listings.

| Research question | Evidence and interpretation |
|---|---|
| How do nightly prices vary across room types and wards? | The median regular price was **USD 167** for 327 entire homes or apartments and **USD 75** for 134 private rooms. Eighth Ward had a median of USD 270 across 11 regular prices, compared with USD 153 across 105 in Sixth Ward. Small samples and different room mixes complicate comparisons. |
| Is asking price related to availability? | Spearman's ρ was **−0.057** across 462 pairs, indicating little monotonic association. A host can block dates for reasons unrelated to bookings. Mean availability across all 500 listings was 251.64 days. |
| How do ratings differ, and when were reviews recorded? | Among 449 rated listings the mean was **4.74/5** and the median **4.87**. Private rooms averaged 4.82 across 125 rated listings, compared with 4.70 for 323 entire homes. **August 2026** had the most reviews, 742. The source gives one current rating per listing, so historical rating changes cannot be estimated. |
| Which property characteristics accompany higher asking prices? | Guest capacity had a positive association with price, **ρ = 0.723** across 462 pairs. Entire homes were also more expensive. Capacity, location and room type can vary together, so a causal price premium cannot be inferred. |

### Price rules and sample sizes

- Missing prices (33) and ratings (51) stay missing. All 51 unrated listings have zero reviews. Their availability remains in scope.
- Five prices of USD 11,680 exceed the full-market 99th percentile of USD 4,822.60, calculated by linear interpolation across the 467 observed prices. They remain flagged in the data. Excluding them reduces the mean from USD 292.59 to **USD 169.35**, while the median moves from USD 144 to **USD 143.25**. The median therefore gives a more stable comparison here. Asking prices can differ from amounts paid.
- Each room type needs five regular prices for a benchmark. From 80% through 120% of the room-type median, including both endpoints, a price is `Around typical`. For private rooms this spans USD 60–90. The six segments contain 140 below, 157 around and 164 above typical, one with insufficient data, 33 with missing prices and five with extreme prices. The only shared room lacks a reliable benchmark.
- Price relationships start from 462 regular prices. Spearman correlation uses average ranks for ties. The report's heatmap uses pairwise complete observations, with 418–462 pairs per coefficient. The project computes ranks with Pandas and correlation with NumPy, so SciPy is unnecessary.

## Dashboard and SQL

The sidebar selects wards and room types. Empty category selections include all categories. Optional rating and price filters require a recorded rating and a regular price respectively. All active filters apply together. Price benchmarks and the extreme-price threshold are fixed before filtering.

- **Market Overview** shows KPIs, price segments and the first ten matching listings.
- **Pricing Analysis** compares unflagged prices, shows the effect of extreme values and plots guest capacity against price.
- **Availability & Reviews** compares availability and ratings, displays the price–availability relationship and counts monthly reviews for the selected listing IDs.
- **SQL Business Insights** uses the same IDs in bound SQLite parameters. The three tabs answer different questions.

| SQL tab | Method and full-market example |
|---|---|
| Affordable Private Room Finder | Filter by maximum price, minimum rating and available days. `ROW_NUMBER()` ranks within each ward by ascending price, descending rating and ascending ID. At USD 100, 4.5 stars, 30 days and two results per ward, 20 rooms across 12 wards qualify for display. |
| Neighbourhood Performance | Aggregate reviews per listing, then use a left join so listings without reviews still count. This gives each listing equal weight in the mean regular price. Sixth Ward had the highest total activity with 8,787 reviews across 116 listings. |
| Review Activity Ranking | `DENSE_RANK()` compares unrounded historical reviews per matching listing. Second Ward leads with 119.00, while Sixth Ward ranks fifth at 75.75. The dashboard flags groups under ten listings. The report also applies `HAVING` before ranking, excluding Twelfth Ward with four listings. |

Older listings have had more time to accumulate reviews. Neither review counts nor calendar availability establish demand, bookings, occupancy or revenue.

### Database and validation

`neighbourhoods.neighbourhood` is the parent key for `listings.neighbourhood_cleansed`. Each `listings.id` can link to many `reviews.listing_id` values. Nine listing-date pairs occur twice. The summary cannot distinguish two reviews on the same day from repeated records, so every row receives a separate `review_id`. IDs remain 64-bit integers until converted to text for display in a browser.

Before reusing SQLite, the program compares its schema, integrity, foreign keys and stored values with the cleaned snapshot. It validates a replacement in a temporary directory on the same drive before switching files. Tests exercise failed builds, stale data with unchanged row counts, ties, precise IDs and independent Pandas calculations. Streamlit AppTest checks the visible results of navigation, filtering, resetting and searches, including empty selections.

## Project files

For a first read, follow the questions above into `reports/analysis.md` after running the analysis. To trace a result, start with the loader and cleaning steps, then read the business rules, analysis and SQL functions, followed by the charts and `App.py`.

| Path | Responsibility |
|---|---|
| `App.py` | Streamlit controls and presentation |
| `run_analysis.py` | Command-line database setup and standalone report |
| `src/data_loader.py`, `src/data_cleaning.py` | Download, verify, parse, flag and check relationships |
| `src/business_logic.py` | Room-type price benchmarks and classification |
| `src/analysis.py`, `src/visualizations.py` | Shared selections, summary statistics and Matplotlib figures |
| `src/database.py`, `src/sql_analysis.py` | SQLite schema, safe rebuild and filtered queries |
| `test/test_data.py`, `test/test_sql.py`, `test/validate_dashboard.py` | Snapshot, database and UI tests |
| `src/__init__.py`, `test/__init__.py` | Python package markers |
| `requirements.txt`, `.streamlit/config.toml`, `.gitignore` | Tested package versions, dashboard theme and exclusions |

For Streamlit Community Cloud, use `App.py` at the repository root with Python 3.12 and the listed requirements. The host needs write access to the project cache and access to the three fixed URLs on a fresh instance. Generated files under `dataset/` and `reports/` are excluded from the source archive.


Thank you for reading!