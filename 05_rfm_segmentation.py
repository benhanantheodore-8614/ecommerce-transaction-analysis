"""
05_rfm_segmentation.py
----------------------
Objective 5: Customer Segmentation.

Computes Recency, Frequency and Monetary metrics for every customer, converts
them into quintile scores, and assigns each customer to a named behavioural
segment.  Each segment is then profiled by size, value and behaviour.

This script answers Research Question 4 ("Can customers be meaningfully
segmented based on their purchasing behaviour?").

Two segmentation approaches are produced:

    1.  RFM quintile scoring (primary).  A transparent, rule-based scheme that
        a business user can audit and reproduce by hand.  This is the approach
        carried through into the dashboard and the recommendations.

    2.  K-means clustering on standardised log-RFM (secondary).  Included only
        as a robustness check on the rule-based segments, following the hybrid
        RFM-clustering approach discussed in Section 2.2.2 of the literature
        review.  It is used descriptively, to test whether the rule-based
        boundaries correspond to structure that is actually present in the
        data; no predictive claim is made from it.

Figures produced:
    figure_4_17_rfm_distributions
    figure_4_18_rfm_score_heatmap
    figure_4_19_segment_sizes
    figure_4_20_segment_scatter
    figure_4_21_customer_value_concentration
    figure_4_22_kmeans_selection
    figure_4_23_cluster_profiles

Usage:  python 05_rfm_segmentation.py
"""

import sys

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from config import (
    ACCENT,
    CLEAN_PARQUET,
    FIGSIZE_FULL,
    FIGSIZE_HALF,
    FIGSIZE_WIDE,
    NEUTRAL,
    PALETTE,
    PROCESSED_DIR,
    RANDOM_STATE,
    SEGMENT_PALETTE,
    RECENCY_OFFSET_DAYS,
    apply_plot_style,
    save_figure,
    save_table,
)

QUINTILES = 5

# Candidate values of k evaluated for the secondary clustering.
K_RANGE = range(2, 9)

# The silhouette score is maximised at k=2 on this data, but a two-cluster
# solution merely separates high-value from low-value customers and adds nothing
# to what the rule-based segments already say.  Selection is therefore
# restricted to k >= 3, and the choice is reported explicitly in Chapter 5
# rather than presented as a purely automatic outcome.
MIN_INTERPRETABLE_K = 3

# Silhouette scoring on 5,852 customers is fast, but the sample cap keeps the
# runtime predictable if the script is reused on a larger dataset.
SILHOUETTE_SAMPLE = 5000

# ---------------------------------------------------------------------------
# Segment definitions
# ---------------------------------------------------------------------------
# Segments are assigned from the Recency score (1-5) and a combined
# Frequency-Monetary score (the rounded mean of the F and M scores).  The rules
# are evaluated in order and the first match wins, so more specific segments
# must appear before more general ones.

SEGMENT_RULES = [
    # (name, allowed R scores, allowed FM scores)
    ("Champions",             {5},          {4, 5}),
    ("Loyal Customers",       {3, 4, 5},    {4, 5}),
    ("Potential Loyalists",   {4, 5},       {2, 3}),
    ("New Customers",         {5},          {1}),
    ("Promising",             {4},          {1}),
    ("Need Attention",        {3},          {3}),
    ("About to Sleep",        {3},          {1, 2}),
    ("At Risk",               {1, 2},       {3, 4}),
    ("Cannot Lose Them",      {1, 2},       {5}),
    ("Hibernating",           {2},          {1, 2}),
    ("Lost",                  {1},          {1, 2}),
]

# Recommended action for each segment, reproduced as a table in Chapter 5.
SEGMENT_ACTIONS = {
    "Champions": "Reward and retain; recruit as advocates and early testers",
    "Loyal Customers": "Upsell higher-value lines; solicit reviews",
    "Potential Loyalists": "Offer membership or loyalty scheme to build frequency",
    "New Customers": "Onboarding support; make the second purchase easy",
    "Promising": "Build awareness of the wider catalogue; low-cost incentives",
    "Need Attention": "Time-limited offers based on past purchases",
    "About to Sleep": "Reactivation campaign before the relationship lapses",
    "At Risk": "Personalised win-back with meaningful incentive",
    "Cannot Lose Them": "High-touch outreach; these were the most valuable buyers",
    "Hibernating": "Low-cost automated reactivation; expect low response",
    "Lost": "Exclude from costly campaigns; broad reactivation only",
    "Other": "Review individually",
}

