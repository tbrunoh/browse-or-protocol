"""Descriptive and exploratory figures for the Study 2 report. Reads the same files as analyze_main.py.

Confirmatory results stay in main_results.json; everything here is labelled exploratory or descriptive.
Writes report_stats.json.
"""
import collections as C
import json
import random
import statistics as S

import analyze_main as A

B = 2000


def per_correct(rows, model, a, b, task_set, metric, grader="v2", seed=A.SEED):
    per = C.defaultdict(lambda: {a: [0.0, 0, 0], b: [0.0, 0, 0]})
    for r in rows:
        if r["model"] != model or r["route"] not in (a, b) or r["task"] not in task_set:
            continue
        if r.get(grader) == "excluded":
            continue
        c = per[r["store"]][r["route"]]
        c[0] += A.tokens(r) if metric == "tokens" else (r.get("cost") or 0.0)
        c[1] += r.get(grader) is True
        c[2] += 1
    stores = [s for s, v in per.items() if v[a][1] > 0 and v[b][1] > 0]
    if len(stores) < 5:
        return {"stores": len(stores)}

    def stat(ss):
        ta = sum(per[s][a][0] for s in ss); ca = sum(per[s][a][1] for s in ss)
        tb = sum(per[s][b][0] for s in ss); cb = sum(per[s][b][1] for s in ss)
        return (ta / ca) / (tb / cb)

    rnd = random.Random(seed)
    boots = sorted(stat([rnd.choice(stores) for _ in stores]) for _ in range(B))
    ca = sum(per[s][a][1] for s in stores); na = sum(per[s][a][2] for s in stores)
    cb = sum(per[s][b][1] for s in stores); nb = sum(per[s][b][2] for s in stores)
    return {"stores": len(stores), "ratio": round(stat(stores), 3),
            "ci95": [round(boots[int(0.025 * B)], 3), round(boots[int(0.975 * B) - 1], 3)],
            "per_correct_a": round(sum(per[s][a][0] for s in stores) / ca, 4),
            "per_correct_b": round(sum(per[s][b][0] for s in stores) / cb, 4),
            "completion_a": round(ca / na, 3), "completion_b": round(cb / nb, 3), "runs_a": na, "runs_b": nb}


def med(v):
    return S.median(v) if v else None


def dist(vals):
    vals = sorted(vals)
    n = len(vals)
    if not n:
        return {}
    top = vals[int(0.95 * n):]
    return {"n": n, "median": S.median(vals), "mean": round(sum(vals) / n), "p90": vals[int(0.9 * n)],
            "p99": vals[min(n - 1, int(0.99 * n))], "top5pct_share": round(sum(top) / sum(vals), 3)}


