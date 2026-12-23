"""Build and exercise offered actions from any declarative game scene."""

import math
import re
from heapq import heappop, heappush
from itertools import count
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from game_platform.game_traces import canonical_json


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: str = Field(max_length=12)
    id: str = Field(max_length=80)
    piece_id: str | None = Field(default=None, max_length=80)
    target_id: str | None = Field(default=None, max_length=80)
    delta: float | None = None
    factor: float | None = None
    value: Annotated[str, Field(max_length=4000)] | int | float | bool | None = None


def exercise_opening_bid(move, offered):
    """Exercise play beyond an auction even when every bot would pass."""
    def action(choice):
        if isinstance(choice, dict):
            return choice.get("type") or choice.get("kind") or choice.get("action")
        return choice

    if action(move) == "pass" and isinstance(offered, list):
        return next((choice for choice in offered if action(choice) == "bid"), move)
    return move


def ui_message(logic, result, ctx, seat, seed, strings=None, *, public_rules_state=False):
    player_id = None if seat is None else ctx["players"][seat]["id"]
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
                event = {"type": "change", "id": identifier, "value": value}
                try:
                    check_event(scene, event)
                except ValueError:
                    continue
                events.append(event)
            if control.get("kind") == "choice":
                events.extend({"type": "change", "id": identifier, "value": option["value"]}
                              for option in control.get("options", ()))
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
        if value and all(type(item) is bool for item in value):
            # An ordered selection mask names objects by index.
            return {str(index) for index, selected in enumerate(value) if selected}
        return {token for item in value for token in _move_tokens(item)}
    return {str(value).lower()}


def ambiguous_destinations(scene):
    """Coincident destinations require a source-specific drop or a changed scene."""
    groups = {}
    for target in scene.get("targets", []):
        if target.get("disabled") or "position" not in target:
            continue
        key = (target.get("board"), canonical_json(target["position"]))
        groups.setdefault(key, []).append(target["id"])
    overlap = {item: ids for ids in groups.values() if len(ids) > 1 for item in ids}
    blocked = {(None, item) for item in overlap}
    if overlap:
        for piece in scene.get("pieces", []):
            destinations = set(piece.get("move_targets", []))
            for item in destinations & overlap.keys():
                if len(destinations.intersection(overlap[item])) > 1:
                    blocked.add((piece["id"], item))
    return blocked


def ambiguous_event(event, blocked):
    if event["type"] == "drop":
        return (event["piece_id"], event["target_id"]) in blocked
    return event["type"] == "tap" and (None, event["id"]) in blocked


def _bitmask(key, value):
    return (isinstance(key, str) and key.lower().endswith("mask")
            and type(value) is int and 0 <= value < 1 << 64)


def selection_difference(requested, emitted):
    """Identify objects to toggle when the action differs only by one selection."""
    if not isinstance(requested, dict) or not isinstance(emitted, dict) or requested.keys() != emitted.keys():
        return set()
    changed = [key for key in requested if requested[key] != emitted[key]]
    if len(changed) != 1:
        return set()
    before, after = emitted[changed[0]], requested[changed[0]]
    if _bitmask(changed[0], before) and _bitmask(changed[0], after):
        # Use differing bits solely to rank the next visible selection. A
        # path succeeds only if the reducer emits the exact requested move.
        delta = before ^ after
        return {str(i) for i in range(delta.bit_length()) if delta & (1 << i)}
    if not all(isinstance(group, list) and all(type(item) in (str, int, bool) for item in group)
               for group in (before, after)):
        return set()
    return _move_tokens(before) ^ _move_tokens(after)


def _play_event(ui, message, frame, event):
    """The renderer rejects local-only submissions even on the actor's turn."""
    result = ui.reduce({"type": "ui_event", "event": event, "state_changed": message},
                       frame.get("local_state"))
    if "make_move" in result and any(c["id"] == event["id"] and c.get("local_only")
                                     for c in frame["scene"].get("controls", [])):
        raise ValueError(f"local_only control {event['id']} cannot submit a move.")
    return result


