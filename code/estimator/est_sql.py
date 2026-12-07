"""Estimator study, BigQuery steps. Every query runs with a cap on bytes billed and prints what it billed.
Usage: python3 est_sql.py STEP [STEP ...]   steps: dataset regions crux feat setb seta check
"""
import os, sys, json
from google.cloud import bigquery
from regions import REGION
P = os.environ["GCP_PROJECT"]; D = f"{P}.est"
c = bigquery.Client(project=P)
TB = int(1e12)

def run(name, sql, cap):
    j = c.query(sql, job_config=bigquery.QueryJobConfig(maximum_bytes_billed=int(cap), use_query_cache=False))
    j.result()
    print(json.dumps({"step": name, "billed_GB": round((j.total_bytes_billed or 0) / 1e9, 2)}), flush=True)

steps = sys.argv[1:]
if "dataset" in steps:
    c.create_dataset(bigquery.Dataset(D), exists_ok=True); print("dataset ok")
if "regions" in steps:
    rows = [{"cc": k, "region": v} for k, v in REGION.items()]
    job = c.load_table_from_json(rows, f"{D}.cc_region", job_config=bigquery.LoadJobConfig(
        write_disposition="WRITE_TRUNCATE", schema=[bigquery.SchemaField("cc", "STRING"), bigquery.SchemaField("region", "STRING")]))
    job.result(); print("regions", len(rows))
