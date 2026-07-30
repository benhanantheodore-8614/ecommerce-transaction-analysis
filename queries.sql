-- ===========================================================================
-- queries.sql
-- ---------------------------------------------------------------------------
-- Objective 2: Database Setup and Initial Exploration.
--
-- The SQL layer of the workflow.  Each query below is named with a Q-number
-- that is referenced from Chapter 4 of the thesis and is executed by
-- 02_database_setup.py, which writes every result set to tables/ as a CSV.
--
-- Target engine: SQLite 3 (bundled with the Python standard library, so the
-- workflow requires no database server installation).
--
-- Schema of the `transactions` table:
--   Invoice       TEXT     invoice number
--   StockCode     TEXT     product identifier
--   Description   TEXT     product name
--   Quantity      INTEGER  units purchased on the line
--   InvoiceDate   TEXT     ISO-8601 timestamp
--   Price         REAL     unit price in GBP
--   CustomerID    INTEGER  customer identifier
--   Country       TEXT     country of customer residence
--   TotalPrice    REAL     Quantity * Price
--   Year, Month, Day, Hour, DayOfWeek, Quarter, WeekOfYear  INTEGER
--   MonthName, DayName, YearMonth, Date                     TEXT
--   IsWeekend                                               INTEGER
-- ===========================================================================


-- ---------------------------------------------------------------------------
-- Q1  Overall business summary
-- Establishes the headline scale of the dataset: how many transactions,
-- invoices, products and customers there are, and what they are worth.
-- ---------------------------------------------------------------------------
SELECT
    COUNT(*)                          AS line_items,
    COUNT(DISTINCT Invoice)           AS invoices,
    COUNT(DISTINCT StockCode)         AS products,
    COUNT(DISTINCT CustomerID)        AS customers,
    COUNT(DISTINCT Country)           AS countries,
    ROUND(SUM(TotalPrice), 2)         AS total_revenue,
    SUM(Quantity)                     AS total_units,
    ROUND(AVG(TotalPrice), 2)         AS mean_line_value,
    MIN(Date)                         AS first_date,
    MAX(Date)                         AS last_date
FROM transactions;


-- ---------------------------------------------------------------------------
-- Q2  Top 20 products by revenue
-- Answers the first half of Research Question 2: which products actually
-- generate the money, as opposed to which simply move the most units.
-- ---------------------------------------------------------------------------
SELECT
    StockCode,
    MAX(Description)                          AS description,
    SUM(Quantity)                             AS units_sold,
    COUNT(DISTINCT Invoice)                   AS orders,
    COUNT(DISTINCT CustomerID)                AS customers,
    ROUND(AVG(Price), 2)                      AS mean_unit_price,
    ROUND(SUM(TotalPrice), 2)                 AS revenue
FROM transactions
GROUP BY StockCode
ORDER BY revenue DESC
LIMIT 20;


-- ---------------------------------------------------------------------------
-- Q3  Top 20 products by units sold
-- The volume counterpart to Q2.  Comparing the two lists shows that
-- high-volume and high-value products are not the same set.
-- ---------------------------------------------------------------------------
SELECT
    StockCode,
    MAX(Description)                          AS description,
    SUM(Quantity)                             AS units_sold,
    ROUND(SUM(TotalPrice), 2)                 AS revenue,
    ROUND(AVG(Price), 2)                      AS mean_unit_price
FROM transactions
GROUP BY StockCode
ORDER BY units_sold DESC
LIMIT 20;


-- ---------------------------------------------------------------------------
-- Q4  Monthly revenue trend
-- Feeds the time-series plot and the seasonal decomposition in Section 4.5.
-- ---------------------------------------------------------------------------
SELECT
    YearMonth                                 AS year_month,
    COUNT(DISTINCT Invoice)                   AS orders,
    COUNT(DISTINCT CustomerID)                AS active_customers,
    SUM(Quantity)                             AS units,
    ROUND(SUM(TotalPrice), 2)                 AS revenue,
    ROUND(SUM(TotalPrice) / COUNT(DISTINCT Invoice), 2) AS mean_order_value
