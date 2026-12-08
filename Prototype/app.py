"""
AqDari Pharmacy IS: working prototype (Streamlit + SQLite)

Run:   pip install -r requirements.txt
       python generate_data.py      # only if data/aqdari.db is missing
       python forecast.py           # only if data/forecast_next2w.csv is missing
       streamlit run app.py

Pages: Dashboard | Point of sale | Inventory & alerts | AI reorder | Receive deliveries | SQL queries
The app works on a copy of the database (data/demo.db) so the demo can be reset at any time.
"""
import os, re, json, math, shutil, sqlite3
from datetime import datetime, date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
MASTER_DB = os.path.join(DATA, "aqdari.db")
DEMO_DB = os.path.join(DATA, "demo.db")

st.set_page_config(page_title="AqDari Pharmacy IS", page_icon="💊", layout="wide")


# ------------------------------------------------------------------ helpers
def reset_demo():
    shutil.copyfile(MASTER_DB, DEMO_DB)


if not os.path.exists(DEMO_DB):
    reset_demo()


def con():
    c = sqlite3.connect(DEMO_DB)
    c.execute("PRAGMA foreign_keys = ON")
    return c


def q(sql, params=()):
    with con() as c:
        return pd.read_sql(sql, c, params=params)


def kzt(x):
    if x >= 1_000_000:
        return f"{x / 1_000_000:,.1f} M ₸"
    return f"{x:,.0f} ₸"


@st.cache_data
def ref():
    return {"pharm": q("SELECT * FROM pharmacies"), "prod": q("SELECT * FROM products"),
            "sup": q("SELECT * FROM suppliers")}


def load_queries():
    txt = open(os.path.join(HERE, "queries.sql"), encoding="utf-8").read()
    out = []
    for block in re.split(r"\n(?=-- name:)", txt):
        if not block.startswith("-- name:"):
            continue
        lines = block.strip().splitlines()
        name = lines[0].replace("-- name:", "").strip()
        question = lines[1].replace("-- question:", "").strip()
        sql = "\n".join(lines[2:]).strip().rstrip(";")
        out.append((name, question, sql))
    return out


R = ref()
PHARM = R["pharm"].set_index("pharmacy_id").name.to_dict()
PROD = R["prod"].set_index("product_id")

# ------------------------------------------------------------------ sidebar
st.sidebar.title("💊 AqDari Pharmacy IS")
st.sidebar.caption("Inventory & demand system · prototype")
page = st.sidebar.radio("Go to", ["Dashboard", "Point of sale", "Inventory & alerts", "AI reorder",
                                  "Receive deliveries", "SQL queries"])
st.sidebar.divider()
user = st.sidebar.selectbox("Signed in as", ["Head of purchasing", "Branch manager", "Pharmacist", "Owner"])
if st.sidebar.button("Reset demo data"):
    reset_demo()
    st.cache_data.clear()
    st.sidebar.success("Demo database restored.")
st.sidebar.caption("Data: synthetic, Sep 2025 – Nov 2026, 6 branches, 40 products.")


