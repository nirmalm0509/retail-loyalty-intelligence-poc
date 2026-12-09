-- 04_documents.sql : AI document understanding (Cortex) with provenance, confidence, layout-drift detection and human review
USE DATABASE RETAIL_INTEL_POC; USE WAREHOUSE COMPUTE_WH;

CREATE OR REPLACE TABLE CLEAN.DOC_TEXT (DOC_ID STRING, RELATIVE_PATH STRING, FOLDER_HINT STRING, CONTENT STRING, PAGE_COUNT NUMBER,
  AI_DOC_TYPE STRING, REVIEWED_DOC_TYPE STRING, LAYOUT_LABELS ARRAY, LAYOUT_FINGERPRINT STRING, EFFECTIVE_DOC_TYPE STRING, PARSED_AT TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP());
-- Layouts a human has approved as known templates
CREATE OR REPLACE TABLE CONTROL.DOC_LAYOUT_REGISTRY (DOC_TYPE STRING, LAYOUT_FINGERPRINT STRING, LABELS ARRAY, STATUS STRING, APPROVED_BY STRING, FIRST_SEEN_DOC STRING, CREATED_AT TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP());

CREATE OR REPLACE TABLE CLEAN.DOC_INVOICE_HEADER (DOC_ID STRING, SOURCE_PATH STRING, LAYOUT_FINGERPRINT STRING, INVOICE_NUMBER STRING, SUPPLIER_ID STRING, INVOICE_DATE DATE,
  STORE_ID STRING, TOTAL_AMOUNT NUMBER(12,2), PAYMENT_TERMS STRING, LINES_SUM NUMBER(12,2), CHECKS VARIANT, CONFIDENCE FLOAT, RAW_EXTRACT VARIANT, EXTRACTED_AT TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP());
CREATE OR REPLACE TABLE CLEAN.DOC_INVOICE_LINE (DOC_ID STRING, LINE_NO NUMBER, SKU_RAW STRING, SKU_ID STRING, QTY NUMBER, UNIT_PRICE NUMBER(10,2), AMOUNT NUMBER(12,2), LINE_CHECK BOOLEAN);
CREATE OR REPLACE TABLE CLEAN.DOC_AUDIT_FINDING (DOC_ID STRING, SOURCE_PATH STRING, STORE_ID STRING, AUDIT_DATE DATE, OVERALL_SCORE NUMBER, FINDING_NO NUMBER, AREA STRING, SEVERITY STRING, DESCRIPTION STRING, CONFIDENCE FLOAT);
CREATE OR REPLACE TABLE CLEAN.DOC_FEEDBACK (DOC_ID STRING, SOURCE_PATH STRING, LOYALTY_ID STRING, CHANNEL STRING, FEEDBACK_DATE DATE, FEEDBACK_TEXT STRING,
  SENTIMENT STRING, SENTIMENT_DETAIL VARIANT, COMPLAINT_CATEGORY STRING, COMPLAINT_SUMMARY STRING, STORE_MENTIONED STRING, PRIORITY STRING, CONFIDENCE FLOAT, EXTRACTED_AT TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP());

