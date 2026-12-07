"""Study 1: fit and validate the reading bill estimator, test H1 to H3, prepare H4 for R, score the crawl and test H7.
Usage: python3 est_fit.py data | fit | h4data | score | h7
"""
import sys, json, os, glob, hashlib
import numpy as np, pandas as pd
P = os.environ["GCP_PROJECT"]
SEED = 20261206
B = 1000
QS = [0.05, 0.5, 0.95]
CAT = ["cms", "ecommerce", "page_builder", "js_framework", "ui_framework", "web_server", "cdn", "title_script", "region"]
DROP = {"set_name", "sample_id", "page", "cc", "html_lang", "body_chars", "text_chars", "md_chars", "raw_o200k", "text_o200k", "md_o200k",
        "raw_deepseek_v3", "text_deepseek_v3", "md_deepseek_v3", "render_outcome", "aria_o200k", "aria_deepseek_v3", "aria_chars",
        "rmd_o200k", "rmd_chars", "rvis_o200k", "rvis_chars", "site", "root_page", "fold", "lang"}
# format -> (label, characters of that same format for the characters divided by four baseline)
FMT = {"served_html": ("raw_o200k", "body_chars"), "accessibility_tree": ("aria_o200k", "aria_chars"), "markdown": ("md_o200k", "md_chars"),
       "visible_text": ("text_o200k", "text_chars")}


def H(s):
    return int(hashlib.md5(s.encode()).hexdigest()[:8], 16)


def data():
    """Export the training and calibration tables to the bucket in BigQuery, then copy them down with gcloud."""
    import subprocess, glob
    from google.cloud import bigquery
    c = bigquery.Client(project=P); cfg = bigquery.QueryJobConfig(maximum_bytes_billed=int(5e10))
    for t in ("train", "s2_calib"):
        c.query(f"EXPORT DATA OPTIONS (uri = 'gs://{P}-crawl/est/export/{t}_*.parquet', format = 'PARQUET', overwrite = true) AS "
                f"SELECT * FROM `{P}.est.{t}`", job_config=cfg).result()
        os.makedirs("export", exist_ok=True)
        for f in glob.glob(f"export/{t}_*.parquet"): os.remove(f)
        subprocess.run(["gcloud", "storage", "cp", f"gs://{P}-crawl/est/export/{t}_*.parquet", "export/"], check=True, capture_output=True)
        df = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f"export/{t}_*.parquet"))], ignore_index=True)
        df.to_parquet(f"{t}.parquet")
        print(t, df.shape, df.set_name.value_counts().to_dict() if "set_name" in df else int((df.outcome == "ok").sum()))


def prep(df):
    df = df.copy()
    df["lang"] = df.html_lang.fillna("").str.split("-").str[0].str.lower().replace("", "undeclared")
    df["is_shop"] = df.is_shop.astype(float); df["is_root_page"] = df.is_root_page.astype(float)
    for c in CAT:
        df[c] = df[c].fillna("none").astype("category")
    df["fold"] = df.site.fillna(df.page).map(lambda s: H("fold|" + s) % 5)
    return df


def feats(df, geo=True):
    f = [c for c in df.columns if c not in DROP and (df[c].dtype.name in ("category",) or np.issubdtype(df[c].dtype, np.number))]
    return [c for c in f if geo or c not in ("region", "crux_rank")]


def gbm(X, y, q, Xp):
    import lightgbm as lgb
    m = lgb.LGBMRegressor(objective="quantile", alpha=q, n_estimators=400, learning_rate=0.08, num_leaves=63, min_child_samples=20,
                          subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=SEED, verbose=-1)
    m.fit(X, y)
    return m, m.predict(Xp)


def oof(df, fmt, geo=True, qs=(0.5,), train_mask=None):
    """Out-of-fold quantile predictions, folds grouped by site."""
    lab = FMT[fmt][0]
    d = df[df[lab].notna() & (df[lab] > 0)]
    if fmt == "accessibility_tree":
        d = d[d.render_outcome == "ok"]
    F = feats(d, geo); y = np.log(d[lab].astype(float))
    pred = {q: np.full(len(d), np.nan) for q in qs}
    for k in range(5):
        tr = (d.fold != k).values; te = ~tr
        if train_mask is not None:
            tr = tr & train_mask(d).values
        for q in qs:
            pred[q][te] = gbm(d.loc[tr, F], y[tr], q, d.loc[te, F])[1]
    return d, {q: np.exp(v) for q, v in pred.items()}


