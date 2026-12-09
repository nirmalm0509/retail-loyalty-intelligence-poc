-- 07_ai_usage_log.sql : AI usage & validation log (design-time agent assistance + run-time Cortex functions)
USE DATABASE RETAIL_INTEL_POC;
DELETE FROM CONTROL.AI_USAGE_LOG;
INSERT INTO CONTROL.AI_USAGE_LOG (PHASE, TOOL, PURPOSE, OUTPUT_REF, VALIDATION, HUMAN_DECISION) VALUES
 ('Interpret','Cortex Code (agentic IDE)','Turned the brief into a layered design, assumptions and a 8-task plan','Plan card (session)','User reviewed plan','User approved: "proceed"'),
 ('Design','Cortex Code','Source profiling of 6 feeds; identified store-code variants (S001/store-1/STR_001/s001) and SKU variants','sql/03_silver.sql STD_STORE / STD_SKU','Crosswalk covers 10/10 stores; DQ POS_STORE_RESOLVED','Accepted'),
 ('Build','Cortex Code','Generated synthetic data generator with injected failure scenarios','generators/generate_data.py','Deterministic seed; scenario runner asserts exact counts','Accepted'),
 ('Build','Cortex Code','Generated Bronze/Silver/Gold SQL, contracts, dedup, quarantine, DQ rules','sql/01..05','20 automated tests + 6 scenario checks','Accepted'),
 ('Diagnose','Cortex Code','Failure diagnosis: Snowflake regex does not support (?i) / (?:) - rewrote patterns','sql/03_silver.sql, sql/04_documents.sql','Re-run succeeded','Auto-fixed'),
 ('Diagnose','Cortex Code','Failure diagnosis: SQL UDF with correlated subquery unsupported - rewrote contract check as set-based JOIN','sql/03_silver.sql','Contract violations reproduced exactly (13/13)','Auto-fixed'),
 ('Diagnose','Cortex Code','Failure diagnosis: invoice totals mismatched because a retried run double-inserted lines - made line load delete+insert','sql/04_documents.sql','total_matches_lines 13/13 after fix','Auto-fixed; lesson logged'),
 ('Diagnose','Cortex Code','Failure diagnosis: dynamic tables lost change tracking after CREATE OR REPLACE in Silver - set REFRESH_MODE=FULL','sql/05_gold.sql','DT refresh succeeded','Auto-fixed'),
 ('Run','AI_PARSE_DOCUMENT (LAYOUT)','Text + layout extraction for 33 PDFs/text docs','CLEAN.DOC_TEXT','33/33 parsed','n/a'),
 ('Run','AI_CLASSIFY','Document-type classification','CLEAN.DOC_TEXT.AI_DOC_TYPE','Cross-checked with landing folder; 1 misclassification (FB-0013 as audit) seen in first run','Conflict rule added: mismatches held for review'),
 ('Run','AI_EXTRACT','Invoice header + line table, audit findings, feedback attributes','CLEAN.DOC_INVOICE_*, DOC_AUDIT_FINDING, DOC_FEEDBACK','7 deterministic checks -> confidence; single mixed schema shifted header fields, so split into 2 calls','Header/line split adopted'),
 ('Run','AI_EXTRACT (new layout)','Layout-B invoices extracted without template change','INV-B-9001..9003','Totals tie 3/3; 1 invoice read description instead of article no.','Reviewer corrected INV-B-9002 SKUs'),
 ('Run','AI_SENTIMENT + AI_CLASSIFY','Feedback sentiment and complaint category','CLEAN.DOC_FEEDBACK','Agreement check sentiment vs category; 7 neutral-complaints routed to review','CX lead corrected 4, confirmed 2, 1 pending'),
 ('Run','AI_COMPLETE (llama3.1-70b)','Sales-anomaly correlation with promotions, drift, late feeds, quarantine','CONTROL.ANOMALY_INSIGHTS','v1 wrongly blamed an unrelated late feed (different date) - hallucinated correlation','Context scoped to same store/date + volume added; v2 correctly identifies partial day'),
 ('Run','Rule-based proposal + human approval','Loyalty reward adjustment sized from spend','CONTROL.APPROVAL_REQUESTS','AI/rule proposed 2,594 pts','Loyalty manager approved 420 pts');
