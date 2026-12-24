"""Derive authoring artifacts from a new draft using the existing game VMs."""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from html import escape

from game_platform.build_policy import static_tutorial
from game_platform.declarative_ui import DeclarativeLogic, visible_pieces
from game_platform.game_artifacts import validate_cover
from game_platform.game_builder_catalog import CARD_CATEGORIES
from game_platform.game_logic import GameLogic, GameLogicError, InvalidMoveError
from game_platform.game_testing import remember_path
from game_platform.game_traces import MAX_MOVES_PER_MATCH
from game_platform.game_walkthrough import _players, replay_walkthrough
from game_platform.game_ui_actions import exercise_opening_bid, replay_actions, scene_event, ui_message


MAX_REHEARSAL_VISITS = 24


def require_visible_cards(spec, scene, context):
    for piece in visible_pieces(scene).values():
        shape = spec["piece_types"][piece["type"]]["shape"]
        if shape in ("card", "card_pile") and piece.get("count", 1) > 0 and piece.get("opacity", 1) > 0:
            return
    raise ValueError(f"{context} must show playing cards using visible card or occupied card_pile pieces.")


def check_card_choices(scene, choices):
    buttons = sum(c.get("kind", "button") == "button" for c in scene.get("controls", []))
    if (buttons >= choices >= 10 and not scene.get("targets")
            and not any(p.get("actions") for p in visible_pieces(scene).values())):
        raise ValueError(f"{buttons} buttons for {choices} choices with no interactive pieces. "
                         "Select cards directly, then use one contextual action. Keep pass or confirm separate.")


REHEARSAL_SEEDS = {21: "computerMove", 66: "randomMove", 117: "computerMove"}


def caption_move_indices(move_count):
    """Return the opening and finishing move indices, each exactly once."""
    return [*range(min(3, move_count - 1)), move_count - 1]


def visible_changes(before, after):
    """Sample literal before/after values for captions. Ignore changing choice lists."""
    changes = []

    def visit(left, right, path):
        if len(changes) >= 16 or len(path) >= 12 or left == right:
            return
        if isinstance(left, dict) and isinstance(right, dict):
            for key in left:
                if key in right and key not in ("legal", "legal_moves"):
                    visit(left[key], right[key], [*path, key[:50]])
        elif isinstance(left, list) and isinstance(right, list):
            if len(left) != len(right):
                changes.append([path + ["length"], len(left), len(right)])
            else:
                for i, (a, b) in enumerate(zip(left, right)):
                    visit(a, b, [*path, i])
        elif not isinstance(left, (list, dict)) and not isinstance(right, (list, dict)):
            changes.append([path, str(left)[:80], str(right)[:80]])

    visit(before, after, [])
    return changes


def replay_hints(seed, selector, turns, indices):
    """Give test authors reproducible examples without copying entire states."""
    first = {}
    repeats = []
    for ply, row in enumerate(turns):
        move = row["move"]
        kind = str(move.get("type", ""))[:60] if isinstance(move, dict) else ""
        phase = str(row["before"]["state"].get("phase", ""))[:60]
        if len(first) < 12:
            first.setdefault((phase, kind), ply)
        if row["after"]["turn"] and row["after"]["turn"][0] == row["player"]:
            repeats.append(ply)
    selected = sorted({0, len(turns) - 1, *first.values(), *repeats[:3]})
    return {"seed": seed, "bot": selector, "players": len(turns[0]["ctx"]["players"]),
            "length": len(turns), "same_actor_again_after_ply": repeats[:3],
            "move_indices": indices if len(indices) <= 200 and None not in indices else [],
            "actions": [{"ply": i, "player": turns[i]["player"], "move": turns[i]["move"]}
                        for i in selected if len(json.dumps(turns[i]["move"])) <= 500],
            "outcome": turns[-1]["after"].get("outcome")}


