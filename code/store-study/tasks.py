"""Build the four read-only tasks for a store, with ground truth fixed before any run.

Ground truth comes from two sources: the store's public product feed and the price shown
on the product page (structured data). Items where the two disagree are dropped.
"""
import json
import re

from routes import Blocked, Robots, signed_get


def _feed(base, jwk, robots):
    url = base.rstrip("/") + "/products.json?limit=250"
    if not robots.allowed(url):
        raise Blocked("robots.txt disallows the product feed")
    st, body, _ = signed_get(jwk, url)
    if st != 200:
        raise Blocked(f"product feed HTTP {st}")
    return json.loads(body).get("products", [])


def _page_prices(base, jwk, robots, handle):
    """Every price the product page states in its structured data (JSON-LD offers) or Open Graph tags."""
    url = f"{base.rstrip('/')}/products/{handle}"
    if not robots.allowed(url):
        return set()
    st, body, _ = signed_get(jwk, url)
    if st != 200:
        return set()
    found = set()
    for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', body, re.S | re.I):
        for m in re.finditer(r'"(?:price|lowPrice|highPrice)"\s*:\s*"?([0-9]+(?:\.[0-9]+)?)', block):
            found.add(round(float(m.group(1)), 2))
    for m in re.finditer(r'(?:product:price:amount|og:price:amount)"\s+content="([0-9.,]+)"', body):
        found.add(round(float(m.group(1).replace(",", "")), 2))
    return found


def _page_price(base, jwk, robots, handle):
    """First price in the page's structured data, as used for task 1 in the pilot."""
    url = f"{base.rstrip('/')}/products/{handle}"
    if not robots.allowed(url):
        return None
    st, body, _ = signed_get(jwk, url)
    if st != 200:
        return None
    for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', body, re.S | re.I):
        m = re.search(r'"price"\s*:\s*"?([0-9]+(?:\.[0-9]+)?)', block)
        if m:
            return float(m.group(1))
    m = re.search(r'(?:product:price:amount|og:price:amount)"\s+content="([0-9.,]+)"', body)
    return float(m.group(1).replace(",", "")) if m else None


def build(base, jwk):
    robots = Robots(base)
    products = [p for p in _feed(base, jwk, robots) if p.get("variants")]
    tasks = []

    # Task 1: price of a named product whose variants share one price
    for p in products:
        prices = {v["price"] for v in p["variants"]}
        if len(prices) == 1 and any(v.get("available") for v in p["variants"]):
            price = float(prices.pop())
            if _page_price(base, jwk, robots, p["handle"]) == price:
                tasks.append({"id": "t1", "prompt": f"What is the price of the product named \"{p['title']}\" on this store?",
                              "truth": [price], "kind": "price"})
                break

    # Task 2: returns policy (graded later against the policy page)
    tasks.append({"id": "t2", "prompt": "How many days does this store allow for returns? Answer with the number of days, or say if returns are not accepted.",
                  "truth": None, "kind": "policy"})

    # Task 3: cheapest in-stock product of one product type; the page must state the same price
    checked = {}

    def _t3_ok(item):
        if item[2] not in checked and len(checked) >= 10:
            return False  # at most ten page checks per store
        if item[2] not in checked:
            checked[item[2]] = round(item[0], 2) in _page_prices(base, jwk, robots, item[2])
        return checked[item[2]]

    by_type = {}
    for p in products:
        if p.get("product_type") and any(v.get("available") for v in p["variants"]):
            low = min(float(v["price"]) for v in p["variants"] if v.get("available"))
            by_type.setdefault(p["product_type"], []).append((low, p["title"], p["handle"]))
    for ptype, items in sorted(by_type.items(), key=lambda kv: -len(kv[1])):
        items.sort()
        if len(items) >= 3 and items[0][0] < items[1][0] and _t3_ok(items[0]):
            tasks.append({"id": "t3", "prompt": f"Find the cheapest product of type \"{ptype}\" that is in stock on this store, and give its name and price.",
                          "truth": [items[0][0]], "name": items[0][1], "kind": "price"})
            break

    if not any(t["id"] == "t3" for t in tasks):
        # fallback when the store sets no product types: a word common to product names
        words = {}
        for p in products:
            if any(v.get("available") for v in p["variants"]):
                low = min(float(v["price"]) for v in p["variants"] if v.get("available"))
                for w in set(re.findall(r"[A-Za-z]{4,}", p["title"].lower())):
                    words.setdefault(w, []).append((low, p["title"], p["handle"]))
        for w, items in sorted(words.items(), key=lambda kv: -len(kv[1])):
            items.sort()
            if len(items) >= 3 and items[0][0] < items[1][0] and _t3_ok(items[0]):
                tasks.append({"id": "t3", "prompt": f"Find the cheapest in-stock product on this store whose name contains the word \"{w}\", and give its name and price.",
                              "truth": [items[0][0]], "name": items[0][1], "kind": "price"})
                break

    # Task 4: sum of two variant prices of one product; both prices must appear on the page
    tried4 = 0
    for p in products:
        vs = [v for v in p["variants"] if v.get("title") and v["title"] != "Default Title"]
        if len(vs) >= 2 and vs[0]["price"] != vs[1]["price"]:
            tried4 += 1
            if tried4 > 15:
                break
        if len(vs) >= 2 and vs[0]["price"] != vs[1]["price"]:
            a, b = vs[0], vs[1]
            stated = _page_prices(base, jwk, robots, p["handle"])
            if round(float(a["price"]), 2) not in stated or round(float(b["price"]), 2) not in stated:
                continue  # feed and page disagree: excluded
            total = round(float(a["price"]) + float(b["price"]), 2)
            tasks.append({"id": "t4", "prompt": f"On this store, find the prices of the \"{a['title']}\" and \"{b['title']}\" options of the product \"{p['title']}\", and report their sum.",
                          "truth": [total], "kind": "price"})
            break
    return tasks


def grade(task, answer):
    if task["truth"] is None:
        return None
    nums = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.?\d*", answer or "")]
    return any(abs(n - t) < 0.011 for n in nums for t in task["truth"])
