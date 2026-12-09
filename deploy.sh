#!/usr/bin/env bash
# End-to-end deploy of the Retail Intelligence POC into Snowflake (requires a configured `snow` CLI connection).
set -euo pipefail
cd "$(dirname "$0")"
DB=RETAIL_INTEL_POC

python3 generators/generate_data.py
snow sql -f sql/01_setup.sql
snow sql -f sql/02_bronze.sql
snow sql -f sql/03_silver.sql
snow sql -f sql/04_documents.sql

for d in pos inventory ecom loyalty master docs/invoices docs/audits docs/feedback; do
  snow stage copy "data/baseline/$d" "@$DB.RAW.LANDING/$d/" --recursive --overwrite >/dev/null
done

snow sql -q "USE DATABASE $DB; CALL CONTROL.SP_LOAD_SOURCES('BASELINE',3); CALL CONTROL.SP_BUILD_SILVER('BASELINE'); CALL CONTROL.SP_PROCESS_DOCUMENTS('BASELINE',0.85);"
# One-time steward onboarding of the baseline invoice template
snow sql -q "USE DATABASE $DB; CALL CONTROL.SP_APPROVE_LAYOUT((SELECT LAYOUT_FINGERPRINT FROM CONTROL.DOC_LAYOUT_REGISTRY WHERE STATUS='PENDING_REVIEW' LIMIT 1), 'data.steward@retailer');"
snow sql -f sql/05_gold.sql
snow sql -q "USE DATABASE $DB; CALL CONTROL.SP_RAISE_PROPOSALS('BASELINE'); CALL CONTROL.SP_RUN_DQ('BASELINE');"

if [[ "${RUN_DEMO:-1}" == "1" ]]; then
  python3 tests/run_scenarios.py
  snow sql -f sql/06_human_decisions.sql
  snow sql -f sql/07_ai_usage_log.sql
  python3 tests/test_pipeline.py
fi
echo "Deployed. Enable scheduling with: ALTER TASK $DB.CONTROL.T_ANOMALY RESUME; ... ALTER TASK $DB.CONTROL.T_LOAD RESUME;"
