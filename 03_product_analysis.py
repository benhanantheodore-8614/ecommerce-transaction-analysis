"""
03_product_analysis.py
----------------------
Objective 3: Product Analysis.

Examines the structure of the product portfolio: which items generate revenue,
how sharply that revenue is concentrated, and how the catalogue is distributed
across price points and geographies.

This script answers Research Question 2 ("Do a small number of products generate
most of the revenue, consistent with Pareto-type patterns?") using three
complementary measures:

    * a Pareto curve, which reads off the share of the catalogue needed to
      reach any given share of revenue;
    * the Gini coefficient, a single-number summary of concentration derived
      from the Lorenz curve;
    * a rank-size plot on logarithmic axes, which reveals whether the
      distribution follows a power law.

Figures produced (numbered as they appear in Chapter 4):
    figure_4_1_top_products_revenue
    figure_4_2_top_products_units
    figure_4_3_pareto_curve
    figure_4_4_lorenz_curve
    figure_4_5_rank_size_loglog
    figure_4_6_price_distribution
    figure_4_7_revenue_by_country
    figure_4_8_order_value_distribution

Usage:  python 03_product_analysis.py
"""

import sys

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

from config import (
    ACCENT,
    CLEAN_PARQUET,
    FIGSIZE_FULL,
    FIGSIZE_HALF,
    FIGSIZE_WIDE,
    NEUTRAL,
    PALETTE,
    apply_plot_style,
    save_figure,
    save_table,
)

TOP_N = 15          # products shown in the ranked bar charts
LABEL_WIDTH = 34    # characters before a product description is truncated


def load_clean() -> pd.DataFrame:
    if not CLEAN_PARQUET.exists():
        sys.exit("ERROR: run 01_data_cleaning.py first.")
    df = pd.read_parquet(CLEAN_PARQUET)
    print(f"Loaded {len(df):,} cleaned transaction lines")
    return df


def shorten(text: str, width: int = LABEL_WIDTH) -> str:
    """Truncate a product description so axis labels stay readable."""
    text = str(text).title()
    return text if len(text) <= width else text[: width - 1] + "…"


# ---------------------------------------------------------------------------
# Product-level aggregation
# ---------------------------------------------------------------------------

