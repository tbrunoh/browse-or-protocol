"""Study 1 answer labels: about 300 new Set B page questions, three lean formats, three times each, DeepSeek V4.1 Flash;
150 Set A questions from The Reading Bill answered once more in the same formats. Hard stop at $9.50 (cap $10).

Usage: python3 est_qa.py keys | select | answer | score
"""
import os, sys, json, gzip, hashlib, re, time, threading, collections as C
from concurrent.futures import ThreadPoolExecutor
os.environ.setdefault("GCP_PROJECT", "publications-516201")
from google.cloud import storage, bigquery
import build_keys as K, score_c as S
P = os.environ["GCP_PROJECT"]; BUCKET = f"{P}-crawl"
b = storage.Client(project=P).bucket(BUCKET)
FORMATS = ["aria", "md_trafilatura", "visible_text"]
PRICE_IN, PRICE_OUT, STOP = 0.30e-6, 1.20e-6, 9.50
MAX_TOK = 60000  # a question is eligible only if all three formats are at most this many o200k tokens
H = lambda s: hashlib.sha256(s.encode()).hexdigest()


def cap(key):
    local = os.path.join("caps", key.split("/")[0], key.split("/")[-1])
    if os.path.exists(local):
        return json.load(gzip.open(local))
    import subprocess
    raw = subprocess.run(["gcloud", "storage", "cat", f"gs://{BUCKET}/{key}"], capture_output=True, check=True).stdout
    return json.loads(gzip.decompress(raw))


def prefetch():
    """Copy every capture the questions need with one parallel gcloud call per prefix."""
    import subprocess
    tasks = [json.loads(l) for l in open("qa_tasks.jsonl")]
    by = C.defaultdict(set)
    for t in tasks:
        by[t["capture"].split("/")[0]].add(f"gs://{BUCKET}/{t['capture']}")
    for pre, uris in by.items():
        os.makedirs(f"caps/{pre}", exist_ok=True)
        subprocess.run(["gcloud", "storage", "cp", "-I", f"caps/{pre}/"], input="\n".join(sorted(uris)), text=True, check=True, capture_output=True)
        print(pre, len(uris), "captures,", len(os.listdir(f"caps/{pre}")), "on disk")


def keys():
    """Collect the candidate questions the keys job wrote, keeping Set B pages only."""
    setb = {r.sample_id: (r.region, r.cc) for r in bigquery.Client(project=P).query(
        f"SELECT sample_id, region, cc FROM `{P}.est.setb` WHERE to_render").result()}
    out = []
    import glob
    for fn in sorted(glob.glob("../keys/keys_*.jsonl")):
        for l in open(fn):
            if l.strip():
                t = json.loads(l)
                if t["sample_id"] in setb:
                    t["region"], t["cc"] = setb[t["sample_id"]]
                    out.append(t)
    with open("setb_keys.jsonl", "w") as f:
        for t in out:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    print(len(out), "candidate questions on", len({t["sample_id"] for t in out}), "pages,", C.Counter((t["fact"], t["eligible"]) for t in out))


def select():
    cand = [json.loads(l) for l in open("setb_keys.jsonl") if json.loads(l)["eligible"]]
    per_page = {}
    for t in sorted(cand, key=lambda t: H("q|" + t["task_id"])):
        per_page.setdefault(t["sample_id"], t)  # one question per page
    pool = C.defaultdict(lambda: C.defaultdict(list))
    for t in sorted(per_page.values(), key=lambda t: H("s|" + t["task_id"])):
        pool[t["fact"]][t["region"]].append(t)
    chosen = []
    for fact in ("price", "phone", "date"):
        regions = sorted(pool[fact]); taken = []
        while len(taken) < 100 and any(pool[fact][r] for r in regions):
            for r in regions:  # round robin across regions
                if pool[fact][r] and len(taken) < 100:
                    taken.append(pool[fact][r].pop(0))
        chosen += taken
    short = 300 - len(chosen)
    if short > 0:  # fill from the facts that have spare questions, still round robin
        spare = [t for f in pool for r in pool[f] for t in pool[f][r]]
        chosen += sorted(spare, key=lambda t: H("f|" + t["task_id"]))[:short]
    for t in chosen:
        t["set"] = "B"; t["capture"] = f"est1/us-central1/{t['sample_id']}.json.gz"
    a = [json.loads(l) for l in b.blob("layer_c/c1/tasks.jsonl").download_as_text().splitlines() if l.strip()]
    a = sorted(a, key=lambda t: H("a|" + t["task_id"]))[:150]
    for t in a:
        t["set"] = "A"; t["capture"] = f"run1/africa-south1/{t['sample_id']}.json.gz"; t["region"] = "Africa"
    with open("qa_tasks.jsonl", "w") as f:
        for t in chosen + a:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    print("Set B", len(chosen), C.Counter(t["fact"] for t in chosen), C.Counter(t["region"] for t in chosen))
    print("Set A", len(a), C.Counter(t["fact"] for t in a))


