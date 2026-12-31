"""Bounded game creation and authenticated, field-specific partial updates."""
import asyncio
import copy
from datetime import datetime
import json
import subprocess
import sys
import unicodedata
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, ValidationError, create_model, field_validator, model_validator
from pydantic_core import to_json
from starlette.concurrency import run_in_threadpool

from game_platform.game_artifacts import text, validate_artifact, validate_test_rosters
from game_platform.game_catalog import COMPUTED_CATEGORIES, game_categories
from game_platform.game_codes import GAME_CODE_PATTERN, MAX_GAME_CODE_LENGTH
from game_platform.i18n import LOCALE_CODES as LANGUAGES
from game_platform.game_logic import GameLogicError
from game_platform.public_game_state import verify_public_view
from game_platform import puzzle_submission, puzzle_library
from game_platform.interactive_tutorial import InteractiveTutorial
from game_platform.match_display import MatchDisplay
from game_platform.models import GameRules, MatchKind, without_game_credentials
from game_platform.request_limits import acquire_game_validation
from game_platform.schemas import GameOut, Name, PlayerCounts
from game_platform.service import InvalidRequestError

MAX_BODY_BYTES = 900_000
MAX_CODE_BYTES = 200_000
MAX_IMAGE_BYTES = 120_000
MAX_PACKAGE_BYTES = 400_000
UPLOAD_TIMEOUT_SECONDS = 15


def validate_alternative_names(names: list[str] | None) -> list[str] | None:
    # The partial-update model reports nulls in its shared field validation.
    if names is None:
        return None
    names = [unicodedata.normalize('NFC', name) for name in names]
    if any(not any(char.isalnum() for char in name) for name in names):
        raise ValueError('each alternative name needs a letter or number')
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError('alternative names must be distinct')
    return names


AlternativeNames = Annotated[
    list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]],
    AfterValidator(validate_alternative_names),
]


class GameTranslation(BaseModel):
    """One language's translation of a game's player-facing texts, in the shape the
    Builder's final approval produces, so the published game serves them directly."""
    model_config = ConfigDict(extra='forbid', strict=True)
    display_name: Name
    short_description: str = Field(min_length=1, max_length=2000)
    game_logic_rules: str = Field(min_length=1, max_length=20000)
    game_ui_rules: str = Field(min_length=1, max_length=20000)
    tutorial_strings: dict[str, str]
    client_strings: dict[str, str]


class WalkthroughStep(BaseModel):
    """One step of a game's guided walkthrough: the blurb shown while
    the step is on screen, and the move the walkthrough plays to reach it.
    [text] is the blurb's source-language string; like every tutorial string it
    is its own key in the translations' tutorial_strings table. A null [move]
    only narrates: the board stays as the previous step left it."""
    model_config = ConfigDict(extra='forbid', strict=True)
    text: str | None = Field(default=None, min_length=1, max_length=2000, pattern=r'\S',
                             exclude_if=lambda value: value is None,
                             description='Explain up to the first three moves and why the final move ends the match. '
                                         'Use one caption per explained move, including when the final move is among '
                                         'the first three. Omit captions on automatic middle moves.')
    move: dict | None = None


class Walkthrough(BaseModel):
    """A guided walkthrough: a short scripted lesson the portal plays
    on the game's real board, one step at a time, starting from the game's real
    initial state. Steps are replayed against the game's server code during
    validation (see game_walkthrough), so every scripted move must be legal in
    sequence."""
    model_config = ConfigDict(extra='forbid', strict=True)
    player_count: int | None = Field(default=None, ge=1, le=10, exclude_if=lambda value: value is None,
                                    description="Choose a supported seat count for the example. Defaults to the smallest.")
    seed: int = Field(default=0, ge=0, le=0xffffffff, exclude_if=lambda value: value == 0,
                      description="Deterministic starting seed for this example.")
    vary_seed: bool = Field(default=False, exclude_if=lambda value: not value,
                           description="Use a distinct deterministic dice or shuffle seed for each move.")
    steps: list[WalkthroughStep] = Field(
        min_length=1, max_length=4096,
        json_schema_extra={'contains': {'required': ['move'], 'properties': {'move': {'type': 'object'}}}},
    )

    @field_validator('steps')
    @classmethod
    def _demonstrates_a_move(cls, steps):
        if any(step.move is None and step.text is None for step in steps):
            raise ValueError('each walkthrough step needs a move or a caption')
        if not any(step.move is not None for step in steps):
            raise ValueError('a walkthrough must demonstrate at least one move')
        return steps


GameCategoryId = Literal[tuple(row.id for row in game_categories() if row.id not in COMPUTED_CATEGORIES)]


PopularityScore = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False,
                                         description="Editorial popularity from 0 to 100. Higher scores appear first.")]


