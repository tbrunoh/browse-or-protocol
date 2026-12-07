"""Add the stricter grader's fields to every store, read after that store's runs.

For each such store: read the whole product feed (up to 2,500 products), the store currency and the
compare-at prices of the task products, and check that each cheapest-product answer is still the
cheapest in-stock item of its type in the whole catalogue. Data are read now, after the runs, so any
price that changed since the store's runs is flagged and that item is excluded from the stricter grade.
Writes OUT_verify.jsonl (one line per store; resumable).

Usage: python3 verify_past.py main_tasks.jsonl main_verify.jsonl
"""
import json
import os
import re
import subprocess
import sys
import time

import grade_v2 as G
import tasks as T
from routes import Robots


def main():
    src, out = sys.argv[1], sys.argv[2]
    watch = "--watch" in sys.argv  # keep running and verify stores as they finish (one credential call)
    jwk = json.loads(subprocess.run(["gcloud", "secrets", "versions", "access", "latest",
                                     "--secret=web-bot-auth-key"], capture_output=True, text=True,
                                    check=True).stdout)
    while True:
        n_src = verify_pass(src, out, jwk)
        if not watch or n_src >= 300:
            break
        time.sleep(300)


def verify_pass(src, out, jwk):
    done = set()
    if os.path.exists(out):
        done = {json.loads(l)["store"] for l in open(out) if l.strip()}
    lines = [l for l in open(src) if l.strip()]
    if len(lines) >= 300 and len(done) >= len(lines):
        return 300
    for line in lines:
        rec = json.loads(line)
        base = rec["store"]
        if base in done:
            continue
        res = {"store": base, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tasks": {}}
        try:
            robots = Robots(base)
            first = T._feed(base, jwk, robots)
            full, pages, complete = G._full_feed(base, jwk, robots, first)
            full = [p for p in full if p.get("variants")]
            by_title = {p["title"]: p for p in full}
            res.update(catalogue_size=len(full), catalogue_pages=pages, catalogue_complete=complete)
            handle = None
            for t in rec["tasks"]:
                if t["truth"] is None:
                    continue
                v = {}
                if t["id"] == "t1":
                    title = re.search(r'named "(.*)" on this store', t["prompt"]).group(1)
                    p = by_title.get(title)
                elif t["id"] == "t3":
                    p = by_title.get(t.get("name"))
                else:
                    title = re.search(r'of the product "(.*)", and report', t["prompt"]).group(1)
                    p = by_title.get(title)
                if p is None:
                    v["status"] = "product_gone"
                else:
                    handle = handle or p["handle"]
                    v["compare_at"] = G._compare_at(p)
                    if t["id"] == "t3":
                        m = re.search(r'of type "(.*)" that is in stock', t["prompt"])
                        if m:
                            match = lambda q, ty=m.group(1): q.get("product_type") == ty
                        else:
                            w = re.search(r'contains the word "(.*)", and give', t["prompt"]).group(1)
                            match = lambda q, w=w: w in set(re.findall(r"[A-Za-z]{4,}", q["title"].lower()))
                        lows = [x for x in (G._in_stock_low(q) for q in full if match(q)) if x is not None]
                        low_item = G._in_stock_low(p)
                        if low_item is None or abs(low_item - t["truth"][0]) >= 0.005:
                            v["status"] = "price_changed"
                        elif lows and t["truth"][0] > min(lows) + 1e-9:
                            v["status"] = "cheaper_item_in_full_catalogue"
                        else:
                            v["status"] = "ok"
                    else:
                        v["status"] = "ok"
                res["tasks"][t["id"]] = v
            res["currency"] = G._currency(base, jwk, robots, handle) if handle else None
        except Exception as e:  # noqa: BLE001
            res["error"] = f"{type(e).__name__}: {str(e)[:200]}"
        with open(out, "a") as f:
            f.write(json.dumps(res) + "\n")
        print(base, res.get("catalogue_size"), {k: v.get("status") for k, v in res["tasks"].items()}, flush=True)
    return len(lines) if len(lines) < 300 else 0


if __name__ == "__main__":
    main()
