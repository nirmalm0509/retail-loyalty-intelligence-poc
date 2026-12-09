"""Build the PowerPoint deck (docs/POC_Presentation.pptx) mirroring docs/report.html."""
import os, shutil
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN

OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "POC_Presentation.pptx")
NAVY, BLUE, GREY, WHITE = RGBColor(0x14, 0x1A, 0x2E), RGBColor(0x2E, 0x5B, 0xFF), RGBColor(0x5B, 0x64, 0x78), RGBColor(0xFF, 0xFF, 0xFF)
GREEN, AMBER, RED = RGBColor(0x12, 0x7A, 0x4A), RGBColor(0xB2, 0x6A, 0x00), RGBColor(0xB3, 0x26, 0x1E)
FILLS = {"s": RGBColor(0xE3, 0xF0, 0xFF), "j": RGBColor(0xFF, 0xF3, 0xD6), "d": RGBColor(0xFF, 0xE3, 0xE3), "l": RGBColor(0xEE, 0xF1, 0xF8), "c": RGBColor(0xE6, 0xF4, 0xEA)}

prs = Presentation(); prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
n = [0]


def slide(title, sub=None):
    s = prs.slides.add_slide(BLANK); n[0] += 1
    bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.95)); bar.fill.solid(); bar.fill.fore_color.rgb = NAVY; bar.line.fill.background()
    tb = s.shapes.add_textbox(Inches(0.4), Inches(0.12), Inches(12), Inches(0.7)).text_frame
    tb.text = title; p = tb.paragraphs[0]; p.font.size = Pt(26); p.font.bold = True; p.font.color.rgb = WHITE
    if sub:
        t = s.shapes.add_textbox(Inches(0.4), Inches(1.0), Inches(12.5), Inches(0.4)).text_frame; t.text = sub
        t.paragraphs[0].font.size = Pt(13); t.paragraphs[0].font.color.rgb = GREY; t.paragraphs[0].font.italic = True
    f = s.shapes.add_textbox(Inches(12.4), Inches(7.05), Inches(0.8), Inches(0.3)).text_frame; f.text = str(n[0])
    f.paragraphs[0].font.size = Pt(10); f.paragraphs[0].font.color.rgb = GREY; f.paragraphs[0].alignment = PP_ALIGN.RIGHT
    return s


def bullets(s, items, x=0.5, y=1.5, w=12.3, h=5.5, size=16):
    tf = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame; tf.word_wrap = True
    for i, it in enumerate(items):
        lvl = 1 if it.startswith("  ") else 0
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = ("– " if lvl else "• ") + it.strip(); p.level = lvl; p.font.size = Pt(size - 2 * lvl); p.space_after = Pt(6)
    return tf


def table(s, rows, x=0.5, y=1.5, w=12.3, colw=None, size=11, status_col=None):
    nr, nc = len(rows), len(rows[0])
    t = s.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w), Inches(0.35 * nr)).table
    for c in range(nc):
        if colw: t.columns[c].width = Inches(colw[c])
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            cell = t.cell(r, c); cell.text = str(v)
            for p in cell.text_frame.paragraphs:
                p.font.size = Pt(size); p.font.bold = r == 0
                if r == 0: p.font.color.rgb = WHITE
                if status_col is not None and c == status_col and r > 0:
                    p.font.bold = True; p.font.color.rgb = GREEN if "PASS" in v or "Approved" in v else (RED if "FAIL" in v or "Rejected" in v else AMBER)
            if r == 0: cell.fill.solid(); cell.fill.fore_color.rgb = NAVY
    return t


def box(s, text, x, y, w, h, kind="l", size=11, bold=False):
    b = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    b.fill.solid(); b.fill.fore_color.rgb = FILLS[kind]; b.line.color.rgb = RGBColor(0x9A, 0xA3, 0xB8)
    tf = b.text_frame; tf.word_wrap = True; tf.text = text
    for p in tf.paragraphs: p.font.size = Pt(size); p.font.color.rgb = NAVY; p.font.bold = bold; p.alignment = PP_ALIGN.CENTER
    return b


