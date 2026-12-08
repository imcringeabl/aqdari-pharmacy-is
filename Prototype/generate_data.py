"""
Generate the synthetic dataset for the AqDari pharmacy chain prototype.

AqDari is a fictional 6-branch pharmacy chain in Almaty used as a working case.
All records are SYNTHETIC (generated with a fixed random seed) so the prototype
can be demoed; replace with real exports from your business if you have them.

The simulation reproduces the AS-IS process: branch managers reorder by gut
feeling every Monday ("order up to a fixed level"), ignoring seasonality.
When a customer asks for an item that is out of stock, the request is logged
in stockout_events (lost sale).

Run:  python generate_data.py   -> creates data/aqdari.db and data/*.csv
"""
import sqlite3, os, math, random
from datetime import date, datetime, timedelta
import numpy as np
import pandas as pd

SEED = 42
rng = np.random.default_rng(SEED)
random.seed(SEED)

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
os.makedirs(DATA, exist_ok=True)
DB = os.path.join(DATA, "aqdari.db")

START = date(2025, 9, 1)    # Monday
END = date(2026, 11, 29)    # Sunday  -> 65 full weeks

# ---------------------------------------------------------------- reference data
pharmacies = pd.DataFrame([
    (1, "AqDari #1 Abay", "Almaly", 1.30),
    (2, "AqDari #2 Al-Farabi", "Bostandyk", 1.20),
    (3, "AqDari #3 Dostyk", "Medeu", 1.00),
    (4, "AqDari #4 Sain", "Auezov", 0.95),
    (5, "AqDari #5 Rayymbek", "Alatau", 0.75),
    (6, "AqDari #6 Shugyla", "Nauryzbay", 0.60),
], columns=["pharmacy_id", "name", "district", "traffic_index"])
pharmacies["city"] = "Almaty"

suppliers = pd.DataFrame([
    (1, "Steppe Pharm Distribution", 3, "orders@steppepharm.example"),
    (2, "Almaty MedSupply", 2, "sales@almatymed.example"),
    (3, "Eurasia Pharma Logistics", 5, "kz@eurasiapl.example"),
    (4, "Nomad Health Trade", 4, "hello@nomadhealth.example"),
], columns=["supplier_id", "name", "lead_time_days", "email"])

