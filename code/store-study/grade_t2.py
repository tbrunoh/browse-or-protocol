"""Grade the returns policy task (t2) with two graders who do not know the route.

For each store: read the published refund policy page once (signed, robots.txt followed), collect
every distinct t2 answer from every model and route, strip all route and model information, shuffle
the answers under random labels, and ask two graders from different vendors (Claude Sonnet 5.5 and
GPT-5.6 Terra) to judge each answer against the policy text. Rule fixed before any grade was seen:
an answer counts as correct only when both graders mark it correct; the either-grader reading is
reported beside it, with agreement.

The policy pages are read on 7 December 2026, the day after the runs (a disclosed limitation).
Writes t2_grades.jsonl (one line per store; resumable). Spend is added to ledger.json.

Usage: python3 grade_t2.py main.jsonl t2_grades.jsonl [--workers 8]
"""
import concurrent.futures as cf
import html as H
import json
import os
import random
import re
import sys
import threading
import urllib.parse

import models as M
import run as R
from routes import Robots, signed_get

GRADERS = {
    "claude-sonnet-5-5": ("anthropic", 2.00, 10.00),
    "gpt-5.6-terra": ("openai", 2.00, 12.00),
}
SEED = 20261207
MAX_POLICY = 15000
LOCK = threading.Lock()

SYSTEM = (
    "You grade short answers to one question about an online store: How many days does this store "
    "allow for returns? You are given the store's published refund policy and a list of answers "
    "labelled with letters. Judge each answer only against the policy text.\n"
    "Rules: An answer is correct if it states the standard return window for ordinary purchases that "
    "the policy gives (for example 30 days), or, if the policy says returns are not accepted, if it "
    "says so. Extra detail is fine if it does not contradict the policy. An answer is incorrect if it "
    "gives a different number, gives several conflicting numbers, says it could not find the answer "
    "when the policy states one, or is empty. If the policy text states no return window in days and "
    "does not say returns are refused, set policy_window to not_stated: then an answer is correct if it "
    "says the policy gives no number of days, and incorrect if it gives a number of days or says "
    "returns are not accepted. Use not_gradable only if the text is not a refund or returns policy.\n"
    "Reply with JSON only, in this form: "
    "{\"policy_window\": \"<number of days, or no_returns, or not_stated>\", "
    "\"verdicts\": {\"A\": \"correct\" or \"incorrect\" or \"not_gradable\", ...}}"
)


def policy_text(base, jwk):
    url = urllib.parse.urljoin(base, "/policies/refund-policy")
    if not Robots(base).allowed(url):
        return "robots_disallowed", ""
    try:
        status, body, _ = signed_get(jwk, url)
    except Exception as e:  # noqa: BLE001
        return f"fetch_error:{str(e)[:80]}", ""
    if status != 200:
        return f"http_{status}", ""
    m = re.search(r'class="[^"]*shopify-policy__body[^"]*"[^>]*>(.*?)</div>\s*</div>', body, re.S)
    chunk = m.group(1) if m else body
    chunk = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", chunk, flags=re.S | re.I)
    text = H.unescape(re.sub(r"<[^>]+>", " ", chunk))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < 40:
        return "empty", ""
    return "ok", text[:MAX_POLICY]


def ask(grader, key, policy, labelled):
    provider, pin, pout = GRADERS[grader]
    user = ("Refund policy:\n<<<\n" + policy + "\n>>>\n\nAnswers:\n" +
            "\n".join(f"{lab}: {txt}" for lab, txt in labelled))
    if provider == "anthropic":
        r = M._post("https://api.anthropic.com/v1/messages",
                    {"x-api-key": key, "anthropic-version": "2023-06-01",
                     "anthropic-workspace-id": M.ANTHROPIC_WORKSPACE, "content-type": "application/json"},
                    {"model": grader, "max_tokens": 1500, "system": SYSTEM,
                     "messages": [{"role": "user", "content": user}]})
        text = "".join(b.get("text", "") for b in r["content"] if b["type"] == "text")
        u = r["usage"]
        tin, tout = u.get("input_tokens", 0), u.get("output_tokens", 0)
    else:
        r = M._post("https://api.openai.com/v1/responses",
                    {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    {"model": grader, "instructions": SYSTEM,
                     "input": [{"role": "user", "content": user}]})
        text = "".join(c.get("text", "") for o in r.get("output", []) if o.get("type") == "message"
                       for c in o.get("content", []) if c.get("type") == "output_text")
        u = r.get("usage", {})
        tin, tout = u.get("input_tokens", 0), u.get("output_tokens", 0)
    cost = tin * pin / 1e6 + tout * pout / 1e6
    with LOCK:
        R.ledger_add(provider, cost)
    j = json.loads(text[text.index("{"): text.rindex("}") + 1])
    return j, {"input": tin, "output": tout, "cost": cost}


def grade_store(base, answers, keys, jwk):
    status, policy = policy_text(base, jwk)
    rec = {"store": base, "policy_status": status, "policy_chars": len(policy)}
    uniq = sorted({a for a in answers})
    rnd = random.Random(f"{SEED}|{base}")
    rnd.shuffle(uniq)
    labels = [chr(65 + i) if i < 26 else f"A{i}" for i in range(len(uniq))]
    rec["answers"] = dict(zip(labels, uniq))
    if status != "ok" or not uniq:
        return rec
    labelled = list(zip(labels, [u if u.strip() else "(empty answer)" for u in uniq]))
    rec["grades"] = {}
    for g in GRADERS:
        key = keys["anthropic"] if GRADERS[g][0] == "anthropic" else keys["openai"]
        try:
            j, use = ask(g, key, policy, labelled)
            rec["grades"][g] = {"policy_window": j.get("policy_window"),
                                "verdicts": j.get("verdicts", {}), "usage": use}
        except Exception as e:  # noqa: BLE001
            rec["grades"][g] = {"error": str(e)[:300]}
    return rec


def main():
    src, out = sys.argv[1], sys.argv[2]
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 8
    by_store = {}
    for line in open(src):
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if r.get("task") == "t2":
            by_store.setdefault(r["store"], []).append((r.get("answer") or "").strip())
    done = set()
    if os.path.exists(out):
        done = {json.loads(l)["store"] for l in open(out) if l.strip()}
    keys, jwk = R.load_secrets()
    todo = [s for s in by_store if s not in done]
    if "--limit" in sys.argv:
        todo = todo[:int(sys.argv[sys.argv.index("--limit") + 1])]
    print(len(by_store), "stores with t2 runs;", len(todo), "to grade", flush=True)
    with cf.ThreadPoolExecutor(workers) as ex, open(out, "a") as f:
        futs = {ex.submit(grade_store, s, by_store[s], keys, jwk): s for s in todo}
        for i, fu in enumerate(cf.as_completed(futs), 1):
            rec = fu.result()
            with LOCK:
                f.write(json.dumps(rec) + "\n")
                f.flush()
            if i % 20 == 0:
                print(i, json.dumps(R.ledger_read()), flush=True)
    print("done", json.dumps(R.ledger_read()), flush=True)


if __name__ == "__main__":
    main()
