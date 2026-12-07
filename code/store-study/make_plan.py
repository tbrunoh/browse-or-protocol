"""Draw the 30 pilot stores and write pilot_plan.json.

Stratified by rank bucket, with African country-code domains sampled on purpose.
Pilot stores are recorded so the confirmatory sample can exclude them.
"""
import json
import random

AFRICAN_TLDS = {"za", "ng", "ke", "gh", "eg", "ma", "tz", "ug", "rw", "et", "sn", "ci", "cm",
                "dz", "tn", "zm", "zw", "bw", "na", "mu", "mz", "ao"}
SEED = 20261206

EXCLUDE = ("togel", "casino", "slot", "poker", "porn", "xxx", "escort")  # gambling and adult hosts
rows = [r for r in json.load(open("stores_all.json")) if not any(w in r["host"] for w in EXCLUDE)]
rnd = random.Random(SEED)
afr = [r for r in rows if r["tld"] in AFRICAN_TLDS]
rest = [r for r in rows if r["tld"] not in AFRICAN_TLDS]
buckets = {}
for r in rest:
    buckets.setdefault(r["rank"], []).append(r)
pick = rnd.sample(afr, min(6, len(afr)))
ranks = sorted(buckets)
while len(pick) < 30:
    b = ranks[len(pick) % len(ranks)]
    cand = rnd.choice(buckets[b])
    if cand not in pick:
        pick.append(cand)

haiku = [{"model": "claude-haiku-5-5", "route": "ax", "repeats": 3},
         {"model": "claude-haiku-5-5", "route": "ucp", "repeats": 3}]
html = [{"model": "claude-haiku-5-5", "route": "html", "repeats": 1}]  # served HTML on 10 stores only
gpt = [{"model": "gpt-6-luna:flex", "route": r, "repeats": 1} for r in ("ax", "ucp", "html")]
smoke = [{"model": "gemini-4-neon", "route": "ucp", "repeats": 1},
         {"model": "deepseek-v4.1-flash", "route": "ucp", "repeats": 1}]

stores = []
for i, r in enumerate(pick):
    jobs = list(haiku)
    if i < 10:
        jobs += gpt + html
    if i < 2:
        jobs += smoke
    stores.append({"base": f"https://{r['host']}/", "rank": r["rank"], "tld": r["tld"], "jobs": jobs})
json.dump({"seed": SEED, "stores": stores}, open("pilot_plan.json", "w"), indent=1)
json.dump([s["base"] for s in stores], open("pilot_stores.json", "w"))
print(len(stores), "pilot stores;", sum(s["tld"] in AFRICAN_TLDS for s in stores), "African TLDs")
for s in stores:
    print(s["rank"], s["base"])