def baselines(d, fmt):
    lab, chars = FMT[fmt]; y = d[lab].astype(float).values
    c4 = d[chars].astype(float).values / 4
    lin = np.full(len(d), np.nan); plat = np.full(len(d), np.nan)
    eco, cms = d.ecommerce.astype(str).values, d.cms.astype(str).values
    platform = pd.Series(np.where(eco != "none", eco, cms))
    x = d.bytesHtmlDoc.astype(float).values; x = np.where(np.isnan(x), np.nanmedian(x), x)
    for k in range(5):
        tr = (d.fold != k).values; te = ~tr
        A = np.vstack([np.ones(tr.sum()), x[tr]]).T
        coef = np.linalg.lstsq(A, y[tr], rcond=None)[0]
        lin[te] = np.maximum(1, coef[0] + coef[1] * x[te])
        med = pd.Series(y[tr]).groupby(platform[tr].values).median()
        plat[te] = platform[te].map(med).fillna(np.median(y[tr])).values
    return {"chars_div_4": c4, "linear_on_bytes": lin, "platform_median": plat}


def ape(p, y):
    return np.abs(p - y) / y


def boot_sites(d, stat, n=B, seed=SEED):
    sites = d.site.fillna(d.page).values; u, inv = np.unique(sites, return_inverse=True)
    rng = np.random.default_rng(seed); out = []
    for _ in range(n):
        draw = rng.integers(0, len(u), len(u)); cnt = np.bincount(draw, minlength=len(u))
        out.append(stat(cnt[inv]))
    return np.array(out)


def wmed(x, w):
    o = np.argsort(x); x, w = x[o], w[o]; c = np.cumsum(w)
    return x[np.searchsorted(c, c[-1] / 2)] if c[-1] > 0 else np.nan


