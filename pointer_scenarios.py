"""Bounded authoring inputs and evidence for exact browser pointer checks."""

from typing import Literal

from pydantic import BaseModel, Field, JsonValue, model_validator


class PointerStep(BaseModel, extra="forbid", strict=True):
    seat: Literal[0, 1]
    label: str = Field(min_length=1, max_length=160)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    outcome: Literal["select", "move"]
    move: dict[str, JsonValue] | None = None

    @model_validator(mode="after")
    def expected_move(self):
        if (self.outcome == "move") != (self.move is not None):
            raise ValueError("Supply an expected move object only for a move step")
        return self


class PointerScenario(BaseModel, extra="forbid", strict=True):
    steps: list[PointerStep] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def commits(self):
        if self.steps[-1].outcome != "move":
            raise ValueError("Finish each pointer scenario by committing a move")
        return self


class PointerPoint(BaseModel):
    step: int = Field(ge=0, le=7)
    point: tuple[float, float] | None = None
    hit: bool | None = None
    passed: bool = False


class PointerRun(BaseModel):
    project: Literal["chromium", "mobile"]
    scenario: int = Field(ge=0, le=1)
    points: list[PointerPoint] = Field(max_length=8)
    error: str | None = Field(default=None, max_length=800)