SEGMENT_ORDER = [
    "Champions", "Loyal Customers", "Potential Loyalists", "New Customers",
    "Promising", "Need Attention", "About to Sleep", "At Risk",
    "Cannot Lose Them", "Hibernating", "Lost", "Other",
]


def load_clean() -> pd.DataFrame:
    if not CLEAN_PARQUET.exists():
        sys.exit("ERROR: run 01_data_cleaning.py first.")
    df = pd.read_parquet(CLEAN_PARQUET)
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    print(f"Loaded {len(df):,} cleaned transaction lines")
    return df


# ---------------------------------------------------------------------------
# RFM computation
# ---------------------------------------------------------------------------

def compute_rfm(df: pd.DataFrame) -> pd.DataFrame:
    """Compute Recency, Frequency and Monetary values per customer.

    Recency is measured in days from each customer's last purchase to a fixed
    reference date one day after the final transaction in the dataset.  Using a
    fixed snapshot rather than "today" keeps the analysis reproducible: rerunning
    the script next year gives identical results.
    """
    snapshot = df["InvoiceDate"].max() + pd.Timedelta(days=RECENCY_OFFSET_DAYS)
    print(f"  snapshot date for recency: {snapshot:%d %B %Y}")

    rfm = (
        df.groupby("CustomerID")
        .agg(
            LastPurchase=("InvoiceDate", "max"),
            FirstPurchase=("InvoiceDate", "min"),
            Frequency=("Invoice", "nunique"),
            Monetary=("TotalPrice", "sum"),
            Units=("Quantity", "sum"),
            DistinctProducts=("StockCode", "nunique"),
            Country=("Country", "first"),
        )
        .reset_index()
    )

    rfm["Recency"] = (snapshot - rfm["LastPurchase"]).dt.days
    rfm["Tenure"] = (snapshot - rfm["FirstPurchase"]).dt.days
    rfm["Monetary"] = rfm["Monetary"].round(2)
    rfm["MeanOrderValue"] = (rfm["Monetary"] / rfm["Frequency"]).round(2)

    # Average gap between orders, undefined for single-order customers.
    rfm["MeanDaysBetweenOrders"] = np.where(
        rfm["Frequency"] > 1,
        ((rfm["LastPurchase"] - rfm["FirstPurchase"]).dt.days
         / (rfm["Frequency"] - 1)).round(1),
        np.nan,
    )

    print(f"  {len(rfm):,} customers profiled")
    return rfm


def score_rfm(rfm: pd.DataFrame) -> pd.DataFrame:
    """Convert the raw RFM values into 1-5 quintile scores.

    Recency is scored in reverse: a customer who bought recently has a *low*
    recency in days but should receive a *high* score.  Frequency is ranked
    before binning because its heavy ties (a large number of customers with
    exactly one order) otherwise produce non-unique quintile edges.
    """
    rfm = rfm.copy()
    labels_ascending = list(range(1, QUINTILES + 1))
    labels_descending = list(range(QUINTILES, 0, -1))

    rfm["R_Score"] = pd.qcut(
        rfm["Recency"], QUINTILES, labels=labels_descending
    ).astype(int)

    rfm["F_Score"] = pd.qcut(
        rfm["Frequency"].rank(method="first"), QUINTILES, labels=labels_ascending
    ).astype(int)

    rfm["M_Score"] = pd.qcut(
        rfm["Monetary"], QUINTILES, labels=labels_ascending
    ).astype(int)

    rfm["RFM_Score"] = (
        rfm["R_Score"].astype(str)
        + rfm["F_Score"].astype(str)
        + rfm["M_Score"].astype(str)
    )
    rfm["RFM_Total"] = rfm["R_Score"] + rfm["F_Score"] + rfm["M_Score"]

    # Frequency and Monetary are strongly related, so they are combined into a
    # single value axis before the segment rules are applied.
    rfm["FM_Score"] = ((rfm["F_Score"] + rfm["M_Score"]) / 2).round().astype(int)

    # Report the quintile boundaries so readers can reproduce the scoring.
    boundaries = []
    for column in ("Recency", "Frequency", "Monetary"):
        edges = rfm[column].quantile([0, 0.2, 0.4, 0.6, 0.8, 1.0]).round(2)
        boundaries.append(
            {
                "Metric": column,
                "Min": edges.iloc[0], "20th pct": edges.iloc[1],
                "40th pct": edges.iloc[2], "60th pct": edges.iloc[3],
                "80th pct": edges.iloc[4], "Max": edges.iloc[5],
            }
        )
    save_table(pd.DataFrame(boundaries), "table_4_21_rfm_quintile_boundaries")
    return rfm


