"""Publish the reviewed packages through the ordinary authoring and import APIs.

Runs real QuickJS rules and presentation events, then asks the server to replay
every trace. This is protocol/rules evidence; run the browser suite separately
for layout and gestures. It creates authoring traces and game records, never
production accounts or matches. Private submission secrets stay in a mode-0600
file outside the checkout. Re-running resumes the same publications.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from game_platform.agent_import import GameImport, GameSubmission
from game_platform.declarative_ui import DeclarativeLogic
from game_platform.game_contract import ContractLogic
from game_platform.public_game_state import verify_public_view
from game_platform.game_traces import RESOLUTIONS, canonical_json, step4_required_pairs
from game_platform.tools.declarative_demo import DEMO_KINDS

PACKAGES = Path(__file__).resolve().parents[1] / "games" / "declarative"


def ui_message(logic, result, ctx, seat, seed, strings=None, *, public_rules_state=False):
    player_id = ctx["players"][seat]["id"]
    state = result["state"]
    view = state if public_rules_state else logic.call("viewFor", state, player_id, ctx=ctx, seed=seed)
    return {
        "type": "state_changed", "state": view, "view": view,
        "status": "over" if result["turn"] is None else "ongoing",
        "move_count": ctx["move_count"], "my_player_index": seat, "token_pot": ctx.get("pot", 0),
        "acting_for_player_index": seat if player_id in (result["turn"] or []) else None,
        "turn_of_player_indices": None if result["turn"] is None else [
            next(i for i, p in enumerate(ctx["players"]) if p["id"] == pid)
            for pid in result["turn"]
        ],
        "players": [{"player_index": i, "player_id": p["id"],
                     "kind": p["kind"], "name": p["display_name"],
                     "active": p.get("active", True), "picture_url": p.get("picture_url", "")}
                    for i, p in enumerate(ctx["players"])],
        "locale": "en", "direction": "ltr", "strings": strings or {},
    }


def offered_events(scene, move=None):
    """Every event a player can send from this scene, including rotate/flip tools."""
    pieces = [piece for piece in scene.get("pieces", []) if not piece.get("hidden")]
    events = [{"type": "drop", "id": p["id"], "piece_id": p["id"], "target_id": target}
              for p in pieces for target in p.get("move_targets", [])]
    events += [{"type": "tap", "id": item["id"]}
               for item in scene.get("targets", []) if not item.get("disabled")]
    events += [{"type": "tap", "id": control["id"]}
               for control in scene.get("controls", [])
               if control.get("kind", "button") == "button" and not control.get("disabled")]
    if isinstance(move, dict):
        for control in scene.get("controls", ()):
            identifier = control["id"]
            value = move.get(identifier)
            if control.get("disabled"):
                continue
            text = control.get("kind") == "text" and isinstance(value, str)
            number = (control.get("kind") == "number" and type(value) in (int, float)
                      and control.get("min", value) <= value <= control.get("max", value))
            if text or number:
                events.append({"type": "change", "id": identifier, "value": value})
    events += [{"type": "tap", "id": item["id"]} for item in pieces
               if "tap" in item.get("actions", [])]
    for piece in pieces:
        if "rotate" in piece.get("actions", []):
            events += [{"type": "rotate", "id": piece["id"], "delta": 90},
                       {"type": "rotate", "id": piece["id"], "delta": -90}]
        if "flip" in piece.get("actions", []):
            events.append({"type": "flip", "id": piece["id"]})
    return events


def _move_tokens(value):
    """Scalar values of a move, as the strings a reviewed package uses in IDs."""
    if isinstance(value, dict):
        return {token for item in value.values() for token in _move_tokens(item)}
    if isinstance(value, list):
        return {token for item in value for token in _move_tokens(item)}
    return {str(value).lower()}


def _dos_match_event(ui, message, frame, move):
    def tap(ident):
        nonlocal frame
        event = {"type": "tap", "id": ident}
        if event not in offered_events(frame["scene"]):
            raise ValueError(f"Dos did not offer {ident}")
        frame = ui.reduce({"type": "ui_event", "event": event,
                           "state_changed": message}, frame.get("local_state"))

    def page_to(key, index):
        target = index // 14
        prefix = "dos_hand" if key == "handPage" else "dos_center"
        seen = set()
        for _ in range(32):
            current = frame["local_state"][key]
            if current == target:
                return
            if current in seen:
                raise ValueError("Dos pagination did not advance toward the selected card")
            seen.add(current)
            direction = "next" if current < target else "previous"
            tap(f"{prefix}_{direction}")
        raise ValueError("Dos pagination exceeded its action limit")

    for placement in move["placements"]:
        for ref in sorted(placement["cards"], key=lambda item: item["i"]):
            page_to("handPage", ref["i"])
            tap(f"dos_hand_{ref['i']}")
        page_to("centerPage", placement["pile"])
        tap(f"dos_pile_{placement['pile']}")
        edit = frame["local_state"]["dosEdit"]
        if edit:
            for index, ref in enumerate(edit["placement"]["cards"]):
                desired = next(item for item in placement["cards"] if item["i"] == ref["i"])
                for key in ("num", "color"):
                    if key in ref:
                        for _ in range(10):
                            if frame["local_state"]["dosEdit"]["placement"]["cards"][index][key] == desired[key]:
                                break
                            tap(f"dos_cycle_{key}_{index}")
                        else:
                            raise ValueError("Dos declaration was not reachable")
            for key, suffix in (("centerNum", "num"), ("centerColor", "color")):
                if key in edit["placement"]:
                    for _ in range(10):
                        if frame["local_state"]["dosEdit"]["placement"][key] == placement[key]:
                            break
                        tap(f"dos_cycle_center_{suffix}")
                    else:
                        raise ValueError("Dos center declaration was not reachable")
            tap("dos_add_match")
    if move.get("bonus"):
        tap("dos_bonus_mode")
        for ref in move["bonus"]:
            page_to("handPage", ref["i"])
            tap(f"dos_hand_{ref['i']}")
            index = len(frame["local_state"]["dosBonus"]) - 1
            for key in ("num", "color"):
                if key in ref:
                    for _ in range(10):
                        if frame["local_state"]["dosBonus"][index][key] == ref[key]:
                            break
                        tap(f"dos_cycle_bonus_{index}")
                    else:
                        raise ValueError("Dos bonus declaration was not reachable")
    for event in offered_events(frame["scene"]):
        result = ui.reduce({"type": "ui_event", "event": event,
                            "state_changed": message}, frame.get("local_state"))
        if canonical_json(result.get("make_move")) == canonical_json(move):
            return result
    raise ValueError(f"Dos did not offer the completed move {move!r}")


def _boggle_match_event(ui, message, frame, word):
    letters = message["view"]["letters"]

    def letter_path(path):
        if len(path) == len(word):
            return path
        for cell, letter in enumerate(letters):
            if letter != word[len(path)] or cell in path:
                continue
            if path:
                row, col = divmod(path[-1], 4)
                next_row, next_col = divmod(cell, 4)
                if abs(row - next_row) > 1 or abs(col - next_col) > 1:
                    continue
            found = letter_path((*path, cell))
            if found:
                return found
        return None

    path = letter_path(())
    if path is None:
        raise ValueError(f"Boggle has no adjacent path for {word!r}")
    ids = [f"pc_{cell}" for cell in path] + ["claim"]
    if (frame.get("local_state") or {}).get("path"):
        ids.insert(0, "clear")
    for ident in ids:
        event = {"type": "tap", "id": ident}
        if event not in offered_events(frame["scene"]):
            raise ValueError(f"Boggle did not offer {ident!r} while spelling {word!r}")
        frame = ui.reduce({"type": "ui_event", "event": event,
                           "state_changed": message}, frame.get("local_state"))
    if frame.get("make_move") != {"word": word}:
        raise ValueError(f"Boggle did not emit the claim for {word!r}")
    return frame


def _board_route_event(ui, message, frame, move):
    """Follow a multi-stage board move, including captures and arrow shots."""
    if not isinstance(move, dict):
        return None
    route = move.get("path") or ([move["rotate"]] if "rotate" in move else [move.get("from"), move.get("to")])
    for followup in ("arrow", "remove"):
        if followup in move:
            route = [*route, move[followup]]
    if not isinstance(route, list) or not route or not all(type(point) is int for point in route):
        return None
    board = move.get("board", 0)
    origin, *destinations = route
    steps = [f"from_{board}_{origin}", *(f"to_{board}_{point}" for point in destinations)]
    current = frame
    for ident in steps:
        tap = {"type": "tap", "id": ident}
        if tap not in offered_events(current["scene"]):
            return None
        current = ui.reduce({"type": "ui_event", "state_changed": message, "event": tap},
                            current.get("local_state"))
    if canonical_json(current.get("make_move")) == canonical_json(move):
        return current
    for tap in offered_events(current["scene"]):
        if tap["id"].startswith("choose_"):
            chosen = ui.reduce({"type": "ui_event", "state_changed": message, "event": tap},
                               current.get("local_state"))
            if canonical_json(chosen.get("make_move")) == canonical_json(move):
                return chosen
    return None


def _peg_code_event(ui, message, frame, move):
    """Build a color code in its displayed order before pressing submit."""
    code = move.get("guess", move.get("secret"))
    if not isinstance(code, list) or not all(type(color) is int for color in code):
        return None
    for ident in [*(f"guess_peg_{color}" for color in code), "guess_submit"]:
        event = {"type": "tap", "id": ident}
        if event not in offered_events(frame["scene"]):
            return None
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    return frame if frame.get("make_move") == move else None


def _rummy_event(ui, message, frame, move):
    """Follow the actual hand pages and select the cards used by this move."""
    cards = move.get("cards", [])
    if "append" in move:
        cards = move["append"][1:2]
    for key in ("close", "discard"):
        if key in move:
            cards = [move[key]]
    hand = message["view"]["hand"]

    def tap(current, ident):
        event = {"type": "tap", "id": ident}
        if event not in offered_events(current["scene"]):
            return None
        return ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                         current.get("local_state"))

    if frame.get("local_state", {}).get("picked"):
        frame = tap(frame, "rummy_reset")
        if frame is None:
            return None
    for card in cards:
        if card not in hand:
            return None
        current_page = frame["local_state"]["page"]
        wanted_page = hand.index(card) // 14
        for _ in range(abs(wanted_page - current_page)):
            frame = tap(frame, "rummy_next" if wanted_page > current_page else "rummy_prev")
            if frame is None:
                return None
        frame = tap(frame, f"rummy_pick_{card}")
        if frame is None:
            return None
    for event in offered_events(frame["scene"]):
        if event["id"].startswith("rummy_action_"):
            chosen = tap(frame, event["id"])
            if chosen.get("make_move") == move:
                return chosen
    return None


def _capture_cards_event(ui, message, frame, move):
    """Select the hand card and table cards shown for the authoritative move."""
    def tap(current, identifier):
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(current["scene"]):
            return None
        return ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                         current.get("local_state"))

    card = move.get("card")
    if not isinstance(card, str):
        return None
    local = frame.get("local_state") or {}
    if local.get("card"):
        frame = tap(frame, "clear_selection")
        if frame is None:
            return None
    frame = tap(frame, "capture_hand_" + card)
    if frame is None:
        return None
    table = message["view"].get("table", message["view"].get("floor", []))
    for target in move.get("take", []):
        if target not in table:
            return None
        current_page = frame["local_state"]["page"]
        target_page = table.index(target) // 14
        for _ in range(abs(target_page - current_page)):
            frame = tap(frame, "table_next" if current_page < target_page else "table_prev")
            if frame is None:
                return None
        frame = tap(frame, "capture_take_" + target)
        if frame is None:
            return None
    frame = tap(frame, "capture_confirm" if move.get("take") else "capture_trail")
    return frame if frame and frame.get("make_move") == move else None


def _segment_event(ui, message, frame, move):
    """Follow the endpoints of the indicated segment."""
    segment = move.get("segment")
    view = ui.presentation_view(message)
    match = next((entry for entry in view.get("legal", []) if entry[0] == segment), None)
    if match is None:
        return None
    _, start, end, _ = match
    steps = [f"segment_from_{start}", f"segment_to_{end}"]
    if (frame.get("local_state") or {}).get("from") is not None:
        steps.insert(0, "clear")
    for identifier in steps:
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(frame["scene"]):
            return None
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    return frame if frame.get("make_move") == move else None


def _bluff_selection_event(ui, message, frame, move):
    """Page through the visible hand and place the approved bluff."""
    view = message["view"]
    if move.get("kind") == "play":
        hand = view["myHand"]
        indices = [hand.index(card) for card in move["cards"]]
        submit = "bluff_play"
    elif isinstance(move.get("play"), dict):
        indices = move["play"]["cards"]
        submit = "bluff_challenge_play" if move.get("challenge") else "bluff_play"
    else:
        return None

    def tap(current, identifier):
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(current["scene"]):
            return None
        return ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                         current.get("local_state"))

    for index in indices:
        current = frame["local_state"]["page"]
        wanted = index // 14
        for _ in range(abs(wanted - current)):
            frame = tap(frame, "bluff_more" if wanted > current else "bluff_back")
            if frame is None:
                return None
        frame = tap(frame, f"bluff_card_{index}")
        if frame is None:
            return None
    result = tap(frame, submit)
    return result if result is not None and result.get("make_move") == move else None


def _trick_selection_event(ui, message, frame, move):
    """Follow the hand pages, including copies of a card in a double deck."""
    selection = message["view"]["selection"]
    key = selection["key"]
    values = move.get("cards" if key in {"bury", "swap"} else key)
    if not isinstance(values, list):
        return None

    def tap(current, identifier):
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(current["scene"]):
            return None
        return ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                         current.get("local_state"))

    view = message["view"]
    hand = view["hand"] if isinstance(view.get("hand"), list) else view["handCards"]
    chosen = set()
    for card in values:
        index = next((i for i, value in enumerate(hand) if value == card and i not in chosen), None)
        if index is None:
            return None
        chosen.add(index)
        current = frame["local_state"]["page"]
        wanted = index // 14
        for _ in range(abs(wanted - current)):
            frame = tap(frame, "later" if wanted > current else "earlier")
            if frame is None:
                return None
        frame = tap(frame, f"play_hand_{index}")
        if frame is None:
            return None
    identifier = f"stage_trump_{move.get('trump')}" if key == "bury" else "stage_submit"
    result = tap(frame, identifier)
    return result if result is not None and result.get("make_move") == move else None


def _shedding_event(ui, message, frame, move):
    """Reach a multi-card selection through the displayed hand pages."""
    hand = message["view"]["hand"]

    def tap(current, identifier):
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(current["scene"]):
            return None
        return ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                         current.get("local_state"))

    if frame["local_state"].get("picked"):
        frame = tap(frame, "shed_reset")
        if frame is None:
            return None
    if "cards" in move:
        if any(card not in hand for card in move["cards"]):
            return None
        indices = [hand.index(card) for card in move["cards"]]
    else:
        indices = move["play"]
    for index in indices:
        current = frame["local_state"]["page"]
        wanted = index // 14
        for _ in range(abs(wanted - current)):
            frame = tap(frame, "shed_next" if wanted > current else "shed_previous")
            if frame is None:
                return None
        frame = tap(frame, f"shed_hand_{index}")
        if frame is None:
            return None
    result = tap(frame, "shed_play")
    return result if result is not None and result.get("make_move") == move else None


def _marked_items_event(ui, message, frame, move):
    """Select the actual board targets in order and press the visible submit button."""
    available = offered_events(frame["scene"])
    if "recall" in move and {"type": "tap", "id": "recall_submit"} in available:
        ids = [*(f"recall_{item}" for item in move["recall"]), "recall_submit"]
    elif (isinstance(move.get("guess"), list)
          and {"type": "tap", "id": "guess_mode"} in available):
        ids = ["guess_mode", *(f"guess_cell_{item}" for item in move["guess"]), "confirm_guess"]
    elif (isinstance(move.get("cards"), list)
          and any(event["id"].startswith("set_card_") for event in available)):
        ids = [*(f"set_card_{item}" for item in move["cards"]), "claim"]
    else:
        return None
    for ident in ids:
        event = {"type": "tap", "id": ident}
        if event not in offered_events(frame["scene"]):
            return None
        frame = ui.reduce({"type": "ui_event", "event": event,
                           "state_changed": message}, frame.get("local_state"))
    return frame if frame.get("make_move") == move else None


def _tactical_cards_event(ui, message, frame, move, available):
    """Tap the physical card copies in order, including those on other pages."""
    view = message["view"]
    action = move.get("action")
    final = "tactical_submit"
    points = []
    if "tile" in move or "exchange" in move:
        hand = view["my_hand"].split(",")
        cards = move.get("exchange", [move.get("card")])
        if "tile" in move:
            final = f"place_{move['tile']}_{move['side']}"
    elif action in {"secret", "tradeoff", "gift", "competition"} and f"tactical_mode_{action}" in available:
        hand = view["my_hand"]
        points = [f"tactical_mode_{action}"]
        cards = (sum(move["pairs"], []) if action == "competition" else
                 move["cards"] if "cards" in move else [move["card"]])
    elif action == "pair" and "hand" in view:
        hand, cards = view["hand"], move["cards"]
    elif action == "keep" and "drawn" in view:
        hand, cards = view["drawn"], [view["drawn"][move["index"]]]
        final = f"take_{move['pile']}"
    else:
        return None

    indices = []
    current_page = frame["local_state"]["page"]
    for card in cards:
        index = next((i for i, held in enumerate(hand) if held == card and i not in indices), None)
        if index is None:
            return None
        indices.append(index)
        page = index // 16
        direction = "tactical_next" if page > current_page else "tactical_previous"
        points.extend([direction] * abs(page - current_page))
        points.append(f"tactical_hand_{index}")
        current_page = page
    points.append(final)
    for identifier in points:
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(frame["scene"]):
            return None
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    return frame if frame.get("make_move") == move else None


def _blokus_event(ui, message, frame, move):
    """Reach a Blokus placement through the offered color, shape, and transforms."""
    def tap(current, identifier):
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(current["scene"]):
            return None
        return ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                         current.get("local_state"))

    selected = tap(frame, f"pick_{move['color']}_{move['piece']}")
    if selected is None:
        return None
    width = len(message["view"]["board"][0])
    destination = f"to_{move['row'] * width + move['col']}"
    pending = [selected]
    seen = set()
    while pending:
        current = pending.pop(0)
        orientation = current["local_state"].get("ori")
        if orientation in seen:
            continue
        seen.add(orientation)
        if orientation == move["ori"]:
            answer = tap(current, destination)
            return answer if answer and answer.get("make_move") == move else None
        for transform in ("rotate", "flip"):
            candidate = tap(current, transform)
            if candidate is not None:
                pending.append(candidate)
    return None


def _punct_event(ui, message, frame, move):
    """Select the piece, try each displayed orientation, and tap the marked dot's destination."""
    kind = "p" if "place" in move else "m"
    identifier = f"pick_{kind}_{move['place' if kind == 'p' else 'move']}"
    entry = {"type": "tap", "id": identifier}
    if entry not in offered_events(frame["scene"]):
        return None

    def tap(current, event):
        return ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                         current.get("local_state"))

    frame = tap(frame, entry)
    destination = {"type": "tap", "id": f"punct_to_{move['punct']}"}
    rotation = {"type": "tap", "id": "rotate"}
    for _ in range(6):
        events = offered_events(frame["scene"])
        if destination in events:
            result = tap(frame, destination)
            if result.get("make_move") == move:
                return result
        if rotation not in events:
            return None
        frame = tap(frame, rotation)
        if frame["local_state"]["orientation"] == 0:
            break
    return None


