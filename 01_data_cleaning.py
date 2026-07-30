"""
01_data_cleaning.py
-------------------
Objective 1: Data Acquisition and Cleaning.

Loads the raw UCI Online Retail II workbook, profiles its data-quality issues,
applies a documented sequence of cleaning rules, and writes a tidy analysis-ready
dataset to disk.

Every cleaning decision is recorded in an audit log, which is exported as
`tables/table_4_2_cleaning_audit.csv` and reproduced as a table in Chapter 4 of
the thesis.  This makes the whole process reproducible: a reader can see exactly
how many records each rule removed and why.

Cleaning rules applied, in order:
    R1  Remove records with a missing Customer ID
    R2  Remove cancelled transactions (Invoice prefixed with 'C')
    R3  Remove non-product stock codes (POST, MANUAL, BANK CHARGES, ...)
    R4  Remove records with Quantity <= 0
    R5  Remove records with Price <= 0
    R6  Remove exact duplicate rows
    R7  Remove records with a missing Description

Derived columns created:
    TotalPrice, Year, Month, MonthName, Day, DayOfWeek, DayName, Hour,
    YearMonth, Date, IsWeekend

Usage:  python 01_data_cleaning.py
"""

import sys
import time

import numpy as np
import pandas as pd

from config import (
    CLEAN_CSV,
    CLEAN_PARQUET,
    PROCESSED_DIR,
    RAW_EXCEL,
    SHEET_NAMES,
    save_table,
)

# Stock codes that identify service or adjustment lines rather than physical
# products.  These inflate revenue figures and distort product-level analysis,
# so they are excluded from the product portfolio.
NON_PRODUCT_CODES = {
    "POST",       # postage
    "D",          # discount
    "DOT",        # dotcom postage
    "M",          # manual adjustment
    "m",          # manual adjustment (lower case variant)
    "C2",         # carriage
    "C3",         # carriage
    "BANK CHARGES",
    "AMAZONFEE",
    "S",          # samples
    "CRUK",       # charity donation
    "PADS",       # pads to match all cushions (service line)
    "B",          # adjust bad debt
    "TEST001",
    "TEST002",
    "ADJUST",
    "ADJUST2",
    "gift_0001_10",
    "gift_0001_20",
    "gift_0001_30",
    "gift_0001_40",
    "gift_0001_50",
}

MONTH_ORDER = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

DAY_ORDER = [
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday",
]


# ---------------------------------------------------------------------------
# Step 1 - Load
# ---------------------------------------------------------------------------

def load_raw_data() -> pd.DataFrame:
    """Read both worksheets of the source workbook into a single DataFrame.

    The workbook stores the two trading years on separate sheets.  They share an
    identical schema, so they are concatenated into one frame with a
    `SourceSheet` column retained for traceability.
    """
    print(f"Reading {RAW_EXCEL.name} ...")
    if not RAW_EXCEL.exists():
        sys.exit(
            f"ERROR: {RAW_EXCEL} not found.\n"
            "Download 'online+retail+ii.zip' from the UCI Machine Learning "
            "Repository and extract it into the data/ directory."
        )

    frames = []
    for sheet in SHEET_NAMES:
        started = time.time()
        frame = pd.read_excel(RAW_EXCEL, sheet_name=sheet, engine="openpyxl")
        frame["SourceSheet"] = sheet
        print(f"  {sheet}: {len(frame):,} rows  ({time.time() - started:.1f}s)")
        frames.append(frame)

    raw = pd.concat(frames, ignore_index=True)

    # Normalise the column names.  The published file uses 'Customer ID' with a
    # space, which is awkward to work with in SQL and in attribute access.
    raw = raw.rename(columns={"Customer ID": "CustomerID"})
    print(f"  combined: {len(raw):,} rows x {raw.shape[1]} columns")
    return raw


# ---------------------------------------------------------------------------
# Step 2 - Profile
# ---------------------------------------------------------------------------