def build_product_table(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate the transaction lines to one row per product.

    The resulting frame is the basis for every figure in this script and is
    also exported for use in the dashboard.
    """
    products = (
        df.groupby("StockCode")
        .agg(
            Description=("Description", "first"),
            Revenue=("TotalPrice", "sum"),
            Units=("Quantity", "sum"),
            Orders=("Invoice", "nunique"),
            Customers=("CustomerID", "nunique"),
            MeanPrice=("Price", "mean"),
        )
        .reset_index()
    )

    products["Revenue"] = products["Revenue"].round(2)
    products["MeanPrice"] = products["MeanPrice"].round(2)

    # Revenue per order indicates whether an item is typically bought alone or
    # as part of a larger basket.
    products["RevenuePerOrder"] = (
        products["Revenue"] / products["Orders"]
    ).round(2)

    products = products.sort_values("Revenue", ascending=False).reset_index(drop=True)
    products["RevenueRank"] = np.arange(1, len(products) + 1)
    products["RevenueShare"] = products["Revenue"] / products["Revenue"].sum()
    products["CumulativeRevenueShare"] = products["RevenueShare"].cumsum()
    products["CumulativeProductShare"] = products["RevenueRank"] / len(products)

    save_table(products, "product_summary_full")
    save_table(
        products.head(25)[
            ["RevenueRank", "StockCode", "Description", "Units",
             "Orders", "Customers", "MeanPrice", "Revenue"]
        ],
        "table_4_7_top25_products_revenue",
    )
    print(f"  {len(products):,} distinct products aggregated")
    return products


# ---------------------------------------------------------------------------
# Concentration measures
# ---------------------------------------------------------------------------

def gini_coefficient(values: np.ndarray) -> float:
    """Return the Gini coefficient of *values*.

    0 indicates perfectly even revenue across products; 1 indicates that a
    single product accounts for all revenue.  Computed from the sorted values
    using the standard covariance-free formulation.
    """
    sorted_values = np.sort(np.asarray(values, dtype=float))
    n = sorted_values.size
    index = np.arange(1, n + 1)
    return float(
        (2 * np.sum(index * sorted_values)) / (n * np.sum(sorted_values))
        - (n + 1) / n
    )


def concentration_report(products: pd.DataFrame) -> pd.DataFrame:
    """Quantify revenue concentration, reported as Table 4.10 of the thesis."""
    total_products = len(products)
    rows = []

    # How much revenue do the top x% of products account for?
    for share in (0.01, 0.05, 0.10, 0.20, 0.50):
        count = max(1, int(round(total_products * share)))
        revenue_share = products.head(count)["RevenueShare"].sum() * 100
        rows.append(
            {
                "Measure": f"Revenue from top {share:.0%} of products",
                "Products": count,
                "Value": f"{revenue_share:.2f}%",
            }
        )

    # And conversely: how many products are needed to reach x% of revenue?
    for threshold in (0.50, 0.80, 0.90):
        reached = products[products["CumulativeRevenueShare"] >= threshold]
        count = int(reached.iloc[0]["RevenueRank"]) if not reached.empty else total_products
        rows.append(
            {
                "Measure": f"Products needed for {threshold:.0%} of revenue",
                "Products": count,
                "Value": f"{count / total_products * 100:.2f}% of catalogue",
            }
        )

    gini = gini_coefficient(products["Revenue"].values)
    rows.append(
        {"Measure": "Gini coefficient of product revenue",
         "Products": total_products, "Value": f"{gini:.4f}"}
    )

    # Products that sold in only a single order are effectively dormant stock.
    single_order = int((products["Orders"] == 1).sum())
    rows.append(
        {"Measure": "Products appearing in only one order",
         "Products": single_order,
         "Value": f"{single_order / total_products * 100:.2f}% of catalogue"}
    )

    report = pd.DataFrame(rows)
    save_table(report, "table_4_8_concentration_measures")

    print("\nRevenue concentration")
    print("-" * 68)
    print(report.to_string(index=False))
    return report


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------

def plot_top_products_revenue(products: pd.DataFrame) -> None:
    top = products.head(TOP_N).iloc[::-1]  # reverse so the largest sits on top

    fig, ax = plt.subplots(figsize=FIGSIZE_FULL)
    bars = ax.barh(
        [shorten(d) for d in top["Description"]],
        top["Revenue"] / 1000,
        color=PALETTE[0],
        edgecolor="white",
    )
    # Emphasise the single largest earner.
    bars[-1].set_color(ACCENT)

    ax.set_xlabel("Revenue (£ thousands)")
    ax.set_ylabel("")
    ax.set_title(f"Top {TOP_N} products by total revenue")
    ax.xaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))

    for bar, value in zip(bars, top["Revenue"]):
        ax.text(
            bar.get_width() * 1.01,
            bar.get_y() + bar.get_height() / 2,
            f"£{value/1000:,.0f}k",
            va="center",
            fontsize=9,
            color="#333333",
        )

    ax.set_xlim(0, top["Revenue"].max() / 1000 * 1.14)
    save_figure(fig, "figure_4_1_top_products_revenue")


def plot_top_products_units(products: pd.DataFrame) -> None:
    top = products.nlargest(TOP_N, "Units").iloc[::-1]

    fig, ax = plt.subplots(figsize=FIGSIZE_FULL)
    bars = ax.barh(
        [shorten(d) for d in top["Description"]],
        top["Units"] / 1000,
        color=PALETTE[2],
        edgecolor="white",
    )
    bars[-1].set_color(ACCENT)

    ax.set_xlabel("Units sold (thousands)")
    ax.set_title(f"Top {TOP_N} products by units sold")

    for bar, value in zip(bars, top["Units"]):
        ax.text(
            bar.get_width() * 1.01,
            bar.get_y() + bar.get_height() / 2,
            f"{value/1000:,.1f}k",
            va="center",
            fontsize=9,
            color="#333333",
        )

    ax.set_xlim(0, top["Units"].max() / 1000 * 1.14)
    save_figure(fig, "figure_4_2_top_products_units")


def plot_pareto_curve(products: pd.DataFrame) -> None:
    """Cumulative revenue against cumulative share of the catalogue."""
    x = products["CumulativeProductShare"] * 100
    y = products["CumulativeRevenueShare"] * 100

    fig, ax = plt.subplots(figsize=FIGSIZE_HALF)
    ax.plot(x, y, color=PALETTE[0], linewidth=2.2, label="Observed cumulative revenue")
    ax.plot([0, 100], [0, 100], color=NEUTRAL, linestyle=":", linewidth=1.4,
            label="Perfectly even distribution")

    # Mark the point at which 80% of revenue has been accumulated.
    reached = products[products["CumulativeRevenueShare"] >= 0.80]
    if not reached.empty:
        marker = reached.iloc[0]
        px = marker["CumulativeProductShare"] * 100
        ax.axhline(80, color=ACCENT, linestyle="--", linewidth=1.2)
        ax.axvline(px, color=ACCENT, linestyle="--", linewidth=1.2)
        ax.plot(px, 80, "o", color=ACCENT, markersize=8, zorder=5)
        ax.annotate(
            f"{px:.1f}% of products\ngenerate 80% of revenue",
            xy=(px, 80),
            xytext=(px + 12, 55),
            fontsize=10,
            color=ACCENT,
            arrowprops=dict(arrowstyle="->", color=ACCENT, linewidth=1.2),
        )

    ax.set_xlabel("Cumulative share of products, ranked by revenue (%)")
    ax.set_ylabel("Cumulative share of revenue (%)")
    ax.set_title("Pareto curve of product revenue concentration")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100.5)
    ax.legend(loc="lower right")
    save_figure(fig, "figure_4_3_pareto_curve")


def plot_lorenz_curve(products: pd.DataFrame) -> None:
    """Lorenz curve with the Gini coefficient shaded."""
    revenue = np.sort(products["Revenue"].values)          # ascending
    cumulative = np.insert(np.cumsum(revenue) / revenue.sum(), 0, 0) * 100
    population = np.linspace(0, 100, cumulative.size)
    gini = gini_coefficient(products["Revenue"].values)

    fig, ax = plt.subplots(figsize=FIGSIZE_HALF)
    ax.plot(population, cumulative, color=PALETTE[0], linewidth=2.2,
            label="Lorenz curve")
    ax.plot([0, 100], [0, 100], color=NEUTRAL, linestyle=":", linewidth=1.4,
            label="Line of equality")
    ax.fill_between(population, cumulative, population, color=PALETTE[0], alpha=0.18)

    ax.text(
        52, 26,
        f"Gini = {gini:.3f}",
        fontsize=13,
        fontweight="bold",
        color=PALETTE[0],
        bbox=dict(boxstyle="round,pad=0.45", facecolor="white",
                  edgecolor=PALETTE[0], alpha=0.9),
    )

    ax.set_xlabel("Cumulative share of products, ranked from lowest revenue (%)")
    ax.set_ylabel("Cumulative share of revenue (%)")
    ax.set_title("Lorenz curve of revenue distribution across the product catalogue")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.legend(loc="upper left")
    save_figure(fig, "figure_4_4_lorenz_curve")


def plot_rank_size(products: pd.DataFrame) -> None:
    """Rank-size plot on log-log axes, with a fitted power law."""
    positive = products[products["Revenue"] > 0]
    rank = positive["RevenueRank"].values
    revenue = positive["Revenue"].values

    # A straight line on log-log axes indicates a power-law relationship of the
    # form revenue = a * rank^b.  The exponent b is estimated by least squares.
    log_rank, log_revenue = np.log10(rank), np.log10(revenue)
    slope, intercept = np.polyfit(log_rank, log_revenue, 1)
    fitted = 10 ** (intercept + slope * log_rank)
    r_squared = float(np.corrcoef(log_rank, log_revenue)[0, 1] ** 2)

    fig, ax = plt.subplots(figsize=FIGSIZE_HALF)
    ax.scatter(rank, revenue, s=6, color=PALETTE[0], alpha=0.35,
               edgecolors="none", label="Products")
    ax.plot(rank, fitted, color=ACCENT, linewidth=2,
            label=f"Power-law fit: slope = {slope:.2f},  $R^2$ = {r_squared:.3f}")

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Product revenue rank (log scale)")
    ax.set_ylabel("Revenue, £ (log scale)")
    ax.set_title("Rank-size distribution of product revenue")
    ax.legend(loc="upper right")
    save_figure(fig, "figure_4_5_rank_size_loglog")

    save_table(
        pd.DataFrame(
            [{"Power-law slope": round(slope, 4),
              "Intercept (log10)": round(intercept, 4),
              "R-squared": round(r_squared, 4),
              "Products": len(positive)}]
        ),
        "table_4_9_power_law_fit",
    )


def plot_price_distribution(df: pd.DataFrame) -> None:
    """Distribution of unit prices, plotted on a logarithmic axis."""
    prices = df["Price"][df["Price"] > 0]

    fig, (ax_hist, ax_box) = plt.subplots(
        2, 1, figsize=FIGSIZE_HALF, sharex=True,
        gridspec_kw={"height_ratios": [4, 1], "hspace": 0.08},
    )

    bins = np.logspace(np.log10(prices.min()), np.log10(prices.quantile(0.9999)), 60)
    ax_hist.hist(prices, bins=bins, color=PALETTE[0], edgecolor="white", linewidth=0.4)
    ax_hist.set_xscale("log")
    ax_hist.set_ylabel("Number of transaction lines")
    ax_hist.set_title("Distribution of unit prices")

    median = prices.median()
    ax_hist.axvline(median, color=ACCENT, linestyle="--", linewidth=1.5)
    ax_hist.text(median * 1.1, ax_hist.get_ylim()[1] * 0.86,
                 f"Median £{median:.2f}", color=ACCENT, fontsize=10)

    ax_box.boxplot(prices, vert=False, widths=0.55, showfliers=False,
                   patch_artist=True,
                   boxprops=dict(facecolor=PALETTE[0], alpha=0.55),
                   medianprops=dict(color=ACCENT, linewidth=2))
    ax_box.set_xlabel("Unit price, £ (log scale)")
    ax_box.set_yticks([])
    ax_box.grid(axis="y", visible=False)

    save_figure(fig, "figure_4_6_price_distribution")

    stats = prices.describe(percentiles=[0.05, 0.25, 0.5, 0.75, 0.95, 0.99])
    save_table(
        stats.round(2).rename("Unit price (£)").reset_index().rename(
            columns={"index": "Statistic"}),
        "table_4_10_price_statistics",
    )


def plot_revenue_by_country(df: pd.DataFrame) -> None:
    """Revenue by country, with the dominant domestic market split out."""
    country = (
        df.groupby("Country")
        .agg(Revenue=("TotalPrice", "sum"),
             Customers=("CustomerID", "nunique"),
             Orders=("Invoice", "nunique"))
        .sort_values("Revenue", ascending=False)
    )
    country["RevenueShare"] = country["Revenue"] / country["Revenue"].sum() * 100
    save_table(country.round(2).reset_index(), "table_4_11_revenue_by_country")

    fig, (ax_left, ax_right) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    # Left: domestic versus export, the headline geographic split.
    uk_revenue = country.loc["United Kingdom", "Revenue"] if "United Kingdom" in country.index else 0
    other_revenue = country["Revenue"].sum() - uk_revenue
    ax_left.pie(
        [uk_revenue, other_revenue],
        labels=["United Kingdom", "All other countries"],
        colors=[PALETTE[0], PALETTE[1]],
        autopct="%1.1f%%",
        startangle=90,
        wedgeprops=dict(edgecolor="white", linewidth=2),
        textprops=dict(fontsize=11),
    )
    ax_left.set_title("Revenue share: domestic vs export")

    # Right: the leading export markets, which the pie chart collapses.
    export = country.drop(index="United Kingdom", errors="ignore").head(10).iloc[::-1]
    ax_right.barh(export.index, export["Revenue"] / 1000, color=PALETTE[2],
                  edgecolor="white")
    ax_right.set_xlabel("Revenue (£ thousands)")
    ax_right.set_title("Top 10 export markets by revenue")
    ax_right.xaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))

    save_figure(fig, "figure_4_7_revenue_by_country")


def plot_order_value_distribution(df: pd.DataFrame) -> None:
    """Distribution of invoice totals, and the revenue each value band supplies."""
    invoices = df.groupby("Invoice")["TotalPrice"].sum()

    fig, (ax_hist, ax_band) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    trimmed = invoices[invoices <= invoices.quantile(0.99)]
    ax_hist.hist(trimmed, bins=60, color=PALETTE[0], edgecolor="white", linewidth=0.4)
    ax_hist.axvline(invoices.median(), color=ACCENT, linestyle="--", linewidth=1.5,
                    label=f"Median £{invoices.median():,.0f}")
    ax_hist.axvline(invoices.mean(), color=PALETTE[4], linestyle="-.", linewidth=1.5,
                    label=f"Mean £{invoices.mean():,.0f}")
    ax_hist.set_xlabel("Invoice value, £ (99th percentile trimmed)")
    ax_hist.set_ylabel("Number of invoices")
    ax_hist.set_title("Distribution of invoice values")
    ax_hist.legend()

    bands = pd.cut(
        invoices,
        bins=[0, 50, 100, 250, 500, 1000, np.inf],
        labels=["<50", "50-100", "100-250", "250-500", "500-1k", "1k+"],
    )
    band_summary = invoices.groupby(bands, observed=False).agg(["count", "sum"])
    band_summary["revenue_share"] = (
        band_summary["sum"] / band_summary["sum"].sum() * 100
    )
    band_summary["order_share"] = (
        band_summary["count"] / band_summary["count"].sum() * 100
    )

    positions = np.arange(len(band_summary))
    width = 0.38
    ax_band.bar(positions - width / 2, band_summary["order_share"], width,
                label="% of orders", color=PALETTE[0], edgecolor="white")
    ax_band.bar(positions + width / 2, band_summary["revenue_share"], width,
                label="% of revenue", color=PALETTE[1], edgecolor="white")
    ax_band.set_xticks(positions)
    ax_band.set_xticklabels(band_summary.index, rotation=0)
    ax_band.set_xlabel("Invoice value band (£)")
    ax_band.set_ylabel("Share (%)")
    ax_band.set_title("Orders and revenue by invoice value band")
    ax_band.legend()

    save_figure(fig, "figure_4_8_order_value_distribution")

    band_out = band_summary.reset_index()
    band_out.columns = ["Value band (£)", "Orders", "Revenue (£)",
                        "% of revenue", "% of orders"]
    save_table(band_out.round(2), "table_4_12_order_value_bands")


def main() -> None:
    print("=" * 70)
    print("STEP 03 - PRODUCT ANALYSIS")
    print("=" * 70)
    apply_plot_style()

    df = load_clean()
    products = build_product_table(df)
    concentration_report(products)

    print("\nGenerating figures ...")
    plot_top_products_revenue(products)
    plot_top_products_units(products)
    plot_pareto_curve(products)
    plot_lorenz_curve(products)
    plot_rank_size(products)
    plot_price_distribution(df)
    plot_revenue_by_country(df)
    plot_order_value_distribution(df)

    print("\nStep 03 complete.")


if __name__ == "__main__":
    main()