# product_id, name, category, price KZT, cost KZT, rx, supplier, base daily units per avg branch, season
P = [
    ("Paracetamol 500 mg No20", "Cold & Flu", 450, 270, 0, 1, 9.0, "flu"),
    ("Ibuprofen 400 mg No20", "Pain relief", 890, 520, 0, 1, 6.0, "none"),
    ("Ambroxol syrup 100 ml", "Cold & Flu", 1350, 800, 0, 2, 4.0, "flu"),
    ("Xylometazoline nasal spray", "Cold & Flu", 990, 560, 0, 2, 5.0, "flu"),
    ("Throat lozenges No24", "Cold & Flu", 1650, 990, 0, 3, 4.0, "flu"),
    ("Oseltamivir 75 mg No10", "Cold & Flu", 6900, 4700, 1, 3, 0.8, "flu"),
    ("Hot lemon flu powder No10", "Cold & Flu", 2400, 1450, 0, 4, 3.0, "flu"),
    ("Face masks No50", "Cold & Flu", 1900, 900, 0, 4, 2.5, "flu"),
    ("Cetirizine 10 mg No10", "Allergy", 760, 420, 0, 1, 2.5, "allergy"),
    ("Loratadine 10 mg No10", "Allergy", 640, 350, 0, 1, 2.5, "allergy"),
    ("Mometasone nasal spray", "Allergy", 4800, 3100, 1, 3, 0.8, "allergy"),
    ("Antihistamine eye drops", "Allergy", 2300, 1400, 0, 2, 1.0, "allergy"),
    ("Vitamin C 1000 mg No20", "Vitamins", 2100, 1150, 0, 4, 3.0, "flu"),
    ("Vitamin D3 2000 IU No60", "Vitamins", 3900, 2200, 0, 4, 2.0, "winter"),
    ("Multivitamin adult No30", "Vitamins", 5200, 3000, 0, 4, 1.5, "none"),
    ("Omega-3 1000 mg No60", "Vitamins", 6400, 3800, 0, 4, 1.0, "none"),
    ("Omeprazole 20 mg No30", "Digestive", 1250, 700, 0, 1, 3.0, "none"),
    ("Activated charcoal No20", "Digestive", 300, 160, 0, 2, 3.5, "summer"),
    ("Oral rehydration salts No10", "Digestive", 1100, 620, 0, 2, 2.0, "summer"),
    ("Loperamide 2 mg No20", "Digestive", 680, 380, 0, 2, 2.0, "summer"),
    ("Pancreatin 25 U No50", "Digestive", 1450, 820, 0, 1, 2.5, "none"),
    ("Amoxicillin 500 mg No16", "Antibiotics", 1900, 1150, 1, 3, 1.8, "flu"),
    ("Azithromycin 500 mg No3", "Antibiotics", 2600, 1600, 1, 3, 1.2, "flu"),
    ("Amlodipine 5 mg No30", "Cardio", 1150, 640, 1, 1, 2.5, "none"),
    ("Lisinopril 10 mg No30", "Cardio", 980, 540, 1, 1, 2.0, "none"),
    ("Bisoprolol 5 mg No30", "Cardio", 1400, 800, 1, 1, 1.8, "none"),
    ("Metformin 850 mg No60", "Diabetes", 1700, 950, 1, 3, 2.0, "none"),
    ("Glucose test strips No50", "Diabetes", 8900, 6200, 0, 3, 0.7, "none"),
    ("Chlorhexidine 0.05% 100 ml", "First aid", 350, 180, 0, 2, 3.0, "summer"),
    ("Elastic bandage 5 m", "First aid", 1200, 650, 0, 2, 0.9, "summer"),
    ("Adhesive plasters No20", "First aid", 650, 330, 0, 2, 2.5, "summer"),
    ("Hydrogen peroxide 3% 100 ml", "First aid", 250, 120, 0, 2, 2.0, "none"),
    ("Digital thermometer", "Devices", 2900, 1700, 0, 4, 0.8, "flu"),
    ("Blood pressure monitor", "Devices", 21900, 15500, 0, 4, 0.15, "none"),
    ("Baby fever syrup 100 ml", "Baby care", 1950, 1150, 0, 1, 1.8, "flu"),
    ("Baby diaper cream 50 g", "Baby care", 2700, 1600, 0, 4, 1.0, "none"),
    ("Sunscreen SPF50 50 ml", "Skin care", 6900, 4100, 0, 4, 0.9, "summer"),
    ("Hand cream 75 ml", "Skin care", 1400, 750, 0, 4, 1.2, "winter"),
    ("Magnesium B6 No50", "Vitamins", 3600, 2050, 0, 4, 1.3, "none"),
    ("Diclofenac gel 50 g", "Pain relief", 1600, 900, 0, 1, 2.0, "none"),
]
products = pd.DataFrame(P, columns=["name", "category", "unit_price_kzt", "unit_cost_kzt",
                                    "is_prescription", "supplier_id", "base_daily", "season"])
products.insert(0, "product_id", range(1, len(products) + 1))


def season_factor(kind, d):
    """Multiplicative seasonality by day of year (Almaty climate)."""
    doy = d.timetuple().tm_yday
    if kind == "flu":        # peak mid-January, low in July; strong amplitude
        return 1.0 + 0.85 * math.cos(2 * math.pi * (doy - 15) / 365.25)
    if kind == "winter":
        return 1.0 + 0.45 * math.cos(2 * math.pi * (doy - 15) / 365.25)
    if kind == "allergy":    # spring pollen peak around mid-May
        return max(0.35, 1.0 + 1.4 * math.exp(-((doy - 135) / 28) ** 2) - 0.25)
    if kind == "summer":
        return 1.0 + 0.5 * math.cos(2 * math.pi * (doy - 196) / 365.25)
    return 1.0


