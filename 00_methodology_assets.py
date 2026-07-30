"""
00_methodology_assets.py
------------------------
Generates the descriptive tables and process diagrams used in Chapter 3.

Unlike the other scripts in this pipeline, this one derives nothing from the
data: it renders the methodology documentation itself into the same table and
figure formats as the analytical outputs, so that Chapter 3 is assembled by the
build process rather than pasted in by hand.

Outputs:
    tables/table_3_1_crispdm_mapping.csv
    tables/table_3_2_attributes.csv
    tables/table_3_3_tools.csv
    figures/figure_3_1_crisp_dm.png
    figures/figure_3_2_analytical_workflow.png

Usage:  python 00_methodology_assets.py
"""

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from config import (
    ACCENT,
    NEUTRAL,
    PALETTE,
    PROJECT_ROOT,
    apply_plot_style,
    save_figure,
    save_table,
)


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------

def crispdm_mapping() -> None:
    rows = [
        ("1. Business Understanding",
         "Define the five business questions the analysis must answer",
         "Research questions RQ1-RQ5",
         "1.4, 3.3.1"),
        ("2. Data Understanding",
         "Profile the raw data and quantify its quality defects before any modification",
         "Attribute profile; anomaly counts",
         "4.2"),
        ("3. Data Preparation",
         "Apply seven documented cleaning rules; construct derived variables",
         "Cleaning audit; analysis-ready dataset",
         "4.3"),
        ("4. Analysis (Modelling)",
         "SQL exploration; product, temporal and customer analysis",
         "24 figures; 22 tables",
         "4.4-4.7"),
        ("5. Evaluation",
         "Cross-check SQL against Python; validate segments against clustering",
         "Robustness assessment",
         "5.9"),
        ("6. Deployment",
         "Build the interactive dashboard; publish the complete codebase",
         "Dashboard; Appendices C-H",
         "4.8"),
    ]
    save_table(
        pd.DataFrame(rows, columns=["CRISP-DM phase", "Activity in this study",
                                    "Deliverable", "Section"]),
        "table_3_1_crispdm_mapping",
    )


def dataset_attributes() -> None:
    rows = [
        ("Invoice", "Text", "Invoice number; a six-digit code identifying one order. "
                            "A leading 'C' denotes a cancellation."),
        ("StockCode", "Text", "Product code; a five-digit code identifying one "
                              "catalogue item. Some codes denote services rather "
                              "than products."),
        ("Description", "Text", "Product name as it appears in the catalogue."),
        ("Quantity", "Integer", "Number of units of the product on this invoice line. "
                                "Negative values indicate cancellations."),
        ("InvoiceDate", "Datetime", "Date and time at which the invoice was generated, "
                                    "to minute precision."),
        ("Price", "Decimal", "Unit price of the product in pounds sterling."),
        ("Customer ID", "Integer", "Five-digit pseudonymous customer identifier. "
                                   "Absent for a substantial share of records."),
        ("Country", "Text", "Country of residence of the customer."),
    ]
    save_table(
        pd.DataFrame(rows, columns=["Attribute", "Type", "Description"]),
        "table_3_2_attributes",
    )


def objectives_table() -> None:
    """Assessment of the study against its six stated objectives (Table 6.1)."""
    rows = [
        ("1", "Data acquisition and cleaning, with every decision documented",
         "Seven rules applied and audited; 1,067,371 records reduced to 790,704 "
         "with the effect of each rule recorded", "Met  (§4.3)"),
        ("2", "Database setup and initial SQL exploration",
         "SQLite database with 7 indexes; 12 queries executed and their results "
         "exported", "Met  (§4.4)"),
        ("3", "Product analysis and concentration measurement",
         "Pareto curve, Gini coefficient of 0.750 and power-law fit; "
         "8 figures and 6 tables", "Met  (§4.5)"),
        ("4", "Temporal analysis with seasonal decomposition",
         "Decomposition of the daily series, trading-day-adjusted seasonal "
         "index and day-hour heatmap; 8 figures and 8 tables", "Met  (§4.6)"),
        ("5", "Customer segmentation with segment profiling",
         "Eleven RFM segments profiled and validated against an independent "
         "k-means clustering; 7 figures and 6 tables", "Met  (§4.7)"),
        ("6", "Interactive dashboard for a non-technical audience",
         "Four linked views with three global filters, generated from source "
         "code; implemented in Dash rather than Tableau",
         "Met with documented deviation  (§4.8, §3.7.1)"),
    ]
    save_table(
        pd.DataFrame(rows, columns=["No.", "Objective", "What was delivered",
                                    "Status"]),
        "table_6_1_objectives",
    )