def rehearse(draft, *, regressions=None):
    current = {}
    try:
        return _rehearse(draft, regressions or [], current)
    except (GameLogicError, InvalidMoveError, ValueError) as exc:
        if current:
            remember_path(regressions, current["seed"], current["moves"])
            if "position" in current:
                # Separate private repair context from the player-facing error.
                exc.synthetic_input = json.dumps(current["position"], ensure_ascii=False)[:2400]
        raise


def _rehearse(draft, regressions, current):
    schemas = {key: draft["unit_tests"][key + "_schema"] for key in ("state", "move", "view")}
    logic = GameLogic(draft["server_code"], game_schemas=schemas)
    counts = sorted(draft["allowed_player_counts"])
    kinds = draft.get("supported_match_kinds")
    if kinds == ["multiplayer"]:
        counts = [count for count in counts if count >= 2]
    if not counts:
        raise ValueError("A multiplayer rehearsal requires at least two seats.")
    for count in counts[1:]:
        ctx = {"players": _players(count), "pot": 0, "move_count": 0}
        try:
            logic.call("newMatch", ctx=ctx, seed=21)
        except GameLogicError as exc:
            raise ValueError(f"newMatch failed for {count} players: {exc}") from exc
    players = _players(counts[0])
    best = None
    # Only bounded, deterministic matches. This is authoring material, not
    # evidence for the publication gate, which independently checks the draft.
    # A shorter walkthrough does not prove a longer branch is playable.
    # Exercise all three seeds to the same bound on every repair and replay
    # any failing prefixes the new selectors stopped choosing.
    fresh = {}
    hints = []
    failures = []
    last_unfinished = None
    for seed, saved in [*((seed, []) for seed in REHEARSAL_SEEDS),
                        *((row["seed"], row["moves"]) for row in regressions)]:
        if seed in fresh and fresh[seed][:len(saved)] == saved:
            continue
        selector = REHEARSAL_SEEDS[seed]
        current.clear()
        current.update(seed=seed, moves=[])
        ctx = {"players": players, "pot": 0, "move_count": 0}
        initial = logic.call("newMatch", ctx=ctx, seed=seed)
        result = initial
        turns = []
        indices = []
        visits = Counter()
        checked_move_order = False
        for ply in range(MAX_MOVES_PER_MATCH):
            if result["turn"] is None:
                break
            ctx = {**ctx, "move_count": ply}
            player = result["turn"][0]
            state = result["state"]
            current["position"] = {"seed": seed, "ply": ply, "actor": player,
                                   "selector": selector, "action": None, "state": state}
            fingerprint = (player, json.dumps(state, sort_keys=True))
            visits[fingerprint] += 1
            if visits[fingerprint] >= MAX_REHEARSAL_VISITS:
                break
            # Private rules can compute moves only in viewFor. An empty list in
            # hidden state says nothing about the choices the player can see.
            view = state if draft.get("all_state_public") else logic.call(
                "viewFor", state, player, ctx=ctx, seed=seed)
            offered = view.get("legal_moves") if isinstance(view, dict) else None
            if offered == []:
                phase = str(view.get("phase", "unknown"))[:60]
                lengths = {k: len(v) for k, v in view.items() if isinstance(v, list)}
                preceding = json.dumps(turns[-1]["move"])[:300] if turns else "newMatch"
                raise ValueError(f"An ongoing state has an empty legal_moves array after {ply} moves "
                                 f"in phase {phase}, seed {seed}. Previous action: {preceding}. "
                                 f"Visible array lengths: {json.dumps(lengths)[:350]}. "
                                 "Check exhaustion of resources, phase transitions and legal finishes. "
                                 "Prevent actions that would strand a player without a legal continuation.")
            move = logic.call(selector, state, player, ctx=ctx, seed=seed + ply + 1)
            if isinstance(offered, list) and move not in offered:
                raise ValueError(f"{selector} did not return one of the actual legal_moves. Use the same "
                                 "offered moves for players and bots. Generate chance outcomes in applyMove. "
                                 f"Seed {seed}, ply {ply}, actor {player}. Returned {str(move)[:240]}. "
                                 f"First choices: {str(offered[:5])[:400]}.")
            if ply == 0:
                move = exercise_opening_bid(move, offered)
            if ply < len(saved):
                if saved[ply]["player_id"] != player:
                    # A corrected transition may change the next actor.
                    break
                move = saved[ply]["move"]
            current["moves"].append({"player_id": player, "move": move})
            current["position"]["action"] = move
            try:
                after = logic.call("applyMove", state, player, move, ctx=ctx, seed=seed + ply + 1)
            except InvalidMoveError as exc:
                if ply < len(saved) and (not isinstance(offered, list) or move not in offered):
                    # Disallowing a formerly legal action can fix a dead end.
                    # The whole seed already ran with current legal choices.
                    break
                seat = next(i for i, entry in enumerate(players) if entry["id"] == player)
                raise ValueError(f"applyMove rejected the rehearsed move {ply + 1}, seed {seed}, "
                                 f"seat {seat}: {move!r}. {str(exc)[:250]} "
                                 "Use a single legality check for the offered moves, bot and applyMove.") from exc
            if ply == 0:
                wrong_player = next((p["id"] for p in players if p["id"] not in result["turn"]), None)
                if wrong_player:
                    try:
                        logic.call("applyMove", state, wrong_player, move, ctx=ctx, seed=seed + ply + 1)
                    except InvalidMoveError:
                        pass
                    else:
                        raise ValueError("applyMove accepted a legal move from an out-of-turn player.")
            if not checked_move_order and isinstance(move, dict) and len(move) > 1:
                permuted = dict(reversed(list(move.items())))
                try:
                    replayed = logic.call("applyMove", state, player, permuted,
                                          ctx=ctx, seed=seed + ply + 1)
                except InvalidMoveError as exc:
                    raise ValueError("A legal move was rejected when its JSON fields were reordered. "
                                     "Compare field names and values without depending on ordering.") from exc
                if replayed != after:
                    raise ValueError("The result changed when a move's JSON fields were reordered.")
                checked_move_order = True
            indices.append(offered.index(move) if isinstance(offered, list) and move in offered else None)
            turns.append({"before": result, "after": after, "move": move, "ctx": ctx, "player": player})
            result = after
        if saved:
            continue
        current.pop("position", None)
        fresh[seed] = current["moves"]
        if result["turn"] is None and turns:
            hints.append(replay_hints(seed, selector, turns, indices))
            if not best or len(turns) < len(best["turns"]):
                best = {"seed": seed, "turns": turns}
        elif result["turn"] is None:
            failures.append(f"Seed {seed}: the match ended at setup without a move.")
        else:
            repeated = max(visits.values(), default=0)
            progress = (
                f"The match was still ongoing after {len(turns)} moves, {len(visits)} distinct states "
                f"including the actor. "
            )
            if repeated > 1:
                progress += (f"The same state and actor recurred {repeated} times. Check the bot's "
                             "progress score, blocked goal slots and reversible move tie-breaks. ")
            if len(turns) == MAX_MOVES_PER_MATCH:
                progress += ("Compare actual moves per scoring unit with the plan. Check the end condition "
                             "and progress across units. Preserve the requested rules and every choice. "
                             "Never use an arbitrary cutoff. ")
            failures.append(f"Seed {seed}: {progress}")
            last_unfinished = (initial, turns, result)
    if best is None:
        detail = ""
        if last_unfinished is not None:
            initial, turns, result = last_unfinished
            detail = (
                f" Initial state: {json.dumps(initial['state'])[:700]}. "
                f"Last six moves: {json.dumps([entry['move'] for entry in turns[-6:]])[:500]}. "
                f"Last state: {json.dumps(result['state'])[:900]}."
            )
        raise ValueError("No completed rehearsal with a playable move was found. " + " ".join(failures) + detail)
    current.update(seed=best["seed"], moves=fresh[best["seed"]])
    best["replays"] = hints
    caption_indices = caption_move_indices(len(best["turns"]))
    best["caption_move_numbers"] = [index + 1 for index in caption_indices]
    best["caption_evidence"] = []
    for index in caption_indices:
        entry = best["turns"][index]
        def visible(result, offset):
            if draft.get("all_state_public"):
                return result["state"]
            context = {**entry["ctx"], "move_count": entry["ctx"]["move_count"] + offset}
            return logic.call("viewFor", result["state"], entry["player"], ctx=context, seed=best["seed"])

        best["caption_evidence"].append(visible_changes(visible(entry["before"], 0), visible(entry["after"], 1)))
    last = best["turns"][-1]
    # The walkthrough itself is free. Exercise the same terminal transition
    # with stakes before spending time on presentation and localization.
    for roster in (players, [{**player, "kind": "computer"} if index == 1 else player
                             for index, player in enumerate(players)]):
        stakes = [{**player, "max_loss": int(player["kind"] == "human")} for player in roster]
        ctx = {**last["ctx"], "players": stakes, "pot": sum(player["max_loss"] for player in stakes)}
        logic.call("applyMove", last["before"]["state"], last["player"], last["move"], ctx=ctx,
                   seed=best["seed"] + last["ctx"]["move_count"] + 1)
    opening = best["turns"][0]
    best["initial_view"] = opening["before"]["state"] if draft.get("all_state_public") else logic.call(
        "viewFor", opening["before"]["state"], opening["player"], ctx=opening["ctx"], seed=best["seed"],
    )
    return best


