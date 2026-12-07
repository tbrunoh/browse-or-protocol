"""Minimal model adapters with one internal message format (OpenAI chat style).

Keys are read from Secret Manager at start-up by the caller and passed in; they are never
logged. Every call returns the assistant message, tool calls and a usage record.
"""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

from prices import request_cost

TIMEOUT = 180
ANTHROPIC_WORKSPACE = os.environ.get("ANTHROPIC_WORKSPACE_ID", "")


class ModelError(Exception):
    pass


def _post(url, headers, body, retries=4):
    data = json.dumps(body).encode()
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            msg = e.read().decode()[:500]
            if e.code in (429, 500, 502, 503, 504, 529) and attempt < retries - 1:
                time.sleep(int(e.headers.get("Retry-After", 0) or 0) or 5 * (attempt + 1))
                continue
            raise ModelError(f"HTTP {e.code}: {msg}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < retries - 1:
                time.sleep(5 * (attempt + 1))
                continue
            raise ModelError(repr(e)) from None


def _usage(model, inp, cached, out, write=0):
    return {"model": model, "input": inp, "cached": cached, "cache_write": write,
            "output": out, "prompt_total": inp + cached + write,
            "cost": request_cost(model, inp, cached, out, write)}


# ---------------------------------------------------------------- Anthropic
def _to_anthropic(messages):
    out = []
    for m in messages:
        if m["role"] == "user":
            out.append({"role": "user", "content": [{"type": "text", "text": m["content"]}]})
        elif m["role"] == "assistant":
            blocks = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for tc in m.get("tool_calls") or []:
                blocks.append({"type": "tool_use", "id": tc["id"], "name": tc["name"],
                               "input": tc["arguments"]})
            out.append({"role": "assistant", "content": blocks})
        elif m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"],
                     "content": m["content"]}
            if out and out[-1]["role"] == "user" and out[-1]["content"][0]["type"] == "tool_result":
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
    # cache everything up to the last block, so each step re-reads history from cache
    if out:
        last = out[-1]["content"][-1]
        last["cache_control"] = {"type": "ephemeral"}
    return out


def call_anthropic(model, key, system, messages, tools, max_tokens=2048):
    body = {
        "model": model, "max_tokens": max_tokens,
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": _to_anthropic(messages),
        "tools": [{"name": t["name"], "description": t["description"],
                   "input_schema": t["parameters"]} for t in tools],
    }
    r = _post("https://api.anthropic.com/v1/messages",
              {"x-api-key": key, "anthropic-version": "2023-06-01",
               "anthropic-workspace-id": ANTHROPIC_WORKSPACE,
               "content-type": "application/json"}, body)
    text = "".join(b.get("text", "") for b in r["content"] if b["type"] == "text")
    calls = [{"id": b["id"], "name": b["name"], "arguments": b["input"]}
             for b in r["content"] if b["type"] == "tool_use"]
    u = r["usage"]
    usage = _usage(model, u.get("input_tokens", 0), u.get("cache_read_input_tokens", 0),
                   u.get("output_tokens", 0), u.get("cache_creation_input_tokens", 0))
    return {"role": "assistant", "content": text, "tool_calls": calls}, usage


# ---------------------------------------------------------------- OpenAI style
def _to_openai(messages):
    out = []
    for m in messages:
        if m["role"] == "assistant":
            msg = {"role": "assistant", "content": m.get("content") or None}
            if m.get("tool_calls"):
                msg["tool_calls"] = [{"id": tc["id"], "type": "function",
                                      "function": {"name": tc["name"],
                                                   "arguments": json.dumps(tc["arguments"])}}
                                     for tc in m["tool_calls"]]
            out.append(msg)
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out


