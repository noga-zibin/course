"""Request and response bodies of the HTTP API."""

import base64
import datetime as dt
import json
import re
from typing import Annotated, Final, Generic, Literal, TypeVar
from urllib.parse import parse_qs, urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    StrictBool,
    field_validator,
    model_validator,
)
from jsonschema.exceptions import SchemaError
from game_platform.game_catalog import (
    public_game_aliases, public_game_lesson, public_game_strings, public_game_text, public_game_translation,
)
from game_platform.game_codes import is_valid_game_code
from game_platform.game_schemas import compile_game_schemas
from game_platform.match_timing import MatchTiming

from game_platform.models import (
    MAX_PLAYERS,
    MIN_PLAYERS,
    PHONE_IDENTIFIER,
    EndReason,
    Game,
    GameTestSeeds,
    GameVersionError,
    Invite,
    InviteAcceptance,
    LinkedAccount,
    Match,
    MatchKind,
    MatchReaction,
    Feedback,
    MatchStatus,
    Move,
    Seat,
    SeatKind,
    Translation,
    User,
    UserNotification,
    WebPushSubscription,
)
from game_platform.cosmetics import (
    catalog as current_cosmetics,
    Cosmetic,
    display_picture,
    public_appearance,
)
from game_platform.i18n import LOCALE_CODES, Locale, get_locale, normalize_locale
from game_platform.service import GameStrings, TranslationBundle
from game_platform.user_entity_index import MatchRow

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
PlayerCount = Annotated[int, Field(ge=MIN_PLAYERS, le=MAX_PLAYERS)]


_PageItem = TypeVar("_PageItem")


class CursorPageOut(BaseModel, Generic[_PageItem]):
    """A bounded page, serialized with its items by Pydantic's native encoder."""

    items: list[_PageItem]
    next_cursor: str | None


def _check_locale(tag: str) -> str:
    """A language tag such as "es" or "pt-BR" becomes its supported language code; the
    empty string means no language chosen."""
    if tag == "":
        return ""
    code = normalize_locale(tag)
    if code is None:
        raise ValueError(f"unsupported language; supported: {', '.join(LOCALE_CODES)}")
    return code


LocaleCode = Annotated[str, AfterValidator(_check_locale)]


def _check_player_counts(counts: list[int]) -> list[int]:
    if len(set(counts)) != len(counts):
        raise ValueError("must not contain duplicates")
    return sorted(counts)


PlayerCounts = Annotated[
    list[PlayerCount], Field(min_length=1), AfterValidator(_check_player_counts)
]


def _check_player_indices(indices: list[int]) -> list[int]:
    if len(set(indices)) != len(indices):
        raise ValueError("must not contain duplicates")
    return sorted(indices)


PlayerIndex = Annotated[int, Field(ge=0)]
# The seats that may move next: a non-empty set of player indices, in order.
PlayerIndices = Annotated[
    list[PlayerIndex], Field(min_length=1), AfterValidator(_check_player_indices)
]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GameSchemas(_Request):
    """Draft 2020-12 schemas for game-defined JSON values."""

    state: JsonValue
    move: JsonValue
    view: JsonValue

    @model_validator(mode="after")
    def _check_schemas(self) -> "GameSchemas":
        try:
            compile_game_schemas(self.model_dump())
        except (SchemaError, TypeError, ValueError) as error:
            raise ValueError(f"invalid game JSON Schema: {error}") from error
        return self


def _example(example: dict[str, JsonValue]) -> ConfigDict:
    """Attach an example body to the request schema."""
    return ConfigDict(json_schema_extra={"examples": [example]})


_TIC_TAC_TOE_BOARD: Final[list[JsonValue]] = [""] * 9


class UserCreate(_Request):
    model_config = _example({"display_name": "alice", "locale": "es"})

    display_name: Name
    # The user's preferred language (see GET /i18n/locales); responses to their requests
    # are in it unless a request says otherwise.
    locale: LocaleCode = ""
    # A shared match or lobby URL. The server derives its owner; personal
    # inviter IDs are never accepted. Unknown links do not block signup.
    invite_user_code: str | None = None
    invite_match_id: str | None = None
    invite_token: str | None = None


class UserUpdate(_Request):
    """Omitted fields are left unchanged. A [locale] of "" clears the preference."""

    model_config = _example({"display_name": "alice the great", "locale": "fr"})

    display_name: Name | None = None
    locale: LocaleCode | None = None
    # The portal theme key ("" for the default theme; see service.THEME_KEYS).
    theme: str | None = None
    picture_url: str | None = None
    notifications_enabled: StrictBool | None = None
    message_previews_enabled: StrictBool | None = None
    notification_prompt_seen: StrictBool | None = None
    snooze_notification_reminder: StrictBool | None = None

    @model_validator(mode="after")
    def _require_a_change(self) -> "UserUpdate":
        if not self.model_fields_set:
            raise ValueError("give at least one profile field")
        for field in sorted(self.model_fields_set):
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class PublicAppearance(BaseModel):
    picture_url: str = ""
    frame: str = ""
    name_color: str = ""
    name_effect: str = ""
    background: str = ""


class CurrentMatchOut(BaseModel):
    id: str
    game_name: str


class UserOut(PublicAppearance):
    account_type: Literal["regular", "club"]
    user_code: str = ""
    id: str
    display_name: str
    # The user's preferred language code; empty if they haven't chosen one.
    locale: str = ""
    # The user's chosen portal theme key; empty means the default theme.
    theme: str = ""
    # Set when this account was merged into another one; every use of it
    # resolves to the surviving user. (get_user/authenticate always return the
    # survivor, so this is None there.)
    replaced_by_user_id: str | None = None
    # Ids of every user this account replaced, oldest first. Empty for replaced
    # users.
    replaced_user_ids: list[str] = []
    created_at: dt.datetime | None = None
    updated_at: dt.datetime | None = None
    # The user's token wallet and legacy daily-grant date. Private: only in
    # responses about the caller's own account; None for other users.
    token_balance: int | None = None
    token_credit_total: int | None = None
    last_token_grant_day: str | None = None
    original_picture_url: str | None = None
    free_tokens_granted: int | None = None
    is_verified: bool | None = None
    notifications_enabled: bool | None = None
    message_previews_enabled: bool | None = None
    notification_prompt_seen: bool | None = None
    notification_reminder_after_ms: int | None = None
    # Deletion lifecycle is private, like the wallet and notification settings.
    deletion_requested_at: dt.datetime | None = None
    deletion_scheduled_at: dt.datetime | None = None
    deletion_started_at: dt.datetime | None = None

    @classmethod
    def of(cls, user: User, *, own: bool = False) -> "UserOut":
        return cls(
            id=user.id,
            account_type=user.account_type,
            user_code=user.user_code if own else "",
            notifications_enabled=user.notifications_enabled if own else None,
            message_previews_enabled=user.message_previews_enabled if own else None,
            notification_prompt_seen=user.notification_prompt_seen if own else None,
            notification_reminder_after_ms=user.notification_reminder_after_ms if own else None,
            deletion_requested_at=user.deletion_requested_at if own else None,
            deletion_scheduled_at=user.deletion_scheduled_at if own else None,
            deletion_started_at=user.deletion_started_at if own else None,
            display_name=user.display_name,
            **public_appearance(user),
            locale=user.locale if own else "",
            theme=user.theme if own else "",
            token_balance=user.token_balance if own else None,
            token_credit_total=user.token_credit_total if own else None,
            last_token_grant_day=user.last_token_grant_day if own else None,
            free_tokens_granted=(user.free_tokens_granted if user.free_tokens_granted is not None else 1000 if user.verified_login_bonus_granted else 0) if own else None,
            is_verified=bool(user.linked_accounts) if own else None,
            original_picture_url=user.picture_url if own else None,
            replaced_by_user_id=user.replaced_by_user_id if own else None,
            replaced_user_ids=list(user.replaced_user_ids) if own else [],
            created_at=user.created_at if own else None,
            updated_at=user.updated_at if own else None,
        )


