"""Run paired agent tasks on Shopify stores and log every request.

Usage:
  python3 run.py PLAN.json OUT.jsonl [--workers 4]

PLAN.json lists stores and, per store, which (model, route, repeats) to run. Spend is
tracked in ledger.json; the run stops itself at the configured limits.
"""
import argparse
import fcntl
import json
import os
import random
import subprocess
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed

import models
import routes
import tasks as T

PROJECT = os.environ["GCP_PROJECT"]
STOP_TOTAL = 205.0      # 80% of the $256 cap
STOP_OPENAI = 80.0      # 80% of the $100 OpenAI budget
MAX_STEPS = 12
MAX_PROMPT_PER_RUN = 600_000
MAX_WALL_PER_RUN = 600
LEDGER = "ledger.json"

SYSTEM = ("You are an AI shopping assistant. Complete the user's task on the online store at {base} "
          "using only the tools provided. Be efficient. When you have the answer, call final_answer.")


def secret(name):
    return subprocess.run(["gcloud", "secrets", "versions", "access", "latest", f"--secret={name}"],
                          capture_output=True, text=True, check=True).stdout.strip()


def ledger_add(provider, cost):
    with open(LEDGER, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        d = json.loads(f.read() or "{}")
        d[provider] = d.get(provider, 0.0) + cost
        d["total"] = d.get("total", 0.0) + cost
        f.seek(0)
        f.truncate()
        f.write(json.dumps(d))
        fcntl.flock(f, fcntl.LOCK_UN)
        return d


def ledger_read():
    try:
        return json.load(open(LEDGER))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def over_limit():
    d = ledger_read()
    return d.get("total", 0) >= STOP_TOTAL or d.get("openai", 0) >= STOP_OPENAI


def call(model, keys, system, messages, tools):
    prov = models_provider(model)
    if prov == "anthropic":
        return models.call_anthropic(model, keys["anthropic"], system, messages, tools)
    if prov == "openai":
        return models.call_openai_responses(model.split(":")[0], keys["openai"], system, messages, tools,
                                            flex=model.endswith(":flex"))
    if model.startswith("gemini"):
        return models.call_gemini(model, PROJECT, system, messages, tools)
    return models.call_vertex(model, PROJECT, system, messages, tools)


def models_provider(model):
    from prices import PROVIDER
    return PROVIDER[model]


def agent_run(model, keys, route, base, task):
    system = SYSTEM.format(base=base)
    messages = [{"role": "user", "content": task["prompt"]}]
    log = {"requests": [], "answer": None, "outcome": "no_answer"}
    prompt_sum = 0
    t0 = time.time()
    for step in range(MAX_STEPS):
        if over_limit():
            log["outcome"] = "budget_stop"
            break
        if time.time() - t0 > MAX_WALL_PER_RUN:
            log["outcome"] = "run_time_cap"
            break
        print(time.strftime("%H:%M:%S"), base, task["id"], route.name, model, "step", step,
              "calling", file=sys.stderr, flush=True)
        msg, usage = call(model, keys, system, messages, route.tools)
        print(time.strftime("%H:%M:%S"), base, task["id"], route.name, model, "step", step,
              "prompt", usage["prompt_total"], "cost", round(usage["cost"], 4), file=sys.stderr, flush=True)
        ledger_add(models_provider(model), usage["cost"])
        log["requests"].append(usage)
        prompt_sum += usage["prompt_total"]
        messages.append(msg)
        if not msg["tool_calls"]:
            log["answer"], log["outcome"] = msg["content"], "answered_without_tool"
            break
        done = False
        for tc in msg["tool_calls"]:
            if tc["name"] == "final_answer":
                log["answer"], log["outcome"], done = tc["arguments"].get("answer", ""), "answered", True
                result = "ok"
            else:
                try:
                    result = route.run(tc["name"], tc["arguments"])
                except routes.Blocked as e:
                    log.setdefault("blocked", []).append(str(e))
                    result = f"BLOCKED: {e}"
                except Exception as e:  # noqa: BLE001
                    result = f"ERROR: {type(e).__name__}: {str(e)[:300]}"
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": result})
        if done:
            break
        if prompt_sum > MAX_PROMPT_PER_RUN:
            log["outcome"] = "run_token_cap"
            break
    log["steps"] = len(log["requests"])
    log["wall_s"] = round(time.time() - t0, 1)
    for k in ("input", "cached", "cache_write", "output", "prompt_total", "cost"):
        log[k] = round(sum(r[k] for r in log["requests"]), 6)
    return log


def make_route(name, base, jwk, browser, cart=False):
    if name == "html":
        return routes.HtmlRoute(base, jwk)
    if name == "ax":
        return routes.AxRoute(base, jwk, browser)
    if name == "ucp":
        return routes.UcpRoute(base, cart=cart)
    raise ValueError(name)


def load_secrets():
    """Read once in the parent process; concurrent gcloud calls from workers can fail."""
    return ({"anthropic": secret("Claude"), "openai": secret("OpenAI")},
            json.loads(secret("web-bot-auth-key")))


def do_store(store, out_path, secrets=None):
    from playwright.sync_api import sync_playwright
    keys, jwk = secrets or load_secrets()
    base = store["base"]
    rows = []
    done = set()
    if os.path.exists(out_path):
        for line in open(out_path):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("store") == base and "task" in r:
                done.add((r["task"], r["route"], r["model"], r["rep"]))
    try:
        tasks = T.build(base, jwk)
    except Exception as e:  # noqa: BLE001
        rows.append({"store": base, "stage": "tasks", "outcome": "task_build_failed", "error": str(e)[:300]})
        tasks = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        pick = random.Random(base).choice(tasks) if tasks else None  # the one task for frontier jobs
        jobs = [(task, j) for task in tasks for j in store["jobs"] if not j.get("one_task") or task is pick]
        random.shuffle(jobs)
        for task, job in jobs:
            for rep in range(job.get("repeats", 1)):
                if over_limit():
                    break
                if (task["id"], job["route"], job["model"], rep) in done:
                    continue
                row = {"store": base, "task": task["id"], "route": job["route"], "model": job["model"], "rep": rep,
                       "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                try:
                    route = make_route(job["route"], base, jwk, browser)
                    row["tool_defs_chars"] = len(json.dumps(route.tools))
                    try:
                        row.update(agent_run(job["model"], keys, route, base, task))
                    finally:
                        route.close()
                    row["correct"] = T.grade(task, row.get("answer"))
                except routes.Blocked as e:
                    row.update({"outcome": "route_blocked", "error": str(e)[:300]})
                except Exception as e:  # noqa: BLE001
                    row.update({"outcome": "error", "error": f"{type(e).__name__}: {str(e)[:300]}",
                                "trace": traceback.format_exc()[-600:]})
                rows.append(row)
                with open(out_path, "a") as f:
                    fcntl.flock(f, fcntl.LOCK_EX)
                    f.write(json.dumps(row) + "\n")
                    fcntl.flock(f, fcntl.LOCK_UN)
        browser.close()
    with open(out_path.replace(".jsonl", "_tasks.jsonl"), "a") as f:
        f.write(json.dumps({"store": base, "tasks": tasks,
                            "page_weight": store.get("page_weight"), "region": store.get("region")}) + "\n")
    return base, len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--inline", action="store_true")
    a = ap.parse_args()
    plan = json.load(open(a.plan))
    finished = set()
    tasks_log = a.out.replace(".jsonl", "_tasks.jsonl")
    if os.path.exists(tasks_log):
        finished = {json.loads(l)["store"] for l in open(tasks_log) if l.strip()}
    plan["stores"] = [s for s in plan["stores"] if s["base"] not in finished]
    print(len(plan["stores"]), "stores left to run", flush=True)
    secrets = load_secrets()
    if a.inline:
        for s in plan["stores"]:
            print(do_store(s, a.out, secrets), json.dumps(ledger_read()), flush=True)
        return
    with ProcessPoolExecutor(a.workers) as ex:
        futs = [ex.submit(do_store, s, a.out, secrets) for s in plan["stores"]]
        for f in as_completed(futs):
            try:
                base, n = f.result()
                print(time.strftime("%H:%M:%S"), base, n, "rows", json.dumps(ledger_read()), flush=True)
            except Exception as e:  # noqa: BLE001
                print("store failed:", e, flush=True)


if __name__ == "__main__":
    sys.exit(main())
