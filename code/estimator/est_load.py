"""Load Set A and Set B labels from the bucket into BigQuery. Usage: python3 est_load.py setb_tok seta_tok render"""
import os, sys
from google.cloud import bigquery
P = os.environ["GCP_PROJECT"]; D = f"{P}.est"; G = f"gs://{P}-crawl"
c = bigquery.Client(project=P)
SRC = {"setb_tok": f"{G}/est/setb_tok/shard_*.jsonl", "seta_tok": f"{G}/est/seta_tok/shard_*.jsonl",
       "render": f"{G}/est1/us-central1/meta/task_*.jsonl", "render_meta": f"{G}/est/keys/meta_*.jsonl"}
def render_all():
    """Every rendered page's meta record, as written by the keys job (one file per task)."""
    import json, glob, subprocess, os
    os.makedirs("keys", exist_ok=True)
    subprocess.run(["gcloud", "storage", "cp", f"gs://{P}-crawl/est/keys/*.jsonl", "keys/"], check=True, capture_output=True)
    recs = {}
    for fn in sorted(glob.glob("keys/meta_*.jsonl")):
        for l in open(fn):
            if l.strip():
                r = json.loads(l); recs[r["sample_id"]] = r
    rows = sorted(recs.values(), key=lambda r: (r.get("outcome") != "ok", -len(r)))
    print("render records", len(rows))
    cfg = bigquery.LoadJobConfig(autodetect=True, write_disposition="WRITE_TRUNCATE", ignore_unknown_values=True)
    c.load_table_from_json(rows, f"{D}.render", job_config=cfg).result()
    print("render", c.get_table(f"{D}.render").num_rows, "rows")


for name in sys.argv[1:]:
    if name == "render":
        render_all(); continue
    cfg = bigquery.LoadJobConfig(source_format="NEWLINE_DELIMITED_JSON", autodetect=True, write_disposition="WRITE_TRUNCATE",
                                 ignore_unknown_values=True, max_bad_records=50)
    j = c.load_table_from_uri(SRC[name], f"{D}.{name}", job_config=cfg); j.result()
    print(name, c.get_table(f"{D}.{name}").num_rows, "rows", "errors:", (j.errors or [])[:2])