def assign_segments(rfm: pd.DataFrame) -> pd.DataFrame:
    """Apply the segment rules to the scored customers."""
    rfm = rfm.copy()

    def classify(row) -> str:
        for name, r_values, fm_values in SEGMENT_RULES:
            if row["R_Score"] in r_values and row["FM_Score"] in fm_values:
                return name
        return "Other"

    rfm["Segment"] = rfm.apply(classify, axis=1)
    rfm["Segment"] = pd.Categorical(
        rfm["Segment"],
        categories=[s for s in SEGMENT_ORDER if s in set(rfm["Segment"])],
        ordered=True,
    )
    return rfm


def profile_segments(rfm: pd.DataFrame) -> pd.DataFrame:
    """Build the segment profile reported as Table 4.19 of the thesis."""
    profile = (
        rfm.groupby("Segment", observed=True)
        .agg(
            Customers=("CustomerID", "count"),
            MeanRecency=("Recency", "mean"),
            MeanFrequency=("Frequency", "mean"),
            MeanMonetary=("Monetary", "mean"),
            MedianMonetary=("Monetary", "median"),
            TotalRevenue=("Monetary", "sum"),
            MeanOrderValue=("MeanOrderValue", "mean"),
        )
        .reset_index()
    )

    profile["% of customers"] = (
        profile["Customers"] / profile["Customers"].sum() * 100
    ).round(2)
    profile["% of revenue"] = (
        profile["TotalRevenue"] / profile["TotalRevenue"].sum() * 100
    ).round(2)

    # Revenue index: a segment's share of revenue relative to its share of
    # customers.  Above 100 means the segment punches above its weight.
    profile["Revenue index"] = (
        profile["% of revenue"] / profile["% of customers"] * 100
    ).round(0)

    profile["Recommended action"] = profile["Segment"].map(SEGMENT_ACTIONS)

    for column in ("MeanRecency", "MeanFrequency", "MeanMonetary",
                   "MedianMonetary", "TotalRevenue", "MeanOrderValue"):
        profile[column] = profile[column].round(2)

    profile = profile.sort_values("TotalRevenue", ascending=False)
    save_table(profile, "table_5_1_segment_profile")

    print("\nSegment profile")
    print("-" * 96)
    display = profile[
        ["Segment", "Customers", "% of customers", "% of revenue",
         "Revenue index", "MeanRecency", "MeanFrequency", "MeanMonetary"]
    ]
    print(display.to_string(index=False))
    return profile


# ---------------------------------------------------------------------------
# Figures - RFM
# ---------------------------------------------------------------------------

