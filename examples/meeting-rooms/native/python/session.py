"""The session hook for the screens' gate (docs/native.md): what the browser needs to be
a user for this project's login. Here a bearer token for the User's email, signed with
the login's key (authenticate.py), sent on every request of the browser."""
from __future__ import annotations

import os
import time

from authenticate import secret, sign


def session(service, user) -> dict:
    """user: the User record ({"id", "email"}) or None (nobody)."""
    if user is None:
        return {}
    if not isinstance(user, dict) or not isinstance(user.get("email"), str):
        raise ValueError("session takes a User record")
    key = secret()
    if key is None:
        raise ValueError("AUTH_SECRET is not set: no key to sign the session with")
    claims = {"email": user["email"], "email_verified": True, "exp": int(time.time()) + 3600}
    if os.environ.get("AUTH_ISSUER"):
        claims["iss"] = os.environ["AUTH_ISSUER"]
    if os.environ.get("AUTH_AUDIENCE"):
        claims["aud"] = os.environ["AUTH_AUDIENCE"]
    return {"headers": {"authorization": f"Bearer {sign(claims, key)}"}}
