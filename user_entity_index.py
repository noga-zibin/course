"""User-owned entity IDs, ordered by the same keys as the legacy queries."""

import json
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Index:
    field: str
    owner_field: str
    identity_field: str
    operator: str = "=="
    filters: tuple = ()

    def user_filters(self, user_id):
        return [(self.owner_field, self.operator, user_id), *self.filters]


INDEXES = {
    "bug_reports": Index("report_ids", "reporter_user_id", "id"),
    "matches": Index("match_ids", "visible_to", "id", "array_contains"),
    "libraries": Index("library_game_ids", "user_id", "game_id"),
    "invites": Index("invite_ids", "created_by_user_id", "token"),
    "users": Index("referred_user_ids", "invited_by_user_id", "id",
                   filters=(("replaced_by_user_id", "==", None),)),
}
LEAF_SIZE = 128


def new_index():
    return {"ready": True, "entries": {}}


def _child(user, index, prefix):
    return user.collection(index.field).document(prefix)


def _edit(store, user, index, node, prefix, doc_key, entry):
    if "children" in node:
        child_prefix = doc_key[:len(prefix) + 1]
        child_ref = _child(user, index, child_prefix)
        children = node["children"]
        if entry is None and child_prefix not in children:
            return node
        old_child = store.raw_get(child_ref) or {"entries": {}}
        child = _edit(store, user, index, old_child, child_prefix, doc_key, entry)
        if child is old_child:
            return node
        if child.get("children") or child.get("entries"):
            store.raw_put(child_ref, child)
            if child_prefix not in children:
                return {**node, "children": sorted([*children, child_prefix])}
            return node
        store.raw_put(child_ref, None)
        return {**node, "children": [key for key in children if key != child_prefix]}
    entries = node.get("entries", {})
    if entries.get(doc_key) == entry:
        return node
    updated = dict(entries)
    if entry is None:
        updated.pop(doc_key, None)
    else:
        updated[doc_key] = entry
    if len(updated) <= LEAF_SIZE:
        return {**node, "entries": updated}
    groups = {}
    for key, value in updated.items():
        child_prefix = key[:len(prefix) + 1]
        groups.setdefault(child_prefix, {})[key] = value
    for child_prefix, group in groups.items():
        if len(group) <= LEAF_SIZE:
            store.raw_put(_child(user, index, child_prefix), {"entries": group})
            continue
        # A concentrated prefix can split more than once.
        last = next(reversed(group))
        child = _edit(store, user, index, {"entries": {k: v for k, v in group.items() if k != last}},
                      child_prefix, last, group[last])
        store.raw_put(_child(user, index, child_prefix), child)
    return {**{key: value for key, value in node.items() if key != "entries"},
            "children": sorted(groups)}


MatchRow = Literal["computer", "pass_and_play", "your-turn", "opponent-turn", "waiting", "finished"]


def match_row(match, user_id) -> MatchRow:
    if match.effective_match_kind != "multiplayer":
        return match.effective_match_kind
    if match.status == "over":
        return "finished"
    if match.status == "waiting_for_players":
        return "waiting"
    seat = match.seat_of(user_id)
    return ("your-turn" if seat and seat.active and not match.matchmaking_paused
            and seat.player_index in (match.turn_of_player_indices or ())
            else "opponent-turn")


def _value(kind, index, data, user_id):
    if kind == "bug_reports":
        from game_platform.bug_reports import feedback_group
        # Minimal Build job headers do not have a public feedback summary.
        if data.get("automatic") or data.get("status") == "deleted" or not data.get("created_at"):
            return None
        return [data["id"], feedback_group(data), data["created_at"]]

    identity = data.get(index.identity_field)
    if not identity:
        identity = json.loads(data.get("json", "{}")).get(index.identity_field)
    if not identity:
        return None
    if kind == "matches" and (not data.get("status") or not data.get("game_id")):
        return None
    entry = [identity, data.get("status"), data.get("game_id")]
    if kind == "matches" and user_id in data.get("list_rows", {}):
        entry.extend([data["list_rows"][user_id], data["list_date"]])
        if "list_game_version" in data:
            entry.extend([data["list_game_version"], data["list_tournament"]])
            if "list_club" in data:
                entry.append(data["list_club"])
    return entry


def owners(index, data):
    if not data or data.get("tombstone") or any(data.get(field) != value for field, _, value in index.filters):
        return set()
    owner = data.get(index.owner_field)
    if index.operator == "array_contains":
        return set(owner or ())
    return {owner} if owner else set()


def update(store, kind, doc_key, before, after):
    index = INDEXES[kind]
    old_users, new_users = owners(index, before), owners(index, after)
    if old_users == new_users and (
        kind not in ("matches", "bug_reports") or not new_users or
        kind == "matches" and
        all(before.get(field) == after.get(field) for field in (
            "status", "game_id", "list_rows", "list_date", "list_game_version", "list_tournament", "list_club"
        ))
    ):
        return
    for user_id in sorted(old_users | new_users):
        user = store.ref("users", user_id)
        data = store.raw_get(user)
        if not data or data.get("tombstone"):
            continue
        root = data.get(index.field) or {"ready": False, "entries": {}}
        entry = _value(kind, index, after, user_id) if user_id in new_users else None
        updated = _edit(store, user, index, root, "", doc_key, entry)
        if updated is not root:
            store.raw_put(user, {**data, index.field: updated})


def load(store, kind, user_id):
    from game_platform.service import StorageUnavailableError

    index = INDEXES[kind]
    user = store.ref("users", user_id)
    data = store.raw_get(user)
    if not data or data.get("tombstone"):
        return user, new_index()
    root = data.get(index.field)
    if not root or not root.get("ready"):
        raise StorageUnavailableError("This account's entity index is unavailable.")
    return user, root


def metadata(store, user, index, node, *, after=None):
    for prefix in node.get("children", ()):
        if after and prefix < after[:len(prefix)]:
            continue
        child = store.raw_get(_child(user, index, prefix))
        if child:
            yield from metadata(store, user, index, child, after=after)
    yield from sorted(node.get("entries", {}).items())


def entries(store, user, index, node, *, after=None, status=None, game_id=None):
    for key, (_, match_status, match_game, *_) in metadata(store, user, index, node, after=after):
        if (not after or key > after) and (status is None or match_status == status) and (
            game_id is None or match_game == game_id
        ):
            yield key


def prune_one_branch(store, user_id):
    """Remove one leaf and any empty parents while keeping a deletion checkpoint."""
    user = store.ref("users", user_id)
    data = store.raw_get(user) or {}
    for index in INDEXES.values():
        root = data.get(index.field, {})
        if root.get("children"):
            break
    else:
        return 0

    def prune(node):
        prefix, *siblings = node["children"]
        ref = _child(user, index, prefix)
        child = store.raw_get(ref) or {}
        removed = 0
        if child.get("children"):
            child, removed = prune(child)
            if child["children"]:
                store.raw_put(ref, child)
                return node, removed
        store.raw_put(ref, None)
        return {**node, "children": siblings}, removed + 1

    updated, removed = prune(root)
    store.raw_put(user, {**data, index.field: updated})
    return removed