def arrow(s, a, b, label=None):
    x1, y1 = a.left + a.width, a.top + a.height // 2; x2, y2 = b.left, b.top + b.height // 2
    if b.top > a.top + a.height:  # vertical
        x1, y1 = a.left + a.width // 2, a.top + a.height; x2, y2 = b.left + b.width // 2, b.top
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x1, y1, x2, y2); c.line.color.rgb = GREY; c.line.width = Pt(1.5)
    c.line._get_or_add_ln().append(_arrowhead())
    if label:
        t = s.shapes.add_textbox(min(x1, x2), min(y1, y2) - Inches(0.3), abs(x2 - x1) or Inches(1.6), Inches(0.3)).text_frame; t.text = label
        t.paragraphs[0].font.size = Pt(9); t.paragraphs[0].font.color.rgb = GREY; t.paragraphs[0].alignment = PP_ALIGN.CENTER


def _arrowhead():
    from pptx.oxml.ns import qn
    from lxml import etree
    e = etree.SubElement(etree.Element("dummy"), qn("a:tailEnd")); e.set("type", "triangle"); return e


def kpis(s, items, y=1.5):
    w = 12.3 / 4
    for i, (v, lbl) in enumerate(items):
        x, yy = 0.5 + (i % 4) * w, y + (i // 4) * 1.45
        b = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(yy), Inches(w - 0.2), Inches(1.25))
        b.fill.solid(); b.fill.fore_color.rgb = WHITE; b.line.color.rgb = RGBColor(0xE3, 0xE6, 0xEF)
        tf = b.text_frame; tf.text = v; tf.paragraphs[0].font.size = Pt(28); tf.paragraphs[0].font.bold = True; tf.paragraphs[0].font.color.rgb = BLUE
        p = tf.add_paragraph(); p.text = lbl; p.font.size = Pt(11); p.font.color.rgb = GREY


# 1 Title
s = prs.slides.add_slide(BLANK); n[0] += 1
bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height); bg.fill.solid(); bg.fill.fore_color.rgb = NAVY; bg.line.fill.background()
tf = s.shapes.add_textbox(Inches(0.8), Inches(2.3), Inches(11.8), Inches(3)).text_frame; tf.word_wrap = True
tf.text = "Store Operations & Customer Loyalty Intelligence"; tf.paragraphs[0].font.size = Pt(40); tf.paragraphs[0].font.bold = True; tf.paragraphs[0].font.color.rgb = WHITE
for t, sz in [("AI-driven retail data product on Snowflake — Proof of Concept", 22), ("Bronze → Silver → Gold · Cortex AI document understanding · Reconciliation · Human approval", 16), ("Database: RETAIL_INTEL_POC  |  Domain: Retail  |  Scope: Data Engineering", 14)]:
    p = tf.add_paragraph(); p.text = t; p.font.size = Pt(sz); p.font.color.rgb = RGBColor(0xC5, 0xCB, 0xE0); p.space_before = Pt(12)

# 2 Agenda
s = slide("Agenda")
bullets(s, ["Problem interpretation & assumptions", "Source patterns", "Architecture & rationale", "Data flow, data model, document processing",
            "Controls: duplicates, late feeds, contracts, DQ, reconciliation, self-healing", "Gold layer metrics", "Document extraction evidence",
            "DQ & reconciliation results", "Demonstration: 6 scenarios", "Human decisions & approval points", "AI usage & validation log",
            "EY.ai PDLC mapping", "Measured improvement & lessons learned", "Code base & deployment"], size=18)

# 3 Problem
s = slide("1. Problem interpretation")
box(s, "Business problem", 0.5, 1.3, 6, 0.5, "l", 15, True)
bullets(s, ["Multi-store retailer: POS & inventory CSV, e-commerce & loyalty JSON, invoices / audits / feedback as PDF or text",
            "Merchandising & loyalty teams reconcile sales and review documents manually",
            "Duplicates, inconsistent store/SKU IDs, delayed feeds, malformed payloads and changing invoice formats delay reporting and hide customer sentiment"], 0.5, 1.9, 6, 5, 15)
