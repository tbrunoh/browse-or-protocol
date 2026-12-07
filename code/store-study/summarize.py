"""Summarize a run log: outcomes, tokens and cost by model and route."""
import collections
import json
import statistics
import sys

rows, bad = [], 0
for l in open(sys.argv[1], errors="replace"):
    l = l.strip().strip("\x00")
    if not l:
        continue
    try:
        rows.append(json.loads(l))
    except json.JSONDecodeError:
        bad += 1
if bad:
    print(bad, "unreadable lines skipped")
print(len(rows), "rows")
out = collections.Counter((r.get("model"), r.get("route"), r.get("outcome")) for r in rows)
for k, v in sorted(out.items(), key=lambda kv: str(kv[0])):
    print(" ", k, v)
g = collections.defaultdict(list)
for r in rows:
    if "prompt_total" in r:
        g[(r["model"], r["route"])].append(r)
print("model | route | runs | median prompt tokens | median steps | correct | cost")
for (m, rt), rs in sorted(g.items()):
    pt = statistics.median(r["prompt_total"] for r in rs)
    st = statistics.median(r["steps"] for r in rs)
    graded = [r["correct"] for r in rs if r.get("correct") is not None]
    acc = f"{sum(graded)}/{len(graded)}" if graded else "-"
    print(f"{m} | {rt} | {len(rs)} | {pt:,.0f} | {st} | {acc} | ${sum(r['cost'] for r in rs):.3f}")
errs = [r for r in rows if r.get("outcome") in ("error", "route_blocked", "task_build_failed")]
for r in errs[:8]:
    print("ERR", r.get("model"), r.get("route"), r.get("task"), r.get("error"))
for r in rows[:40]:
    if r.get("blocked"):
        print("BLOCKED", r["route"], r["blocked"][:2])
try:
    print("ledger", json.load(open("ledger.json")))
except Exception:  # noqa: BLE001
    pass
