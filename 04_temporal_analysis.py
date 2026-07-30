"""
04_temporal_analysis.py
-----------------------
Objective 4: Temporal Analysis.

Examines how sales vary across every meaningful time dimension: hour of day,
day of week, month of year, and across the full two-year span of the dataset.
Classical seasonal decomposition is then applied to separate the underlying
trend from the repeating weekly cycle.

This script answers Research Question 3 ("What temporal patterns exist in the
sales data?").

An important caveat handled throughout: the dataset terminates on 9 December
2011, so the final calendar month is incomplete.  Any figure or statistic that
would be distorted by comparing a nine-day month against full months either
excludes December 2011 or flags it explicitly.

Figures produced:
    figure_4_9_daily_revenue_series
    figure_4_10_monthly_revenue
    figure_4_11_seasonal_decomposition
    figure_4_12_revenue_by_weekday
    figure_4_13_revenue_by_hour
    figure_4_14_weekday_hour_heatmap
    figure_4_15_monthly_seasonal_index
    figure_4_16_new_vs_returning

Usage:  python 04_temporal_analysis.py
"""

import sys

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
from statsmodels.tsa.seasonal import seasonal_decompose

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

# The last month of the dataset covers only nine trading days.
INCOMPLETE_MONTH = "2011-12"

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday",
             "Friday", "Saturday", "Sunday"]

MONTH_ORDER = ["January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November", "December"]

# Period of the seasonal component in the daily decomposition.  Seven days
# captures the weekly trading rhythm, which is the dominant short-term cycle.
WEEKLY_PERIOD = 7


def load_clean() -> pd.DataFrame:
    if not CLEAN_PARQUET.exists():
        sys.exit("ERROR: run 01_data_cleaning.py first.")
    df = pd.read_parquet(CLEAN_PARQUET)
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    df["Date"] = pd.to_datetime(df["Date"])
    print(f"Loaded {len(df):,} cleaned transaction lines")
    return df


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------

def daily_series(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate to one row per calendar day.

    Days on which the retailer did not trade are inserted with zero revenue so
    that the series has a regular daily frequency, which the decomposition
    requires.
    """
    daily = (
        df.groupby("Date")
        .agg(Revenue=("TotalPrice", "sum"),
             Orders=("Invoice", "nunique"),
             Units=("Quantity", "sum"),
             Customers=("CustomerID", "nunique"))
        .sort_index()
    )

    full_index = pd.date_range(daily.index.min(), daily.index.max(), freq="D")
    non_trading = len(full_index) - len(daily)
    daily = daily.reindex(full_index, fill_value=0)
    daily.index.name = "Date"

    print(f"  {len(daily):,} calendar days "
          f"({non_trading:,} with no trading activity)")
    save_table(daily.round(2).reset_index(), "daily_revenue_series")
    return daily


def monthly_series(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate to one row per calendar month."""
    monthly = (
        df.groupby("YearMonth")
        .agg(Revenue=("TotalPrice", "sum"),
             Orders=("Invoice", "nunique"),
             Units=("Quantity", "sum"),
             Customers=("CustomerID", "nunique"))
        .sort_index()
    )
    monthly["MeanOrderValue"] = (monthly["Revenue"] / monthly["Orders"]).round(2)
    monthly["IsComplete"] = monthly.index != INCOMPLETE_MONTH
    save_table(monthly.round(2).reset_index(), "table_4_13_monthly_summary")
    return monthly


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------

def plot_daily_series(daily: pd.DataFrame) -> None:
    """Daily revenue with 7-day and 30-day rolling means overlaid.

    The raw daily series is extremely noisy, so the rolling means are what make
    the underlying level and its movement legible.
    """
    fig, ax = plt.subplots(figsize=FIGSIZE_WIDE)

    ax.plot(daily.index, daily["Revenue"] / 1000, color=NEUTRAL, linewidth=0.6,
            alpha=0.55, label="Daily revenue")
    ax.plot(daily.index, daily["Revenue"].rolling(7, center=True).mean() / 1000,
            color=PALETTE[0], linewidth=1.8, label="7-day rolling mean")
    ax.plot(daily.index, daily["Revenue"].rolling(30, center=True).mean() / 1000,
            color=ACCENT, linewidth=2.4, label="30-day rolling mean")

    # Highlight the two pre-Christmas trading peaks.
    for year in (2010, 2011):
        ax.axvspan(pd.Timestamp(f"{year-1}-11-01"), pd.Timestamp(f"{year-1}-12-31"),
                   color=PALETTE[1], alpha=0.10, zorder=0)
    ax.axvspan(pd.Timestamp("2011-11-01"), pd.Timestamp("2011-12-09"),
               color=PALETTE[1], alpha=0.10, zorder=0)

    ax.set_xlabel("Date")
    ax.set_ylabel("Revenue (£ thousands)")
    ax.set_title("Daily revenue, December 2009 to December 2011")
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    ax.legend(loc="upper left", ncol=3)
    ax.set_ylim(bottom=0)

    save_figure(fig, "figure_4_9_daily_revenue_series")


def plot_monthly_revenue(monthly: pd.DataFrame) -> None:
    """Monthly revenue, with the incomplete final month shaded differently."""
    fig, ax = plt.subplots(figsize=FIGSIZE_WIDE)

    colours = [PALETTE[0] if complete else NEUTRAL
               for complete in monthly["IsComplete"]]
    bars = ax.bar(range(len(monthly)), monthly["Revenue"] / 1000,
                  color=colours, edgecolor="white")

    ax.set_xticks(range(len(monthly)))
    ax.set_xticklabels(monthly.index, rotation=60, ha="right", fontsize=9)
    ax.set_xlabel("Month")
    ax.set_ylabel("Revenue (£ thousands)")
    ax.set_title("Monthly revenue")
    ax.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))

    peak_position = int(np.argmax(monthly["Revenue"].values))
    bars[peak_position].set_color(ACCENT)
    ax.annotate(
        f"Peak: {monthly.index[peak_position]}\n"
        f"£{monthly['Revenue'].iloc[peak_position]/1000:,.0f}k",
        xy=(peak_position, monthly["Revenue"].iloc[peak_position] / 1000),
        xytext=(peak_position - 6.5, monthly["Revenue"].max() / 1000 * 0.94),
        fontsize=10, color=ACCENT,
        arrowprops=dict(arrowstyle="->", color=ACCENT),
    )

    ax.text(
        len(monthly) - 1, monthly["Revenue"].iloc[-1] / 1000 + 30,
        "incomplete\nmonth", ha="center", fontsize=8.5, color=NEUTRAL, style="italic",
    )

    save_figure(fig, "figure_4_10_monthly_revenue")


