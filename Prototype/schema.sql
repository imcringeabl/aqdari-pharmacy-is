-- AqDari Pharmacy IS: database schema (SQLite)
PRAGMA foreign_keys = ON;

CREATE TABLE pharmacies (
    pharmacy_id   INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    city          TEXT NOT NULL,
    district      TEXT NOT NULL
);

CREATE TABLE suppliers (
    supplier_id     INTEGER PRIMARY KEY,
    name            TEXT NOT NULL,
    lead_time_days  INTEGER NOT NULL,      -- contractual lead time
    email           TEXT
);

CREATE TABLE products (
    product_id       INTEGER PRIMARY KEY,
    name             TEXT NOT NULL,
    category         TEXT NOT NULL,
    unit_price_kzt   INTEGER NOT NULL,
    unit_cost_kzt    INTEGER NOT NULL,
    is_prescription  INTEGER NOT NULL DEFAULT 0,
    supplier_id      INTEGER NOT NULL REFERENCES suppliers(supplier_id)
);

CREATE TABLE customers (
    customer_id       INTEGER PRIMARY KEY,
    full_name         TEXT NOT NULL,
    phone             TEXT,
    home_pharmacy_id  INTEGER REFERENCES pharmacies(pharmacy_id),
    loyalty_card      INTEGER NOT NULL DEFAULT 0,
    registered_on     TEXT
);

CREATE TABLE sales (
    sale_id      INTEGER PRIMARY KEY,
    sold_at      TEXT NOT NULL,
    pharmacy_id  INTEGER NOT NULL REFERENCES pharmacies(pharmacy_id),
    customer_id  INTEGER REFERENCES customers(customer_id),   -- NULL = anonymous walk-in
    channel      TEXT NOT NULL CHECK (channel IN ('In-store','App pickup','Phone delivery')),
    total_kzt    INTEGER NOT NULL
);

CREATE TABLE sale_items (
    sale_item_id    INTEGER PRIMARY KEY,
    sale_id         INTEGER NOT NULL REFERENCES sales(sale_id),
    product_id      INTEGER NOT NULL REFERENCES products(product_id),
    qty             INTEGER NOT NULL CHECK (qty > 0),
    unit_price_kzt  INTEGER NOT NULL
);

-- current stock per branch and product
CREATE TABLE inventory (
    pharmacy_id    INTEGER NOT NULL REFERENCES pharmacies(pharmacy_id),
    product_id     INTEGER NOT NULL REFERENCES products(product_id),
    qty_on_hand    INTEGER NOT NULL,
    reorder_point  INTEGER NOT NULL,
    updated_on     TEXT,
    PRIMARY KEY (pharmacy_id, product_id)
);

-- weekly (Sunday close) stock levels, used for stock-out-rate history
CREATE TABLE inventory_snapshots (
    snapshot_date  TEXT NOT NULL,
    pharmacy_id    INTEGER NOT NULL REFERENCES pharmacies(pharmacy_id),
    product_id     INTEGER NOT NULL REFERENCES products(product_id),
    qty_on_hand    INTEGER NOT NULL,
    PRIMARY KEY (snapshot_date, pharmacy_id, product_id)
);

-- a customer asked for an item that was not in stock (lost sale)
CREATE TABLE stockout_events (
    event_id      INTEGER PRIMARY KEY,
    requested_at  TEXT NOT NULL,
    pharmacy_id   INTEGER NOT NULL REFERENCES pharmacies(pharmacy_id),
    product_id    INTEGER NOT NULL REFERENCES products(product_id),
    qty           INTEGER NOT NULL,
    outcome       TEXT
);

CREATE TABLE purchase_orders (
    po_id          INTEGER PRIMARY KEY,
    supplier_id    INTEGER NOT NULL REFERENCES suppliers(supplier_id),
    pharmacy_id    INTEGER NOT NULL REFERENCES pharmacies(pharmacy_id),
    created_at     TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('Suggested','Approved','Ordered','Received','Rejected')),
    created_by     TEXT,
    expected_date  TEXT,
    received_date  TEXT
);

CREATE TABLE po_items (
    po_item_id  INTEGER PRIMARY KEY,
    po_id       INTEGER NOT NULL REFERENCES purchase_orders(po_id),
    product_id  INTEGER NOT NULL REFERENCES products(product_id),
    qty         INTEGER NOT NULL CHECK (qty > 0)
);

CREATE INDEX ix_sales_date ON sales(sold_at);
CREATE INDEX ix_items_sale ON sale_items(sale_id);
CREATE INDEX ix_items_product ON sale_items(product_id);
CREATE INDEX ix_stockout_date ON stockout_events(requested_at);