CREATE OR REPLACE PROCEDURE CONTROL.SP_PROCESS_DOCUMENTS(RUN_ID STRING, CONF_THRESHOLD FLOAT)
RETURNS VARIANT LANGUAGE SQL AS
$$
DECLARE r VARIANT;
BEGIN
  CALL CONTROL.SP_REGISTER_DOCS();
  -- 1. Parse new documents (provenance = stage path), classify with AI (folder is only a hint), fingerprint layout labels
  INSERT INTO CLEAN.DOC_TEXT (DOC_ID, RELATIVE_PATH, FOLDER_HINT, CONTENT, PAGE_COUNT, AI_DOC_TYPE, LAYOUT_LABELS, LAYOUT_FINGERPRINT)
  WITH p AS (
    SELECT d.DOC_ID, d.RELATIVE_PATH, d.FOLDER_HINT, AI_PARSE_DOCUMENT(TO_FILE('@RAW.LANDING', d.RELATIVE_PATH), {'mode':'LAYOUT'}) PD
    FROM RAW.DOCUMENTS d WHERE NOT EXISTS (SELECT 1 FROM CLEAN.DOC_TEXT t WHERE t.RELATIVE_PATH = d.RELATIVE_PATH))
  SELECT DOC_ID, RELATIVE_PATH, FOLDER_HINT, PD:content::STRING, PD:metadata:pageCount::NUMBER,
         AI_CLASSIFY(PD:content::STRING, ['supplier_invoice','store_audit_report','customer_feedback']):labels[0]::STRING,
         ARRAY_SORT(ARRAY_DISTINCT(REGEXP_SUBSTR_ALL(PD:content::STRING, '([A-Za-z][A-Za-z .\\-]{2,30}):', 1, 1, 'e', 1))) LBL,
         MD5(ARRAY_TO_STRING(LBL, '|'))
  FROM p;

  -- 1b. Classification conflict (AI type disagrees with landing-folder hint) -> hold and send to human review
  UPDATE CLEAN.DOC_TEXT SET EFFECTIVE_DOC_TYPE = COALESCE(REVIEWED_DOC_TYPE,
      IFF(AI_DOC_TYPE = DECODE(FOLDER_HINT,'invoices','supplier_invoice','audits','store_audit_report','feedback','customer_feedback', AI_DOC_TYPE), AI_DOC_TYPE, 'HELD'));
  INSERT INTO CONTROL.REVIEW_QUEUE (DOC_ID, DOC_TYPE, FIELD_NAME, EXTRACTED_VALUE, CONFIDENCE, REASON)
  SELECT DOC_ID, AI_DOC_TYPE, 'doc_type', AI_DOC_TYPE || ' (folder: ' || FOLDER_HINT || ')', 0.5, 'CLASSIFICATION_CONFLICT'
  FROM CLEAN.DOC_TEXT t WHERE EFFECTIVE_DOC_TYPE = 'HELD' AND NOT EXISTS (SELECT 1 FROM CONTROL.REVIEW_QUEUE q WHERE q.DOC_ID = t.DOC_ID AND q.FIELD_NAME = 'doc_type');

  -- 2. Layout drift: unseen invoice templates -> review + approval (baseline templates are seeded once via SP_APPROVE_LAYOUT)
  INSERT INTO CONTROL.DOC_LAYOUT_REGISTRY (DOC_TYPE, LAYOUT_FINGERPRINT, LABELS, STATUS, FIRST_SEEN_DOC)
  SELECT AI_DOC_TYPE, LAYOUT_FINGERPRINT, ANY_VALUE(LAYOUT_LABELS), 'PENDING_REVIEW', MIN(DOC_ID) FROM CLEAN.DOC_TEXT t
  WHERE EFFECTIVE_DOC_TYPE = 'supplier_invoice' AND NOT EXISTS (SELECT 1 FROM CONTROL.DOC_LAYOUT_REGISTRY l WHERE l.LAYOUT_FINGERPRINT = t.LAYOUT_FINGERPRINT)
  GROUP BY 1,2;
  INSERT INTO CONTROL.APPROVAL_REQUESTS (REQUEST_TYPE, ENTITY_KEY, PROPOSED_CHANGE, RATIONALE, RAISED_BY)
  SELECT 'NEW_DOCUMENT_LAYOUT', LAYOUT_FINGERPRINT, OBJECT_CONSTRUCT('labels', LABELS, 'first_doc', FIRST_SEEN_DOC),
         'Unseen invoice template detected; extraction ran with layout-agnostic prompts but needs steward sign-off before auto-posting', 'SP_PROCESS_DOCUMENTS'
  FROM CONTROL.DOC_LAYOUT_REGISTRY l WHERE STATUS = 'PENDING_REVIEW'
    AND NOT EXISTS (SELECT 1 FROM CONTROL.APPROVAL_REQUESTS a WHERE a.ENTITY_KEY = l.LAYOUT_FINGERPRINT);

  -- 3. Invoices: header + line table via AI_EXTRACT (separate calls proved more accurate than one mixed schema)
  CREATE OR REPLACE TEMPORARY TABLE CLEAN._INV AS
  SELECT t.DOC_ID, t.RELATIVE_PATH, t.LAYOUT_FINGERPRINT,
    AI_EXTRACT(file => TO_FILE('@RAW.LANDING', t.RELATIVE_PATH), responseFormat => {
      'invoice_number':'What is the invoice number or document reference?', 'supplier_id':'What is the supplier or vendor code (format SUPnnn)?',
      'invoice_date':'What is the invoice or billing date? Answer in YYYY-MM-DD.', 'ship_to_store':'Which store or delivery location is it shipped to?',
      'total_amount':'What is the total or grand total amount, number only?', 'payment_terms':'What are the payment terms?'}):response H,
    AI_EXTRACT(file => TO_FILE('@RAW.LANDING', t.RELATIVE_PATH), responseFormat => {'schema': {'type':'object','properties':{
      'lines':{'description':'invoice line items table','type':'object','column_ordering':['sku','qty','unit_price','amount'],
               'properties':{'sku':{'description':'SKU or article number','type':'array'},'qty':{'description':'quantity or units','type':'array'},
                             'unit_price':{'description':'unit price or rate','type':'array'},'amount':{'description':'line amount','type':'array'}}}}}}):response:lines L
  FROM CLEAN.DOC_TEXT t WHERE t.EFFECTIVE_DOC_TYPE = 'supplier_invoice' AND NOT EXISTS (SELECT 1 FROM CLEAN.DOC_INVOICE_HEADER h WHERE h.DOC_ID = t.DOC_ID);

  DELETE FROM CLEAN.DOC_INVOICE_LINE WHERE DOC_ID IN (SELECT DOC_ID FROM CLEAN._INV);   -- idempotent re-extraction
  INSERT INTO CLEAN.DOC_INVOICE_LINE
  SELECT DOC_ID, f.INDEX + 1, f.VALUE::STRING, CONTROL.STD_SKU(f.VALUE::STRING),
         TRY_TO_NUMBER(L:qty[f.INDEX]::STRING), TRY_TO_DECIMAL(REPLACE(L:unit_price[f.INDEX]::STRING, ',', ''),10,2), TRY_TO_DECIMAL(REPLACE(L:amount[f.INDEX]::STRING, ',', ''),12,2),
         ABS(TRY_TO_NUMBER(L:qty[f.INDEX]::STRING) * TRY_TO_DECIMAL(REPLACE(L:unit_price[f.INDEX]::STRING, ',', ''),10,2) - TRY_TO_DECIMAL(REPLACE(L:amount[f.INDEX]::STRING, ',', ''),12,2)) < 0.05
  FROM CLEAN._INV, LATERAL FLATTEN(L:sku) f;

  -- Confidence = share of deterministic validation checks passed (AI_EXTRACT has no native score)
  INSERT INTO CLEAN.DOC_INVOICE_HEADER (DOC_ID, SOURCE_PATH, LAYOUT_FINGERPRINT, INVOICE_NUMBER, SUPPLIER_ID, INVOICE_DATE, STORE_ID, TOTAL_AMOUNT, PAYMENT_TERMS, LINES_SUM, CHECKS, CONFIDENCE, RAW_EXTRACT)
  WITH b AS (
    SELECT i.*, H:invoice_number::STRING inv_no, UPPER(H:supplier_id::STRING) sup,
      COALESCE(TRY_TO_DATE(H:invoice_date::STRING,'YYYY-MM-DD'), TRY_TO_DATE(H:invoice_date::STRING,'DD/MM/YYYY')) inv_dt,
      CONTROL.STD_STORE(REGEXP_SUBSTR(H:ship_to_store::STRING, '(s|store-|str_)?[0-9]+', 1, 1, 'i')) st,
      TRY_TO_DECIMAL(REGEXP_REPLACE(H:total_amount::STRING, '[^0-9.]', ''),12,2) tot,
      (SELECT SUM(AMOUNT) FROM CLEAN.DOC_INVOICE_LINE l WHERE l.DOC_ID = i.DOC_ID) lsum,
      (SELECT BOOLAND_AGG(LINE_CHECK AND SKU_ID IN (SELECT SKU_ID FROM CLEAN.SKU)) FROM CLEAN.DOC_INVOICE_LINE l WHERE l.DOC_ID = i.DOC_ID) lines_ok
    FROM CLEAN._INV i),
  c AS (SELECT b.*, OBJECT_CONSTRUCT(
      'invoice_number_present', inv_no IS NOT NULL,
      'supplier_in_master', sup IN (SELECT SUPPLIER_ID FROM CLEAN.SUPPLIER),
      'date_valid', inv_dt IS NOT NULL,
      'store_in_master', st IN (SELECT STORE_ID FROM CLEAN.STORE),
      'total_matches_lines', ABS(COALESCE(tot,-1) - COALESCE(lsum,0)) < 0.05,
      'lines_valid', COALESCE(lines_ok, FALSE),
      'known_layout', LAYOUT_FINGERPRINT IN (SELECT LAYOUT_FINGERPRINT FROM CONTROL.DOC_LAYOUT_REGISTRY WHERE STATUS = 'APPROVED')) ck FROM b)
  SELECT DOC_ID, RELATIVE_PATH, LAYOUT_FINGERPRINT, inv_no, sup, inv_dt, st, tot, PAYMENT_TERMS_V, lsum, ck,
         (ck:invoice_number_present::INT + ck:supplier_in_master::INT + ck:date_valid::INT + ck:store_in_master::INT + ck:total_matches_lines::INT + ck:lines_valid::INT + ck:known_layout::INT) / 7.0,
         H
  FROM (SELECT c.*, H:payment_terms::STRING PAYMENT_TERMS_V FROM c);

  -- 4. Store audits
  INSERT INTO CLEAN.DOC_AUDIT_FINDING
  WITH a AS (
    SELECT t.DOC_ID, t.RELATIVE_PATH,
      AI_EXTRACT(text => t.CONTENT, responseFormat => {'store':'Which store id was audited?','audit_date':'Audit date in YYYY-MM-DD?','score':'Overall score out of 100, number only?'}):response H,
      AI_EXTRACT(text => t.CONTENT, responseFormat => {'schema': {'type':'object','properties':{'findings':{'description':'audit findings','type':'object','column_ordering':['area','severity','description'],
        'properties':{'area':{'type':'array'},'severity':{'description':'HIGH, MEDIUM or LOW','type':'array'},'description':{'type':'array'}}}}}}):response:findings F
    FROM CLEAN.DOC_TEXT t WHERE EFFECTIVE_DOC_TYPE = 'store_audit_report' AND NOT EXISTS (SELECT 1 FROM CLEAN.DOC_AUDIT_FINDING x WHERE x.DOC_ID = t.DOC_ID))
  SELECT DOC_ID, RELATIVE_PATH, CONTROL.STD_STORE(H:store::STRING), TRY_TO_DATE(H:audit_date::STRING), TRY_TO_NUMBER(H:score::STRING),
         f.INDEX + 1, F:area[f.INDEX]::STRING, UPPER(F:severity[f.INDEX]::STRING), F:description[f.INDEX]::STRING,
         (IFF(CONTROL.STD_STORE(H:store::STRING) IN (SELECT STORE_ID FROM CLEAN.STORE),1,0) + IFF(TRY_TO_DATE(H:audit_date::STRING) IS NOT NULL,1,0)
          + IFF(UPPER(F:severity[f.INDEX]::STRING) IN ('HIGH','MEDIUM','LOW'),1,0) + IFF(F:description[f.INDEX] IS NOT NULL,1,0)) / 4.0
  FROM a, LATERAL FLATTEN(F:area) f;

  -- 5. Customer feedback: sentiment, complaint category, structured attributes
  INSERT INTO CLEAN.DOC_FEEDBACK (DOC_ID, SOURCE_PATH, LOYALTY_ID, CHANNEL, FEEDBACK_DATE, FEEDBACK_TEXT, SENTIMENT, SENTIMENT_DETAIL, COMPLAINT_CATEGORY, COMPLAINT_SUMMARY, STORE_MENTIONED, PRIORITY, CONFIDENCE)
  WITH f AS (
    SELECT t.DOC_ID, t.RELATIVE_PATH, t.CONTENT,
      AI_EXTRACT(text => t.CONTENT, responseFormat => {'customer_id':'Customer loyalty id (LMnnnnnn)?','channel':'Feedback channel?','date':'Date in YYYY-MM-DD?',
                 'summary':'One-sentence summary of the complaint or praise','city':'Which city or store is mentioned, if any?'}):response E,
      AI_SENTIMENT(t.CONTENT) S,
      AI_CLASSIFY(t.CONTENT, ['wait time','billing','product damage','loyalty points','stock availability','staff behavior','praise / no complaint']) C
    FROM CLEAN.DOC_TEXT t WHERE EFFECTIVE_DOC_TYPE = 'customer_feedback' AND NOT EXISTS (SELECT 1 FROM CLEAN.DOC_FEEDBACK x WHERE x.DOC_ID = t.DOC_ID))
  SELECT DOC_ID, RELATIVE_PATH, E:customer_id::STRING, E:channel::STRING, TRY_TO_DATE(E:date::STRING), CONTENT,
         S:categories[0]:sentiment::STRING, S, C:labels[0]::STRING, E:summary::STRING,
         (SELECT MAX(STORE_ID) FROM CLEAN.STORE s WHERE CONTAINS(LOWER(f.CONTENT), LOWER(s.CITY))),
         CASE WHEN S:categories[0]:sentiment::STRING = 'negative' AND C:labels[0]::STRING IN ('billing','loyalty points','staff behavior') THEN 'P1'
              WHEN S:categories[0]:sentiment::STRING = 'negative' THEN 'P2' ELSE 'P3' END,
         (IFF(E:customer_id::STRING IN (SELECT DISTINCT LOYALTY_ID FROM CLEAN.LOYALTY_EVENT UNION SELECT DISTINCT LOYALTY_ID FROM CLEAN.POS_LINE), 1, 0)
          + IFF(TRY_TO_DATE(E:date::STRING) IS NOT NULL, 1, 0)
          + IFF((S:categories[0]:sentiment::STRING = 'negative') = (C:labels[0]::STRING <> 'praise / no complaint'), 1, 0)   -- sentiment & category agree
          + IFF(E:summary IS NOT NULL, 1, 0)) / 4.0
  FROM f;

  -- 6. Route low-confidence or failed checks to human review (one row per failed check)
  INSERT INTO CONTROL.REVIEW_QUEUE (DOC_ID, DOC_TYPE, FIELD_NAME, EXTRACTED_VALUE, CONFIDENCE, REASON)
  SELECT h.DOC_ID, 'supplier_invoice', k.KEY, TO_JSON(h.RAW_EXTRACT), h.CONFIDENCE, 'CHECK_FAILED:' || k.KEY
  FROM CLEAN.DOC_INVOICE_HEADER h, LATERAL FLATTEN(h.CHECKS) k
  WHERE k.VALUE = FALSE AND NOT EXISTS (SELECT 1 FROM CONTROL.REVIEW_QUEUE q WHERE q.DOC_ID = h.DOC_ID AND q.FIELD_NAME = k.KEY);
  INSERT INTO CONTROL.REVIEW_QUEUE (DOC_ID, DOC_TYPE, FIELD_NAME, EXTRACTED_VALUE, CONFIDENCE, REASON)
  SELECT DOC_ID, 'store_audit_report', 'finding_' || FINDING_NO, AREA || ' | ' || SEVERITY, CONFIDENCE, 'LOW_CONFIDENCE'
  FROM CLEAN.DOC_AUDIT_FINDING a WHERE CONFIDENCE < :CONF_THRESHOLD AND NOT EXISTS (SELECT 1 FROM CONTROL.REVIEW_QUEUE q WHERE q.DOC_ID = a.DOC_ID AND q.FIELD_NAME = 'finding_' || a.FINDING_NO);
  INSERT INTO CONTROL.REVIEW_QUEUE (DOC_ID, DOC_TYPE, FIELD_NAME, EXTRACTED_VALUE, CONFIDENCE, REASON)
  SELECT DOC_ID, 'customer_feedback', 'classification', SENTIMENT || ' | ' || COMPLAINT_CATEGORY, CONFIDENCE, 'LOW_CONFIDENCE'
  FROM CLEAN.DOC_FEEDBACK f WHERE CONFIDENCE < :CONF_THRESHOLD AND NOT EXISTS (SELECT 1 FROM CONTROL.REVIEW_QUEUE q WHERE q.DOC_ID = f.DOC_ID AND q.FIELD_NAME = 'classification');

  -- 7. Complaint dispositions always need human approval (AI only proposes)
  INSERT INTO CONTROL.APPROVAL_REQUESTS (REQUEST_TYPE, ENTITY_KEY, PROPOSED_CHANGE, RATIONALE, RAISED_BY)
  SELECT 'COMPLAINT_DISPOSITION', DOC_ID,
         OBJECT_CONSTRUCT('loyalty_id', LOYALTY_ID, 'category', COMPLAINT_CATEGORY, 'priority', PRIORITY,
                          'proposed_action', CASE COMPLAINT_CATEGORY WHEN 'loyalty points' THEN 'Credit missing points after verification'
                                                                     WHEN 'billing' THEN 'Refund duplicate charge'
                                                                     WHEN 'product damage' THEN 'Replace item / refund'
                                                                     ELSE 'Apology + store manager follow-up' END),
         COMPLAINT_SUMMARY, 'SP_PROCESS_DOCUMENTS'
  FROM CLEAN.DOC_FEEDBACK f WHERE SENTIMENT = 'negative'
    AND NOT EXISTS (SELECT 1 FROM CONTROL.APPROVAL_REQUESTS a WHERE a.REQUEST_TYPE='COMPLAINT_DISPOSITION' AND a.ENTITY_KEY = f.DOC_ID);

  r := OBJECT_CONSTRUCT('docs_parsed', (SELECT COUNT(*) FROM CLEAN.DOC_TEXT), 'invoices', (SELECT COUNT(*) FROM CLEAN.DOC_INVOICE_HEADER),
        'audit_findings', (SELECT COUNT(*) FROM CLEAN.DOC_AUDIT_FINDING), 'feedback', (SELECT COUNT(*) FROM CLEAN.DOC_FEEDBACK),
        'review_pending', (SELECT COUNT(*) FROM CONTROL.REVIEW_QUEUE WHERE STATUS='PENDING'));
  INSERT INTO CONTROL.PIPELINE_RUN_LOG (RUN_ID, STEP, STATUS, MESSAGE, ATTEMPT) SELECT :RUN_ID, 'PROCESS_DOCUMENTS', 'SUCCESS', TO_JSON(:r), 1;
  RETURN r;