class GameImport(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    name: Name
    game_code: str | None = Field(
        default=None, min_length=1, max_length=MAX_GAME_CODE_LENGTH, pattern=GAME_CODE_PATTERN,
        exclude_if=lambda value: value is None,
        description="Unique permanent URL code using lowercase letters, numbers and single hyphens. "
                    "Omit to derive it from the English game title.")
    alternative_names: AlternativeNames = Field(
        max_length=16, description='Other established names or spellings. Supply [] if there are none.')
    hidden_alternative_names: AlternativeNames = Field(
        default_factory=list, max_length=16,
        description='Search-only names that accurately identify this game, such as a former title or a '
                    'third-party title cited for this original version. Use up to 16 distinct names of '
                    '1–80 characters, or [] if none apply. Keep these names out of public game content.')
    category: GameCategoryId | None = Field(
        default=None, exclude_if=lambda value: value is None,
        description="Portal category ID from GET /v2/games/carousels. New Games is automatic.")
    popularity_score: PopularityScore | None = Field(default=None, exclude_if=lambda value: value is None)
    match_display: MatchDisplay | None = Field(
        default=None, description="Optional platform match layout and presentation settings.")
    description: str = Field(min_length=1, max_length=2000)
    allowed_player_counts: PlayerCounts
    supported_match_kinds: list[MatchKind] | None = Field(
        default=None, min_length=1, max_length=3, exclude_if=lambda value: value is None,
        description='Optional playable modes for this version. Omit to retain legacy mode selection.')
    allows_leave_mid_match: bool = False
    allows_join_mid_match: bool = False
    all_state_public: bool = Field(default=False, description=(
        'Whether players may see the entire rules state.'))
    pass_and_play_handoff: bool | None = Field(
        default=None, exclude_if=lambda value: value is None,
        description='Show the device handoff in pass-and-play. Set only for hidden-state games. '
                    'Omit to show the handoff by default for hidden-state games.')
    client_code: str | None = Field(default=None, min_length=1, max_length=MAX_CODE_BYTES)
    # Every new game uses a portable renderer. Compatibility HTML, while older
    # clients still need it, is generated by the platform from this package.
    declarative_ui: dict = Field(
        description='Portable BuildPlay UI v1 package; schema at /games/declarative/schema. Omit client_code for this format.')
    server_code: str = Field(min_length=1, max_length=MAX_CODE_BYTES)
    language: str = Field(default='en', min_length=2, max_length=16)
    rules: str = Field(min_length=1, max_length=20000)
    ui_instructions: str = Field(min_length=1, max_length=20000)
    tutorial: dict
    interactive_tutorial: InteractiveTutorial | None = Field(default=None, exclude_if=lambda value: value is None)
    walkthrough: Walkthrough
    puzzles: list[puzzle_submission.PuzzleEntry] | None = Field(
        default=None, min_length=puzzle_library.SIZE, max_length=puzzle_library.SIZE,
        exclude_if=lambda value: value is None,
        description="Submit 30 distinct puzzles when defining game.puzzleGoal. Omit for automatic endgames.")
    images: list[dict] = Field(min_length=4, max_length=6)
    unit_tests: dict
    # The game's texts translated into every language but the one it is written in:
    # name, description, rules, UI instructions, tutorial strings and the client
    # string table. The source language's entry is synthesized server-side, so the
    # published game is translated in all 8 languages from this one POST.
    translations: dict[str, GameTranslation]
    # Optional targeting hint for a test-page payload; PATCH's path identifies
    # the target. POST rejects it because POST only creates games.
    game_id: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode='after')
    def _translations_cover_every_other_language(self):
        if self.language not in LANGUAGES:
            raise ValueError(f'Unsupported language: {self.language!r}')
        required = set(LANGUAGES) - {self.language}
        provided = set(self.translations)
        if provided != required:
            missing = sorted(required - provided)
            extra = sorted(provided - required)
            detail = []
            if missing:
                detail.append('missing translations for ' + ', '.join(missing))
            if extra:
                detail.append('unexpected translations for ' + ', '.join(extra))
            raise ValueError('translations must cover every language but the source language: ' + '; '.join(detail))
        return self

    @field_validator('supported_match_kinds')
    @classmethod
    def _unique_match_kinds(cls, value):
        if value is None or len(value) != len(set(value)):
            raise ValueError('supported_match_kinds must be a nonempty list of distinct match kinds')
        return value

    @model_validator(mode='after')
    def _check_match_kinds(self):
        kinds = self.supported_match_kinds
        if kinds is not None:
            if max(self.allowed_player_counts) < 2 and set(kinds) != {'pass_and_play'}:
                raise ValueError('computer and multiplayer require a player count of at least two')
            if 1 in self.allowed_player_counts and 'pass_and_play' not in kinds:
                raise ValueError('a one-seat game requires pass_and_play')
        return self

    @field_validator('pass_and_play_handoff')
    @classmethod
    def _handoff_is_boolean(cls, value):
        if value is None:
            raise ValueError('pass_and_play_handoff cannot be null; omit it to use the default')
        return value

    @model_validator(mode='after')
    def _check_pass_and_play_handoff(self):
        if self.pass_and_play_handoff is not None and self.all_state_public:
            raise ValueError('pass_and_play_handoff is only for games with hidden state')
        return self

    @model_validator(mode='after')
    def _normalize_presentation(self):
        if self.declarative_ui is None:
            raise ValueError('declarative_ui is required; HTML games are read-only')
        from game_platform.declarative_ui import (
            validate_spec, client_document, accepted_platform_host,
        )
        validate_spec(self.declarative_ui)
        generated = client_document(self.declarative_ui)
        if self.client_code is not None and not accepted_platform_host(self.declarative_ui, self.client_code):
            raise ValueError('declarative games must omit client_code; the platform generates it')
        if self.client_code is None:
            self.client_code = generated
        return self

    def game_schemas(self):
        return {key: self.unit_tests[key + "_schema"] for key in ("state", "move", "view")}

    def game_rules(self):
        return GameRules(allowed_player_counts=tuple(self.allowed_player_counts),
                         allows_leave_mid_match=self.allows_leave_mid_match,
                         allows_join_mid_match=self.allows_join_mid_match,
                         supported_match_kinds=(tuple(self.supported_match_kinds)
                                                if self.supported_match_kinds is not None else None))


class GameSubmission(GameImport):
    category: GameCategoryId = Field(
        description="Portal category ID from GET /v2/games/carousels. New Games and Popular Games are automatic.")
    popularity_score: PopularityScore