class UserActivityOut(UserOut):
    showcased_badges: list[str] = []
    online: bool | None
    blocked_by_you: bool | None
    current_match: CurrentMatchOut | None


class DailySeedResultOut(BaseModel):
    """The caller's verified ranked result for a Daily Seed day."""

    kind: str
    margin: float | None = None
    moves: int
    rank: int | None = None
    prize_tokens: int = 0


class DailySeedStreakOut(BaseModel):
    current: int = 0
    best: int = 0


class DailySeedTodayOut(BaseModel):
    """Today's Daily Seed challenge (see daily_seed.py) and where the
    caller stands in it: status is "not_played", "started" (ranked attempt
    reserved), "rejected" (the result could not be verified), or "ranked"
    (a verified result is on the board)."""

    date: str
    game_id: str
    game_version: int
    game_name: str
    seed: int
    participants: int
    has_cover: bool
    reset_at: str
    prize_pool_tokens: int
    prizes: list[int]
    status: str
    attempt_match_id: str | None = None
    result: DailySeedResultOut | None = None
    streak: DailySeedStreakOut


class DailySeedStartOut(DailySeedTodayOut):
    """The caller's reserved challenge match: play a local computer match
    with this id, the day's seed as the practice seed and the pinned game
    version. [ranked] is False once the day's ranked attempt is used up —
    the match is then practice and is never scored."""

    match_id: str
    ranked: bool
    has_cloud_save: bool = False


class DailySeedEntryOut(PublicAppearance):
    is_friend: bool = False
    rank: int
    user_id: str
    display_name: str
    kind: str
    margin: float | None = None
    moves: int
    prize_tokens: int = 0
    is_caller: bool = False


class DailySeedLeaderboardOut(BaseModel):
    date: str
    game_id: str | None = None
    game_version: int | None = None
    game_name: str | None = None
    finalized: bool = False
    entries: list[DailySeedEntryOut] = []


class DeletionRequest(_Request):
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def _require_confirmation(cls, value):
        if type(value) is not bool or value is not True:
            raise ValueError("explicit confirmed:true is required")
        return value


class UserWithPasswordOut(UserOut):
    """Returned only to the owner on account creation or authentication."""

    # Send it as the X-User-Password header, along with X-User-Id.
    password: str
    linked_accounts: list["LinkedAccountOut"] = []

    @classmethod
    def of_user(cls, user: User) -> "UserWithPasswordOut":
        return cls(
            **UserOut.of(user, own=True).model_dump(),
            password=user.password,
            linked_accounts=[LinkedAccountOut.of(a) for a in user.linked_accounts],
        )


class CosmeticOut(BaseModel):
    id: str
    kind: str
    name: str
    price: int
    color: str
    picture: str
    rarity: str = ""

    @classmethod
    def of(cls, cosmetic: Cosmetic) -> "CosmeticOut":
        return cls(
            id=cosmetic.id,
            kind=cosmetic.kind,
            name=cosmetic.name,
            price=cosmetic.price,
            color=cosmetic.color,
            picture=cosmetic.picture,
            rarity=cosmetic.rarity,
        )


def cosmetics_catalog() -> list[CosmeticOut]:
    return [CosmeticOut.of(cosmetic) for cosmetic in current_cosmetics() if cosmetic.available]


class StoreLookRequest(_Request):
    cosmetic_ids: list[str] = Field(min_length=1, max_length=5)
    buy_missing: bool = False
    replace_equipped: bool = False


class StorePurchaseRequest(_Request):
    item_id: str
    idempotency_key: str = ""


class ShowcaseRequest(_Request):
    badges: list[str]


class PassClaimRequest(_Request):
    tier_id: str


class AvatarChoiceRequest(_Request):
    picture_url: str


class StoreOut(BaseModel):
    """The caller's token store: the balance and what they own and wear. The catalog
    itself is public (see cosmetics_catalog)."""

    token_balance: int
    owned_cosmetic_ids: list[str]
    equipped_cosmetic_ids: list[str]

    @classmethod
    def of(cls, user: User) -> "StoreOut":
        return cls(
            token_balance=user.token_balance,
            owned_cosmetic_ids=list(user.owned_cosmetic_ids),
            equipped_cosmetic_ids=list(user.equipped_cosmetic_ids),
        )


class LinkedAccountOut(BaseModel):
    """A login method linked to the caller's own account. Never exposed for other users."""

    kind: str
    identifier: str
    linked_at: dt.datetime
    google_email: str | None = None

    @classmethod
    def of(cls, account: LinkedAccount) -> "LinkedAccountOut":
        return cls(
            kind=account.kind,
            identifier=account.identifier,
            linked_at=account.linked_at,
        )


class AuthResponse(BaseModel):
    """The credential to use from now on: [user_id] as X-User-Id and [password] as
    X-User-Password. [merged_from_user_id] is set when this login merged another of
    the caller's accounts into this one."""

    user_id: str
    display_name: str
    email: str = ""
    picture_url: str = ""
    account_type: Literal["regular", "club"]
    password: str
    linked_accounts: list[LinkedAccountOut] = []
    verified_login_bonus_granted: bool = False
    free_tokens_granted: int = 0
    last_token_grant_day: str | None = None
    is_verified: bool = False
    merged_from_user_id: str | None = None
    tokens_credited: int = 0
    token_credit_total: int = 0

    @classmethod
    def of(cls, user: User, merged_from_user_id: str | None = None) -> "AuthResponse":
        return cls(
            user_id=user.id,
            account_type=user.account_type,
            display_name=user.display_name,
            email=user.email,
            picture_url=display_picture(user),
            password=user.password,
            linked_accounts=[LinkedAccountOut.of(a) for a in user.linked_accounts],
            verified_login_bonus_granted=user.verified_login_bonus_granted,
            free_tokens_granted=user.free_tokens_granted if user.free_tokens_granted is not None else 1000 if user.verified_login_bonus_granted else 0,
            last_token_grant_day=user.last_token_grant_day,
            is_verified=bool(user.linked_accounts),
            merged_from_user_id=merged_from_user_id,
            token_credit_total=user.token_credit_total,
        )