def image_for(spec, scene, caption):
    width, height = spec["viewport"]["width"], spec["viewport"]["height"]
    output = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">',
              '<rect width="100%" height="100%" fill="#f6eee1"/>']

    def color(value, fallback):
        return value if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{3,8}", value) else fallback

    boards = {board["id"]: board for board in spec.get("boards", ())}
    for board in boards.values():
        x, y = board.get("x", 0), board.get("y", 0)
        w, h = board.get("width", width), board.get("height", height)
        fill = color(board.get("color"), "#c6a17e")
        output.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}"/>')
        if board.get("kind") == "grid":
            rows, cols = board["rows"], board["columns"]
            for r in range(rows):
                for c in range(cols):
                    if (r + c) % 2:
                        alternate = color(board.get("alternate_color"), "#926d53")
                        output.append(f'<rect x="{x+c*w/cols}" y="{y+r*h/rows}" width="{w/cols}" '
                                      f'height="{h/rows}" fill="{alternate}"/>')
    for path in scene.get("paths", ()):
        if path.get("points"):
            points = " ".join(f'{p["x"]},{p["y"]}' for p in path["points"])
            line = color(path.get("color"), "#76533a")
            output.append(f'<polyline points="{points}" fill="none" stroke="{line}" '
                          f'stroke-width="{path.get("width", 2)}"/>')
    for item in scene.get("pieces", ()):
        if item.get("hidden") or item.get("parent") or item["board"] not in boards:
            continue
        board, point = boards[item["board"]], item["position"]
        if "cell" in point:
            cell = next((c for c in board.get("cells", ()) if c["id"] == point["cell"]), None)
            if cell is not None:
                x, y = cell["x"], cell["y"]
            elif board.get("kind") == "grid":
                r, c = divmod(int(point["cell"]), board["columns"])
                x = (c + .5) * board["width"] / board["columns"]
                y = (r + .5) * board["height"] / board["rows"]
            else:
                continue
        else:
            x, y = point["x"], point["y"]
        x, y = x + board.get("x", 0), y + board.get("y", 0)
        shape = spec["piece_types"][item["type"]]
        size = min(shape.get("width", 36), shape.get("height", 36))
        fill = color(shape.get("color"), "#e7d2ae")
        line = color(shape.get("border_color"), "#634739")
        if shape["shape"] in ("rect", "card", "dice"):
            output.append(f'<rect x="{x-size/2}" y="{y-size/2}" width="{size}" height="{size}" '
                          f'rx="4" fill="{fill}" stroke="{line}"/>')
        else:
            output.append(f'<circle cx="{x}" cy="{y}" r="{size/2}" fill="{fill}" stroke="{line}"/>')
        if item.get("text"):
            text = escape(str(item["text"]))
            output.append(f'<text x="{x}" y="{y+size/6}" text-anchor="middle" fill="{line}" '
                          f'font-size="{size/2}">{text}</text>')
    return {"caption": caption, "svg": "".join([*output, "</svg>"])}


