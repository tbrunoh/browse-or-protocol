"""Re-price the pilot's Claude Haiku token logs at Claude Fable 5.2 rates, to size the frontier check.

Same tokenizer family; Fable may take a different number of steps, so this is an estimate.
"""
import json
import statistics as st

from prices import request_cost

rows = []
for l in open("pilot.jsonl", errors="replace"):
    try:
        rows.append(json.loads(l.strip().strip("\x00")))
    except json.JSONDecodeError:
        pass
for route in ("ax", "ucp"):
    costs = []
    for r in rows:
        if r.get("model") == "claude-haiku-5-5" and r.get("route") == route and "requests" in r:
            costs.append(sum(request_cost("claude-fable-5-2", q["input"], q["cached"], q["output"],
                                          q.get("cache_write", 0)) for q in r["requests"]))
    if costs:
        print(route, "runs", len(costs), "Fable 5.2 cost per run: median", round(st.median(costs), 3),
              "mean", round(st.mean(costs), 3))
