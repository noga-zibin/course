"""Recreate a pinned API game or development candidate on the disposable server."""
import datetime as dt

from game_platform.models import Game, GameRules


def catalog_game(game: dict) -> Game:
    return Game(
        id=game["id"], version=game["version"], name=game["name"],
        description=game["description"], code=game["code"],
        server_code=game.get("server_code"), game_schemas=game.get("game_schemas"),
        category=game.get("category"), popularity_score=game.get("popularity_score"),
        match_display=game.get("match_display"),
        all_state_public=game["all_state_public"],
        pass_and_play_handoff=game.get("pass_and_play_handoff"),
        alternative_names=tuple(game.get("alternative_names", ())),
        hidden_alternative_names=tuple(game.get("hidden_alternative_names", ())),
        rules=GameRules(
            allowed_player_counts=tuple(game["allowed_player_counts"]),
            supported_match_kinds=(tuple(game["supported_match_kinds"]) if game.get("supported_match_kinds") else None),
            allows_leave_mid_match=game["allows_leave_mid_match"],
            allows_join_mid_match=game["allows_join_mid_match"],
        ),
        import_package={
            # Older public games can still require a viewFor projection.
            "public_rules_state": game.get("public_rules_state", False),
            "interactive_tutorial": game.get("interactive_tutorial"),
            "walkthrough": game.get("walkthrough"),
            "declarative_ui": game.get("declarative_ui"),
            "rules_text": game["game_logic_rules"], "ui_text": game["game_ui_rules"],
            "tutorial": {"html": game["tutorial_html"], "text": game["tutorial_text"]},
            "translations": game["translations"],
            "images": game.get("images", []),
        },
        created_at=dt.datetime.fromisoformat(game["created_at"]),
        updated_at=dt.datetime.fromisoformat(game["updated_at"]),
    )
