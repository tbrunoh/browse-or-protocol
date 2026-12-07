"""Layer C answer keys: schema.org values that also appear in the visible text of the same snapshot."""
import gzip, json, glob, re, sys
from datetime import date
MONTHS = ["january","february","march","april","may","june","july","august","september","october","november","december"]
FR = ["janvier","février","mars","avril","mai","juin","juillet","août","septembre","octobre","novembre","décembre"]
PT = ["janeiro","fevereiro","março","abril","maio","junho","julho","agosto","setembro","outubro","novembro","dezembro"]
ARTICLE = {"article","newsarticle","blogposting","reportagenewsarticle","analysisnewsarticle","opinionnewsarticle","scholarlyarticle","report"}
BUSINESS_HINT = ("business","store","restaurant","hotel","organization","corporation","bank","school","hospital","clinic","shop","agency","office","place","dealer","service","pharmacy","lodging","foodestablishment")

def walk(x):
    if isinstance(x, dict):
        yield x
        for v in x.values(): yield from walk(v)
    elif isinstance(x, list):
        for v in x: yield from walk(v)

def types(n):
    t = n.get("@type", [])
    return [s.lower() for s in (t if isinstance(t, list) else [t]) if isinstance(s, str)]

def digits(s): return re.sub(r"\D", "", s or "")

def date_forms(d):
    y, m, dd = d.year, d.month, d.day
    forms = {d.isoformat(), f"{dd:02d}/{m:02d}/{y}", f"{dd}/{m}/{y}", f"{dd:02d}.{m:02d}.{y}", f"{dd:02d}-{m:02d}-{y}"}
    for names in (MONTHS, FR, PT):
        mn = names[m-1]
        forms |= {f"{dd} {mn} {y}", f"{dd:02d} {mn} {y}", f"{mn} {dd}, {y}", f"{mn} {dd} {y}", f"{dd} de {mn} de {y}",
                  f"{dd} {mn[:3]} {y}", f"{mn[:3]} {dd}, {y}", f"{dd:02d} {mn[:3]} {y}", f"{mn[:3]} {dd} {y}"}
    return {f.lower() for f in forms}

def price_forms(p):
    try: v = float(str(p).replace(",", ""))
    except ValueError: return set()
    out = set()
    if v <= 0: return out
    whole = int(round(v)) if abs(v - round(v)) < 1e-9 else None
    if whole is not None:
        out |= {f"{whole:,}", f"{whole:,}".replace(",", " "), f"{whole:,}".replace(",", "."), f"{whole:,}".replace(",", " "), str(whole)}
    out |= {f"{v:,.2f}", f"{v:.2f}", f"{v:,.2f}".replace(",", " "), f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")}
    return {o for o in out if len(digits(o)) >= 2}

def build(path):
    d = json.load(gzip.open(path)); m = d["meta"]
    if m.get("outcome") != "ok": return []
    vis = (d["formats"].get("visible_text") or "")
    vl = re.sub(r"\s+", " ", vis.lower()); vd = digits(vis)
    nodes = []
    for b in d.get("jsonld_blocks") or []:
        try: nodes += list(walk(json.loads(b)))
        except Exception: pass
    keys = {}
    for n in nodes:
        t = types(n)
        if "price" not in keys and ("offer" in t or "aggregateoffer" in t):
            p = n.get("price", n.get("lowPrice")); cur = n.get("priceCurrency")
            if p not in (None, "") and any(f.lower() in vl for f in price_forms(p)):
                keys["price"] = {"value": str(p), "currency": cur}
        if "phone" not in keys and n.get("telephone") and any(h in x for x in t for h in BUSINESS_HINT):
            tel = n["telephone"]; tel = tel[0] if isinstance(tel, list) else tel
            dg = digits(str(tel))
            if len(dg) >= 7 and dg[-7:] in vd:
                keys["phone"] = {"value": str(tel), "digits_tail9": dg[-9:]}
        if "date" not in keys and set(t) & ARTICLE and n.get("datePublished"):
            try:
                dt = date.fromisoformat(str(n["datePublished"])[:10])
                if any(f in vl for f in date_forms(dt)):
                    keys["date"] = {"value": dt.isoformat()}
            except ValueError: pass
    if "phone" not in keys:
        org = any(any(h in x for x in types(n) for h in BUSINESS_HINT) for n in nodes)
        if org:
            for tel in re.findall(r'href=["\']tel:([^"\']+)', d["formats"].get("rendered_html") or "", re.I)[:5]:
                dg = digits(tel)
                if len(dg) >= 7 and dg[-7:] in vd:
                    keys["phone"] = {"value": tel.strip(), "digits_tail9": dg[-9:], "source": "tel_link"}; break
    tasks = []
    for k, v in keys.items():
        tasks.append({"task_id": f"{m['sample_id']}:{k}", "sample_id": m["sample_id"], "cc": m["cc"], "url": m["url"],
                      "stratum": m["stratum"], "fact": k, "key": v})
    return tasks

if __name__ == "__main__":
    src = sys.argv[1]; out = sys.argv[2]
    allt = []
    for p in sorted(glob.glob(f"{src}/*.json.gz")): allt += build(p)
    with open(out, "w") as f:
        for t in allt: f.write(json.dumps(t, ensure_ascii=False) + "\n")
    from collections import Counter
    print(len(allt), "tasks from", len({t['sample_id'] for t in allt}), "pages")
    print(Counter(t["fact"] for t in allt)); print(Counter(t["cc"] for t in allt).most_common(20))