box(s, "Intent — what 'done' means", 6.9, 1.3, 6, 0.5, "c", 15, True)
bullets(s, ["Trusted Gold layer: every metric traces to a source file or document; every raw row accounted for",
            "AI extraction with confidence, provenance and reviewer decision",
            "Humans approve pricing, loyalty-reward and complaint decisions",
            "Pipeline only self-heals where safe",
            "Every failure pattern demonstrated with before/after evidence"], 6.9, 1.9, 6, 5, 15)

# 4 Assumptions
s = slide("2. Assumptions")
table(s, [["#", "Assumption", "Implication"],
          ["A1", "No production data supplied: synthetic, seeded data — 10 stores, 200 SKUs, 20 suppliers, 3,000 members, 28 days", "Failure patterns are injected deliberately to show the controls"],
          ["A2", "Store/SKU codes arrive in variant forms (S001, store-1, STR_001; SKU00012, 12, sku-12)", "Rule-based standardization + learned crosswalk validated against masters"],
          ["A3", "E-commerce late SLA = 4 h; late files restate their business date", "Watermark table; Gold restated"],
          ["A4", "Latest file wins for a repeated transaction/line key", "Exact vs conflicting duplicates logged"],
          ["A5", "AI_EXTRACT has no native confidence score", "Confidence = share of deterministic checks passed; review threshold 0.85"],
          ["A6", "Runs entirely on Snowflake Cortex, ACCOUNTADMIN / COMPUTE_WH", "No external services; tasks created suspended"]],
      colw=[0.6, 6.4, 5.3], size=12)

# 5 Sources
s = slide("3. Source patterns")
table(s, [["Category", "Feed", "Format / volume", "Treatment"],
          ["Structured", "POS transactions", "Daily CSV · 43,312 lines", "Standardize IDs, dedup, quarantine, reconcile"],
          ["Structured", "Inventory snapshots", "Daily CSV · 56,000 rows", "Roll-forward reconciliation"],
          ["Structured", "Store / SKU / supplier / promotion masters", "CSV", "Conformed dimensions, config-driven onboarding"],
          ["Semi-structured", "E-commerce orders", "JSON, nested items/payment · 3,440", "Contract check, FLATTEN, late-feed watermark"],
          ["Semi-structured", "Loyalty events", "JSON, nested member/reward · 4,224", "Contract check, drift detection, quarantine"],
          ["Unstructured", "Supplier invoices", "PDF, 2 layouts · 13", "AI_PARSE_DOCUMENT → AI_EXTRACT header + lines"],
          ["Unstructured", "Store audit reports", "PDF · 5 (15 findings)", "Extract findings with area and severity"],
          ["Unstructured", "Customer feedback", "Free text · 15", "AI_SENTIMENT, AI_CLASSIFY, AI_EXTRACT"]],
      colw=[1.8, 3.3, 3.3, 3.9], size=12)

# 6 Architecture diagram
s = slide("4. Architecture", "All processing native in Snowflake — data, AI, orchestration and governance in one platform")
srcs = [("POS CSV", "s"), ("Inventory CSV", "s"), ("Masters CSV", "s"), ("E-com JSON", "j"), ("Loyalty JSON", "j"), ("Invoices PDF", "d"), ("Audits PDF", "d"), ("Feedback text", "d")]
sb = [box(s, t, 0.4, 1.5 + i * 0.66, 1.7, 0.52, k, 10) for i, (t, k) in enumerate(srcs)]
stg = box(s, "Stage RAW.LANDING\n+ directory table", 2.6, 3.6, 1.8, 0.95, "l", 10, True)
for b in sb: arrow(s, b, stg)
bronze = box(s, "RAW / Bronze\nlineage columns", 5.0, 2.3, 1.9, 0.9, "s", 11, True)
docs = box(s, "RAW.DOCUMENTS", 5.0, 5.0, 1.9, 0.7, "d", 11, True)
arrow(s, stg, bronze); arrow(s, stg, docs)
silver = box(s, "CLEAN / Silver\nstd IDs · dedup · contracts", 7.5, 2.3, 2.1, 0.9, "c", 11, True)
dx = box(s, "CLEAN.DOC_*\nconfidence · provenance", 7.5, 5.0, 2.1, 0.9, "c", 11, True)
arrow(s, bronze, silver, "SP_BUILD_SILVER"); arrow(s, docs, dx, "Cortex AI")
gold = box(s, "MART / Gold\ndynamic tables + views", 10.3, 3.6, 2.6, 0.95, "s", 12, True)
arrow(s, silver, gold); arrow(s, dx, gold)
box(s, "QUARANTINE · DEDUP_LOG · DRIFT_LOG · WATERMARK", 7.3, 1.3, 2.6, 0.7, "j", 9)
box(s, "REVIEW_QUEUE", 7.5, 6.3, 2.1, 0.5, "j", 10)
box(s, "APPROVAL_REQUESTS → approved only", 10.3, 2.2, 2.6, 0.7, "j", 10)
box(s, "DQ_RESULTS · RECON · ANOMALY_INSIGHTS", 10.3, 5.2, 2.6, 0.8, "j", 10)

