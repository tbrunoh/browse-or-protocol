"""Pilot analysis: coverage, tokens, cost, accuracy, run-to-run variation and the H5 ratio.

Writes pilot_summary.json and prints a readable report.
"""
import collections
import json
import random
import statistics as st
import sys

LOG = sys.argv[1] if len(sys.argv) > 1 else "pilot.jsonl"
rows = []
for l in open(LOG, errors="replace"):
    l = l.strip().strip("\x00")
    try:
        rows.append(json.loads(l))
    except json.JSONDecodeError:
        pass
runs = [r for r in rows if "task" in r and "prompt_total" in r]
tasks = [json.loads(l) for l in open(LOG.replace(".jsonl", "_tasks.jsonl")) if l.strip()]
out = {"rows": len(rows), "runs": len(runs)}

# coverage
built = collections.Counter(t["id"] for s in tasks for t in s["tasks"])
out["stores_finished"] = len(tasks)
out["tasks_built"] = dict(built)
out["task_build_failed"] = sum(1 for r in rows if r.get("outcome") == "task_build_failed")
route_blocked = collections.Counter(r["route"] for r in rows if r.get("outcome") == "route_blocked")
out["route_blocked"] = dict(route_blocked)
ucp_ok = {r["store"] for r in runs if r["route"] == "ucp"}
out["stores_with_protocol"] = len(ucp_ok)
blocked_steps = collections.Counter(r["route"] for r in runs if r.get("blocked"))
out["runs_with_blocked_step"] = dict(blocked_steps)
out["outcomes"] = {f"{k[0]}|{k[1]}|{k[2]}": v for k, v in
                   collections.Counter((r["model"], r["route"], r.get("outcome")) for r in rows if "task" in r).items()}

# per model and route
cells = collections.defaultdict(list)
for r in runs:
    cells[(r["model"], r["route"])].append(r)
table = []
for (m, rt), rs in sorted(cells.items()):
    graded = [r for r in rs if r.get("correct") is not None]
    correct = sum(1 for r in graded if r["correct"])
    toks = [r["prompt_total"] + r["output"] for r in rs]
    tg = sum(r["prompt_total"] + r["output"] for r in graded)
    table.append({
        "model": m, "route": rt, "runs": len(rs),
        "median_tokens": int(st.median(toks)), "mean_tokens": int(st.mean(toks)),
        "median_steps": st.median(r["steps"] for r in rs),
        "graded": len(graded), "correct": correct,
        "accuracy": round(correct / len(graded), 3) if graded else None,
        "tokens_per_correct": int(tg / correct) if correct else None,
        "cost_per_run": round(sum(r["cost"] for r in rs) / len(rs), 5),
        "cost_total": round(sum(r["cost"] for r in rs), 3),
        "share_over_100k_requests": round(sum(1 for r in rs for q in r["requests"] if q["prompt_total"] > 100_000)
                                          / max(1, sum(len(r["requests"]) for r in rs)), 3),
        "capped": sum(1 for r in rs if r.get("outcome") in ("run_token_cap", "run_time_cap")),
    })
out["by_model_route"] = table

# run-to-run variation (Haiku, three repeats per cell)
cv = []
by_cell = collections.defaultdict(list)
for r in runs:
    if r["model"] == "claude-haiku-5-5" and r["route"] in ("ax", "ucp"):
        by_cell[(r["store"], r["task"], r["route"])].append(r["prompt_total"] + r["output"])
for v in by_cell.values():
    if len(v) >= 2 and st.mean(v) > 0:
        cv.append(st.pstdev(v) / st.mean(v))
out["haiku_cells_with_repeats"] = len(cv)
out["median_within_cell_cv"] = round(st.median(cv), 3) if cv else None

# H5 paired ratio: protocol over accessibility tree, tokens per completed task, Haiku
pairs = collections.defaultdict(lambda: {"ax": [0, 0], "ucp": [0, 0]})
for r in runs:
    if r["model"] == "claude-haiku-5-5" and r["route"] in ("ax", "ucp") and r.get("correct") is not None:
        p = pairs[r["store"]][r["route"]]
        p[0] += r["prompt_total"] + r["output"]
        p[1] += 1 if r["correct"] else 0
stores = [s for s, p in pairs.items() if p["ax"][1] and p["ucp"][1]]


def ratio(sample):
    a = sum(pairs[s]["ucp"][0] for s in sample) / sum(pairs[s]["ucp"][1] for s in sample)
    b = sum(pairs[s]["ax"][0] for s in sample) / sum(pairs[s]["ax"][1] for s in sample)
    return a / b


if stores:
    rnd = random.Random(1)
    boots = sorted(ratio([rnd.choice(stores) for _ in stores]) for _ in range(2000))
    out["h5_ratio"] = {"stores": len(stores), "point": round(ratio(stores), 3),
                       "ci95": [round(boots[50], 3), round(boots[1949], 3)]}
try:
    out["ledger"] = json.load(open("ledger.json"))
except Exception:  # noqa: BLE001
    pass
json.dump(out, open("pilot_summary.json", "w"), indent=1)
print(json.dumps({k: v for k, v in out.items() if k not in ("by_model_route", "outcomes")}, indent=1))
print("model | route | runs | median tok | steps | acc | tok/correct | $/run | >100k req | capped")
for t in table:
    print(f"{t['model']} | {t['route']} | {t['runs']} | {t['median_tokens']:,} | {t['median_steps']} | "
          f"{t['accuracy']} | {t['tokens_per_correct']} | {t['cost_per_run']} | {t['share_over_100k_requests']} | {t['capped']}")