class GoogleLoginAttribution(_Request):
    # Shared match links can recruit new or existing accounts with no inviter.
    invite_user_code: str | None = None
    invite_match_id: str | None = None
    invite_token: str | None = None


class GoogleLogin(GoogleLoginAttribution):
    id_token: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class GoogleRedirectLogin(GoogleLoginAttribution):
    ticket: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]
    nonce: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]


class PhoneStart(_Request):
    model_config = _example({"phone_number": "+15551234567"})

    phone_number: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    delivery_method: Literal["sms", "call"] = "sms"


class EmailStart(_Request):
    model_config = _example({"email": "player@example.com"})

    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class VerificationStarted(BaseModel):
    verification_id: str
    # The code stops working this many seconds after it was sent.
    expires_in_seconds: int


class VerifyCode(_Request):
    model_config = _example({"verification_id": "<id>", "code": "123456"})

    verification_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    # The new account's display name, used only on first login with this credential.
    display_name: Name | None = None
    # Shared match links can recruit new or existing accounts with no inviter.
    invite_user_code: str | None = None
    invite_match_id: str | None = None
    invite_token: str | None = None


class MergeRequest(_Request):
    model_config = _example(
        {"into_user_id": "<user id>", "into_password": "<that user's password>"}
    )

    # The account that survives. Everything of the URL's user moves into it.
    into_user_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    # The surviving account's password (its X-User-Password), proving the caller
    # controls it too. Without it anyone could merge into any public user id.
    into_password: Annotated[str, StringConstraints(min_length=1)]


class AuthConfigOut(BaseModel):
    """Which login methods the website should offer. Public information."""

    google_client_id: str
    google_redirect_origins: list[str] = []
    phone_login_enabled: bool
    phone_call_enabled: bool = False
    email_login_enabled: bool
    # Names of the generic OAuth providers (oauth_providers.PROVIDERS) whose
    # client_id is configured. Unconfigured providers are never listed, so
    # the portal shows no dead login buttons.
    oauth_providers: list[str] = []


class MagicLinkStart(_Request):
    model_config = _example({"email": "player@example.com"})

    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class MagicLinkConsume(_Request):
    model_config = _example({"token": "<signed token from the emailed link>"})

    token: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    # The new account's display name, used only on first login with this address.
    display_name: Name | None = None
    invite_user_code: str | None = None
    invite_match_id: str | None = None
    invite_token: str | None = None


class MagicLinkStarted(BaseModel):
    # The link stops working this many seconds after it was sent.
    expires_in_seconds: int


# Web push


def _check_endpoint(url: str) -> str:
    """A push endpoint must be a real https URL (http only for local development)."""
    parsed = urlsplit(url)
    if parsed.scheme == "https" and parsed.hostname:
        return url
    if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1"):
        return url
    raise ValueError("endpoint must be an https URL")


def _decode_b64url(value: str, field: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except ValueError:
        raise ValueError(f"keys.{field} must be base64url") from None


def _check_p256dh(value: str) -> str:
    """The browser's P-256 public key: 65 bytes (uncompressed point), base64url."""
    if len(_decode_b64url(value, "p256dh")) != 65:
        raise ValueError("keys.p256dh must decode to 65 bytes")
    return value


def _check_auth_secret(value: str) -> str:
    """The subscription's auth secret (RFC 8291): at least 16 bytes, base64url."""
    if not 16 <= len(_decode_b64url(value, "auth")) <= 64:
        raise ValueError("keys.auth must decode to 16..64 bytes")
    return value


class CustomPushRequest(_Request):
    """An administrator's message to one player's registered devices."""

    user_id: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    url: Annotated[str, StringConstraints(min_length=1, max_length=1024)]

    @field_validator("url")
    @classmethod
    def _player_url(cls, value: str) -> str:
        # Browser URL parsing treats backslashes as slashes and strips some
        # control characters. Reject these before checking the path.
        if not value.startswith("/") or value.startswith("//") or re.search(r"[\\\x00-\x20\x7f]", value):
            raise ValueError("use a relative BuildPlay player URL beginning with one slash")
        url = urlsplit(value)
        portal = {"/", "/portal", "/portal/", "/static/portal.html", "/static/welcome.html",
                  "/static/app/", "/static/app/index.html"}
        code_page = re.fullmatch(r"/(tournament|community)/([^/]+)(?:/(10|[1-9]))?/?", url.path)
        is_game_code_page = (
            code_page is not None and (code_page[1] == "community" or code_page[3] is None)
            and is_valid_game_code(code_page[2])
        )
        is_player_page = re.fullmatch(
            r"/(?:match/[a-z]+|(?:i|invite|game)/[A-Za-z0-9_-]{1,128}|user/[a-z]{4,})/?",
            url.path,
        )
        if url.path not in portal and not is_player_page and not is_game_code_page:
            raise ValueError("use a BuildPlay player destination")
        forbidden = {"app-login", "link-email", "link-oauth", "incoming"}
        if forbidden.intersection(parse_qs(url.fragment, keep_blank_values=True) |
                                  parse_qs(url.query, keep_blank_values=True)):
            raise ValueError("account handoff and incoming share links cannot be sent as notifications")
        return value

    @model_validator(mode="after")
    def _payload_size(self) -> "CustomPushRequest":
        # Leave room for subscription, notification and transport metadata.
        payload = json.dumps(self.model_dump(), ensure_ascii=False).encode("utf-8")
        if len(payload) > 2500:
            raise ValueError("the push message payload is too large")
        return self


class CustomPushOut(BaseModel):
    notification_id: str


class PushSubscriptionKeys(_Request):
    model_config = _example(
        {
            "p256dh": "BOr1wEXAMPLEKEY",
            "auth": "k8J6EXAMPLEAUTH",
        }
    )

    p256dh: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=256),
        AfterValidator(_check_p256dh),
    ]
    auth: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=128),
        AfterValidator(_check_auth_secret),
    ]


class PushSubscribe(_Request):
    """The browser's PushSubscription (PushSubscription.toJSON()), keyed by endpoint."""

    model_config = _example(
        {
            "endpoint": "https://push.example.com/subscription/abc",
            "keys": {"p256dh": "BOr1wEXAMPLEKEY", "auth": "k8J6EXAMPLEAUTH"},
            "expiration_time": None,
        }
    )

    endpoint: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=2048),
        AfterValidator(_check_endpoint),
    ]
    keys: PushSubscriptionKeys
    # When the browser says the subscription lapses (PushSubscription.expirationTime);
    # null means it didn't say.
    expiration_time: dt.datetime | None = None


class NativePushSubscribe(_Request):
    token: Annotated[str, StringConstraints(pattern=r"^(Expo|Exponent)PushToken\[[A-Za-z0-9_-]{1,256}\]$")]
    platform: Literal["android", "ios"]


