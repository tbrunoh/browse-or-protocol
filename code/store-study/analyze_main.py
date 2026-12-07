"""Confirmatory analysis for Study 2 (OSF 3hnbe, with the update of 6 December 2026).

Run only after all 300 stores are run and verified. Reads main.jsonl (runs), main_tasks.jsonl
(ground truth fixed before each store's runs), main_verify.jsonl (fields for the stricter grader)
and main_plan.json (page weight, region). Writes main_results.json.

Price tasks (t1, t3, t4) are graded now under both graders. The returns policy task (t2) waits for
the two blinded graders, so H5 is reported on price tasks here and again with t2 once it is graded.
"""
import collections as C
import json
import random
import statistics as S

import grade_v2 as G
import tasks as T

B = 2000
SEED = 20261206
PRICE = {"t1", "t3", "t4"}
ALL = {"t1", "t2", "t3", "t4"}
GRADERS = ("claude-sonnet-5-5", "gpt-5.6-terra")


def load():
    rows = []
    for line in open("main.jsonl"):
        line = line.replace("\x00", "")  # a machine restart left null bytes before one record
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "task" in r:
            rows.append(r)
    tasks = {}
    for line in open("main_tasks.jsonl"):
        rec = json.loads(line)
        tasks[rec["store"]] = {t["id"]: t for t in rec["tasks"]}
    ver = {}
    for line in open("main_verify.jsonl"):
        rec = json.loads(line)
        ver[rec["store"]] = rec
    plan = {s["base"]: s for s in json.load(open("main_plan.json"))["stores"]}
    t2 = {}
    try:
        for line in open("t2_grades.jsonl"):
            rec = json.loads(line)
            t2[rec["store"]] = rec
    except FileNotFoundError:
        pass
    return rows, tasks, ver, plan, t2


def t2_verdicts(rec, answer):
    """Both graders' verdicts on one t2 answer, or None when the store or answer is not gradable."""
    if not rec or rec.get("policy_status") != "ok" or "grades" not in rec:
        return None
    lab = {v: k for k, v in rec["answers"].items()}.get((answer or "").strip())
    if lab is None:
        return None
    out = []
    for g in GRADERS:
        gr = rec["grades"].get(g, {})
        v = (gr.get("verdicts") or {}).get(lab)
        if gr.get("error") or v not in ("correct", "incorrect"):
            return None
        out.append(v == "correct")
    return out


def grade_t2_rows(rows, t2):
    """Registered rule: correct only when both graders say correct. Either reading kept as a sensitivity."""
    stats = C.Counter()
    for r in rows:
        if r["task"] != "t2":
            continue
        v = t2_verdicts(t2.get(r["store"]), r.get("answer"))
        if v is None:
            r["v1"] = r["v2"] = "excluded"
            r["t2_either"] = "excluded"
            stats["excluded"] += 1
            continue
        r["v1"] = r["v2"] = all(v)
        r["t2_either"] = any(v)
        stats["graded"] += 1
        stats["agree"] += v[0] == v[1]
        stats["both_correct"] += all(v)
        stats["a_correct"] += v[0]
        stats["b_correct"] += v[1]
    for r in rows:
        r["t2_either_or_v2"] = r["t2_either"] if r["task"] == "t2" else r["v2"]
    n = stats["graded"]
    if n:
        po = stats["agree"] / n
        pa, pb = stats["a_correct"] / n, stats["b_correct"] / n
        pe = pa * pb + (1 - pa) * (1 - pb)
        stats["kappa"] = round((po - pe) / (1 - pe), 4) if pe < 1 else 1.0
    return dict(stats)


def v2_task(task, v):
    """The task with the stricter grader's fields, or None when the item is excluded from it."""
    if v is None or v.get("error"):
        return None
    tv = (v.get("tasks") or {}).get(task["id"])
    if not tv or tv.get("status") != "ok":
        return None
    if task["id"] == "t3" and not v.get("catalogue_complete", False):
        return None  # cheapest-product answer cannot be checked against the whole catalogue
    return dict(task, currency=v.get("currency"), compare_at=tv.get("compare_at", []))


def tokens(r):
    return sum(r.get(k, 0) or 0 for k in ("input", "cached", "cache_write", "output"))