class _PartialGame(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, json_schema_extra={
        'examples': [{'name': 'Updated game'}]})

    @model_validator(mode='after')
    def _reject_nulls(self):
        for field in sorted(self.model_fields_set):
            if getattr(self, field) is None:
                raise ValueError(f'{field} cannot be null; omit it to keep its value')
        return self


# Share the import field constraints without inheriting validators that require
# a complete new package. The game ID comes from the PATCH path.
_update_fields = {}
for _name, _field in GameImport.model_fields.items():
    if _name == "game_code":
        continue
    _info = copy.deepcopy(_field)
    _info.default_factory = None
    _info.default = None
    _update_fields[_name] = (_field.annotation | None, _info)
_update_fields['cover'] = (dict | None, Field(
    default=None, description='Replace just the first image. Omit images when using cover.'))
GameUpdate = create_model('GameUpdate', __base__=_PartialGame, **_update_fields)

LOGIC_FIELDS = frozenset({'server_code', 'unit_tests', 'allowed_player_counts',
                          'allows_leave_mid_match', 'allows_join_mid_match', 'supported_match_kinds'})
PRESENTATION_FIELDS = frozenset({'declarative_ui', 'client_code'})
BROWSER_AUDIT_FIELDS = LOGIC_FIELDS | PRESENTATION_FIELDS
METADATA_FIELDS = frozenset({'alternative_names', 'hidden_alternative_names', 'category',
                             'popularity_score', 'pass_and_play_handoff', 'match_display'})


def merge_update(game, patch, *, preserve_translations=False):
    """Merge validated supplied fields with a detached copy of the stored version.

    Retained artifacts were validated when published; do not run complete-import
    validators on them for an unrelated metadata edit (including older packages).
    """
    package = copy.deepcopy(game.import_package or {})
    translations = package.get('translations', {})
    language = package.get('language')
    if language is None:
        language = next((locale for locale, item in translations.items()
                         if item.get('display_name') == game.name
                         and item.get('short_description') == game.description
                         and item.get('game_logic_rules') == package.get('rules_text')), 'en')
    values = dict(
        name=game.name, description=game.description,
        alternative_names=list(game.alternative_names),
        hidden_alternative_names=list(game.hidden_alternative_names),
        category=game.category,
        popularity_score=game.popularity_score,
        match_display=game.match_display,
        allowed_player_counts=list(game.rules.allowed_player_counts),
        supported_match_kinds=(list(game.rules.supported_match_kinds)
                               if game.rules.supported_match_kinds is not None else None),
        allows_leave_mid_match=game.rules.allows_leave_mid_match,
        allows_join_mid_match=game.rules.allows_join_mid_match,
        all_state_public=game.all_state_public,
        pass_and_play_handoff=game.pass_and_play_handoff,
        client_code=game.code, server_code=game.server_code,
        declarative_ui=package.get('declarative_ui'), language=language,
        rules=package.get('rules_text', ''), ui_instructions=package.get('ui_text', ''),
        interactive_tutorial=(InteractiveTutorial.model_validate(package['interactive_tutorial'])
                              if package.get('interactive_tutorial') else None),
        tutorial=package.get('tutorial', {}), images=package.get('images', []),
        walkthrough=(Walkthrough.model_validate(package['walkthrough'])
                     if package.get('walkthrough') is not None else None),
        unit_tests=package.get('unit_tests', {}),
        translations={locale: GameTranslation.model_construct(**item)
                      for locale, item in translations.items() if locale != language},
        game_id=game.id, puzzles=None,
    )
    supplied = patch.model_dump(exclude_unset=True)
    if 'match_display' in supplied and patch.match_display is not None:
        supplied['match_display'] = patch.match_display.to_storage()
    if 'walkthrough' in supplied and patch.walkthrough is not None:
        # A full candidate can omit the null move on a narration-only step.
        # Compare both walkthroughs with their defaults restored.
        supplied['walkthrough'] = patch.walkthrough.model_dump()
    if 'cover' in supplied:
        if 'images' in supplied:
            raise InvalidRequestError('Supply either cover or images')
        if not values['images']:
            raise InvalidRequestError('Supply images to add a cover and supporting images')
        supplied['images'] = [supplied.pop('cover'), *values['images'][1:]]
    if 'interactive_tutorial' in supplied:
        supplied['interactive_tutorial'] = patch.interactive_tutorial
    current = dict(values)
    current['translations'] = {locale: item.model_dump()
                               for locale, item in values['translations'].items()}
    if values['walkthrough'] is not None:
        current['walkthrough'] = values['walkthrough'].model_dump()
    changed = {name for name, value in supplied.items()
               if name != 'game_id'
               and value != current[name]}
    values.update(supplied)
    if values['all_state_public'] and 'pass_and_play_handoff' not in supplied:
        values['pass_and_play_handoff'] = None
    if 'translations' in supplied:
        values['translations'] = patch.translations
    if 'puzzles' in supplied:
        values['puzzles'] = patch.puzzles
    if 'walkthrough' in supplied:
        values['walkthrough'] = patch.walkthrough
    if values["match_display"] is not None:
        values["match_display"] = MatchDisplay.model_validate(values["match_display"])
    body = GameImport.model_construct(**values)
    body._check_pass_and_play_handoff()
    if changed & {'allowed_player_counts', 'supported_match_kinds'}:
        if body.supported_match_kinds is not None:
            body._unique_match_kinds(body.supported_match_kinds)
        body._check_match_kinds()
    # The isolated reviewer explicitly evaluates the retained translations
    # against the edit. An unchanged translation must survive a source typo fix.
    if 'translations' not in changed and not preserve_translations:
        # A changed source text invalidates its old translation. Fall back to
        # that new source until the author supplies replacement translations.
        for source, translated in (
            ('name', 'display_name'), ('description', 'short_description'),
            ('rules', 'game_logic_rules'), ('ui_instructions', 'game_ui_rules'),
        ):
            if source in changed:
                for item in body.translations.values():
                    setattr(item, translated, getattr(body, source))
    if changed & PRESENTATION_FIELDS:
        # Regenerate the compatibility host whenever its portable spec changes.
        # A supplied host must correspond to the resulting spec.
        if 'declarative_ui' in changed and 'client_code' not in patch.model_fields_set:
            body.client_code = None
        body._normalize_presentation()
    if body.all_state_public and changed & {'all_state_public', 'server_code'} and 'unit_tests' not in changed:
        schemas = game.game_schemas or {}
        if schemas.get('view') != schemas.get('state'):
            raise InvalidRequestError('Public rules state uses the same schema for state and view')
    if body.language not in LANGUAGES:
        raise InvalidRequestError(f'Unsupported language: {body.language!r}')
    return body, changed