def fit():
    df = prep(pd.read_parquet("train.parquet")); res = {"n": {k: int(v) for k, v in df.set_name.value_counts().items()}}
    h1 = {}; oofs = {}
    for fmt in ("served_html", "accessibility_tree", "markdown", "visible_text"):
        d, pr = oof(df, fmt, qs=QS)
        y = d[FMT[fmt][0]].astype(float).values; est = pr[0.5]; base = baselines(d, fmt)
        cover = float(np.mean((y >= pr[0.05]) & (y <= pr[0.95])))
        d = d.assign(pred=est, y=y, c4=base["chars_div_4"]); oofs[fmt] = d
        groups = [g for g, n in d.lang.value_counts().items() if n >= 500]
        row = {"pages": len(d), "interval_90_coverage": round(cover, 3),
               "mdape": {"estimator": float(np.median(ape(est, y))), **{k: float(np.nanmedian(ape(v, y))) for k, v in base.items()}},
               "mdape_by_set": {s: float(np.median(ape(est[d.set_name == s], y[d.set_name == s]))) for s in ("A", "B")},
               "groups": {}}
        for g in groups:
            m = (d.lang == g).values
            e, c = np.median(ape(est[m], y[m])), np.median(ape(base["chars_div_4"][m], y[m]))
            row["groups"][g] = {"n": int(m.sum()), "est": float(e), "c4": float(c), "ratio": float(e / c)}
        def stat(w, m_list=[(d.lang == g).values for g in groups]):
            r = []
            for m in m_list:
                ww = w * m
                if ww.sum() == 0: continue
                r.append(wmed(ape(est, y), ww) / wmed(ape(base["chars_div_4"], y), ww))
            return max(r)
        bs = boot_sites(d, stat, n=300 if fmt != "visible_text" else 100)
        row["max_ratio"] = max(v["ratio"] for v in row["groups"].values()); row["max_ratio_boot_share_above_half"] = float(np.mean(bs > 0.5))
        h1[fmt] = row; print(fmt, json.dumps({k: row[k] for k in ("pages", "mdape", "max_ratio")}), flush=True)
    regf = ["served_html", "accessibility_tree", "markdown"]
    res["H1"] = {"formats": h1, "pass_point": bool(all(h1[f]["max_ratio"] <= 0.5 for f in regf)),
                 "p": float(max(min(1, (h1[f]["max_ratio_boot_share_above_half"] * 300 + 1) / 301) for f in regf))}
    d = oofs["accessibility_tree"]; a = ape(d.pred.values, d.y.values)
    bs = boot_sites(d, lambda w: wmed(a, w))
    res["H2"] = {"pages": len(d), "mdape": float(np.median(a)), "ci95": [float(np.quantile(bs, .025)), float(np.quantile(bs, .975))],
                 "p": float((np.sum(bs > 0.25) + 1) / (len(bs) + 1)), "by_set": {s: float(np.median(a[(d.set_name == s).values])) for s in ("A", "B")}}
    res["H2"]["pass"] = bool(res["H2"]["mdape"] <= 0.25)
    # H3: transfer between African and other pages, served HTML, geography features removed
    h3 = {}
    for fmt in ("served_html", "accessibility_tree"):
        lab = FMT[fmt][0]
        dd = df[df[lab].notna() & (df[lab] > 0)]
        if fmt == "accessibility_tree": dd = dd[dd.render_outcome == "ok"]
        F = feats(dd, geo=False); y = np.log(dd[lab].astype(float)).values
        out = {}
        for src, dst in (("B", "A"), ("A", "B")):
            own = np.full(len(dd), np.nan)
            for k in range(5):
                tr = ((dd.fold != k) & (dd.set_name == src)).values; te = ((dd.fold == k) & (dd.set_name == src)).values
                own[te] = gbm(dd.loc[tr, F], y[tr], 0.5, dd.loc[te, F])[1]
            trall = (dd.set_name == src).values; other = (dd.set_name == dst).values
            far = np.full(len(dd), np.nan); far[other] = gbm(dd.loc[trall, F], y[trall], 0.5, dd.loc[other, F])[1]
            e_own = ape(np.exp(own[trall]), np.exp(y[trall])); e_far = ape(np.exp(far[other]), np.exp(y[other]))
            sub_own = dd[trall]; sub_far = dd[other]
            bo = boot_sites(sub_own, lambda w: wmed(e_own, w), n=300, seed=SEED + 1)
            bf = boot_sites(sub_far, lambda w: wmed(e_far, w), n=300, seed=SEED + 2)
            out[f"train_{src}"] = {"own_heldout_mdape": float(np.median(e_own)), "transfer_mdape": float(np.median(e_far)),
                                  "gap_points": float(100 * (np.median(e_far) - np.median(e_own))), "boot_gap": (100 * (bf - bo)).tolist()}
        gaps = np.maximum(np.array(out["train_B"]["boot_gap"]), np.array(out["train_A"]["boot_gap"]))
        h3[fmt] = {**{k: {kk: vv for kk, vv in v.items() if kk != "boot_gap"} for k, v in out.items()},
                   "p": float((np.sum(gaps > 10) + 1) / (len(gaps) + 1)),
                   "pass_point": bool(all(out[k]["gap_points"] <= 10 for k in out))}
        print("H3", fmt, json.dumps(h3[fmt]), flush=True)
    res["H3"] = h3
    for fmt, d in oofs.items():
        d[["sample_id", "set_name", "region", "lang", "site", "y", "pred", "c4"]].to_parquet(f"oof_{fmt}.parquet")
    json.dump(res, open("fit_results.json", "w"), indent=1); print(json.dumps({k: v for k, v in res.items() if k != "H1"}, indent=1)[:3000])


def h4data():
    df = prep(pd.read_parquet("train.parquet"))
    d = df[(df.raw_o200k > 0) & df.text_o200k.notna()].copy()
    d["markup"] = d.raw_o200k - d.text_o200k
    d = d[d.markup > 0]
    plat = d.ecommerce.astype(str)
    for c in ("cms", "page_builder", "js_framework"):
        plat = plat.where(plat != "none", d[c].astype(str))
    d["platform"] = plat.replace("none", "undetected")
    for c in ("platform", "lang", "cc"):
        vc = d[c].value_counts(); d[c] = d[c].where(d[c].map(vc) >= 30, "other")
    d["y"] = np.log(d.markup.astype(float))
    d[["y", "platform", "lang", "cc", "set_name"]].to_csv("h4.csv", index=False)
    print(len(d), d.platform.nunique(), d.lang.nunique(), d.cc.nunique())