def flu_wave(d):
    """An extra flu outbreak in late Jan-Feb 2026 that managers did not anticipate."""
    peak = date(2026, 2, 2)
    return 1.0 + 0.6 * math.exp(-(((d - peak).days) / 12) ** 2)


HOUR_P = np.array([2, 4, 6, 7, 7, 7, 6, 6, 7, 8, 9, 9, 7, 5, 4], float); HOUR_P /= HOUR_P.sum()
TI = pharmacies.set_index("pharmacy_id").traffic_index.to_dict()
DOW = [1.0, 0.97, 0.98, 1.0, 1.08, 1.15, 0.85]  # Mon..Sun

# ---------------------------------------------------------------- customers
first = ["Aigerim", "Dana", "Aruzhan", "Madina", "Saule", "Zhanna", "Asel", "Gulnara", "Aliya", "Kamila",
         "Nurlan", "Yerlan", "Daulet", "Arman", "Askar", "Timur", "Bauyrzhan", "Ruslan", "Dmitry", "Olga",
         "Irina", "Sergey", "Elena", "Marat", "Alibek", "Dinara", "Zarina", "Aidos", "Nursultan", "Togzhan"]
last = ["Akhmetov", "Seitkali", "Nurlanov", "Zhumabek", "Omarov", "Ivanov", "Kim", "Tulegenov", "Abenov",
        "Sarsenbay", "Kassymov", "Petrov", "Bekov", "Aliyev", "Mukanov", "Utepov", "Iskakov", "Li"]
N_CUST = 9000
cust_rows = []
for cid in range(1, N_CUST + 1):
    fn, ln = random.choice(first), random.choice(last)
    if fn.endswith("a") and not ln.endswith(("Kim", "Li")) and ln.endswith("ov"):
        ln = ln + "a"
    home = int(rng.choice(pharmacies.pharmacy_id, p=(pharmacies.traffic_index / pharmacies.traffic_index.sum())))
    reg = START - timedelta(days=int(rng.integers(0, 900)))
    cust_rows.append((cid, f"{fn} {ln}", f"+7 7{rng.integers(0, 100):02d} {rng.integers(100, 1000)} {rng.integers(1000, 10000)}",
                      home, int(rng.random() < 0.55), reg.isoformat()))
customers = pd.DataFrame(cust_rows, columns=["customer_id", "full_name", "phone", "home_pharmacy_id",
                                             "loyalty_card", "registered_on"])
# customers have different visit propensities -> some loyal, many one-off
cust_weight = rng.pareto(1.6, N_CUST) + 0.2
cust_by_pharm = {pid: customers.index[customers.home_pharmacy_id == pid].to_numpy() for pid in pharmacies.pharmacy_id}
cust_pool = {pid: (ix, cust_weight[ix] / cust_weight[ix].sum()) for pid, ix in cust_by_pharm.items()}
LOYAL = customers.loyalty_card.to_numpy()
PRICE = products.unit_price_kzt.to_numpy()

# ---------------------------------------------------------------- simulation (AS-IS)
days = [START + timedelta(days=i) for i in range((END - START).days + 1)]
n_prod = len(products)
pids = pharmacies.pharmacy_id.tolist()
base = products.base_daily.to_numpy()
lead = products.supplier_id.map(suppliers.set_index("supplier_id").lead_time_days).to_numpy()

# AS-IS policy: order-up-to S = 13 days of the *annual average* demand, reviewed each Monday.
stock = {}
S_level = {}
for p in pids:
    ti = pharmacies.set_index("pharmacy_id").traffic_index[p]
    S_level[p] = np.ceil(base * ti * 13).astype(int) + 3
    stock[p] = S_level[p].copy()
from collections import deque
recent_sales = {p: deque(maxlen=28) for p in pids}  # daily sold-units vectors, last 28 days
pipeline = []  # (arrival_date, pharmacy, po_id)
po_lookup = {}  # po_id -> [(po_id, product_id, qty)] still in transit

sales, items, lost, pos, po_items, inv_snap = [], [], [], [], [], []
sale_id = po_id = event_id = 0
channels = ["In-store", "App pickup", "Phone delivery"]