def grade_rows(rows, tasks, ver):
    excluded = C.Counter()
    for r in rows:
        t = tasks.get(r["store"], {}).get(r["task"])
        r["v1"] = T.grade(t, r.get("answer")) if t else None
        if t is None or t["truth"] is None:
            r["v2"] = None
            continue
        t2 = v2_task(t, ver.get(r["store"]))
        if t2 is None:
            r["v2"] = "excluded"
            excluded[r["task"]] += 1
        else:
            r["v2"] = G.grade_v2(t2, r.get("answer"))
    return excluded


def t2_completion(rows):
    out = {}
    for m in ("claude-haiku-5-5", "gpt-6-luna:flex", "deepseek-v4.1-flash", "claude-fable-5-2", "gemini-4-neon"):
        for d in ("ax", "ucp", "html"):
            rs = [r for r in rows if r["model"] == m and r["route"] == d and r["task"] == "t2"
                  and r.get("v2") in (True, False)]
            if rs:
                out[f"{m}|{d}"] = {"graded": len(rs), "correct_both": sum(r["v2"] is True for r in rs),
                                   "correct_either": sum(r["t2_either"] is True for r in rs)}
    return out


def coverage(rows):
    out = {}
    by = C.defaultdict(list)
    for r in rows:
        by[(r["model"], r["route"])].append(r)
    for (m, d), rs in sorted(by.items()):
        price = [r for r in rs if r["task"] in PRICE]
        out[f"{m}|{d}"] = {
            "runs": len(rs),
            "answered": sum(str(r.get("outcome", "")).startswith("answered") for r in rs),
            "blocked": sum(bool(r.get("blocked")) or r.get("outcome") == "route_blocked" for r in rs),
            "capped": sum(r.get("outcome") in ("run_token_cap", "run_time_cap") for r in rs),
            "errors": sum(r.get("outcome") == "error" for r in rs),
            "price_runs": len(price),
            "correct_v1": sum(r["v1"] is True for r in price),
            "correct_v2": sum(r["v2"] is True for r in price),
            "v2_gradable": sum(r["v2"] in (True, False) for r in price),
            "median_tokens": S.median([tokens(r) for r in rs]) if rs else None,
            "median_cost": S.median([r.get("cost", 0) for r in rs]) if rs else None,
        }
    return out


def h5(rows, model, grader, a="ucp", b="ax", task_set=PRICE):
    """Paired ratio of tokens per completed task, protocol over browsing, pooled over stores."""
    per = C.defaultdict(lambda: {a: [0, 0, 0], b: [0, 0, 0]})  # tokens, completed, attempted
    for r in rows:
        if r["model"] != model or r["route"] not in (a, b) or r["task"] not in task_set:
            continue
        if r.get(grader) == "excluded":
            continue
        c = per[r["store"]][r["route"]]
        c[0] += tokens(r)
        c[1] += r[grader] is True
        c[2] += 1
    stores = [s for s, v in per.items() if v[a][1] > 0 and v[b][1] > 0]

    def stat(ss):
        ta = sum(per[s][a][0] for s in ss); ca = sum(per[s][a][1] for s in ss)
        tb = sum(per[s][b][0] for s in ss); cb = sum(per[s][b][1] for s in ss)
        return (ta / ca) / (tb / cb)

    if len(stores) < 5:
        return {"stores": len(stores), "note": "too few stores"}
    rnd = random.Random(SEED)
    boots = sorted(stat([rnd.choice(stores) for _ in stores]) for _ in range(B))
    lo, hi = boots[int(0.025 * B)], boots[int(0.975 * B) - 1]
    comp_a = sum(per[s][a][1] for s in stores) / max(1, sum(per[s][a][2] for s in stores))
    comp_b = sum(per[s][b][1] for s in stores) / max(1, sum(per[s][b][2] for s in stores))
    p_one = sum(x > 0.5 for x in boots) / B  # one-sided: H0 ratio above 0.5
    all_stores = list(per)
    return {"stores": len(stores), "stores_any": len(all_stores), "ratio": stat(stores), "ci95": [lo, hi],
            "completion_protocol": comp_a, "completion_browse": comp_b, "p_one_sided": p_one,
            "pass": hi <= 0.5 and (comp_a - comp_b) >= -0.05}


