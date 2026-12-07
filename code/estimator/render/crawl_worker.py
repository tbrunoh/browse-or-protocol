"""Layer B worker (estimator study copy: SAMPLE, NO_SHOT and a per-task meta file added): fetch one shard of sampled pages from inside Africa and save every format an agent might read.

Per page: served HTML, rendered HTML, accessibility tree (aria snapshot), markdown from two converters,
JSON-LD blocks, the answer to an Accept: text/markdown request, a screenshot, and block or challenge signals.
Formats go to Cloud Storage as one JSON file per page; a summary row with token counts goes to BigQuery.
"""
import os, re, sys, json, gzip, time, hashlib, asyncio, urllib.robotparser, urllib.parse
os.environ.pop("CLOUDSDK_AUTH_ACCESS_TOKEN", None)

import requests, tiktoken, trafilatura
from markitdown import MarkItDown
from tokenizers import Tokenizer
from playwright.async_api import async_playwright
from google.cloud import bigquery, storage

PROJECT = os.environ["GCP_PROJECT"]
BUCKET = os.environ["BUCKET"]
RUN = os.environ.get("RUN_ID", "run1")
VANTAGE = os.environ.get("VANTAGE", "africa-south1")
SAMPLE = os.environ.get("SAMPLE", f"{PROJECT}.reading_bill.layer_b_sample")
DST = f"{PROJECT}.reading_bill.layer_b"
BOT = "ReadingBillResearch"
UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
      f"Chrome/142.0.0.0 Mobile Safari/537.36 {BOT}/1.0 (+https://tbrunoh.github.io/reading-bill/)")

ENC = tiktoken.get_encoding("o200k_base")
HF = {n: Tokenizer.from_pretrained(r) for n, r in [("qwen3", "Qwen/Qwen3-8B"), ("deepseek_v3", "deepseek-ai/DeepSeek-V3")]}
MD = MarkItDown()
CHALLENGE = re.compile(r"(?i)(just a moment|attention required|access denied|verify you are human|captcha|"
                       r"checking your browser|request blocked|forbidden|unusual traffic)")


def toks(text: str) -> dict:
    text = text or ""
    d = {"o200k": len(ENC.encode(text, disallowed_special=()))}
    for n, t in HF.items():
        d[n] = len(t.encode(text, add_special_tokens=False).ids)
    return d


_robots = {}


def allowed(url: str) -> bool:
    p = urllib.parse.urlsplit(url)
    root = f"{p.scheme}://{p.netloc}"
    if root not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = requests.get(root + "/robots.txt", headers={"User-Agent": UA}, timeout=10)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except Exception:
            rp.parse([])
        _robots[root] = rp
    rp = _robots[root]
    return rp.can_fetch(BOT, url) and rp.can_fetch("*", url)


def md_negotiation(url: str) -> dict:
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept": "text/markdown, text/html;q=0.9"}, timeout=20)
        ct = r.headers.get("content-type", "")
        return {"status": r.status_code, "content_type": ct,
                "x_markdown_tokens": r.headers.get("x-markdown-tokens"),
                "body": r.text if "markdown" in ct else ""}
    except Exception as e:
        return {"status": 0, "content_type": "", "x_markdown_tokens": None, "body": "", "error": str(e)[:200]}