def plot_decomposition(daily: pd.DataFrame) -> None:
    """Classical multiplicative-style additive decomposition of daily revenue.

    An additive model is used because the residual variance does not scale
    proportionally with the level once non-trading days are included as zeros.
    """
    series = daily["Revenue"]
    result = seasonal_decompose(series, model="additive", period=WEEKLY_PERIOD,
                                extrapolate_trend="freq")

    fig, axes = plt.subplots(4, 1, figsize=(11, 10), sharex=True)
    components = [
        (result.observed / 1000, "Observed", PALETTE[7]),
        (result.trend / 1000, "Trend", ACCENT),
        (result.seasonal / 1000, "Seasonal (7-day cycle)", PALETTE[2]),
        (result.resid / 1000, "Residual", PALETTE[4]),
    ]

    for ax, (values, label, colour) in zip(axes, components):
        linewidth = 0.7 if label in ("Observed", "Residual") else 2.0
        ax.plot(values.index, values, color=colour, linewidth=linewidth)
        ax.set_ylabel(f"{label}\n(£000s)", fontsize=10)
        ax.axhline(0, color=NEUTRAL, linewidth=0.6, linestyle=":")

    axes[0].set_title("Seasonal decomposition of the daily revenue series "
                      "(additive model, 7-day period)")
    axes[-1].set_xlabel("Date")
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator(interval=3))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    plt.setp(axes[-1].xaxis.get_majorticklabels(), rotation=45, ha="right")

    save_figure(fig, "figure_4_11_seasonal_decomposition")

    # Quantify how much of the total variance each component explains.  This is
    # the number quoted in Section 5.3 of the thesis.
    variances = {
        "Trend": float(np.nanvar(result.trend)),
        "Seasonal": float(np.nanvar(result.seasonal)),
        "Residual": float(np.nanvar(result.resid)),
    }
    total = sum(variances.values())
    strength = pd.DataFrame(
        [{"Component": name,
          "Variance": round(value, 2),
          "% of decomposed variance": round(value / total * 100, 2)}
         for name, value in variances.items()]
    )
    save_table(strength, "table_4_14_decomposition_variance")

    print("\nDecomposition component strength")
    print("-" * 52)
    print(strength.to_string(index=False))