# 7 Rationale
s = slide("4. Architecture rationale")
table(s, [["Decision", "Rationale"],
          ["Native Snowflake (Cortex AI, tasks, dynamic tables)", "Documents never leave the account; single lineage & access control; no extra infrastructure"],
          ["Config-driven loader (SOURCE_CONFIG)", "New feed / store / supplier = a row, not new code"],
          ["JSON landed as raw text", "Unparsable payloads are kept and quarantined, not silently dropped by COPY"],
          ["Idempotent stored procedures", "COPY load history + delete/insert or MERGE → retries are safe"],
          ["Quarantine instead of delete", "Every raw row is accounted for; bad data is visible and fixable"],
          ["Deterministic checks for AI confidence", "Catches plausible-looking AI errors better than self-reported scores"],
          ["Approval table gates Gold", "Business-impacting changes never apply automatically"],
          ["Task DAG", "T_LOAD → (T_SILVER ∥ T_DOCS) → T_PROPOSALS → T_DQ → T_ANOMALY"]],
      colw=[4.3, 8.0], size=13)

# 8 Data flow
s = slide("5. Data flow & control points")
steps = [("1 Load", "COPY, idempotent,\nretry ×3"), ("2 Standardize", "store / SKU\ncrosswalk"), ("3 Validate", "contracts, types,\nmissing IDs"),
         ("4 Dedup", "latest wins,\nDEDUP_LOG"), ("5 Late feeds", "SLA → restate\nbusiness date"), ("6 Gold", "dynamic-table\nrefresh"), ("7 Approve", "humans decide;\napproved only"), ("8 DQ + Recon", "per store,\nPASS/WARN/FAIL")]
bs = [box(s, f"{a}\n{b}", 0.35 + i * 1.6, 2.0, 1.4, 1.4, "s" if i < 3 else ("c" if i < 6 else "j"), 11, False) for i, (a, b) in enumerate(steps)]
for a, b in zip(bs, bs[1:]): arrow(s, a, b)
bullets(s, ["Side outputs at each step: QUARANTINE (bad rows with reason), DEDUP_LOG, SCHEMA_DRIFT_LOG, FEED_WATERMARK, PIPELINE_RUN_LOG",
            "Documents run in parallel: register → parse → classify → fingerprint layout → extract → check → review",
            "Every step logs status, row counts and attempt number to CONTROL.PIPELINE_RUN_LOG"], 0.5, 4.0, 12.3, 3, 15)

# 9 Data model
s = slide("6. Retail data model (Gold)")
dims = {"DIM_STORE": (0.6, 1.6), "DIM_SKU": (0.6, 3.6), "DIM_SUPPLIER": (0.6, 5.6), "DIM_CUSTOMER": (10.6, 3.6)}
facts = {"FCT_SALES_DAILY": (4.2, 1.4), "FCT_INVENTORY_POSITION": (4.2, 2.6), "FCT_INVOICE_LINES": (4.2, 3.8), "FCT_STORE_AUDIT": (4.2, 5.0),
         "FCT_LOYALTY_ACTIVITY": (7.4, 2.0), "FCT_CUSTOMER_FEEDBACK": (7.4, 4.4)}
