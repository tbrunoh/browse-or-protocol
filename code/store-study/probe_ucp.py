"""Probe a Shopify store's MCP endpoints: list tools and try one catalogue call.

Usage: python3 probe_ucp.py www.allbirds.com
"""
import json
import sys
import urllib.request

PROFILE = sys.argv[2] if len(sys.argv) > 2 else "https://shopify.dev/ucp/agent-profiles/2026-04-08/valid-with-capabilities.json"
UA = "ReadingBillStudy/0.1 (+https://tbrunoh.github.io; research, contact via site)"


def rpc(host, path, method, params=None, rid=1):
    body = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None:
        body["params"] = params
    req = urllib.request.Request(
        f"https://{host}/{path}",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": UA},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:400]
    except Exception as e:  # noqa: BLE001
        return None, repr(e)[:400]


def main(host):
    for path in ("api/mcp", "api/ucp/mcp"):
        st, d = rpc(host, path, "tools/list")
        print(f"== {path} tools/list status={st}")
        if isinstance(d, dict) and "result" in d:
            tools = d["result"].get("tools", [])
            print("  tools:", [t["name"] for t in tools])
            for t in tools:
                if t["name"] in ("search_catalog", "search_shop_catalog"):
                    print("  schema:", json.dumps(t.get("inputSchema"))[:700])
        else:
            print("  ", str(d)[:300])
    for path, name, args in (
        ("api/ucp/mcp", "search_catalog", {"query": "shoes"}),
        ("api/ucp/mcp", "search_catalog", {"meta": {"ucp-agent": {"profile": PROFILE}}, "catalog": {"query": "shoes"}}),
        ("api/mcp", "search_shop_policies_and_faqs", {"query": "return policy"}),
    ):
        st, d = rpc(host, path, "tools/call", {"name": name, "arguments": args}, 2)
        print(f"== {path} tools/call {name} status={st}")
        print("  ", json.dumps(d)[:700] if isinstance(d, dict) else str(d)[:400])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "www.allbirds.com")
