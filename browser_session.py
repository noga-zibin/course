"""Same-origin recovery for one browser's selected Portal login."""
from dataclasses import replace
import hashlib
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from game_platform.observability import log_event
from game_platform.schemas import UserWithPasswordOut

LIFETIME = 90 * 86400
MAX_BROWSERS = 12
router = APIRouter(prefix="/auth/browser-session", include_in_schema=False)


def _browser(request: Request):
    origin = str(request.base_url).rstrip("/")
    secure = request.url.scheme == "https"
    reason = None
    if not secure and request.url.hostname not in {"localhost", "127.0.0.1", "::1"}:
        reason = "https_required"
    elif request.headers.get("origin") != origin:
        reason = "origin_mismatch"
    elif request.headers.get("x-buildplay-session") != "1":
        reason = "session_header_required"
    elif request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        reason = "fetch_site_mismatch"
    if reason:
        # Expose a fixed marker for this guard. Keep request context out of the
        # response and use only bounded reason labels in the application log.
        log_event("browser_session_rejected", reason=reason)
        raise HTTPException(403, "Same-origin browser required",
                            headers={"X-BuildPlay-Recovery-Rejected": "browser-context"})
    prefix = "__Host-" if secure else ""
    name = prefix + "bp-recovery"
    binding = request.cookies.get(prefix + "bp-browser", "")
    saved = request.cookies.get(name, "")
    owner, _, token = saved.partition(".")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", owner) or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token):
        owner = token = ""
    return origin, secure, name, binding, owner, token


def _digest(origin, binding, token, user):
    # Password rotation invalidates all grants. Neither cookie alone is enough.
    return hashlib.sha256("\0".join((origin, binding, token, user.id, user.password)).encode()).hexdigest()


@router.post("/save")
def save(request: Request, response: Response, browser=Depends(_browser)):
    origin, secure, name, binding, owner, token = browser
    if not re.fullmatch("[0-9a-f]{32}", binding):
        raise HTTPException(400, "Browser storage unavailable")
    platform = request.app.state.platform
    user_id = request.headers.get("x-user-id")
    password = request.headers.get("x-user-password")
    # Authenticate through the usual lifecycle checks, then recheck the raw
    # login under the write lock so a merged alias keeps its own namespace.
    platform.authenticate(user_id=user_id, password=password)
    with platform._lock:
        user = platform._require_user(user_id)
        if user.account_type != "regular" or not secrets.compare_digest(user.password.encode(), password.encode()):
            raise HTTPException(401)
        now = int(platform._clock().timestamp())
        grants = {k: v for k, v in user.browser_sessions.items() if v > now}
        if owner == user.id:
            previous = grants.pop(_digest(origin, binding, token, user), 0)
            if previous > now + LIFETIME // 2:
                return {"saved": True}
        token = secrets.token_urlsafe(32)
        while len(grants) >= MAX_BROWSERS:
            del grants[min(grants, key=grants.get)]
        grants[_digest(origin, binding, token, user)] = now + LIFETIME
        platform._store.put_user(replace(user, browser_sessions=grants))
    response.set_cookie(name, f"{user.id}.{token}", max_age=LIFETIME, path="/",
                        secure=secure, httponly=True, samesite="strict")
    return {"saved": True}


@router.post("/restore")
def restore(request: Request, browser=Depends(_browser)) -> UserWithPasswordOut | None:
    origin, _, _, binding, owner, token = browser
    if not owner or not re.fullmatch("[0-9a-f]{32}", binding):
        return None
    platform = request.app.state.platform
    with platform._lock:
        user = platform._store.get_user(owner)
        if not user or user.account_type != "regular":
            return None
        expiry = user.browser_sessions.get(_digest(origin, binding, token, user), 0)
        if expiry <= platform._clock().timestamp():
            return None
        canonical = platform._resolve_replaced(user)
        profile = UserWithPasswordOut.of_user(canonical)
        return profile.model_copy(update={"id": user.id, "password": user.password})


@router.post("/forget")
def forget(request: Request, response: Response, browser=Depends(_browser)):
    origin, secure, name, _, owner, token = browser
    # The client clears the companion cookie immediately, even when offline.
    binding = request.headers.get("x-buildplay-browser", "")
    if owner and re.fullmatch("[0-9a-f]{32}", binding):
        platform = request.app.state.platform
        with platform._lock:
            user = platform._store.get_user(owner)
            if user:
                grants = dict(user.browser_sessions)
                if grants.pop(_digest(origin, binding, token, user), None):
                    platform._store.put_user(replace(user, browser_sessions=grants))
    response.delete_cookie(name, path="/", secure=secure, httponly=True, samesite="strict")
    return {"forgotten": True}
