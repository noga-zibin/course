"""Validated, portable options for the platform's match surface."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Key = Annotated[str, StringConstraints(min_length=1, max_length=80)]
Keys = Annotated[list[Key], Field(max_length=80)]
Path = Annotated[list[Key], Field(min_length=1, max_length=8)]
Number = Annotated[float, Field(ge=-4000, le=4000)]


class DisplayOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Point(DisplayOptions):
    x: Number
    y: Number


class ViewCondition(DisplayOptions):
    path: Path
    test: Literal["truthy", "present"]


class GridMoveIdentity(DisplayOptions):
    board: Key
    id_prefix: Key
    origin: Point
    step: Point
    rows: int = Field(ge=1, le=100)
    columns: int = Field(ge=1, le=100)
    from_row: Path
    from_column: Path
    to_row: Path
    to_column: Path


class PieceStyle(DisplayOptions):
    shape: Literal["circle", "rect", "text", "card", "dice", "image"] | None = None
    width: float | None = Field(default=None, gt=0, le=4000)
    height: float | None = Field(default=None, gt=0, le=4000)
    font_size: float | None = Field(default=None, gt=0, le=400)
    border_color: Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")] | None = None


class MovePulse(DisplayOptions):
    piece_types: Keys
    boards: Keys
    duration_ms: int = Field(ge=1, le=3000)


class FeedbackMessage(DisplayOptions):
    string_key: Key
    when: dict[Key, str | bool | int] = Field(default_factory=dict, max_length=8)
    parameters: Keys = Field(default_factory=list)


class MatchDisplay(DisplayOptions):
    """Presentation options with no effect on rules, legal moves or saved state."""

    compact_landscape: bool = False
    fixed_frame: bool = False
    fit_board: bool = False
    camera_enabled: bool | None = None
    landscape_max_aspect: float | None = Field(default=None, ge=1, le=8)
    reveal_boards_in_landscape: bool = False
    active_outline_width: float | None = Field(default=None, ge=0, le=20)
    animate_own_paths: bool = False
    controls_below_board: bool = False
    show_destinations: bool = False
    destinations_from_version: int | None = Field(default=None, ge=1)
    instructions_piece: Key | None = None
    menu_action: Key | None = Field(
        default=None,
        description=("Scene button ID to show in the live Portal Match menu. In full-screen focus a fixed-frame "
                     "match keeps the action in the menu after exiting focus; other matches keep the board control."),
    )
    hidden_boards: Keys = Field(default_factory=list)
    hide_labels: bool = False
    hidden_labels: Keys = Field(default_factory=list)
    hidden_pieces: Keys = Field(default_factory=list)
    hidden_control_strings: Keys = Field(default_factory=list)
    conditional_labels: dict[Key, Annotated[list[ViewCondition], Field(max_length=10)]] = Field(
        default_factory=dict, max_length=40)
    label_positions: dict[Key, Point] = Field(default_factory=dict, max_length=40)
    piece_min_y: dict[Key, Number] = Field(default_factory=dict, max_length=40)
    alternate_tap_pieces: dict[Key, Key] = Field(default_factory=dict, max_length=40)
    piece_styles: dict[Key, PieceStyle] = Field(default_factory=dict, max_length=40)
    grid_move_identity: GridMoveIdentity | None = None
    roll_settle_ms: int | None = Field(default=None, ge=0, le=3000)
    turn_pause_ms: int | None = Field(default=None, ge=0, le=3000)
    move_pulse: MovePulse | None = None
    turn_feedback: list[FeedbackMessage] = Field(default_factory=list, max_length=20)
    feedback_strings: dict[Key, dict[Key, Annotated[str, StringConstraints(max_length=240)]]] = Field(
        default_factory=dict, max_length=16)

    @model_validator(mode="after")
    def bound_storage(self):
        if len(self.model_dump_json(exclude_defaults=True).encode()) > 16_000:
            raise ValueError("match_display cannot exceed 16000 bytes")
        return self

    def to_storage(self):
        return self.model_dump(mode="json", exclude_defaults=True, exclude_none=True)
