"""Render the report diagrams to PNG: BPMN AS-IS / TO-BE, ERD, architecture (Graphviz) and value chain (matplotlib)."""
import os, subprocess
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, FancyBboxPatch

OUT = os.path.dirname(os.path.abspath(__file__))
FONT = "DejaVu Sans"


def render(name, dot):
    src = os.path.join(OUT, f"{name}.dot")
    open(src, "w").write(dot)
    subprocess.run(["dot", "-Tpng", "-Gdpi=170", src, "-o", os.path.join(OUT, f"{name}.png")], check=True)


COMMON = f'''
  graph [fontname="{FONT}", fontsize=13, rankdir=LR, nodesep=0.35, ranksep=0.45, splines=ortho, bgcolor="white", pad=0.25, newrank=true];
  node  [fontname="{FONT}", fontsize=11, shape=box, style="rounded,filled", fillcolor="#ffffff", color="#33415c", penwidth=1.2, margin="0.12,0.06"];
  edge  [fontname="{FONT}", fontsize=9.5, color="#33415c", arrowsize=0.7];
'''
START = 'shape=circle, label="", width=0.32, fixedsize=true, penwidth=1.5, fillcolor="#e8f5e9"'
END = 'shape=circle, label="", width=0.32, fixedsize=true, penwidth=3.5, fillcolor="#fdecea"'
GW = 'shape=diamond, style="filled", fillcolor="#fff8e1", width=0.5, height=0.5, fixedsize=true, label="X", fontsize=12'
PAIN = 'fillcolor="#fdecea", color="#c0392b"'
NEW = 'fillcolor="#e3f2fd", color="#1d4e89", penwidth=1.6'


def lane(name, label, body, color="#f4f6f8"):
    return f'''
  subgraph cluster_{name} {{ label=<<b>{label}</b>>; labeljust=l; style="filled"; fillcolor="{color}"; color="#9aa5b1"; fontsize=12;
{body}
  }}'''


# ------------------------------------------------------------------ BPMN AS-IS
asis = 'digraph G {' + COMMON + '''
  label=<<b>AS-IS: weekly stock replenishment (manual)</b><br/><font point-size="10">Red tasks = pain points found in the analysis</font>>; labelloc=t; fontsize=15;
''' + lane("cust", "Customer", f'''
    c1 [{START}, xlabel="Needs a medicine"];
    c2 [label="Asks for the item\\nat the counter"];
    c3 [label="Leaves without it\\n(buys elsewhere)", {PAIN}];
    c4 [{END}];
''') + lane("ph", "Pharmacist", f'''
    p0 [label="Item on shelf?", {GW}];
    p1 [label="Sells item,\\nwrites sale on\\ncash register only"];
    p2 [label="Says \\"come back later\\"\\n(nothing recorded)", {PAIN}];
    m0 [{START}, xlabel="Monday"];
    p3 [label="Walks shelves and\\nnotes low items\\non paper", {PAIN}];
    p8 [label="Counts delivery,\\ntypes into Excel\\nstock sheet", {PAIN}];
    p9 [{END}];
''') + lane("mg", "Branch manager", f'''
    g1 [label="Guesses order qty\\nfrom memory and\\nlast weeks' sales", {PAIN}];
    g2 [label="Phones / WhatsApps\\neach supplier", {PAIN}];
''') + lane("sp", "Supplier", f'''
    s1 [label="Confirms order\\n(often partial,\\nno ETA)"];
    s2 [label="Delivers in\\n2–8 days"];
''') + '''
  c1 -> c2 -> p0;
  p0 -> p1 [xlabel="yes"];
  p0 -> p2 [xlabel="no"];
  p2 -> c3 -> c4;
  m0 -> p3 -> g1 -> g2;
  g2 -> s1 [style=dashed, arrowhead=empty, xlabel="call"];
  s1 -> s2 -> p8 -> p9;
  {rank=same; c1; m0}
}'''