def answer():
    import worker_prompt as W
    from models import ask
    tasks = [json.loads(l) for l in open("qa_tasks.jsonl")]
    done = set(); res = []
    if os.path.exists("qa_answers.jsonl"):
        res = [json.loads(l) for l in open("qa_answers.jsonl") if l.strip()]
        done = {(r["task_id"], r["format"], r["rep"]) for r in res if r.get("status") == 200}
    spent = sum((r.get("input_tokens") or 0) * PRICE_IN + (r.get("output_tokens") or 0) * PRICE_OUT for r in res)
    jobs = []
    for t in tasks:
        reps = 3 if t["set"] == "B" else 1
        for fmt in FORMATS:
            for rep in range(reps):
                if (t["task_id"], fmt, rep) not in done:
                    jobs.append((t, fmt, rep))
    jobs.sort(key=lambda j: (j[2], H(j[0]["task_id"])))  # first pass over every question before any repeat
    caps, lock, state = {}, threading.Lock(), {"spent": spent, "stopped": False}
    out = open("qa_answers.jsonl", "a")
    def run(j):
        t, fmt, rep = j
        with lock:
            if state["spent"] >= STOP:
                state["stopped"] = True; return
            if t["capture"] not in caps:
                caps[t["capture"]] = cap(t["capture"])
            d = caps[t["capture"]]  # local file read; quick
        content = W.strip(fmt, d["formats"].get(fmt))
        base = {"task_id": t["task_id"], "set": t["set"], "fact": t["fact"], "region": t.get("region"), "format": fmt, "rep": rep,
                "o200k_page": d["meta"].get(f"tok_{fmt}_o200k")}
        if not (content or "").strip():
            r = {"status": "empty_format"}
        else:
            user = (f"Below is {W.DESC[fmt]} of a web page ({t['url']}).\n\n<page>\n{content}\n</page>\n\n"
                    f"Question: {W.Q[t['fact']]}\nReply with JSON only: {{\"answer\": <string, or null if the page does not state it>}}")
            try:
                r = ask("deepseek", W.SYSTEM, user, 1024)
            except Exception as e:
                r = {"status": "client_error", "error": str(e)[:300]}
        rec = {**base, **r}
        with lock:
            state["spent"] += (rec.get("input_tokens") or 0) * PRICE_IN + (rec.get("output_tokens") or 0) * PRICE_OUT
            out.write(json.dumps(rec, ensure_ascii=False) + "\n"); out.flush()
    t0 = time.time()
    with ThreadPoolExecutor(12) as ex:
        list(ex.map(run, jobs))
    print(f"{len(jobs)} calls queued, spent ${state['spent']:.2f}, stopped={state['stopped']}, {time.time()-t0:.0f}s")


def score():
    tasks = {json.loads(l)["task_id"]: json.loads(l) for l in open("qa_tasks.jsonl")}
    res = [json.loads(l) for l in open("qa_answers.jsonl") if l.strip()]
    last = {}
    for r in res:
        last[(r["task_id"], r["format"], r["rep"])] = r
    rows = list(last.values())
    for r in rows:
        r["answer"] = S.parse_answer(r.get("text")) if r.get("status") == 200 else None
        r["correct"] = bool(r.get("status") == 200 and S.correct(r["fact"], tasks[r["task_id"]]["key"], r["answer"]))
    summ = {}
    for st in ("B", "A"):
        for fmt in FORMATS:
            rs = [r for r in rows if r["set"] == st and r["format"] == fmt]
            if not rs:
                continue
            tok = sum((r.get("input_tokens") or 0) + (r.get("output_tokens") or 0) for r in rs)
            ok = sum(r["correct"] for r in rs)
            summ[f"{st}|{fmt}"] = {"answers": len(rs), "correct": ok, "accuracy": round(ok / len(rs), 3),
                                   "tokens_per_correct": round(tok / ok) if ok else None,
                                   "by_fact": {f: round(sum(r["correct"] for r in rs if r["fact"] == f) / max(1, sum(1 for r in rs if r["fact"] == f)), 3)
                                               for f in ("price", "phone", "date")}}
    # consistency with The Reading Bill's DeepSeek answers on the same Set A questions (formats both runs share)
    old = C.defaultdict(list)
    try:
        import csv
        for x in csv.DictReader(open("layer_c_answers.csv")):
            if x["model"] == "deepseek":
                old[(x["task_id"], x["format"])].append(x["correct"] == "True")
    except FileNotFoundError:
        pass
    agree = {}
    for fmt in ("aria", "md_trafilatura"):
        pairs = [(r["correct"], sum(old[(r["task_id"], fmt)]) / len(old[(r["task_id"], fmt)]) >= 0.5)
                 for r in rows if r["set"] == "A" and r["format"] == fmt and old.get((r["task_id"], fmt))]
        if pairs:
            agree[fmt] = {"n": len(pairs), "agreement": round(sum(a == b for a, b in pairs) / len(pairs), 3),
                          "acc_now": round(sum(a for a, _ in pairs) / len(pairs), 3), "acc_then": round(sum(b for _, b in pairs) / len(pairs), 3)}
    spent = sum((r.get("input_tokens") or 0) * PRICE_IN + (r.get("output_tokens") or 0) * PRICE_OUT for r in res)
    out = {"summary": summ, "set_a_consistency": agree, "spent_usd": round(spent, 2), "calls": len(res),
           "questions": C.Counter(t["set"] + "|" + t["fact"] for t in tasks.values())}
    json.dump(out, open("qa_results.json", "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    {"keys": keys, "select": select, "prefetch": prefetch, "answer": answer, "score": score}[sys.argv[1]]()