def _optics_event(ui, message, frame, move):
    """Configure the physical board through the displayed palette and vertices."""
    def tap(current, identifier):
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(current["scene"]):
            return None
        return ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                         current.get("local_state"))

    action = move.get("action")
    if action in {"place", "rotate", "remove", "move"} and "hypothesis" in message["view"]:
        if action == "place":
            points = [f"laser_type_{move['type']}"]
            if move["rot"]:
                points.append("laser_toggle")
        else:
            points = [f"laser_piece_{move.get('from_cell', move['cell'])}"]
        points.append(action if action in {"rotate", "remove"} else f"laser_to_{move['cell']}")
    elif "my_asks" in message["view"]:
        kind = move.get("type")
        if kind in {"place", "guess"}:
            if kind == "guess" and message["view"]["phase"] != "final":
                frame = tap(frame, "edit_guess")
                if frame is None:
                    return None
            if frame["local_state"].get("draft"):
                frame = tap(frame, "clear_draft")
                if frame is None:
                    return None
            points = []
            for item in move["pieces"]:
                points += [f"gem_{item['piece']}", *(["rotation"] * item["o"]), f"vertex_{item['x']}_{item['y']}"]
            points.append("lock_layout")
        elif kind == "ask":
            points = ["ask_mode", f"ask_{move['col']}_{move['row']}"]
        elif kind == "wave":
            points = ["wave_mode", f"wave_{move['entry']}"]
        else:
            return None
    else:
        return None
    for identifier in points:
        frame = tap(frame, identifier)
        if frame is None:
            return None
    return frame if frame.get("make_move") == move else None