def _openai_like(url, headers, api_model, price_model, system, messages, tools, extra):
    body = {"model": api_model,
            "messages": [{"role": "system", "content": system}] + _to_openai(messages),
            "tools": [{"type": "function", "function": t} for t in tools]}
    body.update(extra)
    r = _post(url, headers, body)
    msg = r["choices"][0]["message"]
    calls = []
    for tc in msg.get("tool_calls") or []:
        try:
            args = json.loads(tc["function"]["arguments"] or "{}")
        except json.JSONDecodeError:
            args = {"_unparsed": tc["function"]["arguments"]}
        calls.append({"id": tc["id"], "name": tc["function"]["name"], "arguments": args})
    u = r.get("usage", {})
    cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
    usage = _usage(price_model, u.get("prompt_tokens", 0) - cached, cached,
                   u.get("completion_tokens", 0))
    return {"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls}, usage


def call_openai(model, key, system, messages, tools, flex=True):
    extra = {"service_tier": "flex"} if flex else {}
    return _openai_like("https://api.openai.com/v1/chat/completions",
                        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                        model, f"{model}:flex" if flex else model, system, messages, tools, extra)


_TOKEN = {"value": None, "at": 0}


def gcloud_token():
    if time.time() - _TOKEN["at"] > 1800:
        for attempt in range(5):  # workers may call gcloud at the same moment
            r = subprocess.run(["gcloud", "auth", "print-access-token"], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip():
                break
            time.sleep(3 + 4 * attempt)
        r.check_returncode()
        _TOKEN["value"] = r.stdout.strip()
        _TOKEN["at"] = time.time()
    return _TOKEN["value"]


VERTEX_IDS = {"gemini-4-neon": "google/gemini-4-neon",
              "deepseek-v4.1-flash": "deepseek-ai/deepseek-v4.1-flash-maas"}


def call_vertex(model, project, system, messages, tools):
    url = (f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/"
           "endpoints/openapi/chat/completions")
    return _openai_like(url, {"Authorization": f"Bearer {gcloud_token()}",
                              "Content-Type": "application/json"},
                        VERTEX_IDS[model], model, system, messages, tools, {})


# ---------------------------------------------------------------- OpenAI Responses API
def call_openai_responses(model, key, system, messages, tools, flex=True):
    """Uses previous_response_id so reasoning state stays on the server between steps."""
    prev = None
    new_items = []
    for m in messages:
        if m["role"] == "assistant" and m.get("response_id"):
            prev, new_items = m["response_id"], []
        elif m["role"] == "user":
            new_items.append({"role": "user", "content": m["content"]})
        elif m["role"] == "tool":
            new_items.append({"type": "function_call_output", "call_id": m["tool_call_id"],
                              "output": m["content"]})
    body = {"model": model, "instructions": system, "input": new_items,
            "tools": [{"type": "function", "name": t["name"], "description": t["description"],
                       "parameters": t["parameters"], "strict": False} for t in tools]}
    if prev:
        body["previous_response_id"] = prev
    if flex:
        body["service_tier"] = "flex"
    r = _post("https://api.openai.com/v1/responses",
              {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, body)
    text, calls = "", []
    for o in r.get("output", []):
        if o.get("type") == "message":
            text += "".join(c.get("text", "") for c in o.get("content", []) if c.get("type") == "output_text")
        elif o.get("type") == "function_call":
            try:
                args = json.loads(o.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {"_unparsed": o.get("arguments")}
            calls.append({"id": o["call_id"], "name": o["name"], "arguments": args})
    u = r.get("usage", {})
    cached = (u.get("input_tokens_details") or {}).get("cached_tokens", 0) or 0
    usage = _usage(f"{model}:flex" if flex else model, u.get("input_tokens", 0) - cached, cached,
                   u.get("output_tokens", 0))
    return {"role": "assistant", "content": text, "tool_calls": calls, "response_id": r["id"]}, usage


# ---------------------------------------------------------------- Gemini native API
def call_gemini(model, project, system, messages, tools):
    """Native generateContent, replaying the model's own parts so thought signatures survive."""
    contents = []
    names = {}
    for m in messages:
        if m["role"] == "user":
            contents.append({"role": "user", "parts": [{"text": m["content"]}]})
        elif m["role"] == "assistant":
            contents.append({"role": "model", "parts": m["raw_parts"]})
            for tc in m.get("tool_calls") or []:
                names[tc["id"]] = tc["name"]
        elif m["role"] == "tool":
            part = {"functionResponse": {"name": names.get(m["tool_call_id"], "tool"),
                                         "response": {"content": m["content"]}}}
            if contents and contents[-1]["role"] == "user" and "functionResponse" in contents[-1]["parts"][0]:
                contents[-1]["parts"].append(part)
            else:
                contents.append({"role": "user", "parts": [part]})
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
            "tools": [{"functionDeclarations": [{"name": t["name"], "description": t["description"],
                                                 "parametersJsonSchema": t["parameters"]} for t in tools]}]}
    url = (f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/"
           f"publishers/google/models/{model}:generateContent")
    r = _post(url, {"Authorization": f"Bearer {gcloud_token()}", "Content-Type": "application/json"}, body)
    cand = (r.get("candidates") or [{}])[0]
    parts = cand.get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    calls = []
    for i, p in enumerate(parts):
        if "functionCall" in p:
            calls.append({"id": f"g{len(messages)}_{i}", "name": p["functionCall"]["name"],
                          "arguments": p["functionCall"].get("args", {})})
    u = r.get("usageMetadata", {})
    cached = u.get("cachedContentTokenCount", 0) or 0
    out = (u.get("candidatesTokenCount", 0) or 0) + (u.get("thoughtsTokenCount", 0) or 0)
    usage = _usage(model, (u.get("promptTokenCount", 0) or 0) - cached, cached, out)
    return {"role": "assistant", "content": text, "tool_calls": calls, "raw_parts": parts}, usage