# ------------------------------------------------------------------ BPMN TO-BE
tobe = 'digraph G {' + COMMON + '''
  label=<<b>TO-BE: data-driven replenishment with AI suggestions</b><br/><font point-size="10">Blue tasks = done or supported by the new system</font>>; labelloc=t; fontsize=15;
''' + lane("ph", "Pharmacist (POS)", f'''
    a0 [{START}, xlabel="Customer request"];
    a1 [label="Item in stock?", {GW}];
    a2 [label="Scans sale at POS:\\nstock updates live", {NEW}];
    a3 [label="Logs unmet request\\n+ shows other branches\\nthat have it", {NEW}];
    a8 [label="Scans delivery\\nagainst the PO", {NEW}];
    a9 [{END}];
''') + lane("sys", "AqDari IS (automated)", f'''
    t0 [{START}, xlabel="Every Monday\\nor stock < reorder pt"];
    t1 [label="AI forecasts 2-week demand\\nper branch × item from sales\\n+ logged unmet requests", {NEW}];
    t2 [label="Suggests order qty =\\nforecast + safety stock\\n− on hand − on order", {NEW}];
    t6 [label="Updates stock,\\nPO status, KPIs", {NEW}];
    t7 [{END}];
''', "#eef5fb") + lane("hp", "Head of purchasing", f'''
    h1 [label="Reviews suggestions;\\nedits quantities", {NEW}];
    h2 [label="Approve?", {GW}];
    h3 [label="Sends back to branch\\nwith a comment"];
    h4 [{END}];
''') + lane("sp", "Supplier", f'''
    s1 [label="Receives e-PO,\\nconfirms with ETA"];
    s2 [label="Delivers"];
''') + '''
  a0 -> a1;
  a1 -> a2 [xlabel="yes"];
  a1 -> a3 [xlabel="no"];
  a2 -> a9; a3 -> a9;
  t0 -> t1 -> t2 -> h1 -> h2;
  h2 -> s1 [xlabel="yes: e-PO", style=dashed, arrowhead=empty];
  h2 -> h3 [xlabel="no"];
  s1 -> s2 -> a8 -> t6 -> t7;
  h3 -> h4;
}'''

# ------------------------------------------------------------------ ERD
def table(name, cols, color="#e3f2fd"):
    rows = "".join(f'<tr><td align="left" port="{c.split()[0]}">{c}</td></tr>' for c in cols)
    return f'{name} [shape=plain, label=<<table border="1" cellborder="0" cellspacing="0" cellpadding="4" color="#33415c"><tr><td bgcolor="{color}"><b>{name}</b></td></tr>{rows}</table>>];'


erd = f'''digraph ERD {{
  graph [fontname="{FONT}", rankdir=LR, splines=true, nodesep=0.5, ranksep=0.9, pad=0.3, label=<<b>AqDari database: 11 tables</b><br/><font point-size="10">PK = primary key, FK = foreign key; crow's foot = "many"</font>>, labelloc=t, fontsize=15];
  node [fontname="{FONT}", fontsize=10.5];
  edge [color="#33415c", arrowhead=crow, arrowtail=tee, dir=both, arrowsize=0.8];
  {table("suppliers", ["supplier_id PK", "name", "lead_time_days", "email"], "#ede7f6")}
  {table("products", ["product_id PK", "name", "category", "unit_price_kzt", "unit_cost_kzt", "is_prescription", "supplier_id FK"], "#ede7f6")}
  {table("pharmacies", ["pharmacy_id PK", "name", "city", "district"], "#e8f5e9")}
  {table("customers", ["customer_id PK", "full_name", "phone", "home_pharmacy_id FK", "loyalty_card", "registered_on"], "#fff8e1")}
  {table("sales", ["sale_id PK", "sold_at", "pharmacy_id FK", "customer_id FK (null)", "channel", "total_kzt"], "#fff8e1")}
  {table("sale_items", ["sale_item_id PK", "sale_id FK", "product_id FK", "qty", "unit_price_kzt"], "#fff8e1")}
  {table("inventory", ["pharmacy_id PK, FK", "product_id PK, FK", "qty_on_hand", "reorder_point", "updated_on"], "#e3f2fd")}
  {table("inventory_snapshots", ["snapshot_date PK", "pharmacy_id PK, FK", "product_id PK, FK", "qty_on_hand"], "#e3f2fd")}
  {table("stockout_events", ["event_id PK", "requested_at", "pharmacy_id FK", "product_id FK", "qty", "outcome"], "#fdecea")}
  {table("purchase_orders", ["po_id PK", "supplier_id FK", "pharmacy_id FK", "created_at", "status", "created_by", "expected_date", "received_date"], "#ede7f6")}
  {table("po_items", ["po_item_id PK", "po_id FK", "product_id FK", "qty"], "#ede7f6")}
  suppliers:supplier_id -> products:supplier_id;
  suppliers:supplier_id -> purchase_orders:supplier_id;
  purchase_orders:po_id -> po_items:po_id;
  products:product_id -> po_items:product_id;
  pharmacies:pharmacy_id -> purchase_orders:pharmacy_id;
  pharmacies:pharmacy_id -> sales:pharmacy_id;
  pharmacies:pharmacy_id -> customers:home_pharmacy_id;
  customers:customer_id -> sales:customer_id [arrowtail=teeodot];
  sales:sale_id -> sale_items:sale_id;
  products:product_id -> sale_items:product_id;
  pharmacies:pharmacy_id -> inventory:pharmacy_id;
  products:product_id -> inventory:product_id;
  pharmacies:pharmacy_id -> inventory_snapshots:pharmacy_id;
  products:product_id -> inventory_snapshots:product_id;
  pharmacies:pharmacy_id -> stockout_events:pharmacy_id;
  products:product_id -> stockout_events:product_id;
}}'''