def scene_event(ui, message, frame, move, *, budget=4000, depth=None, return_path=False,
                diagnose=False, alternatives=None, distinct_targets=False):
    """Find an exact UI path. Only free play may offer alternate legal moves."""
    planner = getattr(ui, "plan_events", None)
    if planner:
        path = planner(move, message, frame.get("local_state"))
        if path is not None:
            # Execute the actual offered interactions in fresh reducer VMs.
            # No scene, move or state from the planner can serve as evidence.
            try:
                response = replay_actions(ui, message, frame, move, path, distinct_targets=distinct_targets)
            except ValueError as exc:
                raise ValueError(f"planUiEvents failed for {str(move)[:300]}: {str(exc)[:1000]}") from exc
            return path if return_path else response
    likely_ids = set()
    if isinstance(move, dict):
        likely_ids.add("_".join(f"{key}_{value}" for key, value in move.items()))
    elif isinstance(move, str):
        likely_ids.add(move)
    if isinstance(move, dict):
        for field, value in move.items():
            if isinstance(value, (str, int)):
                likely_ids.update((str(value), f"{field}_{value}"))
    tokens = _move_tokens(move)
    selections = {item for value in move.values() if isinstance(value, (list, dict))
                  for item in _move_tokens(value)} if isinstance(move, dict) else set()
    mask = isinstance(move, dict) and any(
        _bitmask(key, value) or (isinstance(value, list) and value and all(type(item) is bool for item in value))
        for key, value in move.items())
    sequences = [v for v in move.values() if isinstance(v, list) and v
                 and all(type(item) in (str, int) for item in v)] if isinstance(move, dict) else []
    sequence = [str(item).lower() for item in sequences[0]] if len(sequences) == 1 else []
    if depth is None:
        # Leave room to confirm a long selection. Explicit batch limits and
        # the total reducer budget remain authoritative.
        depth = min(32, max(8, max(len(sequence), len(selections)) + 1))
    labels = {}

    def id_parts(identifier):
        identifier = identifier.lower()
        if mask and (index := re.search(r"[0-9]+$", identifier)):
            return {identifier, index[0]}
        # Retain whole object IDs such as x12 inside prefixed UI IDs, along
        # with their individual parts for moves that use numeric indices.
        parts = re.split(r"[-_:.]", identifier)
        return {identifier, *parts, *re.split(r"[-_:.]|(?<=[a-z])(?=[0-9])", identifier),
                *labels.get(identifier, ())}

    def relevance(event):
        ident = event.get("target_id", event["id"])
        return (ident not in likely_ids, -len(id_parts(ident) & tokens), event["type"] in ("rotate", "flip"))

    target = canonical_json(move)
    fallback = None
    legal = {canonical_json(item) for item in alternatives} if return_path and isinstance(alternatives, list) else set()
    seen = {canonical_json(frame.get("local_state"))}
    order = count()
    frontier = [((1, 0, 0), next(order), (), frame, frozenset())]
    samples = []
    selections_seen = []
    closest = None
    longest = -1
    calls = 0
    # Try an ordered sequence of uniquely identified taps before expanding
    # every sibling. A large scene can exhaust the budget even along a
    # correctly ranked path. The original frontier remains available on misses.
    if 4 <= len(sequence) <= min(depth, budget // 4, 32):
        current = frame
        path = ()
        for token in sequence:
            scene = current["scene"]
            blocked = ambiguous_destinations(scene) if distinct_targets else set()
            choices = [event for event in offered_events(scene, move)
                       if event["type"] == "tap" and token in id_parts(event["id"])
                       and not ambiguous_event(event, blocked)]
            if len(choices) != 1:
                break
            event, = choices
            calls += 1
            current = _play_event(ui, message, current, event)
            path = (*path, event)
            if current.get("make_move") is not None:
                if canonical_json(current["make_move"]) == target:
                    return list(path) if return_path else current
                break
        else:
            if len(path) < depth:
                heappush(frontier, ((-1, 0, 0), next(order), path, current, frozenset(sequence)))
    while frontier and calls < budget:
        _, _, path, current, picked = heappop(frontier)
        # Visible text can identify a requested object even when its ID is an
        # opaque hand slot. Only rank events. The emitted move must still match.
        labels = {item["id"].lower(): (str(item.get("text") or item.get("label")).strip().lower(),)
                  for group in ("pieces", "targets", "controls") for item in current["scene"].get(group, [])
                  if not item.get("hidden") and (item.get("text") or item.get("label"))}
        events = sorted(offered_events(current["scene"], move), key=relevance)
        if distinct_targets and (overlap := ambiguous_destinations(current["scene"])):
            events = [e for e in events if not ambiguous_event(e, overlap)]
            if diagnose and not path:
                samples.append("Overlapping targets. Select a source and show distinct choices for its destinations.")
        if diagnose and path and len(selections_seen) < 5:
            selections_seen.append(
                f"after {path[-1]['id'][:40]} state={str(current.get('local_state'))[:100]} "
                f"offers {[e['id'][:40] for e in events[:5]]}"
            )
        toggles = set()
        children = []
        for event in events:
            if calls >= budget:
                break
            calls += 1
            answer = _play_event(ui, message, current, event)
            emitted = answer.get("make_move")
            key = canonical_json(emitted)
            if key == target:
                return [*path, event] if return_path else answer
            if diagnose and emitted is not None:
                # Rank examples for the error message only. Never substitute a
                # similar move, even if it contains the same steps reordered.
                limit = min(512, len(key), len(target))
                shared = next((i for i in range(limit) if key[i] != target[i]), limit)
                if shared > longest:
                    longest = shared
                    closest = (canonical_json([*path, event])[:450], key[:450])
            if emitted is not None and fallback is None and key in legal:
                fallback = [*path, event]
            if emitted is not None and not toggles:
                toggles = selection_difference(move, emitted)
            if diagnose and len(samples) < 12 and (not path or emitted is not None):
                samples.append(f"{event['type']} {event['id'][:50]} -> {str(emitted)[:70]}")
            key = canonical_json(answer.get("local_state"))
            if emitted is None and len(path) + 1 < depth and key not in seen:
                seen.add(key)
                # For a group selection, favor paths that have touched more of its
                # distinct object IDs. Every event and the final move are still verified.
                matched = picked | (id_parts(event["id"]) & selections) if selections else picked
                local = answer.get("local_state")
                if sequence and isinstance(local, dict):
                    # A reducer can store literal selections while showing only
                    # artwork. Read small selection arrays, never traverse history.
                    for items in local.values():
                        if isinstance(items, list) and 0 < len(items) <= len(sequence):
                            matched |= selections.intersection(str(item).lower() for item in items
                                                               if type(item) in (int, str))
                not_likely, minus_matches, _ = relevance(event)
                priority = (len(path) + 1) * 0.5 + not_likely + minus_matches - len(matched)
                if len(picked) < len(sequence) and sequence[len(picked)] in matched - picked:
                    priority -= 1
                children.append((priority, event, answer, matched))
        # The confirm button can come after the selectable objects. Its emitted
        # action reveals the current selection even when local_state is opaque.
        for priority, event, answer, matched in children:
            toggle = bool(toggles and id_parts(event["id"]) & toggles)
            rank = (0, len(toggles), priority) if toggle else (1, 0, priority)
            heappush(frontier, (rank, next(order), (*path, event), answer, matched))
    if fallback is not None:
        return fallback
    detail = ""
    if diagnose:
        detail = f". Tried {calls} events."
        if closest:
            detail += f" Similar emission: {closest[0]} -> {closest[1]}."
        detail += " First actions and emitted moves: " + (
            ", ".join(samples) if samples else "no actions offered")
        if selections_seen:
            detail += ". Selections: " + "; ".join(selections_seen)
    raise ValueError(f"no offered UI action emits {move!r}{detail}")



def check_event(scene, event):
    if event["type"] != "change":
        if event in offered_events(scene):
            return
        kind = event["type"]
        if kind in ("rotate", "scale"):
            key = "delta" if kind == "rotate" else "factor"
            value = event.get(key, 0)
            if event.keys() == {"type", "id", key} and (
                0 < abs(value) <= 360 if kind == "rotate" else 0 < value <= 100
            ) and any(piece["id"] == event["id"] and not piece.get("hidden")
                      and kind in piece.get("actions", []) for piece in scene.get("pieces", [])):
                return
    else:
        control = next((c for c in scene.get("controls", []) if c["id"] == event["id"]), None)
        value = event.get("value")
        if control and not control.get("disabled") and event.keys() == {"type", "id", "value"}:
            if control.get("kind") == "text" and isinstance(value, str) and len(value) <= 4000:
                return
            if control.get("kind") == "choice" and any(
                type(option["value"]) is type(value) and option["value"] == value
                for option in control.get("options", [])
            ):
                return
            if control.get("kind") == "number" and type(value) in (int, float):
                if math.isfinite(value) and control.get("min", value) <= value <= control.get("max", value):
                    step = control.get("step")
                    base = control.get("min", 0)
                    if not step:
                        return
                    steps = (value - base) / step
                    if math.isfinite(steps):
                        offset = round(steps) * step
                        tolerance = 4 * math.ulp(1.0) * max(abs(value), abs(base), abs(offset))
                        if abs(value - (base + offset)) <= tolerance:
                            return
    raise ValueError("The event is not offered by the current scene")


def replay_actions(ui, message, frame, move, actions, *, distinct_targets=False, observe=None):
    """Verify an explicit scene path for a move with many possible UI inputs."""
    for index, action in enumerate(actions):
        event = Action.model_validate(action).model_dump(exclude_none=True)
        try:
            check_event(frame["scene"], event)
        except ValueError as exc:
            choices = [e["id"] for e in offered_events(frame["scene"], move)[:16]]
            raise ValueError(f"{exc} at step {index + 1} ({str(event)[:160]}). Offered IDs: {choices!s:.400}") from exc
        if distinct_targets and ambiguous_event(event, ambiguous_destinations(frame["scene"])):
            raise ValueError("Overlapping targets. Select a source and show distinct choices for its destinations.")
        if observe:
            observe(frame["scene"])
        frame = _play_event(ui, message, frame, event)
        if "make_move" in frame and frame["make_move"] is not None:
            if index == len(actions) - 1 and canonical_json(frame["make_move"]) == canonical_json(move):
                return frame
            raise ValueError(f"the supplied UI path must end by emitting {move!r}. "
                             f"Step {index + 1} of {len(actions)} emitted {str(frame['make_move'])[:300]}")
    raise ValueError(f"the supplied UI path must end by emitting {move!r}")