D = {k: box(s, k, x, y, 2.2, 0.8, "s", 12, True) for k, (x, y) in dims.items()}
F = {k: box(s, k, x, y, 2.6, 0.8, "c", 11, True) for k, (x, y) in facts.items()}
for f in ["FCT_SALES_DAILY", "FCT_INVENTORY_POSITION", "FCT_STORE_AUDIT"]: arrow(s, D["DIM_STORE"], F[f])
for f in ["FCT_SALES_DAILY", "FCT_INVENTORY_POSITION", "FCT_INVOICE_LINES"]: arrow(s, D["DIM_SKU"], F[f])
arrow(s, D["DIM_SUPPLIER"], F["FCT_INVOICE_LINES"])
for f in ["FCT_LOYALTY_ACTIVITY", "FCT_CUSTOMER_FEEDBACK"]: arrow(s, F[f], D["DIM_CUSTOMER"])
t = s.shapes.add_textbox(Inches(0.5), Inches(6.6), Inches(12.3), Inches(0.6)).text_frame; t.word_wrap = True
t.text = "Lineage on every fact: SOURCE_FILES / _SOURCE_FILE / SOURCE_PATH / APPROVED_BY. Facts are dynamic tables, so Snowsight shows the Bronze → Gold lineage graph."
t.paragraphs[0].font.size = Pt(12); t.paragraphs[0].font.color.rgb = GREY

# 10 Document processing
s = slide("7. Document processing design")
dsteps = [("Register", "directory table"), ("Parse", "AI_PARSE_DOCUMENT"), ("Classify", "AI_CLASSIFY\nvs folder hint"), ("Fingerprint", "layout labels\n→ MD5"),
          ("Extract", "AI_EXTRACT\nheader + lines"), ("Check", "7 deterministic\nchecks"), ("Score", "confidence =\npassed / 7"), ("Route", "review queue /\nGold trusted")]
db = [box(s, f"{a}\n{b}", 0.35 + i * 1.6, 1.6, 1.4, 1.3, "d" if i < 2 else ("j" if i < 5 else "c"), 11) for i, (a, b) in enumerate(dsteps)]
for a, b in zip(db, db[1:]): arrow(s, a, b)
table(s, [["Check / rule", "On failure"],
          ["AI type ≠ landing folder", "Document HELD → CLASSIFICATION_CONFLICT review"],
          ["Unseen layout fingerprint", "NEW_DOCUMENT_LAYOUT approval (data steward)"],
          ["Supplier / store / SKU not in master; date invalid", "Review item per failed check"],
          ["Total ≠ sum of lines; qty × price ≠ amount", "Review item; invoice not trusted"],
          ["Feedback sentiment and category disagree", "Low confidence → CX review"],
          ["Any negative feedback", "COMPLAINT_DISPOSITION approval with proposed action"]],
      y=3.3, colw=[5.5, 6.8], size=12)

# 11 Controls
s = slide("8. Controls implemented")
ctl = [("Duplicate transactions", "Key TXN_ID-LINE_NO + content hash; latest file wins; DEDUP_LOG records copies and files"),
       ("Late-feed management", "Arrival lag vs SLA in SOURCE_CONFIG; FEED_WATERMARK marks date LATE_RESTATED; Gold recomputed"),
       ("Contracts & schema drift", "SCHEMA_REGISTRY types & required fields; violations quarantined; new fields logged and kept"),
       ("Store-level DQ", "13 rules in DQ_RULES; validity, uniqueness, completeness, accuracy, consistency, timeliness; per-store scorecard"),
       ("Reconciliation", "POS Bronze→Silver→Gold totals; sales vs inventory; e-com header vs lines; invoice header vs lines"),
       ("Bounded self-healing", "Auto: retry idempotent loads, quarantine bad rows, restate late dates. Anything business-impacting → human")]
