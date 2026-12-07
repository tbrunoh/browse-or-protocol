"""Tokenizer calibration: 2,000 rendered Set B pages counted with Anthropic's token counting endpoint (free; no model call),
accessibility tree text, for the Claude Haiku 5.5 tokenizer. Writes calib_anthropic.jsonl."""
import json, gzip, hashlib, subprocess, time, random, threading, os
from concurrent.futures import ThreadPoolExecutor
import requests
from google.cloud import storage, bigquery
P = os.environ["GCP_PROJECT"]; b = storage.Client(project=P).bucket(f"{P}-crawl")
KEY = subprocess.run(["gcloud", "secrets", "versions", "access", "latest", "--secret=Claude"], capture_output=True, text=True, check=True).stdout.strip()
ids = [r.sample_id for r in bigquery.Client(project=P).query(
    f"SELECT sample_id FROM `{P}.est.render` WHERE outcome = 'ok' AND tok_aria_o200k BETWEEN 50 AND 150000 "
    f"ORDER BY FARM_FINGERPRINT(CONCAT('calib', sample_id)) LIMIT 2000").result()]
os.makedirs("calcaps", exist_ok=True)
subprocess.run(["gcloud", "storage", "cp", "-I", "calcaps/"], input="\n".join(f"gs://{P}-crawl/est1/us-central1/{s}.json.gz" for s in ids), text=True, check=True, capture_output=True)
done = set()
if os.path.exists("calib_anthropic.jsonl"):
    done = {json.loads(l)["sample_id"] for l in open("calib_anthropic.jsonl")}
out = open("calib_anthropic.jsonl", "a"); lock = threading.Lock()
def one(sid):
    if sid in done: return
    d = json.load(gzip.open(f"calcaps/{sid}.json.gz"))
    rec = {"sample_id": sid}
    for fmt in ("aria", "md_trafilatura", "visible_text"):
        text = d["formats"].get(fmt) or ""
        if not text.strip(): continue
        for attempt in range(8):
            r = requests.post("https://api.anthropic.com/v1/messages/count_tokens", timeout=120,
                              headers={"x-api-key": KEY, "anthropic-version": "2023-06-01", "content-type": "application/json",
                                       "anthropic-workspace-id": os.environ.get("ANTHROPIC_WORKSPACE_ID", "")},
                              json={"model": "claude-haiku-5-5", "messages": [{"role": "user", "content": text}]})
            if r.status_code in (429, 500, 502, 503, 529):
                time.sleep(min(60, 2 ** attempt + random.random())); continue
            break
        rec[f"{fmt}_claude"] = r.json().get("input_tokens") if r.status_code == 200 else None
        rec[f"{fmt}_o200k"] = d["meta"].get(f"tok_{fmt}_o200k")
    with lock:
        out.write(json.dumps(rec) + "\n"); out.flush()
with ThreadPoolExecutor(6) as ex: list(ex.map(one, ids))
print("counted", len(ids))