def plot_rfm_distributions(rfm: pd.DataFrame) -> None:
    """Distribution of each RFM metric, with medians marked."""
    fig, axes = plt.subplots(1, 3, figsize=FIGSIZE_WIDE)

    specifications = [
        ("Recency", "Days since last purchase", PALETTE[0], False),
        ("Frequency", "Number of orders placed", PALETTE[2], True),
        ("Monetary", "Total spend (£)", PALETTE[1], True),
    ]

    for ax, (column, label, colour, log_scale) in zip(axes, specifications):
        values = rfm[column]
        if log_scale:
            bins = np.logspace(np.log10(max(values.min(), 0.01)),
                               np.log10(values.quantile(0.999)), 45)
            ax.set_xscale("log")
        else:
            bins = 45

        ax.hist(values, bins=bins, color=colour, edgecolor="white", linewidth=0.4)
        median = values.median()
        ax.axvline(median, color=ACCENT, linestyle="--", linewidth=1.6)
        ax.text(0.97, 0.92, f"Median\n{median:,.0f}", transform=ax.transAxes,
                ha="right", va="top", fontsize=9.5, color=ACCENT)
        ax.set_xlabel(label)
        ax.set_ylabel("Number of customers")
        ax.set_title(column)

    fig.suptitle("Distribution of Recency, Frequency and Monetary values",
                 fontsize=13, fontweight="bold", y=1.02)
    save_figure(fig, "figure_4_17_rfm_distributions")

    stats = rfm[["Recency", "Frequency", "Monetary", "MeanOrderValue"]].describe(
        percentiles=[0.25, 0.5, 0.75, 0.9, 0.99]
    ).round(2)
    save_table(stats.reset_index().rename(columns={"index": "Statistic"}),
               "table_4_22_rfm_descriptive_statistics")


def plot_rfm_heatmap(rfm: pd.DataFrame) -> None:
    """Customer counts and mean spend across the Recency x Frequency grid."""
    counts = rfm.pivot_table(index="F_Score", columns="R_Score",
                             values="CustomerID", aggfunc="count").fillna(0)
    spend = rfm.pivot_table(index="F_Score", columns="R_Score",
                            values="Monetary", aggfunc="mean").fillna(0)

    fig, (ax_count, ax_spend) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    for ax, grid, title, cmap, fmt in (
        (ax_count, counts, "Number of customers", "YlGnBu", "{:,.0f}"),
        (ax_spend, spend / 1000, "Mean spend per customer (£000s)", "YlOrRd", "{:,.1f}"),
    ):
        image = ax.imshow(grid.values, cmap=cmap, aspect="auto", origin="lower")
        ax.set_xticks(range(len(grid.columns)))
        ax.set_xticklabels(grid.columns)
        ax.set_yticks(range(len(grid.index)))
        ax.set_yticklabels(grid.index)
        ax.set_xlabel("Recency score (5 = most recent)")
        ax.set_ylabel("Frequency score (5 = most frequent)")
        ax.set_title(title)
        ax.grid(False)

        # Annotate each cell; choose the text colour for contrast.
        threshold = grid.values.max() * 0.55
        for row in range(grid.shape[0]):
            for column in range(grid.shape[1]):
                value = grid.values[row, column]
                ax.text(column, row, fmt.format(value), ha="center", va="center",
                        fontsize=8.5,
                        color="white" if value > threshold else "#222222")
        fig.colorbar(image, ax=ax, pad=0.02)

    save_figure(fig, "figure_4_18_rfm_score_heatmap")


def plot_segment_sizes(profile: pd.DataFrame) -> None:
    """Segment share of customers against share of revenue."""
    ordered = profile.sort_values("% of revenue", ascending=True)

    fig, (ax_bars, ax_index) = plt.subplots(1, 2, figsize=(12, 6.5))

    positions = np.arange(len(ordered))
    height = 0.38
    ax_bars.barh(positions + height / 2, ordered["% of customers"], height,
                 color=PALETTE[0], edgecolor="white", label="% of customers")
    ax_bars.barh(positions - height / 2, ordered["% of revenue"], height,
                 color=PALETTE[1], edgecolor="white", label="% of revenue")
    ax_bars.set_yticks(positions)
    ax_bars.set_yticklabels(ordered["Segment"])
    ax_bars.set_xlabel("Share (%)")
    ax_bars.set_title("Segment share of customers vs share of revenue")
    ax_bars.legend(loc="lower right")

    # A revenue index above 100 identifies disproportionately valuable segments.
    colours = [ACCENT if value >= 100 else NEUTRAL
               for value in ordered["Revenue index"]]
    ax_index.barh(positions, ordered["Revenue index"], color=colours,
                  edgecolor="white")
    ax_index.axvline(100, color=PALETTE[0], linestyle="--", linewidth=1.5)
    ax_index.set_yticks(positions)
    ax_index.set_yticklabels([])
    ax_index.set_xlabel("Revenue index (100 = proportional to segment size)")
    ax_index.set_title("Revenue index by segment")
    for position, value in zip(positions, ordered["Revenue index"]):
        ax_index.text(value + 8, position, f"{value:,.0f}", va="center", fontsize=9)

    save_figure(fig, "figure_4_19_segment_sizes")


