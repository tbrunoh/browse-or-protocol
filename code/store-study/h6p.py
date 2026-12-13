"""Bootstrap failure fraction for H6: the share of resamples that miss the pass rule. It is not a p value calibrated under a null.

Usage: python3 h6p.py [task]  (t1, the price lookup, by default; t2 is the returns question)."""
import collections as C, json, random, sys
import analyze_main as A
rows, tasks, ver, plan, t2 = A.load()
model = "claude-haiku-5-5"
task = sys.argv[1] if len(sys.argv) > 1 else "t1"
ax_rows = [r for r in rows if r["model"] == model and r["route"] == "ax" and r["task"] == task and r["store"] in plan]
up_rows = [r for r in rows if r["model"] == model and r["route"] == "ucp" and r["task"] == task]
weights = sorted(plan[s]["page_weight"] for s in plan)
p5, p95 = weights[int(0.05 * len(weights))], weights[int(0.95 * len(weights)) - 1]
def fit(ax, up):
    n = len(ax); mx = sum(p for p, _ in ax) / n; my = sum(t for _, t in ax) / n
    sxx = sum((p - mx) ** 2 for p, _ in ax)
    b = sum((p - mx) * (t - my) for p, t in ax) / sxx if sxx else 0.0
    a = my - b * mx; mu = sum(up) / len(up)
    return a, b, mu, ((mu - a) / b if b > 0 else float("inf"))
stores = sorted({r["store"] for r in rows if r["task"] == task and r["model"] == model})
rnd = random.Random(A.SEED + 6)
fails = n = 0
for _ in range(A.B):
    cnt = C.Counter(rnd.choice(stores) for _ in stores)
    ax = [(plan[r["store"]]["page_weight"], A.tokens(r)) for r in ax_rows for _ in range(cnt[r["store"]])]
    up = [A.tokens(r) for r in up_rows for _ in range(cnt[r["store"]])]
    if len(ax) > 2 and up:
        a, b, mu, w = fit(ax, up)
        n += 1
        fails += not (a + b * p5 < mu and p5 <= w <= p95)
print(json.dumps({"task": task, "h6_p_one_sided": fails / n, "missed": fails, "draws": n, "holm_floor_7": 0.05 / 7}))