def h6(rows, plan, model="claude-haiku-5-5", grader="v2"):
    """One-step lookups (t1): browsing run tokens against page weight; crossover with the protocol mean."""
    ax = [(plan[r["store"]]["page_weight"], tokens(r)) for r in rows
          if r["model"] == model and r["route"] == "ax" and r["task"] == "t1" and r["store"] in plan]
    up = [(r["store"], tokens(r)) for r in rows if r["model"] == model and r["route"] == "ucp" and r["task"] == "t1"]
    if len(ax) < 10 or len(up) < 10:
        return {"note": "too few runs"}
    weights = sorted(plan[s]["page_weight"] for s in plan)
    p5, p95 = weights[int(0.05 * len(weights))], weights[int(0.95 * len(weights)) - 1]

    def fit(pts, ups):
        n = len(pts); mx = sum(p[0] for p in pts) / n; my = sum(p[1] for p in pts) / n
        sxx = sum((p[0] - mx) ** 2 for p in pts)
        b = sum((p[0] - mx) * (p[1] - my) for p in pts) / sxx if sxx else 0.0
        a = my - b * mx
        mu = sum(u[1] for u in ups) / len(ups)
        w = (mu - a) / b if b > 0 else float("inf")
        return a, b, mu, w

    a, b, mu, w = fit(ax, up)
    stores = sorted({r["store"] for r in rows if r["task"] == "t1" and r["model"] == model})
    rnd = random.Random(SEED + 6)
    boots = []
    for _ in range(B):
        ss = [rnd.choice(stores) for _ in stores]
        cnt = C.Counter(ss)
        pa = [p for r, p in zip([r for r in rows if r["model"] == model and r["route"] == "ax" and r["task"] == "t1"
                                 and r["store"] in plan], ax) for _ in range(cnt[r["store"]])]
        pu = [u for u in up for _ in range(cnt[u[0]])]
        if len(pa) > 2 and pu:
            boots.append(fit(pa, pu)[3])
    boots.sort()
    lo, hi = boots[int(0.025 * len(boots))], boots[int(0.975 * len(boots)) - 1]
    browse_at_p5 = a + b * p5
    return {"a": a, "b": b, "protocol_mean": mu, "crossover": w, "ci95": [lo, hi], "p5": p5, "p95": p95,
            "browse_at_p5": browse_at_p5,
            "pass": browse_at_p5 < mu and p5 <= lo and hi <= p95}


def frontier(rows, grader="v2"):
    tok = C.defaultdict(dict)
    for r in rows:
        tok[(r["store"], r["task"], r["model"])][r["route"]] = tok[(r["store"], r["task"], r["model"])].get(r["route"], 0) + tokens(r)
    out = {}
    for fm in ("claude-fable-5-2", "gemini-4-neon"):
        agree = n = 0
        for (s, t, m), v in tok.items():
            if m != fm or not {"ax", "ucp"} <= set(v):
                continue
            h = tok.get((s, t, "claude-haiku-5-5"), {})
            if not {"ax", "ucp"} <= set(h):
                continue
            n += 1
            agree += (v["ucp"] < v["ax"]) == (h["ucp"] < h["ax"])
        out[fm] = {"pairs": n, "sign_agrees": agree}
    return out


def main():
    rows, tasks, ver, plan, t2 = load()
    excluded = grade_rows(rows, tasks, ver)
    t2_stats = grade_t2_rows(rows, t2) if t2 else {"note": "t2 not graded yet"}
    res = {"rows": len(rows), "stores_with_tasks": len(tasks), "v2_excluded_runs": dict(excluded),
           "coverage": coverage(rows)}
    for model in ("claude-haiku-5-5", "gpt-6-luna:flex", "deepseek-v4.1-flash"):
        for g in ("v2", "v1"):
            res[f"h5|{model}|{g}"] = h5(rows, model, g)
    for g in ("v2", "v1"):
        res[f"h6|{g}"] = h6(rows, plan, grader=g)
    res["frontier"] = frontier(rows)
    res["t2_grading"] = t2_stats
    if t2:
        for model in ("claude-haiku-5-5", "gpt-6-luna:flex", "deepseek-v4.1-flash"):
            res[f"h5all|{model}|v2"] = h5(rows, model, "v2", task_set=ALL)
            res[f"h5all|{model}|either"] = h5(rows, model, "t2_either_or_v2", task_set=ALL)
        res["t2_completion"] = t2_completion(rows)
    by_region = {}
    for reg in ("africa", "other"):
        sub = [r for r in rows if plan.get(r["store"], {}).get("region") == reg]
        by_region[reg] = h5(sub, "claude-haiku-5-5", "v2")
    res["h5_by_region_haiku_v2"] = by_region
    json.dump(res, open("main_results.json", "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in res.items() if k != "coverage"}, indent=1, default=str)[:4000])


if __name__ == "__main__":
    main()