# ================================================================== DASHBOARD
if page == "Dashboard":
    st.title("Operations dashboard")
    c1, c2, c3 = st.columns([2, 1, 1])
    branches = c1.multiselect("Branches", list(PHARM.values()), default=list(PHARM.values()))
    maxd = date.fromisoformat(q("SELECT MAX(date(sold_at)) d FROM sales").d[0])
    d_from = c2.date_input("From", date(2025, 9, 1))
    d_to = c3.date_input("To", maxd)
    ids = [k for k, v in PHARM.items() if v in branches] or list(PHARM)
    ph = ",".join(map(str, ids))
    rng = (str(d_from), str(d_to))

    rev = q(f"""SELECT COALESCE(SUM(si.qty*si.unit_price_kzt),0) r, COALESCE(SUM(si.qty),0) u
               FROM sales s JOIN sale_items si USING(sale_id)
               WHERE s.pharmacy_id IN ({ph}) AND date(s.sold_at) BETWEEN ? AND ?""", rng).iloc[0]
    lost = q(f"""SELECT COALESCE(SUM(e.qty*p.unit_price_kzt),0) r, COALESCE(SUM(e.qty),0) u
                FROM stockout_events e JOIN products p USING(product_id)
                WHERE e.pharmacy_id IN ({ph}) AND date(e.requested_at) BETWEEN ? AND ?""", rng).iloc[0]
    so = q(f"""SELECT 100.0*AVG(qty_on_hand=0) r FROM inventory_snapshots
              WHERE pharmacy_id IN ({ph}) AND snapshot_date BETWEEN ? AND ?""", rng).r[0] or 0
    rep = q(f"""WITH c AS (SELECT customer_id, COUNT(*) n FROM sales
                 WHERE customer_id IS NOT NULL AND pharmacy_id IN ({ph}) AND date(sold_at) BETWEEN ? AND ?
                 GROUP BY customer_id) SELECT 100.0*AVG(n>=2) r FROM c""", rng).r[0] or 0
    po = q(f"""SELECT AVG(julianday(received_date)-julianday(date(created_at))) cyc,
                     100.0*AVG(received_date<=expected_date) ot
              FROM purchase_orders WHERE status='Received' AND pharmacy_id IN ({ph})
              AND date(created_at) BETWEEN ? AND ?""", rng).iloc[0]
    lost_pct = 100 * lost.u / (rev.u + lost.u) if (rev.u + lost.u) else 0

    k = st.columns(6)
    k[0].metric("Revenue", kzt(rev.r))
    k[1].metric("Lost demand", f"{lost_pct:.1f} %", help="Units customers asked for but we did not have, as % of all units requested")
    k[2].metric("Revenue lost to stock-outs", kzt(lost.r))
    k[3].metric("Stock-out rate", f"{so:.1f} %", help="Share of branch × product weekly checks with zero stock")
    k[4].metric("Repeat-customer rate", f"{rep:.1f} %", help="Identified customers with 2+ purchases in the period")
    k[5].metric("PO cycle time", f"{(po.cyc or 0):.1f} days", f"{(po.ot or 0):.0f}% on time", delta_color="off")

    left, right = st.columns(2)
    m = q(f"""WITH a AS (SELECT substr(s.sold_at,1,7) month, SUM(si.qty*si.unit_price_kzt) v FROM sales s JOIN sale_items si USING(sale_id)
                WHERE s.pharmacy_id IN ({ph}) AND date(s.sold_at) BETWEEN ? AND ? GROUP BY 1),
              b AS (SELECT substr(e.requested_at,1,7) month, SUM(e.qty*p.unit_price_kzt) v FROM stockout_events e JOIN products p USING(product_id)
                WHERE e.pharmacy_id IN ({ph}) AND date(e.requested_at) BETWEEN ? AND ? GROUP BY 1)
           SELECT a.month, a.v AS "Revenue", COALESCE(b.v,0) AS "Lost to stock-outs" FROM a LEFT JOIN b USING(month)""", rng + rng)
    fig = px.bar(m.melt("month", var_name="Series", value_name="KZT"), x="month", y="KZT", color="Series",
                 title="Revenue vs revenue lost to stock-outs, by month", barmode="stack",
                 color_discrete_map={"Revenue": "#2a6f97", "Lost to stock-outs": "#e76f51"})
    left.plotly_chart(fig, width="stretch")

    ch = q(f"""SELECT substr(sold_at,1,7) month, channel, SUM(total_kzt) kzt FROM sales
              WHERE pharmacy_id IN ({ph}) AND date(sold_at) BETWEEN ? AND ? GROUP BY 1,2""", rng)
    fig = px.line(ch, x="month", y="kzt", color="channel", markers=True, title="Revenue per channel, by month")
    right.plotly_chart(fig, width="stretch")

    left, right = st.columns(2)
    top = q(f"""SELECT p.name product, SUM(e.qty*p.unit_price_kzt) lost_kzt FROM stockout_events e JOIN products p USING(product_id)
               WHERE e.pharmacy_id IN ({ph}) AND date(e.requested_at) BETWEEN ? AND ?
               GROUP BY 1 ORDER BY 2 DESC LIMIT 10""", rng)
    fig = px.bar(top.sort_values("lost_kzt"), x="lost_kzt", y="product", orientation="h",
                 title="Top 10 products by revenue lost to stock-outs", color_discrete_sequence=["#e76f51"])
    left.plotly_chart(fig, width="stretch")
    br = q(f"""SELECT ph.name branch, 100.0*AVG(s.qty_on_hand=0) stockout_rate FROM inventory_snapshots s
              JOIN pharmacies ph USING(pharmacy_id) WHERE s.pharmacy_id IN ({ph}) AND s.snapshot_date BETWEEN ? AND ?
              GROUP BY 1 ORDER BY 2""", rng)
    fig = px.bar(br, x="stockout_rate", y="branch", orientation="h", title="Stock-out rate by branch (%)",
                 color_discrete_sequence=["#2a6f97"])
    right.plotly_chart(fig, width="stretch")

    with st.expander("Decisions this dashboard supports"):
        st.markdown("""
1. **Weekly reorder quantity per branch and product**: operational, structured. *(Use: lost-demand %, items below reorder point, AI reorder page.)*
2. **Which supplier gets the flu-season contract, and which items get a higher service level**: managerial/strategic, semi-structured. *(Use: supplier on-time %, top lost products, margin by category.)*
""")

