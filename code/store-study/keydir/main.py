"""Tiny Cloud Run service that publishes the study's Web Bot Auth key directory.

The private JWK arrives through the WBA_KEY environment variable, mapped from
Secret Manager at deploy time. Only the public key is ever served.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

import wba

JWK = json.loads(os.environ["WBA_KEY"])
DIR_PATH = "/.well-known/http-message-signatures-directory"
ABOUT = (
    "<!doctype html><meta charset='utf-8'><title>Reading Bill agent study</title>"
    "<body style='font-family:system-ui;max-width:640px;margin:48px auto;line-height:1.5'>"
    "<h1>Reading Bill agent study</h1>"
    "<p>This host publishes the signing keys of a research agent that measures how many "
    "tokens AI agents spend to read web pages and to complete simple, read-only shopping "
    "lookups. The agent signs every request with Web Bot Auth, follows robots.txt and each "
    "site's agent instructions, and runs one request per site at a time.</p>"
    "<p>The study is personal research by Tom Bruno and is not tied to his employer. "
    "Details and contact: <a href='https://tbrunoh.github.io'>tbrunoh.github.io</a>.</p>"
    f"<p>Key directory: <a href='{DIR_PATH}'>{DIR_PATH}</a></p></body>"
)


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype, extra=None):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=3600")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_GET(self):
        host = self.headers.get("Host", "")
        if self.path.split("?")[0] == DIR_PATH:
            body = json.dumps({"keys": [wba.public_jwk(JWK)]})
            self._send(200, body, "application/http-message-signatures-directory+json",
                       wba.sign_directory(JWK, host))
        elif self.path.split("?")[0] == "/ucp-profile.json" and os.environ.get("UCP_PROFILE"):
            self._send(200, os.environ["UCP_PROFILE"], "application/json")
        elif self.path in ("/", "/index.html"):
            self._send(200, ABOUT, "text/html; charset=utf-8")
        else:
            self._send(404, "not found", "text/plain")

    do_HEAD = do_GET

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    HTTPServer(("", int(os.environ.get("PORT", "8080"))), H).serve_forever()
