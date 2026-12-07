"""Descriptive checks that do not touch any route outcome (no answers, tokens or correctness)."""
import collections as C
import json
import statistics as S

v = [json.loads(l) for l in open("main_verify.jsonl")]
st = C.Counter((k, t.get("status")) for x in v for k, t in x.get("tasks", {}).items())
print("verified stores", len(v), sorted(st.items()))
cs = [x["catalogue_size"] for x in v if x.get("catalogue_size") is not None]
print("catalogue median", S.median(cs), "over 250:", sum(c > 250 for c in cs), "of", len(cs),
      "at 2500 cap:", sum(c >= 2500 for c in cs))
print("currency", C.Counter(x.get("currency") for x in v).most_common(8))
t = [json.loads(l) for l in open("main_tasks.jsonl")]
print("tasks built", sorted(C.Counter(k["id"] for x in t for k in x["tasks"]).items()), "stores", len(t),
      "no tasks", sum(not x["tasks"] for x in t), "african stores run", sum(x.get("region") == "africa" for x in t))