for i, (h, t) in enumerate(ctl):
    x, y = 0.5 + (i % 3) * 4.15, 1.5 + (i // 3) * 2.75
    b = box(s, "", x, y, 3.95, 2.5, "l"); tf = b.text_frame; tf.text = h
    tf.paragraphs[0].font.size = Pt(16); tf.paragraphs[0].font.bold = True; tf.paragraphs[0].font.color.rgb = BLUE
    p = tf.add_paragraph(); p.text = t; p.font.size = Pt(13); p.font.color.rgb = NAVY

# 12 Gold KPIs
s = slide("9. Trusted Gold layer — traceable metrics")
kpis(s, [("$10.32M", "Store net sales (FCT_SALES_DAILY)"), ("$1.56M", "E-commerce net sales incl. late restated"), ("43,082", "Trusted POS lines from 43,312 raw"),
         ("99.53%", "Inventory roll-forward match"), ("190", "Duplicate rows removed (150 keys)"), ("53", "Records quarantined with reason"),
         ("4 / 15", "Negative feedback items"), ("33 / 33", "Documents parsed & extracted")])
table(s, [["Store", "S001", "S002", "S003", "S004", "S005", "S006", "S007", "S008", "S009", "S010"],
          ["Net sales $", "1,048,819", "1,059,096", "1,011,826", "1,031,832", "1,037,115", "1,044,854", "1,033,165", "1,050,454", "1,044,421", "962,754"]],
      y=4.6, size=11)
t = s.shapes.add_textbox(Inches(0.5), Inches(5.6), Inches(12.3), Inches(1)).text_frame; t.word_wrap = True
t.text = "Traceability: RAW._SOURCE_FILE/_FILE_ROW → CLEAN.POS_LINE → MART.FCT_SALES_DAILY.SOURCE_FILES. RECON_POS_CONTROL_TOTALS: 0 unexplained rows, 0 Silver–Gold difference on all 29 dates."
t.paragraphs[0].font.size = Pt(12); t.paragraphs[0].font.color.rgb = GREY

# 13 Document evidence
s = slide("10. Document extraction & completeness evidence")
table(s, [["Doc type", "Docs", "Extracted", "Confidence", "Review outcome"],
          ["Invoice — layout A", "10", "10 headers, 30 lines; all totals tie", "1.00 after layout approval", "10 layout checks auto-closed on template approval"],
          ["Invoice — layout B (new)", "3", "3 headers, 9 lines; DD/MM date & store-4 standardized", "0.71–0.86 → 1.00", "Layout approved; INV-B-9002 SKUs corrected"],
          ["Store audit", "5", "15 findings (4 HIGH shrinkage, 2 HIGH cold chain, 3 pricing)", "1.00", "3 pricing findings → approvals"],
          ["Customer feedback", "15", "Sentiment, category, summary, store, priority", "0.88 avg", "7 flagged: 4 corrected, 2 confirmed, 1 pending"]],
      colw=[2.3, 0.8, 4.0, 2.2, 3.0], size=12)
bullets(s, ["Provenance: every extraction keeps SOURCE_PATH; invoices also keep the raw AI response (RAW_EXTRACT) and per-check results (CHECKS)",
            "Completeness rule DOC_EXTRACTION_COMPLETE: 0 of 33 documents unextracted",
            "In an earlier run AI_CLASSIFY labelled feedback FB-0013 as an audit → folder-vs-AI conflict rule added"], 0.5, 4.3, 12.3, 2.5, 14)

# 14 DQ & recon
s = slide("11. Data quality & reconciliation results", "Final DQ run POST_REVIEW: 82 PASS · 12 WARN · 1 FAIL")
table(s, [["Rule", "Result", "Interpretation"],
          ["POS_STORE_RESOLVED", "FAIL (40 rows)", "Scenario 5 missing/unknown store IDs — quarantined, excluded from Gold"],
          ["POS_DUP_RATE (S001, S002)", "WARN 97.9% / 98.8%", "Scenario 2 resent file — duplicates removed in Silver"],
          ["ECOM_TIMELINESS (10 stores)", "WARN 96.2–99.0%", "Scenario 3 late feed — business date restated"],
          ["POS_UNIQUE_LINE, INV_COMPLETENESS, POS_FRESHNESS, contracts…", "PASS", "Silver/Gold integrity holds"]],
      colw=[4.2, 2.4, 5.7], size=12, status_col=1)
table(s, [["Reconciliation", "Result"],
          ["POS control totals Bronze → Silver → Gold", "29 / 29 dates RECONCILED, 0 unexplained rows"],
          ["Sales vs inventory roll-forward", "99.53% match; 254 SKU-day breaks (injected shrinkage)"],
          ["E-commerce header vs lines", "3,440 / 3,440 match"],
          ["Invoice header vs lines", "13 / 13 match"]],
      y=4.2, colw=[5.0, 7.3], size=12)

# 15 Scenarios
s = slide("12. Final demonstration — scenario results", "Evidence: CONTROL.SCENARIO_EVIDENCE · tests/evidence/scenario_results.json · 20/20 regression tests pass")
table(s, [["#", "Scenario", "Injected", "Observed (delta)", "Result"],
          ["1", "Normal processing", "New day, 550 lines", "+550 raw, +550 clean, 0 recon breaks", "PASS"],
          ["2", "Duplicate transactions", "150 resent + 40 in-file copies", "+190 raw, +0 clean, 190 rows / 150 keys logged", "PASS"],
          ["3", "Delayed e-commerce feed", "80 orders for 20 Nov, 9 days late", "80 late, date restated, Gold e-com +$32.8k", "PASS"],
          ["4", "Malformed loyalty payloads", "Missing member, bad ts, wrong type, unparsable, new field", "13 quarantined by reason; campaign_code drift logged & kept", "PASS"],
          ["5", "Missing store identifiers", "20 blank + 20 UNKNOWN of 60", "40 quarantined, 20 clean, still reconciled", "PASS"],
          ["6", "New invoice layout", "3 invoices, new labels & column order", "3 extracted, layout held for approval, 4 review items", "PASS"]],
      colw=[0.5, 2.6, 3.4, 4.8, 1.0], size=12, status_col=4)

# 16 Human decisions
s = slide("13. Human decisions & approval points", "Decisions are scripted for the demo (sql/06_human_decisions.sql)")
table(s, [["Approval point", "AI / rule proposal", "Human decision", "Effect on Gold"],
          ["New document layout", "Layout B detected by fingerprint", "Approved — data steward", "Confidence re-scored; invoices trusted"],
          ["Extraction correction", "INV-B-9002 SKUs unresolved", "Corrected — AP reviewer", "3 lines match SKU master"],
          ["Feedback classification", "7 'neutral' complaints", "4 corrected, 2 confirmed, 1 pending", "REVIEW_STATUS in FCT_CUSTOMER_FEEDBACK"],
          ["Loyalty reward adjustment", "2,594 points (spend estimate)", "Approved at 420 points", "1 APPROVED_ADJUSTMENT row; AI estimate kept"],
          ["Complaint dispositions", "4 proposed actions", "3 Approved, 1 Rejected (HR)", "DISPOSITION_STATUS in Gold"],
          ["Pricing corrections", "3 audit pricing findings", "2 Approved, 1 pending", "Never auto-applied"]],
      colw=[2.6, 3.0, 3.3, 3.4], size=12, status_col=2)

# 17 AI log
s = slide("14. AI usage & validation log (CONTROL.AI_USAGE_LOG)")
table(s, [["Phase", "Tool", "Use", "Validation / human decision"],
          ["Interpret", "Cortex Code (agentic IDE)", "Brief → plan & assumptions", "User approved plan"],
          ["Design", "Cortex Code", "Source profiling; ID variants found", "Crosswalk covers 10/10 stores"],
          ["Build", "Cortex Code", "Generator, SQL, DQ rules, tests", "20 tests + 6 scenarios"],
          ["Diagnose", "Cortex Code", "5 failures fixed (regex dialect, UDF limit, retry double-insert, DT change tracking, model availability)", "Each verified by rerun"],
          ["Run", "AI_PARSE_DOCUMENT / AI_CLASSIFY / AI_EXTRACT", "Document understanding", "Deterministic checks; header/lines split after field shift"],
          ["Run", "AI_SENTIMENT", "Feedback sentiment", "Agreement check → 7 to review"],
          ["Run", "AI_COMPLETE (llama3.1-70b)", "Anomaly explanation", "v1 false correlation → v2 same-store/date context, correct"]],
      colw=[1.3, 3.2, 4.3, 3.5], size=11)

# 18 PDLC
s = slide("15. EY.ai PDLC & intent-driven engineering")
table(s, [["PDLC stage", "Intent", "Artifact", "Gate"],
          ["Interpretation", "Trusted, traceable Gold layer", "Problem, assumptions, plan", "User approval"],
          ["Design", "Layered, idempotent, controls first", "Architecture & flow diagrams", "Architecture review"],
          ["Build", "Config and rules, not hard-coded logic", "sql/01–05, generator", "Compiles + baseline run"],
          ["Test", "Prove each failure pattern is handled", "tests/*, SCENARIO_EVIDENCE", "20/20 + 6/6"],
          ["Deploy", "Repeatable, scheduled", "Task DAG (suspended), deploy.sh", "Resume tasks after sign-off"],
          ["Document", "Explain decisions & AI use", "Report, walkthrough, workbook, AI_USAGE_LOG", "Stakeholder review"]],
      colw=[2.0, 3.8, 3.8, 2.7], size=13)

# 19 Improvement & lessons
s = slide("16. Measured improvement & lessons learned")
box(s, "Measured (vs manual process)", 0.5, 1.3, 6, 0.5, "c", 15, True)
bullets(s, ["Reconciliation: 29 dates × 10 stores automatic; only 254 SKU-day breaks + 53 quarantined rows need a person (of ~100k rows)",
            "Sentiment triage: 15/15 classified & prioritized in one run; 7 (47%) human-reviewed; 4 P1 complaints straight to approval",
            "Completeness: 33/33 documents; invoice confidence 1.00 after review; every raw row accounted for",
            "New layouts: no code change, one steward approval",
            "Note: no manual baseline in synthetic data — measure current effort before claiming hours saved"], 0.5, 1.9, 6, 5, 13)
box(s, "Lessons learned", 6.9, 1.3, 6, 0.5, "j", 15, True)
bullets(s, ["AI extraction errors look plausible — deterministic cross-checks beat self-reported confidence",
            "One large extraction schema shifted values between fields; focused questions were more accurate",
            "LLM claimed a false correlation when given other dates' context — scope agent context to the same entity & date",
            "A retried procedure duplicated child rows — every step must be safe to rerun",
            "Landing folder is a useful second opinion on AI classification"], 6.9, 1.9, 6, 5, 13)

# 20 Code base
s = slide("17. Code base & deployment")
table(s, [["Path", "Content"],
          ["sql/01_setup.sql", "Database, schemas, stage, config & control tables"],
          ["sql/02_bronze.sql", "Raw tables, SP_LOAD_SOURCES (config-driven, retry), SP_REGISTER_DOCS"],
          ["sql/03_silver.sql", "STD_STORE / STD_SKU, SP_BUILD_SILVER (dedup, contracts, drift, watermark, quarantine)"],
          ["sql/04_documents.sql", "SP_PROCESS_DOCUMENTS (Cortex), review & approval procedures"],
          ["sql/05_gold.sql", "Facts/dims, recon, DQ rules + SP_RUN_DQ, proposals, anomaly agent, task DAG"],
          ["sql/06–07", "Recorded human decisions; AI usage log"],
          ["generators/", "generate_data.py (sample data), export_workbook.py, build_deck.py"],
          ["tests/", "run_scenarios.py (6 scenarios), test_pipeline.py (20 assertions), evidence/"],
          ["docs/", "report.html, WALKTHROUGH.md, POC_Reference_Workbook.xlsx, POC_Presentation.pptx"],
          ["deploy.sh", "End-to-end deploy: ./deploy.sh  (RUN_DEMO=0 for objects + baseline only)"]],
      colw=[3.0, 9.3], size=12)

os.makedirs(os.path.dirname(OUT), exist_ok=True)
prs.save("/tmp/POC_Presentation.pptx"); shutil.copy("/tmp/POC_Presentation.pptx", OUT)
print("slides:", len(prs.slides))
