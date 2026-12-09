"""Automated assertions over the deployed pipeline (run after tests/run_scenarios.py).

Usage: python3 tests/test_pipeline.py   -> exits non-zero on any failure
"""
import sys
from run_scenarios import one

TESTS = [
    ("Silver has no duplicate POS lines", "SELECT COUNT(*) - COUNT(DISTINCT TXN_ID||'-'||LINE_NO) FROM CLEAN.POS_LINE", 0),
    ("Every raw POS row is kept, de-duplicated or quarantined", "SELECT SUM(UNEXPLAINED_ROWS) FROM MART.RECON_POS_CONTROL_TOTALS", 0),
    ("Silver and Gold sales agree", "SELECT COUNT_IF(SILVER_GOLD_DIFF <> 0) FROM MART.RECON_POS_CONTROL_TOTALS", 0),
    ("No POS line in Silver lacks a valid store", "SELECT COUNT(*) FROM CLEAN.POS_LINE WHERE STORE_ID NOT IN (SELECT STORE_ID FROM CLEAN.STORE)", 0),
    ("Missing / unknown store rows quarantined", "SELECT COUNT(*) FROM CONTROL.QUARANTINE WHERE REASON IN ('MISSING_STORE_ID','UNKNOWN_STORE_ID')", 40),
    ("All store-code variants map to canonical IDs", "SELECT COUNT(DISTINCT STORE_ID) FROM CONTROL.STORE_XWALK", 10),
    ("Malformed loyalty events quarantined", "SELECT COUNT(*) FROM CONTROL.QUARANTINE WHERE SOURCE_NAME='LOYALTY_EVENTS'", 13),
    ("Unparsable JSON captured, not dropped", "SELECT COUNT(*) FROM CONTROL.QUARANTINE WHERE REASON LIKE 'UNPARSABLE_JSON%'", 2),
    ("Schema drift field logged", "SELECT COUNT(*) FROM CONTROL.SCHEMA_DRIFT_LOG WHERE FIELD_PATH='campaign_code'", 1),
    ("Drifted attribute retained in Silver", "SELECT COUNT(*) FROM CLEAN.LOYALTY_EVENT WHERE EXTRA_ATTRIBUTES:campaign_code IS NOT NULL", 4),
    ("Late e-commerce date restated", "SELECT COUNT(*) FROM CONTROL.FEED_WATERMARK WHERE BUSINESS_DATE='2026-11-20' AND STATUS='LATE_RESTATED'", 1),
    ("E-commerce order totals equal line totals", "SELECT COUNT_IF(NOT MATCHED) FROM MART.RECON_ECOM_ORDER_TOTALS", 0),
    ("Every document classified and extracted", "SELECT FAILED_ROWS FROM CONTROL.DQ_RESULTS WHERE RULE_ID='DOC_EXTRACTION_COMPLETE' ORDER BY TS DESC LIMIT 1", 0),
    ("Invoice totals reconcile to extracted lines", "SELECT COUNT_IF(NOT TOTAL_MATCHES) FROM MART.RECON_INVOICE_CONTROL", 0),
    ("New invoice layout required human approval", "SELECT COUNT(*) FROM CONTROL.DOC_LAYOUT_REGISTRY WHERE STATUS='APPROVED' AND APPROVED_BY IS NOT NULL", 2),
    ("Every extraction has provenance", "SELECT COUNT(*) FROM CLEAN.DOC_INVOICE_HEADER WHERE SOURCE_PATH IS NULL", 0),
    ("Pending loyalty adjustments never reach Gold",
     "SELECT COUNT(*) FROM MART.FCT_LOYALTY_ACTIVITY f JOIN CONTROL.APPROVAL_REQUESTS a ON a.REQUEST_ID = f.EVENT_ID WHERE a.STATUS <> 'APPROVED'", 0),
    ("Approved loyalty adjustment is in Gold with approver", "SELECT COUNT(*) FROM MART.FCT_LOYALTY_ACTIVITY WHERE ORIGIN='APPROVED_ADJUSTMENT' AND APPROVED_BY IS NOT NULL", 1),
    ("Every decided approval has decider + timestamp", "SELECT COUNT(*) FROM CONTROL.APPROVAL_REQUESTS WHERE STATUS <> 'PENDING' AND (DECIDED_BY IS NULL OR DECIDED_AT IS NULL)", 0),
    ("Loader is idempotent (re-run loads 0 rows)", "CALL CONTROL.SP_LOAD_SOURCES('IDEMPOTENCY_TEST', 1)", None),
]


def main():
    failed = 0
    for name, q, expected in TESTS:
        got = one(q)
        if expected is None:  # idempotency: every source must report 0 new rows
            import json
            d = json.loads(got) if isinstance(got, str) else got
            ok = all(v == 0 for v in d.values())
        else:
            ok = int(got) == expected
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}  (got {got}{'' if expected is None else f', expected {expected}'})")
    print(f"\n{len(TESTS) - failed}/{len(TESTS)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
