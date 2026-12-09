# Step-by-step walkthrough

How the Store Operations & Customer Loyalty Intelligence POC works, in the order data flows through it.
Everything runs inside the Snowflake database `RETAIL_INTEL_POC`.

| Schema | Layer | Purpose |
|---|---|---|
| `RAW` | Bronze | Data exactly as it arrives, plus the file and line it came from |
| `CLEAN` | Silver | Standardized, de-duplicated, validated data |
| `MART` | Gold | Trusted tables and views for reporting |
| `CONTROL` | Controls | Configuration, logs, quarantine, reviews, approvals |

---

## Step 1 — Setup (`sql/01_setup.sql`)

**What it does**
- Creates the database, the four schemas, CSV/JSON file formats and the landing stage `RAW.LANDING`.
  The stage has one folder per source: `pos/`, `inventory/`, `ecom/`, `loyalty/`, `master/`, `docs/`.
- Creates the control tables used by every later step.

**Key tables**
- `CONTROL.SOURCE_CONFIG`: one row per feed (folder, file format, target table, expected frequency, late SLA, owner).
  Adding a feed means adding a row here, not writing new code. This is the metadata-driven onboarding.
- `CONTROL.SCHEMA_REGISTRY`: the contract for each JSON feed (field path, type, required or not).
- `CONTROL.STORE_XWALK`, `CONTROL.SKU_XWALK`: map source codes to canonical IDs.
- `CONTROL.PIPELINE_RUN_LOG`: one row per pipeline step per run (status, row counts, attempt number).

---

## Step 2 — Sample data (`generators/generate_data.py`)

No production data was supplied, so this script creates realistic synthetic data. It is seeded (seed 42), so every run produces the same data.

**Baseline (normal) data, `data/baseline/`**
- Masters: 10 stores, 200 SKUs, 20 suppliers, 25 promotions.
- 28 days (1–28 Nov 2026) of POS transactions (~42.5k lines) and daily inventory snapshots (56k rows).
- E-commerce orders (JSON with nested `customer`, `items[]`, `payment`) and loyalty events (JSON with nested `member`, `reward`).
- Documents: 10 supplier invoices (PDF, layout A), 5 store audit reports (PDF), 15 customer feedback notes (text).

**Built-in messiness**
- Store codes arrive in 4 formats: `S001`, `store-1`, `STR_001`, `s001`. SKU codes in 3: `SKU00012`, `12`, `sku-12`.
- About 0.4% of inventory counts are deliberately wrong, to simulate shrinkage or miscounts.

**Failure scenarios, `data/scenarios/`**

| Folder | What it contains |
|---|---|
| `s1_normal` | A clean new day (29 Nov), 550 lines |
| `s2_duplicates` | 150 already-sent lines re-sent, plus 40 in-file copies |
| `s3_late_ecom` | 80 orders for 20 Nov arriving 9 days late |
| `s4_malformed_loyalty` | Missing member, bad timestamp, wrong type, unparsable JSON, a new field |
| `s5_missing_store` | 60 POS lines: 20 with a blank store, 20 with `UNKNOWN` |
| `s6_new_invoice_layout` | 3 invoices in a new supplier template (layout B) |

---

## Step 3 — Bronze: loading raw files (`sql/02_bronze.sql`)

**`CONTROL.SP_LOAD_SOURCES(run_id, max_attempts)`**
1. Reads every active CSV/JSON row from `SOURCE_CONFIG`.
2. Builds and runs a `COPY INTO` for each feed, adding the lineage columns `_SOURCE_FILE`, `_FILE_ROW`, `_LOADED_AT`.
3. Uses `ON_ERROR=CONTINUE`, so one bad row never blocks a file.
4. **Safe retry (bounded self-healing):** Snowflake remembers which files it has already loaded, so re-running never double-loads. A failed load is retried up to `max_attempts` times with exponential backoff. Every attempt is logged.

**Why JSON is stored as text:** e-commerce and loyalty files are loaded line by line as plain strings (`RAW_LINE`), not parsed during COPY. An unparsable payload is therefore kept and quarantined later instead of being silently lost.

**`CONTROL.SP_REGISTER_DOCS()`** refreshes the stage's directory table and registers each new file under `docs/` in `RAW.DOCUMENTS` (document ID, path, folder, size, modified time).

---

## Step 4 — Silver: cleaning and checking (`sql/03_silver.sql`)

**`CONTROL.SP_BUILD_SILVER(run_id)`** runs these steps in order.