def _validate_translations(body, table, tutorial_vocab):
    """The caller-supplied translations must cover the game's own strings exactly and
    keep every placeholder, so the published game is translated in every language
    from the first request. Returns the package's translations dict, including the
    source language synthesized from the game's own texts."""
    from game_platform import translation as translation_module
    from game_platform.game_tutorial import validate_translations
    translations = {}
    for locale, translation in body.translations.items():
        try:
            validate_translations(table, translation.client_strings)
            validate_translations({s: s for s in tutorial_vocab}, translation.tutorial_strings)
        except ValueError as exc:
            raise InvalidRequestError(f'Translation for {locale} is incomplete: {exc}') from exc
        for field, source in (('display_name', body.name), ('short_description', body.description),
                              ('game_logic_rules', body.rules), ('game_ui_rules', body.ui_instructions)):
            value = getattr(translation, field)
            if translation_module.placeholders_of(value) != translation_module.placeholders_of(source):
                raise InvalidRequestError(f'Translation for {locale} changed placeholders in {field}')
        translations[locale] = translation.model_dump()
    translations[body.language] = {
        'display_name': body.name,
        'short_description': body.description,
        'game_logic_rules': body.rules,
        'game_ui_rules': body.ui_instructions,
        'tutorial_strings': {s: s for s in tutorial_vocab},
        'client_strings': dict(table),
    }
    return translations


def stored_package(body, translations, *, public_rules_state):
    package = {
        'language': body.language,
        'translations': translations,
        'rules_text': body.rules,
        'ui_text': body.ui_instructions,
        'tutorial': body.tutorial,
        'images': body.images,
        'unit_tests': body.unit_tests,
    }
    if body.interactive_tutorial is not None:
        package['interactive_tutorial'] = body.interactive_tutorial.model_dump(exclude_defaults=True)
    if body.walkthrough is not None:
        package['walkthrough'] = body.walkthrough.model_dump()
    if public_rules_state:
        package['public_rules_state'] = True
    if body.declarative_ui is not None:
        package['declarative_ui'] = body.declarative_ui
    return package


class PackageSizeError(InvalidRequestError):
    pass


def check_package_size(package):
    size = len(to_json(package))
    if size > MAX_PACKAGE_BYTES:
        fields = ", ".join(f"{name}: {len(to_json(value))} bytes" for name, value in package.items())
        raise PackageSizeError(f'Combined metadata and images exceed {MAX_PACKAGE_BYTES} bytes '
                               f'({size} bytes). Field sizes: {fields}.')


def preflight_creation_size(body):
    """Measure the translated package before the import worker normalizes artifacts."""
    from game_platform.game_text import extract_strings
    from game_platform.game_tutorial import vocabulary

    captions = vocabulary(body.tutorial['html'])
    if body.walkthrough is not None:
        for step in body.walkthrough.steps:
            if step.text and step.text not in captions:
                captions.append(step.text)
    translations = _validate_translations(body, extract_strings(body.client_code) or {}, captions)
    check_package_size(stored_package(body, translations, public_rules_state=body.all_state_public))


