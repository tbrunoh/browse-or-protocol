"""Score Layer C answers against the structured-data answer keys."""
import json, re, sys, glob
from datetime import date
import pandas as pd
MONTHS = {m: i+1 for i, m in enumerate(["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"])}
FRM = {"janv":1,"févr":2,"fevr":2,"mars":3,"avr":4,"mai":5,"juin":6,"juil":7,"août":8,"aout":8,"sept":9,"oct":10,"nov":11,"déc":12,"dec":12,
       "jane":1,"feve":2,"març":3,"marc":3,"abr":4,"mai":5,"jun":6,"jul":7,"ago":8,"set":9,"out":10,"nov":11,"dez":12}
def digits(s): return re.sub(r"\D", "", s or "")
def parse_answer(text):
    t = text.strip() if isinstance(text, str) else ""
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    m = re.search(r"\{.*\}", t, re.S)
    if m:
        try:
            a = json.loads(m.group(0)).get("answer")
            return None if a in (None, "", "null") else str(a)
        except Exception: pass
    return t or None
def nums(s):
    out = []
    for raw in re.findall(r"\d[\d\s.,  ']*\d|\d", s or ""):
        r = re.sub(r"[\s  ']", "", raw)
        cands = set()
        if "," in r and "." in r:
            cands.add(r.replace(",", "") if r.rfind(".") > r.rfind(",") else r.replace(".", "").replace(",", "."))
        elif "," in r:
            parts = r.split(",")
            cands.add(r.replace(",", "") if all(len(p) == 3 for p in parts[1:]) else r.replace(",", "."))
            cands.add(r.replace(",", "."))
        elif "." in r:
            parts = r.split(".")
            cands.add(r if len(parts) == 2 and len(parts[1]) != 3 else r.replace(".", ""))
            cands.add(r)
        else: cands.add(r)
        for c in cands:
            try: out.append(float(c))
            except ValueError: pass
    return out
def parse_date(s):
    s = (s or "").lower()
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m: 
        try: return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError: return None
    return None
def correct(fact, key, ans):
    if not isinstance(ans, str) or not ans.strip(): return False
    if fact == "price":
        try: kv = float(str(key["value"]).replace(",", ""))
        except ValueError: return False
        return any(abs(v - kv) <= max(0.005, 0.005 * kv) for v in nums(ans))
    if fact == "phone":
        tail = key["digits_tail9"][-7:]
        # an answer may list several numbers; it is correct if any one of them ends in the key's last seven digits
        groups = [digits(g) for g in re.split(r"[/;,]|\bor\b|\band\b", ans)]
        return any(len(g) >= 7 and g[-7:] == tail for g in groups) or (len(digits(ans)) >= 7 and digits(ans)[-7:] == tail)
    if fact == "date":
        d = parse_date(ans); return d is not None and d.isoformat() == key["value"]
if __name__ == "__main__":
    keys = {json.loads(l)["task_id"]: json.loads(l) for l in open(sys.argv[1])}
    res = [json.loads(l) for p in sys.argv[2:] for l in open(p) if l.strip()]
    df = pd.DataFrame(res)
    df["answer"] = df.get("text").map(parse_answer) if "text" in df else None
    df["correct"] = [correct(r.fact, keys[r.task_id]["key"], r.answer) if r.status == 200 else False for r in df.itertuples()]
    df["abstain"] = df["answer"].isna() & (df["status"] == 200)
    df.to_parquet("data/layer_c_scored.parquet")
    ok = df[df.status == 200]
    print(ok.groupby(["format", "model"]).agg(n=("correct", "size"), acc=("correct", "mean"), abstain=("abstain", "mean"), in_tok=("input_tokens", "median")).round(3))