# ================================================================== POINT OF SALE
elif page == "Point of sale":
    st.title("Point of sale")
    st.caption("Record a sale. Stock is checked and updated in real time; requests we cannot fill are logged as lost demand.")
    b = st.selectbox("Branch", list(PHARM.items()), format_func=lambda x: x[1])[0]
    inv = q("""SELECT p.product_id, p.name, p.unit_price_kzt, p.is_prescription, i.qty_on_hand
               FROM inventory i JOIN products p USING(product_id) WHERE i.pharmacy_id=? ORDER BY p.name""", (b,))
    if "cart" not in st.session_state:
        st.session_state.cart = []
    c1, c2, c3 = st.columns([3, 1, 1])
    pid = c1.selectbox("Product", inv.product_id, format_func=lambda x: f"{PROD.name[x]}  ·  {PROD.unit_price_kzt[x]:,} ₸  ·  in stock: {int(inv.set_index('product_id').qty_on_hand[x])}")
    qty = c2.number_input("Qty", 1, 50, 1)
    if c3.button("Add to cart", width="stretch"):
        st.session_state.cart.append((int(pid), int(qty)))
    if PROD.is_prescription[pid]:
        st.warning("Prescription item: check the e-prescription before selling.")

    if st.session_state.cart:
        cart = pd.DataFrame(st.session_state.cart, columns=["product_id", "qty"]).groupby("product_id").qty.sum().reset_index()
        cart["product"] = cart.product_id.map(PROD.name)
        cart["price"] = cart.product_id.map(PROD.unit_price_kzt)
        cart["in_stock"] = cart.product_id.map(inv.set_index("product_id").qty_on_hand)
        cart["line_total"] = cart[["qty", "in_stock"]].min(axis=1) * cart.price
        st.dataframe(cart[["product", "qty", "in_stock", "price", "line_total"]], hide_index=True, width="stretch")
        c1, c2, c3 = st.columns(3)
        phone = c1.text_input("Customer phone (optional, for loyalty)")
        channel = c2.selectbox("Channel", ["In-store", "App pickup", "Phone delivery"])
        if c3.button("Complete sale", type="primary", width="stretch"):
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with con() as c:
                cust = c.execute("SELECT customer_id, loyalty_card FROM customers WHERE phone=?", (phone,)).fetchone() if phone else None
                sold_lines, short = [], []
                for r in cart.itertuples():
                    have = c.execute("SELECT qty_on_hand FROM inventory WHERE pharmacy_id=? AND product_id=?", (b, r.product_id)).fetchone()[0]
                    s = min(have, r.qty)
                    if s:
                        sold_lines.append((r.product_id, s, r.price))
                        c.execute("UPDATE inventory SET qty_on_hand=qty_on_hand-?, updated_on=? WHERE pharmacy_id=? AND product_id=?", (s, now[:10], b, r.product_id))
                    if r.qty > s:
                        short.append((r.product_id, r.qty - s))
                        c.execute("INSERT INTO stockout_events (requested_at, pharmacy_id, product_id, qty, outcome) VALUES (?,?,?,?,?)",
                                  (now, b, r.product_id, r.qty - s, "Logged at POS"))
                if sold_lines:
                    total = sum(q_ * p for _, q_, p in sold_lines)
                    if cust and cust[1]:
                        total = round(total * 0.95)
                    cur = c.execute("INSERT INTO sales (sold_at, pharmacy_id, customer_id, channel, total_kzt) VALUES (?,?,?,?,?)",
                                    (now, b, cust[0] if cust else None, channel, total))
                    c.executemany("INSERT INTO sale_items (sale_id, product_id, qty, unit_price_kzt) VALUES (?,?,?,?)",
                                  [(cur.lastrowid, p, q_, pr) for p, q_, pr in sold_lines])
                    st.success(f"Sale #{cur.lastrowid} recorded: {total:,} ₸" + (" (5% loyalty discount)" if cust and cust[1] else ""))
            for p, n in short:
                alt = q("""SELECT ph.name branch, i.qty_on_hand FROM inventory i JOIN pharmacies ph USING(pharmacy_id)
                           WHERE i.product_id=? AND i.pharmacy_id<>? AND i.qty_on_hand>=? ORDER BY i.qty_on_hand DESC""", (p, b, n))
                msg = f"**{PROD.name[p]}**: {n} unit(s) out of stock, logged as lost demand."
                if len(alt):
                    msg += " Available at: " + ", ".join(f"{r.branch} ({r.qty_on_hand})" for r in alt.head(3).itertuples())
                st.error(msg)
            st.session_state.cart = []
        if st.button("Clear cart"):
            st.session_state.cart = []
            st.rerun()