FROM transactions
GROUP BY YearMonth
ORDER BY YearMonth;


-- ---------------------------------------------------------------------------
-- Q5  Revenue by day of week
-- Note the ordering expression: SQLite has no native weekday ordering, so
-- DayOfWeek (Monday = 0) is used to keep the days in calendar sequence.
-- ---------------------------------------------------------------------------
SELECT
    DayName                                   AS day_name,
    DayOfWeek                                 AS day_index,
    COUNT(DISTINCT Invoice)                   AS orders,
    ROUND(SUM(TotalPrice), 2)                 AS revenue,
    ROUND(SUM(TotalPrice) / COUNT(DISTINCT Invoice), 2) AS mean_order_value
FROM transactions
GROUP BY DayName, DayOfWeek
ORDER BY day_index;


-- ---------------------------------------------------------------------------
-- Q6  Revenue by hour of day
-- Establishes the trading window and the intraday peak.
-- ---------------------------------------------------------------------------
SELECT
    Hour                                      AS hour_of_day,
    COUNT(DISTINCT Invoice)                   AS orders,
    ROUND(SUM(TotalPrice), 2)                 AS revenue,
    ROUND(SUM(TotalPrice) / COUNT(DISTINCT Invoice), 2) AS mean_order_value
FROM transactions
GROUP BY Hour
ORDER BY hour_of_day;


-- ---------------------------------------------------------------------------
-- Q7  Revenue by country
-- Quantifies the dominance of the domestic UK market over export orders.
-- ---------------------------------------------------------------------------
SELECT
    Country                                   AS country,
    COUNT(DISTINCT CustomerID)                AS customers,
    COUNT(DISTINCT Invoice)                   AS orders,
    ROUND(SUM(TotalPrice), 2)                 AS revenue,
    ROUND(100.0 * SUM(TotalPrice) /
          (SELECT SUM(TotalPrice) FROM transactions), 2) AS revenue_share_pct
FROM transactions
GROUP BY Country
ORDER BY revenue DESC;


-- ---------------------------------------------------------------------------
-- Q8  Top 20 customers by lifetime spend
-- Previews the concentration of value that the RFM analysis formalises.
-- ---------------------------------------------------------------------------
SELECT
    CustomerID                                AS customer_id,
    MAX(Country)                              AS country,
    COUNT(DISTINCT Invoice)                   AS orders,
    SUM(Quantity)                             AS units,
    ROUND(SUM(TotalPrice), 2)                 AS lifetime_value,
    ROUND(SUM(TotalPrice) / COUNT(DISTINCT Invoice), 2) AS mean_order_value,
    MIN(Date)                                 AS first_purchase,
    MAX(Date)                                 AS last_purchase
FROM transactions
GROUP BY CustomerID
ORDER BY lifetime_value DESC
LIMIT 20;


-- ---------------------------------------------------------------------------
-- Q9  Order value distribution by band
-- A CASE expression buckets invoices into value bands, showing how many small
-- orders the retailer processes relative to large ones.
-- ---------------------------------------------------------------------------
WITH invoice_totals AS (
    SELECT Invoice, SUM(TotalPrice) AS invoice_value
    FROM transactions
    GROUP BY Invoice
)
SELECT
    CASE
        WHEN invoice_value <   50 THEN 'A. Under 50'
        WHEN invoice_value <  100 THEN 'B. 50 to 100'
        WHEN invoice_value <  250 THEN 'C. 100 to 250'
        WHEN invoice_value <  500 THEN 'D. 250 to 500'
        WHEN invoice_value < 1000 THEN 'E. 500 to 1000'
        ELSE                           'F. 1000 and over'
    END                                       AS value_band,
    COUNT(*)                                  AS orders,
    ROUND(SUM(invoice_value), 2)              AS revenue,
    ROUND(AVG(invoice_value), 2)              AS mean_order_value