1. **Masters:** builds `CLEAN.STORE`, `SKU`, `SUPPLIER` and `PROMOTION` with proper types.
2. **ID standardization:** `CONTROL.STD_STORE()` turns any store-code variant into `S###`, and `CONTROL.STD_SKU()` turns any SKU variant into `SKU#####`. New source codes that match the master are learned into the crosswalks automatically.
3. **POS de-duplication:**
   - The key is `TXN_ID-LINE_NO`, plus a content hash of the row.
   - Repeated keys are logged in `CONTROL.DEDUP_LOG`: `EXACT_DUPLICATE` if the content is identical, `CONFLICTING_VERSION` if not. The log also records the files involved.
   - `CLEAN.POS_LINE` keeps the latest version only.
4. **POS quarantine:** rows with a missing or unknown store, an unknown SKU, a bad timestamp, or a bad quantity or price go to `CONTROL.QUARANTINE` with a reason and the original payload. They are excluded from Silver, but not deleted.
5. **Inventory:** `CLEAN.INVENTORY_SNAPSHOT`, with standardized IDs and one row per date, store and SKU.
6. **JSON contract check:** each e-commerce and loyalty record is checked against `SCHEMA_REGISTRY`:
   - required fields must be present
   - timestamps must parse
   - numbers must be numeric
   - objects and arrays must have the right type
   Violations go to quarantine with a reason such as `MISSING_REQUIRED:member.loyalty_id`. Unparsable lines get `UNPARSABLE_JSON`.
7. **Flattening:** `CLEAN.ECOM_ORDER` (one row per order) and `CLEAN.ECOM_ORDER_LINE` (one row per item, using `LATERAL FLATTEN`).
8. **Late feeds:** each order gets an `ARRIVAL_LAG_HRS`. Anything over the SLA in `SOURCE_CONFIG` is flagged `IS_LATE`. `CONTROL.FEED_WATERMARK` marks that business date `LATE_RESTATED`, and Gold totals for that date are recomputed.
9. **Schema drift:** top-level JSON keys missing from the registry are logged in `CONTROL.SCHEMA_DRIFT_LOG`. They are kept in `CLEAN.LOYALTY_EVENT.EXTRA_ATTRIBUTES`, not rejected.

---

## Step 5 — Documents: AI extraction (`sql/04_documents.sql`)

**`CONTROL.SP_PROCESS_DOCUMENTS(run_id, conf_threshold)`** handles every new document.

1. **Read:** `AI_PARSE_DOCUMENT` (LAYOUT mode) converts the PDF or text into content and stores it in `CLEAN.DOC_TEXT`.
2. **Classify:** `AI_CLASSIFY` labels the document `supplier_invoice`, `store_audit_report` or `customer_feedback`.
   - If the AI's label disagrees with the folder the file arrived in, the document is **held** and a `CLASSIFICATION_CONFLICT` item goes to `CONTROL.REVIEW_QUEUE`.
3. **Layout fingerprint:** the set of field labels in the document (e.g. "Invoice Date:", "Ship To Store:") is hashed.
   - An invoice with an unseen fingerprint creates a `NEW_DOCUMENT_LAYOUT` request in `CONTROL.APPROVAL_REQUESTS`.
   - Approved templates are recorded in `CONTROL.DOC_LAYOUT_REGISTRY`.
4. **Extract**, using `AI_EXTRACT` with questions that work for any layout:

   | Document | Fields | Target table |
   |---|---|---|
   | Invoice header | Number, supplier, date, store, total, terms | `CLEAN.DOC_INVOICE_HEADER` |
   | Invoice lines | SKU, quantity, unit price, amount (separate call) | `CLEAN.DOC_INVOICE_LINE` |
   | Audit | Store, date, score, and each finding's area, severity and description | `CLEAN.DOC_AUDIT_FINDING` |
   | Feedback | Customer, channel, date, summary, city; sentiment from `AI_SENTIMENT`; complaint category from `AI_CLASSIFY`; P1/P2/P3 priority | `CLEAN.DOC_FEEDBACK` |

5. **Confidence:** `AI_EXTRACT` gives no confidence score, so confidence is the share of deterministic checks passed. For invoices, the 7 checks are:
   - invoice number present
   - supplier is in the master
   - date is valid
   - store is in the master
   - total equals the sum of the lines
   - every line's quantity × price = amount, and its SKU is in the master
   - the layout is approved

   All results are stored in a `CHECKS` column.
6. **Review routing:** every failed check, and every score below the threshold (0.85), becomes a `REVIEW_QUEUE` row.
7. **Complaints:** every negative feedback item raises a `COMPLAINT_DISPOSITION` approval request with a proposed action.
8. **Provenance:** every extraction stores `SOURCE_PATH` (the stage file), and invoices also keep the raw AI response (`RAW_EXTRACT`).