def plot_segment_scatter(rfm: pd.DataFrame) -> None:
    """Recency against frequency, with bubble area proportional to spend."""
    fig, ax = plt.subplots(figsize=FIGSIZE_FULL)

    # Segments are coloured from SEGMENT_PALETTE by their position in the
    # canonical SEGMENT_ORDER, not by their position in the plotted subset, so
    # a given segment keeps the same colour in every figure regardless of which
    # segments happen to be present.
    segments = [s for s in SEGMENT_ORDER if s in set(rfm["Segment"])]
    for segment in segments:
        subset = rfm[rfm["Segment"] == segment]
        colour = SEGMENT_PALETTE[SEGMENT_ORDER.index(segment) % len(SEGMENT_PALETTE)]
        ax.scatter(
            subset["Recency"],
            subset["Frequency"],
            s=np.sqrt(subset["Monetary"]) * 0.9,
            color=colour,
            alpha=0.55,
            edgecolors="none",
            label=f"{segment} (n={len(subset):,})",
        )

    ax.set_yscale("log")
    ax.set_xlabel("Recency (days since last purchase)")
    ax.set_ylabel("Frequency (orders, log scale)")
    ax.set_title("Customer segments in recency-frequency space\n"
                 "(bubble area proportional to total spend)")
    ax.legend(loc="upper right", fontsize=8.5, markerscale=0.8, ncol=2)

    save_figure(fig, "figure_4_20_segment_scatter")


def plot_customer_concentration(rfm: pd.DataFrame) -> None:
    """Pareto curve of customer lifetime value."""
    ordered = rfm.sort_values("Monetary", ascending=False).reset_index(drop=True)
    cumulative_revenue = ordered["Monetary"].cumsum() / ordered["Monetary"].sum() * 100
    cumulative_customers = (np.arange(1, len(ordered) + 1) / len(ordered)) * 100

    fig, (ax_pareto, ax_decile) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    ax_pareto.plot(cumulative_customers, cumulative_revenue, color=PALETTE[0],
                   linewidth=2.2, label="Observed")
    ax_pareto.plot([0, 100], [0, 100], color=NEUTRAL, linestyle=":", linewidth=1.4,
                   label="Perfectly even")

    at_twenty = float(np.interp(20, cumulative_customers, cumulative_revenue))
    ax_pareto.axvline(20, color=ACCENT, linestyle="--", linewidth=1.2)
    ax_pareto.plot(20, at_twenty, "o", color=ACCENT, markersize=8, zorder=5)
    ax_pareto.annotate(
        f"Top 20% of customers\ngenerate {at_twenty:.1f}% of revenue",
        xy=(20, at_twenty), xytext=(30, at_twenty - 28), fontsize=10, color=ACCENT,
        arrowprops=dict(arrowstyle="->", color=ACCENT),
    )
    ax_pareto.set_xlabel("Cumulative share of customers, ranked by spend (%)")
    ax_pareto.set_ylabel("Cumulative share of revenue (%)")
    ax_pareto.set_title("Concentration of customer lifetime value")
    ax_pareto.set_xlim(0, 100)
    ax_pareto.set_ylim(0, 100.5)
    ax_pareto.legend(loc="lower right")

    # Decile view: the same information in a form a manager can act on.
    ordered["Decile"] = pd.qcut(
        ordered["Monetary"].rank(method="first", ascending=False),
        10, labels=[f"D{i}" for i in range(1, 11)],
    )
    decile = ordered.groupby("Decile", observed=True).agg(
        Customers=("CustomerID", "count"),
        Revenue=("Monetary", "sum"),
        MeanSpend=("Monetary", "mean"),
    )
    decile["% of revenue"] = decile["Revenue"] / decile["Revenue"].sum() * 100
    save_table(decile.round(2).reset_index(), "table_5_2_customer_value_deciles")

    bars = ax_decile.bar(decile.index.astype(str), decile["% of revenue"],
                         color=PALETTE[0], edgecolor="white")
    bars[0].set_color(ACCENT)
    ax_decile.set_xlabel("Customer value decile (D1 = highest spending 10%)")
    ax_decile.set_ylabel("Share of total revenue (%)")
    ax_decile.set_title("Revenue share by customer value decile")
    for bar, value in zip(bars, decile["% of revenue"]):
        ax_decile.text(bar.get_x() + bar.get_width() / 2, value + 0.7,
                       f"{value:.1f}", ha="center", fontsize=9)

    save_figure(fig, "figure_4_21_customer_value_concentration")

    print(f"\n  top 20% of customers account for {at_twenty:.1f}% of revenue")
    return at_twenty


