"""Game-authored teaching positions. These never create or mutate matches."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TutorialStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=2000)
    view: dict
    answer: dict | None = None
    events: list[dict] = Field(default_factory=list, max_length=32)
    hint: str | None = Field(default=None, min_length=1, max_length=1000)
    success: str | None = Field(default=None, min_length=1, max_length=1000)

    @model_validator(mode="after")
    def exercise(self):
        if not self.text.strip() or (self.answer is not None) != bool(self.events):
            raise ValueError("Supply a caption and, for an exercise, both an answer and its UI events")
        return self


class InteractiveTutorial(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    declarative_ui: dict | None = None
    steps: list[TutorialStep] = Field(default_factory=list, max_length=64)
    translations: dict[str, dict[str, str]] = Field(default_factory=dict, max_length=16)
    examples: list[Annotated[int, Field(ge=1)]] = Field(
        default_factory=list, max_length=24,
        description="One-based walkthrough move numbers to practice independently after the custom steps.")

    @model_validator(mode="after")
    def structure(self):
        if bool(self.steps) != (self.declarative_ui is not None):
            raise ValueError("Supply both tutorial steps and declarative_ui")
        if not self.examples and not any(step.answer is not None for step in self.steps):
            raise ValueError("An interactive tutorial needs an exercise")
        if sum(len(step.events) for step in self.steps) > 128:
            raise ValueError("Too many tutorial gestures")
        return self

    def check_examples(self, walkthrough):
        moves = [s for s in walkthrough.steps if s.move is not None] if walkthrough else []
        if any(n > len(moves) or not moves[n - 1].text for n in self.examples):
            raise ValueError("Each tutorial example must select a captioned walkthrough move")

    def check_scenes(self):
        """Run only inside the isolated submission verifier, with the usual UI limits."""
        from game_platform.declarative_ui import DeclarativeLogic
        from game_platform.game_ui_actions import replay_actions

        if self.declarative_ui is None:
            return
        ui = DeclarativeLogic(self.declarative_ui)
        for index, step in enumerate(self.steps):
            for solved in ([False, True] if step.answer is not None else [False]):
                active = step.answer is not None and not solved
                message = dict(type="state_changed", status="ongoing", my_player_index=0,
                               acting_for_player_index=0 if active else None, move_count=index,
                               view=step.view, state=step.view, locale="en", direction="ltr",
                               tutorial={"index": index, "solved": solved},
                               strings=self.declarative_ui.get("strings", {}))
                try:
                    frame = ui.reduce(message)
                    if active:
                        replay_actions(ui, message, frame, step.answer, step.events)
                except ValueError as exc:
                    raise ValueError(f"Tutorial step {index + 1} failed scene or answer validation") from exc