# ------------------------------------------------------------------ Architecture
arch = f'''digraph A {{
  graph [fontname="{FONT}", rankdir=LR, splines=ortho, nodesep=0.3, ranksep=0.6, pad=0.3,
         label=<<b>System architecture: one cloud web app, one database, an AI job and an integration layer</b>>, labelloc=t, fontsize=15];
  node [fontname="{FONT}", fontsize=10.5, shape=box, style="rounded,filled", fillcolor="white", color="#33415c", margin="0.12,0.06"];
  edge [fontname="{FONT}", fontsize=9, color="#33415c", arrowsize=0.7];
  subgraph cluster_users {{ label=<<b>Users</b><br/><font point-size="10">browser or tablet, role-based login</font>>; style="filled"; fillcolor="#f4f6f8"; color="#9aa5b1";
    u1 [label="Pharmacists\\n(6 branches)"]; u2 [label="Branch managers"]; u3 [label="Head of purchasing"]; u4 [label="Owner"]; }}
  subgraph cluster_cloud {{ label=<<b>Cloud VM in a Kazakhstan data centre</b><br/><font point-size="10">HTTPS only; personal data stays in-country</font>>; style="filled"; fillcolor="#eef5fb"; color="#1d4e89";
    subgraph cluster_app {{ label=<<b>Web app (Python / Streamlit)</b>>; style="filled"; fillcolor="white"; color="#9aa5b1";
      m1 [label="POS & stock"]; m2 [label="Inventory alerts"]; m3 [label="AI reorder\\n& PO approval"]; m4 [label="Receiving"]; m5 [label="BI dashboard\\n& SQL reports"]; }}
    db [label="Database\\nSQLite (prototype)\\nPostgreSQL (production)\\ndaily encrypted backup", shape=cylinder, fillcolor="#fff8e1"];
    ai [label="AI forecast job\\n(scikit-learn)\\nweekly retrain,\\nnightly scoring", fillcolor="#e3f2fd"];
    api [label="Integration layer\\n(REST API + email)", fillcolor="#e3f2fd"];
  }}
  subgraph cluster_ext {{ label=<<b>External systems</b>>; style="filled"; fillcolor="#f4f6f8"; color="#9aa5b1";
    e1 [label="Suppliers\\n(e-PO, confirmations)"]; e2 [label="Online cash register\\n& Kaspi QR payments"]; e3 [label="1C accounting\\n(nightly export)"]; e4 [label="Customer app\\n(pickup orders)"]; }}
  u1 -> m1; u2 -> m2; u2 -> m4; u3 -> m3; u4 -> m5;
  m1 -> db; m2 -> db; m3 -> db; m4 -> db; m5 -> db;
  db -> ai [dir=both];
  db -> api [dir=both];
  api -> e1 [dir=both]; api -> e2 [dir=both]; api -> e3; api -> e4 [dir=both];
  {{rank=same; ai; api}}
}}'''