class UserNotificationOut(BaseModel):
    id: str
    event: str
    title: str
    body: str
    url: str
    created_at: dt.datetime
    read_at: dt.datetime | None
    match_id: str | None = None
    tournament_starts_at: dt.datetime | None = Field(default=None, exclude_if=lambda value: value is None)

    @classmethod
    def of(cls, item: UserNotification) -> "UserNotificationOut":
        result = cls(**{field: getattr(item, field) for field in cls.model_fields})
        # Old alerts also snapshot the sender. Leave actual message text alone.
        if "#chat=" in item.url:
            name, separator, group = item.title.partition(" · ")
            if PHONE_IDENTIFIER.fullmatch(name):
                result.title = "Player" + separator + group
        elif item.match_id or item.event in ("contact_on_buildplay", "chat_invite_accepted"):
            result.body = PHONE_IDENTIFIER.sub("Player", item.body)
        return result


class NotificationsOut(CursorPageOut[UserNotificationOut]):
    unread_count: int


class NotificationReadOut(UserNotificationOut):
    dismissed_notification_ids: list[str]


class PushSubscriptionOut(BaseModel):
    """One of the caller's subscriptions. The keys are not returned: the browser that
    owns the subscription already has them, and nobody else should."""

    id: str
    endpoint: str
    delivery: Literal["webpush", "expo"] = "webpush"
    platform: Literal["android", "ios"] | None = None
    expiration_time: dt.datetime | None
    created_at: dt.datetime

    @classmethod
    def of(cls, subscription: WebPushSubscription) -> "PushSubscriptionOut":
        return cls(
            id=subscription.id,
            endpoint=subscription.endpoint,
            delivery=subscription.delivery,
            platform=subscription.platform,
            expiration_time=subscription.expiration_time,
            created_at=subscription.created_at,
        )


class PushConfigOut(BaseModel):
    """Whether web push is set up, and the VAPID public key browsers subscribe with.
    Public information."""

    enabled: bool
    native_enabled: bool = True
    vapid_public_key: str


class GameSummaryOut(BaseModel):
    """A game without its code: what a game list needs, at a fraction of the size."""

    id: str
    game_code: str | None = Field(default=None, exclude_if=lambda value: value is None)
    version: int
    name: str
    alternative_names: list[str] = Field(default_factory=list)
    category: str | None = Field(default=None, exclude_if=lambda value: value is None)
    popularity_score: float | None = Field(default=None, exclude_if=lambda value: value is None)
    description: str
    supported_match_kinds: list[MatchKind] | None = Field(default=None, exclude_if=lambda value: value is None)
    allowed_player_counts: list[int]
    allows_leave_mid_match: bool
    allows_join_mid_match: bool
    all_state_public: bool = False
    pass_and_play_handoff: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    game_schemas: GameSchemas | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    created_at: dt.datetime
    updated_at: dt.datetime
    deleted: bool
    published: bool
    supports_local_practice: bool = True
    cover_url: str = ""
    renderer_type: Literal["html", "declarative"] = "html"

    @classmethod
    def of(cls, game: Game, *, include_schemas: bool = True) -> "GameSummaryOut":
        digest = game.cover_digest
        cover_url = f"/games/{game.id}/versions/{game.version}/cover?v={digest}" if digest else ""
        return cls(
            id=game.id,
            game_code=game.game_code,
            version=game.version,
            name=game.name,
            alternative_names=public_game_aliases(game),
            category=game.category,
            popularity_score=game.popularity_score,
            description=public_game_text(game, game.description),
            allowed_player_counts=list(game.rules.allowed_player_counts),
            supported_match_kinds=(list(game.rules.supported_match_kinds)
                                   if game.rules.supported_match_kinds is not None else None),
            allows_leave_mid_match=game.rules.allows_leave_mid_match,
            allows_join_mid_match=game.rules.allows_join_mid_match,
            all_state_public=game.all_state_public,
            pass_and_play_handoff=game.pass_and_play_handoff,
            game_schemas=game.game_schemas if include_schemas else None,
            created_at=game.created_at,
            updated_at=game.updated_at,
            deleted=game.deleted,
            published=game.published,
            supports_local_practice=(game.is_declarative
                                     and any(game.rules.supports_match_kind(kind)
                                             for kind in ("computer", "pass_and_play"))),
            cover_url=cover_url,
            renderer_type="declarative" if game.is_declarative else "html",
        )


class GameOut(GameSummaryOut):
    # Always present so clients can distinguish older cached API responses.
    match_display: dict[str, JsonValue] | None = None
    public_rules_state: bool = Field(default=False, exclude_if=lambda value: not value)
    game_logic_rules: str = ""
    game_ui_rules: str = ""
    tutorial_html: str = ""
    tutorial_text: str = ""
    interactive_tutorial: dict[str, JsonValue] | None = Field(default=None, exclude_if=lambda value: value is None)
    # Historical pinned versions can predate the required walkthrough.
    walkthrough: dict[str, JsonValue] | None = Field(default=None, exclude_if=lambda value: value is None)
    translations: dict[str, JsonValue] = {}
    code: str
    # The two parts of a game: [client_code] is the same code as [code];
    # [server_code] runs the game's logic on the server. Every game has both.
    client_code: str
    server_code: str | None = None
    declarative_ui: dict[str, JsonValue] | None = Field(default=None, exclude_if=lambda value: value is None)

    @classmethod
    def of(cls, game: Game) -> "GameOut":
        package = game.import_package or {}
        declarative_ui = package.get("declarative_ui")
        walkthrough = package.get("walkthrough")
        lesson = package.get("interactive_tutorial")
        translations = package.get("translations", {})
        if game.hidden_alternative_names and isinstance(declarative_ui, dict):
            strings = declarative_ui.get("strings")
            if isinstance(strings, dict):
                declarative_ui = {**declarative_ui, "strings": public_game_strings(game, strings)}
        if game.hidden_alternative_names:
            if isinstance(lesson, dict):
                lesson = public_game_lesson(game, lesson)
            if isinstance(translations, dict):
                translations = {locale: public_game_translation(game, row) if isinstance(row, dict) else row
                                for locale, row in translations.items()}
            if isinstance(walkthrough, dict) and isinstance(steps := walkthrough.get("steps"), list):
                walkthrough = {**walkthrough, "steps": [
                    {**step, "text": public_game_text(game, text)}
                    if isinstance(step, dict) and isinstance(text := step.get("text"), str) else step
                    for step in steps
                ]}
        return cls(
            **GameSummaryOut.of(game).model_dump(),
            match_display=game.match_display,
            public_rules_state=game.public_rules_state,
            game_logic_rules=public_game_text(game, package.get("rules_text", "")),
            game_ui_rules=public_game_text(game, package.get("ui_text", "")),
            tutorial_html=package.get("tutorial", {}).get("html", ""),
            tutorial_text=public_game_text(game, package.get("tutorial", {}).get("text", "")),
            walkthrough=walkthrough,
            interactive_tutorial=lesson if isinstance(lesson, dict) else None,
            translations=translations,
            code=game.code,
            client_code=game.code,
            server_code=game.server_code,
            declarative_ui=declarative_ui,
        )


class LegacyGameOut(GameOut):
    """A retained HTML version with every migration artifact, excluding credentials."""

    import_package: dict[str, JsonValue] | None = None

    @classmethod
    def of(cls, game: Game) -> "LegacyGameOut":
        from game_platform.models import without_game_credentials

        return cls(
            **GameOut.of(game).model_dump(),
            import_package=(without_game_credentials(game.import_package)
                            if game.import_package is not None else None),
        )