END;
$$;

-- Human-in-the-loop actions
CREATE OR REPLACE PROCEDURE CONTROL.SP_APPROVE_LAYOUT(FINGERPRINT STRING, APPROVER STRING) RETURNS STRING LANGUAGE SQL AS
$$
BEGIN
  UPDATE CONTROL.DOC_LAYOUT_REGISTRY SET STATUS='APPROVED', APPROVED_BY=:APPROVER WHERE LAYOUT_FINGERPRINT=:FINGERPRINT;
  UPDATE CONTROL.APPROVAL_REQUESTS SET STATUS='APPROVED', DECIDED_BY=:APPROVER, DECIDED_AT=CURRENT_TIMESTAMP(), DECISION_NOTE='Layout accepted as template'
    WHERE ENTITY_KEY=:FINGERPRINT AND STATUS='PENDING';
  -- re-score affected invoices now the layout is trusted
  UPDATE CLEAN.DOC_INVOICE_HEADER SET CHECKS = OBJECT_INSERT(CHECKS,'known_layout',TRUE,TRUE),
    CONFIDENCE = LEAST(1, CONFIDENCE + IFF(CHECKS:known_layout::BOOLEAN, 0, 1/7.0)) WHERE LAYOUT_FINGERPRINT=:FINGERPRINT;
  UPDATE CONTROL.REVIEW_QUEUE SET STATUS='AUTO_CLOSED', REVIEWER=:APPROVER, REVIEWED_AT=CURRENT_TIMESTAMP()
    WHERE FIELD_NAME='known_layout' AND DOC_ID IN (SELECT DOC_ID FROM CLEAN.DOC_INVOICE_HEADER WHERE LAYOUT_FINGERPRINT=:FINGERPRINT);
  RETURN 'approved';
