"""Export a reference workbook (docs/POC_Reference_Workbook.xlsx) from the live RETAIL_INTEL_POC tables."""
import json, os, subprocess
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "POC_Reference_Workbook.xlsx")


def q(sql):
    r = subprocess.run(["snow", "sql", "--format", "json", "-q", f"USE DATABASE RETAIL_INTEL_POC; {sql}"], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)[-1]


SHEETS = [
    ("Scenario Results", "SELECT SCENARIO, DESCRIPTION, EXPECTATION_MET, TO_JSON(DELTA) DELTA, TS FROM CONTROL.SCENARIO_EVIDENCE ORDER BY TS"),
    ("DQ Results", "SELECT RULE_ID, TABLE_NAME, DIMENSION, STORE_ID, FAILED_ROWS, TOTAL_ROWS, PASS_PCT, STATUS FROM CONTROL.DQ_RESULTS WHERE RUN_ID='POST_REVIEW' ORDER BY STATUS, RULE_ID, STORE_ID"),
    ("DQ Store Scorecard", "SELECT * FROM MART.DQ_STORE_SCORECARD WHERE RUN_ID='POST_REVIEW' ORDER BY STORE_ID"),
    ("DQ Rules", "SELECT RULE_ID, TABLE_NAME, DIMENSION, DESCRIPTION, THRESHOLD_PCT, SEVERITY, CHECK_SQL FROM CONTROL.DQ_RULES ORDER BY RULE_ID"),
    ("Recon POS Totals", "SELECT * FROM MART.RECON_POS_CONTROL_TOTALS ORDER BY BUSINESS_DATE"),
    ("Recon Sales vs Inventory", "SELECT * FROM MART.RECON_SALES_VS_INVENTORY ORDER BY SNAPSHOT_DATE, STORE_ID"),
    ("Recon Invoices", "SELECT * FROM MART.RECON_INVOICE_CONTROL ORDER BY DOC_ID"),
    ("Quarantine", "SELECT SOURCE_NAME, RECORD_KEY, REASON, TO_JSON(PAYLOAD) PAYLOAD, SOURCE_FILE, QUARANTINED_AT FROM CONTROL.QUARANTINE ORDER BY SOURCE_NAME, REASON"),
    ("Dedup Log", "SELECT SOURCE_NAME, RECORD_KEY, DUP_TYPE, COPIES, TO_JSON(FILES) FILES FROM CONTROL.DEDUP_LOG ORDER BY RECORD_KEY"),
    ("Schema Drift", "SELECT * FROM CONTROL.SCHEMA_DRIFT_LOG"),
    ("Late Feeds", "SELECT * FROM CONTROL.FEED_WATERMARK ORDER BY BUSINESS_DATE"),
    ("Invoices Extracted", "SELECT DOC_ID, SOURCE_PATH, INVOICE_NUMBER, SUPPLIER_ID, INVOICE_DATE, STORE_ID, TOTAL_AMOUNT, LINES_SUM, ROUND(CONFIDENCE,3) CONFIDENCE, TO_JSON(CHECKS) CHECKS FROM CLEAN.DOC_INVOICE_HEADER ORDER BY DOC_ID"),
    ("Invoice Lines", "SELECT * FROM CLEAN.DOC_INVOICE_LINE ORDER BY DOC_ID, LINE_NO"),
    ("Audit Findings", "SELECT * FROM CLEAN.DOC_AUDIT_FINDING ORDER BY DOC_ID, FINDING_NO"),
    ("Customer Feedback", "SELECT DOC_ID, SOURCE_PATH, LOYALTY_ID, CHANNEL, FEEDBACK_DATE, SENTIMENT, COMPLAINT_CATEGORY, PRIORITY, CONFIDENCE, COMPLAINT_SUMMARY, REVIEW_STATUS, CORRECTED_VALUE, DISPOSITION_STATUS, PROPOSED_ACTION FROM MART.FCT_CUSTOMER_FEEDBACK ORDER BY DOC_ID"),
    ("Review Queue", "SELECT DOC_ID, DOC_TYPE, FIELD_NAME, ROUND(CONFIDENCE,3) CONFIDENCE, REASON, STATUS, REVIEWER, CORRECTED_VALUE, REVIEWED_AT FROM CONTROL.REVIEW_QUEUE ORDER BY DOC_ID"),
    ("Approvals", "SELECT REQUEST_TYPE, ENTITY_KEY, TO_JSON(PROPOSED_CHANGE) PROPOSED_CHANGE, RATIONALE, STATUS, DECIDED_BY, DECISION_NOTE, RAISED_AT, DECIDED_AT FROM CONTROL.APPROVAL_REQUESTS ORDER BY REQUEST_TYPE, RAISED_AT"),
    ("Anomaly Insights", "SELECT BUSINESS_DATE, STORE_ID, NET_SALES, BASELINE, ROUND(Z_SCORE,2) Z_SCORE, AI_EXPLANATION FROM CONTROL.ANOMALY_INSIGHTS WHERE RUN_ID='ANOMALY_V2' ORDER BY STORE_ID"),
    ("Sales by Store", "SELECT STORE_ID, CHANNEL, SUM(UNITS) UNITS, ROUND(SUM(NET_SALES),2) NET_SALES, SUM(TXNS) TXNS FROM MART.FCT_SALES_DAILY GROUP BY 1,2 ORDER BY 1,2"),
    ("AI Usage Log", "SELECT PHASE, TOOL, PURPOSE, OUTPUT_REF, VALIDATION, HUMAN_DECISION FROM CONTROL.AI_USAGE_LOG"),
    ("Pipeline Run Log", "SELECT RUN_ID, STEP, STATUS, ROWS_IN, ROWS_OUT, ATTEMPT, MESSAGE, TS FROM CONTROL.PIPELINE_RUN_LOG ORDER BY TS"),
    ("Source Config", "SELECT * FROM CONTROL.SOURCE_CONFIG"),
    ("Schema Registry", "SELECT * FROM CONTROL.SCHEMA_REGISTRY ORDER BY SOURCE_NAME, FIELD_PATH"),
]