if "crux" in steps:
    run("crux", f"""CREATE OR REPLACE TABLE `{D}.crux_top` AS
SELECT NET.HOST(origin) AS host, ARRAY_AGG(country_code ORDER BY experimental.popularity.rank, country_code LIMIT 1)[OFFSET(0)] AS cc,
       MIN(experimental.popularity.rank) AS crux_rank
FROM `chrome-ux-report.experimental.country` WHERE yyyymm = 202610 GROUP BY host""", 0.05 * TB)
J = lambda col, path, t="INT64": f"SAFE_CAST(JSON_VALUE({col}, '{path}') AS {t})"
if "feat" in steps:
    ec = ", ".join(f"{J('custom_metrics.element_count', '$.' + t)} AS ec_{t}" for t in
                   ["script", "style", "div", "span", "a", "img", "svg", "iframe", "button", "input", "li", "noscript", "link", "meta", "p", "section", "form", "nav", "picture"])
    sm = ", ".join(f"{J('summary', '$.' + k)} AS {k}" for k in
                   ["bytesHtml", "bytesHtmlDoc", "bytesJS", "bytesCss", "bytesFont", "bytesImg", "bytesTotal", "reqTotal", "reqJS", "reqCss", "reqImg", "numDomElements", "numDomains", "numRedirects"])
    js = ", ".join(f"{J('custom_metrics.javascript', p)} AS {n}" for n, p in
                   [("js_inline_scripts", "$.document.inlineScripts"), ("js_inline_styles", "$.document.inlineStyles"), ("js_scripts", "$.document.scripts"),
                    ("js_stylesheets", "$.document.stylesheets"), ("js_elements", "$.document.elements"), ("js_doc_length", "$.document.length"),
                    ("js_script_tags", "$.script_tags.total"), ("js_inline_tags", "$.script_tags.inline"), ("js_iframe", "$.iframe")])
    mk = ", ".join(f"{J('custom_metrics.markup', p)} AS {n}" for n, p in
                   [("mk_body_nodes", '$."dom-shape".bodyNodesCount'), ("mk_leaf_nodes", '$."dom-shape".bodyLeafNodesCount'), ("mk_depth_max", '$."dom-shape".depth.max'),
                    ("mk_depth_avg", '$."dom-shape".depth.avg'), ("mk_classes", "$.classes.unique_names_total"), ("mk_class_refs", "$.classes.references_total"),
                    ("mk_ids", "$.ids.ids_total"), ("mk_buttons", "$.buttons.total"), ("mk_inputs", "$.inputs.total"), ("mk_iframes", "$.iframes.total"), ("mk_svgs", "$.svgs.svg_total")])
    ay = ", ".join(f"{J('custom_metrics.a11y', p)} AS {n}" for n, p in
                   [("a11y_no_label", "$.placeholder_but_no_label.total_no_label"), ("a11y_fake_buttons", "$.divs_or_spans_as_button_or_link.total_either"),
                    ("a11y_alt", "$.title_and_alt.total_alt")])
    def tech(cat, alias):
        return f"(SELECT MIN(t.technology) FROM UNNEST(technologies) t, UNNEST(t.categories) cat WHERE cat = '{cat}') AS {alias}"
    run("feat", f"""CREATE OR REPLACE TABLE `{D}.feat_all` CLUSTER BY page AS
SELECT page, root_page, is_root_page, rank, NET.HOST(page) AS host, JSON_VALUE(summary, '$.cdn') AS cdn,
 {sm}, {ec}, {js}, {mk}, {ay},
 {tech('CMS', 'cms')}, {tech('Ecommerce', 'ecommerce')}, {tech('Page builders', 'page_builder')}, {tech('JavaScript frameworks', 'js_framework')},
 {tech('UI frameworks', 'ui_framework')}, {tech('Web servers', 'web_server')},
 (SELECT COUNT(DISTINCT t.technology) FROM UNNEST(technologies) t) AS n_tech,
 EXISTS(SELECT 1 FROM UNNEST(technologies) t, UNNEST(t.categories) cat WHERE cat = 'Ecommerce') AS is_shop
FROM `httparchive.crawl.pages` WHERE date = '2026-11-01' AND client = 'mobile'""", 0.9 * TB)
if "setb" in steps:
    run("setb", f"""CREATE OR REPLACE TABLE `{D}.setb` AS
WITH b AS (
  SELECT q.page, q.url, q.is_root_page, q.rank, k.cc, r.region, q.response_body
  FROM `httparchive.crawl.requests` AS q TABLESAMPLE SYSTEM (2 PERCENT)
  JOIN `{D}.crux_top` k ON NET.HOST(q.page) = k.host
  JOIN `{D}.cc_region` r ON r.cc = k.cc
  WHERE q.date = '2026-11-01' AND q.client = 'mobile' AND q.is_main_document AND q.type = 'html'
    AND r.region != 'Africa' AND LENGTH(q.response_body) BETWEEN 200 AND 5000000
  QUALIFY ROW_NUMBER() OVER (PARTITION BY q.page ORDER BY q.url) = 1
),
s AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY region, is_root_page ORDER BY FARM_FINGERPRINT(CONCAT('est1', page))) AS rn,
         COUNT(*) OVER (PARTITION BY region, is_root_page) AS stratum_n
  FROM b
)
SELECT TO_HEX(MD5(CONCAT('setb|', page))) AS sample_id, page, url, is_root_page, rank, cc, region, stratum_n, response_body,
       MOD(ABS(FARM_FINGERPRINT(CONCAT('shard', page))), 100) AS shard,
       MOD(ABS(FARM_FINGERPRINT(CONCAT('render', page))), 5) = 0 AS to_render
FROM s WHERE rn <= 5000""", 0.45 * TB)
if "rview" in steps:
    run("rview", f"""CREATE OR REPLACE TABLE `{D}.render_sample` AS
SELECT sample_id, url, cc, NET.HOST(page) AS origin, CONCAT(region, IF(is_root_page, '|root', '|inner')) AS stratum,
       CAST(NULL AS STRING) AS pair_id, CAST(NULL AS STRING) AS pair_lang
FROM `{D}.setb` WHERE to_render""", 0.05 * TB)
if "wpt" in steps:
    W = "wb"
    run("wpt", f"""CREATE OR REPLACE TABLE `{D}.feat_wpt` CLUSTER BY page AS
SELECT page,
 SAFE_CAST(JSON_VALUE({W}, '$.visible_words.raw') AS INT64) AS words_raw,
 SAFE_CAST(JSON_VALUE({W}, '$.visible_words.rendered') AS INT64) AS words_rendered,
 SAFE_CAST(JSON_VALUE({W}, '$.raw_html.head_size') AS INT64) AS head_size,
 SAFE_CAST(JSON_VALUE({W}, '$.raw_html.body_size') AS INT64) AS body_size,
 SAFE_CAST(JSON_VALUE({W}, '$.raw_html.comment_count') AS INT64) AS comment_count,
 SAFE_CAST(JSON_VALUE({W}, '$.structured_data.rendered.items_by_format.jsonld') AS INT64) AS sd_jsonld,
 SAFE_CAST(JSON_VALUE({W}, '$.structured_data.rendered.items_by_format.microdata') AS INT64) AS sd_microdata,
 SAFE_CAST(JSON_VALUE({W}, '$.headings.rendered.h1.words') AS INT64) AS h1_words,
 SAFE_CAST(JSON_VALUE({W}, '$.headings.rendered.h2.words') AS INT64) AS h2_words,
 SAFE_CAST(JSON_VALUE({W}, '$.headings.rendered.h3.words') AS INT64) AS h3_words,
 SAFE_CAST(JSON_VALUE({W}, '$.anchors.rendered.crawlable.follow') AS INT64) AS links_follow,
 SAFE_CAST(JSON_VALUE({W}, '$.title.rendered.primary.words') AS INT64) AS title_words,
 CASE
   WHEN REGEXP_CONTAINS(t, r'[\\p{{Hiragana}}\\p{{Katakana}}]') THEN 'japanese'
   WHEN REGEXP_CONTAINS(t, r'\\p{{Hangul}}') THEN 'korean'
   WHEN REGEXP_CONTAINS(t, r'\\p{{Han}}') THEN 'chinese'
   WHEN REGEXP_CONTAINS(t, r'\\p{{Thai}}') THEN 'thai'
   WHEN REGEXP_CONTAINS(t, r'\\p{{Arabic}}') THEN 'arabic'
   WHEN REGEXP_CONTAINS(t, r'\\p{{Hebrew}}') THEN 'hebrew'
   WHEN REGEXP_CONTAINS(t, r'\\p{{Cyrillic}}') THEN 'cyrillic'
   WHEN REGEXP_CONTAINS(t, r'\\p{{Greek}}') THEN 'greek'
   WHEN REGEXP_CONTAINS(t, r'[\\p{{Devanagari}}\\p{{Bengali}}\\p{{Tamil}}\\p{{Telugu}}\\p{{Gujarati}}\\p{{Kannada}}\\p{{Malayalam}}\\p{{Gurmukhi}}]') THEN 'indic'
   WHEN REGEXP_CONTAINS(t, r'\\p{{Ethiopic}}') THEN 'ethiopic'
   WHEN REGEXP_CONTAINS(t, r'[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]') THEN 'vietnamese'
   WHEN REGEXP_CONTAINS(t, r'\\p{{Latin}}') THEN 'latin'
   ELSE 'none' END AS title_script
FROM (SELECT page, custom_metrics.wpt_bodies AS wb, LOWER(JSON_VALUE(custom_metrics.wpt_bodies, '$.title.rendered.primary.text')) AS t
      FROM `httparchive.crawl.pages` WHERE date = '2026-11-01' AND client = 'mobile')""", 0.45 * TB)