def _expedition_event(ui, message, frame, move):
    """Follow the displayed expedition, dealer-fill, or burial selections."""
    view = message["view"]
    kind = move.get("type")
    if kind == "turn" and "routeScores" in view:
        index = view["hand"].index(move["card"])
        pile = move["pile"]
        points = [f"exp_hand_{index}", f"exp_{move['operation']}",
                  "exp_draw_deck" if pile == -1 else f"exp_draw_{pile}"]
    elif move.get("kind") == "play" and "exps" in view:
        points = [f"exp_hand_{move['handIndex']}", "exp_play" if move["dest"] == "exp" else "exp_discard"]
    elif "legalTops" in view and kind == "play":
        points = [f"cinch_top_{move['top']}"]
        if move["buried"]:
            points.extend(f"cinch_bury_{card}" for card in move["buried"])
            points.append("cinch_confirm")
    elif "dealerPool" in view and kind == "take":
        points = [*(f"cinch_pick_{card}" for card in move["cards"]), "cinch_confirm"]
    else:
        return None
    for identifier in points:
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(frame["scene"]):
            return None
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    return frame if frame.get("make_move") == move else None


def _capture_table_event(ui, message, frame, move):
    """Select actual fishing cards and builds, or resolve a flower-card pairing."""
    view = message["view"]
    action = move.get("action")
    if "sweeps" in view and action in {"capture", "build", "trail"}:
        points = [f"fish_hand_{move['card']}"]
        selected = [(f"fish_loose_{card}", "card", card) for card in move.get("cards", ())]
        builds = move.get("builds", [move["build"]] if "build" in move else [])
        selected.extend((f"fish_build_{key}", "build", key) for key in builds)
        page = 0
        for identifier, field, value in selected:
            index = next(i for i, item in enumerate(view["table"]) if item.get(field) == value)
            next_page = index // 14
            direction = "fish_next" if next_page > page else "fish_previous"
            points.extend([direction] * abs(next_page - page))
            points.append(identifier)
            page = next_page
        points.append(f"fish_make_{move['value']}" if action == "build" else f"fish_{action}")
    elif "board_choices" in view and "floor" in view and move.get("take"):
        index = view["floor"].index(move["take"])
        points = [f"flower_hand_{move['card']}"] if action == "play" else []
        points.extend(["flower_next"] * (index // 24))
        points.append(f"flower_take_{move['take']}")
    else:
        return None
    for identifier in points:
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(frame["scene"]):
            return None
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    return frame if frame.get("make_move") == move else None


def _adventure_event(ui, message, frame, move):
    """Follow the displayed route, vehicle, and cargo choices."""
    view = message["view"]
    if "options" in view and "boats" in view and "action" in move:
        action = move["action"]
        plan = json.loads(view["options"][action])
        plan = plan["play"] if plan["type"] == "start" else plan
        points = []
        if plan["type"] == "canoe":
            matching = []
            for i, value in enumerate(view["options"]):
                other = json.loads(value)
                other = other["play"] if other["type"] == "start" else other
                if other["type"] == "canoe" and other["boat"] == plan["boat"] and other["to"] == plan["to"]:
                    matching.append(i)
            points = [f"niagara_boat_{plan['boat']}", f"niagara_to_{plan['to']}",
                      *(["niagara_next"] * (matching.index(action) // 11))]
        points.append(f"niagara_action_{action}")
    elif "cars" in view and "lane" in move:
        points = [f"race_card_{move['card']}", f"race_lane_{move['lane']}"]
    elif "deck_count" in view and "track" in view and "from" in move:
        points = [f"smuggle_from_{move['from']}",
                  "smuggle_back" if move["kind"] == "back" else f"smuggle_play_{move['card']}"]
    else:
        return None
    for identifier in points:
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(frame["scene"]):
            return None
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    return frame if frame.get("make_move") == move else None


def _meld_project_event(ui, message, frame, move):
    """Lay out exact physical card copies and staged meld groups through the table."""
    view = message["view"]
    action = move.get("type")
    hand = view["hand"]
    if isinstance(hand, str):
        hand = [hand[i:i + 2] for i in range(0, len(hand), 2)]
    points = []
    if action in {"declare", "declare_hand"}:
        points.append("arrange_hand")
        groups = [(cards, "project_group") for cards in move["groups"]]
        if "finish" in move:
            groups = [([move["finish"]], "project_finish"), *groups]
        finish = "project_submit"
    elif "lay" in move:
        groups = [(cards, "project_group") for cards in move["lay"].get("new", ())]
        groups += [(cards, f"project_add_{index}") for index, cards in move["lay"].get("add", ())]
        finish = "project_submit"
    elif action in {"expose", "expose_secret", "sapaw"}:
        finish = {"expose": "project_expose", "expose_secret": "project_secret",
                  "sapaw": f"project_add_{move.get('meld')}"}[action]
        groups = [(move["cards"], finish)]
        finish = None
    elif action == "discard" or "discard" in move:
        groups = [([move.get("card", move.get("discard"))], "project_discard")]
        finish = None
    else:
        return None
    indices = set()
    page = 0
    for cards, commit in groups:
        for card in cards:
            index = next((i for i, held in enumerate(hand) if held == card and i not in indices), None)
            if index is None:
                return None
            indices.add(index)
            target_page = index // 16
            direction = "project_next" if target_page > page else "project_previous"
            points.extend([direction] * abs(target_page - page))
            points.append(f"meld_project_card_{index}")
            page = target_page
        points.append(commit)
    if finish:
        points.append(finish)
    for identifier in points:
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(frame["scene"]):
            return None
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    return frame if frame.get("make_move") == move else None


def _campaign_event(ui, message, frame, move):
    """Reach the exact command in the relevant group on the campaign board."""
    view = message["view"]
    if isinstance(view.get("choices"), str) and "choice" in move:
        entries = view["choices"].split("|")
        index = move["choice"]
        groups = [text.split(":", 1)[0] for text in entries]
    elif isinstance(view.get("choices"), list) and "action" in move:
        entries = view["choices"]
        index = move["action"]
        groups = [text.split("|", 1)[0] for text in entries]
    elif "rooms" in view and move in view.get("moves", ()):
        entries = view["moves"]
        index = entries.index(move)
        groups = [entry["kind"] for entry in entries]
    elif "positions" in view and move in view.get("options", ()):
        entries = view["options"]
        index = entries.index(move)
        groups = [str(entry["code"]) for entry in entries]
    else:
        return None
    chosen = f"campaign_pick_{index}"
    paths = []
    if len(entries) > 18:
        group = groups[index]
        offset = groups[:index].count(group)
        paths.extend([f"campaign_group_{group}", *(["campaign_next"] * (offset // 18))])
    paths.append(chosen)
    for identifier in paths:
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(frame["scene"]):
            return None
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    return frame if frame.get("make_move") == move else None


def _planner_event(ui, message, frame, move):
    """Follow a planner's recommendation, or open its displayed action page."""
    view = message["view"]
    controls = {item["id"] for item in frame["scene"].get("controls", ())}
    points = []
    if "campaign_recommend" in controls:
        points = ["campaign_recommend"]
    elif "suggestedPlan" in view and "action" in move:
        index = move["action"]
        points = ["campaign_next"] * (index // 16) + [f"campaign_pick_{index}"]
    elif "powwow" in view and "code" in move:
        options = [entry.split("|") for entry in view["options"]]
        group = str(move["code"])
        args = ",".join(str(arg) for arg in move["args"])
        index = next((i for i, option in enumerate(options) if option[:2] == [group, args]), None)
        if index is None:
            return None
        offset = index
        if len(options) > 16:
            points.append(f"campaign_group_{group}")
            offset = sum(part[0] == group for part in options[:index])
        points.extend(["campaign_next"] * (offset // 16) + [f"campaign_pick_{index}"])
    else:
        return None
    for identifier in points:
        event = {"type": "tap", "id": identifier}
        if event not in offered_events(frame["scene"]):
            return None
        frame = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                          frame.get("local_state"))
    return frame if frame.get("make_move") == move else None


def scene_event(ui, message, frame, move, *, budget=4000, depth=8):
    """Find real offered UI actions producing the chosen authoritative move.

    Single taps/drops are tried first. Multi-step moves (select, rotate, flip,
    then place; or place, then choose a follow-up) are found by a bounded
    best-first search over distinct local states. Events whose IDs mention the
    move's values are tried first; the reducer must still emit the exact move.
    """
    if isinstance(move, dict) and move.get("type") == "answer" and isinstance(move.get("answers"), list):
        # Scattergories submits the complete sheet after editing the individual text fields.
        fields = {control["id"] for control in frame["scene"].get("controls", ())
                  if control.get("kind") == "text" and not control.get("disabled")}
        answers = move["answers"]
        if fields == {f"ans{index}" for index in range(len(answers))}:
            staged = frame
            for index, value in enumerate(answers):
                staged = ui.reduce({"type": "ui_event", "state_changed": message,
                                    "event": {"type": "change", "id": f"ans{index}", "value": value}},
                                   staged.get("local_state"))
            submit = {"type": "tap", "id": "submit"}
            if submit in offered_events(staged["scene"]):
                result = ui.reduce({"type": "ui_event", "state_changed": message, "event": submit},
                                   staged.get("local_state"))
                if result.get("make_move") == move:
                    return result
    recommendation = {"type": "tap", "id": "table_recommend"}
    if recommendation in offered_events(frame["scene"]):
        answer = ui.reduce({"type": "ui_event", "event": recommendation, "state_changed": message},
                           frame.get("local_state"))
        if answer.get("make_move") == move:
            return answer
    if isinstance(move, dict) and {"color", "piece", "ori", "row", "col"} <= move.keys():
        if "colorOwners" in message["view"]:
            return _blokus_event(ui, message, frame, move)
    if isinstance(move, dict):
        view = message["view"]
        if any(key in view for key in ("suggestedPlan", "powwow", "leoPos")):
            result = _planner_event(ui, message, frame, move)
            if result is not None:
                return result
        if any(item["id"].startswith(("campaign_pick_", "campaign_group_"))
               for item in frame["scene"].get("controls", ())):
            result = _campaign_event(ui, message, frame, move)
            if result is not None:
                return result
        atlas = (
            (str(move["good"]), f"ship_{move['link']}") if move.get("action") == "deliver" and "goodCity" in view
            else (str(move["town"]), f"build_{move['town']}_{move['slot']}_{move['industry']}")
            if "slotOwner" in view and move.get("action") == "build"
            else (str(move["from"]), f"to_{move['to']}") if "controllers" in view and move.get("action") == "move"
            else None
        )
        if atlas:
            staged = frame
            for ident in (f"market_select_{atlas[0]}", atlas[1]):
                event = {"type": "tap", "id": ident}
                if event not in offered_events(staged["scene"]):
                    break
                staged = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                                   staged.get("local_state"))
            if staged.get("make_move") == move:
                return staged
        if "arrange_hand" in {item["id"] for item in frame["scene"].get("controls", ())} or any(
                item["id"].startswith("meld_project_card_") for item in frame["scene"].get("targets", ())):
            result = _meld_project_event(ui, message, frame, move)
            if result is not None:
                return result
        if any(key in view for key in ("boats", "cars", "track")):
            result = _adventure_event(ui, message, frame, move)
            if result is not None:
                return result
        if "foundClues" in view and move.get("action") == "accuse":
            staged = frame
            points = ["deduce_start", *(f"deduce_pick_{move[key]}" for key in ("culprit", "weapon", "motive")),
                      "deduce_submit"]
            for ident in points:
                event = {"type": "tap", "id": ident}
                if event not in offered_events(staged["scene"]):
                    break
                staged = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                                   staged.get("local_state"))
            if staged.get("make_move") == move:
                return staged
        if any(item["id"].startswith(("fish_hand_", "flower_take_", "flower_hand_"))
               for item in frame["scene"].get("targets", ())):
            result = _capture_table_event(ui, message, frame, move)
            if result is not None:
                return result
        if any(key in view for key in ("routeScores", "exps", "dealerPool")):
            result = _expedition_event(ui, message, frame, move)
            if result is not None:
                return result
        if "hypothesis" in view or "my_asks" in view:
            result = _optics_event(ui, message, frame, move)
            if result is not None:
                return result
        if "punct" in move and ("place" in move or "move" in move):
            result = _punct_event(ui, message, frame, move)
            if result is not None:
                return result
        action = move.get("action")
        if (isinstance(action, str) and action.startswith("discard:") and
                any(item["id"].startswith("contract_hand_") for item in frame["scene"].get("targets", ()))):
            trial = frame
            for ident in [*(f"contract_hand_{ch}" for ch in action.split(":", 1)[1]), "contract_discard"]:
                event = {"type": "tap", "id": ident}
                if event not in offered_events(trial["scene"]):
                    break
                trial = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                                  trial.get("local_state"))
            if trial.get("make_move") == move:
                return trial
        tactical = {item["id"] for group in ("targets", "controls") for item in frame["scene"].get(group, ())
                    if item["id"].startswith(("tactical_hand_", "tactical_mode_"))}
        if tactical:
            result = _tactical_cards_event(ui, message, frame, move, tactical)
            if result is not None:
                return result
    if isinstance(move, dict) and any(target["id"].startswith("bluff_card_")
                                     for target in frame["scene"].get("targets", ())):
        result = _bluff_selection_event(ui, message, frame, move)
        if result is not None:
            return result
    if isinstance(move, dict) and (message.get("view") or {}).get("selection"):
        result = _trick_selection_event(ui, message, frame, move)
        if result is not None:
            return result
    if (isinstance(move, dict) and (isinstance(move.get("cards"), list) or isinstance(move.get("play"), list))
            and any(target["id"].startswith("shed_hand_") for target in frame["scene"].get("targets", ()))):
        result = _shedding_event(ui, message, frame, move)
        if result is not None:
            return result
    if isinstance(move, dict) and any(isinstance(move.get(key), list) for key in ("recall", "guess", "cards")):
        result = _marked_items_event(ui, message, frame, move)
        if result is not None:
            return result
    if (isinstance(move, dict) and isinstance(move.get("word"), str)
            and (ui.presentation_view(message) or {}).get("mode") == "boggle"):
        return _boggle_match_event(ui, message, frame, move["word"])
    if isinstance(move, dict) and any(target["id"].startswith("guess_peg_")
                                     for target in frame["scene"].get("targets", ())):
        result = _peg_code_event(ui, message, frame, move)
        if result is not None:
            return result
    if isinstance(move, dict) and any(target["id"].startswith("rummy_pick_")
                                     for target in frame["scene"].get("targets", ())):
        result = _rummy_event(ui, message, frame, move)
        if result is not None:
            return result
    if (isinstance(move, dict) and move.get("type") == "match" and
            any(event["id"].startswith("dos_hand_") for event in offered_events(frame["scene"]))):
        return _dos_match_event(ui, message, frame, move)
    if any(target["id"].startswith("from_0_") or target["id"].startswith("from_1_")
           for target in frame["scene"].get("targets", ())):
        match = _board_route_event(ui, message, frame, move)
        if match is not None:
            return match
    if isinstance(move, dict) and any(target["id"].startswith("capture_hand_")
                                     for target in frame["scene"].get("targets", ())):
        match = _capture_cards_event(ui, message, frame, move)
        if match is not None:
            return match
    if isinstance(move, dict) and "segment" in move and any(
            target["id"].startswith(("segment_from_", "segment_to_")) for target in frame["scene"].get("targets", ())):
        match = _segment_event(ui, message, frame, move)
        if match is not None:
            return match
    if isinstance(move, dict) and "jump" in move and {"type": "tap", "id": "football"} in offered_events(frame["scene"]):
        aiming = ui.reduce({"type": "ui_event", "state_changed": message, "event": {"type": "tap", "id": "football"}},
                           frame.get("local_state"))
        jump = {"type": "tap", "id": f"jump_{move['jump']}"}
        if jump in offered_events(aiming["scene"]):
            match = ui.reduce({"type": "ui_event", "state_changed": message, "event": jump},
                              aiming.get("local_state"))
            if match.get("make_move") == move:
                return match
    likely_ids = set()
    if isinstance(move, dict):
        likely_ids.add("_".join(f"{key}_{value}" for key, value in move.items()))
    elif isinstance(move, str):
        likely_ids.add(move)
    if isinstance(move, dict) and isinstance(move.get("action"), str):
        likely_ids.add(move["action"])
    if isinstance(move, dict) and "to" in move:
        likely_ids.add(f"to_{move['to']}")
    tokens = _move_tokens(move)

    def relevance(event):
        ident = event.get("target_id", event["id"])
        parts = set(ident.lower().replace("-", "_").replace(":", "_").replace(".", "_").split("_"))
        return (ident not in likely_ids, -len(parts & tokens), event["type"] in ("rotate", "flip"))

    target = canonical_json(move)
    seen = {canonical_json(frame.get("local_state"))}
    frontier = [(0, (), frame)]
    calls = 0
    while frontier:
        frontier.sort(key=lambda item: item[0])
        _, path, current = frontier.pop(0)
        events = sorted(offered_events(current["scene"], move), key=relevance)
        for event in events:
            if calls >= budget:
                break
            calls += 1
            answer = ui.reduce({"type": "ui_event", "event": event,
                                "state_changed": message}, current.get("local_state"))
            emitted = answer.get("make_move")
            if canonical_json(emitted) == target:
                return answer
            key = canonical_json(answer.get("local_state"))
            if emitted is None and len(path) + 1 < depth and key not in seen:
                seen.add(key)
                # Shallow paths and events naming more of the move's values first.
                not_likely, minus_matches, _ = relevance(event)
                priority = (len(path) + 1) * 0.5 + not_likely + minus_matches
                frontier.append((priority, path + (event,), answer))
    raise ValueError(f"no offered UI action emits {move!r}")


def _direct_ui_move(ui, message, frame, *, end_turn_only=False):
    """Try a direct choice shown by the renderer when exploring another playthrough."""
    for event in offered_events(frame["scene"]):
        if end_turn_only and not event["id"].startswith(("end", "pass")):
            continue
        response = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                             frame.get("local_state"))
        move = response.get("make_move")
        if move is not None and (not end_turn_only or isinstance(move, dict) and move.get("type") == "end"):
            return response
    return None


def play_trace(body, *, seed, mode, human_seat=None, num_players=None, find_event=scene_event,
               stop_after_human_move=False, move_function="computerMove", alternate_ui_moves=False):
    """Record a game through offered UI events and authoritative rules.

    A computer-play seat check can stop as soon as that seat makes a move.
    Pass-and-play and multiplayer evidence always plays to completion.
    """
    count = num_players if num_players is not None else min(body.allowed_player_counts)
    players = [{"id": f"authoring-seat-{i}", "kind": "human" if mode != "against_computers" or i == human_seat else "computer",
                "display_name": f"Seat {i + 1}", "picture_url": "", "max_loss": 0}
               for i in range(count)]
    ctx = {"players": players, "pot": 0, "move_count": 0}
    logic = ContractLogic(body.server_code, body.unit_tests, game_schemas=body.game_schemas())
    ui = DeclarativeLogic(body.declarative_ui)
    result = logic.call("newMatch", ctx=ctx, seed=seed)
    states, moves, observations = [result["state"]], [], []
    public_rules_state = body.all_state_public
    if public_rules_state:
        verify_public_view(body.server_code)
    local = [None] * count
    for index in range(1000):
        if result["turn"] is None or (
                stop_after_human_move and human_seat is not None and moves
                and moves[-1]["player_index"] == human_seat):
            return {"players": players, "pot": 0, "match_seed": seed,
                    "states": states, "moves": moves}, observations
        ctx["move_count"] = index
        seat = next(i for i, p in enumerate(players) if p["id"] == result["turn"][0])
        message = ui_message(logic, result, ctx, seat, seed + index, body.declarative_ui["strings"],
                             public_rules_state=public_rules_state)
        frame = ui.reduce(message, local[seat])
        move = logic.call(move_function, result["state"], players[seat]["id"], ctx=ctx, seed=seed + index)
        emitted = None
        if alternate_ui_moves and human_seat is not None and seat != human_seat:
            emitted = _direct_ui_move(ui, message, frame, end_turn_only=True)
        if emitted is None:
            try:
                emitted = find_event(ui, message, frame, move)
            except ValueError:
                if alternate_ui_moves:
                    emitted = _direct_ui_move(ui, message, frame)
                if emitted is None:
                    raise
        move = emitted["make_move"]
        local[seat] = emitted.get("local_state")
        observations.append({"state": result["state"], "view": message["view"], "move": move,
                             "move_number": index, "player_index": seat})
        result = logic.call("applyMove", result["state"], players[seat]["id"], emitted["make_move"], ctx=ctx, seed=(seed + index) % 2**32)
        moves.append({"player_index": seat, "move": move})
        states.append(result["state"])
    raise ValueError("match did not end within 1000 moves")


def publication_configurations(body):
    """Cover each declared roster and every human seat required for computer play."""
    counts = sorted(body.allowed_player_counts)
    configurations = (
        [("pass_and_play", count, None) for count in counts]
        + [("against_computers", count, seat)
           for count, seat in step4_required_pairs(body)]
        + [("multiplayer", count, None) for count in counts]
    )
    while len(configurations) < len(RESOLUTIONS):
        configurations.append(("multiplayer", counts[0], None))
    return configurations


def save_private(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class ExistingPublication(RuntimeError):
    def __init__(self, game_id):
        self.existing_game_id = game_id
        super().__init__("The submission secret already identifies a published game")


def request(base, path, data=None, *, method=None):
    raw = None if data is None else json.dumps(data, ensure_ascii=False).encode()
    for attempt in range(5):
        req = urllib.request.Request(base + path, data=raw, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=210) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            if exc.code == 409 and path == "/games/declarative":
                try:
                    response = json.loads(detail)
                    message = response.get("detail") if isinstance(response, dict) else None
                except ValueError:
                    message = None
                existing = re.fullmatch(
                    r"(?:This secret already belongs to a game|game already exists); "
                    r"use PATCH /games/([A-Za-z0-9_-]{1,100})", message,
                ) if isinstance(message, str) else None
                if existing:
                    raise ExistingPublication(existing.group(1)) from None
            # A concurrent catalog/translation write may reject the transaction
            # before commit. PATCH retries retain the same target and payload;
            # creation retries retain the same unique submission secret.
            publication = path == "/games/declarative" or method == "PATCH"
            read_only = (method or ("POST" if data is not None else "GET")) == "GET"
            retryable = (exc.code == 429 or (exc.code == 409 and publication)
                         or (read_only and exc.code in (502, 503, 504)))
            if retryable and attempt < 4:
                retry_after = exc.headers.get("Retry-After", "")
                wait = int(retry_after) if retry_after.isdigit() else 5
                time.sleep(min(60, max(wait, 5 * 2**attempt)))
                continue
            private_keys = {"secret", "game_addition_request_id_and_secret"}
            parts = urllib.parse.urlsplit(path)
            query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
            private_values = [value for key, value in query if key in private_keys]
            private_values += [data[key] for key in private_keys if data and data.get(key)]
            safe_path = urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode([
                (key, "[private secret]" if key in private_keys else value) for key, value in query
            ])))
            for value in private_values:
                detail = detail.replace(value, "[private secret]")
            raise RuntimeError(f"{safe_path}: HTTP {exc.code}: {detail[:5000]}") from None


def publication_evidence(kind, body, entry, game):
    return {"kind": kind, "id": game["id"], "name": game["name"], "version": game["version"],
            "renderer_type": game["renderer_type"], "authoring_complete": True,
            "server_code_sha256": hashlib.sha256(body.server_code.encode()).hexdigest(),
            "verified_sessions": entry["sessions"]}


def publish(base, state_path, kinds, *, package_directory=None):
    state = json.loads(state_path.read_text()) if state_path.exists() else {"base_url": base, "games": {}}
    if state["base_url"] != base:
        raise ValueError("use a different private state file for each target server")
    evidence = []
    package_directory = PACKAGES if package_directory is None else package_directory
    for kind in kinds:
        entry = state["games"].setdefault(kind, {"secret": secrets.token_urlsafe(32)})
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", kind):
            raise ValueError("Package names must contain only letters, numbers, hyphens or underscores")
        package = json.loads((package_directory / f"{kind}.json").read_text())
        package["game_addition_request_id_and_secret"] = entry["secret"]
        if entry.get("id"):
            package["game_id"] = entry["id"]
        model = GameImport if entry.get("id") else GameSubmission
        body = model.model_validate(package)
        source_hash = hashlib.sha256(canonical_json(body.model_dump(exclude={"game_id"})).encode()).hexdigest()
        if entry.get("source_hash") != source_hash:
            entry.update(source_hash=source_hash, steps={}, sessions=[])
        save_private(state_path, state)
        if entry.get("id") and entry.get("published_source_hash") == source_hash:
            current = request(base, f"/games/{urllib.parse.quote(entry['id'], safe='')}")
            actual_hash = hashlib.sha256(canonical_json(current).encode()).hexdigest()
            if actual_hash == entry.get("published_game_hash"):
                evidence.append(publication_evidence(kind, body, entry, current))
                print(f"Already current {kind}: {current['id']} v{current['version']}", flush=True)
                continue
        common = {"secret": entry["secret"]}
        if entry.get("submission_game_id") != body.game_id:
            entry.update(steps={}, sessions=[])
        if not entry.get("submission_id") or not entry["steps"].get("submitted"):
            submitted = request(base, "/game-test/submissions", {**common, "game_name": body.name, "body": package})
            entry["submission_id"] = submitted["submission_id"]
            entry["submission_game_id"] = body.game_id
            entry["steps"]["submitted"] = True
            save_private(state_path, state)
        common["submission_id"] = entry["submission_id"]
        if not entry["steps"].get("server_check"):
            checked = request(base, "/game-test/server-check", common)
            if not checked.get("passed"):
                raise RuntimeError(f"{kind}: server checks failed: {checked}")
            entry["steps"]["server_check"] = True
            save_private(state_path, state)
        for i, (mode, count, seat) in enumerate(publication_configurations(body)):
            step_key = f"{i}:{mode}:{count}:{seat if seat is not None else 'all'}"
            if step_key in entry["steps"]:
                continue
            observation = None
            for attempt in range(6):
                trace, observations = play_trace(body, seed=903 + i + 1009 * attempt, mode=mode,
                                                 human_seat=seat, num_players=count)
                if mode != "against_computers":
                    break
                observation = next((row for row in observations if row["player_index"] == seat), None)
                if observation is not None:
                    break
            else:
                raise ValueError(f"{kind}: no trace gave human seat {seat + 1} a turn with {count} players")
            config = {"num_players": len(trace["players"]), "resolution": RESOLUTIONS[i % len(RESOLUTIONS)]["label"],
                      "orientation": "vertical" if i % 2 == 0 else "horizontal",
                      "human_player_index": seat}
            session = f"release-{kind}-{secrets.token_hex(8)}"
            record = {**common, "mode": mode, "config": config, "session_id": session}
            verified = request(base, "/game-test/verify-match", {**record, **trace})
            if not verified.get("verified"):
                raise RuntimeError(f"{kind}: trace replay failed")
            if observation is not None:
                request(base, "/game-test/moves", {**record, **observation})
            entry["steps"][step_key] = True
            entry["sessions"].append({"mode": mode, "config": config, "moves_verified": len(trace["moves"])})
            save_private(state_path, state)
        tested_query = urllib.parse.urlencode(common)
        status_path = "/game-test/status?" + tested_query
        status = request(base, status_path)
        if not status.get("steps", {}).get("complete"):
            raise RuntimeError(f"{kind}: authoring gate incomplete: {status.get('gaps')}")
        # Freeze the exact tested host, even if a deployment changed the default
        # renderer asset version between step 1 and this final import. Known old
        # platform hosts remain valid; regenerating one would change the hash.
        tested = request(base, "/game-test/submission?" + tested_query)
        recorded = GameImport.model_validate(tested["body"])
        if tested["submission_id"] != entry["submission_id"] or (
            recorded.model_dump(exclude={"client_code"}) != body.model_dump(exclude={"client_code"})
        ):
            raise RuntimeError(f"{kind}: the selected tested package changed; restart its authoring flow")
        # Creation and updates share the tested payload, but updates always
        # name the saved game explicitly and use the single PATCH endpoint.
        if entry.get("id"):
            game = request(base, f"/games/{urllib.parse.quote(entry['id'], safe='')}",
                           recorded.model_dump(exclude_none=True), method="PATCH")
        else:
            try:
                game = request(base, "/games/declarative", recorded.model_dump(exclude_none=True))
            except ExistingPublication as existing:
                # Creation may have committed before its response or local ID
                # was saved. Recover the secret-bound ID, then use PATCH.
                entry["id"] = existing.existing_game_id
                save_private(state_path, state)
                game = request(base, f"/games/{urllib.parse.quote(entry['id'], safe='')}",
                               recorded.model_dump(exclude_none=True), method="PATCH")
        entry["id"] = game["id"]
        entry["version"] = game["version"]
        entry["published_source_hash"] = source_hash
        entry["published_game_hash"] = hashlib.sha256(canonical_json(game).encode()).hexdigest()
        save_private(state_path, state)
        evidence.append(publication_evidence(kind, body, entry, game))
        print(f"Published {kind}: {game['id']} v{game['version']}", flush=True)
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--state-file", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--packages", type=Path, default=PACKAGES)
    parser.add_argument("--kinds", nargs="+", default=list(DEMO_KINDS))
    args = parser.parse_args()
    checkout = PACKAGES.parents[1]
    if args.state_file.resolve().is_relative_to(checkout):
        parser.error("private state file must be outside the checkout")
    if args.report.resolve() == args.state_file.resolve():
        parser.error("report and private state must use different files")
    evidence = publish(args.base_url.rstrip("/"), args.state_file, args.kinds, package_directory=args.packages)
    args.report.write_text(json.dumps({"base_url": args.base_url, "games": evidence}, indent=2) + "\n")


if __name__ == "__main__":
    main()
