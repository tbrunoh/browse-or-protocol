"""Estimator study: read rendered captures in parallel, write each page's meta record and its candidate questions.
One Cloud Run task per slice of the capture list; outputs est/keys/meta_NNNN.jsonl and est/keys/keys_NNNN.jsonl."""
import os, json, gzip, zlib, tempfile
from concurrent.futures import ThreadPoolExecutor
from google.cloud import storage
import build_keys as K
P = os.environ["GCP_PROJECT"]; PREFIX = os.environ.get("PREFIX", "est1/us-central1/")
FORMATS = ["aria", "md_trafilatura", "visible_text"]; MAX_TOK = int(os.environ.get("MAX_TOK", "60000"))
task = int(os.environ.get("CLOUD_RUN_TASK_INDEX", 0)); n = int(os.environ.get("CLOUD_RUN_TASK_COUNT", 1))
b = storage.Client(project=P).bucket(f"{P}-crawl")
names = [x.name for x in b.list_blobs(prefix=PREFIX) if "/meta/" not in x.name and (x.name.endswith(".json.gz") or x.name.endswith(".meta.json"))]
mine = [x for x in names if zlib.crc32(x.encode()) % n == task]
metas, keys = [], []
def one(name):
    raw = b.blob(name).download_as_bytes()
    if name.endswith(".meta.json"):
        return json.loads(raw), []
    d = json.loads(gzip.decompress(raw)); m = d["meta"]
    m.setdefault("stratum", ""); m.setdefault("cc", "")
    with tempfile.NamedTemporaryFile(suffix=".json.gz", delete=False) as f:
        f.write(raw); path = f.name
    try:
        ts = K.build(path)
    finally:
        os.remove(path)
    ok = all(0 < (m.get(f"tok_{x}_o200k") or 0) <= MAX_TOK for x in FORMATS)
    for t in ts:
        t["eligible"] = ok; t["o200k"] = {x: m.get(f"tok_{x}_o200k") for x in FORMATS}
    return m, ts
with ThreadPoolExecutor(16) as ex:
    for m, ts in ex.map(one, mine):
        metas.append(m); keys += ts
b.blob(f"est/keys/meta_{task:04d}.jsonl").upload_from_string("\n".join(json.dumps(m, default=str) for m in metas))
b.blob(f"est/keys/keys_{task:04d}.jsonl").upload_from_string("\n".join(json.dumps(t, ensure_ascii=False) for t in keys))
print(f"task {task}: {len(mine)} captures, {len(keys)} questions")