class LegacyGameDetailOut(LegacyGameOut):
    versions: list[LegacyGameOut]


class FeedbackCreate(_Request):
    model_config = _example(
        {"kind": "bug", "target_type": "game", "target_id": "", "text": "The board doesn't show on my phone"}
    )

    # A bug, a suggestion (or feature request), or a problem (problematic content).
    kind: Literal["bug", "suggestion", "problem"]
    # What it's about: a user, a game or a match by id, or the platform itself
    # (with target_id left out or empty).
    target_type: Literal["user", "game", "match", "platform"]
    target_id: str = ""
    # The feedback in the sender's words: 5 to 1000 characters after trimming
    # (checked by the server, which answers 400 otherwise).
    text: str
    # The page it came from (for admins); optional.
    page: str | None = None


class FeedbackStatusChange(_Request):
    model_config = _example({"status": "reviewed"})

    # "open" (reopen it), "reviewed" or "dismissed".
    status: Literal["open", "reviewed", "dismissed"]


class GameVoteCreate(_Request):
    model_config = _example({"vote": "down", "match_id": "m1", "comment": "Too slow on my phone"})

    # 👍 ("up") or 👎 ("down"). Voting again replaces your earlier vote.
    vote: Literal["up", "down"]
    # Needed for your first vote on a game: a match of it that you played and that
    # finished normally (not left). Not needed to change your vote.
    match_id: str | None = None
    # Optional, with a 👎: "What could be better?", at most 500 characters. Left out:
    # keep your earlier comment; empty: remove it. Only admins see comments.
    comment: str | None = None


class GameVoteOut(BaseModel):
    game_id: str
    # Your vote, or null when you haven't voted (or aren't logged in).
    my_vote: Literal["up", "down"] | None = None
    # Your comment while your vote is 👎 ("" otherwise).
    my_comment: str = ""
    # The game's number of votes and share of 👍, once it has at least 5 votes
    # (null before that).
    ratings: int | None = None
    percent_up: int | None = None


class GameRatingOut(BaseModel):
    # Number of votes (at least 5) and share of 👍, e.g. 25 and 92 for "92% 👍 · 25 ratings".
    ratings: int
    percent_up: int


class GameRatingsOut(BaseModel):
    # Only games with at least 5 votes are listed, keyed by game id.
    ratings: dict[str, GameRatingOut]


class FeedbackOut(BaseModel):
    """Feedback as its own sender sees it."""

    id: str
    kind: str
    target_type: str
    target_id: str
    text: str
    status: str
    created_at: dt.datetime
    updated_at: dt.datetime

    @classmethod
    def of(cls, feedback: "Feedback") -> "FeedbackOut":
        return cls(
            id=feedback.id,
            kind=feedback.kind,
            target_type=feedback.target_type,
            target_id=feedback.target_id,
            text=feedback.text,
            status=feedback.status,
            created_at=feedback.created_at,
            updated_at=feedback.updated_at,
        )


class RandomOpponentMatch(_Request):
    game_id: str
    target_player_count: Annotated[int, Field(strict=True, ge=2)]
    request_id: Annotated[str, Field(min_length=1, max_length=128)] | None = None


class CommunityMatchCreate(_Request):
    game_id: str
    target_player_count: Annotated[int, Field(strict=True, ge=1)]


class MatchCategoryRemoval(_Request):
    category: MatchRow


class MatchCategoryRemovalResult(BaseModel):
    removed_ids: list[str]
    failures: int


class MatchRemovalTarget(_Request):
    id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    updated_at: dt.datetime


class MatchRemovalBatch(_Request):
    matches: Annotated[list[MatchRemovalTarget], Field(min_length=1, max_length=12)]


class MatchRemovalResult(BaseModel):
    id: str
    removed: bool
    hide_permanently: bool = False


class MatchCreate(_Request):
    model_config = _example({"game_id": ""})

    game_id: str
    match_kind: Literal["multiplayer"] = "multiplayer"
    client_match_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")] | None = None
    target_player_count: Annotated[int, Field(strict=True, ge=2)] | None = None

    @model_validator(mode="before")
    @classmethod
    def _retired_options(cls, value: object) -> object:
        # Ignore the obsolete audience option sent by cached clients. Online
        # computer opponents remain unsupported.
        if isinstance(value, dict):
            value = dict(value)
            value.pop("private", None)
            computers = value.pop("num_computer_opponents", 0)
            if type(computers) is not int or computers != 0:
                raise ValueError("online matches support human players only")
        return value

    bet_per_player: Annotated[int, Field(ge=0, le=1000000)] = 0
    # The v2 name for [bet_per_player]: the most tokens each human can lose in
    # the match, staked into the pot when they join. Wins over bet_per_player
    # when both are sent.
    max_loss: Annotated[int, Field(ge=0, le=1000000)] | None = None

    @property
    def effective_bet_per_player(self) -> int:
        return self.max_loss if self.max_loss is not None else self.bet_per_player
    # A speed match: the seconds each player has to move, 60, 180 or 600. Omit it
    # (or send null) for a regular match with no time limit.
    turn_seconds: int | None = None
    timing: MatchTiming | None = None

    @model_validator(mode="after")
    def validate_time_control(self):
        if self.timing is not None and self.turn_seconds is not None:
            raise ValueError("Use timing or turn_seconds")
        return self



class MoveCreate(_Request):
    model_config = _example({"move": {"type": "roll"}})

    # The game-defined move; the server computes the new state by running
    # the game's server code. Clients never send a state.
    move: JsonValue
    # If given, the move is rejected unless the match has exactly this many moves.
    expected_move_count: int | None = None


class SinglePlayerSync(_Request):
    """An owner save, persisted locally before upload. No token/stake authority."""

    match: dict[str, JsonValue] = Field(
        description="Portable single-player snapshot from the Portal.",
        json_schema_extra={"properties": {"computer_difficulty": {
            "type": "string", "enum": ["easy", "medium", "hard"],
            "description": "Optional fixed setting for unranked computer matches.",
        }}},
    )
    expected_revision: Annotated[int, Field(ge=0, strict=True)] = 0


class SeatTimeoutOut(BaseModel):
    """A seat whose time to move ran out in a speed match."""

    player_index: int
    user_id: str
    at: dt.datetime


class MatchReactionOut(BaseModel):
    """One transient in-match reaction, as the match poll delivers it."""

    id: str
    sender_user_id: str
    sender_name: str
    emote: str
    created_at: dt.datetime

    @classmethod
    def of(cls, reaction: MatchReaction) -> "MatchReactionOut":
        return cls(
            id=reaction.id,
            sender_user_id=reaction.sender_user_id,
            sender_name=reaction.sender_name,
            emote=reaction.emote,
            created_at=reaction.created_at,
        )


class MatchReactionCreate(_Request):
    model_config = _example({"emote": "laugh"})

    emote: str


