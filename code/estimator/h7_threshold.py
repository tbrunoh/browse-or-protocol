"""Study 1, H7 input: the page weight above which the protocol halves an agent's tokens on a one-step price lookup.

Same fit as H6 (browsing run tokens against home page weight, protocol mean), solved for browse = 2 x protocol.
Store bootstrap with 2,000 draws, as in H6. Also writes the Study 2 store list for the render calibration.
"""
import collections as C, json, random
import analyze_main as A

rows, tasks, ver, plan, t2 = A.load()
out = {}
for model in ("claude-haiku-5-5", "gpt-6-luna"):
    for task in ("t1", "t2"):
        axr = [r for r in rows if r["model"] == model and r["route"] == "ax" and r["task"] == task and r["store"] in plan]
        upr = [r for r in rows if r["model"] == model and r["route"] == "ucp" and r["task"] == task]
        if len(axr) < 10 or len(upr) < 10:
            continue
        def fit(ax, up):
            n = len(ax); mx = sum(p for p, _ in ax) / n; my = sum(t for _, t in ax) / n
            sxx = sum((p - mx) ** 2 for p, _ in ax)
            b = sum((p - mx) * (t - my) for p, t in ax) / sxx
            a = my - b * mx; mu = sum(up) / len(up)
            return a, b, mu, ((2 * mu - a) / b if b > 0 else float("inf"))
        ax = [(plan[r["store"]]["page_weight"], A.tokens(r)) for r in axr]
        up = [A.tokens(r) for r in upr]
        a, b, mu, T = fit(ax, up)
        stores = sorted({r["store"] for r in axr} | {r["store"] for r in upr})
        rnd = random.Random(A.SEED + 7); draws = []
        by_ax = C.defaultdict(list); by_up = C.defaultdict(list)
        for r, p in zip(axr, ax): by_ax[r["store"]].append(p)
        for r, u in zip(upr, up): by_up[r["store"]].append(u)
        for _ in range(A.B):
            ss = [rnd.choice(stores) for _ in stores]
            pa = [p for s in ss for p in by_ax[s]]; pu = [u for s in ss for u in by_up[s]]
            if len(pa) > 2 and pu:
                draws.append(fit(pa, pu)[3])
        ds = sorted(draws)
        out[f"{model}|{task}"] = {"a": a, "b": b, "protocol_mean": mu, "threshold": T, "n_ax": len(ax), "n_ucp": len(up),
                                  "ci95": [ds[int(0.025 * len(ds))], ds[int(0.975 * len(ds)) - 1]], "draws": draws}
        print(model, task, round(a), round(b, 3), round(mu), round(T), [round(x) for x in out[f"{model}|{task}"]["ci95"]])
json.dump(out, open("h7_threshold.json", "w"))
stores = [{"base": s["base"], "page_weight": s.get("page_weight"), "region": s.get("region")} for s in plan.values()]
json.dump(stores, open("s2_stores.json", "w"))
print(len(stores), "stores written")
