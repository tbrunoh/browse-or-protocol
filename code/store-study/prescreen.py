"""Prescreen candidate stores before sampling: product feed size, theme, and page weight.

Page weight is the accessibility tree tokens (o200k_base) of the store's home page, rendered
once with the same signed browser the agent uses. It is measured here, before any agent run,
and not measured again. Writes prescreen.jsonl (one line per candidate; resumable).

Usage: python3 prescreen.py candidates.json prescreen.jsonl --workers 8
"""
import argparse
import json
import os
import re
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import routes


def secret(name):
    return subprocess.run(["gcloud", "secrets", "versions", "access", "latest", f"--secret={name}"],
                          capture_output=True, text=True, check=True).stdout.strip()


JWK = None


def init(jwk):
    global JWK
    JWK = jwk


def screen(cand):
    import tiktoken
    from playwright.sync_api import sync_playwright
    base = cand["base"]
    out = dict(cand, ts=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    try:
        robots = routes.Robots(base)
        feed = base.rstrip("/") + "/products.json?limit=250"
        if not robots.allowed(feed) or not robots.allowed(base):
            return dict(out, ok=False, why="robots")
        st, body, _ = routes.signed_get(JWK, feed)
        if st != 200:
            return dict(out, ok=False, why=f"feed HTTP {st}")
        prods = json.loads(body).get("products", [])
        if len(prods) < 3:
            return dict(out, ok=False, why="fewer than 3 products")
        out["catalogue"] = len(prods)  # capped at 250 by the feed page size
        st, html, final = routes.signed_get(JWK, base)
        if routes.urllib.parse.urlsplit(final).netloc != routes.urllib.parse.urlsplit(base).netloc:
            return dict(out, ok=False, why=f"redirects to {final}")
        m = re.search(r'Shopify\.theme\s*=\s*(\{.*?\});', html, re.S)
        theme = None
        if m:
            t = re.search(r'"schema_name"\s*:\s*"([^"]*)"', m.group(1)) or re.search(r'"name"\s*:\s*"([^"]*)"', m.group(1))
            theme = t.group(1) if t else None
        out["theme"] = theme
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            ax = routes.AxRoute(base, JWK, b)
            try:
                snap = ax.run("open_page", {"url": base})
            finally:
                ax.close()
                b.close()
        enc = tiktoken.get_encoding("o200k_base")
        out["page_weight"] = len(enc.encode(snap))
        out["ok"] = True
    except routes.Blocked as e:
        out.update(ok=False, why=f"blocked: {e}")
    except Exception as e:  # noqa: BLE001
        out.update(ok=False, why=f"{type(e).__name__}: {str(e)[:200]}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cands")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    cands = json.load(open(a.cands))
    seen = set()
    if os.path.exists(a.out):
        for line in open(a.out):
            try:
                seen.add(json.loads(line)["base"])
            except Exception:  # noqa: BLE001
                pass
    todo = [c for c in cands if c["base"] not in seen]
    print(len(todo), "candidates to screen", flush=True)
    jwk = json.loads(secret("web-bot-auth-key"))  # read once, in the parent
    with ProcessPoolExecutor(a.workers, initializer=init, initargs=(jwk,)) as ex:
        futs = [ex.submit(screen, c) for c in todo]
        n = 0
        for f in as_completed(futs):
            r = f.result()
            n += 1
            with open(a.out, "a") as fh:
                fh.write(json.dumps(r) + "\n")
            if n % 25 == 0:
                print(time.strftime("%H:%M:%S"), n, "screened", flush=True)


if __name__ == "__main__":
    main()
