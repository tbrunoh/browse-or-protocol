import json
import analyze_main as A
rows, tasks, ver, plan, t2 = A.load()
A.grade_rows(rows, tasks, ver); A.grade_t2_rows(rows, t2)
out = {}
for reg in ("africa", "other"):
    sub = [r for r in rows if plan.get(r["store"], {}).get("region") == reg]
    for m in ("claude-haiku-5-5", "gpt-6-luna:flex"):
        h = A.h5(sub, m, "v2", task_set=A.ALL)
        out[f"{reg}|{m}"] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in h.items() if k in ("stores", "ratio", "completion_protocol", "completion_browse")} | {"ci95": [round(x, 3) for x in h.get("ci95", [])]}
print(json.dumps(out, separators=(",", ":")))
