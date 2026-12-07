"""Assemble the public release: no page text, no keys, no personal data."""
import json, os, shutil, glob, subprocess
H = os.path.expanduser("~"); R = f"{H}/release"; shutil.rmtree(R, ignore_errors=True)
S, E = f"{R}/data/store-study", f"{R}/data/estimator"
os.makedirs(S); os.makedirs(E)
st = f"{H}/study"
for f in ["main.jsonl", "main_tasks.jsonl", "main_verify.jsonl", "main_plan.json", "main_results.json", "report_stats.json",
          "pilot.jsonl", "pilot_tasks.jsonl", "pilot_plan.json", "pilot_summary.json", "prescreen.jsonl", "candidates.json"]:
    if os.path.exists(f"{st}/{f}"): shutil.copy(f"{st}/{f}", S)
keys = set()
with open(f"{S}/t2_grades.jsonl", "w") as out:
    for l in open(f"{st}/t2_grades.jsonl"):
        r = json.loads(l); keys |= set(r)
        r = {k: v for k, v in r.items() if k not in ("policy_text", "policy", "policy_body", "body", "text")}
        out.write(json.dumps(r, ensure_ascii=False) + "\n")
print("t2 keys", sorted(keys))
th = json.load(open(f"{st}/h7_threshold.json"))
json.dump({k: {kk: vv for kk, vv in v.items() if kk != "draws"} for k, v in th.items()}, open(f"{S}/h7_threshold.json", "w"), indent=1)
es = f"{H}/est6"
for f in ["fit_results.json", "h4_results.json", "h7_results.json", "h7_t2.json", "calib_anthropic.jsonl", "s2_calib.parquet",
          "train.parquet", "h4.csv"]:
    if os.path.exists(f"{es}/{f}"): shutil.copy(f"{es}/{f}", E)
for f in ["qa_tasks.jsonl", "qa_answers.jsonl", "qa_results.json"]:
    shutil.copy(f"{es}/qa/{f}", E)
shutil.copy(f"{es}/score/shop_roots_scored.parquet", E)
for f in glob.glob(f"{es}/oof_*.parquet"): shutil.copy(f, E)
subprocess.run(["bash", "-c", f"cd {R} && du -sh data/* && find data -type f | wc -l && tar czf ~/bop-data.tgz data && ls -la ~/bop-data.tgz"])