def complete(draft, rehearsal, captions, *, cover_svg, action_paths=None):
    cover = {"caption": "Cover", "svg": cover_svg}
    validate_cover(cover)
    steps = rehearsal["turns"]
    spec = draft["declarative_ui"]
    ui = DeclarativeLogic(spec, draft_diagnostics=True)
    for regression in rehearsal.get("ui_regressions", []):
        message = {**regression["message"], "strings": spec.get("strings", {})}
        try:
            frame = ui.reduce(message)
            actions = scene_event(ui, message, frame, regression["move"], budget=180,
                                  depth=16, return_path=True, diagnose=True, distinct_targets=True)
            replay_actions(ui, message, frame, regression["move"], actions, distinct_targets=True)
        except ValueError as exc:
            raise ValueError(f"Previous guided play failure at ply {message['move_count']}, "
                             f"seat {message['my_player_index']}: {exc}") from exc
    card_game = draft.get("category") in CARD_CATEGORIES
    public = draft["all_state_public"]
    schemas = {key: draft["unit_tests"][key + "_schema"] for key in ("state", "move", "view")}
    logic = GameLogic(draft["server_code"], game_schemas=schemas)
    caption_indices = caption_move_indices(len(steps))
    caption_count = len(caption_indices) + 1
    if (len(captions) != caption_count or any(not isinstance(c, str) or not c.strip() for c in captions)
            or len(set(captions)) != caption_count):
        move_numbers = ", ".join(str(index + 1) for index in caption_indices)
        raise ValueError(f"Supply {caption_count} distinct captions: the goal, then moves {move_numbers} in order.")

    paths = {} if action_paths is None else action_paths
    move_numbers = {str(index) for index in range(1, len(steps) + 1)}
    if (not isinstance(paths, dict) or len(paths) > 40 or any(
            key not in move_numbers or
            not isinstance(path, list) or not 1 <= len(path) <= 32
            for key, path in paths.items())):
        raise ValueError("Supply at most 40 action_paths keyed by rehearsal move number, with 1–32 events each.")

    snapshots = {}

    def capture(label, message, scene):
        # The browser gets only the scene and renderer metadata from a synthetic match.
        snapshots[label] = {**message, "state": {}, "view": scene}

    busiest = None
    seen_actions = set()
    for index, entry in enumerate(steps):
        move = entry["move"]
        shape = type(move).__name__
        if isinstance(move, dict):
            shape = tuple((field, value if field in ("type", "kind", "action") and isinstance(value, str)
                           else type(value).__name__) for field, value in sorted(move.items()))
        path = paths.get(str(index + 1))
        if path is None and index >= 3 and index != len(steps) - 1 and (shape in seen_actions or len(seen_actions) >= 16):
            continue
        first_of_kind = shape not in seen_actions
        seen_actions.add(shape)
        ctx = entry["ctx"]
        seat = next(i for i, player in enumerate(ctx["players"]) if player["id"] == entry["player"])
        message = ui_message(logic, entry["before"], ctx, seat, rehearsal["seed"], spec.get("strings"),
                             public_rules_state=public)
        try:
            frame = ui.reduce(message)
            scene = frame["scene"]
            view = message["view"]
            choices = view.get("legal_moves") if isinstance(view, dict) else None
            count = len(choices) if isinstance(choices, list) else 0
            if card_game:
                check_card_choices(scene, count)
            if index == 0:
                capture("opening", message, scene)
            else:
                density = (len(scene.get("controls", [])), count, len(scene.get("pieces", [])))
                if busiest is None or density > busiest:
                    busiest = density
                    capture("busy turn", message, scene)
            if index == 0 and card_game:
                require_visible_cards(spec, frame["scene"], "The opening turn")
            if path is None:
                scene_event(ui, message, frame, move, diagnose=True)
            else:
                replay_actions(ui, message, frame, move, path)
            # Probe an interior option as well as the rehearsed move. In particular,
            # a wager UI with only minimum and maximum buttons cannot play its rules.
            if first_of_kind and isinstance(move, dict) and isinstance(message["view"], dict):
                offered = message["view"].get("legal_moves", [])
                alternatives = ([item for item in offered if isinstance(item, dict) and
                                 item.get("type") == move.get("type")] if isinstance(offered, list) else [])
                if len(alternatives) >= 3:
                    middle = alternatives[len(alternatives) // 2]
                    if middle != move:
                        scene_event(ui, message, frame, middle, diagnose=True)
                # A range can expose only its two endpoints as examples. Ask the
                # rules whether an unlisted value is legal before requiring it in the UI.
                for field, value in move.items():
                    if type(value) is not int:
                        continue
                    amounts = [item[field] for item in alternatives if type(item.get(field)) is int and
                               {**item, field: value} == move]
                    if len(amounts) < 2 or max(amounts) - min(amounts) < 2:
                        continue
                    middle = {**move, field: (min(amounts) + max(amounts)) // 2}
                    if middle in alternatives:
                        continue
                    try:
                        logic.call("applyMove", entry["before"]["state"], entry["player"], middle,
                                   ctx=ctx, seed=rehearsal["seed"] + index + 1)
                    except InvalidMoveError:
                        continue
                    scene_event(ui, message, frame, middle, diagnose=True)
        except ValueError as exc:
            raise ValueError(f"Walkthrough move {index + 1} cannot be played through the UI: {exc}") from exc

    def picture(result, ctx, seat, caption, *, sample=None):
        message = ui_message(logic, result, ctx, seat, rehearsal["seed"], spec.get("strings"),
                             public_rules_state=public)
        if sample:
            message["replay"] = {"index": ctx["move_count"], "total": len(steps)}
        elif message["acting_for_player_index"] is None and result["turn"] and "waiting" not in snapshots:
            capture("waiting", message, ui.reduce(message)["scene"])
        message["acting_for_player_index"] = None
        scene = ui.reduce(message)["scene"]
        if sample:
            capture(sample, message, scene)
        if sample == "walkthrough opening" and card_game:
            require_visible_cards(spec, scene, "The read-only opening shown in the walkthrough")
        return image_for(spec, scene, caption)

    cases = []
    indexes = [0, len(steps) // 2, len(steps) - 1]
    for kind, index in zip(("initial", "intermediate", "terminal"), indexes, strict=True):
        entry = steps[index]
        before, after, ctx = entry["before"], entry["after"], entry["ctx"]
        player = entry["player"]
        seat = next(i for i, p in enumerate(ctx["players"]) if p["id"] == player)
        other = (seat + 1) % len(ctx["players"])
        after_ctx = {**ctx, "move_count": ctx["move_count"] + 1}
        seed = rehearsal["seed"] + index + int(index != 0)
        before_views = [ui_message(logic, before, ctx, i, seed, public_rules_state=public)["view"]
                        for i in (seat, other)]
        after_views = [ui_message(logic, after, after_ctx, i, seed, public_rules_state=public)["view"]
                       for i in (seat, other)]
        cases.append({
            "name": kind.title() + " move", "description": "Replay a witnessed legal move.",
            "kind": kind, "ctx": {**ctx, "seed": seed},
            "player_id": player, "other_player_id": ctx["players"][other]["id"], "move": entry["move"],
            "state": before["state"], "view_of_mover": before_views[0], "view_of_other": before_views[1],
            "expected_state": after["state"], "expected_view_of_mover": after_views[0],
            "expected_view_of_other": after_views[1], "expected_turn": after["turn"],
            "images": [picture(before, ctx, i, "Before the move") for i in (seat, other)] +
                      [picture(after, after_ctx, i, "After the move") for i in (seat, other)],
            **({"expected_outcome": after.get("outcome"), "expected_payouts": after["payouts"]}
               if after["turn"] is None else {}),
        })
    sample = steps[indexes[1]]
    last = steps[-1]
    picture(last["before"], last["ctx"], 0, "Final choice", sample="before final move")
    walk = [{"text": captions[0]}]
    move_captions = dict(zip(caption_indices, captions[1:], strict=True))
    for index, entry in enumerate(steps):
        caption = move_captions.get(index)
        walk.append({**({"text": caption} if caption else {}), "move": entry["move"]})

    return {
        "tutorial": static_tutorial(captions[0]),
        "walkthrough": {"seed": rehearsal["seed"], "vary_seed": True, "steps": walk},
        "unit_tests": {**draft["unit_tests"], "cases": cases},
        "images": [
            cover,
            picture(steps[0]["before"], steps[0]["ctx"], 0, "Opening position", sample="walkthrough opening"),
            picture(sample["before"], sample["ctx"], 0, "During the game"),
            picture(last["after"], {**last["ctx"], "move_count": len(steps)}, 0, "Finished game", sample="finish"),
        ],
        "_review_scenes": snapshots,
    }


def revision_preview(draft):
    """Project a few canonical walkthrough positions without changing its script."""
    spec = draft["declarative_ui"]
    ui = DeclarativeLogic(spec, draft_diagnostics=True)
    schemas = {key: draft["unit_tests"][key + "_schema"] for key in ("state", "move", "view")}
    public = draft.get("all_state_public", False)
    snapshots = {}

    def capture(label, logic, result, ctx, seed):
        active = (result["turn"] or [None])[0]
        seat = next((i for i, player in enumerate(ctx["players"]) if player["id"] == active), 0)
        message = ui_message(logic, result, ctx, seat, seed, spec.get("strings"), public_rules_state=public)
        scene = ui.reduce(message)["scene"]
        snapshots[label] = {"message": {**message, "state": {}, "view": scene}, "seed": seed}

    problems = replay_walkthrough(draft["server_code"], schemas, draft["walkthrough"],
                                  draft["allowed_player_counts"], all_state_public=public, observe=capture)
    if problems:
        raise ValueError("Cannot render a preview of the canonical walkthrough")
    return snapshots


def main():
    from game_platform.game_builder_worker import restrict
    restrict(cpu_seconds=65)
    data = json.load(sys.stdin)
    try:
        if data["operation"] == "rehearse":
            result = rehearse(data["draft"], regressions=data.get("regressions"))
        elif data["operation"] == "revision_preview":
            result = revision_preview(data["draft"])
        else:
            result = complete(data["draft"], data["rehearsal"], data["captions"],
                              cover_svg=data["cover_svg"], action_paths=data.get("action_paths"))
        print(json.dumps({"result": result}, ensure_ascii=False))
    except Exception as error:
        print(json.dumps({"error": str(error)[:3000],
                          "synthetic_input": getattr(error, "synthetic_input", ""),
                          **({"regressions": data["regressions"]} if "regressions" in data else {})}))


if __name__ == "__main__":
    main()