# ================================================================== INVENTORY
elif page == "Inventory & alerts":
    st.title("Inventory & low-stock alerts")
    b = st.selectbox("Branch", [0] + list(PHARM), format_func=lambda x: "All branches" if x == 0 else PHARM[x])
    where = "" if b == 0 else f"WHERE i.pharmacy_id={int(b)}"
    inv = q(f"""SELECT ph.name branch, p.name product, p.category, i.qty_on_hand, i.reorder_point,
                       CASE WHEN i.qty_on_hand=0 THEN 'OUT OF STOCK'
                            WHEN i.qty_on_hand<i.reorder_point THEN 'Below reorder point' ELSE 'OK' END AS status
                FROM inventory i JOIN pharmacies ph USING(pharmacy_id) JOIN products p USING(product_id) {where}
                ORDER BY (i.qty_on_hand*1.0/i.reorder_point)""")
    c = st.columns(3)
    c[0].metric("Out of stock", int((inv.status == "OUT OF STOCK").sum()))
    c[1].metric("Below reorder point", int((inv.status == "Below reorder point").sum()))
    c[2].metric("OK", int((inv.status == "OK").sum()))
    only = st.toggle("Show only items that need attention", True)
    show = inv[inv.status != "OK"] if only else inv

    def color(v):
        return {"OUT OF STOCK": "background-color:#f8d7da", "Below reorder point": "background-color:#fff3cd"}.get(v, "")
    st.dataframe(show.style.map(color, subset=["status"]), hide_index=True, width="stretch", height=520)

