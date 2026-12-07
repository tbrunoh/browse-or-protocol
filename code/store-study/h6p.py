"""Bootstrap p value for H6 (share of draws where the pass line fails), and first-run H5 for Luna check."""
import collections as C, json, random
import analyze_main as A
rows, tasks, ver, plan, t2 = A.load()
model = "claude-haiku-5-5"
ax_rows = [r for r in rows if r["model"] == model and r["route"] == "ax" and r["task"] == "t1" and r["store"] in plan]
up_rows = [r for r in rows if r["model"] == model and r["route"] == "ucp" and r["task"] == "t1"]
weights = sorted(plan[s]["page_weight"] for s in plan)
p5, p95 = weights[int(0.05 * len(weights))], weights[int(0.95 * len(weights)) - 1]
def fit(ax, up):
    n = len(ax); mx = sum(p for p, _ in ax) / n; my = sum(t for _, t in ax) / n
    sxx = sum((p - mx) ** 2 for p, _ in ax)
    b = sum((p - mx) * (t - my) for p, t in ax) / sxx if sxx else 0.0
    a = my - b * mx; mu = sum(up) / len(up)
    return a, b, mu, ((mu - a) / b if b > 0 else float("inf"))
stores = sorted({r["store"] for r in rows if r["task"] == "t1" and r["model"] == model})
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
print(json.dumps({"h6_p_one_sided": fails / n, "draws": n, "holm_floor_7": 0.05 / 7}))