END;
$$;

CREATE OR REPLACE PROCEDURE CONTROL.SP_REVIEW_DECISION(DOC_ID STRING, FIELD_NAME STRING, DECISION STRING, CORRECTED STRING, REVIEWER STRING) RETURNS STRING LANGUAGE SQL AS
$$
BEGIN
  UPDATE CONTROL.REVIEW_QUEUE SET STATUS=:DECISION, CORRECTED_VALUE=:CORRECTED, REVIEWER=:REVIEWER, REVIEWED_AT=CURRENT_TIMESTAMP()
   WHERE DOC_ID=:DOC_ID AND FIELD_NAME=:FIELD_NAME;
  IF (FIELD_NAME = 'doc_type') THEN
    UPDATE CLEAN.DOC_TEXT SET REVIEWED_DOC_TYPE = COALESCE(:CORRECTED, AI_DOC_TYPE), EFFECTIVE_DOC_TYPE = COALESCE(:CORRECTED, AI_DOC_TYPE) WHERE DOC_ID = :DOC_ID;
  END IF;
  RETURN 'recorded';
END;
$$;

CREATE OR REPLACE PROCEDURE CONTROL.SP_DECIDE(REQUEST_ID STRING, DECISION STRING, APPROVER STRING, NOTE STRING) RETURNS STRING LANGUAGE SQL AS
$$
BEGIN
  UPDATE CONTROL.APPROVAL_REQUESTS SET STATUS=:DECISION, DECIDED_BY=:APPROVER, DECISION_NOTE=:NOTE, DECIDED_AT=CURRENT_TIMESTAMP()
   WHERE REQUEST_ID=:REQUEST_ID AND STATUS='PENDING';
  RETURN 'decided';
END;
$$;
