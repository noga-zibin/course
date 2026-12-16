"""Server configuration, read from a JSON file. Every field has a default."""

import re
from pathlib import Path
from typing import Annotated, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator, model_validator

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class _Section(BaseModel):
    # Typos in a config file should fail loudly, not be silently ignored.
    model_config = ConfigDict(extra="forbid", frozen=True)


class ServerConfig(_Section):
    host: str = "127.0.0.1"
    port: Annotated[int, Field(ge=1, le=65535)] = 8000
    # How long an idle keep-alive connection stays open. uvicorn's own default (5s) is
    # shorter than the pauses between a person's clicks, and proxies that reuse
    # connections without noticing they were closed (and don't retry) then fail the next
    # request with errors like "Connection closed by remote host".
    keep_alive_timeout_seconds: Annotated[int, Field(ge=1)] = 3600
    # Origins whose web pages may call the API from a browser ("*" is any origin).
    # Use [] when a reverse proxy (e.g. Caddy) already adds the CORS headers: if both
    # do, every response carries two Access-Control-Allow-Origin headers and browsers
    # reject it.
    cors_allow_origins: tuple[str, ...] = ("*",)
    # The site's public address, e.g. "https://buildplay.fun", for invite links.
    # Empty uses the address each request came to, which can be wrong
    # behind a load balancer or reverse proxy (http instead of https, internal host).
    public_base_url: str = ""


class DataFileConfig(_Section):
    # "~" is expanded; relative paths are relative to the config file's directory.
    path: Path = Path("~/.local/share/game-platform/data.json")

    @field_serializer("path")
    def _serialize_path(self, path: Path) -> str:
        # Forward slashes on every OS, so config.example.json matches the defaults.
        return path.as_posix()
    # After a change, the file is rewritten at most once per this many seconds.
    save_interval_seconds: Annotated[float, Field(ge=0)] = 1.0
    # Timestamped copies of the data file, in "<path>.backups/", so a corrupted or
    # wiped file can be restored. At most one copy per interval; 0 turns backups off.
    backup_interval_seconds: Annotated[float, Field(ge=0)] = 3600.0
    # How many of the newest copies to keep.
    backup_keep: Annotated[int, Field(ge=1)] = 48



class GoogleAuthConfig(_Section):
    # Google OAuth client ID for the website (Google Cloud Console > APIs & Services >
    # Credentials > Create Credentials > OAuth client ID, type "Web application", with
    # the site's origin as an authorized JavaScript origin). Empty disables Google login.
    client_id: str = ""
    # Origins whose /auth/google/redirect callback is registered with Google.
    redirect_origins: tuple[str, ...] = ()


class SmsAuthConfig(_Section):
    # How login codes are texted. "log" writes them to the server log (development
    # only); "twilio" sends real texts (https://www.twilio.com).
    provider: Literal["log", "twilio", "verify"] = "log"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_verify_service_sid: str = ""
    # The Twilio number texts come from, in E.164 format, e.g. +15551234567.
    twilio_from_number: str = ""
    twilio_voice_enabled: bool = False


class EmailAuthConfig(_Section):
    provider: Literal["log", "gmail"] = "log"

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_email_settings(cls, value):
        # Old installed configs can roll forward before the private file is cleaned.
        if isinstance(value, dict):
            value = {k: v for k, v in value.items() if k not in {
                "smtp_host", "smtp_port", "smtp_username", "smtp_password", "smtp_from_address", "smtp_use_tls"}}
            if value.get("provider") == "smtp":
                value["provider"] = "gmail"
        return value


class OAuthProviderConfig(_Section):
    # One OAuth or OIDC provider (see oauth_providers.py). Empty client_id
    # disables the provider: it is not listed by GET /auth/config and its
    # start route refuses. client_secret stays server-side only.
    client_id: str = ""
    client_secret: str = ""
    # The callback URL registered with the provider. Empty derives it from
    # server.public_base_url (or the request host) plus the provider path.
    redirect_uri: str = ""
    # Apple only: the Sign in with Apple key's team id and key id, and the
    # .p8 private key contents (PEM). Apple client_secret is an ES256 JWT
    # signed with this key, built at exchange time.
    team_id: str = ""
    key_id: str = ""
    private_key: str = Field(default="", repr=False)
    # Independent Fernet key. Keep stable across Apple signing key rotations.
    grant_encryption_key: str = Field(default="", repr=False)


