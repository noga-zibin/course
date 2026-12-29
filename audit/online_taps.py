"""Plan one turn on the disposable server. Only Playwright can submit the move."""

from game_platform.declarative_ui import DeclarativeLogic, visible_pieces
from game_platform.game_ui_actions import replay_actions, scene_event, ui_message


def piece_name(piece):
    if piece.get("face") == "back":
        return "Covered piece" + (f' · {piece["count"]}' if "count" in piece else "")
    name = piece.get("aria_label") or piece.get("text") or str(
        piece.get("die_value", piece.get("count", piece["id"])))
    # Playwright collapses whitespace before matching accessible names.
    return " ".join(name.split())


def plan(platform, match_id):
    match = platform.get_match(match_id)
    game = platform.get_match_game(match_id)
    seat = min(match.turn_of_player_indices)
    ctx = platform._game_ctx(match)
    player = ctx["players"][seat]["id"]
    move = platform._call_logic(game, match, "computerMove", match.state, player)
    spec = game.import_package["declarative_ui"]
    ui = DeclarativeLogic(spec)
    result = {"state": match.state, "turn": [ctx["players"][i]["id"] for i in match.turn_of_player_indices]}
    message = ui_message(platform._logic_for(game), result, ctx, seat, platform._view_seed(match, player),
                         spec.get("strings"), public_rules_state=game.import_package.get("public_rules_state"))
    frame = ui.reduce(message)
    path = scene_event(ui, message, frame, move, return_path=True, diagnose=True)
    taps = []

    def locate(scene):
        event = path[len(taps)]
        if event["type"] != "tap":
            raise ValueError(f'Expected a tappable piece, got {event}')
        # Portal gives omitted actions a default tap and draws each visible
        # child with its root's actions. Those buttons also affect nth(index).
        visible = visible_pieces(scene)

        def tappable(piece):
            while "parent" in piece:
                piece = visible[piece["parent"]]
            return "tap" in piece.get("actions", ("tap",))

        pieces = sorted((p for p in visible.values() if tappable(p)),
                        key=lambda p: p.get("z", 0))
        index = next(i for i, p in enumerate(pieces) if p["id"] == event["id"])
        label = piece_name(pieces[index])
        taps.append({"label": label, "index": sum(piece_name(p) == label for p in pieces[:index])})

    replay_actions(ui, message, frame, move, path, observe=locate)
    return {"seat": seat, "count": len(match.moves), "move": move, "taps": taps}