class PlayerOut(BaseModel):
    player_index: int
    kind: SeatKind
    user_id: str | None
    # The player id: the human's user id, or "computer-N" (see
    # [Match.player_id_of]). Empty only for a seat-less construction.
    id: str = ""
    active: bool = True
    rating: int | None = None
    vacant: bool = Field(default=False, exclude_if=lambda vacant: not vacant)

    @classmethod
    def of(cls, seat: Seat, player_id: str = "", *, vacant: bool = False) -> "PlayerOut":
        return cls(
            player_index=seat.player_index, kind=seat.kind,
            user_id=seat.user_id, id=player_id, active=seat.active, vacant=vacant,
        )


class MatchOut(BaseModel):
    id: str
    game_id: str
    game_version: int
    owner_user_id: str
    match_kind: MatchKind = "multiplayer"
    target_player_count: int | None = None
    random_opponent: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
    matchmaking_paused: bool = Field(default=False, exclude_if=lambda paused: not paused)
    cloud_revision: int = 0
    community_match: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
    club_match: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
    tournament_id: str | None = Field(default=None, exclude_if=lambda value: value is None)
    community_player_index: int | None = Field(default=None, exclude_if=lambda index: index is None)
    single_player_state: dict[str, JsonValue] | None = None
    status: MatchStatus
    invite_code: str | None = None
    end_reason: EndReason | None
    outcome: dict[str, JsonValue] | None = None
    players: list[PlayerOut]
    turn_of_player_indices: list[int] | None
    state: JsonValue
    move_count: int
    # The authoritative actor of the most recently accepted move. The next
    # turn can retain that same seat or name several seats, so it cannot
    # identify who just moved. No private move payload is included.
    last_move_player_index: int | None = None
    # Reactions sent in the last few seconds, as the match poll delivers
    # them. Transient by design; never stored in match history.
    recent_reactions: list[MatchReactionOut] = []
    bet_per_player: int = 0
    # The v2 name for [bet_per_player]: the stake each human put in the pot.
    max_loss: int = 0
    token_pot: int = 0
    token_payouts: dict[int, int] | None = None
    # The pending leave preview's public parts — who would leave and what
    # they would be paid. The preview's resulting state is
    # server-only and is never in a response. The match's seed is likewise
    # server-only and is never in a response: it keys every random draw in
    # the match, so exposing it would let anyone predict future rolls.
    pending_leave_player_id: str | None = None
    pending_leave_payout: int | None = None
    pending_leave_ends_match: bool | None = None
    rematch_match_id: str | None
    awaiting_rematch_confirmation: bool = False
    can_respond_to_rematch: bool = False
    can_accept_opponent_invite: bool = Field(default=False, exclude_if=lambda can_accept: not can_accept)
    created_at: dt.datetime
    updated_at: dt.datetime
    # Speed matches: seconds per move (None for a regular match); when the human
    # seats with the turn run out of time (None when there's no running clock); and
    # seats that ran out of time.
    turn_seconds: int | None = None
    turn_deadline: dt.datetime | None = None
    timing: MatchTiming | None = Field(default=None, exclude_if=lambda timing: timing is None)
    ready_by: dt.datetime | None = Field(default=None, exclude_if=lambda deadline: deadline is None)
    ready_player_indices: list[int] = Field(default_factory=list, exclude_if=lambda indices: not indices)
    time_banks_ms: tuple[int, ...] = Field(default=(), exclude_if=lambda banks: not banks)
    bank_deadlines: list[dt.datetime | None] = Field(default_factory=list, exclude_if=lambda deadlines: not deadlines)
    timeouts: list[SeatTimeoutOut] = []
    # The server's time when this response was made, so clients can show a
    # countdown to [turn_deadline] even if the device's clock is off. (Left out of
    # data dumps, which describe stored data rather than a moment.)
    server_time: dt.datetime | None = None

    @classmethod
    def of(cls, match: Match, now: dt.datetime | None = None, *,
           include_last_move: bool = True) -> "MatchOut":
        from game_platform.move_history import last_move_player_index

        vacancies = match.vacant_random_seats
        return cls(
            turn_seconds=match.turn_seconds,
            turn_deadline=match.turn_deadline,
            timing=match.timing,
            ready_by=match.ready_by,
            ready_player_indices=sorted(match.ready_player_indices),
            time_banks_ms=match.time_banks_ms,
            bank_deadlines=[match.bank_deadline(i) for i in range(len(match.time_banks_ms))]
                           if match.status == "ongoing" else [],
            timeouts=[
                SeatTimeoutOut(player_index=t.player_index, user_id=t.user_id, at=t.at)
                for t in match.timeouts
            ],
            server_time=now,
            id=match.id,
            game_id=match.game_id,
            game_version=match.game_version,
            owner_user_id=match.owner_user_id,
            match_kind=match.effective_match_kind,
            target_player_count=match.target_player_count,
            random_opponent=match.matchmaking_elo_floor is not None,
            matchmaking_paused=match.matchmaking_paused,
            cloud_revision=match.cloud_revision,
            community_match=match.community_match,
            club_match=bool(match.club_id),
            tournament_id=match.tournament_id,
            single_player_state=match.single_player_state,
            status=match.status,
            invite_code=match.invite_code,
            awaiting_rematch_confirmation=match.awaiting_rematch_confirmation,
            end_reason=match.end_reason,
            outcome=match.outcome,
            players=[
                PlayerOut.of(seat, player_id=match.player_id_of(seat), vacant=seat in vacancies)
                for seat in match.seats
            ],
            turn_of_player_indices=None
            if match.turn_of_player_indices is None
            else sorted(match.turn_of_player_indices),
            state=match.state,
            move_count=len(match.moves),
            last_move_player_index=last_move_player_index(match.moves) if include_last_move else None,
            bet_per_player=match.bet_per_player,
            max_loss=match.bet_per_player,
            pending_leave_player_id=(
                match.pending_leave.get("player_id")
                if isinstance(match.pending_leave, dict)
                else None
            ),
            pending_leave_payout=(
                match.pending_leave.get("payout")
                if isinstance(match.pending_leave, dict)
                else None
            ),
            pending_leave_ends_match=(
                bool(match.pending_leave.get("end") or match.pending_leave.get("turn") is None)
                if isinstance(match.pending_leave, dict) else None
            ),
            token_pot=match.token_pot,
            token_payouts=match.token_payouts,
            rematch_match_id=match.rematch_match_id,
            created_at=match.created_at,
            updated_at=match.updated_at,
        )


class MatchResultOut(BaseModel):
    """The outcome of a finished match, as the game reports it in its
    state: the winning seat, or a draw. Small enough for list responses,
    which show "you won / you lost / draw" badges without the state."""

    winner: int | None = None
    draw: bool = False
    done: bool = False

    @classmethod
    def of(cls, match: Match) -> "MatchResultOut | None":
        if match.status != "over":
            return None
        state = match.state
        if not isinstance(state, dict):
            return None
        winner = state.get("winner")
        if isinstance(winner, str):
            winning_seat = match.seat_of_player_id(winner)
            winner = winning_seat.player_index if winning_seat is not None else None
        if not isinstance(winner, int) or isinstance(winner, bool):
            winner = None
        result = cls(
            winner=winner,
            draw=state.get("draw") is True,
            done=state.get("done") is True,
        )
        return result if winner is not None or result.draw or result.done else None


