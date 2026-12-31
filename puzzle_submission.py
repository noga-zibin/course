"""Author puzzles with legal setup moves and a private, fully verified solution."""
import json
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from game_platform import game_walkthrough, puzzle_proof
from game_platform.game_logic import GameLogic, GameLogicError, InvalidMoveError
from game_platform.i18n import LOCALE_CODES
from game_platform.puzzle_library import SIZE, fingerprint
from game_platform.service import InvalidRequestError


class Goal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: dict[str, Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]]
    data: dict[str, Any] = Field(default_factory=dict, description="Public input to game.puzzleGoal")

    @field_validator("text")
    @classmethod
    def all_languages(cls, value):
        if set(value) != set(LOCALE_CODES) or any(not s.isprintable() for s in value.values()):
            raise ValueError("Supply a single-line puzzle goal in every supported language")
        return value


class PuzzleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    title: str = Field(min_length=1, max_length=80)
    player_count: int = Field(ge=1, le=10)
    seed: int = Field(default=0, ge=0, lt=2**32)
    vary_seed: bool = False
    setup: list[Any] = Field(max_length=512, description="Legal moves from newMatch to the opening")
    limit: int = Field(ge=2, le=4, description="Number of solver moves")
    solution: list[Any] = Field(min_length=2, max_length=32, description="Full line including replies")
    goal: Goal | None = Field(default=None, description="Omit to require a sole match win")


def _opening(logic, entry, body):
    if entry.player_count not in body.allowed_player_counts:
        raise ValueError
    players = game_walkthrough._players(entry.player_count)
    ctx = dict(players=players, pot=0, move_count=0)
    current = logic.call("newMatch", ctx=ctx, seed=entry.seed)
    for i, move in enumerate(entry.setup):
        actor, = current["turn"]
        seed = (entry.seed + i + 1) % 2**32 if entry.vary_seed else entry.seed
        current = logic.call("applyMove", current["state"], actor, move, ctx=ctx, seed=seed)
        ctx["move_count"] = i + 1
    me, = current["turn"]
    seat = [p["id"] for p in players].index(me)
    state = current["state"]
    project = logic.has("viewFor")
    if not project and not body.all_state_public:
        raise ValueError
    view = logic.call("viewFor", state, me, ctx=ctx, seed=entry.seed) if project else state
    position = dict(title=entry.title.strip(), players=players, seat=seat, state=state, view=view,
                    turn=[me], seed=entry.seed, vary=entry.vary_seed, index=len(entry.setup),
                    project=project, limit=entry.limit,
                    bot="computerMove" if logic.has("computerMove") else "randomMove")
    if entry.goal:
        position["goal"] = entry.goal.model_dump()
    return position


def prepare(body):
    """Runs only in the bounded import worker. Never trust submitted states or replies."""
    schemas = body.game_schemas()
    logic = GameLogic(body.server_code, game_schemas=schemas)
    if not body.puzzles:
        if logic.has("puzzleGoal"):
            raise InvalidRequestError(f"Games defining puzzleGoal must submit {SIZE} puzzles")
        return None
    positions, boards, titles = [], set(), set()
    total = 0
    for i, entry in enumerate(body.puzzles):
        try:
            position = _opening(logic, entry, body)
            title, board = position["title"].casefold(), fingerprint(position["view"])
            if not title or not title.isprintable() or title in titles or board in boards:
                raise InvalidRequestError(f"Expected a distinct title and board at puzzle {i + 1}")
            titles.add(title)
            boards.add(board)
            proof = puzzle_proof.prove(logic, schemas["move"], position, entry.solution, entry.solution)
            if not proof or proof["limit"] != entry.limit:
                raise InvalidRequestError(f"Cannot prove the submitted solution at puzzle {i + 1}")
            position.update(proof)
            size = len(json.dumps(position, allow_nan=False).encode())
            total += size
            if size > 510_000 or total > 4_000_000:
                raise InvalidRequestError("Puzzle positions too large")
            positions.append(position)
        except (GameLogicError, InvalidMoveError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise InvalidRequestError(f"Invalid puzzle setup, goal or solution at puzzle {i + 1}") from exc
    return positions
