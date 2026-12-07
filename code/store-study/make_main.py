"""Draw the confirmatory store sample and write main_plan.json (seed fixed in advance).

Step 1 (candidates): python3 make_main.py candidates  -> candidates.json
  African candidates: every Shopify storefront the Chrome UX Report places in an African country
  (up to 200, drawn at random); others: 600 drawn at random within rank buckets. Pilot stores,
  gambling and adult hosts are excluded.
Step 2 (plan): python3 make_main.py plan  -> main_plan.json
  From candidates that pass the prescreen, draw about 300 stores (a quarter African where the
  pool allows) stratified by region, page weight tertile, catalogue size tertile and common
  against other themes, then assign the model and route jobs.
"""
import json
import random
import sys
from collections import defaultdict

SEED = 20261207
EXCLUDE = ("togel", "casino", "slot", "poker", "porn", "xxx", "escort")
N_STORES, N_AFRICA = 300, 75
HAIKU, GPT, DEEPSEEK = "claude-haiku-5-5", "gpt-6-luna:flex", "deepseek-v4.1-flash"
FABLE, NEON = "claude-fable-5-2", "gemini-4-neon"


def candidates():
    rnd = random.Random(SEED)
    pilot = {b.split("/")[2] for b in json.load(open("pilot_stores.json"))}
    africa = json.load(open("crux_africa.json"))
    rows = [r for r in json.load(open("stores_all.json"))
            if not any(w in r["host"] for w in EXCLUDE) and r["host"] not in pilot]
    seen, uniq = set(), []
    for r in rows:
        if r["host"] not in seen:
            seen.add(r["host"])
            uniq.append(r)
    afr = [r for r in uniq if r["page"].rstrip("/") in africa]
    rest = [r for r in uniq if r["page"].rstrip("/") not in africa]
    pick_a = rnd.sample(afr, min(200, len(afr)))
    buckets = defaultdict(list)
    for r in rest:
        buckets[r["rank"]].append(r)
    # equal draws per rank bucket, in random order within each bucket; a small bucket that runs
    # out passes its share to the others
    order = {k: rnd.sample(v, len(v)) for k, v in sorted(buckets.items())}
    pick_r = []
    while len(pick_r) < 600 and any(order.values()):
        for k in sorted(order):
            if order[k] and len(pick_r) < 600:
                pick_r.append(order[k].pop())
    out = ([{"base": f"https://{r['host']}/", "rank": r["rank"], "region": "africa",
             "countries": africa[r["page"].rstrip("/")]} for r in pick_a] +
           [{"base": f"https://{r['host']}/", "rank": r["rank"], "region": "other"} for r in pick_r])
    rnd.shuffle(out)
    json.dump(out, open("candidates.json", "w"), indent=0)
    print(len(afr), "African Shopify origins in CrUX;", len(pick_a), "African and", len(pick_r), "other candidates")


def tertile(vals, v):
    s = sorted(vals)
    return 0 if v <= s[len(s) // 3] else (1 if v <= s[2 * len(s) // 3] else 2)


def plan():
    rnd = random.Random(SEED + 1)
    ok = [json.loads(l) for l in open("prescreen.jsonl")]
    ok = [r for r in ok if r.get("ok")]
    pw = [r["page_weight"] for r in ok]
    cat = [r["catalogue"] for r in ok]
    themes = defaultdict(int)
    for r in ok:
        themes[r.get("theme")] += 1
    common = {t for t, _ in sorted(themes.items(), key=lambda kv: -kv[1])[:10] if t}
    cells = defaultdict(list)
    for r in ok:
        r["stratum"] = (r["region"], tertile(pw, r["page_weight"]), tertile(cat, r["catalogue"]),
                        "common" if r.get("theme") in common else "other")
        cells[r["stratum"]].append(r)
    picked = []
    for region, target in (("africa", N_AFRICA), ("other", None)):
        pool = [r for r in ok if r["region"] == region]
        if target is None:
            target = N_STORES - len(picked)
        target = min(target, len(pool))
        reg_cells = {k: v for k, v in cells.items() if k[0] == region}
        # proportional allocation by cell size, largest remainders
        quota = {k: target * len(v) / len(pool) for k, v in reg_cells.items()}
        alloc = {k: int(q) for k, q in quota.items()}
        for k in sorted(quota, key=lambda k: -(quota[k] - alloc[k]))[: target - sum(alloc.values())]:
            alloc[k] += 1
        for k, n in alloc.items():
            picked += rnd.sample(reg_cells[k], n)
    rnd.shuffle(picked)
    stores = []
    for i, r in enumerate(picked):
        jobs = [{"model": HAIKU, "route": "ax", "repeats": 1}, {"model": HAIKU, "route": "ucp", "repeats": 1},
                {"model": GPT, "route": "ax", "repeats": 1}, {"model": GPT, "route": "ucp", "repeats": 1}]
        if i % 10 == 0:  # 10% of stores: Claude Haiku 5.5 cells run twice
            jobs[0]["repeats"] = jobs[1]["repeats"] = 2
        if i < 50:  # served HTML on 50 stores
            jobs += [{"model": HAIKU, "route": "html", "repeats": 1}, {"model": GPT, "route": "html", "repeats": 1}]
        if 50 <= i < 100:  # DeepSeek V4.1 Flash on 50 stores
            jobs += [{"model": DEEPSEEK, "route": r2, "repeats": 1} for r2 in ("ax", "ucp")]
        if 100 <= i < 120:  # frontier check: one task per store, both routes
            jobs += [{"model": FABLE, "route": r2, "repeats": 1, "one_task": True} for r2 in ("ax", "ucp")]
        if 120 <= i < 140:
            jobs += [{"model": NEON, "route": r2, "repeats": 1, "one_task": True} for r2 in ("ax", "ucp")]
        stores.append({"base": r["base"], "rank": r["rank"], "region": r["region"], "countries": r.get("countries"),
                       "theme": r.get("theme"), "catalogue": r["catalogue"], "page_weight": r["page_weight"],
                       "stratum": list(r["stratum"]), "jobs": jobs})
    json.dump({"seed": SEED, "stores": stores}, open("main_plan.json", "w"), indent=1)
    n_af = sum(s["region"] == "africa" for s in stores)
    print(len(ok), "candidates passed;", len(stores), "stores drawn,", n_af, "African;", len(common), "common themes")


if __name__ == "__main__":
    {"candidates": candidates, "plan": plan}[sys.argv[1]]()