def codebase_table() -> None:
    """Inventory of the pipeline modules, reproduced as Table C.1.

    Line counts are read from the working source files, so the table cannot
    drift out of step with the code it describes.
    """
    modules = [
        ("config.py", "Shared paths, plotting style and analytical constants"),
        ("00_methodology_assets.py", "Chapter 3 tables and process diagrams"),
        ("01_data_cleaning.py", "Seven cleaning rules, audit trail, derived variables"),
        ("02_database_setup.py", "SQLite build, indexing, query execution"),
        ("queries.sql", "The twelve SQL queries"),
        ("03_product_analysis.py", "Pareto, Lorenz/Gini and rank-size analysis"),
        ("04_temporal_analysis.py", "Decomposition, seasonal index, day-hour grid"),
        ("05_rfm_segmentation.py", "RFM scoring, segment rules, k-means check"),
        ("06_dashboard.py", "Dash application and static HTML export"),
    ]

    source_dir = PROJECT_ROOT / "src"
    rows = []
    total = 0
    for filename, purpose in modules:
        path = source_dir / filename
        lines = len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0
        total += lines
        rows.append((filename, purpose, lines))
    rows.append(("TOTAL", "", total))

    save_table(
        pd.DataFrame(rows, columns=["Module", "Purpose", "Lines"]),
        "table_c1_codebase",
    )


def tools_table() -> None:
    rows = [
        ("Python", "3.9+", "Primary analytical environment"),
        ("pandas", "1.5", "Data manipulation, aggregation and time-series handling"),
        ("NumPy", "1.23", "Numerical computation and array operations"),
        ("SQLite", "3 (stdlib)", "Relational database for the SQL exploration stage"),
        ("Matplotlib", "3.7", "Static figure generation for the thesis document"),
        ("seaborn", "0.12", "Statistical plot styling"),
        ("statsmodels", "0.13", "Classical seasonal decomposition of the daily series"),
        ("scikit-learn", "1.2", "K-means clustering and silhouette evaluation"),
        ("Plotly", "5.9", "Interactive chart rendering for the dashboard"),
        ("Dash", "4.4", "Interactive dashboard application framework"),
        ("openpyxl", "3.0", "Reading the source Excel workbook"),
        ("PyArrow", "25.0", "Parquet serialisation of the cleaned dataset"),
        ("python-docx", "1.1", "Programmatic assembly of the thesis document"),
        ("python-pptx", "1.0", "Programmatic assembly of the presentation"),
    ]
    save_table(
        pd.DataFrame(rows, columns=["Tool or library", "Version", "Role in the study"]),
        "table_3_3_tools",
    )


# ---------------------------------------------------------------------------
# Diagrams
# ---------------------------------------------------------------------------

def draw_crisp_dm() -> None:
    """Render the CRISP-DM cycle as it was applied in this study."""
    fig, ax = plt.subplots(figsize=(9.5, 9.0))
    ax.set_xlim(-1.42, 1.42)
    ax.set_ylim(-1.42, 1.42)
    ax.set_aspect("equal")
    ax.axis("off")

    phases = [
        ("1. Business\nUnderstanding", "Five business questions\ndefined  (§3.3.1)"),
        ("2. Data\nUnderstanding", "Profile and anomaly\ncounts  (§4.2)"),
        ("3. Data\nPreparation", "Seven cleaning rules\napplied  (§4.3)"),
        ("4. Analysis", "Product, temporal and\ncustomer  (§4.4-4.7)"),
        ("5. Evaluation", "Cross-checks and\nrobustness  (§5.9)"),
        ("6. Deployment", "Dashboard and\ncodebase  (§4.8)"),
    ]

    radius = 0.90
    # Start at the top and proceed clockwise.
    angles = np.linspace(90, 90 - 360, len(phases), endpoint=False)

    positions = []
    for index, (angle, (title, detail)) in enumerate(zip(angles, phases)):
        radians = np.deg2rad(angle)
        x, y = radius * np.cos(radians), radius * np.sin(radians)
        positions.append((x, y))

        box = FancyBboxPatch(
            (x - 0.30, y - 0.155), 0.60, 0.31,
            boxstyle="round,pad=0.022,rounding_size=0.05",
            facecolor=PALETTE[index % len(PALETTE)],
            edgecolor="white", linewidth=2, zorder=3, alpha=0.92,
        )
        ax.add_patch(box)
        ax.text(x, y + 0.035, title, ha="center", va="center", fontsize=10.5,
                fontweight="bold", color="white", zorder=4)
        ax.text(x, y - 0.30, detail, ha="center", va="center", fontsize=8.4,
                color="#333333", zorder=4, linespacing=1.35)

    # Outer ring of clockwise arrows connecting consecutive phases.
    for index in range(len(positions)):
        start = positions[index]
        end = positions[(index + 1) % len(positions)]
        arrow = FancyArrowPatch(
            start, end,
            connectionstyle="arc3,rad=-0.22",
            arrowstyle="-|>", mutation_scale=19,
            linewidth=1.9, color=NEUTRAL, alpha=0.75,
            shrinkA=36, shrinkB=36, zorder=2,
        )
        ax.add_patch(arrow)

    # The two feedback loops actually exercised during the project.  Each label
    # is placed on the chord between its endpoints, pulled inwards so that it
    # sits alongside the dashed arc rather than drifting into the hub.
    feedback = [
        (positions[1], positions[0], "profiling revised\nthe trend question", 0.70),
        (positions[4], positions[2], "service codes found\nin product rankings", 0.66),
    ]
    for start, end, label, pull in feedback:
        arrow = FancyArrowPatch(
            start, end,
            connectionstyle="arc3,rad=0.30",
            arrowstyle="-|>", mutation_scale=15,
            linewidth=1.6, color=ACCENT, alpha=0.85, linestyle="--",
            shrinkA=34, shrinkB=34, zorder=2,
        )
        ax.add_patch(arrow)
        midpoint = (((start[0] + end[0]) / 2) * pull,
                    ((start[1] + end[1]) / 2) * pull)
        ax.text(midpoint[0], midpoint[1], label, ha="center", va="center",
                fontsize=7.8, color=ACCENT, style="italic", linespacing=1.3,
                bbox=dict(boxstyle="round,pad=0.30", facecolor="white",
                          edgecolor=ACCENT, linewidth=0.6, alpha=0.94), zorder=5)

    ax.text(0, 0.07, "CRISP-DM", ha="center", va="center",
            fontsize=15, fontweight="bold", color="#2b3a4a")
    ax.text(0, -0.10, "as applied in this study", ha="center", va="center",
            fontsize=9.5, color="#5b6b7c", style="italic")

    legend_handles = [
        mpatches.Patch(color=NEUTRAL, label="Primary process flow"),
        mpatches.Patch(color=ACCENT, label="Feedback loop exercised in practice"),
    ]
    ax.legend(handles=legend_handles, loc="lower center",
              bbox_to_anchor=(0.5, -0.045), fontsize=9, ncol=2, frameon=False)

    save_figure(fig, "figure_3_1_crisp_dm")


