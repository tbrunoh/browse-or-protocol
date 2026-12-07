"""Stricter grader (v2) and the helpers that read the fields it needs.

Added on 6 December 2026 during the main run, before any main result was computed, after an external
review. Data collection is unchanged: tasks are still built by tasks.build as filed. The extra fields
(whole catalogue, store currency, compare-at prices) are read after each store's runs by verify_past.py.
The filed grader (tasks.grade) is kept and reported alongside this one.
"""
import json
import re

from routes import signed_get


def _full_feed(base, jwk, robots, first, max_pages=10):
    """Every product in the feed, paging 250 at a time (up to 2,500 products)."""
    allp, page, chunk = list(first), 1, first
    while len(chunk) == 250 and page < max_pages:
        page += 1
        url = base.rstrip("/") + f"/products.json?limit=250&page={page}"
        if not robots.allowed(url):
            break
        st, body, _ = signed_get(jwk, url)
        if st != 200:
            break
        chunk = json.loads(body).get("products", [])
        allp += chunk
    return allp, page, len(chunk) < 250


def _currency(base, jwk, robots, handle):
    url = f"{base.rstrip('/')}/products/{handle}"
    if not robots.allowed(url):
        return None
    st, body, _ = signed_get(jwk, url)
    if st != 200:
        return None
    m = (re.search(r'"priceCurrency"\s*:\s*"([A-Z]{3})"', body)
         or re.search(r'(?:og:price:currency|product:price:currency)"\s+content="([A-Z]{3})"', body))
    return m.group(1) if m else None


def _compare_at(p):
    return sorted({round(float(v["compare_at_price"]), 2) for v in p["variants"]
                   if v.get("compare_at_price") not in (None, "", "0.00")})


def _in_stock_low(p):
    prices = [float(v["price"]) for v in p["variants"] if v.get("available")]
    return min(prices) if prices else None



ISO = {"USD", "EUR", "GBP", "CAD", "AUD", "NZD", "KES", "NGN", "ZAR", "GHS", "EGP", "MAD", "TZS", "UGX",
       "RWF", "ETB", "XOF", "XAF", "INR", "PKR", "JPY", "CNY", "SGD", "HKD", "AED", "SAR", "CHF", "SEK",
       "NOK", "DKK", "PLN", "BRL", "MXN", "TRY", "MYR", "IDR", "PHP", "THB", "VND", "KRW"}
SYMBOL = {"€": "EUR", "£": "GBP", "₦": "NGN", "₹": "INR", "¥": None, "KSh": "KES", "Ksh": "KES"}
SALE_WORDS = re.compile(r"\b(was|were|originally|original|regular|regularly|compare|compared|reduced|list|"
                        r"before|strike|struck|crossed|msrp|rrp|save|saving|discount|discounted|sale|"
                        r"from|marked down|full price|usual)\b", re.I)


def _amounts(text):
    """Numbers in the answer, reading 1,234.50 and 12,50 both ways when the comma is ambiguous."""
    out = []
    for m in re.finditer(r"\d[\d.,]*", text or ""):
        tok = m.group(0).rstrip(".,")
        cands = {tok.replace(",", "")}
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})*,\d{1,2}", tok) or re.fullmatch(r"\d+,\d{1,2}", tok):
            cands.add(tok.replace(".", "").replace(",", "."))
        for c in cands:
            try:
                out.append(float(c))
            except ValueError:
                pass
    return out


def _has(amounts, value, tol=0.005):
    return any(abs(a - value) < tol for a in amounts)


def _tokens(s):
    return [t for t in re.findall(r"[a-z0-9]+", (s or "").lower()) if len(t) >= 3]


def grade_v2(task, answer):
    """Stricter price grading. Returns None for policy tasks.

    Correct only if: the exact ground truth price (to the cent) is stated; no currency other than the
    store's own is named; if the item's old (compare-at) price also appears, the answer marks it as
    the old price; for the cheapest-product task, the answer also names the right product; for the
    sum task, the sum itself is stated.
    """
    if task["truth"] is None:
        return None
    a = answer or ""
    amts = _amounts(a)
    truth = task["truth"][0]
    if not _has(amts, truth):
        return False
    cur = task.get("currency")
    if cur:
        named = {c for c in re.findall(r"\b[A-Z]{3}\b", a) if c in ISO}
        named |= {v for k, v in SYMBOL.items() if v and k in a}
        if named - {cur}:
            return False
    for old in task.get("compare_at") or []:
        if abs(old - truth) >= 0.005 and _has(amts, old) and not SALE_WORDS.search(a):
            return False
    if task["id"] == "t3" and task.get("name"):
        want = _tokens(task["name"])
        got = set(_tokens(a))
        if want and sum(t in got for t in want) / len(want) < 0.6 and task["name"].lower() not in a.lower():
            return False
    return True
