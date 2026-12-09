"""Demo scenario runner: lands each failure-scenario feed, runs the pipeline, and records evidence.

Usage: python3 tests/run_scenarios.py   (requires a configured `snow` CLI connection)
Evidence is written to RETAIL_INTEL_POC.CONTROL.SCENARIO_EVIDENCE and tests/evidence/scenario_results.json
"""
import json, os, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "scenarios")
DB = "RETAIL_INTEL_POC"


def sql(q):
    out = subprocess.run(["snow", "sql", "--format", "json", "-q", f"USE DATABASE {DB}; USE WAREHOUSE COMPUTE_WH; {q}"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(out.stderr or out.stdout)
    res = json.loads(out.stdout)
    return res[-1] if res and isinstance(res[0], list) else res


def one(q):
    r = sql(q)
    return list(r[0].values())[0] if r else None


def upload(scn):
    root = os.path.join(DATA, scn)
    for d, _, files in os.walk(root):
        for f in files:
            rel = os.path.relpath(d, root)
            subprocess.run(["snow", "stage", "copy", os.path.join(d, f), f"@{DB}.RAW.LANDING/{rel}/", "--overwrite"], capture_output=True, check=True)


METRICS = {
    "pos_raw": "SELECT COUNT(*) FROM RAW.POS_TRANSACTIONS",
    "pos_clean": "SELECT COUNT(*) FROM CLEAN.POS_LINE",
    "dup_keys": "SELECT COUNT(*) FROM CONTROL.DEDUP_LOG",
    "dup_rows_removed": "SELECT COALESCE(SUM(COPIES-1),0) FROM CONTROL.DEDUP_LOG",
    "quarantine_pos": "SELECT COUNT(*) FROM CONTROL.QUARANTINE WHERE SOURCE_NAME='POS'",
    "quarantine_loyalty": "SELECT COUNT(*) FROM CONTROL.QUARANTINE WHERE SOURCE_NAME='LOYALTY_EVENTS'",
    "schema_drift_fields": "SELECT COUNT(*) FROM CONTROL.SCHEMA_DRIFT_LOG",
    "late_restated_dates": "SELECT COUNT(*) FROM CONTROL.FEED_WATERMARK WHERE STATUS='LATE_RESTATED'",
    "ecom_late_orders": "SELECT COUNT_IF(IS_LATE) FROM CLEAN.ECOM_ORDER",
    "invoices": "SELECT COUNT(*) FROM CLEAN.DOC_INVOICE_HEADER",
    "layouts_pending": "SELECT COUNT(*) FROM CONTROL.DOC_LAYOUT_REGISTRY WHERE STATUS='PENDING_REVIEW'",
    "review_pending": "SELECT COUNT(*) FROM CONTROL.REVIEW_QUEUE WHERE STATUS='PENDING'",
    "approvals_pending": "SELECT COUNT(*) FROM CONTROL.APPROVAL_REQUESTS WHERE STATUS='PENDING'",
    "recon_breaks": "SELECT COUNT_IF(STATUS='BREAK') FROM MART.RECON_POS_CONTROL_TOTALS",
    "gold_store_sales": "SELECT ROUND(SUM(NET_SALES),2) FROM MART.FCT_SALES_DAILY WHERE CHANNEL='STORE'",
    "gold_ecom_sales": "SELECT ROUND(SUM(NET_SALES),2) FROM MART.FCT_SALES_DAILY WHERE CHANNEL='ECOM'",
}


def snapshot():
    q = " UNION ALL ".join(f"SELECT '{k}' K, ({v})::VARIANT V" for k, v in METRICS.items())
    return {r["K"]: json.loads(r["V"]) if isinstance(r["V"], str) else r["V"] for r in sql(q)}


SCENARIOS = [
    ("s1_normal", "Normal processing: new business day for all stores",
     lambda b, a: a["pos_clean"] - b["pos_clean"] == 550 and a["recon_breaks"] == 0),
    ("s2_duplicates", "Duplicate POS transactions: same 150 lines re-sent + 40 in-file duplicates",
     lambda b, a: a["pos_clean"] == b["pos_clean"] and a["dup_rows_removed"] - b["dup_rows_removed"] == 190 and a["recon_breaks"] == 0),
    ("s3_late_ecom", "Delayed e-commerce feed: 80 orders for 2026-11-20 arriving 9 days late",
     lambda b, a: a["late_restated_dates"] > b["late_restated_dates"] and a["ecom_late_orders"] - b["ecom_late_orders"] == 80),
    ("s4_malformed_loyalty", "Malformed loyalty events: missing member, bad timestamp, wrong type, unparsable JSON, new field",
     lambda b, a: a["quarantine_loyalty"] - b["quarantine_loyalty"] == 13 and a["schema_drift_fields"] > b["schema_drift_fields"]),
    ("s5_missing_store", "Missing / unknown store identifiers on 40 of 60 POS lines",
     lambda b, a: a["quarantine_pos"] - b["quarantine_pos"] == 40 and a["pos_clean"] - b["pos_clean"] == 20 and a["recon_breaks"] == 0),
    ("s6_new_invoice_layout", "New supplier invoice layout (different labels, column order, date format, store code)",
     lambda b, a: a["invoices"] - b["invoices"] == 3 and a["layouts_pending"] > b["layouts_pending"]),
]


def main():
    sql("""CREATE TABLE IF NOT EXISTS CONTROL.SCENARIO_EVIDENCE (SCENARIO STRING, DESCRIPTION STRING, BEFORE VARIANT, AFTER VARIANT, DELTA VARIANT,
           EXPECTATION_MET BOOLEAN, PIPELINE_RESULT VARIANT, TS TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP())""")
    results = []
    for scn, desc, expect in SCENARIOS:
        before = snapshot()
        upload(scn)
        res = sql(f"CALL CONTROL.SP_RUN_PIPELINE('{scn.upper()}')")
        after = snapshot()
        delta = {k: (after[k] - before[k]) if isinstance(after[k], (int, float)) and isinstance(before[k], (int, float)) else after[k] for k in after}
        ok = bool(expect(before, after))
        results.append({"scenario": scn, "description": desc, "passed": ok, "delta": delta})
        payload = json.dumps({"b": before, "a": after, "d": delta, "r": res}).replace("\\", "\\\\").replace("'", "''")
        sql(f"""INSERT INTO CONTROL.SCENARIO_EVIDENCE (SCENARIO, DESCRIPTION, BEFORE, AFTER, DELTA, EXPECTATION_MET, PIPELINE_RESULT)
                SELECT '{scn}', '{desc.replace("'", "''")}', p:b, p:a, p:d, {ok}, p:r FROM (SELECT PARSE_JSON('{payload}') p)""")
        print(f"{'PASS' if ok else 'FAIL'}  {scn}: {json.dumps({k: v for k, v in delta.items() if v})}")
    os.makedirs(os.path.join(HERE, "evidence"), exist_ok=True)
    json.dump(results, open(os.path.join(HERE, "evidence", "scenario_results.json"), "w"), indent=2)


if __name__ == "__main__":
    main()
