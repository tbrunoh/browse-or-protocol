import json
import analyze_main as A
rows, tasks, ver, plan, t2 = A.load()
m = "claude-haiku-5-5"
ax = [[plan[r["store"]]["page_weight"], A.tokens(r)] for r in rows if r["model"] == m and r["route"] == "ax" and r["task"] == "t1" and r["store"] in plan and r.get("rep", 0) == 0]
print(json.dumps({"n": len(ax), "pts": ";".join(f"{p},{round(t/100)}" for p, t in sorted(ax))}, separators=(",", ":")))
