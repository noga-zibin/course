"""Generic OAuth2 and OIDC provider framework for third-party login.

Each registry entry describes one provider: where to send the browser, where to
exchange the returned code, where to read the profile, and how to pull the
stable identifier, display name, email and avatar out of the profile payload.
Client secrets never leave the server: the code exchange happens here, and the
browser only ever sees the authorize URL and, at the end, our own session
response (see api.py).

WeChat is not standard OAuth: it uses the qrconnect authorize URL and the
sns/oauth2 exchange, and its stable identifier is the unionid when the provider
returns one, otherwise the openid. It shares the registry interface through a
custom authorize builder and a custom exchange branch.

Apple is special in a different way: its client_secret is a short-lived ES256
JWT signed with the provider .p8 private key (see [apple_client_secret]).
"""

import base64
import hashlib
import json
import secrets
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable

import httpx

from game_platform.oauth import ProviderError, ProviderProfile, profile_fields


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def decode_jwt_claims(token: str) -> dict[str, Any]:
    """The claims of a JWT received directly from a provider token endpoint.

    The token arrives over a TLS connection to the provider itself in response
    to our authenticated code exchange, so the payload can be read here. This
    helper does not verify signatures and must never be used for tokens that
    arrive from a client.
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise ProviderError("The provider returned a malformed identity token.")
    try:
        claims = json.loads(_b64url_decode(parts[1]))
    except (ValueError, UnicodeDecodeError):
        raise ProviderError("The provider returned a malformed identity token.") from None
    if not isinstance(claims, dict):
        raise ProviderError("The provider returned a malformed identity token.")
    return claims


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _nested_text(payload: dict, *path: str) -> str:
    current: Any = payload
    for key in path:
        if not isinstance(current, dict):
            return ""
        current = current.get(key)
    return _text(current)


def _standard_extractor(id_key: str, name_keys: tuple[str, ...], picture: Callable[[dict], str]):
    def extract(payload: dict) -> ProviderProfile:
        raw_id = payload.get(id_key)
        identifier = str(raw_id) if raw_id is not None else ""
        name = ""
        for key in name_keys:
            name = _text(payload.get(key))
            if name:
                break
        return ProviderProfile(
            identifier=identifier,
            display_name=name,
            email=_text(payload.get("email")),
            picture_url=picture(payload),
        )

    return extract


@dataclass(frozen=True)
class OAuthProvider:
    name: str
    authorize_url: str
    token_url: str
    userinfo_url: str = ""
    scopes: tuple[str, ...] = ()
    pkce_required: bool = False
    # True when the profile comes from the id_token claims instead of userinfo.
    use_id_token: bool = False
    # The form field that carries the client id at the token endpoint. Most
    # providers use "client_id"; TikTok uses "client_key".
    client_id_field: str = "client_id"
    extractor: Callable[[dict], ProviderProfile] = field(default=None)  # type: ignore[assignment]


def _github_profile(payload: dict) -> ProviderProfile:
    return ProviderProfile(
        identifier=str(payload.get("id") or ""),
        display_name=_text(payload.get("name")).strip() or _text(payload.get("login")).strip(),
        email=_text(payload.get("email")),
        picture_url=_text(payload.get("avatar_url")),
        fields=profile_fields(payload, "login", "name", "node_id", "html_url", "type", "company", "gravatar_id",
                              "blog", "location", "hireable", "bio", "twitter_username", "created_at",
                              "updated_at", "public_repos", "public_gists", "followers", "following"),
    )


def _discord_profile(payload: dict) -> ProviderProfile:
    fields = profile_fields(payload, "global_name", "username", "discriminator", "avatar", "banner",
                            "accent_color", "banner_color", "locale", "public_flags", "email", "verified")
    for key, attributes in (
        ("avatar_decoration_data", ("asset", "sku_id")),
        ("primary_guild", ("identity_guild_id", "identity_enabled", "tag", "badge")),
    ):
        if isinstance(payload.get(key), dict):
            fields[key] = profile_fields(payload[key], *attributes)
    return ProviderProfile(
        identifier=str(payload.get("id") or ""),
        display_name=_text(payload.get("global_name")).strip() or _text(payload.get("username")).strip(),
        email=_text(payload.get("email")) if payload.get("verified") is True else "",
        picture_url=_discord_picture(payload),
        fields=fields,
    )


def with_apple_name(profile: ProviderProfile, raw_user: str) -> ProviderProfile:
    """Only the optional name is browser-supplied. Never trust a posted email or subject."""
    try:
        user = json.loads(raw_user)
    except (ValueError, RecursionError):
        return profile

    def part(key: str) -> str:
        value = " ".join(_nested_text(user, "name", key).split())
        if not value.isprintable() or "<" in value or ">" in value:
            return ""
        return value[:200].rstrip()

    names = {key: value for key, value in (
        ("first_name", part("firstName")), ("last_name", part("lastName")),
    ) if value}
    if not names:
        return profile
    return replace(profile, display_name=" ".join(names.values()), fields={**profile.fields, **names})


def _x_profile(payload: dict) -> ProviderProfile:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    return ProviderProfile(
        identifier=str(data.get("id") or ""),
        display_name=_text(data.get("name")) or _text(data.get("username")),
        picture_url=_text(data.get("profile_image_url")),
    )


def _tiktok_profile(payload: dict) -> ProviderProfile:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    return ProviderProfile(
        identifier=_text(user.get("union_id")) or _text(user.get("open_id")),
        display_name=_text(user.get("display_name")),
        picture_url=_text(user.get("avatar_url")),
    )


def _wechat_profile(payload: dict) -> ProviderProfile:
    return ProviderProfile(
        identifier=_text(payload.get("unionid")) or _text(payload.get("openid")),
        display_name=_text(payload.get("nickname")),
        picture_url=_text(payload.get("headimgurl")),
    )


def _discord_picture(payload: dict) -> str:
    avatar = _text(payload.get("avatar"))
    user_id = payload.get("id")
    if avatar and user_id is not None:
        return f"https://cdn.discordapp.com/avatars/{user_id}/{avatar}.png"
    return ""


PROVIDERS: dict[str, OAuthProvider] = {
    "instagram": OAuthProvider(
        name="instagram",
        authorize_url="https://www.instagram.com/oauth/authorize",
        token_url="https://api.instagram.com/oauth/access_token",
        userinfo_url="https://graph.instagram.com/me",
        scopes=("instagram_business_basic",),
        extractor=_standard_extractor("id", ("username",), lambda p: _text(p.get("profile_picture_url"))),
    ),
    "facebook": OAuthProvider(
        name="facebook",
        authorize_url="https://www.facebook.com/v21.0/dialog/oauth",
        token_url="https://graph.facebook.com/v21.0/oauth/access_token",
        userinfo_url="https://graph.facebook.com/me",
        scopes=("public_profile", "email"),
        extractor=_standard_extractor("id", ("name",), lambda p: _nested_text(p, "picture", "data", "url")),
    ),
    "apple": OAuthProvider(
        name="apple",
        authorize_url="https://appleid.apple.com/auth/authorize",
        token_url="https://appleid.apple.com/auth/token",
        scopes=("name", "email"),
        use_id_token=True,
        extractor=_standard_extractor("sub", (), lambda p: ""),
    ),
    "microsoft": OAuthProvider(
        name="microsoft",
        authorize_url="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        token_url="https://login.microsoftonline.com/common/oauth2/v2.0/token",
        scopes=("openid", "profile", "email"),
        use_id_token=True,
        extractor=_standard_extractor(
            "sub", ("name",), lambda p: ""
        ),
    ),
    "github": OAuthProvider(
        name="github",
        authorize_url="https://github.com/login/oauth/authorize",
        token_url="https://github.com/login/oauth/access_token",
        userinfo_url="https://api.github.com/user",
        scopes=("read:user", "user:email"),
        extractor=_github_profile,
    ),
    "x": OAuthProvider(
        name="x",
        authorize_url="https://twitter.com/i/oauth2/authorize",
        token_url="https://api.twitter.com/2/oauth2/token",
        userinfo_url="https://api.twitter.com/2/users/me",
        scopes=("tweet.read", "users.read"),
        pkce_required=True,
        extractor=_x_profile,
    ),
    "discord": OAuthProvider(
        name="discord",
        authorize_url="https://discord.com/oauth2/authorize",
        token_url="https://discord.com/api/oauth2/token",
        userinfo_url="https://discord.com/api/users/@me",
        scopes=("identify", "email"),
        extractor=_discord_profile,
    ),
    "tiktok": OAuthProvider(
        name="tiktok",
        authorize_url="https://www.tiktok.com/v2/auth/authorize/",
        token_url="https://open.tiktokapis.com/v2/oauth/token/",
        userinfo_url="https://open.tiktokapis.com/v2/user/info/",
        scopes=("user.info.basic",),
        client_id_field="client_key",
        extractor=_tiktok_profile,
    ),
    "linkedin": OAuthProvider(
        name="linkedin",
        authorize_url="https://www.linkedin.com/oauth/v2/authorization",
        token_url="https://www.linkedin.com/oauth/v2/accessToken",
        userinfo_url="https://api.linkedin.com/v2/userinfo",
        scopes=("openid", "profile", "email"),
        extractor=_standard_extractor("sub", ("name",), lambda p: _text(p.get("picture"))),
    ),
    "wechat": OAuthProvider(
        name="wechat",
        authorize_url="https://open.weixin.qq.com/connect/qrconnect",
        token_url="https://api.weixin.qq.com/sns/oauth2/access_token",
        userinfo_url="https://api.weixin.qq.com/sns/userinfo",
        scopes=("snsapi_login",),
        extractor=_wechat_profile,
    ),
}

# Registry order is the order providers are listed by /auth/config.
PROVIDER_ORDER: tuple[str, ...] = tuple(PROVIDERS.keys())


def generate_pkce() -> tuple[str, str]:
    """A PKCE (verifier, S256 challenge) pair."""
    verifier = secrets.token_urlsafe(64)[:128]
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def build_authorize_url(
    provider: OAuthProvider,
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str | None = None,
) -> str:
    from urllib.parse import urlencode

    if provider.name == "wechat":
        query = urlencode({
            "appid": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "snsapi_login",
            "state": state,
        })
        return f"{provider.authorize_url}?{query}#wechat_redirect"
    params: dict[str, str] = {
        provider.client_id_field: client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(provider.scopes),
        "state": state,
    }
    if provider.name == "tiktok":
        params.pop("response_type")
        params["response_type"] = "code"
    if provider.name == "apple":
        params["response_mode"] = "form_post"
    if code_challenge is not None:
        params["code_challenge"] = code_challenge
        params["code_challenge_method"] = "S256"
    return f"{provider.authorize_url}?{urlencode(params)}"


def apple_client_secret(
    *,
    client_id: str,
    team_id: str,
    key_id: str,
    private_key_pem: str,
    now: int | None = None,
) -> str:
    """The ES256 JWT Apple expects as the client_secret at its token endpoint.

    Signed with the .p8 private key from the Apple Developer account. The key
    material is used only to sign; it never leaves the server.
    """
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    issued = int(time.time()) if now is None else now
    header = {"alg": "ES256", "kid": key_id, "typ": "JWT"}
    claims = {
        "iss": team_id,
        "iat": issued,
        "exp": issued + 600,
        "aud": "https://appleid.apple.com",
        "sub": client_id,
    }
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode())
        + "."
        + _b64url(json.dumps(claims, separators=(",", ":")).encode())
    )
    try:
        key = serialization.load_pem_private_key(private_key_pem.encode(), password=None)
    except (ValueError, TypeError):
        raise ProviderError("The Apple private key is not configured correctly.") from None
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ProviderError("The Apple private key is not configured correctly.")
    der_signature = key.sign(signing_input.encode("ascii"), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der_signature)
    raw_signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return signing_input + "." + _b64url(raw_signature)


@dataclass
class OAuthState:
    provider: str
    redirect_uri: str
    code_verifier: str | None
    deadline: float
    link_user_id: str | None = None
    native: bool = False
    profile: ProviderProfile | None = None
    portal_origin: str = ""
    nonce: str | None = None
    app_challenge: str = ""


class OAuthStateStore:
    """Short-lived, single-use OAuth state nonces. Process-local on purpose:
    a restart fails closed and the user simply starts the login again (the
    same trade-off app_auth.AppSessions makes)."""

    TTL_SECONDS = 600

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._states: dict[str, OAuthState] = {}

    def issue(self, provider: str, redirect_uri: str, code_verifier: str | None,
              *, link_user_id: str | None = None, native: bool = False, portal_origin: str = "",
              profile: ProviderProfile | None = None, nonce: str | None = None, app_challenge: str = "") -> str:
        with self._lock:
            now = self._clock()
            self._states = {k: v for k, v in self._states.items() if v.deadline > now}
            if len(self._states) >= 1000:
                raise ProviderError("Too many pending logins. Try again shortly.")
            token = secrets.token_urlsafe(32)
            self._states[token] = OAuthState(
                provider, redirect_uri, code_verifier, now + self.TTL_SECONDS,
                link_user_id, native, profile=profile, portal_origin=portal_origin, nonce=nonce, app_challenge=app_challenge,
            )
            return token

    def verified_link(self, pending: OAuthState, profile: ProviderProfile) -> str:
        # Only the returning browser gets this second, independent proof.
        with self._lock:
            token = secrets.token_urlsafe(32)
            self._states[token] = replace(pending, profile=profile)
            return token

    def consume(self, token: str, provider: str, *, link_user_id: str | None = None,
                nonce: str | None = None) -> OAuthState:
        with self._lock:
            state = self._states.pop(token, None)
            if state is None or state.deadline <= self._clock() or state.provider != provider:
                raise ProviderError("This login link expired or was already used. Start again.")
            if nonce is not None or state.nonce is not None:
                if nonce is None or state.nonce is None or not secrets.compare_digest(state.nonce, nonce):
                    raise ProviderError("This login does not belong to this browser tab. Start again.")
            elif (state.profile is not None) != (link_user_id is not None) or (link_user_id is not None and state.link_user_id != link_user_id):
                raise ProviderError("This login does not belong to this link request.")
            return state


def _http_post_form(url: str, data: dict[str, str], **kwargs: Any) -> dict[str, Any]:
    try:
        response = httpx.post(url, data=data, timeout=10, **kwargs)
    except httpx.HTTPError:
        raise ProviderError("The login provider could not be reached. Try again.") from None
    return _json_or_error(response)


def _http_get_json(url: str, **kwargs: Any) -> dict[str, Any]:
    try:
        response = httpx.get(url, timeout=10, **kwargs)
    except httpx.HTTPError:
        raise ProviderError("The login provider could not be reached. Try again.") from None
    return _json_or_error(response)


def _json_or_error(response: Any) -> dict[str, Any]:
    if getattr(response, "status_code", 200) >= 300:
        raise ProviderError("The login provider rejected the request. Try again.")
    try:
        payload = response.json()
    except ValueError:
        raise ProviderError("The login provider returned an unreadable response.") from None
    if not isinstance(payload, dict):
        raise ProviderError("The login provider returned an unreadable response.")
    if payload.get("error") or payload.get("errcode"):
        raise ProviderError("The login provider rejected the request. Try again.")
    return payload


def apple_configured(config) -> bool:
    from cryptography.fernet import Fernet
    if not all((config.client_id, config.team_id, config.key_id, config.private_key, config.grant_encryption_key)):
        return False
    try:
        Fernet(config.grant_encryption_key.encode())
        apple_client_secret(client_id=config.client_id, team_id=config.team_id, key_id=config.key_id,
                            private_key_pem=config.private_key)
    except (ValueError, ProviderError):
        return False
    return True


def _apple_claims(token: str, client_id: str) -> dict:
    import jwt
    try:
        header = jwt.get_unverified_header(token)
        keys = _http_get_json("https://appleid.apple.com/auth/keys")["keys"]
        key = next(k for k in keys if k["kid"] == header["kid"] and k["kty"] == "RSA")
        return jwt.decode(token, jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(key)),
                          algorithms=["RS256"], audience=client_id, issuer="https://appleid.apple.com",
                          options={"require": ["exp", "iat", "sub", "aud", "iss"]})
    except (jwt.PyJWTError, ValueError, TypeError, KeyError, StopIteration):
        raise ProviderError("Apple returned an invalid sign-in response.") from None


def revoke_apple_grant(config, account) -> None:
    from cryptography.fernet import Fernet, InvalidToken
    if config is None or not apple_configured(config):
        raise ProviderError("Apple revocation is unavailable.")
    try:
        payload = json.loads(Fernet(config.grant_encryption_key.encode()).decrypt(account.apple_grant.encode()))
        if payload["sub"] != account.identifier or payload["client_id"] != config.client_id:
            raise ValueError
        secret = apple_client_secret(client_id=config.client_id, team_id=config.team_id,
                                     key_id=config.key_id, private_key_pem=config.private_key)
        response = httpx.post("https://appleid.apple.com/auth/revoke", timeout=10, data={
            "client_id": config.client_id, "client_secret": secret,
            "token": payload["token"], "token_type_hint": "refresh_token",
        })
        if response.status_code != 200:
            raise ValueError
    except (httpx.HTTPError, InvalidToken, ValueError, KeyError, TypeError):
        raise ProviderError("Apple revocation failed. Retry later.") from None


def exchange_code(
    provider: OAuthProvider,
    *,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str | None = None,
    apple_secret_factory: Callable[[], str] | None = None,
    apple_grant_key: str = "",
) -> ProviderProfile:
    """Exchanges an authorization code and returns the provider profile.

    All outbound HTTP goes through httpx module functions so tests can mock
    them; no network call happens anywhere else in the OAuth flow.
    """
    if provider.name == "wechat":
        from urllib.parse import urlencode

        token = _http_get_json(
            f"{provider.token_url}?{urlencode({'appid': client_id, 'secret': client_secret, 'code': code, 'grant_type': 'authorization_code'})}"
        )
        access_token = _text(token.get("access_token"))
        openid = _text(token.get("openid"))
        if not access_token or not openid:
            raise ProviderError("The login provider rejected the request. Try again.")
        profile = _http_get_json(
            f"{provider.userinfo_url}?{urlencode({'access_token': access_token, 'openid': openid})}"
        )
        profile.setdefault("openid", openid)
        if token.get("unionid"):
            profile.setdefault("unionid", token["unionid"])
        result = provider.extractor(profile)
    else:
        secret = client_secret
        if provider.name == "apple":
            if apple_secret_factory is None:
                raise ProviderError("Apple sign-in is not configured.")
            secret = apple_secret_factory()
        data: dict[str, str] = {
            provider.client_id_field: client_id,
            "client_secret": secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }
        headers = {"Accept": "application/json"}
        auth = None
        if provider.name == "x":
            # X requires HTTP Basic client authentication plus PKCE.
            data.pop("client_secret")
            auth = (client_id, client_secret)
        if provider.name == "tiktok":
            data.pop("client_secret", None)
            data["client_secret"] = client_secret
        if code_verifier:
            data["code_verifier"] = code_verifier
        token = _http_post_form(provider.token_url, data, headers=headers, auth=auth)
        if provider.use_id_token:
            id_token = _text(token.get("id_token"))
            if not id_token:
                raise ProviderError("The login provider returned no identity token.")
            claims = _apple_claims(id_token, client_id) if provider.name == "apple" else decode_jwt_claims(id_token)
            if provider.name == "apple":
                if (claims.get("iss") != "https://appleid.apple.com" or claims.get("aud") != client_id
                        or not isinstance(claims.get("exp"), int) or claims["exp"] <= time.time()
                        or not _text(claims.get("sub"))):
                    raise ProviderError("Apple returned an invalid sign-in response.")
            if provider.name == "microsoft" and not claims.get("sub"):
                # Microsoft v2 tokens carry the stable user id as "oid" in some
                # tenants; "sub" is pairwise. Prefer sub, fall back to oid.
                if claims.get("oid"):
                    claims = {**claims, "sub": claims["oid"]}
            if provider.name == "microsoft":
                claims.setdefault("email", _text(claims.get("preferred_username")))
            result = provider.extractor(claims)
            if provider.name == "apple":
                from cryptography.fernet import Fernet
                refresh = _text(token.get("refresh_token"))
                if not refresh or not apple_grant_key:
                    raise ProviderError("Apple did not provide a usable grant.")
                payload = json.dumps({"sub": result.identifier, "client_id": client_id, "token": refresh})
                encrypted = Fernet(apple_grant_key.encode()).encrypt(payload.encode()).decode()
                result = replace(
                    result, apple_grant=encrypted,
                    email=result.email if claims.get("email_verified") in (True, "true") else "",
                    fields=profile_fields(claims, "email", "email_verified", "is_private_email"),
                )
        elif provider.name == "tiktok":
            access_token = _text(token.get("access_token"))
            if not access_token:
                raise ProviderError("The login provider rejected the request. Try again.")
            profile = _http_get_json(
                provider.userinfo_url,
                params={"fields": "open_id,union_id,display_name,avatar_url"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
            result = provider.extractor(profile)
        else:
            access_token = _text(token.get("access_token"))
            if not access_token:
                raise ProviderError("The login provider rejected the request. Try again.")
            params: dict[str, str] = {}
            url = provider.userinfo_url
            if provider.name == "facebook":
                params = {"fields": "id,name,email,picture"}
            if provider.name == "instagram":
                params = {"fields": "id,username,profile_picture_url"}
            if provider.name == "x":
                params = {"user.fields": "id,name,username,profile_image_url"}
            profile = _http_get_json(url, params=params, headers={"Authorization": f"Bearer {access_token}"})
            result = provider.extractor(profile)
            if provider.name == "github" and not result.email:
                emails = None
                try:
                    emails_response = httpx.get(
                        "https://api.github.com/user/emails",
                        headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
                        timeout=10,
                    )
                    if emails_response.status_code < 300:
                        emails = emails_response.json()
                except (httpx.HTTPError, ValueError):
                    emails = None
                if isinstance(emails, list):
                    primary = next(
                        (e for e in emails if isinstance(e, dict) and e.get("primary") and e.get("verified")),
                        None,
                    ) or next((e for e in emails if isinstance(e, dict) and e.get("verified")), None)
                    contacts = [profile_fields(e, "email", "verified", "primary", "visibility")
                                for e in emails if isinstance(e, dict) and _text(e.get("email"))]
                    result = replace(result, email=_text(primary.get("email")) if primary else "",
                                     fields={**result.fields, "emails": contacts})
    if not result.identifier:
        raise ProviderError("The login provider did not return a user identifier.")
    return result
