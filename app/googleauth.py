"""Google sign-in (OAuth 2.0 / OpenID Connect), server side, with the standard library only.

The flow: send the visitor to Google with a random state and nonce, get a code back, swap the code for an
access token, then ask Google's userinfo endpoint who the person is. We only accept a verified email address.
"""
import base64
import json
import urllib.error
import urllib.parse
import urllib.request

from flask import current_app

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
TIMEOUT = 10


class GoogleError(Exception):
    pass


def enabled():
    cfg = current_app.config
    return bool((cfg.get("GOOGLE_CLIENT_ID") or "").strip() and (cfg.get("GOOGLE_CLIENT_SECRET") or "").strip())


def redirect_uri():
    return current_app.config["SITE_URL"] + "/auth/google/callback"


def authorize_url(state, nonce):
    q = {"client_id": current_app.config["GOOGLE_CLIENT_ID"].strip(), "redirect_uri": redirect_uri(),
         "response_type": "code", "scope": "openid email profile", "state": state, "nonce": nonce,
         "prompt": "select_account"}
    return AUTH_URL + "?" + urllib.parse.urlencode(q)


def _request(req):
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, ValueError, OSError) as e:
        raise GoogleError(str(e))


def _post_form(url, data):
    body = urllib.parse.urlencode(data).encode()
    return _request(urllib.request.Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"}))


def _get_json(url, token):
    return _request(urllib.request.Request(url, headers={"Authorization": "Bearer " + token}))


def _id_token_claims(token):
    """The id_token came straight from Google over TLS, so we read it without checking a signature."""
    try:
        part = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except Exception:
        return {}


def fetch_profile(code, nonce):
    """Swap the code for a token and return {"email", "name"} for a verified address. Raises GoogleError."""
    cfg = current_app.config
    tok = _post_form(TOKEN_URL, {"code": code, "client_id": cfg["GOOGLE_CLIENT_ID"].strip(),
                                 "client_secret": cfg["GOOGLE_CLIENT_SECRET"].strip(),
                                 "redirect_uri": redirect_uri(), "grant_type": "authorization_code"})
    access = tok.get("access_token")
    if not access:
        raise GoogleError("no access token")
    if tok.get("id_token"):
        claims = _id_token_claims(tok["id_token"])
        if claims.get("nonce") != nonce or claims.get("aud") != cfg["GOOGLE_CLIENT_ID"].strip():
            raise GoogleError("id token does not match this sign-in")
    info = _get_json(USERINFO_URL, access)
    email = (info.get("email") or "").strip().lower()
    if not email or "@" not in email:
        raise GoogleError("no email")
    if info.get("email_verified") not in (True, "true"):
        raise GoogleError("email not verified")
    return {"email": email, "name": " ".join((info.get("name") or "").split())[:80] or None}