def prepare(body, *, changed_fields=None, build_regressions=None):
    """Validate without writes. Run in a killable process, including user schemas."""
    creating = changed_fields is None
    changed = set(GameImport.model_fields) if creating else set(changed_fields)
    if body.interactive_tutorial and changed & {'interactive_tutorial', 'walkthrough'}:
        try:
            body.interactive_tutorial.check_examples(body.walkthrough)
            if 'interactive_tutorial' in changed:
                body.interactive_tutorial.check_scenes()
        except ValueError as exc:
            raise InvalidRequestError(str(exc)) from exc
    check_visibility = creating or bool(changed & (LOGIC_FIELDS | PRESENTATION_FIELDS | {'all_state_public'}))
    public_rules_state = check_visibility and body.all_state_public
    if public_rules_state:
        if body.unit_tests.get('view_schema') != body.unit_tests.get('state_schema'):
            raise InvalidRequestError('Public rules state uses the same schema for state and view')
        try:
            verify_public_view(body.server_code)
        except GameLogicError as exc:
            raise InvalidRequestError(str(exc)) from exc

    for code in (body.client_code, body.server_code):
        if len(code.encode('utf-8')) > MAX_CODE_BYTES:
            raise InvalidRequestError('Each code field must be at most 200000 UTF-8 bytes')
    values = {
        'understanding': {'text': body.rules, 'questions': []},
        'identity': {'display_name': body.name, 'short_description': body.description},
        'logic': {'text': body.rules, 'allowed_player_counts': body.allowed_player_counts,
                  'allows_leave_mid_match': body.allows_leave_mid_match,
                  'allows_join_mid_match': body.allows_join_mid_match},
        'ui': {'text': body.ui_instructions}, 'tutorial': body.tutorial,
        'images': {'images': body.images}, 'tests': body.unit_tests,
    }
    artifact_fields = {
        'understanding': {'rules'}, 'identity': {'name', 'description'},
        'logic': {'rules', 'allowed_player_counts', 'allows_leave_mid_match', 'allows_join_mid_match'},
        'ui': {'ui_instructions'}, 'tutorial': {'tutorial'}, 'images': {'images'},
        'tests': {'unit_tests'},
    }
    for step, value in values.items():
        if not changed & artifact_fields[step]:
            continue
        try:
            if step == 'identity' and not creating:
                # Older published games may have an empty description. A name
                # edit validates the name without revalidating retained text.
                for field in ('name', 'description'):
                    if field in changed:
                        text(getattr(body, field), field)
            else:
                validate_artifact(step, value)
        except Exception as exc:
            # The shared validator can embed user schema values in its message.
            # Identify the failing artifact without reflecting that content.
            raise InvalidRequestError(f'Invalid {step} artifact; see the game artifact contract') from exc
    # The translations are trusted as supplied (they are checked structurally here,
    # not machine-translated), and they count toward the package size limit below.
    from game_platform.game_tutorial import vocabulary
    from game_platform.game_text import StringsError, extract_strings
    translation_fields = {'translations', 'declarative_ui', 'client_code', 'tutorial', 'language', 'walkthrough'}
    if creating or changed & translation_fields:
        body._translations_cover_every_other_language()
        try:
            table = extract_strings(body.client_code)
        except StringsError as exc:
            raise InvalidRequestError(str(exc)) from exc
        if table is None:
            raise InvalidRequestError('Game is missing its translation string table')
        # Walkthrough blurbs localize through the same tutorial_strings table
        # as the tutorial page, so they join the tutorial vocabulary: every
        # supplied translation must cover them exactly, and the synthesized
        # source-language entry maps each blurb to itself.
        tutorial_vocab = vocabulary(body.tutorial['html'])
        if body.walkthrough is not None:
            for step in body.walkthrough.steps:
                if step.text and step.text not in tutorial_vocab:
                    tutorial_vocab.append(step.text)
        translations = _validate_translations(body, table, tutorial_vocab)
    else:
        translations = {locale: item.model_dump() for locale, item in body.translations.items()}
        # Retain supplied translations without making unrelated edits depend on
        # the tutorial or client runtime. The source texts follow the new values.
        if translations:
            from game_platform import translation as translation_module
            for source_field, target_field in (
                ('name', 'display_name'), ('description', 'short_description'),
                ('rules', 'game_logic_rules'), ('ui_instructions', 'game_ui_rules'),
            ):
                if source_field in changed:
                    for item in translations.values():
                        if translation_module.placeholders_of(item[target_field]) != translation_module.placeholders_of(getattr(body, source_field)):
                            raise InvalidRequestError(f'Translations must keep placeholders in {source_field}')
            source_vocab = vocabulary(body.tutorial.get('html', ''))
            if body.walkthrough is not None:
                for step in body.walkthrough.steps:
                    if step.text and step.text not in source_vocab:
                        source_vocab.append(step.text)
            translations[body.language] = {
                'display_name': body.name, 'short_description': body.description,
                'game_logic_rules': body.rules, 'game_ui_rules': body.ui_instructions,
                'tutorial_strings': {s: s for s in source_vocab},
                'client_strings': extract_strings(body.client_code) or {},
            }
    if body.declarative_ui is not None:
        from game_platform.declarative_ui import verify_example_presentations
        if creating or changed & (PRESENTATION_FIELDS | {'unit_tests'}):
            try:
                verify_example_presentations(body.declarative_ui, body.unit_tests['cases'])
            except ValueError as exc:
                raise InvalidRequestError(str(exc)) from exc
    package = stored_package(body, translations, public_rules_state=public_rules_state)
    for image in [*body.images, *(i for case in body.unit_tests.get('cases', []) for i in case.get('images', []))]:
        if len(image['svg'].encode('utf-8')) > MAX_IMAGE_BYTES:
            raise InvalidRequestError('Each SVG must be at most 120000 UTF-8 bytes')
    check_package_size(package)
    stored_content = {'import_package': package,
                      'game_schemas': body.game_schemas() if body.unit_tests else None,
                      'code': body.client_code, 'server_code': body.server_code,
                      'name': body.name, 'description': body.description}
    if len(to_json(stored_content)) > MAX_BODY_BYTES:
        raise InvalidRequestError('Stored game package exceeds 900000 bytes; reduce code or schemas')
    from game_platform.game_checks import run_checks
    # Every test case's roster must be a seat count the rules allow; a
    # human plus a computer is two seats, so a one-seat roster can never
    # take turns correctly.
    if creating or changed & LOGIC_FIELDS:
        validate_test_rosters(body.allowed_player_counts, body.unit_tests)
    selected = set()
    if creating or changed & LOGIC_FIELDS:
        selected.update({'approved_examples', 'settlement_probes', 'move_agreement', 'random_walks'})
    if creating or changed & (PRESENTATION_FIELDS | {'server_code'}):
        selected.add('localization')
    from game_platform.game_checks import CHECKS
    checks = run_checks(body.client_code, body.server_code,
                       {**values, 'public_rules_state': public_rules_state,
                        'build_regressions': build_regressions}, body.game_rules(),
                       skip={name for name, _ in CHECKS} - selected) if selected else {}
    failed = [name for name, result in checks.items() if not result['passed']]
    if failed:
        # Say exactly what failed and how to reproduce it, not just which
        # check: the game is not inserted, and the author needs the seed,
        # the ctx, the arguments, the result and the cost to fix it.
        detail_lines = []
        for name in failed:
            detail_lines.append(f"[{name}]")
            detail_lines.append(str(checks[name]['details']))
        raise InvalidRequestError(
            'Game verification failed:\n' + '\n'.join(detail_lines)
        )
    if body.walkthrough is not None and (creating or changed & (LOGIC_FIELDS | {'walkthrough', 'all_state_public'})):
        # A walkthrough is a promise about real play: replay its script
        # against the game's own rules before the game can be published.
        from game_platform.game_walkthrough import replay_walkthrough
        problems = replay_walkthrough(body.server_code, body.game_schemas(),
                                      body.walkthrough.model_dump(),
                                      body.allowed_player_counts, all_state_public=body.all_state_public)
        if problems:
            raise InvalidRequestError(
                'Walkthrough validation failed:\n' + '\n'.join(problems))
    # Positions are bound to the final game ID and version only at commit.
    # They never become part of the public game or client bundle.
    if body.puzzles or ((creating and not body.game_id) or (not creating and 'server_code' in changed)):
        positions = puzzle_submission.prepare(body)
        if positions:
            package['_puzzles'] = positions
    # No approval digests, build status or publication claims are trusted.
    return package


