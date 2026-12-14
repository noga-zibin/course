"""Bounded endpoints. Registered separately so existing clients can migrate."""

import re
from dataclasses import replace
from fastapi import HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from google.api_core.exceptions import DeadlineExceeded, ServiceUnavailable
from game_platform.schemas import (
    CursorPageOut, GameSummaryOut, MatchOut, ReferralTestAccountUpdate, UserOut, UserWithPasswordOut, MoveOut,
)
from game_platform.game_catalog import game_categories
from game_platform.move_history import history_prefix
from game_platform.paging import decode_cursor, encode_cursor
from game_platform.public_payload import PublicPayload, cached_public_payload


def install(app, *, debug_tools):
    from game_platform.api import (
        Platform,
        CallerId,
        OptionalCallerId,
        MasterPassword,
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
    def capabilities(platform: Platform):
        enabled = getattr(platform._store, "scalable", False)
        return {
            "pagination": enabled,
            "messenger_delta": enabled,
            "saved_contacts": enabled,
            "game_carousels": True,
            "catalog_carousels": True,
            "page_size": 50,
            "max_page_size": 100,
            "search": "word-prefix" if enabled else "substring",
        }

    game_page_out = CursorPageOut[GameSummaryOut]
    category_manifest = PublicPayload.build(JSONResponse(
        [{"id": row.id, "title": row.title} for row in game_categories()]
    ).body)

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
    def catalog_carousels(request: Request):
        return category_manifest.response(request)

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
        items = []
        for entry in result.items:
            ref = store.ref("games", entry.game_id)
            game = store._decode("games", store.raw_get(ref), ref, detail=False)
            if (
                game
                and game.is_declarative
                and not game.deleted
                and game.published
            ):
                items.append(GameSummaryOut.of(game))
        return {"items": items, "next_cursor": result.next_cursor}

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
                if (game := store.get_game_version_without_code(x.game_id, x.game_version))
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

    if debug_tools:

        @app.put(
            "/v2/admin/users/{user_id}/test-account",
            dependencies=[MasterPassword],
            include_in_schema=False,
        )
        def set_test_account(platform: Platform, user_id: str, body: ReferralTestAccountUpdate):
            store_of(platform)
            platform.set_test_account(user_id=user_id, is_test_account=body.is_test_account)
            return {"is_test_account": body.is_test_account}

        @app.get(
            "/v2/admin/referrals/summary",
            dependencies=[MasterPassword],
            include_in_schema=False,
        )
        def referral_summary(platform: Platform):
            from game_platform.scaling_referrals import report

            try:
                store = store_of(platform)
                if getattr(store.client, "ram_first", False):
                    snapshot = platform.current_referral_snapshot()
                    return {
                        "summary": snapshot["summary"],
                        "generated_at": snapshot["generated_at"],
                        "consistency": "recent live snapshot",
                    }
                _, job, _ = report(store)
                return {
                    "summary": job["summary"],
                    "generated_at": job["generated_at"],
                    "consistency": "offline snapshot",
                }
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc

        @app.get(
            "/v2/admin/referrals/users",
            dependencies=[MasterPassword],
            include_in_schema=False,
        )
        def referral_users(
            platform: Platform,
            parent_id: str | None = Query(None, max_length=512),
            q: str = Query("", max_length=200),
            limit: int = Query(50, ge=1, le=100),
            cursor: str | None = None,
        ):
            from game_platform.scaling_referrals import live_users, users

            try:
                store = store_of(platform)
                if getattr(store.client, "ram_first", False):
                    return live_users(
                        platform.current_referral_snapshot(), namespace=store.namespace,
                        parent_id=parent_id, q=q, limit=limit, cursor=cursor,
                    )
                return users(
                    store,
                    parent_id=parent_id,
                    q=q,
                    limit=limit,
                    cursor=cursor,
                )
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc

        @app.get(
            "/v2/admin/{kind}", dependencies=[MasterPassword], include_in_schema=False
        )
        def browse(
            platform: Platform,
            kind: str,
            limit: int = Query(50, ge=1, le=100),
            cursor: str | None = None,
        ):
            if kind not in (
                "users",
                "translations",
                "games",
                "game_versions",
                "matches",
                "game_version_errors",
            ):
                raise HTTPException(404, "unknown collection")
            result = page(
                store_of(platform), kind, limit=limit, cursor=cursor, scope="admin"
            )
            if kind == "users":
                # Master-password debug surface: like the other debug tools,
                # it includes the password (the API credential the console
                # needs to act as the user).
                items = [
                    UserWithPasswordOut.of_user(user).model_dump() | {"is_test_account": user.is_test_account}
                    for user in result.items
                ]
            elif kind == "matches":
                prefetch = getattr(store_of(platform), "prefetch_game_versions", None)
                if prefetch is not None:
                    prefetch((x.game_id, x.game_version) for x in result.items if x.state is not None)
                items = [_match_out(platform, x, include_ratings=False) for x in result.items]
            elif kind in ("games", "game_versions"):
                items = [GameSummaryOut.of(x) for x in result.items]
            else:
                items = result.items
            return {"items": items, "next_cursor": result.next_cursor}
