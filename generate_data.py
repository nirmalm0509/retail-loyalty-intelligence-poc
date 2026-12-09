"""Synthetic source generator for the Retail Intelligence POC.

Produces baseline (normal) feeds under data/baseline and failure-scenario feeds
under data/scenarios/<name>. Deterministic (seeded) so tests are reproducible.
"""
import csv, json, os, random, datetime as dt
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

random.seed(42)
ROOT = os.path.join(os.path.dirname(__file__), "..", "data")
START = dt.date(2026, 11, 1)
DAYS = 28
N_STORES, N_SKUS, N_SUP = 10, 200, 20
CITIES = ["Seattle", "Portland", "Denver", "Austin", "Chicago", "Boston", "Atlanta", "Miami", "Phoenix", "Dallas"]
CATS = ["Grocery", "Apparel", "Electronics", "Home", "Beauty"]


def mk(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def write_csv(path, header, rows):
    with open(mk(path), "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)


def write_jsonl(path, recs):
    with open(mk(path), "w") as f:
        for r in recs:
            f.write(r if isinstance(r, str) else json.dumps(r)); f.write("\n")


stores = [f"S{i:03d}" for i in range(1, N_STORES + 1)]
skus = [f"SKU{i:05d}" for i in range(1, N_SKUS + 1)]
sups = [f"SUP{i:03d}" for i in range(1, N_SUP + 1)]
price = {s: round(random.uniform(2, 250), 2) for s in skus}
sku_sup = {s: random.choice(sups) for s in skus}
members = [f"LM{i:06d}" for i in range(1, 3001)]

# Legacy / channel identifier variants that must be standardised
def store_variant(s):
    n = int(s[1:])
    return random.choice([s, f"store-{n}", f"STR_{n:03d}", s.lower()])

def sku_variant(s):
    n = int(s[3:])
    return random.choice([s, s, str(n), f"sku-{n}"])


def masters(base):
    write_csv(f"{base}/master/store_master.csv", ["store_id", "store_name", "city", "region", "open_date", "sq_ft"],
              [[s, f"Store {c}", c, "WEST" if i < 5 else "EAST", "2019-03-01", random.randint(8000, 40000)] for i, (s, c) in enumerate(zip(stores, CITIES))])
    write_csv(f"{base}/master/sku_master.csv", ["sku_id", "description", "category", "supplier_id", "list_price", "uom"],
              [[s, f"Item {s}", random.choice(CATS), sku_sup[s], price[s], "EA"] for s in skus])
    write_csv(f"{base}/master/supplier_master.csv", ["supplier_id", "supplier_name", "country", "payment_terms"],
              [[s, f"Supplier {s[-3:]} Ltd", random.choice(["US", "MX", "CN", "VN"]), random.choice(["NET30", "NET45", "NET60"])] for s in sups])


POS_H = ["txn_id", "line_no", "store_code", "sku_code", "txn_ts", "qty", "unit_price", "discount_amt", "register_id", "loyalty_id"]
INV_H = ["snapshot_date", "store_code", "sku_code", "on_hand_qty", "received_qty", "counted_by"]


def baseline():
    base = f"{ROOT}/baseline"
    masters(base)
    onhand = {(st, sk): random.randint(40, 120) for st in stores for sk in skus}
    tid = 1
    for d in range(DAYS):
        day = START + dt.timedelta(days=d)
        pos, sold = [], {}
        for st in stores:
            for _ in range(random.randint(50, 70)):
                ts = dt.datetime.combine(day, dt.time(random.randint(8, 21), random.randint(0, 59)))
                lm = random.choice(members) if random.random() < 0.55 else ""
                for ln in range(1, random.randint(1, 4) + 1):
                    sk = random.choice(skus); q = random.randint(1, 3)
                    disc = round(price[sk] * q * 0.1, 2) if random.random() < 0.1 else 0
                    pos.append([f"T{tid:08d}", ln, store_variant(st), sku_variant(sk), ts.isoformat(), q, price[sk], disc, f"R{random.randint(1, 6)}", lm])
                    sold[(st, sk)] = sold.get((st, sk), 0) + q
                tid += 1
        write_csv(f"{base}/pos/pos_{day:%Y%m%d}.csv", POS_H, pos)
        inv = []
        for st in stores:
            for sk in skus:
                rec = random.choice([0, 0, 0, 24]) if onhand[(st, sk)] < 60 else 0
                onhand[(st, sk)] = onhand[(st, sk)] + rec - sold.get((st, sk), 0)
                reported = onhand[(st, sk)]
                if random.random() < 0.004:  # shrinkage / miscount -> recon break
                    reported -= random.randint(2, 6)
                    onhand[(st, sk)] = reported
                inv.append([day.isoformat(), st, sk, reported, rec, "system"])
        write_csv(f"{base}/inventory/inv_{day:%Y%m%d}.csv", INV_H, inv)
        write_jsonl(f"{base}/ecom/ecom_{day:%Y%m%d}.json", [ecom_order(day) for _ in range(120)])
        write_jsonl(f"{base}/loyalty/loyalty_{day:%Y%m%d}.json", [loyalty_event(day) for _ in range(150)])
    promos = [[f"PR{i:03d}", random.choice(skus), random.choice(stores), (START + dt.timedelta(days=random.randint(0, 20))).isoformat(), None, random.choice([10, 20, 30])] for i in range(25)]
    for p in promos:
        p[4] = (dt.date.fromisoformat(p[3]) + dt.timedelta(days=5)).isoformat()
    write_csv(f"{base}/master/promotions.csv", ["promo_id", "sku_id", "store_id", "start_date", "end_date", "discount_pct"], promos)
    docs(base)
    return tid


_oid = [1]; _eid = [1]


def ecom_order(day, **over):
    ts = dt.datetime.combine(day, dt.time(random.randint(0, 23), random.randint(0, 59)))
    items = [{"sku": sku_variant(s), "qty": random.randint(1, 2), "price": price[s], "promo": random.choice([None, None, "PR001"])} for s in random.sample(skus, random.randint(1, 4))]
    o = {"order_id": f"EO{_oid[0]:07d}", "order_ts": ts.isoformat(), "channel": random.choice(["web", "app"]),
         "customer": {"loyalty_id": random.choice(members), "email_hash": f"h{random.randint(1, 99999)}"},
         "fulfil_store": random.choice(stores), "items": items,
         "payment": {"method": random.choice(["card", "paypal", "giftcard"]), "total": round(sum(i["qty"] * i["price"] for i in items), 2)},
         "ingested_at": (ts + dt.timedelta(minutes=random.randint(5, 50))).isoformat()}
    _oid[0] += 1; o.update(over); return o


def loyalty_event(day, **over):
    et = random.choice(["EARN", "EARN", "EARN", "REDEEM", "TIER_CHANGE"])
    pts = random.randint(10, 500)
    e = {"event_id": f"LE{_eid[0]:08d}", "event_type": et,
         "event_ts": dt.datetime.combine(day, dt.time(random.randint(8, 22), random.randint(0, 59))).isoformat(),
         "member": {"loyalty_id": random.choice(members), "tier": random.choice(["SILVER", "GOLD", "PLATINUM"])},
         "reward": {"points": pts if et != "REDEEM" else -pts, "reason": "purchase" if et == "EARN" else et.lower()},
         "store_id": random.choice(stores)}
    _eid[0] += 1; e.update(over); return e


# ---------------- Documents ----------------
COMPLAINTS = [
    ("The checkout line at the {c} store took 40 minutes and only two registers were open. Very frustrating.", "wait time"),
    ("I was charged twice for my order and the refund still hasn't arrived after two weeks.", "billing"),
    ("Staff in {c} were incredibly helpful finding the right size. Great experience!", None),
    ("My online order arrived with a broken item and the packaging was damaged.", "product damage"),
    ("Loyalty points from my last three purchases never showed up in my account.", "loyalty points"),
    ("Shelves were empty for most of the electronics aisle in {c}.", "stock availability"),
    ("Love the new app, ordering for pickup was quick and easy.", None),
    ("The store manager was rude when I asked about the price match policy.", "staff behavior"),
]


def invoice_pdf(path, inv_no, sup, store, lines, layout="A"):
    c = canvas.Canvas(mk(path), pagesize=A4); y = 800
    if layout == "A":
        c.setFont("Helvetica-Bold", 16); c.drawString(50, y, f"INVOICE  {inv_no}"); y -= 25
        c.setFont("Helvetica", 10)
        for t in [f"Supplier: {sup} - Supplier {sup[-3:]} Ltd", f"Invoice Date: 2026-11-{random.randint(2, 27):02d}", f"Ship To Store: {store}", "Terms: NET30", "Currency: USD"]:
            c.drawString(50, y, t); y -= 15
        y -= 10; c.drawString(50, y, "SKU          Description            Qty     Unit Price     Amount"); y -= 15
        for sk, q, p in lines:
            c.drawString(50, y, f"{sk:<12} Item {sk:<17} {q:<7} {p:<14.2f} {q * p:.2f}"); y -= 14
        y -= 10; c.drawString(50, y, f"TOTAL DUE: USD {sum(q * p for _, q, p in lines):.2f}")
    else:  # Layout B: new supplier template - different labels, order and column sequence
        c.setFont("Helvetica-Bold", 14); c.drawString(50, y, f"Supplier {sup[-3:]} Ltd  |  Tax Invoice"); y -= 20
        c.setFont("Helvetica", 9)
        for t in [f"Doc Ref No.: {inv_no}", f"Vendor Code: {sup}", f"Billing Date: 27/11/2026", f"Deliver-To Location: {store.replace('S', 'store-').replace('-0', '-').replace('-0', '-')}", "Payment: 45 days net"]:
            c.drawRightString(550, y, t); y -= 13
        y -= 15; c.drawString(50, y, "Line | Amount (USD) | Units | Rate | Article No. | Article"); y -= 14
        for i, (sk, q, p) in enumerate(lines, 1):
            c.drawString(50, y, f"{i} | {q * p:.2f} | {q} | {p:.2f} | {int(sk[3:])} | Item {sk}"); y -= 13
        y -= 10; c.drawString(50, y, f"Grand Total (incl. 0% tax): {sum(q * p for _, q, p in lines):.2f} USD")
    c.save()


def audit_pdf(path, store, findings):
    c = canvas.Canvas(mk(path), pagesize=A4); y = 800
    c.setFont("Helvetica-Bold", 15); c.drawString(50, y, f"STORE AUDIT REPORT - {store}"); y -= 22
    c.setFont("Helvetica", 10); c.drawString(50, y, f"Audit Date: 2026-11-{random.randint(5, 25):02d}   Auditor: Regional QA Team"); y -= 25
    for i, (area, sev, txt) in enumerate(findings, 1):
        c.drawString(50, y, f"Finding {i}: [{sev}] {area} - {txt}"); y -= 16
    c.drawString(50, y - 10, f"Overall Score: {random.randint(62, 95)}/100"); c.save()


def docs(base):
    for i in range(1, 11):
        sup = random.choice(sups); st = random.choice(stores)
        lines = [(sk, random.randint(6, 48), round(price[sk] * 0.6, 2)) for sk in random.sample([s for s in skus if sku_sup[s] == sup] or skus, 3)]
        invoice_pdf(f"{base}/docs/invoices/INV-{2026000 + i}.pdf", f"INV-{2026000 + i}", sup, st, lines, "A")
    areas = [("Cold chain", "HIGH", "Freezer temp logged at -9C, above -18C threshold"), ("Signage", "LOW", "Outdated promo signage in aisle 4"),
             ("Safety", "MEDIUM", "Blocked fire exit at rear stockroom"), ("Shrinkage", "HIGH", "Electronics cage left unlocked"),
             ("Pricing", "MEDIUM", "Shelf price differs from POS price on 6 items")]
    for st in stores[:5]:
        audit_pdf(f"{base}/docs/audits/AUDIT-{st}.pdf", st, random.sample(areas, 3))
    for i in range(1, 16):
        txt, _ = random.choice(COMPLAINTS); city = random.choice(CITIES)
        with open(mk(f"{base}/docs/feedback/FB-{i:04d}.txt"), "w") as f:
            f.write(f"Customer ID: {random.choice(members)}\nChannel: {random.choice(['email', 'web form', 'call center'])}\nDate: 2026-11-{random.randint(1, 28):02d}\n\n{txt.format(c=city)}\n")


def scenarios(next_tid):
    sc = f"{ROOT}/scenarios"
    day = START + dt.timedelta(days=DAYS)  # 2026-11-29
    # 1. Normal day
    rows = []
    for st in stores:
        for _ in range(55):
            sk = random.choice(skus)
            rows.append([f"T{next_tid:08d}", 1, st, sk, f"{day}T12:00:00", 1, price[sk], 0, "R1", ""]); next_tid += 1
    write_csv(f"{sc}/s1_normal/pos/pos_{day:%Y%m%d}.csv", POS_H, rows)
    # 2. Duplicates: same txns re-sent in a second file + in-file exact duplicates
    dup = rows[:150] + rows[:40]
    write_csv(f"{sc}/s2_duplicates/pos/pos_{day:%Y%m%d}_resend.csv", POS_H, dup)
    # 3. Delayed ecom feed: business date 2026-11-20 arriving now
    late_day = START + dt.timedelta(days=19)
    write_jsonl(f"{sc}/s3_late_ecom/ecom/ecom_{late_day:%Y%m%d}_late.json",
                [ecom_order(late_day, ingested_at="2026-11-29T09:00:00") for _ in range(80)])
    # 4. Malformed loyalty events
    bad = [loyalty_event(day) for _ in range(20)]
    bad += [loyalty_event(day, member=None) for _ in range(5)]                      # missing required
    bad += [loyalty_event(day, event_ts="not-a-date") for _ in range(3)]             # bad type
    bad += [loyalty_event(day, reward={"points": "fifty"}) for _ in range(3)]       # wrong datatype
    bad += [loyalty_event(day, campaign_code="XMAS26") for _ in range(4)]            # schema drift (new field)
    bad += ['{"event_id": "LE_BROKEN_1", "event_type": "EARN", "member": {"loyalty_id": ', '<<<garbage>>>']  # unparsable
    write_jsonl(f"{sc}/s4_malformed_loyalty/loyalty/loyalty_{day:%Y%m%d}.json", bad)
    # 5. Missing store identifiers
    ms = []
    for i in range(60):
        sk = random.choice(skus)
        ms.append([f"T{next_tid:08d}", 1, "" if i % 3 == 0 else ("UNKNOWN" if i % 3 == 1 else random.choice(stores)), sk, f"{day}T15:00:00", 1, price[sk], 0, "R2", ""]); next_tid += 1
    write_csv(f"{sc}/s5_missing_store/pos/pos_{day:%Y%m%d}_ms.csv", POS_H, ms)
    # 6. New invoice layout
    for i in range(1, 4):
        sup = random.choice(sups); st = random.choice(stores)
        lines = [(sk, random.randint(6, 48), round(price[sk] * 0.6, 2)) for sk in random.sample(skus, 3)]
        invoice_pdf(f"{sc}/s6_new_invoice_layout/docs/invoices/INV-B-{9000 + i}.pdf", f"INVB-{9000 + i}", sup, st, lines, "B")


if __name__ == "__main__":
    t = baseline(); scenarios(t); print("generated under", os.path.abspath(ROOT))