def verify_submission(body, *, changed_fields=None, capture_regressions=False):
    from game_platform.game_builder_worker import environment
    submission = body.model_dump_json() if changed_fields is None else json.dumps({
        'body': body.model_dump(), 'changed_fields': sorted(changed_fields)})
    command = [sys.executable, '-m', 'game_platform.agent_import']
    if capture_regressions:
        command.append('--build-regressions')
    try:
        result = subprocess.run(command,
                                **({"env": environment()} if capture_regressions else {}),
                                input=submission, text=True,
                                capture_output=True, timeout=200, check=False)
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(422, 'Game validation exceeded the 200 second limit') from exc
    if result.returncode:
        raise HTTPException(422, 'Game validation failed; check schemas, images and code')
    response = json.loads(result.stdout)
    if 'error' in response:
        if capture_regressions and response.get('regressions'):
            raise HTTPException(422, {'error': response['error'][:16000],
                                      'regressions': response['regressions']})
        raise HTTPException(422, response['error'])
    return response['package']


def _request_schema(model):
    """Inline model-local definitions inside a manually parsed OpenAPI body."""
    schema = model.model_json_schema()
    definitions = schema.pop('$defs', {})

    def inline(value):
        if isinstance(value, dict):
            ref = value.get('$ref', '')
            if ref.startswith('#/$defs/'):
                return inline({**definitions[ref.removeprefix('#/$defs/')],
                               **{key: item for key, item in value.items() if key != '$ref'}})
            return {key: inline(item) for key, item in value.items()}
        if isinstance(value, list):
            return [inline(item) for item in value]
        return value

    return inline(schema)


def game_edit_target(platform, game_id):
    target = platform.find_game_by_id(game_id)
    if target is None:
        raise HTTPException(404, 'game not found')
    return target


def _publish(platform, package, positions, **fields):
    with platform._lock:
        game = platform.import_agent_game(import_package=package, **fields)
        if positions:
            puzzle_library.publish_submission(platform, game, positions)
        return GameOut.of(game)


def publish_new_game(platform, body, package=None):
    if package is None:
        package = verify_submission(body)
    package = dict(package)
    positions = package.pop('_puzzles', None)
    return _publish(platform, package, positions,
        name=body.name, game_code=body.game_code,
        description=body.description, rules=body.game_rules(),
        alternative_names=tuple(body.alternative_names),
        hidden_alternative_names=tuple(body.hidden_alternative_names),
        category=body.category,
        popularity_score=body.popularity_score,
        match_display=body.match_display.to_storage() if body.match_display else None,
        all_state_public=body.all_state_public,
        pass_and_play_handoff=body.pass_and_play_handoff,
        code=body.client_code, server_code=body.server_code,
        game_schemas=body.game_schemas())


def publish_game_update(platform, target, body, changed, verified):
    game_id = target.id
    package = without_game_credentials(copy.deepcopy(target.import_package or {}))
    schemas = body.game_schemas() if changed & LOGIC_FIELDS else target.game_schemas
    if 'interactive_tutorial' in changed and body.interactive_tutorial is not None:
        package['interactive_tutorial'] = body.interactive_tutorial.model_dump(exclude_defaults=True)
    # Keep all unrelated stored fields byte-for-byte on a lesson-only patch.
    # The verifier also reconstructs older translation and walkthrough defaults.
    if verified is not None and changed != {'interactive_tutorial'}:
        if verified.get('public_rules_state'):
            package['public_rules_state'] = True
        elif not body.all_state_public:
            package.pop('public_rules_state', None)
        for key, field in {
            'language': 'language', 'translations': 'translations', 'rules_text': 'rules',
            'ui_text': 'ui_instructions', 'tutorial': 'tutorial', 'images': 'images',
            'unit_tests': 'unit_tests', 'declarative_ui': 'declarative_ui',
            'walkthrough': 'walkthrough',
        }.items():
            if key in package or field in changed:
                package[key] = verified[key]
        # Older complete imports did not store their source language explicitly.
        if package.get('translations'):
            package['language'] = body.language
    if verified is not None or 'interactive_tutorial' in changed:
        if len(to_json(package)) > MAX_PACKAGE_BYTES:
            raise HTTPException(422, 'Combined metadata and images exceed 400000 bytes')
        stored_content = {'import_package': package, 'game_schemas': schemas,
                          'code': body.client_code, 'server_code': body.server_code,
                          'name': body.name, 'description': body.description,
                          'alternative_names': body.alternative_names,
                          'hidden_alternative_names': body.hidden_alternative_names}
        if len(to_json(stored_content)) > MAX_BODY_BYTES:
            raise HTTPException(422, 'Stored game package exceeds 900000 bytes; reduce code or schemas')
    # Authored translations stay inside the capability-protected package.
    # Global reviewed translation memory belongs to administrators.
    return _publish(platform, package, (verified or {}).get('_puzzles'),
        name=body.name, description=body.description,
        alternative_names=tuple(body.alternative_names),
        hidden_alternative_names=tuple(body.hidden_alternative_names),
        category=body.category,
        popularity_score=body.popularity_score,
        match_display=body.match_display.to_storage() if body.match_display else None,
        all_state_public=body.all_state_public,
        pass_and_play_handoff=body.pass_and_play_handoff,
        rules=body.game_rules(), code=body.client_code, server_code=body.server_code,
        game_schemas=schemas, existing_game_id=game_id, _expected_game=target)