# ================================================================== AI REORDER
elif page == "AI reorder":
    st.title("AI reorder suggestions")
    st.caption("The model forecasts each item's demand for the next 2 weeks. The suggested order is the forecast plus "
               "safety stock, minus stock on hand and already on order. **A person reviews and approves every order.**")
    met = json.load(open(os.path.join(DATA, "forecast_metrics.json")))
    c = st.columns(4)
    c[0].metric("Forecast error (WAPE), AI", f"{met['wape_ai_pct']} %", f"{met['wape_ai_pct'] - met['wape_baseline_pct']:.1f} pts vs rule of thumb", delta_color="inverse")
    c[1].metric("Forecast error, rule of thumb", f"{met['wape_baseline_pct']} %")
    c[2].metric("Simulated lost demand, AI policy", f"{met['sim_lost_pct_ai']} %", f"{met['sim_lost_pct_ai'] - met['sim_lost_pct_asis']:.2f} pts vs AS-IS", delta_color="inverse")
    c[3].metric("Simulated avg stock value, AI policy", kzt(met["sim_avg_inv_kzt_ai"]),
                f"{(met['sim_avg_inv_kzt_ai'] / met['sim_avg_inv_kzt_asis'] - 1) * 100:+.0f}% vs AS-IS", delta_color="off")
    with st.expander("Back-test: AI vs rule of thumb on the 8 hold-out weeks"):
        bt = pd.read_csv(os.path.join(DATA, "backtest_weekly.csv")).rename(columns={"target": "Actual demand (next 2 wks)", "ai": "AI forecast", "baseline": "Rule of thumb"})
        st.plotly_chart(px.line(bt.melt("week", var_name="Series", value_name="Units"), x="week", y="Units", color="Series", markers=True), width="stretch")

    b = st.selectbox("Branch", list(PHARM.items()), format_func=lambda x: x[1])[0]
    fc = pd.read_csv(os.path.join(DATA, "forecast_next2w.csv"))
    inv = q("SELECT product_id, qty_on_hand FROM inventory WHERE pharmacy_id=?", (b,))
    onord = q("""SELECT pi.product_id, SUM(pi.qty) on_order FROM po_items pi JOIN purchase_orders po USING(po_id)
                 WHERE po.pharmacy_id=? AND po.status IN ('Approved','Ordered') GROUP BY 1""", (b,))
    df = fc[fc.pharmacy_id == b].merge(inv, on="product_id").merge(onord, on="product_id", how="left").fillna({"on_order": 0})
    df["suggested_qty"] = (df.forecast_2w + df.safety_stock - df.qty_on_hand - df.on_order).apply(lambda x: max(0, math.ceil(x)))
    df["product"] = df.product_id.map(PROD.name)
    df["supplier"] = df.product_id.map(PROD.supplier_id).map(R["sup"].set_index("supplier_id").name)
    df["est_cost_kzt"] = df.suggested_qty * df.product_id.map(PROD.unit_cost_kzt)
    df = df[df.suggested_qty > 0].sort_values(["supplier", "product"])
    df["approve"] = True
    st.write(f"**{len(df)} items** to reorder at {PHARM[b]}. Edit quantities or untick items, then approve.")
    edited = st.data_editor(
        df[["approve", "product", "supplier", "qty_on_hand", "on_order", "forecast_2w", "safety_stock", "suggested_qty", "est_cost_kzt", "product_id"]],
        column_config={"approve": st.column_config.CheckboxColumn("Approve"),
                       "suggested_qty": st.column_config.NumberColumn("Order qty", min_value=0, step=1),
                       "forecast_2w": st.column_config.NumberColumn("Forecast 2 wks", format="%.0f"),
                       "product_id": None},
        disabled=["product", "supplier", "qty_on_hand", "on_order", "forecast_2w", "safety_stock", "est_cost_kzt"],
        hide_index=True, width="stretch", height=420)
    ok = edited[edited.approve & (edited.suggested_qty > 0)]
    total = (ok.suggested_qty * ok.product_id.map(PROD.unit_cost_kzt)).sum()
    st.write(f"Approved: **{len(ok)} lines**, estimated cost **{total:,.0f} ₸**")
    if st.button("Approve and send purchase orders", type="primary", disabled=ok.empty):
        now = datetime.now()
        made = []
        with con() as c:
            for sup_name, g in ok.groupby("supplier"):
                sup = R["sup"].set_index("name").loc[sup_name]
                exp = (now + timedelta(days=int(sup.lead_time_days))).date().isoformat()
                cur = c.execute("""INSERT INTO purchase_orders (supplier_id, pharmacy_id, created_at, status, created_by, expected_date)
                                   VALUES (?,?,?,?,?,?)""", (int(sup.supplier_id), b, now.strftime("%Y-%m-%d %H:%M:%S"), "Ordered",
                                                              f"{user} (approved AI suggestion)", exp))
                c.executemany("INSERT INTO po_items (po_id, product_id, qty) VALUES (?,?,?)",
                              [(cur.lastrowid, int(r.product_id), int(r.suggested_qty)) for r in g.itertuples()])
                made.append(f"PO #{cur.lastrowid} → {sup_name} ({len(g)} lines, expected {exp})")
        st.success("Created:\n\n" + "\n\n".join(made))