def channel_probs(d):
    # app pickup grows over time (it launched in 2025)
    t = (d - START).days / (END - START).days
    app = 0.10 + 0.08 * t
    return [1 - app - 0.09, app, 0.09]

managers = {1: "Gaukhar (branch mgr)", 2: "Yerlan (branch mgr)", 3: "Olga (branch mgr)",
            4: "Marat (branch mgr)", 5: "Dinara (branch mgr)", 6: "Askar (branch mgr)"}

for d in days:
    # receive deliveries
    arrived = [x for x in pipeline if x[0] <= d]
    pipeline = [x for x in pipeline if x[0] > d]
    for (arr, p, po_ref) in arrived:
        for (po, prod, q) in po_lookup.pop(po_ref):
            stock[p][prod - 1] += q
        pos[po_ref - 1][7] = arr.isoformat()
        pos[po_ref - 1][4] = "Received"

    # weekly manual reorder (Monday), only if pharmacist gets to it (sometimes delayed)
    if d.weekday() == 0:
        for p in pids:
            delay = int(rng.choice([0, 0, 0, 1, 2]))  # paperwork delays
            on_order = np.zeros(n_prod, int)
            for (arr, pp, po_ref) in pipeline:
                if pp == p:
                    for (po, prod, q) in po_lookup[po_ref]:
                        on_order[prod - 1] += q
            # manager's rule of thumb: cover ~2 weeks of what sold in the last 4 weeks,
            # but never below the fixed level. Sales are censored by stock-outs, so this lags demand.
            recent = np.sum(recent_sales[p], axis=0) / 28 if len(recent_sales[p]) else np.zeros(n_prod)
            target = np.maximum(S_level[p], np.ceil(recent * 15).astype(int))
            need = target - stock[p] - on_order
            for sup in suppliers.supplier_id:
                mask = (products.supplier_id.to_numpy() == sup) & (need > 0)
                if not mask.any():
                    continue
                po_id += 1
                created = datetime.combine(d + timedelta(days=delay), datetime.min.time()) + timedelta(hours=int(rng.integers(9, 18)))
                lt = int(lead[mask][0] + rng.choice([0, 0, 0, 0, 1, 2, 3]))
                arr = d + timedelta(days=delay + lt)
                lines = [(po_id, int(i + 1), int(need[i])) for i in np.where(mask)[0]]
                pos.append([po_id, int(sup), p, created.isoformat(sep=" "), "Ordered",
                            managers[p], (d + timedelta(days=delay + int(lead[mask][0]))).isoformat(), None])
                po_items.extend(lines)
                po_lookup[po_id] = lines
                pipeline.append((arr, p, po_id))

    # demand
    sf = np.array([season_factor(k, d) for k in products.season])
    fw = np.array([flu_wave(d) if k == "flu" else 1.0 for k in products.season])
    trend = 1 + 0.06 * (d - START).days / 365
    for p in pids:
        ti = TI[p]
        lam = base * ti * sf * fw * DOW[d.weekday()] * trend
        demand = rng.poisson(lam)
        # split demand into customer baskets
        units = []
        for i in np.where(demand > 0)[0]:
            units += [i] * int(demand[i])
        random.shuffle(units)
        baskets, cur = [], []
        for u in units:
            cur.append(u)
            if rng.random() < 0.55:
                baskets.append(cur); cur = []
        if cur:
            baskets.append(cur)
        day_sold = np.zeros(n_prod, int)
        for b in baskets:
            hour = int(rng.choice(range(8, 23), p=HOUR_P))
            ts = datetime.combine(d, datetime.min.time()) + timedelta(hours=hour, minutes=int(rng.integers(0, 60)))
            ch = str(rng.choice(channels, p=channel_probs(d)))
            cust = None
            if rng.random() < 0.62:
                pool, w = cust_pool[p]
                cust = int(pool[rng.choice(len(pool), p=w)]) + 1
            sold = {}
            for i in b:
                if stock[p][i] > 0:
                    stock[p][i] -= 1
                    day_sold[i] += 1
                    sold[i] = sold.get(i, 0) + 1
                else:
                    event_id += 1
                    lost.append((event_id, ts.isoformat(sep=" "), p, int(i + 1), 1,
                                 str(rng.choice(["Customer left", "Customer left", "Customer left", "Promised callback"]))))
            if sold:
                sale_id += 1
                total = 0
                for i, q in sold.items():
                    price = int(PRICE[i])
                    items.append((sale_id, int(i + 1), q, price))
                    total += q * price
                disc = 0.05 if (cust is not None and LOYAL[cust - 1] == 1) else 0
                sales.append((sale_id, ts.isoformat(sep=" "), p, cust, ch, int(round(total * (1 - disc)))))
        recent_sales[p].append(day_sold)
        if d.weekday() == 6:
            for i in range(n_prod):
                inv_snap.append((d.isoformat(), p, i + 1, int(stock[p][i])))

