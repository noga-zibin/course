"""Private continuation files for disposable, untimed blind Portal matches."""

from dataclasses import replace
import datetime as dt
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets

from pydantic import TypeAdapter

from game_platform.json_file_store import read_snapshot, write_snapshot
from game_platform.models import Invite, Match, User
from game_platform.schemas import UserWithPasswordOut


_MATCH = TypeAdapter(Match)
_MAX_BYTES = 64 * 1024 * 1024


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("Invalid blind match checkpoint")


def _participant_name(position: int) -> str:
    # Mirror participantName in the blind observer, independent of the randomized seat.
    require(1 <= position <= 10)
    return "Guest " + "ABCDEFGHIJ"[position - 1]


def _read(path: Path) -> bytes:
    require(path.is_file() and not path.is_symlink())
    with path.open("rb") as handle:
        data = handle.read(_MAX_BYTES + 1)
    require(len(data) <= _MAX_BYTES)
    return data


def _write(path: Path, value: dict) -> None:
    data = json.dumps(value, separators=(",", ":"), allow_nan=False).encode()
    require(len(data) <= _MAX_BYTES)
    with path.open("xb") as handle:
        handle.write(data)


def _binding(data: dict, segment: int, moves: int) -> dict:
    return {
        "chain": data["chain"],
        "segment": segment,
        "game": data["game"],
        "version": data["version"],
        "catalog_sha256": data["catalog_sha256"],
        "portal_assets_sha256": data["portal_assets_sha256"],
        "players": data["players"],
        "moves": moves,
    }


def _verify(match: Match, accounts: list[str], binding: dict) -> None:
    size = binding["players"]
    require(
        isinstance(accounts, list)
        and len(accounts) == size
        and all(isinstance(account, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,96}", account)
                for account in accounts)
        and len(set(accounts)) == size
        and match.owner_user_id == accounts[0]
        and match.effective_match_kind == "multiplayer"
        and match.status == "ongoing"
        and match.end_reason is None
        and match.game_id == binding["game"]
        and match.game_version == binding["version"]
        and match.target_player_count == size
        and match.turn_seconds is None
        and match.timing is None
        and not match.time_banks_ms
        and not match.bet_per_player
        and not match.token_pot
        and not match.community_match
        and match.tournament_id is None
        and match.matchmaking_elo_floor is None
        and match.invite_code is not None
        and re.fullmatch(r"[a-z]{4,32}", match.invite_code) is not None
        and [seat.player_index for seat in match.seats] == list(range(size))
        and all(seat.kind == "human" and seat.active for seat in match.seats)
        and {seat.user_id for seat in match.seats} == set(accounts)
        and len(match.moves) == binding["moves"]
        and len(match.moves) > 0
    )
    seats = {seat.player_index: seat.user_id for seat in match.seats}
    for index, move in enumerate(match.moves, 1):
        require(move.move_number == index and seats.get(move.player_index) == move.made_by_user_id)


def restore(directory: Path, data_file: Path, binding: dict) -> None:
    request = binding.get("resume")
    if request is None:
        return
    raw = _read(directory / "checkpoint-input.json")
    require(sha256(raw).hexdigest() == request["checkpoint_sha256"])
    saved = json.loads(raw)
    parent = _binding(binding, binding["segment"] - 1, request["moves"])
    require(set(saved) == {"format", "binding", "accounts", "match"}
            and saved["format"] == 1 and saved["binding"] == parent)
    match = _MATCH.validate_python(saved["match"])
    _verify(match, saved["accounts"], parent)

    # Restore IDs, not passwords or browser sessions. Credentials are minted for
    # this loopback process only and are never copied out with evidence.
    now = dt.datetime.now(dt.timezone.utc)
    users = tuple(
        User(id=account, display_name=_participant_name(position), password=secrets.token_urlsafe(24),
             created_at=now, updated_at=now)
        for position, account in enumerate(saved["accounts"], 1)
    )
    code = match.invite_code
    if code is None:
        raise ValueError("The resumed invited match has no active URL code")
    # The ordinary match GET renews the code if its active invite record is
    # missing. Recreate only that synthetic association, without referrals.
    invite = Invite(token=code, match_id=match.id, created_by_user_id=match.owner_user_id,
                    created_at=match.created_at, allocation_id=secrets.token_hex(16))
    snapshot = read_snapshot(data_file)
    require(not snapshot.users and not snapshot.matches and not snapshot.invites
            and len(snapshot.game_versions) == 1
            and (snapshot.game_versions[0].id, snapshot.game_versions[0].version) ==
            (match.game_id, match.game_version))
    write_snapshot(data_file, replace(snapshot, users=users, matches=(match,), invites=(invite,)))
    _write(directory / "resume-accounts.json", {
        "id": match.id,
        "code": match.invite_code,
        "accounts": [UserWithPasswordOut.of_user(user).model_dump(mode="json") for user in users],
    })


def save(directory: Path, data_file: Path, binding: dict) -> None:
    request = json.loads(_read(directory / "checkpoint-close.json"))
    snapshot = read_snapshot(data_file)
    require(len(snapshot.matches) == 1)
    match = snapshot.matches[0]
    accounts = request["accounts"]
    current = _binding(binding, binding["segment"], request["moves"])
    _verify(match, accounts, current)
    require(match.id == request["id"]
            and any(invite.token == match.invite_code and invite.match_id == match.id
                    and invite.created_by_user_id == match.owner_user_id and not invite.revoked
                    for invite in snapshot.invites)
            and len(snapshot.users) == len(accounts)
            and {user.id for user in snapshot.users} == set(accounts)
            and {user.id: user.display_name for user in snapshot.users} ==
            {account: _participant_name(position) for position, account in enumerate(accounts, 1)}
            and all(not user.linked_accounts and not user.email and not user.replaced_by_user_id
                    for user in snapshot.users))
    start = (binding.get("resume") or {}).get("moves", 0)
    require(len(match.moves) > start
            and request["accepted"] ==
            [[move.move_number, accounts.index(move.made_by_user_id) + 1] for move in match.moves[start:]])
    _write(directory / "checkpoint-output.json", {
        "format": 1, "binding": current, "accounts": accounts,
        "match": _MATCH.dump_python(match, mode="json"),
    })