def draw_workflow() -> None:
    """Render the six-stage analytical pipeline as a flow diagram."""
    fig, ax = plt.subplots(figsize=(10.5, 7.6))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 11.4)
    ax.axis("off")

    stages = [
        ("Raw data", "online_retail_II.xlsx\n1,067,371 records  ·  2 worksheets",
         NEUTRAL, "input"),
        ("01  Data cleaning", "7 documented rules  ·  9 derived variables\n"
                              "→ 790,704 analysable records", PALETTE[0], "step"),
        ("02  Database setup", "SQLite load  ·  7 indexes  ·  12 SQL queries\n"
                               "→ business summary, rankings, concentration",
         PALETTE[2], "step"),
        ("03  Product analysis", "Pareto curve  ·  Lorenz / Gini  ·  rank-size fit\n"
                                 "→ 8 figures, 6 tables", PALETTE[1], "step"),
        ("04  Temporal analysis", "Decomposition  ·  seasonal index  ·  heatmap\n"
                                  "→ 8 figures, 8 tables", PALETTE[4], "step"),
        ("05  Customer segmentation", "RFM scoring  ·  11 segments  ·  k-means check\n"
                                      "→ 7 figures, 6 tables", PALETTE[3], "step"),
        ("06  Dashboard", "Plotly / Dash  ·  4 linked views  ·  3 global filters\n"
                          "→ deployed analytical artefact", PALETTE[5], "output"),
    ]

    height = 1.16
    gap = 0.36
    y = 11.4 - 0.75

    for index, (title, detail, colour, kind) in enumerate(stages):
        style = ("round,pad=0.03,rounding_size=0.08" if kind == "step"
                 else "sawtooth,pad=0.03" if kind == "input"
                 else "round4,pad=0.03")
        box = FancyBboxPatch(
            (1.35, y - height), 7.3, height,
            boxstyle=style,
            facecolor=colour, edgecolor="white", linewidth=2,
            alpha=0.93 if kind == "step" else 0.80, zorder=3,
        )
        ax.add_patch(box)

        ax.text(5.0, y - 0.36, title, ha="center", va="center", fontsize=11.5,
                fontweight="bold", color="white", zorder=4)
        ax.text(5.0, y - 0.82, detail, ha="center", va="center", fontsize=8.6,
                color="white", zorder=4, linespacing=1.45)

        if index < len(stages) - 1:
            ax.annotate("", xy=(5.0, y - height - gap + 0.03),
                        xytext=(5.0, y - height - 0.02),
                        arrowprops=dict(arrowstyle="-|>", linewidth=2.1,
                                        color="#8896a6"), zorder=2)

        y -= height + gap

    ax.text(5.0, 11.15, "Analytical pipeline", ha="center", va="center",
            fontsize=14, fontweight="bold", color="#2b3a4a")

    save_figure(fig, "figure_3_2_analytical_workflow")


def main() -> None:
    print("=" * 70)
    print("STEP 00 - METHODOLOGY ASSETS")
    print("=" * 70)
    apply_plot_style()

    crispdm_mapping()
    dataset_attributes()
    tools_table()
    objectives_table()
    codebase_table()
    draw_crisp_dm()
    draw_workflow()

    print("\nStep 00 complete.")


if __name__ == "__main__":
    main()