def profile_raw_data(raw: pd.DataFrame) -> pd.DataFrame:
    """Produce the data-quality profile reported as Table 4.1 in the thesis."""
    profile = pd.DataFrame(
        {
            "Attribute": raw.columns,
            "DataType": [str(t) for t in raw.dtypes],
            "NonNull": [int(raw[c].notna().sum()) for c in raw.columns],
            "Missing": [int(raw[c].isna().sum()) for c in raw.columns],
            "MissingPct": [
                round(raw[c].isna().mean() * 100, 2) for c in raw.columns
            ],
            "UniqueValues": [int(raw[c].nunique(dropna=True)) for c in raw.columns],
        }
    )
    save_table(profile, "table_4_1_raw_profile")

    # Headline anomaly counts quoted in the narrative of Section 4.3.
    anomalies = pd.DataFrame(
        [
            ("Records in raw dataset", len(raw)),
            ("Missing Customer ID", int(raw["CustomerID"].isna().sum())),
            ("Missing Description", int(raw["Description"].isna().sum())),
            ("Cancelled invoices (prefix C)",
             int(raw["Invoice"].astype(str).str.startswith("C").sum())),
            ("Quantity <= 0", int((raw["Quantity"] <= 0).sum())),
            ("Price <= 0", int((raw["Price"] <= 0).sum())),
            ("Exact duplicate rows", int(raw.duplicated().sum())),
            ("Distinct stock codes", int(raw["StockCode"].nunique())),
            ("Distinct customers", int(raw["CustomerID"].nunique())),
            ("Distinct countries", int(raw["Country"].nunique())),
        ],
        columns=["Data quality check", "Count"],
    )
    save_table(anomalies, "table_4_2_anomaly_counts")
    return profile


# ---------------------------------------------------------------------------
# Step 3 - Clean
# ---------------------------------------------------------------------------

class CleaningAudit:
    """Records how many rows each cleaning rule removes.

    Keeping the audit in a small helper class means the cleaning function reads
    as a straightforward list of rules, while still producing a complete,
    publishable record of what happened to the data.
    """

    def __init__(self, starting_rows: int):
        self.starting_rows = starting_rows
        self.previous = starting_rows
        self.entries = []

    def record(self, rule: str, description: str, remaining: int) -> None:
        removed = self.previous - remaining
        self.entries.append(
            {
                "Rule": rule,
                "Cleaning step": description,
                "Records removed": removed,
                "% of raw": round(removed / self.starting_rows * 100, 2),
                "Records remaining": remaining,
            }
        )
        print(f"  {rule}  {description:<48} -{removed:>8,}  = {remaining:,}")
        self.previous = remaining

    def to_frame(self) -> pd.DataFrame:
        frame = pd.DataFrame(self.entries)
        total_removed = self.starting_rows - self.previous
        summary = pd.DataFrame(
            [
                {
                    "Rule": "",
                    "Cleaning step": "TOTAL REMOVED",
                    "Records removed": total_removed,
                    "% of raw": round(total_removed / self.starting_rows * 100, 2),
                    "Records remaining": self.previous,
                }
            ]
        )
        return pd.concat([frame, summary], ignore_index=True)


def clean_data(raw: pd.DataFrame) -> tuple:
    """Apply the seven cleaning rules and return (clean_df, audit_df)."""
    print("\nApplying cleaning rules:")
    df = raw.copy()
    audit = CleaningAudit(len(df))

    # R1 - Customer-level analysis (RFM segmentation) is impossible without a
    # customer identifier, so these records are dropped rather than imputed.
    df = df[df["CustomerID"].notna()]
    audit.record("R1", "Remove missing Customer ID", len(df))

    # R2 - Invoices beginning with 'C' are cancellations carrying negative
    # quantities.  They are removed so revenue is not double-counted.
    df = df[~df["Invoice"].astype(str).str.startswith("C")]
    audit.record("R2", "Remove cancelled invoices", len(df))

    # R3 - Service lines (postage, manual adjustments, bank charges) are not
    # products and would otherwise appear in the top-seller rankings.
    df = df[~df["StockCode"].astype(str).str.strip().isin(NON_PRODUCT_CODES)]
    audit.record("R3", "Remove non-product stock codes", len(df))

    # R4 / R5 - Zero or negative quantities and prices are data-entry errors
    # once cancellations have already been excluded.
    df = df[df["Quantity"] > 0]
    audit.record("R4", "Remove Quantity <= 0", len(df))

    df = df[df["Price"] > 0]
    audit.record("R5", "Remove Price <= 0", len(df))

    # R6 - Identical rows represent duplicated exports rather than genuine
    # repeat purchases of the same line on the same invoice.
    df = df.drop_duplicates()
    audit.record("R6", "Remove exact duplicate rows", len(df))

    # R7 - A handful of rows survive with no product description.
    df = df[df["Description"].notna()]
    audit.record("R7", "Remove missing Description", len(df))

    audit_df = audit.to_frame()
    save_table(audit_df, "table_4_3_cleaning_audit")
    return df, audit_df


# ---------------------------------------------------------------------------
# Step 4 - Enrich
# ---------------------------------------------------------------------------