# ---------------------------------------------------------------------------
# Secondary analysis - K-means robustness check
# ---------------------------------------------------------------------------

def prepare_cluster_matrix(rfm: pd.DataFrame) -> np.ndarray:
    """Log-transform and standardise the RFM values for clustering.

    Frequency and Monetary are heavily right-skewed, which would otherwise let a
    handful of wholesale accounts dominate the Euclidean distances k-means
    relies on.  A log1p transform compresses that skew; standardisation then
    puts all three metrics on a comparable scale.
    """
    matrix = pd.DataFrame(
        {
            "Recency": np.log1p(rfm["Recency"]),
            "Frequency": np.log1p(rfm["Frequency"]),
            "Monetary": np.log1p(rfm["Monetary"].clip(lower=0)),
        }
    )
    return StandardScaler().fit_transform(matrix)


def select_k(matrix: np.ndarray) -> tuple:
    """Evaluate candidate k values by inertia and silhouette score."""
    print("\nEvaluating k for the secondary clustering ...")
    results = []
    for k in K_RANGE:
        model = KMeans(n_clusters=k, random_state=RANDOM_STATE, n_init=10)
        labels = model.fit_predict(matrix)
        sample = min(SILHOUETTE_SAMPLE, matrix.shape[0])
        score = silhouette_score(matrix, labels, sample_size=sample,
                                 random_state=RANDOM_STATE)
        results.append({"k": k, "Inertia": round(model.inertia_, 2),
                        "Silhouette": round(float(score), 4)})
        print(f"  k={k}  inertia={model.inertia_:>12,.0f}  silhouette={score:.4f}")

    frame = pd.DataFrame(results)
    save_table(frame, "table_5_3_kmeans_selection")

    unrestricted_k = int(frame.loc[frame["Silhouette"].idxmax(), "k"])
    interpretable = frame[frame["k"] >= MIN_INTERPRETABLE_K]
    best_k = int(interpretable.loc[interpretable["Silhouette"].idxmax(), "k"])

    print(f"  highest silhouette overall at k={unrestricted_k}")
    if best_k != unrestricted_k:
        print(f"  k={unrestricted_k} rejected as a degenerate two-way split; "
              f"selecting k={best_k} (best silhouette for k>={MIN_INTERPRETABLE_K})")
    return frame, best_k


def plot_kmeans_selection(selection: pd.DataFrame, best_k: int) -> None:
    fig, (ax_inertia, ax_silhouette) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    ax_inertia.plot(selection["k"], selection["Inertia"], marker="o",
                    color=PALETTE[0], linewidth=2)
    ax_inertia.set_xlabel("Number of clusters, k")
    ax_inertia.set_ylabel("Within-cluster sum of squares")
    ax_inertia.set_title("Elbow plot")
    ax_inertia.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))

    colours = [ACCENT if k == best_k else PALETTE[0] for k in selection["k"]]
    ax_silhouette.bar(selection["k"], selection["Silhouette"], color=colours,
                      edgecolor="white")
    ax_silhouette.set_xlabel("Number of clusters, k")
    ax_silhouette.set_ylabel("Mean silhouette score")
    ax_silhouette.set_title("Silhouette score by k")
    for k, score in zip(selection["k"], selection["Silhouette"]):
        ax_silhouette.text(k, score + 0.004, f"{score:.3f}", ha="center", fontsize=9)

    save_figure(fig, "figure_4_22_kmeans_selection")