class MatchSummaryOut(BaseModel):
    """A match without its state: what match lists need, at a fraction of
    the size — and building one never runs the game's view code, which a
    full [MatchOut] needs once per match for server-side games. The one
    thing lists did read from the state, who won, travels as [result]."""

    id: str
    game_id: str
    game_version: int
    owner_user_id: str
    match_kind: MatchKind = "multiplayer"
    target_player_count: int | None = None
    random_opponent: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
    matchmaking_paused: bool = Field(default=False, exclude_if=lambda paused: not paused)
    cloud_revision: int = 0
    status: MatchStatus
    invite_code: str | None = None
    end_reason: EndReason | None
    outcome: dict[str, JsonValue] | None = None
    players: list[PlayerOut]
    turn_of_player_indices: list[int] | None
    move_count: int
    bet_per_player: int = 0
    max_loss: int = 0
    token_pot: int = 0
    token_payouts: dict[int, int] | None = None
    pending_leave_player_id: str | None = None
    pending_leave_payout: int | None = None
    rematch_match_id: str | None
    created_at: dt.datetime
    updated_at: dt.datetime
    turn_seconds: int | None = None
    turn_deadline: dt.datetime | None = None
    timeouts: list[SeatTimeoutOut] = []
    server_time: dt.datetime | None = None
    club_match: bool = Field(default=False, exclude_if=lambda enabled: not enabled)
    tournament_id: str | None = Field(default=None, exclude_if=lambda value: value is None)
    result: MatchResultOut | None = None

    @classmethod
    def of(cls, match: Match, now: dt.datetime | None = None) -> "MatchSummaryOut":
        # Catalog/list summaries must not look up a legacy match's last move.
        full = MatchOut.of(match, now=now, include_last_move=False).model_dump(
            exclude={"state", "last_move_player_index", "single_player_state"})
        return cls(**full, result=MatchResultOut.of(match))


class MoveOut(BaseModel):
    move_number: int
    player_index: int
    made_by_user_id: str
    created_at: dt.datetime
    # The state after the move, as the requesting player may see it: their
    # own view of it, never the full state (the handlers substitute the
    # view; [of] alone carries the recorded state and is only used where a
    # view was already computed or no state leaves the server).
    new_state: JsonValue
    next_turn_player_indices: list[int] | None
    # The submitting human's own move only; null for other viewers. The
    # public resulting action belongs in the game's projected view.
    move: JsonValue = None
    player_id: str | None = None

    @classmethod
    def of(cls, move: Move, *, caller_id: str | None = None) -> "MoveOut":
        return cls(
            move_number=move.move_number,
            player_index=move.player_index,
            made_by_user_id=move.made_by_user_id,
            created_at=move.created_at,
            new_state=move.new_state,
            # A move can contain a sealed bid or the identities of face-down
            # cards. Only its author may recover it (e.g. offline deduplication).
            move=move.move if caller_id and move.made_by_user_id == caller_id else None,
            player_id=move.player_id,
            next_turn_player_indices=None
            if move.next_turn_player_indices is None
            else sorted(move.next_turn_player_indices),
        )


class MatchHistoryOut(BaseModel):
    # Every state here is the requester's own view of it — a seated
    # player's viewFor, or the game's spectator view for anyone else
    # (see [GamePlatform.view_history]): a full state is never in a
    # response.
    initial_state: JsonValue
    initial_turn_player_indices: list[int] | None
    moves: list[MoveOut]

    @classmethod
    def of(
        cls, match: Match, initial_view: JsonValue, move_views: list[JsonValue],
        *, caller_id: str | None = None,
    ) -> "MatchHistoryOut":
        return cls(
            initial_state=initial_view,
            initial_turn_player_indices=None if match.initial_turn_player_indices is None else sorted(match.initial_turn_player_indices),
            moves=[
                MoveOut.of(move, caller_id=caller_id).model_copy(update={"new_state": view})
                for move, view in zip(match.moves, move_views)
            ],
        )


class GameVersionErrorOut(BaseModel):
    """A server-code failure recorded on a game version (Game API)."""

    id: str
    game_id: str
    game_version: int
    function: str
    message: str
    created_at: dt.datetime

    @classmethod
    def of(cls, error: GameVersionError) -> "GameVersionErrorOut":
        return cls(
            id=error.id, game_id=error.game_id, game_version=error.game_version,
            function=error.function, message=error.message,
            created_at=error.created_at,
        )


class GameTestSeedsOut(BaseModel):
    """The failed random-walk test seeds stored on a game (v2 Game API)."""

    game_id: str
    seeds: list[int] = []

    @classmethod
    def of(cls, record: GameTestSeeds) -> "GameTestSeedsOut":
        return cls(game_id=record.game_id, seeds=list(record.seeds))


class LocaleOut(BaseModel):
    code: str
    # The language's own name, for a language picker.
    name: str
    english_name: str
    # "rtl" languages (Arabic) need a mirrored layout.
    direction: Literal["ltr", "rtl"]

    @classmethod
    def of(cls, locale: Locale) -> "LocaleOut":
        return cls(
            code=locale.code,
            name=locale.name,
            english_name=locale.english_name,
            direction=locale.direction,
        )


class LocalesOut(BaseModel):
    default: str
    locales: list[LocaleOut]


class CatalogOut(BaseModel):
    """Every text a frontend can ask for in one language."""

    locale: str
    direction: Literal["ltr", "rtl"]
    # Changes exactly when a text does; also the ETag, so clients can cache the catalog.
    version: str
    messages: dict[str, str]
    interface_copy: dict[str, str] = {}


# Invites and referrals

_MAX_INVITE_LIFETIME_SECONDS: Final = 30 * 24 * 3600


class InviteCreate(_Request):
    model_config = _example({})

    # Accepted for older clients; shared match codes have a fixed lifecycle.
    expires_in_seconds: Annotated[
        int, Field(ge=60, le=_MAX_INVITE_LIFETIME_SECONDS)
    ] | None = None
    max_uses: Annotated[int, Field(ge=1, le=MAX_PLAYERS)] | None = None
    recipient_user_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = Field(
        default=None, json_schema_extra={"deprecated": True},
        description="Unsupported. Share the match URL using your device's sharing dialog.",
    )


class MatchShare(_Request):
    # A device share/copy action, without recipient or message content.
    channel: Literal["copy_code", "share_link"]


class OpponentInvite(_Request):
    user_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class PreviousOpponentOut(PublicAppearance):
    user_code: str
    is_friend: bool
    user_id: str
    display_name: str
    rating: int
    invited: bool


class InviteAcceptanceOut(BaseModel):
    user_id: str
    accepted_at: dt.datetime
    # True when this user created their account through the invite link.
    signed_up: bool

    @classmethod
    def of(cls, acceptance: InviteAcceptance) -> "InviteAcceptanceOut":
        return cls(
            user_id=acceptance.user_id,
            accepted_at=acceptance.accepted_at,
            signed_up=acceptance.signed_up,
        )


