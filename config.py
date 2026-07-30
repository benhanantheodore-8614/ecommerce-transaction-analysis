"""
config.py
---------
Shared configuration for the exploratory analysis of the UCI Online Retail II
dataset.  Every other script in this project imports its paths and plotting
defaults from here, so that output locations and figure styling are defined in
exactly one place.

Project : Exploratory Analysis of E-Commerce Transactional Data
Author  : Benhanan Theodore
"""

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt

# ---------------------------------------------------------------------------
# Directory layout
# ---------------------------------------------------------------------------
# All paths are derived from the location of this file, so the project can be
# moved or cloned to any machine without editing a single path.

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"
PROCESSED_DIR = DATA_DIR / "processed"
FIGURES_DIR = PROJECT_ROOT / "figures"
TABLES_DIR = PROJECT_ROOT / "tables"

RAW_EXCEL = DATA_DIR / "online_retail_II.xlsx"
CLEAN_PARQUET = PROCESSED_DIR / "retail_clean.parquet"
CLEAN_CSV = PROCESSED_DIR / "retail_clean.csv"
DATABASE = PROCESSED_DIR / "retail.db"

for _directory in (PROCESSED_DIR, FIGURES_DIR, TABLES_DIR):
    _directory.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Analysis constants
# ---------------------------------------------------------------------------

# The two worksheets in the source workbook cover consecutive trading years.
SHEET_NAMES = ["Year 2009-2010", "Year 2010-2011"]

# Reference date for the Recency calculation in the RFM analysis.  Recency is
# measured relative to the day after the final transaction in the dataset, so
# that the most recent customers score 1 day rather than 0.
RECENCY_OFFSET_DAYS = 1

# Currency symbol used in figure axis labels and table headings.
CURRENCY = "£"  # GBP

RANDOM_STATE = 42

# ---------------------------------------------------------------------------
# Figure styling
# ---------------------------------------------------------------------------
# Figures are written at 300 dpi so they remain sharp when placed at half-page
# or full-page width in the thesis document.

FIG_DPI = 300
FIG_FORMAT = "png"

# Half-page and full-page figure sizes in inches, chosen to match an A4 page
# with 3 cm / 2 cm side margins (usable width approx. 16 cm = 6.3 in).
FIGSIZE_HALF = (9, 5)
FIGSIZE_FULL = (9, 7)
FIGSIZE_WIDE = (11, 5)

# A colour-blind-safe qualitative palette, used consistently across every
# figure so that the same concept keeps the same colour throughout the thesis.
PALETTE = [
    "#4C72B0",  # blue
    "#DD8452",  # orange
    "#55A868",  # green
    "#C44E52",  # red
    "#8172B3",  # purple
    "#937860",  # brown
    "#DA8BC3",  # pink
    "#8C8C8C",  # grey
]

ACCENT = "#C44E52"
NEUTRAL = "#8C8C8C"

# An extended twelve-colour palette for the customer segment charts.  The main
# PALETTE holds only eight entries, which would force colours to repeat across
# the eleven RFM segments and make the legend ambiguous, so segment plots draw
# from this list instead.  Hues are ordered so that adjacent segments in the
# legend remain distinguishable.
SEGMENT_PALETTE = [
    "#1F4E79",  # deep blue      - Champions
    "#4C72B0",  # blue           - Loyal Customers
    "#55A868",  # green          - Potential Loyalists
    "#8CC63F",  # lime           - New Customers
    "#C9B037",  # gold           - Promising
    "#DD8452",  # orange         - Need Attention
    "#B5651D",  # brown-orange   - About to Sleep
    "#C44E52",  # red            - At Risk
    "#7B1F2B",  # dark red       - Cannot Lose Them
    "#8172B3",  # purple         - Hibernating
    "#5B6B7C",  # slate          - Lost
    "#B0B0B0",  # grey           - Other
]


def apply_plot_style() -> None:
    """Apply the project-wide Matplotlib styling.

    Called at the top of every analysis script so that all figures share the
    same fonts, colours and grid treatment.
    """
    matplotlib.use("Agg")  # non-interactive backend: write files, no windows
    plt.rcParams.update(
        {
            "figure.dpi": 110,
            "savefig.dpi": FIG_DPI,
            "savefig.bbox": "tight",
            "font.family": "serif",
            "font.serif": ["Times New Roman", "DejaVu Serif"],
            # Figures are placed at roughly 9 cm wide in the thesis, well under
            # the full text column, so type is set larger than would suit a
            # full-width figure in order to stay legible once scaled down.
            "font.size": 15,
            "axes.titlesize": 18,
            "axes.titleweight": "bold",
            "axes.labelsize": 15,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.alpha": 0.3,
            "grid.linestyle": "--",
            "legend.frameon": False,
            "legend.fontsize": 13,
            "xtick.labelsize": 13,
            "ytick.labelsize": 13,
            "axes.prop_cycle": plt.cycler(color=PALETTE),
        }
    )


def save_figure(fig, name: str) -> Path:
    """Save *fig* into the figures directory under *name* and close it.

    Returns the path written, so calling code can log it.
    """
    path = FIGURES_DIR / f"{name}.{FIG_FORMAT}"
    fig.savefig(path, dpi=FIG_DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"  [figure] {path.name}")
    return path


def save_table(df, name: str, index: bool = False) -> Path:
    """Save *df* as a CSV in the tables directory for insertion into the thesis."""
    path = TABLES_DIR / f"{name}.csv"
    df.to_csv(path, index=index)
    print(f"  [table ] {path.name}")
    return path


def money(value: float) -> str:
    """Format *value* as a GBP string with thousands separators."""
    return f"{CURRENCY}{value:,.2f}"
