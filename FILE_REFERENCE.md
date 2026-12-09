# File reference — what every file contains

Use this as a map of the repository. Start with **README.md** for the overview, **docs/WALKTHROUGH.md** for the
step-by-step explanation, **docs/POC_Presentation.pptx** to present, and **docs/POC_Reference_Workbook.xlsx** for the results.

All Snowflake objects live in database `RETAIL_INTEL_POC` (schemas `RAW`, `CLEAN`, `MART`, `CONTROL`).

---

## Top level

| File | What it contains |
|---|---|
| `README.md` | Project overview: the four layers, how to deploy and operate, how to onboard new feeds, stores or DQ rules, where the docs are |
| `FILE_REFERENCE.md` | This file: a description of every file and folder |
| `deploy.sh` | One-command deployment: generates the data, creates all Snowflake objects, uploads files, loads the baseline, then runs the 6 scenarios, human decisions and tests. `RUN_DEMO=0 ./deploy.sh` stops after the baseline |
| `.gitignore` | Excludes Python cache files |

## `docs/` — deliverables and explanation

| File | What it contains |
|---|---|
| `report.html` | The main artifact: a 17-section HTML report with diagrams (opens in any browser). Covers problem, assumptions, sources, architecture, data flow, data model, document processing, controls, Gold metrics, extraction evidence, DQ and reconciliation, scenario results, human decisions, AI log, PDLC mapping, lessons learned and the code layout |
| `POC_Presentation.pptx` | The same content as a 20-slide PowerPoint deck. The diagrams are editable shapes |
| `POC_Reference_Workbook.xlsx` | 24 sheets exported from the live Snowflake tables. The first sheet, **Overview**, explains the rest. Covers scenario results, DQ results / scorecard / rules, the three reconciliations, quarantine, duplicates, schema drift, late feeds, extracted invoices, invoice lines, audit findings, customer feedback, review queue, approvals, anomaly explanations, sales by store, AI usage log, pipeline run log, source config and schema registry |
| `WALKTHROUGH.md` | Detailed step-by-step explanation of the 10 steps: what each step does, which procedure and tables are involved, why it's designed that way, and queries to inspect it |

## `sql/` — Snowflake code (run in order)

| File | What it contains |
|---|---|
| `01_setup.sql` | Creates the database, schemas, file formats, the `RAW.LANDING` stage and the control tables: `SOURCE_CONFIG` (feed onboarding), `SCHEMA_REGISTRY` (JSON contracts), crosswalks, run log, DQ tables, quarantine, drift log, watermark, approvals, review queue, AI usage log |
| `02_bronze.sql` | Raw landing tables with lineage columns. `SP_LOAD_SOURCES` (config-driven COPY with safe retry) and `SP_REGISTER_DOCS` (registers documents from the stage) |
| `03_silver.sql` | `STD_STORE` / `STD_SKU` ID standardization. `SP_BUILD_SILVER` handles masters, crosswalk learning, POS dedup and quarantine, inventory, JSON contract checks, flattening of e-commerce orders, late-feed watermark, loyalty events and schema-drift detection |
| `04_documents.sql` | `SP_PROCESS_DOCUMENTS`: parses, classifies, fingerprints layouts, extracts invoices / audits / feedback with Cortex AI, scores confidence and routes to review. Human actions: `SP_APPROVE_LAYOUT`, `SP_REVIEW_DECISION`, `SP_DECIDE` |
| `05_gold.sql` | Gold layer: dimensions; fact dynamic tables; reconciliation views; 13 DQ rules plus `SP_RUN_DQ` and the store scorecard. `SP_RAISE_PROPOSALS` (pricing and loyalty approvals), `SP_EXPLAIN_ANOMALIES` (AI anomaly agent), `SP_RUN_PIPELINE` and the task DAG (created suspended) |
| `06_human_decisions.sql` | The demo's recorded reviewer and approver decisions (layout approval, extraction correction, feedback review, loyalty, complaint and pricing decisions). These are scripted, not made by real users |
| `07_ai_usage_log.sql` | Fills `CONTROL.AI_USAGE_LOG`: where AI was used, how it was validated, and the human decision, including the 3 AI mistakes the controls caught |

## `generators/` — scripts that create data and deliverables

| File | What it contains |
|---|---|
| `generate_data.py` | Seeded (42) synthetic data generator: masters, 28 days of POS, inventory, e-commerce and loyalty data, invoice and audit PDFs, feedback text, plus the 6 failure-scenario feeds |
| `export_workbook.py` | Rebuilds `docs/POC_Reference_Workbook.xlsx` from the live Snowflake tables |
| `build_deck.py` | Rebuilds `docs/POC_Presentation.pptx` |

## `tests/` — demonstration and regression tests

| File | What it contains |
|---|---|
| `run_scenarios.py` | Runs the 6 demo scenarios. For each one it snapshots metrics, uploads the scenario files, runs the pipeline, snapshots again and checks the expected change. Results are written to `CONTROL.SCENARIO_EVIDENCE` |
| `test_pipeline.py` | 20 automated assertions, e.g. no duplicates in Silver, every raw row accounted for, totals tie, pending approvals never reach Gold, the loader is idempotent. All 20 pass |
| `evidence/scenario_results.json` | Saved output of the scenario run: pass/fail and the metric changes for each scenario. All 6 pass |

## `data/baseline/` — normal sample data (1–28 Nov 2026)

| Folder | Files | What they contain |
|---|---|---|
| `master/` | 4 CSV | `store_master.csv` (10 stores), `sku_master.csv` (200 SKUs), `supplier_master.csv` (20 suppliers), `promotions.csv` (25 promotions) |
| `pos/` | 28 CSV | One file per day of point-of-sale lines; store and SKU codes in mixed formats on purpose |
| `inventory/` | 28 CSV | Daily on-hand and received quantity per store × SKU; about 0.4% deliberately miscounted (shrinkage) |
| `ecom/` | 28 JSON | One order per line, with nested customer, items[] and payment |
| `loyalty/` | 28 JSON | One loyalty event per line (EARN / REDEEM / TIER_CHANGE), with nested member and reward |
| `docs/invoices/` | 10 PDF | Supplier invoices, layout A |
| `docs/audits/` | 5 PDF | Store audit reports, 3 findings each |
| `docs/feedback/` | 15 TXT | Customer feedback notes (praise and complaints) |

## `data/scenarios/` — failure-scenario files used in the demo

| Folder | What it contains |
|---|---|
| `s1_normal/pos/` | A clean new day (29 Nov): 550 POS lines |
| `s2_duplicates/pos/` | 150 already-sent lines re-sent, plus 40 in-file duplicate copies |
| `s3_late_ecom/ecom/` | 80 e-commerce orders for 20 Nov, arriving 9 days late |
| `s4_malformed_loyalty/loyalty/` | Loyalty events with a missing member, bad timestamp, wrong data type, unparsable JSON, and a new field (`campaign_code`) |
| `s5_missing_store/pos/` | 60 POS lines: 20 with a blank store ID, 20 with `UNKNOWN` |
| `s6_new_invoice_layout/docs/invoices/` | 3 invoices in a new supplier template (different labels, column order, date format and store code) |