class InviteLinks(BaseModel):
    """The shareable URL that opens a match and joins when a seat is available."""

    url: str

    @classmethod
    def of(cls, token: str, base_url: str) -> "InviteLinks":
        base_url = base_url.rstrip("/")
        return cls(
            url=f"{base_url}/match/{token}",
        )


class InviteOut(InviteLinks):
    """An invite as its creator sees it, with its referral stats."""

    token: str
    match_id: str
    created_by_user_id: str
    recipient_user_id: str | None = None
    created_at: dt.datetime
    expires_at: dt.datetime | None
    max_uses: int | None
    revoked: bool
    # How many times the link was opened, and who took a seat with it.
    views: int
    acceptances: list[InviteAcceptanceOut]

    @classmethod
    def of_invite(cls, invite: Invite, *, base_url: str) -> "InviteOut":
        return cls(
            **InviteLinks.of(invite.token, base_url).model_dump(),
            token=invite.token,
            match_id=invite.match_id,
            created_by_user_id=invite.created_by_user_id,
            recipient_user_id=invite.recipient_user_id,
            created_at=invite.created_at,
            expires_at=invite.expires_at,
            max_uses=invite.max_uses,
            revoked=invite.revoked,
            views=invite.views,
            acceptances=[InviteAcceptanceOut.of(a) for a in invite.acceptances],
        )


class InviteViewOut(BaseModel):
    """What anyone holding an invite link sees: enough to decide whether to join,
    without the creator's referral stats."""

    token: str
    match: MatchOut
    game_name: str
    created_by_user_id: str
    created_by_display_name: str
    expires_at: dt.datetime | None
    # False when the link can't seat anyone new; [unusable_reason] says why (in the
    # request's language) and [unusable_code] names the reason in every language.
    usable: bool
    unusable_reason: str | None = None
    unusable_code: str | None = None


class ReferralsOut(BaseModel):
    """The caller's invite links and who came through them."""

    invites_created: int
    # Totals over every invite: link opens, seats taken, and accounts created.
    views: int
    acceptances: int
    sign_ups: int
    referred_users: list[UserOut]
    invites: list[InviteOut]


class ExperimentVariantCreate(_Request):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    key: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=50,
            pattern=r"^[a-z0-9][a-z0-9-]*$",
        ),
    ]


class CampaignLinkCreate(ExperimentVariantCreate):
    budget_usd: Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)] = 100


class CampaignSpendUpdate(_Request):
    spend_usd: Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]


class ExperimentActiveUpdate(_Request):
    active: StrictBool


class ExperimentVariantOut(BaseModel):
    variant_id: str
    name: str
    key: str


class HealthOut(BaseModel):
    """For uptime checks and load balancers: 200 with "ok", or 503 with "degraded"."""

    status: Literal["ok", "degraded"]
    uptime_seconds: int
    # "ok", or the kind of error that stops the data file from being saved.
    storage: str


class BatchSubRequest(_Request):
    """One GET request inside a /batch call: the method (always GET) and the path,
    including any query string. A bare path string is also accepted."""

    method: str = "GET"
    path: str


class BatchSubResponse(BaseModel):
    """One sub-request's result, in the same order as the request: its HTTP status
    and its JSON body (null when the response had no body)."""

    status: int
    body: JsonValue | None = None


class GameStringsOut(BaseModel):
    """A game version's texts in one language. A game shows its own texts where there is
    no translation, so every text is always present."""

    game_id: str
    game_version: int
    locale: str
    direction: Literal["ltr", "rtl"]
    # "source": the language needs no translation (English); "translated": every text;
    # "partial": some; "unavailable": none (no translator is set up, or it failed).
    status: Literal["source", "translated", "partial", "unavailable"]
    name: str
    description: str
    # Whether the game has a string table (a block `id="i18n-strings"` in its code).
    translatable: bool
    # key -> text, from the game's string table.
    strings: dict[str, str]
    # Why the game may translate badly.
    warnings: list[str]

    @classmethod
    def of(cls, strings: GameStrings) -> "GameStringsOut":
        return cls(
            game_id=strings.game_id,
            game_version=strings.game_version,
            locale=strings.locale,
            direction=get_locale(strings.locale).direction,
            status=strings.status,  # type: ignore[arg-type]
            name=strings.name,
            description=strings.description,
            translatable=strings.translatable,
            strings=strings.strings,
            warnings=strings.warnings,
        )


class GameTextOut(BaseModel):
    name: str
    description: str


class GamesTextOut(BaseModel):
    """The names and descriptions of the published games in one language."""

    locale: str
    direction: Literal["ltr", "rtl"]
    status: Literal["source", "translated", "partial", "unavailable"]
    games: dict[str, GameTextOut]


class BundleGameOut(BaseModel):
    """One published game's texts inside a [BundleOut]."""

    # The version these texts belong to (the game's latest).
    version: int
    name: str
    description: str
    # "source", "translated", "partial" or "unavailable", for this game's texts alone.
    status: Literal["source", "translated", "partial", "unavailable"]
    # Whether the game has a string table (a game without one has empty `strings`).
    translatable: bool
    # key -> text; every key of the game's table, as the game wrote it where untranslated.
    strings: dict[str, str]


class BundleOut(BaseModel):
    """Everything a frontend needs to show the platform and its games in one language."""

    locale: str
    direction: Literal["ltr", "rtl"]
    # "source", "translated", "partial" or "unavailable" for all the games' texts together.
    status: Literal["source", "translated", "partial", "unavailable"]
    # The interface catalog, as GET /i18n/{locale} answers it.
    catalog: CatalogOut
    # Published games by id.
    games: dict[str, BundleGameOut]

    @classmethod
    def of(cls, bundle: TranslationBundle, catalog: "CatalogOut") -> "BundleOut":
        return cls(
            locale=bundle.locale,
            direction=get_locale(bundle.locale).direction,
            status=bundle.status,  # type: ignore[arg-type]
            catalog=catalog,
            games={
                game_id: BundleGameOut(
                    version=game.version,
                    name=game.name,
                    description=game.description,
                    status=game.status,  # type: ignore[arg-type]
                    translatable=game.translatable,
                    strings=game.strings,
                )
                for game_id, game in bundle.games.items()
            },
        )


class TranslationOut(BaseModel):
    locale: str
    source_hash: str
    source: str
    text: str
    # "google" (machine) or "manual" (an administrator's).
    provider: str
    reviewed: bool
    created_at: dt.datetime

    @classmethod
    def of(cls, translation: Translation) -> "TranslationOut":
        return cls(
            locale=translation.locale,
            source_hash=translation.source_hash,
            source=translation.source,
            text=translation.text,
            provider=translation.provider,
            reviewed=translation.reviewed,
            created_at=translation.created_at,
        )


class TranslationSet(_Request):
    model_config = _example({"locale": "es", "source": "{name} wins!", "text": "¡{name} gana!"})

    locale: LocaleCode
    source: Annotated[str, StringConstraints(min_length=1, max_length=1000)]
    text: Annotated[str, StringConstraints(min_length=1, max_length=1000)]