def score():
    """Fit the accessibility tree median model on every labelled page and score every shop home page in the crawl."""
    import subprocess
    df = prep(pd.read_parquet("train.parquet")); lab = "aria_o200k"
    d = df[(df[lab] > 0) & (df.render_outcome == "ok")]
    F = feats(d); y = np.log(d[lab].astype(float))
    m, _ = gbm(d[F], y, 0.5, d[F].head(1))
    os.makedirs("score", exist_ok=True); parts = []
    uris = subprocess.run(["gcloud", "storage", "ls", f"gs://{P}-crawl/est/score2/shop_roots_*.parquet"], capture_output=True, text=True, check=True).stdout.split()
    for uri in uris:
        fn = "score/tmp.parquet"; subprocess.run(["gcloud", "storage", "cp", uri, fn], check=True, capture_output=True)
        s = pd.read_parquet(fn)
        s["lang"] = "undeclared"; s["is_shop"] = s.is_shop.astype(float); s["is_root_page"] = s.is_root_page.astype(float)
        s["region"] = s.region.fillna("none")
        for c in CAT:
            s[c] = pd.Categorical(s[c].fillna("none"), categories=d[c].cat.categories)
        for c in F:
            if c not in s: s[c] = np.nan
        s["pred_aria"] = np.exp(m.predict(s[F]))
        parts.append(s[["page", "cc", "region", "pred_aria"]]); os.remove(fn)
        print(uri, len(s), flush=True)
    out = pd.concat(parts); out.to_parquet("score/shop_roots_scored.parquet")
    print(len(out), out.region.value_counts(dropna=False).to_dict())


def h7():
    th = json.load(open("h7_threshold.json"))[os.environ.get("TH_KEY", "claude-haiku-5-5|t1")]
    cal = pd.read_parquet("s2_calib.parquet"); cal = cal[(cal.outcome == "ok") & (cal.aria_o200k > 0)]
    s = pd.read_parquet("score/shop_roots_scored.parquet"); s = s[s.region.notna() & (s.region != "none")]
    af_page = (s.region == "Africa").values; lm = np.log(s.pred_aria.values)
    o = pd.read_parquet("oof_accessibility_tree.parquet")
    r = np.log(o.y.values / o.pred.values); af = (o.set_name == "A").values
    lr = np.log(cal.page_weight.values / cal.aria_o200k.values)  # agent browser weight over crawler weight, same stores
    rng = np.random.default_rng(SEED + 7)

    def page_p(T, ra, ro):
        p = np.empty(len(lm))
        for flag, rs in ((True, np.sort(ra)), (False, np.sort(ro))):
            m = af_page == flag
            p[m] = 1 - np.searchsorted(rs, np.log(T) - lm[m], side="left") / len(rs)
        return p
    T0 = th["threshold"] / np.exp(np.median(lr))
    p0 = page_p(T0, r[af], r[~af]); a0, b0 = p0[af_page].mean(), p0[~af_page].mean()
    diff = []
    for i in range(B):
        T = rng.choice(th["draws"]) / np.exp(np.median(rng.choice(lr, len(lr))))
        p = page_p(T, rng.choice(r[af], af.sum()), rng.choice(r[~af], (~af).sum()))
        wa = rng.poisson(1, af_page.sum()); wo = rng.poisson(1, (~af_page).sum())
        diff.append(100 * (np.average(p[af_page], weights=wa) - np.average(p[~af_page], weights=wo)))
    diff = np.array(diff); d0 = 100 * (a0 - b0); sign = 1 if d0 >= 0 else -1
    res = {"threshold_agent_browser": th["threshold"], "threshold_ci95": th["ci95"], "calibration_stores": int(len(cal)),
           "agent_over_crawler_median_ratio": float(np.exp(np.median(lr))), "threshold_crawler_units": float(T0),
           "pages": {"africa": int(af_page.sum()), "other": int((~af_page).sum())},
           "share_africa": float(a0), "share_other": float(b0), "diff_points": float(d0),
           "diff_ci95": [float(np.quantile(diff, .025)), float(np.quantile(diff, .975))],
           "p": float((np.sum(sign * diff < 10) + 1) / (len(diff) + 1)),
           "by_region": {g: float(p0[(s.region == g).values].mean()) for g in sorted(s.region.unique())},
           "pages_by_region": {k: int(v) for k, v in s.region.value_counts().items()},
           "median_pred_by_region": {g: float(np.median(s.pred_aria.values[(s.region == g).values])) for g in sorted(s.region.unique())}}
    res["pass_point"] = bool(abs(d0) >= 10)
    json.dump(res, open(os.environ.get("H7_OUT", "h7_results.json"), "w"), indent=1); print(json.dumps(res))


if __name__ == "__main__":
    {"data": data, "fit": fit, "h4data": h4data, "score": score, "h7": h7}[sys.argv[1]]()