OVERVIEW = [
    ("Project", "Store Operations & Customer Loyalty Intelligence POC"),
    ("Snowflake database", "RETAIL_INTEL_POC (schemas RAW, CLEAN, MART, CONTROL)"),
    ("Data", "Synthetic, seed 42: 10 stores, 200 SKUs, 20 suppliers, 28 days + 6 failure scenarios"),
    ("Layers", "Bronze RAW -> Silver CLEAN -> Gold MART; controls in CONTROL"),
    ("AI functions", "AI_PARSE_DOCUMENT, AI_CLASSIFY, AI_EXTRACT, AI_SENTIMENT, AI_COMPLETE (llama3.1-70b)"),
    ("Scenarios", "6/6 passed (see 'Scenario Results')"),
    ("Tests", "20/20 passed (tests/test_pipeline.py)"),
    ("Final DQ run", "POST_REVIEW: 82 pass, 12 warn, 1 fail (expected - scenario 5 missing store IDs)"),
    ("Reconciliation", "29/29 dates reconciled; inventory match 99.53%; e-com 3,440/3,440; invoices 13/13"),
    ("Note", "Human decisions are scripted for the demo (sql/06_human_decisions.sql)"),
    ("", ""),
    ("Sheet", "What it shows"),
]
DESC = {
    "Scenario Results": "Before/after deltas for the 6 demo scenarios", "DQ Results": "Every DQ rule result per store, final run",
    "DQ Store Scorecard": "Pass/warn/fail summary per store", "DQ Rules": "The 13 configurable DQ rules (SQL + threshold)",
    "Recon POS Totals": "Raw = duplicates + quarantined + clean, per date", "Recon Sales vs Inventory": "Inventory roll-forward match % per store/day",
    "Recon Invoices": "Invoice header total vs extracted lines", "Quarantine": "Every rejected record with reason and payload",
    "Dedup Log": "Every duplicate key, copies and files", "Schema Drift": "New JSON fields detected", "Late Feeds": "Per business date arrival status",
    "Invoices Extracted": "AI-extracted invoice headers with confidence checks", "Invoice Lines": "AI-extracted invoice line items",
    "Audit Findings": "AI-extracted store audit findings", "Customer Feedback": "Sentiment, category, priority, review & disposition",
    "Review Queue": "Human review items and outcomes", "Approvals": "Pricing / loyalty / complaint / layout approvals and decisions",
    "Anomaly Insights": "AI explanations of unusual store-days", "Sales by Store": "Gold net sales by store and channel",
    "AI Usage Log": "Where AI was used, validation, human decision", "Pipeline Run Log": "Every pipeline step, attempt and row count",
    "Source Config": "Metadata-driven feed onboarding config", "Schema Registry": "JSON contracts",
}

HDR = PatternFill("solid", fgColor="1F3A68")


def style_header(ws, ncol):
    for c in range(1, ncol + 1):
        cell = ws.cell(row=1, column=c); cell.font = Font(bold=True, color="FFFFFF"); cell.fill = HDR
    ws.freeze_panes = "A2"


def autosize(ws):
    for col in ws.columns:
        w = max((len(str(c.value)) if c.value is not None else 0) for c in col[:200])
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(10, w + 2), 70)


def main():
    wb = Workbook(); ov = wb.active; ov.title = "Overview"
    for r in OVERVIEW: ov.append(list(r))
    for name, _ in SHEETS: ov.append([name, DESC[name]])
    ov["A1"].font = Font(bold=True, size=14); ov.cell(row=len(OVERVIEW), column=1).font = Font(bold=True); ov.cell(row=len(OVERVIEW), column=2).font = Font(bold=True)
    autosize(ov)
    for name, sql in SHEETS:
        rows = q(sql); ws = wb.create_sheet(name[:31])
        if not rows: ws.append(["(no rows)"]); continue
        cols = list(rows[0].keys()); ws.append(cols)
        for r in rows:
            ws.append([str(v) if isinstance(v, (dict, list)) else v for v in (r[c] for c in cols)])
        style_header(ws, len(cols))
        for row in ws.iter_rows(min_row=2):
            for c in row: c.alignment = Alignment(vertical="top", wrap_text=isinstance(c.value, str) and len(c.value) > 60)
        autosize(ws); ws.auto_filter.ref = ws.dimensions
        print(f"{name}: {len(rows)} rows")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    wb.save("/tmp/POC_Reference_Workbook.xlsx")
    import shutil; shutil.copy("/tmp/POC_Reference_Workbook.xlsx", OUT)


if __name__ == "__main__":
    main()
