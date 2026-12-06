"""Who makes a request: a bearer token (a JWT) signed by the identity provider with HS256,
checked with hmac against the shared key. The spec knows a User only by its email; the
token carries it. AUTH_SECRET: the key shared with the provider; AUTH_ISSUER and
AUTH_AUDIENCE: what the token must say about who issued it and for whom. Under sic's
gates (SIC_DRIVER set) without AUTH_SECRET, a key made for this process only signs the
gate's sessions (session.py) and nothing else accepts them.

The standard library has HMAC and no elliptic curves: a provider that signs with ES256
or RS256 needs a library for it (PyJWT with cryptography), which this project, standard
library only, does not take."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

_TEST_KEY = secrets.token_bytes(32)


def secret() -> bytes | None:
    """The key: AUTH_SECRET, or under sic's gates a key of this process."""
    if os.environ.get("AUTH_SECRET"):
        return os.environ["AUTH_SECRET"].encode()
    return _TEST_KEY if os.environ.get("SIC_DRIVER") else None


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(claims: dict, key: bytes) -> str:
    """A token with these claims, signed with HS256."""
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps(claims).encode())
    mac = hmac.new(key, f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{_b64(mac)}"


def verify(token: str, key: bytes, issuer: str | None = None, audience: str | None = None, now: float | None = None):
    """The claims of a valid token, or None: a wrong signature or algorithm, expired, not
    yet valid, from another issuer or for another audience."""
    try:
        head, body, mac = token.split(".")
        if json.loads(_unb64(head)).get("alg") != "HS256":
            return None
        want = hmac.new(key, f"{head}.{body}".encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(want, _unb64(mac)):
            return None
        claims = json.loads(_unb64(body))
    except (ValueError, TypeError, AttributeError):
        return None
    if not isinstance(claims, dict):
        return None
    now = time.time() if now is None else now
    exp, nbf = claims.get("exp"), claims.get("nbf")
    if not isinstance(exp, (int, float)) or exp <= now or (isinstance(nbf, (int, float)) and nbf > now):
        return None
    if issuer is not None and claims.get("iss") != issuer:
        return None
    if audience is not None:
        aud = claims.get("aud")
        if audience not in (aud if isinstance(aud, list) else [aud]):
            return None
    return claims


def identity(authorization: str | None, key: bytes, issuer=None, audience=None):
    """The user of a request for the service: {"email": e} for a valid token with an
    email the provider verified, None for nobody (no token, a wrong one)."""
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer":
        return None
    claims = verify(token.strip(), key, issuer, audience)
    if claims is None or claims.get("email_verified") is False or not isinstance(claims.get("email"), str):
        return None
    return {"email": claims["email"]}


class LoginNotConfigured(Exception):
    pass


def authenticate(headers) -> dict | None:
    """The user of an HTTP request (headers: any mapping with .get)."""
    authorization = headers.get("authorization")
    if not authorization:
        return None  # nobody: no key needed
    key = secret()
    if key is None:
        raise LoginNotConfigured("AUTH_SECRET is not set: the key shared with the identity provider")
    return identity(authorization, key, os.environ.get("AUTH_ISSUER"), os.environ.get("AUTH_AUDIENCE"))
