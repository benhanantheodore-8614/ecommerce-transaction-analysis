"""
02_database_setup.py
--------------------
Objective 2: Database Setup and Initial Exploration.

Loads the cleaned dataset into a SQLite database, builds indexes on the columns
used most heavily in joins and grouping, then executes every query in
`queries.sql` and writes each result set to `tables/` as a CSV.

SQLite is used because it ships with the Python standard library, requires no
server process, and stores the whole database in a single portable file.  That
keeps the workflow reproducible on any machine without an installation step,
which is one of the accessibility criteria set out in Chapter 1.

The parser splits `queries.sql` on its `-- Qn  Title` comment headers, so the
SQL file remains a valid, independently runnable script while still being
machine-readable from Python.

Usage:  python 02_database_setup.py
"""

import re
import sqlite3
import sys
import time

import pandas as pd

from config import CLEAN_PARQUET, DATABASE, PROJECT_ROOT, save_table

QUERY_FILE = PROJECT_ROOT / "src" / "queries.sql"

TABLE_NAME = "transactions"

# Columns indexed to accelerate the GROUP BY clauses used across queries.
INDEXED_COLUMNS = [
    "CustomerID",
    "StockCode",
    "Invoice",
    "YearMonth",
    "Country",
    "Hour",
    "DayOfWeek",
]

# Maps each query number to the file name its results are written under, and
# to the table number it carries in the thesis.  Queries not listed here are
# still executed and saved, using a default name.
OUTPUT_NAMES = {
    "Q1": "sql_q1_business_summary",
    "Q2": "sql_q2_top20_products_by_revenue",
    "Q3": "sql_q3_top20_products_by_units",
    "Q4": "sql_q4_monthly_revenue",
    "Q5": "sql_q5_revenue_by_weekday",
    "Q6": "sql_q6_revenue_by_hour",
    "Q7": "sql_q7_revenue_by_country",
    "Q8": "sql_q8_top20_customers",
    "Q9": "sql_q9_order_value_bands",
    "Q10": "sql_q10_purchase_frequency",
    "Q11": "sql_q11_pareto_concentration",
    "Q12": "sql_q12_new_vs_returning",
}

# Result sets small enough to print in full to the console when the script runs.
PREVIEW_ROWS = 10


# ---------------------------------------------------------------------------
# Database construction
# ---------------------------------------------------------------------------

def build_database() -> None:
    """Create the SQLite database from the cleaned Parquet file."""
    if not CLEAN_PARQUET.exists():
        sys.exit("ERROR: run 01_data_cleaning.py first.")

    print(f"Loading {CLEAN_PARQUET.name} ...")
    df = pd.read_parquet(CLEAN_PARQUET)

    # SQLite has no boolean type; store the weekend flag as 0/1.
    df["IsWeekend"] = df["IsWeekend"].astype(int)

    # Timestamps are written as ISO-8601 text, which sorts and compares
    # correctly in SQLite without any special handling.
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"]).dt.strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    if DATABASE.exists():
        DATABASE.unlink()  # rebuild from scratch so reruns are deterministic

    print(f"Writing {len(df):,} rows to {DATABASE.name} ...")
    started = time.time()
    with sqlite3.connect(DATABASE) as conn:
        df.to_sql(TABLE_NAME, conn, index=False, if_exists="replace",
                  chunksize=50_000)

        print("Creating indexes ...")
        for column in INDEXED_COLUMNS:
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{column.lower()} "
                f"ON {TABLE_NAME}({column});"
            )
        conn.commit()

    size_mb = DATABASE.stat().st_size / 1_048_576
    print(f"  database built in {time.time() - started:.1f}s ({size_mb:.1f} MB)")


def describe_schema() -> pd.DataFrame:
    """Export the database schema as Table 4.5 of the thesis."""
    with sqlite3.connect(DATABASE) as conn:
        schema = pd.read_sql_query(f"PRAGMA table_info({TABLE_NAME});", conn)

    schema = schema[["cid", "name", "type"]].rename(
        columns={"cid": "#", "name": "Column", "type": "SQLite type"}
    )
    schema["#"] = schema["#"] + 1
    save_table(schema, "table_4_5_database_schema")
    return schema


# ---------------------------------------------------------------------------
# Query execution
# ---------------------------------------------------------------------------

def parse_queries(path=QUERY_FILE) -> list:
    """Split queries.sql into a list of (id, title, sql) tuples.

    Each query in the file is preceded by a banner comment of the form
    `-- Q7  Revenue by country`, which supplies both the identifier and the
    human-readable title used in console output and CSV file names.
    """
    text = path.read_text(encoding="utf-8")

    # Locate every banner header and use their positions to slice the file.
    header = re.compile(r"^--\s+(Q\d+)\s+(.+?)\s*$", re.MULTILINE)
    matches = list(header.finditer(text))
    if not matches:
        sys.exit(f"ERROR: no '-- Qn Title' headers found in {path.name}")

    queries = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block = text[start:end]

        # Discard the remaining comment lines and the trailing rule of dashes,
        # leaving executable SQL only.
        statement = "\n".join(
            line for line in block.splitlines()
            if not line.strip().startswith("--")
        ).strip()

        if statement:
            queries.append((match.group(1), match.group(2).strip(), statement))

    return queries


def run_queries() -> dict:
    """Execute every parsed query and save its result set."""
    queries = parse_queries()
    print(f"\nExecuting {len(queries)} SQL queries from {QUERY_FILE.name}")
    print("=" * 70)

    results = {}
    with sqlite3.connect(DATABASE) as conn:
        for query_id, title, statement in queries:
            started = time.time()
            frame = pd.read_sql_query(statement, conn)
            elapsed = time.time() - started

            print(f"\n{query_id}: {title}")
            print(f"   {len(frame):,} rows returned in {elapsed:.2f}s")

            name = OUTPUT_NAMES.get(query_id, f"sql_{query_id.lower()}")
            save_table(frame, name)
            results[query_id] = frame

            if len(frame) <= PREVIEW_ROWS:
                print(frame.to_string(index=False, max_colwidth=34))
            else:
                print(frame.head(5).to_string(index=False, max_colwidth=34))
                print(f"   ... {len(frame) - 5:,} further rows")

    return results


def report_pareto(results: dict) -> None:
    """Read the Pareto milestones out of the Q11 result set.

    Q11 returns one row per product with a running share of revenue.  The
    milestones extracted here (the share of the catalogue required to reach
    50%, 80% and 90% of revenue) are quoted directly in Chapter 5.
    """
    if "Q11" not in results:
        return

    pareto = results["Q11"]
    milestones = []
    for threshold in (50, 80, 90, 95):
        reached = pareto[pareto["cumulative_revenue_pct"] >= threshold]
        if reached.empty:
            continue
        row = reached.iloc[0]
        milestones.append(
            {
                "Revenue threshold": f"{threshold}%",
                "Products required": int(row["rank"]),
                "% of catalogue": round(float(row["cumulative_products_pct"]), 2),
            }
        )

    frame = pd.DataFrame(milestones)
    save_table(frame, "table_4_6_pareto_milestones")

    print("\nRevenue concentration milestones")
    print("-" * 52)
    print(frame.to_string(index=False))


def main() -> None:
    print("=" * 70)
    print("STEP 02 - DATABASE SETUP AND SQL EXPLORATION")
    print("=" * 70)

    build_database()
    describe_schema()
    results = run_queries()
    report_pareto(results)

    print("\nStep 02 complete.")


if __name__ == "__main__":
    main()