class AuthConfig(_Section):
    google: GoogleAuthConfig = GoogleAuthConfig()
    sms: SmsAuthConfig = SmsAuthConfig()
    email: EmailAuthConfig = EmailAuthConfig()
    # Keys are provider names from oauth_providers.PROVIDERS: instagram,
    # facebook, apple, microsoft, github, x, discord, tiktok, linkedin,
    # wechat. Unknown keys are ignored by the routes but kept out of
    # /auth/config.
    oauth: dict[str, OAuthProviderConfig] = {}


class BugReportConfig(_Section):
    # Private, operator-confirmed canonical account IDs, verified before being
    # configured. These bypass account and shared-client submission quotas.
    unlimited_user_ids: tuple[str, ...] = ()

    feedback_owner_id: uuid.UUID | None = None
    feedback_approval_thread: uuid.UUID | None = None

    @model_validator(mode="before")
    @classmethod
    def _ignore_retired_feedback_setting(cls, value):
        # Existing deployments may still have this setting in their private JSON.
        if isinstance(value, dict) and "feedback_student_ids" in value:
            value = dict(value)
            value.pop("feedback_student_ids")
        return value

    @field_validator("unlimited_user_ids")
    @classmethod
    def _canonical_user_ids(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        for value in values:
            try:
                if str(uuid.UUID(value)) != value:
                    raise ValueError
            except ValueError:
                raise ValueError("unlimited user IDs must be canonical UUIDs") from None
        return tuple(dict.fromkeys(values))


class PushConfig(_Section):
    # How push notifications are delivered. "log" writes them to the server log
    # (development only); "webpush" delivers real Web Push messages (RFC 8030),
    # signed with the VAPID key below.
    provider: Literal["log", "webpush"] = "log"
    # Native tokens use the Expo gateway independently of browser VAPID keys.
    # Clients also need an EAS project and its FCM/APNs credentials.
    native_enabled: bool = True
    expo_access_token: str = ""
    # VAPID private key (base64url-encoded PKCS#8 DER), generated with
    # --generate-vapid-keys. Needed when provider is "webpush". Prefer the
    # GAME_PLATFORM_VAPID_PRIVATE_KEY environment variable over storing the key here.
    vapid_private_key: str = ""
    # Operator contact that push services require with VAPID: a "mailto:" or
    # "https:" URL. Needed when provider is "webpush".
    vapid_subject: str = ""
    # A push service drops a message it couldn't deliver after this many seconds.
    ttl_seconds: Annotated[int, Field(ge=0)] = 86400
    # Each user keeps at most this many subscriptions; extra ones replace the oldest.
    max_subscriptions_per_user: Annotated[int, Field(ge=1)] = 10


class FirestoreConfig(_Section):
    # Firestore storage is the paginated query schema inside an explicitly named
    # namespace; there is no other Firestore mode.
    namespace: str = ""
    # Save the data in Firestore instead of the data file (see "Firestore" in the
    # README). data_file is then unused.
    enabled: bool = False
    # The Google Cloud project. Empty uses the project of the server's credentials
    # (on a Google Cloud VM, the VM's project).
    project_id: str = ""
    database: str = "(default)"
    # A separate acknowledgement is required before using the query schema in
    # the existing production database. It never migrates data at startup.
    allow_default_database_query: bool = False

    @model_validator(mode="after")
    def _validate_query_mode(self):
        if self.enabled:
            if (
                not self.project_id
                or not self.namespace
                or not self.namespace.replace("_", "").replace("-", "").isalnum()
            ):
                raise ValueError(
                    "Firestore requires an explicit project_id and alphanumeric namespace"
                )
        return self


class TranslationConfig(_Section):
    """Translating the texts of games into the player's language (docs/game-translation.md).
    A text is translated the first time it is asked for in a language, then remembered."""

    # "google": Google Cloud Translation. "off": nothing is translated, and games show
    # their own (English) texts. "fake": for trying it out with no key: every text is
    # prefixed with its language, e.g. "[es] Your turn"; never use it on a real server.
    provider: Literal["off", "google", "fake"] = "off"
    # A Google Cloud API key restricted to the Cloud Translation API (Console > APIs &
    # Services > Credentials). Prefer the GAME_PLATFORM_TRANSLATE_API_KEY environment
    # variable to keeping it in this file. Empty (with "google") signs in as the Google
    # Cloud VM's service account instead.
    google_api_key: str = ""
    # At most this many characters are sent to Google per (UTC) day: a cap on the cost.
    # Beyond it, new texts stay in their original language until tomorrow.
    daily_character_limit: Annotated[int, Field(ge=0)] = 200_000
    timeout_seconds: Annotated[float, Field(gt=0)] = 10.0
    # Refuse, with HTTP 400, a new game or a new version whose client
    # code fails the translation checker (no i18n-strings block, text written in the code, ...).
    # Admin saves, audited migrations and example data are exempt. Set false to allow any code.
    require_strings: bool = True


class MonitoringConfig(_Section):
    """What the server logs and when it raises an alert (see docs/monitoring.md).

    Alerts are log lines with an `alert` field: "minor" (an email) or "major" (a page).
    Google Cloud Monitoring turns them into notifications; the thresholds below decide
    when the server writes them."""

    # "json": one JSON object per line, which Google Cloud Logging parses into fields
    # (use it on the server). "text": readable lines for a terminal.
    log_format: Literal["text", "json"] = "text"
    # Also write the log as JSON lines to this file (rotated at 50 MB, 5 kept), for the
    # Google Cloud Ops Agent to read. Empty writes only to the terminal / journal.
    log_file: str = ""
    # Report API call counts (per handler function and HTTP response code) to
    # Google Cloud Monitoring as a custom metric (see metrics.py). Off unless
    # the deployment's service account may write metrics; reporting is
    # best-effort and off the request path either way.
    cloud_metrics_enabled: bool = False
    # A request slower than this is logged with its arguments (WARNING)...
    slow_request_ms: Annotated[int, Field(ge=1)] = 1000
    # ...and one slower than this is a minor alert (ERROR).
    very_slow_request_ms: Annotated[int, Field(ge=1)] = 5000
    # A request still running after this many seconds is logged once, with every
    # thread's stack, since it may never finish (minor alert).
    stuck_request_seconds: Annotated[float, Field(gt=0)] = 30.0
    # How much of a request's JSON body is logged with it (secrets are always hidden).
    max_logged_body_bytes: Annotated[int, Field(ge=0)] = 8192
    # How much of a game function's inputs (its state) are logged when it fails.
    max_logged_game_input_bytes: Annotated[int, Field(ge=0)] = 65536
    # A game function slower than this is logged (WARNING); the hard limit is 100 ms.
    game_function_slow_ms: Annotated[int, Field(ge=1)] = 50
    # Sign-ups in one minute: this many is a minor alert (a surge)...
    signup_surge_per_minute: Annotated[int, Field(ge=1)] = 30
    # ...and this many is a major alert (a flood, probably bots).
    signup_flood_per_minute: Annotated[int, Field(ge=1)] = 120
    # Requests being handled at once: busy is a minor alert, overloaded a major one.
    busy_in_flight: Annotated[int, Field(ge=1)] = 30
    overloaded_in_flight: Annotated[int, Field(ge=1)] = 80
    # The server process's memory, as a percent of the machine's.
    memory_warn_percent: Annotated[float, Field(gt=0, le=100)] = 70.0
    memory_critical_percent: Annotated[float, Field(gt=0, le=100)] = 90.0
    # The server's asyncio loop must answer a tiny task quickly. When the monitor thread
    # waits longer than this (ms) it logs event_loop_blocked (minor) with the loop thread's
    # stack, which names the blocking line...
    event_loop_blocked_ms: Annotated[int, Field(ge=1)] = 500
    # ...and longer than this is a major alert: every request is stuck behind it.
    event_loop_blocked_critical_ms: Annotated[int, Field(ge=1)] = 5000
    # A minute's database calls (the store) with a 95th percentile at or above this (ms)
    # is a minor alert (store_slow).
    store_slow_p95_ms: Annotated[int, Field(ge=1)] = 300
    # Browser error reports (POST /client-errors): at most this many per client per
    # minute are kept (the rest get 429)...
    client_errors_per_client_per_minute: Annotated[int, Field(ge=1)] = 10
    # ...and this many reports from all clients in one minute is a minor alert.
    client_error_spike_per_minute: Annotated[int, Field(ge=1)] = 30
    # Seconds between the "metrics" summary lines (requests, errors, latency...) and
    # the checks for stuck requests and memory. 0 turns this background work off.
    metrics_interval_seconds: Annotated[float, Field(ge=0)] = 60.0
    # The same alert is written at most once per this many seconds.
    alert_cooldown_seconds: Annotated[float, Field(ge=0)] = 300.0

    @model_validator(mode="after")
    def _thresholds_are_ordered(self) -> "MonitoringConfig":
        for low, high in (
            ("slow_request_ms", "very_slow_request_ms"),
            ("signup_surge_per_minute", "signup_flood_per_minute"),
            ("busy_in_flight", "overloaded_in_flight"),
            ("memory_warn_percent", "memory_critical_percent"),
        ):
            if getattr(self, low) >= getattr(self, high):
                raise ValueError(f"monitoring.{low} must be less than monitoring.{high}")
        return self


class Config(_Section):
    @model_validator(mode="before")
    @classmethod
    def _ignore_retired_model_api(cls, value: object) -> object:
        # Existing installations can retain the removed Builder's credentials.
        # Ignore only this retired section so a restart does not require editing
        # a private config file; every active section still forbids unknown keys.
        if isinstance(value, dict) and "model_api" in value:
            return {key: item for key, item in value.items() if key != "model_api"}
        return value

    server: ServerConfig = ServerConfig()
    data_file: DataFileConfig = DataFileConfig()
    firestore: FirestoreConfig = FirestoreConfig()
    # Serve the /console and /browse pages, which expose all data.
    debug_tools: bool = True
    # Shared game-content capability only. Browser admin access uses the fixed
    # Google email list; unattended admin APIs use a separate private key.
    master_password: str = ""
    admin_google_emails: Annotated[tuple[str, ...], Field(max_length=64)] = ()

    @field_validator("admin_google_emails")
    @classmethod
    def _admin_google_emails(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        local = r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
        label = r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
        normalized = []
        for value in values:
            email = value.strip().casefold()
            if len(email) > 254 or re.fullmatch(local + "@" + label + r"(?:\." + label + ")+", email) is None:
                raise ValueError("admin_google_emails must contain valid email addresses")
            if email not in normalized:
                normalized.append(email)
        return tuple(normalized)
    log_level: LogLevel = "INFO"
    monitoring: MonitoringConfig = MonitoringConfig()
    translation: TranslationConfig = TranslationConfig()
    auth: AuthConfig = AuthConfig()
    bug_reports: BugReportConfig = BugReportConfig()
    push: PushConfig = PushConfig()
    # Seconds the server waits before a computer opponent moves in a v2 match
    # (server-side game API), so humans can watch the game unfold. 0 moves
    # immediately.
    computer_move_delay_seconds: float = 0.1
def load_config(path: Path) -> Config:
    """Raises [pydantic.ValidationError] if the file is invalid."""
    config = Config.model_validate_json(path.read_bytes())
    data_file = config.data_file.path.expanduser()
    if not data_file.is_absolute():
        data_file = path.parent / data_file
    return config.model_copy(
        update={
            "data_file": config.data_file.model_copy(
                update={"path": data_file.resolve()}
            )
        }
    )
