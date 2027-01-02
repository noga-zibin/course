"""Clubs uses its own credentials. Shared board handlers require a club seat."""

from fastapi import HTTPException

# Match registered route templates, never raw paths, referrers or a client
# supplied mode. New Portal endpoints are regular-only by default.
_SHARED = {
    "GET": {"/games/suggestions", "/games/{game_id}/versions/{version}",
            "/games/{game_id}/match-display", "/users", "/users/{user_id}",
            "/matches", "/v2/matches", "/me/consents", "/me/feedback", "/me/feedback/{identifier}",
            "/me/feedback/{identifier}/events", "/me/feedback/{identifier}/attachments/{message}/{index}"},
    "PATCH": {"/me/consents"},
    "POST": {"/me/feedback/{identifier}/messages", "/bug-reports", "/users/me/deletion-request"},
    "DELETE": {"/me/feedback/{identifier}", "/users/me/deletion-request"},
}
_BOARD = {
    "GET": {"/matches/{match_id}", "/matches/{match_id}/game", "/matches/{match_id}/history",
            "/matches/{match_id}/moves", "/v2/matches/{match_id}/history"},
    "POST": {"/matches/{match_id}/" + action for action in
             ("moves", "reactions", "hint", "maybeLeave", "playerLeft", "leave")},
    "DELETE": {"/matches/{match_id}"},
}


def authorize(platform, request, user):
    path = request.scope["route"].path
    if path == "/api/clubs" or path.startswith("/api/clubs/"):
        if user.account_type != "club":
            raise HTTPException(403, "Sign in to Clubs separately.")
        return
    if user.account_type == "regular":
        if path in _BOARD.get(request.method, ()):
            match = platform._store.get_match(request.path_params["match_id"])
            if match and match.club_id:
                raise HTTPException(404, "Match not found.")
        return
    if path in _SHARED.get(request.method, ()):
        return
    if path in _BOARD.get(request.method, ()):
        match = platform._store.get_match(request.path_params["match_id"])
        if not match or not match.club_id or match.seat_of(user.id) is None:
            raise HTTPException(404, "Match not found.")
        return
    raise HTTPException(403, "A regular BuildPlay account is required.")
