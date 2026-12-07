"""Web Bot Auth (HTTP Message Signatures, RFC 9421) helpers for the study.

The private key is an Ed25519 JWK held in Secret Manager; it is passed in by the
caller and never written to disk or printed.
"""
import base64
import hashlib
import json
import os
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def b64u_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def public_jwk(jwk: dict) -> dict:
    return {"kty": "OKP", "crv": "Ed25519", "x": jwk["x"]}


def thumbprint(jwk: dict) -> str:
    """RFC 7638 thumbprint of an OKP key (members in lexicographic order)."""
    canon = json.dumps({"crv": "Ed25519", "kty": "OKP", "x": jwk["x"]},
                       separators=(",", ":"), sort_keys=True)
    return b64u(hashlib.sha256(canon.encode()).digest())


def load_key(jwk: dict) -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(b64u_dec(jwk["d"]))


def new_jwk() -> dict:
    from cryptography.hazmat.primitives import serialization
    k = Ed25519PrivateKey.generate()
    d = k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                        serialization.NoEncryption())
    x = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {"kty": "OKP", "crv": "Ed25519", "x": b64u(x), "d": b64u(d)}


def _params(components, created, expires, keyid, tag, nonce=None):
    comp = " ".join(components)
    p = f"({comp});created={created};expires={expires};keyid=\"{keyid}\";alg=\"ed25519\""
    if nonce:
        p += f";nonce=\"{nonce}\""
    p += f";tag=\"{tag}\""
    return p


def sign_request(jwk: dict, authority: str, agent_url: str, ttl: int = 60) -> dict:
    """Headers for an outgoing request signed with tag web-bot-auth."""
    created = int(time.time())
    expires = created + ttl
    keyid = thumbprint(jwk)
    agent_header = f"\"{agent_url}\""
    nonce = b64u(os.urandom(16))
    params = _params(['"@authority"', '"signature-agent"'], created, expires, keyid,
                     "web-bot-auth", nonce)
    base = (f'"@authority": {authority.lower()}\n'
            f'"signature-agent": {agent_header}\n'
            f'"@signature-params": {params}')
    sig = load_key(jwk).sign(base.encode())
    return {
        "Signature-Agent": agent_header,
        "Signature-Input": f"sig1={params}",
        "Signature": f"sig1=:{base64.b64encode(sig).decode()}:",
    }


def sign_directory(jwk: dict, authority: str, ttl: int = 300) -> dict:
    """Headers for the key directory response (tag http-message-signatures-directory)."""
    created = int(time.time())
    expires = created + ttl
    keyid = thumbprint(jwk)
    params = _params(['"@authority";req'], created, expires, keyid,
                     "http-message-signatures-directory")
    base = (f'"@authority";req: {authority.lower()}\n'
            f'"@signature-params": {params}')
    sig = load_key(jwk).sign(base.encode())
    return {
        "Signature-Input": f"binding0={params}",
        "Signature": f"binding0=:{base64.b64encode(sig).decode()}:",
    }