async def capture(browser, row) -> dict:
    url = row["url"]
    rec = {"sample_id": row["sample_id"], "url": url, "cc": row["cc"], "origin": row["origin"],
           "stratum": row["stratum"], "pair_id": row.get("pair_id"), "pair_lang": row.get("pair_lang"),
           "vantage": VANTAGE, "run": RUN, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if not allowed(url):
        rec["outcome"] = "robots_disallowed"
        return rec, {}
    ctx = await browser.new_context(user_agent=UA, viewport={"width": 412, "height": 915}, locale="en-US")
    page = await ctx.new_page()
    served = {"body": "", "status": 0, "headers": {}}
    t0 = time.time()
    try:
        resp = await page.goto(url, wait_until="load", timeout=45000)
        if resp:
            served["status"] = resp.status
            served["headers"] = {k: v for k, v in (await resp.all_headers()).items()
                                 if k in ("server", "cf-mitigated", "cf-ray", "content-type", "x-cache", "via")}
            try:
                served["body"] = await resp.text()
            except Exception:
                served["body"] = ""
        await page.wait_for_timeout(3000)  # fixed settle time; never wait for network idle
        rendered = await page.content()
        title = await page.title()
        try:
            aria = await page.locator("body").aria_snapshot(timeout=15000)
        except Exception:
            aria = ""
        visible = await page.evaluate("() => document.body ? document.body.innerText : ''")
        jsonld = await page.evaluate("""() => Array.from(document.querySelectorAll('script[type="application/ld+json"]')).map(s => s.textContent)""")
        shot = b"" if os.environ.get("NO_SHOT") else await page.screenshot(full_page=True, type="jpeg", quality=60)
        rec["final_url"] = page.url
        rec["load_seconds"] = round(time.time() - t0, 2)
    except Exception as e:
        rec["outcome"] = "load_error"; rec["error"] = str(e)[:300]
        await ctx.close()
        return rec, {}
    await ctx.close()

    md_traf = trafilatura.extract(rendered, output_format="markdown", include_links=True,
                                  include_tables=True, favor_recall=True) or ""
    try:
        md_mid = MD.convert_stream(__import__("io").BytesIO(rendered.encode("utf-8")), file_extension=".html").text_content
    except Exception:
        md_mid = ""
    neg = md_negotiation(url)

    blocked = bool(served["status"] in (401, 403, 429, 503) or served["headers"].get("cf-mitigated")
                   or (CHALLENGE.search(title or "") and len(visible) < 3000))
    empty = len((visible or "").strip()) < 200
    rec["outcome"] = "blocked" if blocked else ("empty" if empty else "ok")
    rec["status"] = served["status"]; rec["title"] = (title or "")[:300]
    rec["server"] = served["headers"].get("server"); rec["cf_mitigated"] = served["headers"].get("cf-mitigated")
    rec["md_neg_status"] = neg["status"]; rec["md_neg_type"] = neg["content_type"][:80]
    rec["md_neg_header_tokens"] = int(neg["x_markdown_tokens"]) if (neg.get("x_markdown_tokens") or "").isdigit() else None
    rec["md_neg_bytes"] = len(neg["body"].encode("utf-8")) if neg["body"] else None
    formats = {"served_html": served["body"], "rendered_html": rendered, "aria": aria, "visible_text": visible,
               "md_trafilatura": md_traf, "md_markitdown": md_mid, "md_negotiated": neg["body"],
               "jsonld": "\n".join(jsonld or [])}
    for name, text in formats.items():
        rec[f"chars_{name}"] = len(text or "")
        for tk, n in toks(text).items():
            rec[f"tok_{name}_{tk}"] = n
    files = {"formats": formats, "jsonld_blocks": jsonld, "screenshot": shot}
    return rec, files


def save(bucket, rec, files):
    if not files:
        return
    key = f"{RUN}/{VANTAGE}/{rec['sample_id']}"
    bucket.blob(key + ".json.gz").upload_from_string(
        gzip.compress(json.dumps({"meta": rec, "formats": files["formats"], "jsonld_blocks": files["jsonld_blocks"]}).encode()),
        content_type="application/json", )
    if files["screenshot"]:
        bucket.blob(key + ".jpg").upload_from_string(files["screenshot"], content_type="image/jpeg")


async def main():
    task = int(os.environ.get("CLOUD_RUN_TASK_INDEX", 0)); tasks = int(os.environ.get("CLOUD_RUN_TASK_COUNT", 1))
    limit = int(os.environ.get("LIMIT", "0"))
    bq = bigquery.Client(project=PROJECT); gcs = storage.Client(project=PROJECT).bucket(BUCKET)
    sql = f"SELECT * FROM `{SAMPLE}` WHERE MOD(ABS(FARM_FINGERPRINT(sample_id)), {tasks}) = {task}"
    if os.environ.get("ONLY_CONTROL"):
        sql += " AND is_control"
    if limit:
        sql += f" LIMIT {limit}"
    rows = [dict(r) for r in bq.query(sql).result()]
    out = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox"])
        for row in rows:
            key = f"{RUN}/{VANTAGE}/{row['sample_id']}"
            if gcs.blob(key + ".json.gz").exists():
                continue
            try:
                rec, files = await capture(browser, row)
                save(gcs, rec, files)
            except Exception as e:
                rec, files = {"sample_id": row["sample_id"], "url": row["url"], "outcome": "worker_error",
                              "error": str(e)[:300], "vantage": VANTAGE, "run": RUN}, None
            if not files:
                gcs.blob(key + ".meta.json").upload_from_string(json.dumps(rec), content_type="application/json")
            out.append(rec)
        await browser.close()
    gcs.blob(f"{RUN}/{VANTAGE}/meta/task_{task:04d}.jsonl").upload_from_string(
        "\n".join(json.dumps(r, default=str) for r in out), content_type="application/json")
    print(f"task {task}: {len(out)} pages")


if __name__ == "__main__":
    asyncio.run(main())
