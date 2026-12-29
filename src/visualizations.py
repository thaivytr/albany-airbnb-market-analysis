"""Matplotlib figures shared by the standalone report and Streamlit."""

import matplotlib.dates as mdates
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
import numpy as np

from . import analysis as market

INK = "#18364A"
TEAL = "#08776E"
RUST = "#BA5026"
GREY = "#627A88"
ROOM_COLOURS = {"Entire home/apt": TEAL, "Private room": "#385DA4", "Shared room": RUST}


def canvas(title, xlabel, ylabel="", size=(9, 4), grid="y"):
    fig = Figure(figsize=size, layout="constrained")
    ax = fig.subplots()
    ax.set_title(title, loc="left", fontsize=14, fontweight="bold", color=INK, pad=15)
    ax.set_xlabel(xlabel, color=INK, labelpad=8)
    ax.set_ylabel(ylabel, color=INK, labelpad=8)
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=6, colors=INK)
    ax.set_axisbelow(True)
    ax.grid(axis=grid, color="#E1EAEB")
    return fig, ax


def horizontal(title, labels, values, colours, fmt, xlabel="", width=8):
    size = (width, max(2.2, 1.15 + 0.35 * len(values)))
    fig, ax = canvas(title, xlabel, size=size, grid="x")
    bars = ax.barh(labels, values, color=colours, height=0.62)
    ax.invert_yaxis()
    ax.bar_label(bars, labels=[fmt.format(x) for x in values], padding=5, color=INK)
    ax.set_xlim(0, max(1, max(values)) * 1.24)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
    return fig


def plot_segments(listings):
    counts = market.segment_counts(listings)
    return horizontal("Price segments by listing",
                      counts.index, counts, ["#3967A0", TEAL, INK, GREY, GREY, RUST],
                      "{:,}", "Listings", width=6.1)


def plot_price_distribution(listings):
    prices = market.regular(listings).price
    fig, ax = canvas(f"Regular nightly prices   ·   n = {len(prices):,}",
                     "Nightly price (USD)", "Listings", size=(5.4, 3.6))
    bins = max(1, min(32, int(1.5 * np.sqrt(len(prices)))))
    ax.hist(prices, bins=bins, color=TEAL, edgecolor="white", linewidth=1)
    # Keep the legend clear of the tallest bar, even for a single price.
    ax.margins(y=0.20)
    ax.axvline(prices.median(), ymax=0.85, color=RUST, linewidth=2, linestyle="--",
               label=f"Median  USD {prices.median():,.2f}")
    ax.legend(frameon=False, loc="upper right")
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
    return fig


def plot_neighbourhood_prices(listings):
    prices = market.by_ward(listings)
    labels = [f"{name.title()}  ({n})" for name, n in zip(prices.index, prices.listings)]
    return horizontal("Median nightly price by neighbourhood", labels, prices["median"],
                      np.where(prices.listings < 5, RUST, TEAL), "${:,.2f}",
                      "USD per night    ·    Regular listing counts in parentheses", width=9)


def plot_ranking(results):
    labels = [f"{ward.title()}  ({n})" for ward, n in
              zip(results.neighbourhood, results.total_listings)]
    return horizontal("Review records per listing", labels, results.reviews_per_listing,
                      np.where(results.total_listings < 10, RUST, TEAL), "{:.2f}",
                      "Historical reviews per listing    ·    Listing counts in parentheses", width=9)


def plot_relationship(pairs, feature, rho):
    label = {"accommodates": "Guest capacity", "availability_365": "Available days"}[feature]
    fig, ax = canvas(f"Price and {label.lower()}   ·   n = {len(pairs):,}",
                     label, "Nightly price (USD)", size=(5.9, 4.2))
    for room, group in pairs.groupby("room_type"):
        ax.scatter(group[feature], group.price, color=ROOM_COLOURS[room],
                   alpha=0.6, s=24, linewidths=0, label=room)
    ax.legend(frameon=False, loc="upper left", ncols=3, borderaxespad=0, columnspacing=0.7,
              title=f"Spearman ρ = {rho:.3f}" if np.isfinite(rho) else "ρ undefined",
              fontsize=9, title_fontsize=10)
    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_ylim(bottom=0, top=pairs.price.max() * 1.32)
    return fig


def plot_room_comparison(listings, feature):
    is_rating = feature == "review_scores_rating"
    measure = "Guest ratings" if is_rating else "Available days"
    fig, ax = canvas(f"{measure} by room type", "Rating out of 5" if is_rating else "Days out of 365",
                     size=(5.3, 3.2), grid="x")
    labels = []
    for room, data in listings.dropna(subset=[feature]).groupby("room_type"):
        values = data[feature]
        colour = ROOM_COLOURS[room]
        labels.append(f"{room}\n(n = {len(values)})")
        if values.nunique() == 1:
            ax.scatter(values.iloc[0], len(labels), color=colour, s=35)
        else:
            ax.boxplot(values, positions=[len(labels)], orientation="horizontal",
                       widths=0.48, patch_artist=True, manage_ticks=False,
                       boxprops={"facecolor": colour, "edgecolor": colour, "alpha": 0.85},
                       medianprops={"color": "white", "linewidth": 2},
                       flierprops={"marker": "o", "markersize": 3, "markeredgecolor": colour})
    ax.set_yticks(range(1, len(labels) + 1), labels)
    ax.set_ylim(len(labels) + 0.6, 0.4)
    ax.set_xlim((0.93, 5.07) if is_rating else (-5, 370))
    return fig


def plot_review_trend(months):
    fig, ax = canvas("Recorded reviews by month", "Month", "Reviews", size=(5.9, 4.2))
    ax.plot(months.index, months, color=TEAL, linewidth=1.8, marker="o" if len(months) < 20 else None)
    ax.fill_between(months.index, months, color=TEAL, alpha=0.10)
    last = market.RELEASE_DATE.replace(day=1)
    if last in months.index:
        ax.scatter(last, months.loc[last], color=RUST, zorder=3, label=f"{last:%b %Y} (partial)")
        ax.legend(frameon=False, loc="upper left")
    if len(months) == 1:
        ax.set_xticks(months.index, [months.index[0].strftime("%b %Y")])
    else:
        locator = mdates.AutoDateLocator(minticks=3, maxticks=6)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_ylim(0, months.max() * 1.15)
    return fig


def plot_correlation_heatmap(listings):
    matrix = market.price_correlations(listings)
    names = ["Price", "Capacity", "Availability", "Min. nights", "Reviews", "Rating"]
    fig = Figure(figsize=(8, 5.8), layout="constrained")
    ax = fig.subplots()
    ax.set_title(f"Spearman correlations   ·   {len(market.regular(listings))} regular listings",
                 color=INK, fontsize=14, loc="left", pad=16, fontweight="bold")
    image = ax.imshow(matrix, cmap="BrBG", vmin=-1, vmax=1)
    ax.set_xticks(range(len(names)), names, rotation=35, ha="right")
    ax.set_yticks(range(len(names)), names)
    for (row, col), value in np.ndenumerate(matrix.to_numpy()):
        ax.text(col, row, f"{value:.2f}" if np.isfinite(value) else "—", ha="center",
                va="center", color="white" if abs(value) >= 0.55 else INK)
    fig.colorbar(image, ax=ax, shrink=0.8)
    return fig
