"""Uniform REST clients for the four models on Google Cloud (Vertex AI / Agent Platform), global endpoint."""
import os, time, json, random, threading
import requests, google.auth, google.auth.transport.requests

PROJECT = os.environ["GCP_PROJECT"]
BASE = f"https://aiplatform.googleapis.com/v1/projects/{PROJECT}/locations/global"
MODELS = {
    "claude": "claude-fable-5-2",
    "gemini": "gemini-4-neon",
    "grok": "xai/grok-4.7",
    "deepseek": "deepseek-ai/deepseek-v4.1-flash-maas",
    "gpt": "gpt-6.2-astra",
}
_creds = None
_lock = threading.Lock()
def token():
    global _creds
    with _lock:
        if _creds is None:
            _creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        if not _creds.valid or (_creds.expiry and (_creds.expiry.timestamp() - time.time()) < 300):
            _creds.refresh(google.auth.transport.requests.Request())
        return _creds.token

def _post(url, body, timeout=600):
    for attempt in range(8):
        r = requests.post(url, json=body, timeout=timeout, headers={"Authorization": f"Bearer {token()}", "Content-Type": "application/json"})
        if r.status_code == 401 and attempt < 2:
            with _lock: _creds.refresh(google.auth.transport.requests.Request())
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(min(120, 2 ** attempt + random.random() * 3)); continue
        return r
    return r

def ask(model, system, user, max_tokens=2048):
    """Returns dict(text, input_tokens, output_tokens, reasoning_tokens, status, error)."""
    t0 = time.time()
    if model == "claude":
        body = {"max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]}
        if os.environ.get("ANTHROPIC_API_KEY"):
            # Anthropic API directly (Vertex quota for Claude was declined); key injected from Secret Manager at runtime
            body["model"] = MODELS[model]
            r = None
            for attempt in range(8):
                r = requests.post("https://api.anthropic.com/v1/messages", json=body, timeout=600,
                                  headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                                           "anthropic-workspace-id": os.environ.get("ANTHROPIC_WORKSPACE_ID", ""),
                                           "content-type": "application/json"})
                if r.status_code in (429, 500, 502, 503, 504, 529):
                    time.sleep(min(120, 2 ** attempt + random.random() * 3)); continue
                break
        else:
            body["anthropic_version"] = "vertex-2023-10-16"
            r = _post(f"{BASE}/publishers/anthropic/models/{MODELS[model]}:rawPredict", body)
        if r.status_code != 200: return {"status": r.status_code, "error": r.text[:400], "secs": time.time() - t0}
        j = r.json(); u = j.get("usage", {})
        text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
        return {"status": 200, "text": text, "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
                "reasoning_tokens": None, "stop": j.get("stop_reason"), "secs": time.time() - t0}
    if model == "gemini":
        url = f"{BASE}/publishers/google/models/{MODELS[model]}:generateContent"
        body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"maxOutputTokens": max_tokens * 4}}
        r = _post(url, body)
        if r.status_code != 200: return {"status": r.status_code, "error": r.text[:400], "secs": time.time() - t0}
        j = r.json(); u = j.get("usageMetadata", {})
        c = (j.get("candidates") or [{}])[0]
        text = "".join(p.get("text", "") for p in c.get("content", {}).get("parts", []) if not p.get("thought"))
        return {"status": 200, "text": text, "input_tokens": u.get("promptTokenCount"), "output_tokens": u.get("candidatesTokenCount"),
                "reasoning_tokens": u.get("thoughtsTokenCount"), "stop": c.get("finishReason"), "secs": time.time() - t0}
    if model == "gpt":
        body = {"model": MODELS[model], "instructions": system, "input": user, "max_output_tokens": max_tokens * 4}
        r = None
        for attempt in range(8):
            r = requests.post("https://api.openai.com/v1/responses", json=body, timeout=600,
                              headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}", "Content-Type": "application/json"})
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(min(120, 2 ** attempt + random.random() * 3)); continue
            break
        if r.status_code != 200: return {"status": r.status_code, "error": r.text[:400], "secs": time.time() - t0}
        j = r.json(); u = j.get("usage", {})
        text = "".join(c.get("text", "") for o in j.get("output", []) if o.get("type") == "message" for c in o.get("content", []) if c.get("type") == "output_text")
        return {"status": 200, "text": text, "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
                "reasoning_tokens": (u.get("output_tokens_details") or {}).get("reasoning_tokens"), "stop": j.get("status"), "secs": time.time() - t0}
    url = f"{BASE}/endpoints/openapi/chat/completions"
    body = {"model": MODELS[model], "max_tokens": max_tokens * 4,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    r = _post(url, body)
    if r.status_code != 200: return {"status": r.status_code, "error": r.text[:400], "secs": time.time() - t0}
    j = r.json(); u = j.get("usage", {}); ch = (j.get("choices") or [{}])[0]
    rt = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    return {"status": 200, "text": ch.get("message", {}).get("content") or "", "input_tokens": u.get("prompt_tokens"),
            "output_tokens": u.get("completion_tokens"), "reasoning_tokens": rt, "stop": ch.get("finish_reason"), "secs": time.time() - t0}

if __name__ == "__main__":
    for m in MODELS:
        print(m, json.dumps(ask(m, "Answer briefly.", "What is 2+2? Reply with the digit only.", 256))[:300])
