import os
from google.cloud import bigquery
P = os.environ["GCP_PROJECT"]
c = bigquery.Client(project=P); cfg = bigquery.QueryJobConfig(maximum_bytes_billed=int(2e10))
for q in [f"""SELECT COUNT(*) rows_, COUNT(DISTINCT a.page) pages, COUNT(DISTINCT a.origin) sites FROM `{P}.reading_bill.layer_a_v2` a
 JOIN `{P}.reading_bill.frame` f USING (cc, origin) WHERE f.is_deep""",
 f"""SELECT COUNT(*) n, COUNTIF(t.raw_o200k = a.raw_o200k) same_raw, COUNTIF(t.text_o200k = a.text_o200k) same_text,
 APPROX_QUANTILES(SAFE_DIVIDE(t.raw_o200k, a.raw_o200k), 4) q_raw, APPROX_QUANTILES(SAFE_DIVIDE(t.text_o200k, a.text_o200k), 4) q_text
 FROM `{P}.est.seta_tok` t JOIN (SELECT page, ANY_VALUE(raw_o200k) raw_o200k, ANY_VALUE(text_o200k) text_o200k FROM `{P}.reading_bill.layer_a_v2` GROUP BY page) a USING (page)""",
 f"SELECT COUNT(DISTINCT origin) sites, COUNT(DISTINCT cc) ccs FROM `{P}.est.seta_bodies`"]:
    print([dict(r) for r in c.query(q, job_config=cfg).result()])
