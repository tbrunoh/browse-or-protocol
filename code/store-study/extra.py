"""Extra figures requested by the audit. Descriptive or sensitivity; confirmatory results are unchanged."""
import collections as C, json, random, statistics as S
import analyze_main as A
rows, tasks, ver, plan, t2 = A.load()
A.grade_rows(rows, tasks, ver); A.grade_t2_rows(rows, t2)
first = [r for r in rows if r.get("rep", 0) == 0]
out = {}
weights = sorted(plan[s]["page_weight"] for s in plan)
p5, p95 = weights[int(0.05 * len(weights))], weights[int(0.95 * len(weights)) - 1]

def fit(ax, up):
    n = len(ax); mx = sum(p for p, _ in ax) / n; my = sum(t for _, t in ax) / n
    sxx = sum((p - mx) ** 2 for p, _ in ax)
    b = sum((p - mx) * (t - my) for p, t in ax) / sxx if sxx else 0.0
    a = my - b * mx; mu = sum(up) / len(up)
    return a, b, mu, ((mu - a) / b if b > 0 else float("inf"))

def crossover(task, metric, model="claude-haiku-5-5"):
    val = (lambda r: A.tokens(r)) if metric == "tokens" else (lambda r: r.get("cost") or 0.0)
    axr = [r for r in rows if r["model"] == model and r["route"] == "ax" and r["task"] == task and r["store"] in plan]
    upr = [r for r in rows if r["model"] == model and r["route"] == "ucp" and r["task"] == task]
    a, b, mu, w = fit([(plan[r["store"]]["page_weight"], val(r)) for r in axr], [val(r) for r in upr])
    stores = sorted({r["store"] for r in axr})
    rnd = random.Random(A.SEED + 6); boots = []; fails = 0
    for _ in range(A.B):
        cnt = C.Counter(rnd.choice(stores) for _ in stores)
        ax = [(plan[r["store"]]["page_weight"], val(r)) for r in axr for _ in range(cnt[r["store"]])]
        up = [val(r) for r in upr for _ in range(cnt[r["store"]])]
        if len(ax) > 2 and up:
            aa, bb, mm, ww = fit(ax, up); boots.append(ww)
            fails += not (aa + bb * p5 < mm and p5 <= ww <= p95)
    boots.sort(); n = len(boots)
    return {"a": a, "b": b, "protocol_mean": mu, "crossover": w, "browse_at_p5": a + b * p5,
            "ci95": [boots[int(0.025 * n)], boots[int(0.975 * n) - 1]], "p_fail": fails / n, "p5": p5, "p95": p95,
            "stores": len(stores)}

out["h6_t2_tokens"] = crossover("t2", "tokens")
out["h6_t1_dollars"] = crossover("t1", "cost")

# all sampled stores, all assigned tasks, first runs
cov = {}
for m in ("claude-haiku-5-5", "gpt-6-luna:flex", "deepseek-v4.1-flash", "claude-fable-5-2", "gemini-4-neon"):
    for d in ("ax", "ucp", "html"):
        rs = [r for r in first if r["model"] == m and r["route"] == d]
        if rs:
            cov[f"{m}|{d}"] = {"runs": len(rs), "stores": len({r["store"] for r in rs}),
                               "answered": sum(str(r.get("outcome", "")).startswith("answered") for r in rs),
                               "gradable": sum(r.get("v2") in (True, False) for r in rs),
                               "correct": sum(r.get("v2") is True for r in rs),
                               "blocked": sum(bool(r.get("blocked")) or r.get("outcome") == "route_blocked" for r in rs)}
out["all_stores_first_runs"] = cov

# stricter grade exclusions as items (store, task)
ex = C.Counter(); items = C.Counter()
for s, tt in tasks.items():
    for tid, t in tt.items():
        if t["truth"] is None:
            continue
        items[tid] += 1
        if A.v2_task(t, ver.get(s)) is None:
            ex[tid] += 1
out["v2_excluded_items"] = dict(ex); out["price_items"] = dict(items)

# sensitivity: drop runs that met a blocked step
def h5_sub(sub, m, label):
    h = A.h5(sub, m, "v2", task_set=A.ALL)
    return {"stores": h.get("stores"), "ratio": h.get("ratio"), "ci95": h.get("ci95")}
noblock = [r for r in rows if not (r.get("blocked") or r.get("outcome") == "route_blocked")]
for m in ("claude-haiku-5-5", "gpt-6-luna:flex"):
    out[f"sens_noblocked|{m}"] = h5_sub(noblock, m, "noblock")
    # all stores, not only those where both routes answered: pooled ratio, no restriction
    tk = C.Counter(); cr = C.Counter()
    for r in rows:
        if r["model"] == m and r["route"] in ("ax", "ucp") and r["task"] in A.ALL and r.get("v2") != "excluded":
            tk[r["route"]] += A.tokens(r); cr[r["route"]] += r.get("v2") is True
    out[f"sens_allstores|{m}"] = {"ratio": (tk["ucp"] / cr["ucp"]) / (tk["ax"] / cr["ax"]), "correct_ucp": cr["ucp"], "correct_ax": cr["ax"]}

# regional completion counts (paired subset as in h5)
for reg in ("africa", "other"):
    for m in ("claude-haiku-5-5", "gpt-6-luna:flex"):
        per = C.defaultdict(lambda: {"ax": [0, 0], "ucp": [0, 0]})
        for r in rows:
            if plan.get(r["store"], {}).get("region") != reg or r["model"] != m or r["route"] not in ("ax", "ucp") or r["task"] not in A.ALL or r.get("v2") == "excluded":
                continue
            per[r["store"]][r["route"]][0] += r.get("v2") is True; per[r["store"]][r["route"]][1] += 1
        ss = [s for s, v in per.items() if v["ax"][0] > 0 and v["ucp"][0] > 0]
        out[f"region_counts|{reg}|{m}"] = {d: [sum(per[s][d][0] for s in ss), sum(per[s][d][1] for s in ss)] for d in ("ax", "ucp")}

out["policy_status"] = dict(C.Counter(rec.get("policy_status") for rec in t2.values()))
out["deepseek_stores_with_runs"] = len({r["store"] for r in rows if r["model"] == "deepseek-v4.1-flash"})
pl = json.load(open("main_plan.json"))["stores"]
neon = [s["base"] for i, s in enumerate(pl) if 120 <= i < 140]
out["neon_planned_stores_without_tasks"] = sum(1 for b in neon if not tasks.get(b))
fab = [s["base"] for i, s in enumerate(pl) if 100 <= i < 120]
out["fable_planned_stores_without_tasks"] = sum(1 for b in fab if not tasks.get(b))
out["html_stores_with_runs"] = len({r["store"] for r in rows if r["route"] == "html"})
print(json.dumps(out, separators=(",", ":"), default=str))
