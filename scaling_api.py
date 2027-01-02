"""Bounded endpoints. Registered separately so existing clients can migrate."""

import re
from dataclasses import replace
from fastapi import HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from google.api_core.exceptions import DeadlineExceeded, ServiceUnavailable
from game_platform.schemas import (
    CursorPageOut, GameSummaryOut, MatchOut, UserOut, MoveOut,
)
from game_platform import app_content, portal_analytics
from game_platform.move_history import history_prefix
from game_platform.paging import decode_cursor, encode_cursor
from game_platform.public_payload import PublicPayload, cached_public_payload


def install(app):
    from game_platform.api import (
        Platform,
        CallerId,
        OptionalCallerId,
        _match_out,
    )

    def store_of(platform):
        store = platform._store
        if not getattr(store, "scalable", False):
            raise HTTPException(
                409, "paginated storage is not enabled on this deployment"
            )
        return store

    def page(store, kind, **kwargs):
        try:
            return store.page(kind, **kwargs)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/storage/capabilities")
    def capabilities(platform: Platform, request: Request, response: Response):
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Vary"] = "X-Portal-Platform, User-Agent"
        settings = app_content.portal.settings()
        if portal_analytics.native_client(request):
            # Keep older native clients hidden even with per-game web overrides.
            settings["playModes"]["tournament"] = False
            for modes in settings["gamePlayModes"].values():
                modes.pop("tournament", None)
        enabled = getattr(platform._store, "scalable", False)
        return {
            "portal": settings,
            "pagination": enabled,
            "paced_requests": enabled,
            "live_updates": True,
            "messenger_delta": enabled,
            "match_rows": enabled,
            "personal_tournaments": enabled,
            "personal_agent": app.state.personal_agent,
            "portal_analytics": True,
            "saved_contacts": enabled,
            "game_carousels": True,
            "catalog_carousels": True,
            "page_size": 50,
            "max_page_size": 100,
            "search": "word-prefix" if enabled else "substring",
        }

    game_page_out = CursorPageOut[GameSummaryOut]

    @app.get("/v2/games/popular", response_model=game_page_out)
    def popular_games(request: Request, platform: Platform, limit: int = Query(8, ge=1, le=100),
                      cursor: str | None = None):
        catalog = platform.game_catalog()
        try:
            result = platform.page_popular_games(limit=limit, cursor=cursor, catalog=catalog)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

        def render():
            payload = game_page_out(items=[GameSummaryOut.of(game) for game in result.items],
                                    next_cursor=result.next_cursor)
            return PublicPayload.build(payload.model_dump_json().encode())

        key = ("catalog-popular", catalog.response_revision, tuple(game.id for game in result.items),
               result.next_cursor)
        return cached_public_payload(platform, key, render).response(request)

    @app.get("/v2/games/carousels")
    def catalog_carousels(request: Request, platform: Platform):
        visible = [row for row in app_content.portal.categories if row.visible]
        catalog = platform.game_catalog()
        now = platform.now()
        sources = {source for row in visible for source in (row.sources or [row.id])}
        nonempty = {source for source in sources if catalog.category_ids(source, now=now)}
        rows = [
            {**row.public(), "has_games": any(source in nonempty for source in (row.sources or [row.id]))}
            for row in visible
        ]
        return PublicPayload.build(JSONResponse(rows).body).response(request, headers={"Cache-Control": "no-cache"})

    @app.get("/v2/games/carousels/{category}", response_model=game_page_out)
    def category_games(request: Request, platform: Platform, category: str,
                       limit: int = Query(20, ge=1, le=100), cursor: str | None = None):
        catalog = platform.game_catalog()
        try:
            result = platform.page_game_category(category, limit=limit, cursor=cursor, catalog=catalog)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

        def render():
            payload = game_page_out(items=[GameSummaryOut.of(game, include_schemas=False)
                                           for game in result.items], next_cursor=result.next_cursor)
            return PublicPayload.build(payload.model_dump_json().encode())

        # The snapshot refresh and the rolling new-games window are evaluated
        # before serving a cached wire representation.
        key = ("catalog-category", catalog.response_revision, category,
               tuple(game.id for game in result.items), result.next_cursor)
        return cached_public_payload(platform, key, render).response(request)

    @app.get("/v2/users/me/recent-games", response_model=CursorPageOut[GameSummaryOut])
    def recent_games(platform: Platform, caller_id: CallerId,
                     limit: int = Query(20, ge=1, le=100), cursor: str | None = None):
        try:
            result = platform.page_recent_games(caller_id=caller_id, limit=limit, cursor=cursor)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"items": [GameSummaryOut.of(game) for game in result.items],
                "next_cursor": result.next_cursor}

    @app.get("/v2/games", response_model=game_page_out)
    def games(
        request: Request,
        platform: Platform,
        q: str = "",
        limit: int = Query(50, ge=1, le=100),
        cursor: str | None = None,
    ):
        store = store_of(platform)
        filters = [("deleted", "==", False), ("published", "==", True)]
        token = ""
        if q:
            from unicodedata import normalize

            token = normalize("NFC", q.strip()).casefold()
            if not re.fullmatch(r"\w{2,24}", token):
                raise HTTPException(
                    400, "search requires one word prefix of 2 to 24 characters"
                )
            filters.append(("search_tokens", "array_contains", token))

        def render():
            try:
                result = page(store, "games", filters=filters, limit=limit, cursor=cursor, scope="public")
            except (DeadlineExceeded, ServiceUnavailable):
                # Retry outside the RAM adapter's single-owner executor so
                # other queued operations can proceed between attempts.
                result = page(store, "games", filters=filters, limit=limit, cursor=cursor, scope="public")
            payload = game_page_out(items=[GameSummaryOut.of(x) for x in result.items if x.is_declarative],
                                    next_cursor=result.next_cursor)
            return PublicPayload.build(payload.model_dump_json().encode())
        try:
            payload = cached_public_payload(platform, ("catalog-page", token, limit, cursor), render)
        except (DeadlineExceeded, ServiceUnavailable) as exc:
            raise HTTPException(503, "Game catalog temporarily unavailable",
                                headers={"Retry-After": "1"}) from exc
        return payload.response(request)

    @app.get("/v2/builder/games", response_model=game_page_out)
    def platform_games(
        request: Request,
        platform: Platform,
        limit: int = Query(50, ge=1, le=100),
        cursor: str | None = None,
    ):
        """Legacy catalog alias; all games belong to the platform."""
        return games(request, platform=platform, limit=limit, cursor=cursor)

    @app.get("/v2/users/me/referred-users")
    def referred_users(
        platform: Platform,
        caller_id: CallerId,
        limit: int = Query(50, ge=1, le=100),
        cursor: str | None = None,
    ):
        result = page(
            store_of(platform),
            "users",
            filters=[
                ("invited_by_user_id", "==", caller_id),
                ("replaced_by_user_id", "==", None),
            ],
            limit=limit,
            cursor=cursor,
            scope=caller_id,
        )
        return {
            "items": [UserOut.of(user) for user in result.items],
            "next_cursor": result.next_cursor,
        }

    @app.get("/v2/users/me/invites")
    def my_invites(
        platform: Platform,
        caller_id: CallerId,
        limit: int = Query(50, ge=1, le=100),
        cursor: str | None = None,
    ):
        result = page(
            store_of(platform),
            "invites",
            filters=[("created_by_user_id", "==", caller_id)],
            limit=limit,
            cursor=cursor,
            scope=caller_id,
        )
        return {
            "items": [
                {
                    "token": invite.token,
                    "match_id": invite.match_id,
                    "created_at": invite.created_at,
                    "expires_at": invite.expires_at,
                    "max_uses": invite.max_uses,
                    "revoked": invite.revoked,
                    "views": invite.views,
                    "acceptance_count": len(invite.acceptances),
                }
                for invite in result.items
            ],
            "next_cursor": result.next_cursor,
        }

    @app.get("/v2/users/me/saved-games", response_model=CursorPageOut[GameSummaryOut])
    def saved_games(
        platform: Platform,
        caller_id: CallerId,
        limit: int = Query(50, ge=1, le=100),
        cursor: str | None = None,
    ):
        if not getattr(platform._store, "scalable", False):
            scope = ["saved-games", caller_id]
            try:
                start = int(decode_cursor(scope, cursor) or 0)
                if start < 0:
                    raise ValueError("invalid saved-games cursor")
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            games = platform.list_saved_games(caller_id=caller_id)
            end = start + limit
            return {
                "items": [GameSummaryOut.of(game) for game in games[start:end]],
                "next_cursor": encode_cursor(scope, str(end)) if end < len(games) else None,
            }

        store = store_of(platform)
        # A legacy library (saved_game_ids on the user record) is normalized
        # lazily on this first touch; it is one user's small list.
        platform.ensure_library_normalized(caller_id)
        result = page(
            store,
            "libraries",
            filters=[("user_id", "==", caller_id)],
            limit=limit,
            cursor=cursor,
            scope=caller_id,
        )
        games = store.public_game_summaries(entry.game_id for entry in result.items)
        return {"items": [GameSummaryOut.of(game) for game in games],
                "next_cursor": result.next_cursor}

    @app.put("/v2/users/me/saved-games/{game_id}")
    def save_game(platform: Platform, caller_id: CallerId, game_id: str):
        store_of(platform)
        platform.set_saved_game(caller_id=caller_id, game_id=game_id, saved=True)
        return Response(status_code=204)

    @app.delete("/v2/users/me/saved-games/{game_id}")
    def unsave_game(platform: Platform, caller_id: CallerId, game_id: str):
        store_of(platform)
        platform.set_saved_game(caller_id=caller_id, game_id=game_id, saved=False)
        return Response(status_code=204)

    @app.get("/v2/match-rows")
    def match_rows(platform: Platform, caller_id: CallerId, section: str | None = None,
                   cursor: str | None = None, limit: int = Query(4, ge=1, le=12)):
        """Each row returns items, next_cursor, and cursor-independent total and non_tournament_total counts."""
        from game_platform.api import _match_summary_out
        if section not in (None, "computer", "pass_and_play", "your-turn", "opponent-turn", "waiting", "finished") or (cursor and not section):
            raise HTTPException(400, "invalid match section")
        store = store_of(platform)
        try:
            pages = store.match_rows(caller_id, section, cursor, limit)
        except ValueError as exc:
            raise HTTPException(400, "invalid match cursor") from exc
        rows = {}
        for group, (result, total, non_tournament_total) in pages.items():
            items = []
            for match in result.items:
                if not platform.can_access_club_match(match, caller_id):
                    continue
                if match.effective_match_kind != "multiplayer" and match.owner_user_id != caller_id:
                    continue
                game = store.get_game_version_without_code(match.game_id, match.game_version)
                if game and game.is_declarative:
                    items.append(dict(_match_summary_out(platform, match).model_dump(), game_name=game.name))
            rows[group] = {"items": items, "next_cursor": result.next_cursor,
                           "total": total, "non_tournament_total": non_tournament_total}
        return rows

    @app.get("/v2/matches", response_model=CursorPageOut[MatchOut])
    def matches(
        platform: Platform,
        caller_id: CallerId,
        status: str | None = None,
        game_id: str | None = None,
        limit: int = Query(50, ge=1, le=100),
        cursor: str | None = None,
    ):
        filters = [("visible_to", "array_contains", caller_id)]
        if status:
            if status not in ("waiting_for_players", "ongoing", "over"):
                raise HTTPException(400, "invalid status")
            filters.append(("status", "==", status))
        if game_id:
            filters.append(("game_id", "==", game_id))
        store = store_of(platform)
        result = page(
            store,
            "matches",
            filters=filters,
            limit=limit,
            cursor=cursor,
            scope=caller_id,
        )
        return {
            "items": [
                _match_out(platform, x, caller_id, include_ratings=False) for x in result.items
                if platform.can_access_club_match(x, caller_id)
                and (game := store.get_game_version_without_code(x.game_id, x.game_version))
                and game.is_declarative
                and (x.effective_match_kind == "multiplayer" or x.owner_user_id == caller_id)
            ],
            "next_cursor": result.next_cursor,
        }

    @app.get("/v2/matches/{match_id}/history")
    def history(
        platform: Platform,
        caller_id: OptionalCallerId,
        match_id: str,
        start: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
    ):
        store_of(platform)
        match = platform.get_match(match_id=match_id, caller_id=caller_id)
        stop = min(start + limit, len(match.moves))
        moves = match.moves[start:stop]
        saved_views = (match.single_player_state or {}).get("moves")
        show_saved = saved_views is None or platform.can_view_saved_history(match, caller_id)
        # Use the same visibility policy for history and current state. Private
        # projections receive their original move count and isolated view seed.
        items = [
            MoveOut.of(
                replace(
                    move,
                    new_state=(None if not show_saved else saved_views[start + offset].get("new_state") if saved_views is not None else platform.view_state(
                        replace(
                            match,
                            state=move.new_state,
                            moves=history_prefix(match.moves, start + offset + 1),
                        ),
                        caller_id,
                    )),
                ), caller_id=caller_id
            )
            for offset, move in enumerate(moves)
        ]
        initial = (None if not show_saved else match.single_player_state.get("initialState") if match.single_player_state is not None
                   else platform.view_state(replace(match, state=match.initial_state, moves=()), caller_id))
        return {
            "items": items,
            "next_start": stop if stop < len(match.moves) else None,
            "total": len(match.moves),
            "initial_state": initial,
            "initial_turn_player_indices": match.initial_turn_player_indices,
        }