def plot_revenue_by_weekday(df: pd.DataFrame) -> None:
    """Revenue and mean order value by day of week."""
    weekday = (
        df.groupby("DayName", observed=True)
        .agg(Revenue=("TotalPrice", "sum"),
             Orders=("Invoice", "nunique"))
        .reindex([d for d in DAY_ORDER])
        .dropna(how="all")
    )
    weekday["MeanOrderValue"] = weekday["Revenue"] / weekday["Orders"]
    weekday["RevenueShare"] = weekday["Revenue"] / weekday["Revenue"].sum() * 100
    save_table(weekday.round(2).reset_index(), "table_4_15_revenue_by_weekday")

    fig, (ax_rev, ax_aov) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    peak_day = weekday["Revenue"].idxmax()
    colours = [ACCENT if day == peak_day else PALETTE[0] for day in weekday.index]
    ax_rev.bar(weekday.index, weekday["Revenue"] / 1000, color=colours,
               edgecolor="white")
    ax_rev.set_ylabel("Revenue (£ thousands)")
    ax_rev.set_title("Total revenue by day of week")
    ax_rev.tick_params(axis="x", rotation=45)
    for label in ax_rev.get_xticklabels():
        label.set_ha("right")

    ax_aov.bar(weekday.index, weekday["MeanOrderValue"], color=PALETTE[2],
               edgecolor="white")
    ax_aov.axhline(df.groupby("Invoice")["TotalPrice"].sum().mean(),
                   color=ACCENT, linestyle="--", linewidth=1.5,
                   label="Overall mean order value")
    ax_aov.set_ylabel("Mean order value (£)")
    ax_aov.set_title("Mean order value by day of week")
    ax_aov.tick_params(axis="x", rotation=45)
    for label in ax_aov.get_xticklabels():
        label.set_ha("right")
    ax_aov.legend()

    save_figure(fig, "figure_4_12_revenue_by_weekday")

    absent = [day for day in DAY_ORDER if day not in weekday.index]
    if absent:
        print(f"  note: no trading recorded on {', '.join(absent)}")


def plot_revenue_by_hour(df: pd.DataFrame) -> None:
    """Revenue and order count by hour of day."""
    hourly = (
        df.groupby("Hour")
        .agg(Revenue=("TotalPrice", "sum"),
             Orders=("Invoice", "nunique"))
        .sort_index()
    )
    hourly["MeanOrderValue"] = hourly["Revenue"] / hourly["Orders"]
    save_table(hourly.round(2).reset_index(), "table_4_16_revenue_by_hour")

    fig, ax = plt.subplots(figsize=FIGSIZE_HALF)

    peak_hour = int(hourly["Revenue"].idxmax())
    colours = [ACCENT if hour == peak_hour else PALETTE[0] for hour in hourly.index]
    ax.bar(hourly.index, hourly["Revenue"] / 1000, color=colours,
           edgecolor="white", width=0.75)

    ax.set_xlabel("Hour of day (24-hour clock)")
    ax.set_ylabel("Revenue (£ thousands)")
    ax.set_title("Revenue by hour of day")
    ax.set_xticks(hourly.index)

    ax_orders = ax.twinx()
    ax_orders.plot(hourly.index, hourly["Orders"], color=PALETTE[4],
                   marker="o", markersize=4, linewidth=1.8, label="Orders")
    ax_orders.set_ylabel("Number of orders", color=PALETTE[4])
    ax_orders.tick_params(axis="y", labelcolor=PALETTE[4])
    ax_orders.grid(False)

    ax.annotate(
        f"Peak trading hour: {peak_hour}:00",
        xy=(peak_hour, hourly["Revenue"].max() / 1000),
        xytext=(peak_hour + 1.5, hourly["Revenue"].max() / 1000 * 0.88),
        fontsize=10, color=ACCENT,
        arrowprops=dict(arrowstyle="->", color=ACCENT),
    )

    save_figure(fig, "figure_4_13_revenue_by_hour")