render("bpmn_asis", asis)
render("bpmn_tobe", tobe)
render("erd", erd)
render("architecture", arch)

# ------------------------------------------------------------------ Value chain (matplotlib)
fig, ax = plt.subplots(figsize=(13, 6.4), dpi=170)
ax.set_xlim(0, 13); ax.set_ylim(0, 6.4); ax.axis("off")
ax.text(0.15, 6.1, "Value chain: where IT creates advantage for AqDari", fontsize=15, weight="bold", family=FONT)
ax.text(0.15, 5.78, "Dark blue = main focus of the new system (inbound logistics and operations, where stock-outs start)",
        fontsize=10, color="#555", family=FONT)
supp = [("Firm infrastructure", "BI dashboard: KPIs for owner and branch managers"),
        ("Human resources", "Training on POS + approval workflow; roles and access rights"),
        ("Technology development", "Cloud IS, single database, AI demand forecasting"),
        ("Procurement", "Supplier scorecard: on-time %, lead time; e-POs instead of phone calls")]
y = 5.25
for name, txt in supp:
    ax.add_patch(FancyBboxPatch((0.15, y - 0.42), 10.3, 0.46, boxstyle="round,pad=0.02", fc="#eef2f7", ec="#9aa5b1"))
    ax.text(0.3, y - 0.19, name, fontsize=10.5, weight="bold", va="center", family=FONT)
    ax.text(3.35, y - 0.19, txt, fontsize=10, va="center", family=FONT)
    y -= 0.55
prim = [("Inbound\nlogistics", "AI reorder\nsuggestions,\ne-POs, delivery\nscanning", True),
        ("Operations", "Real-time stock\nper branch,\nlow-stock alerts,\nRx checks", True),
        ("Outbound\nlogistics", "App pickup and\ndelivery see\nlive stock in\nall branches", False),
        ("Marketing\n& sales", "Loyalty data,\nrepeat-customer\nrate, channel\nmix", False),
        ("Service", "Pharmacist finds\nitem in another\nbranch instead of\nlosing the sale", False)]
x0, w, h, yb = 0.15, 2.06, 2.75, 0.2
for i, (name, txt, focus) in enumerate(prim):
    x = x0 + i * w
    pts = [(x, yb), (x + w - 0.25, yb), (x + w + 0.05, yb + h / 2), (x + w - 0.25, yb + h), (x, yb + h), (x + 0.3, yb + h / 2)] if i else \
          [(x, yb), (x + w - 0.25, yb), (x + w + 0.05, yb + h / 2), (x + w - 0.25, yb + h), (x, yb + h)]
    fc = "#1d4e89" if focus else "#dbe7f3"
    tc = "white" if focus else "#1b263b"
    ax.add_patch(Polygon(pts, closed=True, fc=fc, ec="white", lw=2))
    ax.text(x + w / 2 + 0.05, yb + h - 0.45, name, ha="center", va="center", fontsize=10.5, weight="bold", color=tc, family=FONT)
    ax.text(x + w / 2 + 0.05, yb + 0.95, txt, ha="center", va="center", fontsize=9.2, color=tc, family=FONT, linespacing=1.3)
ax.add_patch(Polygon([(10.55, 0.2), (12.85, 2.9), (10.55, 5.3)], closed=True, fc="#e8f5e9", ec="#2e7d32"))
ax.text(11.25, 2.75, "Margin\n\nfewer lost\nsales,\nless\nexpired\nstock", fontsize=9.5, ha="center", va="center", color="#1b5e20", weight="bold", family=FONT)
plt.savefig(os.path.join(OUT, "value_chain.png"), bbox_inches="tight", facecolor="white")
print("done")