def cluster_customers(rfm: pd.DataFrame, matrix: np.ndarray, k: int) -> pd.DataFrame:
    """Fit the chosen k-means model and profile the resulting clusters."""
    model = KMeans(n_clusters=k, random_state=RANDOM_STATE, n_init=10)
    rfm = rfm.copy()
    rfm["Cluster"] = model.fit_predict(matrix)

    profile = (
        rfm.groupby("Cluster")
        .agg(
            Customers=("CustomerID", "count"),
            MeanRecency=("Recency", "mean"),
            MeanFrequency=("Frequency", "mean"),
            MeanMonetary=("Monetary", "mean"),
            TotalRevenue=("Monetary", "sum"),
        )
        .reset_index()
    )
    profile["% of customers"] = (
        profile["Customers"] / profile["Customers"].sum() * 100).round(2)
    profile["% of revenue"] = (
        profile["TotalRevenue"] / profile["TotalRevenue"].sum() * 100).round(2)
    profile = profile.round(2)
    save_table(profile, "table_5_4_kmeans_cluster_profile")

    print("\nK-means cluster profile")
    print("-" * 88)
    print(profile.to_string(index=False))

    # Cross-tabulate the two segmentations to see how far they agree.
    crosstab = pd.crosstab(rfm["Segment"], rfm["Cluster"])
    save_table(crosstab.reset_index(), "table_5_5_segment_cluster_crosstab")
    return rfm, profile


def plot_cluster_profiles(rfm: pd.DataFrame, profile: pd.DataFrame) -> None:
    """Cluster positions in RFM space and their revenue contribution."""
    fig, (ax_scatter, ax_bars) = plt.subplots(1, 2, figsize=FIGSIZE_WIDE)

    for cluster in sorted(rfm["Cluster"].unique()):
        subset = rfm[rfm["Cluster"] == cluster]
        ax_scatter.scatter(
            subset["Recency"], subset["Monetary"],
            s=14, alpha=0.45, edgecolors="none",
            color=PALETTE[cluster % len(PALETTE)],
            label=f"Cluster {cluster} (n={len(subset):,})",
        )
    ax_scatter.set_yscale("log")
    ax_scatter.set_xlabel("Recency (days)")
    ax_scatter.set_ylabel("Monetary value, £ (log scale)")
    ax_scatter.set_title("K-means clusters in recency-monetary space")
    ax_scatter.legend(fontsize=8.5, markerscale=1.4)

    positions = np.arange(len(profile))
    width = 0.38
    ax_bars.bar(positions - width / 2, profile["% of customers"], width,
                color=PALETTE[0], edgecolor="white", label="% of customers")
    ax_bars.bar(positions + width / 2, profile["% of revenue"], width,
                color=PALETTE[1], edgecolor="white", label="% of revenue")
    ax_bars.set_xticks(positions)
    ax_bars.set_xticklabels([f"Cluster {c}" for c in profile["Cluster"]])
    ax_bars.set_ylabel("Share (%)")
    ax_bars.set_title("Cluster share of customers vs revenue")
    ax_bars.legend()

    save_figure(fig, "figure_4_23_cluster_profiles")


def main() -> None:
    print("=" * 70)
    print("STEP 05 - CUSTOMER SEGMENTATION (RFM)")
    print("=" * 70)
    apply_plot_style()

    df = load_clean()
    rfm = compute_rfm(df)
    rfm = score_rfm(rfm)
    rfm = assign_segments(rfm)
    profile = profile_segments(rfm)

    print("\nGenerating figures ...")
    plot_rfm_distributions(rfm)
    plot_rfm_heatmap(rfm)
    plot_segment_sizes(profile)
    plot_segment_scatter(rfm)
    plot_customer_concentration(rfm)

    matrix = prepare_cluster_matrix(rfm)
    selection, best_k = select_k(matrix)
    plot_kmeans_selection(selection, best_k)
    rfm, cluster_profile = cluster_customers(rfm, matrix, best_k)
    plot_cluster_profiles(rfm, cluster_profile)

    output = PROCESSED_DIR / "customer_rfm_segments.csv"
    rfm.to_csv(output, index=False)
    print(f"\n  [data  ] {output.name}")
    save_table(rfm.head(30), "table_5_6_rfm_sample")

    print("\nStep 05 complete.")


if __name__ == "__main__":
    main()
