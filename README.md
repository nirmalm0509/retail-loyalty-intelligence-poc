# Store Operations & Customer Loyalty Intelligence — Snowflake POC

AI-driven retail data product: POS/inventory CSV, e-commerce/loyalty JSON and invoice/audit/feedback documents
consolidated into a trusted Gold layer in `RETAIL_INTEL_POC`, with reconciliation, DQ, quarantine and human approval.

Full strategy, diagrams and evidence: `docs/report.html`.
What every file contains: [`FILE_REFERENCE.md`](FILE_REFERENCE.md).
Detailed step-by-step explanation: [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md).
Presentation deck: `docs/POC_Presentation.pptx` (20 slides, regenerate with `python3 generators/build_deck.py`).
Reference workbook: `docs/POC_Reference_Workbook.xlsx` (24 sheets exported from the live tables, regenerate with `python3 generators/export_workbook.py`).

## Layers
| Schema | Contents |
|---|---|
| `RAW` | Landing stage `LANDING`, raw tables with `_SOURCE_FILE/_FILE_ROW/_LOADED_AT`, `DOCUMENTS` registry |
| `CLEAN` | Standardised + de-duplicated POS, inventory, e-com orders/lines, loyalty events, `DOC_*` extractions |
| `MART` | `DIM_*`, `FCT_*` (dynamic tables), `RECON_*` views, `DQ_STORE_SCORECARD` |
| `CONTROL` | `SOURCE_CONFIG`, `SCHEMA_REGISTRY`, crosswalks, `QUARANTINE`, `DEDUP_LOG`, `SCHEMA_DRIFT_LOG`, `FEED_WATERMARK`, `DQ_RULES/RESULTS`, `REVIEW_QUEUE`, `APPROVAL_REQUESTS`, `AI_USAGE_LOG`, `ANOMALY_INSIGHTS`, `SCENARIO_EVIDENCE`, task DAG |

## Deploy
```bash
./deploy.sh            # generate data, create objects, load baseline, run 6 scenarios + tests
RUN_DEMO=0 ./deploy.sh # objects + baseline only
```

## Operate
```sql
CALL RETAIL_INTEL_POC.CONTROL.SP_RUN_PIPELINE('MY_RUN');                     -- full run
CALL RETAIL_INTEL_POC.CONTROL.SP_DECIDE('<request_id>','APPROVED','me','note'); -- approval
CALL RETAIL_INTEL_POC.CONTROL.SP_REVIEW_DECISION('<doc>','<field>','CORRECTED','<value>','me');
CALL RETAIL_INTEL_POC.CONTROL.SP_APPROVE_LAYOUT('<fingerprint>','me');
```

### Onboarding a new feed / store / SKU / supplier
* New feed: insert a row in `CONTROL.SOURCE_CONFIG` (+ contract rows in `CONTROL.SCHEMA_REGISTRY` for JSON) and create the raw table.
* New store/SKU/supplier: add to the master CSV; code variants are learned into the crosswalks automatically.
* New DQ rule: insert into `CONTROL.DQ_RULES` (SQL returning `STORE_ID, FAILED_ROWS, TOTAL_ROWS`).

## Tests
`python3 tests/run_scenarios.py` (6 failure scenarios, evidence in `CONTROL.SCENARIO_EVIDENCE`) and
`python3 tests/test_pipeline.py` (20 assertions).

## Notes
* Data is synthetic (seed 42). Tasks are created suspended.
* AI functions: `AI_PARSE_DOCUMENT`, `AI_CLASSIFY`, `AI_EXTRACT`, `AI_SENTIMENT`, `AI_COMPLETE('llama3.1-70b')`.
* Scenario runner is not reset-safe by itself: re-running adds the scenario files again (they are skipped by COPY load history, so deltas will be 0).
