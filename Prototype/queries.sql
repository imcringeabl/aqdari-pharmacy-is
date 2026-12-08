-- AqDari Pharmacy IS: business SQL queries (SQLite)
-- Each query starts with "-- name:" and "-- question:" lines; the app reads them from this file.

-- name: Q1 Monthly revenue vs revenue lost to stock-outs
-- question: How much money do we lose each month because items are out of stock?
WITH sold AS (
    SELECT substr(s.sold_at, 1, 7) AS month,
           SUM(si.qty * si.unit_price_kzt) AS revenue_kzt,
           SUM(si.qty) AS units_sold
    FROM sales s JOIN sale_items si ON si.sale_id = s.sale_id
    GROUP BY month
), lost AS (
    SELECT substr(e.requested_at, 1, 7) AS month,
           SUM(e.qty * p.unit_price_kzt) AS lost_revenue_kzt,
           SUM(e.qty) AS units_lost
    FROM stockout_events e JOIN products p ON p.product_id = e.product_id
    GROUP BY month
)
SELECT sold.month,
       sold.revenue_kzt,
       COALESCE(lost.lost_revenue_kzt, 0) AS lost_revenue_kzt,
       ROUND(100.0 * COALESCE(lost.units_lost, 0) / (sold.units_sold + COALESCE(lost.units_lost, 0)), 1) AS lost_demand_pct
FROM sold LEFT JOIN lost ON lost.month = sold.month
ORDER BY sold.month;

-- name: Q2 Top 10 products by lost revenue
-- question: Which products cause the biggest stock-out losses, and who supplies them?
SELECT p.name AS product,
       p.category,
       sp.name AS supplier,
       SUM(e.qty) AS units_lost,
       SUM(e.qty * p.unit_price_kzt) AS lost_revenue_kzt
FROM stockout_events e
JOIN products p  ON p.product_id = e.product_id
JOIN suppliers sp ON sp.supplier_id = p.supplier_id
GROUP BY p.product_id
ORDER BY lost_revenue_kzt DESC
LIMIT 10;

-- name: Q3 Stock-out rate by branch
-- question: Which branches run out of stock most often?
SELECT ph.name AS branch,
       ph.district,
       ROUND(100.0 * SUM(CASE WHEN s.qty_on_hand = 0 THEN 1 ELSE 0 END) / COUNT(*), 1) AS stockout_rate_pct,
       (SELECT SUM(qty) FROM stockout_events e WHERE e.pharmacy_id = ph.pharmacy_id) AS units_lost
FROM inventory_snapshots s
JOIN pharmacies ph ON ph.pharmacy_id = s.pharmacy_id
GROUP BY ph.pharmacy_id
ORDER BY stockout_rate_pct DESC;

-- name: Q4 Revenue per sales channel by quarter
-- question: How fast is the app-pickup channel growing compared with in-store sales?
SELECT substr(sold_at, 1, 4) || '-Q' || ((CAST(substr(sold_at, 6, 2) AS INTEGER) + 2) / 3) AS quarter,
       channel,
       COUNT(*) AS orders,
       SUM(total_kzt) AS revenue_kzt,
       ROUND(100.0 * SUM(total_kzt) / SUM(SUM(total_kzt)) OVER (PARTITION BY substr(sold_at, 1, 4) || ((CAST(substr(sold_at, 6, 2) AS INTEGER) + 2) / 3)), 1) AS share_pct
FROM sales
GROUP BY quarter, channel
ORDER BY quarter, revenue_kzt DESC;

-- name: Q5 Repeat-customer rate by branch (last 90 days)
-- question: What share of identified customers came back at least twice in the last 90 days?
WITH recent AS (
    SELECT pharmacy_id, customer_id, COUNT(*) AS visits
    FROM sales
    WHERE customer_id IS NOT NULL
      AND sold_at >= date((SELECT MAX(sold_at) FROM sales), '-90 days')
    GROUP BY pharmacy_id, customer_id
)
SELECT ph.name AS branch,
       COUNT(*) AS customers,
       SUM(CASE WHEN visits >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
       ROUND(100.0 * SUM(CASE WHEN visits >= 2 THEN 1 ELSE 0 END) / COUNT(*), 1) AS repeat_rate_pct
FROM recent JOIN pharmacies ph ON ph.pharmacy_id = recent.pharmacy_id
GROUP BY ph.pharmacy_id
ORDER BY repeat_rate_pct DESC;

-- name: Q6 Supplier delivery performance
-- question: Which suppliers deliver late, and how long does a purchase order take from creation to receipt?
SELECT sp.name AS supplier,
       sp.lead_time_days AS promised_days,
       COUNT(*) AS orders_received,
       ROUND(AVG(julianday(po.received_date) - julianday(date(po.created_at))), 1) AS avg_cycle_days,
       ROUND(100.0 * SUM(CASE WHEN po.received_date <= po.expected_date THEN 1 ELSE 0 END) / COUNT(*), 1) AS on_time_pct
FROM purchase_orders po
JOIN suppliers sp ON sp.supplier_id = po.supplier_id
WHERE po.status = 'Received'
GROUP BY sp.supplier_id
ORDER BY on_time_pct;

-- name: Q7 Items below reorder point right now
-- question: What must be reordered today, branch by branch?
SELECT ph.name AS branch,
       p.name AS product,
       i.qty_on_hand,
       i.reorder_point,
       sp.name AS supplier
FROM inventory i
JOIN pharmacies ph ON ph.pharmacy_id = i.pharmacy_id
JOIN products p    ON p.product_id = i.product_id
JOIN suppliers sp  ON sp.supplier_id = p.supplier_id
WHERE i.qty_on_hand < i.reorder_point
ORDER BY ph.pharmacy_id, i.qty_on_hand;

-- name: Q8 Gross margin by category
-- question: Which categories earn the most margin (so they deserve the highest service level)?
SELECT p.category,
       SUM(si.qty * si.unit_price_kzt) AS revenue_kzt,
       SUM(si.qty * (si.unit_price_kzt - p.unit_cost_kzt)) AS gross_margin_kzt,
       ROUND(100.0 * SUM(si.qty * (si.unit_price_kzt - p.unit_cost_kzt)) / SUM(si.qty * si.unit_price_kzt), 1) AS margin_pct
FROM sale_items si JOIN products p ON p.product_id = si.product_id
GROUP BY p.category
ORDER BY gross_margin_kzt DESC;