FROM invoice_totals
GROUP BY value_band
ORDER BY value_band;


-- ---------------------------------------------------------------------------
-- Q10  Customer purchase frequency distribution
-- Counts how many customers placed exactly one order, two orders, and so on.
-- This is the evidence base for the one-time-buyer finding in Chapter 5.
-- ---------------------------------------------------------------------------
WITH customer_orders AS (
    SELECT CustomerID, COUNT(DISTINCT Invoice) AS order_count
    FROM transactions
    GROUP BY CustomerID
)
SELECT
    CASE
        WHEN order_count =  1        THEN 'A. 1 order'
        WHEN order_count =  2        THEN 'B. 2 orders'
        WHEN order_count <= 5        THEN 'C. 3 to 5 orders'
        WHEN order_count <= 10       THEN 'D. 6 to 10 orders'
        WHEN order_count <= 20       THEN 'E. 11 to 20 orders'
        ELSE                              'F. Over 20 orders'
    END                                       AS frequency_band,
    COUNT(*)                                  AS customers,
    ROUND(100.0 * COUNT(*) /
          (SELECT COUNT(DISTINCT CustomerID) FROM transactions), 2) AS pct_of_customers
FROM customer_orders
GROUP BY frequency_band
ORDER BY frequency_band;


-- ---------------------------------------------------------------------------
-- Q11  Revenue concentration (Pareto check)
-- A window function ranks products by revenue and accumulates their share, so
-- the proportion of the catalogue needed to reach 80% of revenue can be read
-- directly.  This directly tests Research Question 2.
-- ---------------------------------------------------------------------------
WITH product_revenue AS (
    SELECT StockCode,
           MAX(Description)  AS description,
           SUM(TotalPrice)   AS revenue
    FROM transactions
    GROUP BY StockCode
),
ranked AS (
    SELECT
        StockCode,
        description,
        revenue,
        ROW_NUMBER() OVER (ORDER BY revenue DESC)                    AS rank,
        SUM(revenue) OVER (ORDER BY revenue DESC
                           ROWS BETWEEN UNBOUNDED PRECEDING
                                    AND CURRENT ROW)                 AS cumulative_revenue,
        SUM(revenue) OVER ()                                         AS total_revenue,
        COUNT(*)     OVER ()                                         AS total_products
    FROM product_revenue
)
SELECT
    rank,
    StockCode,
    description,
    ROUND(revenue, 2)                                          AS revenue,
    ROUND(100.0 * cumulative_revenue / total_revenue, 2)       AS cumulative_revenue_pct,
    ROUND(100.0 * rank / total_products, 2)                    AS cumulative_products_pct
FROM ranked
ORDER BY rank;


-- ---------------------------------------------------------------------------
-- Q12  Monthly new versus returning customers
-- A correlated subquery identifies each customer's first purchase month, which
-- separates acquisition from repeat business in the monthly revenue series.
-- ---------------------------------------------------------------------------
WITH first_purchase AS (
    SELECT CustomerID, MIN(YearMonth) AS cohort_month
    FROM transactions
    GROUP BY CustomerID
)
SELECT
    t.YearMonth                                               AS year_month,
    SUM(CASE WHEN f.cohort_month = t.YearMonth THEN 1 ELSE 0 END) AS new_customer_lines,
    COUNT(DISTINCT CASE WHEN f.cohort_month = t.YearMonth
                        THEN t.CustomerID END)                AS new_customers,
    COUNT(DISTINCT CASE WHEN f.cohort_month < t.YearMonth
                        THEN t.CustomerID END)                AS returning_customers,
    ROUND(SUM(t.TotalPrice), 2)                               AS revenue
FROM transactions t
JOIN first_purchase f ON f.CustomerID = t.CustomerID
GROUP BY t.YearMonth
ORDER BY t.YearMonth;
