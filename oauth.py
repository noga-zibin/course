"""Google ID-token verification using public signing certificates.

Tokens are verified locally with Google's library. Only public certificates are
downloaded: credentials never enter outbound URLs or HTTP request logs.
"""

import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

import requests
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token as google_id_token
from pydantic import JsonValue


@dataclass(frozen=True)
class ProviderProfile:
    identifier: str
    display_name: str = ""
    email: str = ""
    picture_url: str = ""
    apple_grant: str = field(default="", repr=False)
    fields: dict[str, JsonValue] = field(default_factory=dict, repr=False)


def profile_fields(source: Mapping, *keys: str) -> dict[str, JsonValue]:
    """Only persist explicitly selected profile data, never the token or its full claims."""
    return {key: source[key] for key in keys
            if isinstance(source.get(key), (str, int, bool)) and source[key] != ""}


class ProviderError(Exception):
    """The provider rejected the token, or couldn't be reached."""


def _verified_google_claims(id_token: str, client_id: str):
    if not client_id:
        raise ProviderError("Google sign-in is not configured.")
    try:
        with requests.Session() as session:
            transport = GoogleRequest(session=session)

            def fetch_certificates(url, method="GET", body=None, headers=None, **kwargs):
                # Only the public key download is retried. An invalid ID token
                # still fails verification on the first attempt.
                try:
                    response = transport(url, method=method, body=body, headers=headers, timeout=10)
                except (TransportError, requests.RequestException):
                    pass
                else:
                    if response.status not in (429, 500, 502, 503, 504):
                        return response
                return transport(url, method=method, body=body, headers=headers, timeout=10)

            claims = google_id_token.verify_oauth2_token(
                id_token, fetch_certificates, audience=client_id, clock_skew_in_seconds=60,
            )
    except (GoogleAuthError, ValueError, TypeError, requests.RequestException):
        # Library exceptions can quote rejected input. Keep credential values
        # and provider response bodies out of replies and exception chains.
        raise ProviderError("Google sign-in could not be verified. Try again.") from None
    try:
        valid = (
            isinstance(claims, Mapping) and claims.get("aud") == client_id
            and claims.get("iss") in ("https://accounts.google.com", "accounts.google.com")
            and isinstance(claims.get("sub"), str) and bool(claims["sub"])
            and int(claims["exp"]) > time.time()
        )
    except (ValueError, TypeError, KeyError):
        valid = False
    if not valid:
        raise ProviderError("Google rejected the token")
    return claims


def verify_google_admin_token(id_token: str, client_id: str) -> ProviderProfile:
    """Require fresh Google proof and a verified email for an admin browser."""
    claims = _verified_google_claims(id_token, client_id)
    try:
        issued = int(claims["iat"])
        now = time.time()
        valid = (
            (claims.get("email_verified") is True or claims.get("email_verified") == "true")
            and isinstance(claims.get("email"), str) and "@" in claims["email"]
            and now - 600 <= issued <= now + 60
        )
    except (ValueError, TypeError, KeyError):
        valid = False
    if not valid:
        raise ProviderError("A fresh Google sign-in with a verified email is required.")
    return _google_profile(claims)


def verify_google_id_token(id_token: str, client_id: str) -> ProviderProfile:
    """Return the verified identity and profile for the ordinary portal login.

    Existing portal profiles may omit email; the additional fresh-email policy
    belongs to admin sign-in. Both paths verify the signed Google identity.
    """
    claims = _verified_google_claims(id_token, client_id)
    return _google_profile(claims)


def verify_google_redirect_token(id_token: str, client_id: str) -> tuple[ProviderProfile, str]:
    claims = _verified_google_claims(id_token, client_id)
    nonce = claims.get("nonce")
    if not isinstance(nonce, str) or not re.fullmatch(r"[a-f0-9]{32}", nonce):
        raise ProviderError("Google returned no valid sign-in proof. Try again.")
    return _google_profile(claims), nonce


def _google_profile(claims) -> ProviderProfile:
    name = str(claims.get("name") or "").strip() or " ".join(
        part.strip() for part in (claims.get("given_name"), claims.get("family_name"))
        if isinstance(part, str) and part.strip()
    )
    email = str(claims.get("email") or "").strip()
    verified = claims.get("email_verified") in (True, "true")
    return ProviderProfile(
        claims["sub"], name, email if verified else "", str(claims.get("picture") or ""),
        fields=profile_fields(claims, "given_name", "family_name", "locale", "hd", "profile",
                              "email", "email_verified"),
    )