def main():
    rows, tasks, ver, plan, t2 = A.load()
    A.grade_rows(rows, tasks, ver)
    A.grade_t2_rows(rows, t2)
    first = [r for r in rows if r.get("rep", 0) == 0]
    out = {}

    # funnel
    cands = json.load(open("candidates.json"))
    pre = [json.loads(l) for l in open("prescreen.jsonl") if l.strip()]
    pre_ok = [p for p in pre if p.get("page_weight") is not None and p.get("ok", True)]
    yield_ = C.Counter(t for s in tasks.values() for t in s)
    out["funnel"] = {"candidates": len(cands),
                     "candidates_by_region": dict(C.Counter(c["region"] for c in cands)),
                     "prescreened": len(pre), "prescreen_keys": sorted(pre[0].keys()) if pre else [],
                     "plan_stores": len(plan), "plan_by_region": dict(C.Counter(p["region"] for p in plan.values())),
                     "stores_with_any_task": sum(1 for s in tasks.values() if s),
                     "task_yield": dict(yield_)}

    # per-task and dollar ratios, protocol over accessibility tree
    for model in ("claude-haiku-5-5", "gpt-6-luna:flex"):
        m = out.setdefault(model, {})
        for t in ("t1", "t2", "t3", "t4"):
            m[f"tokens_{t}"] = per_correct(rows, model, "ucp", "ax", {t}, "tokens")
        m["tokens_all"] = per_correct(rows, model, "ucp", "ax", A.ALL, "tokens")
        m["dollars_all"] = per_correct(rows, model, "ucp", "ax", A.ALL, "cost")
        m["tokens_all_first_runs"] = per_correct(first, model, "ucp", "ax", A.ALL, "tokens")
        m["html_over_ax_tokens_all"] = per_correct(rows, model, "html", "ax", A.ALL, "tokens")
        m["html_over_ax_dollars_all"] = per_correct(rows, model, "html", "ax", A.ALL, "cost")
        for d in ("ax", "ucp", "html"):
            rs = [r for r in first if r["model"] == model and r["route"] == d]
            m[f"dist_{d}"] = dist([A.tokens(r) for r in rs])
            m[f"steps_{d}"] = med([r.get("steps", 0) for r in rs])
            m[f"wall_{d}"] = med([r.get("wall_s") for r in rs if r.get("wall_s")])
            m[f"tooldefs_{d}"] = med([r.get("tool_defs_chars") for r in rs if r.get("tool_defs_chars")])
            m[f"outcomes_{d}"] = dict(C.Counter(r.get("outcome") for r in rs))
        # where do protocol tokens go: share of protocol tokens from capped runs
        up = [r for r in first if r["model"] == model and r["route"] == "ucp"]
        tot = sum(A.tokens(r) for r in up) or 1
        m["ucp_capped_token_share"] = round(sum(A.tokens(r) for r in up if r.get("outcome") in ("run_token_cap", "run_time_cap")) / tot, 3)
        m["ucp_over100k_runs"] = sum(any((q.get("prompt_total") or 0) > 100_000 for q in r.get("requests", [])) for r in up)

    # repeat stability (Claude Haiku 5.5 cells run more than once)
    cells = C.defaultdict(list)
    for r in rows:
        if r["model"] == "claude-haiku-5-5":
            cells[(r["store"], r["task"], r["route"])].append(r)
    cvs, agree = [], []
    for v in cells.values():
        if len(v) > 1:
            toks = [A.tokens(r) for r in v]
            mu = sum(toks) / len(toks)
            if mu:
                cvs.append(S.pstdev(toks) / mu)
            gs = [r.get("v2") for r in v if r.get("v2") in (True, False)]
            if len(gs) > 1:
                agree.append(len(set(gs)) == 1)
    out["repeats_haiku"] = {"cells": len(cvs), "median_cv": round(S.median(cvs), 4) if cvs else None,
                            "grade_agreement": round(sum(agree) / len(agree), 3) if agree else None}

    # H6 in dollars (exploratory): fit t1 browsing cost on page weight, crossover with mean protocol cost
    model = "claude-haiku-5-5"
    ax = [(plan[r["store"]]["page_weight"], r.get("cost") or 0) for r in rows
          if r["model"] == model and r["route"] == "ax" and r["task"] == "t1" and r["store"] in plan]
    up = [r.get("cost") or 0 for r in rows if r["model"] == model and r["route"] == "ucp" and r["task"] == "t1"]
    n = len(ax); mx = sum(p for p, _ in ax) / n; my = sum(c for _, c in ax) / n
    b = sum((p - mx) * (c - my) for p, c in ax) / sum((p - mx) ** 2 for p, _ in ax)
    a = my - b * mx; mu = sum(up) / len(up)
    out["h6_dollars_exploratory"] = {"a": a, "b": b, "protocol_mean_cost": mu,
                                     "crossover": (mu - a) / b if b > 0 else None}

    # exploratory: share of measured store home pages below the token crossover, by region
    res = json.load(open("main_results.json"))
    cross = res["h6|v2"]["crossover"]; lo, hi = res["h6|v2"]["ci95"]
    share = {}
    for name, pool in (("prescreened", pre_ok), ("plan", list(plan.values()))):
        for reg in ("africa", "other"):
            pw = [p["page_weight"] for p in pool if p.get("region") == reg and p.get("page_weight")]
            if pw:
                share[f"{name}|{reg}"] = {"n": len(pw), "median_pw": S.median(pw),
                                          "below_cross": round(sum(x < cross for x in pw) / len(pw), 3),
                                          "below_lo": round(sum(x < lo for x in pw) / len(pw), 3),
                                          "below_hi": round(sum(x < hi for x in pw) / len(pw), 3)}
    out["below_crossover_by_region"] = share
    out["page_weight_all_plan"] = {"median": S.median(p["page_weight"] for p in plan.values())}

    json.dump(out, open("report_stats.json", "w"), indent=1, default=str)
    print(json.dumps(out, separators=(",", ":"), default=str))


if __name__ == "__main__":
    main()