# ================================================================== RECEIVE
elif page == "Receive deliveries":
    st.title("Receive deliveries")
    po = q("""SELECT po.po_id, ph.name branch, s.name supplier, po.created_at, po.expected_date, po.created_by,
                     COUNT(pi.po_item_id) lines, SUM(pi.qty) units
              FROM purchase_orders po JOIN pharmacies ph USING(pharmacy_id) JOIN suppliers s USING(supplier_id)
              JOIN po_items pi USING(po_id) WHERE po.status IN ('Approved','Ordered')
              GROUP BY po.po_id ORDER BY po.expected_date""")
    st.write(f"**{len(po)} open purchase orders**")
    st.dataframe(po, hide_index=True, width="stretch")
    if len(po):
        pick = st.selectbox("Purchase order to receive", po.po_id, format_func=lambda x: f"PO #{x} · {po.set_index('po_id').branch[x]} · {po.set_index('po_id').supplier[x]}")
        lines = q("SELECT p.name product, pi.qty ordered, pi.product_id FROM po_items pi JOIN products p USING(product_id) WHERE po_id=?", (int(pick),))
        lines["received"] = lines.ordered
        got = st.data_editor(lines, column_config={"product_id": None, "received": st.column_config.NumberColumn("Received", min_value=0)},
                             disabled=["product", "ordered"], hide_index=True, width="stretch")
        if st.button("Confirm receipt and add to stock", type="primary"):
            today = date.today().isoformat()
            with con() as c:
                ph_id = c.execute("SELECT pharmacy_id FROM purchase_orders WHERE po_id=?", (int(pick),)).fetchone()[0]
                for r in got.itertuples():
                    c.execute("UPDATE inventory SET qty_on_hand=qty_on_hand+?, updated_on=? WHERE pharmacy_id=? AND product_id=?",
                              (int(r.received), today, ph_id, int(r.product_id)))
                c.execute("UPDATE purchase_orders SET status='Received', received_date=? WHERE po_id=?", (today, int(pick)))
            st.success(f"PO #{pick} received; {int(got.received.sum())} units added to stock.")

# ================================================================== SQL
elif page == "SQL queries":
    st.title("Business questions in SQL")
    qs = load_queries()
    name = st.selectbox("Query", [n for n, _, _ in qs])
    _, question, sql = next(x for x in qs if x[0] == name)
    st.info(question)
    st.code(sql, language="sql")
    res = q(sql)
    st.dataframe(res, hide_index=True, width="stretch")
    st.download_button("Download CSV", res.to_csv(index=False), file_name=f"{name.split()[0]}.csv")
    with st.expander("Run your own SELECT"):
        own = st.text_area("SQL", "SELECT category, COUNT(*) AS products FROM products GROUP BY category")
        if st.button("Run"):
            if not own.strip().lower().startswith(("select", "with")):
                st.error("Only SELECT queries are allowed here.")
            else:
                try:
                    st.dataframe(q(own), hide_index=True, width="stretch")
                except Exception as e:
                    st.error(str(e))
