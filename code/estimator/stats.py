import json, pandas as pd, numpy as np
df = pd.read_parquet("train.parquet")
b = df[df.set_name == "B"]
print("B render outcomes", b.render_outcome.value_counts(dropna=False).to_dict())
print("aria ok by set", df[(df.render_outcome == "ok") & (df.aria_o200k > 0)].groupby("set_name").size().to_dict())
print("B regions", b.region.value_counts().to_dict(), "roots", int(b.is_root_page.sum()))
print("A sites", df[df.set_name == "A"].site.nunique(), "B sites", b.site.nunique(), "A cc", df[df.set_name == "A"].cc.nunique(), "B cc", b.cc.nunique())
print("feature coverage B", round(b.bytesHtmlDoc.notna().mean(), 4), "A", round(df[df.set_name == "A"].bytesHtmlDoc.notna().mean(), 4))
for s in ("A", "B"):
    d = df[df.set_name == s]
    print(s, "median served", d.raw_o200k.median(), "text", d.text_o200k.median(), "md", d.md_o200k.median(), "aria", d.aria_o200k.median(),
          "markup share", round(float(np.median(1 - d.text_o200k / d.raw_o200k)), 4))
try:
    c = [json.loads(l) for l in open("calib_anthropic.jsonl")]
    for f in ("aria", "md_trafilatura", "visible_text"):
        r = [x[f + "_claude"] / x[f + "_o200k"] for x in c if x.get(f + "_claude") and x.get(f + "_o200k")]
        print("calib", f, len(r), "median claude/o200k", round(float(np.median(r)), 3), "IQR", [round(float(q), 3) for q in np.quantile(r, [.25, .75])])
except Exception as e:
    print("calib err", e)
cal = pd.read_parquet("s2_calib.parquet"); cal = cal[(cal.outcome == "ok") & (cal.aria_o200k > 0)]
r = cal.page_weight / cal.aria_o200k
print("s2 calib", len(cal), "median", round(r.median(), 3), "IQR", r.quantile([.25, .75]).round(3).tolist(), "corr log", round(np.corrcoef(np.log(cal.page_weight), np.log(cal.aria_o200k))[0, 1], 3))
