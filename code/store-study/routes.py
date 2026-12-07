"""The routes an agent can take to a store, each exposed as a set of tools.

Every storefront request signs with Web Bot Auth and checks robots.txt for the study's
user agent. Protocol requests carry the study's public agent profile.
"""
import json
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

import wba

KEY_HOST = "https://wba-keys-428466758526.us-central1.run.app"
PROFILE = f"{KEY_HOST}/ucp-profile.json"
UA_TOKEN = "ReadingBillAgent"
UA = f"Mozilla/5.0 (compatible; {UA_TOKEN}/1.0; +{KEY_HOST})"
FETCH_TIMEOUT = 45


class Blocked(Exception):
    """A step blocked by robots.txt or by the site; recorded as its own outcome."""


FINAL = {
    "name": "final_answer",
    "description": "Give the final answer to the task and stop.",
    "parameters": {"type": "object",
                   "properties": {"answer": {"type": "string",
                                             "description": "The answer, with any price in the store's currency."}},
                   "required": ["answer"]},
}


class Robots:
    def __init__(self, base):
        self.rp = urllib.robotparser.RobotFileParser()
        self.ok = True
        try:
            req = urllib.request.Request(urllib.parse.urljoin(base, "/robots.txt"),
                                         headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as r:
                self.rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except Exception:  # noqa: BLE001  no robots file means no restriction
            self.rp.parse([])

    def allowed(self, url):
        return self.rp.can_fetch(UA_TOKEN, url)


def signed_get(jwk, url):
    host = urllib.parse.urlsplit(url).netloc
    headers = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"}
    headers.update(wba.sign_request(jwk, host, KEY_HOST))
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as r:
            return r.status, r.read().decode("utf-8", "replace"), r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:2000], url


def _same_store(base, url):
    u = urllib.parse.urljoin(base, url)
    if urllib.parse.urlsplit(u).netloc != urllib.parse.urlsplit(base).netloc:
        raise Blocked(f"outside the store: {u}")
    return u


# ---------------------------------------------------------------- served HTML
class HtmlRoute:
    name = "html"

    def __init__(self, base, jwk):
        self.base, self.jwk, self.robots = base, jwk, Robots(base)
        self.tools = [{
            "name": "open_page",
            "description": "Fetch a page on this store and return its served HTML.",
            "parameters": {"type": "object", "properties": {"url": {"type": "string"}},
                           "required": ["url"]},
        }, FINAL]

    def run(self, name, args):
        url = _same_store(self.base, args.get("url", "/"))
        if not self.robots.allowed(url):
            raise Blocked(f"robots.txt disallows {url}")
        status, body, _ = signed_get(self.jwk, url)
        return f"HTTP {status}\n{body}"

    def close(self):
        pass


# ---------------------------------------------------------------- accessibility tree
class AxRoute:
    name = "ax"

    def __init__(self, base, jwk, browser):
        self.base, self.jwk, self.robots = base, jwk, Robots(base)
        self.ctx = browser.new_context(user_agent=UA, locale="en-US")
        self.page = self.ctx.new_page()
        host = urllib.parse.urlsplit(base).netloc

        def sign(route):
            req = route.request
            if urllib.parse.urlsplit(req.url).netloc == host:
                h = dict(req.headers)
                h.update(wba.sign_request(self.jwk, host, KEY_HOST))
                route.continue_(headers=h)
            else:
                route.continue_()

        self.page.route("**/*", sign)
        self.tools = [{
            "name": "open_page",
            "description": "Open a page on this store in a browser and return its accessibility tree.",
            "parameters": {"type": "object", "properties": {"url": {"type": "string"}},
                           "required": ["url"]},
        }, {
            "name": "click_link",
            "description": "Click the link or button with this accessible name on the current page and return the new accessibility tree.",
            "parameters": {"type": "object", "properties": {"name": {"type": "string"}},
                           "required": ["name"]},
        }, FINAL]

    def _snapshot(self):
        self.page.wait_for_timeout(2000)
        return f"URL {self.page.url}\n" + self.page.locator("body").aria_snapshot()

    def run(self, name, args):
        if name == "open_page":
            url = _same_store(self.base, args.get("url", "/"))
            if not self.robots.allowed(url):
                raise Blocked(f"robots.txt disallows {url}")
            self.page.goto(url, wait_until="load", timeout=FETCH_TIMEOUT * 1000)
            return self._snapshot()
        loc = self.page.get_by_role("link", name=args.get("name", "")).first
        if loc.count() == 0:
            loc = self.page.get_by_role("button", name=args.get("name", "")).first
        href = loc.get_attribute("href") if loc.count() else None
        if href:
            url = _same_store(self.base, href)
            if not self.robots.allowed(url):
                raise Blocked(f"robots.txt disallows {url}")
        loc.click(timeout=15000)
        self.page.wait_for_load_state("load", timeout=FETCH_TIMEOUT * 1000)
        return self._snapshot()

    def close(self):
        self.ctx.close()


# ---------------------------------------------------------------- Universal Commerce Protocol
READ_TOOLS = {"search_catalog", "lookup_catalog", "get_product", "ask_business"}
CART_TOOLS = {"create_cart", "get_cart", "update_cart"}


def rpc(host, path, method, params=None, rid=1):
    body = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None:
        body["params"] = params
    req = urllib.request.Request(f"https://{host}/{path}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode("utf-8", "replace")[:1500]}


class UcpRoute:
    name = "ucp"

    def __init__(self, base, cart=False):
        self.host = urllib.parse.urlsplit(base).netloc
        allowed = READ_TOOLS | (CART_TOOLS if cart else set())
        self.where = {}
        tools = []
        st, d = rpc(self.host, "api/ucp/mcp", "tools/list")
        for t in (d.get("result") or {}).get("tools", []):
            if t["name"] in allowed:
                tools.append({"name": t["name"], "description": t.get("description", ""),
                              "parameters": t.get("inputSchema") or {"type": "object"}})
                self.where[t["name"]] = "api/ucp/mcp"
        st, d = rpc(self.host, "api/mcp", "tools/list")
        for t in (d.get("result") or {}).get("tools", []):
            if t["name"] == "search_shop_policies_and_faqs":
                tools.append({"name": t["name"], "description": t.get("description", ""),
                              "parameters": t.get("inputSchema") or {"type": "object"}})
                self.where[t["name"]] = "api/mcp"
        if not tools:
            raise Blocked("no protocol tools answered")
        self.tools = tools + [FINAL]

    def run(self, name, args):
        path = self.where.get(name)
        if not path:
            return f"unknown tool {name}"
        args = dict(args or {})
        if path == "api/ucp/mcp":
            args["meta"] = {"ucp-agent": {"profile": PROFILE}}
        st, d = rpc(self.host, path, "tools/call", {"name": name, "arguments": args}, 2)
        if "result" in d:
            parts = d["result"].get("content", [])
            return "\n".join(p.get("text", json.dumps(p)) for p in parts) or json.dumps(d["result"])
        return f"HTTP {st} {json.dumps(d)[:1500]}"

    def close(self):
        pass
