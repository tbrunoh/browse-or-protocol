"""Estimator study, Set B labels from the crawl's response bodies: served HTML, visible text and markdown token counts.

Same counting as The Reading Bill (o200k_base and DeepSeek V3 tokenizers, same visible-text rule); markdown is
trafilatura on the served HTML with the crawler's settings. One Cloud Run task per shard; one JSONL file per shard in GCS.
"""
import os, re, json, time
os.environ.pop("CLOUDSDK_AUTH_ACCESS_TOKEN", None)
import tiktoken, trafilatura
from lxml import html as lxml_html
from tokenizers import Tokenizer
from google.cloud import bigquery, storage

PROJECT = os.environ["GCP_PROJECT"]; SRC = os.environ["SRC"]; OUTP = os.environ["OUTP"]; BUCKET = os.environ["BUCKET"]
ENC = tiktoken.get_encoding("o200k_base")
DS = Tokenizer.from_pretrained("deepseek-ai/DeepSeek-V3")
DROP = {"script", "style", "noscript", "template", "svg", "head", "iframe", "canvas"}
WS = re.compile(r"\s+"); CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def visible_text(body):
    try:
        doc = lxml_html.fromstring(CTRL.sub("", body))
        for el in list(doc.iter()):
            if isinstance(el.tag, str) and el.tag.lower() in DROP:
                el.drop_tree()
        return WS.sub(" ", doc.text_content()).strip()
    except Exception:
        return ""


def ds_count(text):
    def safe(t, size):
        try:
            return len(DS.encode(t, add_special_tokens=False).ids)
        except Exception:
            if size <= 500:
                return None
            half = size // 2
            parts = [safe(t[i:i + half], half) for i in range(0, len(t), half)]
            return None if None in parts else sum(parts)
    return sum(safe(text[i:i + 20000], 20000) or 0 for i in range(0, len(text), 20000))


def count(text):
    text = text or ""
    return len(ENC.encode(text, disallowed_special=())), ds_count(text)


def html_lang(body):
    m = re.search(r"<html[^>]*\blang=[\"']?([A-Za-z\-]+)", body[:5000], re.I)
    return m.group(1).lower() if m else ""


def main():
    task = int(os.environ.get("CLOUD_RUN_TASK_INDEX", 0))
    blob = storage.Client(project=PROJECT).bucket(BUCKET).blob(f"{OUTP}/shard_{task:04d}.jsonl")
    if blob.exists():
        print("done already"); return
    rows = bigquery.Client(project=PROJECT).query(
        f"SELECT sample_id, page, region, cc, is_root_page, response_body FROM `{SRC}` WHERE shard = {task}").result(page_size=200)
    out, t0 = [], time.time()
    for r in rows:
        body = r.response_body or ""
        text = visible_text(body)
        try:
            md = trafilatura.extract(body, output_format="markdown", include_links=True, include_tables=True, favor_recall=True) or ""
        except Exception:
            md = ""
        ro, rd = count(body); to, td = count(text); mo, md_ = count(md)
        out.append({"sample_id": r.sample_id, "page": r.page, "region": r.region, "cc": r.cc, "is_root_page": r.is_root_page,
                    "html_lang": html_lang(body), "body_chars": len(body), "text_chars": len(text), "md_chars": len(md),
                    "raw_o200k": ro, "raw_deepseek_v3": rd, "text_o200k": to, "text_deepseek_v3": td, "md_o200k": mo, "md_deepseek_v3": md_})
    blob.upload_from_string("\n".join(json.dumps(x) for x in out), content_type="application/json")
    print(f"task {task}: {len(out)} pages in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