def add_derived_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Add the transaction value and the temporal features used in Chapter 4."""
    print("\nCreating derived columns ...")
    df = df.copy()

    # Line-level revenue: the single most important derived measure.
    df["TotalPrice"] = (df["Quantity"] * df["Price"]).round(2)

    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    df["Date"] = df["InvoiceDate"].dt.date
    df["Year"] = df["InvoiceDate"].dt.year
    df["Month"] = df["InvoiceDate"].dt.month
    df["MonthName"] = pd.Categorical(
        df["InvoiceDate"].dt.strftime("%B"), categories=MONTH_ORDER, ordered=True
    )
    df["Day"] = df["InvoiceDate"].dt.day
    df["DayOfWeek"] = df["InvoiceDate"].dt.dayofweek  # Monday = 0
    df["DayName"] = pd.Categorical(
        df["InvoiceDate"].dt.strftime("%A"), categories=DAY_ORDER, ordered=True
    )
    df["Hour"] = df["InvoiceDate"].dt.hour
    df["YearMonth"] = df["InvoiceDate"].dt.to_period("M").astype(str)
    df["Quarter"] = df["InvoiceDate"].dt.quarter
    df["WeekOfYear"] = df["InvoiceDate"].dt.isocalendar().week.astype(int)
    df["IsWeekend"] = df["DayOfWeek"].isin([5, 6])

    # Tidy the text fields: trailing whitespace in descriptions creates
    # duplicate product names that are really the same item.
    df["Description"] = df["Description"].astype(str).str.strip().str.upper()
    df["StockCode"] = df["StockCode"].astype(str).str.strip().str.upper()
    df["CustomerID"] = df["CustomerID"].astype(int)

    print(f"  final shape: {df.shape[0]:,} rows x {df.shape[1]} columns")
    return df


# ---------------------------------------------------------------------------
# Step 5 - Summarise and persist
# ---------------------------------------------------------------------------

def summarise(df: pd.DataFrame) -> pd.DataFrame:
    """Build the headline dataset summary reported as Table 4.4."""
    span_start = df["InvoiceDate"].min()
    span_end = df["InvoiceDate"].max()

    summary = pd.DataFrame(
        [
            ("Transaction line items", f"{len(df):,}"),
            ("Unique invoices", f"{df['Invoice'].nunique():,}"),
            ("Unique products (stock codes)", f"{df['StockCode'].nunique():,}"),
            ("Unique customers", f"{df['CustomerID'].nunique():,}"),
            ("Countries represented", f"{df['Country'].nunique():,}"),
            ("First transaction", span_start.strftime("%d %B %Y")),
            ("Last transaction", span_end.strftime("%d %B %Y")),
            ("Period covered (days)", f"{(span_end - span_start).days:,}"),
            ("Total revenue", f"£{df['TotalPrice'].sum():,.2f}"),
            ("Total units sold", f"{int(df['Quantity'].sum()):,}"),
            ("Mean line value", f"£{df['TotalPrice'].mean():,.2f}"),
            ("Median line value", f"£{df['TotalPrice'].median():,.2f}"),
            ("Mean units per line", f"{df['Quantity'].mean():,.2f}"),
            ("Mean unit price", f"£{df['Price'].mean():,.2f}"),
        ],
        columns=["Metric", "Value"],
    )
    save_table(summary, "table_4_4_dataset_summary")

    print("\nDataset summary")
    print("-" * 52)
    for _, row in summary.iterrows():
        print(f"  {row['Metric']:<32} {row['Value']:>18}")
    return summary


def persist(df: pd.DataFrame) -> None:
    """Write the cleaned dataset to Parquet (fast) and CSV (portable)."""
    print("\nWriting cleaned dataset ...")

    # MonthName / DayName are categorical; convert to plain strings so the
    # files load identically regardless of pandas version.
    out = df.copy()
    out["MonthName"] = out["MonthName"].astype(str)
    out["DayName"] = out["DayName"].astype(str)
    out["Date"] = out["Date"].astype(str)

    out.to_parquet(CLEAN_PARQUET, index=False)
    print(f"  {CLEAN_PARQUET.name}  "
          f"({CLEAN_PARQUET.stat().st_size / 1_048_576:.1f} MB)")

    out.to_csv(CLEAN_CSV, index=False)
    print(f"  {CLEAN_CSV.name}  "
          f"({CLEAN_CSV.stat().st_size / 1_048_576:.1f} MB)")


def main() -> None:
    print("=" * 70)
    print("STEP 01 - DATA ACQUISITION AND CLEANING")
    print("=" * 70)

    raw = load_raw_data()
    profile_raw_data(raw)
    clean, _ = clean_data(raw)
    enriched = add_derived_columns(clean)
    summarise(enriched)
    persist(enriched)

    print("\nStep 01 complete.")


if __name__ == "__main__":
    main()