def make_router(platform_dependency, require_local):
    router = APIRouter()

    def validation_slot(request: Request, local=Depends(require_local)):
        with acquire_game_validation(request):
            yield

    async def read_upload(request, model):
        if request.headers.get('content-type', '').split(';')[0].lower() != 'application/json':
            raise HTTPException(415, 'Use application/json')
        if request.headers.get('content-encoding', 'identity').lower() != 'identity':
            raise HTTPException(415, 'Compressed request bodies are not supported')
        length = request.headers.get('content-length')
        if length is not None:
            try:
                declared_length = int(length)
            except ValueError as exc:
                raise HTTPException(400, 'Invalid Content-Length') from exc
            if declared_length < 0:
                raise HTTPException(400, 'Invalid Content-Length')
            if declared_length > MAX_BODY_BYTES:
                raise HTTPException(413, 'Request exceeds 900000 bytes')
        data = bytearray()
        try:
            async with asyncio.timeout(UPLOAD_TIMEOUT_SECONDS):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > MAX_BODY_BYTES:
                        raise HTTPException(413, 'Request exceeds 900000 bytes')
                    data.extend(chunk)
        except TimeoutError as exc:
            raise HTTPException(408, 'Upload exceeded the 15 second limit') from exc
        try:
            return model.model_validate_json(data)
        except ValidationError as exc:
            raise HTTPException(422, [{'loc': ['body', *e['loc']], 'msg': e['msg'], 'type': e['type']}
                                      for e in exc.errors(include_input=False, include_context=False)]) from exc

    @router.post('/games/declarative', status_code=201, response_model=GameOut,
                 summary='Create a portable declarative game over loopback',
                 openapi_extra={'requestBody': {'required': True, 'content': {
                     'application/json': {'schema': _request_schema(GameSubmission)}}}})
    @router.post('/games', status_code=201, response_model=GameOut,
                 summary='Create a published game over loopback',
                 openapi_extra={'requestBody': {'required': True, 'content': {
                     'application/json': {'schema': _request_schema(GameSubmission)}}}})
    async def import_game(request: Request, platform=Depends(platform_dependency),
                          slot=Depends(validation_slot)):
        body = await read_upload(request, GameSubmission)
        if body.game_id is not None:
            raise HTTPException(422, 'To update an existing game, use PATCH /games/{game_id}')
        from game_platform import game_traces
        try:
            await run_in_threadpool(game_traces.assert_complete, platform, body)
        except InvalidRequestError as exc:
            raise HTTPException(422, str(exc)) from exc
        await run_in_threadpool(platform._store.ensure_game_codes)
        return await run_in_threadpool(publish_new_game, platform, body)

    @router.post('/game-test/browser-audit/edits/{game_id}', status_code=202,
                 summary='Validate and queue the merged candidate for a gameplay edit',
                 openapi_extra={'requestBody': {'required': True, 'content': {
                     'application/json': {'schema': _request_schema(GameUpdate)}}}})
    async def prepare_edit(request: Request, game_id: str, platform=Depends(platform_dependency),
                           slot=Depends(validation_slot)):
        from game_platform import game_browser_audit, game_traces

        if not request.app.state.browser_audit_enabled or not game_traces.traces_supported(platform._store):
            raise HTTPException(404, 'Browser audit is disabled')
        body, changed, target = await edit_candidate(request, platform, game_id)
        if not changed & BROWSER_AUDIT_FIELDS:
            return {'browser_audit': {'state': 'not_required'}}
        current = await run_in_threadpool(game_browser_audit.status_for, platform._store, body,
                                          game_id=game_id, version=target.version + 1)
        if current['state'] in {'pending', 'passed'}:
            return {'browser_audit': current}
        verified = await run_in_threadpool(verify_submission, body, changed_fields=changed)
        row = await run_in_threadpool(game_traces.record_submission, platform._store,
                                      game_name=body.name,
                                      body_dict=body.model_dump(), browser_version=target.version + 1,
                                      public_rules_state=verified.get('public_rules_state', False),
                                      runtime_schemas=None if changed & LOGIC_FIELDS else target.game_schemas)
        return {'submission_id': row['id'], 'browser_audit': {'state': 'pending'}}

    async def edit_candidate(request, platform, game_id, *, expected_base=None):
        patch = await read_upload(request, GameUpdate)
        if patch.game_id is not None and patch.game_id != game_id:
            raise HTTPException(422, 'game_id must match the PATCH path')
        target = await run_in_threadpool(game_edit_target, platform, game_id)
        if expected_base is not None and (target.version, target.updated_at) != expected_base:
            raise HTTPException(409, 'The game has changed since the expected base revision')
        try:
            body, changed = await run_in_threadpool(merge_update, target, patch)
        except (InvalidRequestError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return body, changed, target

    @router.post('/game-test/edits/{game_id}', status_code=201,
                 summary='Stage the merged package for deferred game edit verification',
                 openapi_extra={'requestBody': {'required': True, 'content': {
                     'application/json': {'schema': _request_schema(GameUpdate)}}}})
    async def stage_edit(request: Request, game_id: str,
                         base_version: Annotated[int | None, Query(ge=1)] = None,
                         base_updated_at: str | None = None, platform=Depends(platform_dependency),
                         slot=Depends(validation_slot)):
        from game_platform import game_traces

        if (base_version is None) != (base_updated_at is None):
            raise HTTPException(422, 'Supply both base_version and base_updated_at')
        expected_base = None
        if base_updated_at is not None:
            try:
                timestamp = datetime.fromisoformat(base_updated_at)
                if timestamp.utcoffset() is None:
                    raise ValueError('Missing UTC offset')
            except ValueError as exc:
                raise HTTPException(422, 'base_updated_at must be an ISO 8601 timestamp with a UTC offset') from exc
            expected_base = (base_version, timestamp)
        store = platform._store
        if not game_traces.traces_supported(store):
            raise HTTPException(501, 'Game test traces require the Firestore query store')
        merged, changed, target = await edit_candidate(request, platform, game_id, expected_base=expected_base)
        if not changed:
            raise HTTPException(422, 'The edit contains no changes')
        try:
            candidate = await run_in_threadpool(GameImport.model_validate, merged.model_dump())
        except ValidationError as exc:
            raise HTTPException(422, [{'loc': ['candidate', *e['loc']], 'msg': e['msg'], 'type': e['type']}
                                      for e in exc.errors(include_input=False, include_context=False)]) from exc
        verified = await run_in_threadpool(verify_submission, candidate)
        row = await run_in_threadpool(
            game_traces.record_submission, store, game_name=candidate.name, body_dict=candidate.model_dump(),
            public_rules_state=verified.get('public_rules_state', False), ui_required=True,
            defer_publication=True, target_revision=[target.version, target.updated_at.isoformat()],
        )
        return {'submission_id': row['id'], 'inputs_hash': row['inputs_hash'],
                'created_at': row['created_at'].isoformat()}

    @router.patch('/games/{game_id}', response_model=GameOut,
                  summary='Update only supplied game fields over loopback',
                  openapi_extra={'requestBody': {'required': True, 'content': {
                      'application/json': {'schema': _request_schema(GameUpdate)}}}})
    async def update_game(request: Request, game_id: str, platform=Depends(platform_dependency),
                          slot=Depends(validation_slot)):
        from game_platform import game_traces

        body, changed, target = await edit_candidate(request, platform, game_id)
        try:
            if not changed:
                return GameOut.of(target)
            if changed & PRESENTATION_FIELDS:
                await run_in_threadpool(game_traces.assert_complete, platform, body)
            # These metadata fields do not modify any verified artifacts.
            verified = None
            lesson = body.interactive_tutorial
            if changed == {'interactive_tutorial'} and lesson and not lesson.steps and not lesson.translations:
                # A list of pointers to already validated moves contains no new code or scenes.
                lesson.check_examples(body.walkthrough)
            elif changed - METADATA_FIELDS:
                verified = await run_in_threadpool(verify_submission, body, changed_fields=changed)
        except (InvalidRequestError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return await run_in_threadpool(publish_game_update, platform, target, body, changed, verified)

    public_schema = _request_schema(GameSubmission)

    @router.get('/games/schema')
    def schema():
        return public_schema

    return router



if __name__ == '__main__':
    # Only a deferred Build request needs repair evidence. This switch is
    # outside the game package so no authored field can turn it on.
    regressions = [] if '--build-regressions' in sys.argv[1:] else None
    if regressions is not None:
        from game_platform.game_builder_worker import restrict
        restrict(cpu_seconds=190)
    try:
        # Update envelopes are created by the server after bounded PATCH parsing.
        # Merging can expand a small PATCH beyond its upload size, so bound this
        # internal representation separately from external request bodies.
        submission = json.loads(sys.stdin.buffer.read(4 * MAX_BODY_BYTES + 1))
        if 'body' in submission:
            values = submission['body']
            values['translations'] = {locale: GameTranslation.model_construct(**item)
                                      for locale, item in values['translations'].items()}
            if values.get('puzzles') is not None:
                values['puzzles'] = [puzzle_submission.PuzzleEntry.model_validate(p) for p in values['puzzles']]
            if values.get('interactive_tutorial') is not None:
                values['interactive_tutorial'] = InteractiveTutorial.model_validate(values['interactive_tutorial'])
            if values.get('walkthrough') is not None:
                values['walkthrough'] = Walkthrough.model_validate(values['walkthrough'])
            prepared = prepare(GameImport.model_construct(**values),
                               build_regressions=regressions,
                               changed_fields=set(submission['changed_fields']))
        else:
            prepared = prepare(GameImport.model_validate(submission), build_regressions=regressions)
        print(json.dumps({'package': prepared}))
    except InvalidRequestError as exc:
        print(json.dumps({'error': str(exc), **({'regressions': regressions} if regressions else {})}))
    except Exception:
        # Never echo submitted code, paths, credentials or internal exception details.
        print(json.dumps({'error': 'Invalid game artifacts or failed verification; check the game schemas, images and code against the game development guide'}))