**Human actions**
- `SP_APPROVE_LAYOUT(fingerprint, approver)`: accepts a template and re-scores the affected invoices.
- `SP_REVIEW_DECISION(doc_id, field, decision, corrected_value, reviewer)`: confirms or corrects an extraction.
- `SP_DECIDE(request_id, APPROVED|REJECTED, approver, note)`: decides an approval request.

---

## Step 6 — Gold: trusted outputs (`sql/05_gold.sql`)

**Dimensions (views):** `MART.DIM_STORE`, `DIM_SKU`, `DIM_SUPPLIER`, `DIM_CUSTOMER`.

**Facts:**

| Object | Content |
|---|---|
| `MART.FCT_SALES_DAILY` | Sales per date × store × SKU × channel (STORE/ECOM): units, net sales, discounts, transactions, loyalty customers, `SOURCE_FILES` |
| `MART.FCT_INVENTORY_POSITION` | On-hand, received, sold, expected on-hand, variance, low-stock flag |
| `MART.FCT_LOYALTY_ACTIVITY` | Feed events plus **approved** reward adjustments only, with `APPROVED_BY` |
| `MART.FCT_INVOICE_LINES` | Extracted invoice lines with confidence, layout, and `IS_TRUSTED` (no pending review) |
| `MART.FCT_CUSTOMER_FEEDBACK` | Feedback with review status, reviewer, proposed action and disposition decision |
| `MART.FCT_STORE_AUDIT` | Audit findings |

The first four facts are dynamic tables, so Snowsight shows their lineage graph.

**Reconciliation views**
- `RECON_POS_CONTROL_TOTALS`: per date, raw rows = duplicates + quarantined + clean rows, and Silver amount = Gold amount. The status is `RECONCILED` or `BREAK`.
- `RECON_SALES_VS_INVENTORY` and `RECON_INVENTORY_BREAKS`: previous on-hand + received − sold should equal today's on-hand.
- `RECON_ECOM_ORDER_TOTALS`: each order's total equals the sum of its lines.
- `RECON_INVOICE_CONTROL`: each invoice's total equals the sum of its lines.

**Data quality**
- `CONTROL.DQ_RULES` holds 13 rules as SQL. Each rule returns the store, failed rows and total rows, with a threshold and a severity.
  The rules cover validity, uniqueness, completeness, accuracy, consistency and timeliness.
- `CONTROL.SP_RUN_DQ(run_id)` runs every rule and writes PASS, WARN or FAIL per store to `CONTROL.DQ_RESULTS`.
- `MART.DQ_STORE_SCORECARD` summarizes the results per store.

**Approval proposals, `CONTROL.SP_RAISE_PROPOSALS`**
- **Pricing correction:** a POS price differs from the list price with no active promotion, or an audit has a pricing finding.
- **Loyalty reward adjustment:** a customer complaint about missing points. The points are estimated from the customer's POS spend on days with no EARN event.

Proposals are never applied automatically. Only `APPROVED` rows flow into Gold.

**Anomaly agent, `CONTROL.SP_EXPLAIN_ANOMALIES(run_id, z_threshold)`**
- Finds store days whose sales are far from normal (|z| ≥ 2.5).
- Collects context for the same store and date: transaction count vs typical, promotions, removed duplicates, quarantined rows, late feeds, audit findings.
- Asks `AI_COMPLETE('llama3.1-70b')` for the likely cause and one recommended action, and stores the answer in `CONTROL.ANOMALY_INSIGHTS`.

**Orchestration**
- `CONTROL.SP_RUN_PIPELINE(run_id)` runs everything in order.
- The task chain is `T_LOAD` (hourly) → `T_SILVER` and `T_DOCS` in parallel → `T_PROPOSALS` → `T_DQ` → `T_ANOMALY`.
- The tasks are created **suspended**. To schedule them, resume them child first:
  ```sql
  ALTER TASK RETAIL_INTEL_POC.CONTROL.T_ANOMALY RESUME;
  ALTER TASK RETAIL_INTEL_POC.CONTROL.T_DQ RESUME;
  ALTER TASK RETAIL_INTEL_POC.CONTROL.T_PROPOSALS RESUME;
  ALTER TASK RETAIL_INTEL_POC.CONTROL.T_SILVER RESUME;
  ALTER TASK RETAIL_INTEL_POC.CONTROL.T_DOCS RESUME;
  ALTER TASK RETAIL_INTEL_POC.CONTROL.T_LOAD RESUME;
  ```