def plot_weekday_hour_heatmap(df: pd.DataFrame) -> None:
    """Heatmap of revenue across the day-of-week by hour-of-day grid.

    This is the single most operationally useful temporal view: it shows the
    exact windows in which the business actually earns its money.
    """
    grid = (
        df.pivot_table(index="DayName", columns="Hour", values="TotalPrice",
                       aggfunc="sum", observed=True)
        .reindex([d for d in DAY_ORDER])
        .dropna(how="all")
        .fillna(0)
    )

    fig, ax = plt.subplots(figsize=FIGSIZE_HALF)
    image = ax.imshow(grid.values / 1000, aspect="auto", cmap="YlGnBu",
                      interpolation="nearest")

    ax.set_xticks(range(len(grid.columns)))
    ax.set_xticklabels(grid.columns)
    ax.set_yticks(range(len(grid.index)))
    ax.set_yticklabels(grid.index)
    ax.set_xlabel("Hour of day")
    ax.set_ylabel("")
    ax.set_title("Revenue by day of week and hour of day")
    ax.grid(False)

    colourbar = fig.colorbar(image, ax=ax, pad=0.02)
    colourbar.set_label("Revenue (£ thousands)")

    # Label the busiest cell so the reader has a concrete anchor.
    flat = np.unravel_index(np.argmax(grid.values), grid.shape)
    ax.text(flat[1], flat[0], "peak", ha="center", va="center",
            fontsize=8, fontweight="bold", color="white")

    save_figure(fig, "figure_4_14_weekday_hour_heatmap")
    save_table(grid.round(2).reset_index(), "table_4_17_weekday_hour_grid")


def plot_seasonal_index(df: pd.DataFrame, monthly: pd.DataFrame) -> None:
    """Month-of-year seasonal index and a year-on-year comparison.

    The index expresses each calendar month's mean daily revenue relative to
    the overall mean, so months of unequal length are compared fairly.  The
    incomplete final month is excluded from the calculation.
    """
    complete = df[df["YearMonth"] != INCOMPLETE_MONTH]

    daily_by_month = (
        complete.groupby(["YearMonth", "Month", "MonthName"], observed=True)["TotalPrice"]
        .sum()
        .reset_index()
    )
    days_per_month = (
        complete.groupby("YearMonth")["Date"].nunique().rename("TradingDays")
    )
    daily_by_month = daily_by_month.merge(days_per_month, on="YearMonth")
    daily_by_month["RevenuePerTradingDay"] = (
        daily_by_month["TotalPrice"] / daily_by_month["TradingDays"]
    )

    index = (
        daily_by_month.groupby(["Month", "MonthName"], observed=True)[
            "RevenuePerTradingDay"].mean().reset_index()
    )
    overall = index["RevenuePerTradingDay"].mean()
    index["SeasonalIndex"] = (index["RevenuePerTradingDay"] / overall * 100).round(1)
    index = index.sort_values("Month")
    save_table(index.round(2), "table_4_18_seasonal_index")

    fig, (ax_index, ax_yoy) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    colours = [ACCENT if value >= 100 else PALETTE[0]
               for value in index["SeasonalIndex"]]
    ax_index.bar(index["MonthName"].astype(str), index["SeasonalIndex"],
                 color=colours, edgecolor="white")
    ax_index.axhline(100, color=NEUTRAL, linestyle="--", linewidth=1.4,
                     label="Average month = 100")
    ax_index.set_ylabel("Seasonal index (average month = 100)")
    ax_index.set_title("Month-of-year seasonal index")
    ax_index.tick_params(axis="x", rotation=60)
    for label in ax_index.get_xticklabels():
        label.set_ha("right")
    ax_index.legend()

    # Year-on-year: compare the twelve months present in both trading years.
    frame = monthly.reset_index()
    frame["Year"] = frame["YearMonth"].str[:4].astype(int)
    frame["MonthNum"] = frame["YearMonth"].str[5:].astype(int)
    for offset, year in enumerate((2010, 2011)):
        subset = frame[(frame["Year"] == year) & frame["IsComplete"]]
        ax_yoy.plot(subset["MonthNum"], subset["Revenue"] / 1000,
                    marker="o", markersize=5, linewidth=2,
                    color=PALETTE[offset], label=str(year))
    ax_yoy.set_xticks(range(1, 13))
    ax_yoy.set_xticklabels([m[:3] for m in MONTH_ORDER], rotation=45)
    ax_yoy.set_ylabel("Revenue (£ thousands)")
    ax_yoy.set_xlabel("Month")
    ax_yoy.set_title("Year-on-year monthly revenue (complete months only)")
    ax_yoy.legend(title="Year")

    save_figure(fig, "figure_4_15_monthly_seasonal_index")