# undelivered POs stay "Ordered"
# current inventory table
inv_rows = []
for p in pids:
    for i in range(n_prod):
        inv_rows.append((p, i + 1, int(stock[p][i]), int(math.ceil(base[i] * TI[p] * 5)),
                         END.isoformat()))

# ---------------------------------------------------------------- write
sales_df = pd.DataFrame(sales, columns=["sale_id", "sold_at", "pharmacy_id", "customer_id", "channel", "total_kzt"])
items_df = pd.DataFrame(items, columns=["sale_id", "product_id", "qty", "unit_price_kzt"])
items_df.insert(0, "sale_item_id", range(1, len(items_df) + 1))
lost_df = pd.DataFrame(lost, columns=["event_id", "requested_at", "pharmacy_id", "product_id", "qty", "outcome"])
po_df = pd.DataFrame(pos, columns=["po_id", "supplier_id", "pharmacy_id", "created_at", "status",
                                   "created_by", "expected_date", "received_date"])
po_items_df = pd.DataFrame(po_items, columns=["po_id", "product_id", "qty"])
po_items_df.insert(0, "po_item_id", range(1, len(po_items_df) + 1))
inv_df = pd.DataFrame(inv_rows, columns=["pharmacy_id", "product_id", "qty_on_hand", "reorder_point", "updated_on"])
snap_df = pd.DataFrame(inv_snap, columns=["snapshot_date", "pharmacy_id", "product_id", "qty_on_hand"])

SCHEMA = open(os.path.join(HERE, "schema.sql")).read()
if os.path.exists(DB):
    os.remove(DB)
con = sqlite3.connect(DB)
con.executescript(SCHEMA)
def ins(table, df):
    df = df.astype(object).where(pd.notna(df), None)
    con.executemany(f"INSERT INTO {table} ({','.join(df.columns)}) VALUES ({','.join('?' * len(df.columns))})",
                    df.itertuples(index=False, name=None))
ins("pharmacies", pharmacies[["pharmacy_id", "name", "city", "district"]])
ins("suppliers", suppliers)
ins("products", products.drop(columns=["base_daily", "season"]))
ins("customers", customers)
ins("sales", sales_df)
ins("sale_items", items_df)
ins("stockout_events", lost_df)
ins("purchase_orders", po_df)
ins("po_items", po_items_df)
ins("inventory", inv_df)
ins("inventory_snapshots", snap_df)
con.commit()

for name, df in [("pharmacies", pharmacies.drop(columns=["traffic_index"])), ("suppliers", suppliers),
                 ("products", products.drop(columns=["base_daily", "season"])), ("customers", customers),
                 ("sales", sales_df), ("sale_items", items_df), ("stockout_events", lost_df),
                 ("purchase_orders", po_df), ("po_items", po_items_df), ("inventory", inv_df)]:
    df.to_csv(os.path.join(DATA, f"{name}.csv"), index=False)

for t in ["pharmacies", "suppliers", "products", "customers", "sales", "sale_items", "stockout_events",
          "purchase_orders", "po_items", "inventory", "inventory_snapshots"]:
    print(f"{t:22s}", con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
con.close()