---

## Step 7 — Demo scenarios (`tests/run_scenarios.py`)

For each scenario folder, the script:
1. snapshots 16 metrics (raw and clean counts, duplicates, quarantine, drift, late feeds, invoices, reviews, approvals, reconciliation breaks, Gold sales)
2. uploads the scenario files to the stage
3. runs `SP_RUN_PIPELINE`
4. snapshots the metrics again
5. checks the expected deltas
6. writes before, after, delta and pass/fail to `CONTROL.SCENARIO_EVIDENCE` and `tests/evidence/scenario_results.json`

| # | Scenario | Result |
|---|---|---|
| 1 | Normal | +550 raw, +550 clean, 0 reconciliation breaks — PASS |
| 2 | Duplicates | +190 raw, +0 clean, 190 rows removed — PASS |
| 3 | Late e-com feed | 80 late orders, 20 Nov restated, Gold e-com +$32.8k — PASS |
| 4 | Malformed loyalty | 13 quarantined, `campaign_code` drift logged — PASS |
| 5 | Missing store IDs | 40 quarantined, 20 clean, still reconciled — PASS |
| 6 | New invoice layout | 3 extracted, layout held for approval — PASS |

---

## Step 8 — Human decisions (`sql/06_human_decisions.sql`)

Example decisions recorded for the demo (they are scripted, not made by real reviewers):

| Item | Decision |
|---|---|
| New invoice layout B | Approved by the data steward |
| INV-B-9002 | AP reviewer corrected the SKUs (the AI had read the description column instead of the article number) |
| 7 neutral-sentiment complaints | 4 corrected to negative, 2 confirmed, 1 left pending |
| Loyalty adjustment | AI proposed 2,594 points; the manager approved 420 |
| 4 complaint dispositions | 3 approved, 1 rejected (escalated to HR) |
| 3 pricing corrections | 2 approved, 1 left pending |

After the decisions, the Gold dynamic tables are refreshed and data quality is re-run (run `POST_REVIEW`).

---

## Step 9 — Tests and AI log

**`tests/test_pipeline.py`** runs 20 assertions, all passing. Examples:
- no duplicate lines in Silver
- every raw row is accounted for
- the Silver and Gold sales totals agree
- missing-store rows are quarantined
- unparsable JSON is kept, not dropped
- drift fields are retained
- the late date is restated
- every document is extracted, and invoice totals tie
- the new layout needed approval
- pending loyalty adjustments never reach Gold
- every decision has a decider and a timestamp
- re-running the loader loads 0 rows (idempotency)

**`sql/07_ai_usage_log.sql`** fills `CONTROL.AI_USAGE_LOG`. It records where AI was used (design-time assistance and run-time Cortex functions), how each output was validated, and the human decision. It includes the 3 real AI mistakes the controls caught:
1. a feedback file classified as an audit
2. an invoice where the AI read the wrong column
3. an anomaly explanation that blamed an unrelated late feed

---

## Step 10 — Report (`docs/report.html`)

A 17-section HTML report:
- problem, assumptions and source patterns
- architecture, data-flow, data-model and document-processing diagrams (Mermaid)
- controls, Gold metrics and document evidence
- data quality and reconciliation, scenario results and human decisions
- AI log, PDLC mapping, lessons learned and repo layout

---

## How to run it yourself

```bash
./deploy.sh              # everything: data, objects, baseline, scenarios, decisions, tests
RUN_DEMO=0 ./deploy.sh   # objects + baseline only
```

Useful queries:
```sql
SELECT * FROM RETAIL_INTEL_POC.CONTROL.QUARANTINE;
SELECT * FROM RETAIL_INTEL_POC.CONTROL.DEDUP_LOG;
SELECT * FROM RETAIL_INTEL_POC.MART.RECON_POS_CONTROL_TOTALS ORDER BY BUSINESS_DATE;
SELECT * FROM RETAIL_INTEL_POC.MART.DQ_STORE_SCORECARD WHERE RUN_ID = 'POST_REVIEW';
SELECT * FROM RETAIL_INTEL_POC.CONTROL.APPROVAL_REQUESTS ORDER BY RAISED_AT;
SELECT * FROM RETAIL_INTEL_POC.CONTROL.REVIEW_QUEUE;
SELECT * FROM RETAIL_INTEL_POC.CONTROL.SCENARIO_EVIDENCE;
SELECT * FROM RETAIL_INTEL_POC.CONTROL.AI_USAGE_LOG;
```