def plot_new_vs_returning(df: pd.DataFrame) -> None:
    """Split each month's active customers into newly acquired and returning."""
    first_month = df.groupby("CustomerID")["YearMonth"].min().rename("CohortMonth")
    tagged = df.join(first_month, on="CustomerID")
    tagged["CustomerType"] = np.where(
        tagged["CohortMonth"] == tagged["YearMonth"], "New", "Returning"
    )

    counts = (
        tagged.groupby(["YearMonth", "CustomerType"])["CustomerID"]
        .nunique()
        .unstack(fill_value=0)
        .sort_index()
    )
    revenue = (
        tagged.groupby(["YearMonth", "CustomerType"])["TotalPrice"]
        .sum()
        .unstack(fill_value=0)
        .sort_index()
    )
    save_table(counts.reset_index(), "table_4_19_new_vs_returning_customers")

    fig, (ax_count, ax_rev) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    positions = np.arange(len(counts))
    ax_count.bar(positions, counts.get("New", 0), color=PALETTE[1],
                 edgecolor="white", label="New customers")
    ax_count.bar(positions, counts.get("Returning", 0),
                 bottom=counts.get("New", 0), color=PALETTE[0],
                 edgecolor="white", label="Returning customers")
    ax_count.set_xticks(positions[::2])
    ax_count.set_xticklabels(counts.index[::2], rotation=60, ha="right", fontsize=8)
    ax_count.set_ylabel("Active customers")
    ax_count.set_title("Monthly active customers by type")
    ax_count.legend()

    share = revenue.div(revenue.sum(axis=1), axis=0) * 100
    ax_rev.stackplot(
        positions,
        share.get("New", pd.Series(0, index=share.index)),
        share.get("Returning", pd.Series(0, index=share.index)),
        colors=[PALETTE[1], PALETTE[0]],
        labels=["New", "Returning"],
        alpha=0.85,
    )
    ax_rev.set_xticks(positions[::2])
    ax_rev.set_xticklabels(share.index[::2], rotation=60, ha="right", fontsize=8)
    ax_rev.set_ylabel("Share of monthly revenue (%)")
    ax_rev.set_ylim(0, 100)
    ax_rev.set_title("Revenue share: new vs returning customers")
    ax_rev.legend(loc="lower right")

    save_figure(fig, "figure_4_16_new_vs_returning")


def report_temporal_summary(df: pd.DataFrame, daily: pd.DataFrame,
                            monthly: pd.DataFrame) -> None:
    """Headline temporal statistics quoted in Chapters 4 and 5."""
    trading = daily[daily["Revenue"] > 0]
    complete_months = monthly[monthly["IsComplete"]]

    q4_months = [m for m in complete_months.index if m[5:] in ("10", "11", "12")]
    q4_share = (
        complete_months.loc[q4_months, "Revenue"].sum()
        / complete_months["Revenue"].sum() * 100
    )

    rows = [
        ("Calendar days spanned", f"{len(daily):,}"),
        ("Days with trading activity", f"{len(trading):,}"),
        ("Days with no trading activity", f"{len(daily) - len(trading):,}"),
        ("Mean revenue per trading day", f"£{trading['Revenue'].mean():,.2f}"),
        ("Median revenue per trading day", f"£{trading['Revenue'].median():,.2f}"),
        ("Highest single day", f"£{trading['Revenue'].max():,.2f}"),
        ("Date of highest day",
         pd.Timestamp(trading['Revenue'].idxmax()).strftime("%d %B %Y")),
        ("Best month", f"{monthly['Revenue'].idxmax()} "
                       f"(£{monthly['Revenue'].max():,.0f})"),
        ("Weakest complete month",
         f"{complete_months['Revenue'].idxmin()} "
         f"(£{complete_months['Revenue'].min():,.0f})"),
        ("Oct-Dec share of revenue (complete months)", f"{q4_share:.1f}%"),
        ("Trading hours observed",
         f"{int(df['Hour'].min())}:00 to {int(df['Hour'].max())}:00"),
        ("Distinct weekdays traded", f"{df['DayName'].nunique()}"),
    ]

    summary = pd.DataFrame(rows, columns=["Metric", "Value"])
    save_table(summary, "table_4_20_temporal_summary")

    print("\nTemporal summary")
    print("-" * 66)
    for _, row in summary.iterrows():
        print(f"  {row['Metric']:<44} {row['Value']:>20}")


def main() -> None:
    print("=" * 70)
    print("STEP 04 - TEMPORAL ANALYSIS")
    print("=" * 70)
    apply_plot_style()

    df = load_clean()
    daily = daily_series(df)
    monthly = monthly_series(df)

    print("\nGenerating figures ...")
    plot_daily_series(daily)
    plot_monthly_revenue(monthly)
    plot_decomposition(daily)
    plot_revenue_by_weekday(df)
    plot_revenue_by_hour(df)
    plot_weekday_hour_heatmap(df)
    plot_seasonal_index(df, monthly)
    plot_new_vs_returning(df)

    report_temporal_summary(df, daily, monthly)
    print("\nStep 04 complete.")


if __name__ == "__main__":
    main()