if "s2" in steps:
    import hashlib
    st = json.load(open(sys.argv[sys.argv.index("s2") + 1] if len(sys.argv) > sys.argv.index("s2") + 1 and sys.argv[sys.argv.index("s2") + 1].endswith(".json") else "s2_stores.json"))
    rows = [{"sample_id": hashlib.md5(("s2|" + x["base"]).encode()).hexdigest(), "url": x["base"].rstrip("/") + "/",
             "page_weight": x["page_weight"], "s2_region": x["region"]} for x in st if x.get("page_weight")]
    c.load_table_from_json(rows, f"{D}.s2_stores", job_config=bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE")).result()
    run("s2", f"""INSERT INTO `{D}.render_sample` (sample_id, url, cc, origin, stratum, pair_id, pair_lang)
SELECT sample_id, url, 'xx', NET.HOST(url), 'study2|root', NULL, NULL FROM `{D}.s2_stores`
WHERE sample_id NOT IN (SELECT sample_id FROM `{D}.render_sample`)""", 0.01 * TB)
    print("s2 stores", len(rows))
if "seta_bodies" in steps:
    run("seta_bodies", f"""CREATE OR REPLACE TABLE `{D}.seta_bodies` AS
SELECT TO_HEX(MD5(CONCAT('seta|', page))) AS sample_id, page, 'Africa' AS region, cc, is_root_page, origin, response_body,
       MOD(ABS(FARM_FINGERPRINT(CONCAT('shard', page))), 100) AS shard
FROM `{P}.reading_bill.pages` WHERE is_deep AND response_body IS NOT NULL
QUALIFY ROW_NUMBER() OVER (PARTITION BY page ORDER BY url) = 1""", 0.08 * TB)
if "train" in steps:
    run("train", f"""CREATE OR REPLACE TABLE `{D}.train` AS
WITH b AS (
  SELECT 'B' AS set_name, t.sample_id, t.page, t.region, t.cc, t.is_root_page, t.html_lang, t.body_chars, t.text_chars, t.md_chars,
         t.raw_o200k, t.text_o200k, t.md_o200k, t.raw_deepseek_v3, t.text_deepseek_v3, t.md_deepseek_v3,
         r.outcome AS render_outcome, r.tok_aria_o200k AS aria_o200k, r.tok_aria_deepseek_v3 AS aria_deepseek_v3, r.chars_aria AS aria_chars,
         r.tok_md_trafilatura_o200k AS rmd_o200k, r.chars_md_trafilatura AS rmd_chars, r.tok_visible_text_o200k AS rvis_o200k, r.chars_visible_text AS rvis_chars
  FROM `{D}.setb_tok` t LEFT JOIN `{D}.render` r USING (sample_id)
),
a AS (
  SELECT 'A' AS set_name, t.sample_id, t.page, t.region, t.cc, t.is_root_page, t.html_lang, t.body_chars, t.text_chars, t.md_chars,
         t.raw_o200k, t.text_o200k, t.md_o200k, t.raw_deepseek_v3, t.text_deepseek_v3, t.md_deepseek_v3,
         l.outcome, l.tok_aria_o200k, l.tok_aria_deepseek_v3, l.chars_aria,
         l.tok_md_trafilatura_o200k, l.chars_md_trafilatura, l.tok_visible_text_o200k, l.chars_visible_text
  FROM `{D}.seta_tok` t
  LEFT JOIN (SELECT * FROM `{P}.reading_bill.layer_b_v2` QUALIFY ROW_NUMBER() OVER (PARTITION BY url ORDER BY fetched_at) = 1) l ON l.url = t.page
),
u AS (SELECT * FROM b UNION ALL SELECT * FROM a)
SELECT u.*, NET.REG_DOMAIN(u.page) AS site, k.crux_rank, f.* EXCEPT (page, is_root_page, host), w.* EXCEPT (page)
FROM u
LEFT JOIN `{D}.feat_all` f ON f.page = u.page
LEFT JOIN `{D}.feat_wpt` w ON w.page = u.page
LEFT JOIN `{D}.crux_top` k ON k.host = NET.HOST(u.page)""", 0.2 * TB)
    run("calib", f"""CREATE OR REPLACE TABLE `{D}.s2_calib` AS
SELECT s.sample_id, s.url, s.page_weight, r.outcome, r.tok_aria_o200k AS aria_o200k, r.final_url
FROM `{D}.s2_stores` s LEFT JOIN `{D}.render` r USING (sample_id)""", 0.01 * TB)
if "score_export" in steps:
    run("score_export", f"""EXPORT DATA OPTIONS (uri = 'gs://{P}-crawl/est/score2/shop_roots_*.parquet', format = 'PARQUET', overwrite = true) AS
SELECT f.page, k.cc, r.region, k.crux_rank, f.* EXCEPT (page, host), w.* EXCEPT (page)
FROM `{D}.feat_all` f
LEFT JOIN `{D}.feat_wpt` w ON w.page = f.page
LEFT JOIN `{D}.crux_top` k ON k.host = NET.HOST(f.page)
LEFT JOIN `{D}.cc_region` r ON r.cc = k.cc
WHERE f.is_shop AND f.is_root_page AND r.region IS NOT NULL
  AND (r.region = 'Africa' OR MOD(ABS(FARM_FINGERPRINT(CONCAT('score', f.page))), 10) = 0)""", 0.2 * TB)
    print([dict(x) for x in c.query(f"""SELECT r.region IS NOT NULL AS placed, r.region = 'Africa' AS africa, COUNT(*) n FROM `{D}.feat_all` f
      LEFT JOIN `{D}.crux_top` k ON k.host = NET.HOST(f.page) LEFT JOIN `{D}.cc_region` r ON r.cc = k.cc
      WHERE f.is_shop AND f.is_root_page GROUP BY 1, 2""", job_config=bigquery.QueryJobConfig(maximum_bytes_billed=int(0.05 * TB))).result()])
if "seta" in steps:
    run("seta", f"""CREATE OR REPLACE TABLE `{D}.seta` AS
SELECT a.*, f.is_deep, f.is_local, f.is_comparator FROM `{P}.reading_bill.layer_a_v2` a
JOIN `{P}.reading_bill.frame` f USING (cc, origin)""", 0.02 * TB)
if "check" in steps:
    for q in [f"SELECT region, is_root_page, COUNT(*) n, COUNTIF(to_render) r FROM `{D}.setb` GROUP BY 1,2 ORDER BY 1,2",
              
              f"SELECT is_deep, is_comparator, COUNT(*) n, COUNT(DISTINCT origin) sites, COUNT(DISTINCT cc) ccs FROM `{D}.seta` GROUP BY 1,2",
              f"SELECT COUNT(*) n, COUNTIF(is_shop) shops, COUNTIF(is_root_page) roots FROM `{D}.feat_all`"]:
        try:
            print([dict(r) for r in c.query(q, job_config=bigquery.QueryJobConfig(maximum_bytes_billed=int(0.02 * TB))).result()])
        except Exception as e:
            print("check failed", str(e)[:200])
