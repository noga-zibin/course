"""Runs the game platform HTTP server."""

import argparse
import logging
import json
import os
import socket
import signal
from pathlib import Path

import uvicorn

from game_platform import metrics, observability
from game_platform.agent_usage import AgentUsage
from game_platform.api import create_app, preload_language_bundles, preload_legacy_catalog
from game_platform.config import Config, load_server
from game_platform.openai_credit_monitor import load_openai_build_settings
from game_platform.deploy.retain_portal_entry_scripts import ASSET_ARCHIVE
from game_platform.json_file_store import JsonFileStore
from game_platform.saving_store import SavingStore
from game_platform.push import PushNotifier, generate_vapid_keys, make_push_notifier
from game_platform.review_accounts import STARTING_TOKENS
from game_platform.senders import (
    make_email_sender,
    make_sms_sender,
    make_voice_sender,
    make_verify_client,
)
from game_platform.service import GamePlatform
from game_platform.translation import FakeTranslator, GoogleTranslator, Translator

logger = logging.getLogger(__name__)


def configured_game_builder_user(config_path: Path | None) -> str:
    if config_path is None:
        return ""
    path = config_path.expanduser().resolve().with_name("builder-codex-user")
    try:
        user = path.read_text(encoding="utf-8").strip()
        import pwd
        account = pwd.getpwnam(user)
        if account.pw_uid == 0 or not (Path(account.pw_dir) / ".codex" / "auth.json").is_file():
            logger.warning("The game builder needs a non-root account with a Codex login.")
            return ""
        return user
    except FileNotFoundError:
        return ""
    except (ImportError, KeyError, OSError):
        logger.warning("The game builder's Codex account could not be configured.")
        return ""


def configured_reporter_contacts(config_path: Path | None) -> frozenset[str]:
    """Load the private address-book snapshot next to the server config."""
    if config_path is None:
        return frozenset()
    path = config_path.expanduser().resolve().with_name("trusted-reporter-contacts.json")
    try:
        with path.open(encoding="utf-8") as stream:
            if os.fstat(stream.fileno()).st_mode & 0o077:
                raise ValueError("Reporter contacts configuration must be private")
            contacts = json.load(stream)
    except FileNotFoundError:
        return frozenset()
    if not isinstance(contacts, list) or not all(isinstance(item, str) and item.strip() for item in contacts):
        raise ValueError("Invalid reporter contacts configuration")
    return frozenset(item.strip().lower() for item in contacts)


def make_translator(config: Config) -> Translator | None:
    """The translator the config asks for, or None when translation is off. The API key is
    taken from GAME_PLATFORM_TRANSLATE_API_KEY if set, else from the config; with neither,
    the Google Cloud VM's own service account signs in."""
    if config.translation.provider == "fake":
        return FakeTranslator()
    if config.translation.provider != "google":
        return None
    key = os.environ.get("GAME_PLATFORM_TRANSLATE_API_KEY") or config.translation.google_api_key
    return GoogleTranslator(key, timeout_seconds=config.translation.timeout_seconds)


def warn_about_insecure_setup(config: Config, platform: GamePlatform) -> None:
    """Logs problems that are fine in development and dangerous on the internet."""
    if getattr(platform._store, "scalable", False):
        return  # Full-database hygiene checks belong to offline maintenance.
    weak = [u.id for u in platform.all_data().users if u.password == u.id]
    if weak:
        logger.warning(
            "%d user(s) have their own id as password (example data?): %s. Anyone "
            "can act as them; remove them with --purge-example-data",
            len(weak),
            ", ".join(weak[:10]),
        )


def purge_example_data(platform: GamePlatform) -> None:
    """Deletes the users that the example data file creates (password == id), with
    what they own. Real users' passwords are random, so they never match."""
    for user in platform.all_data().users:
        if user.password == user.id:
            platform.admin_delete_user(user.id)
            print(f"deleted {user.id}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        help="JSON config file (see config.example.json); omitted fields, or all of "
        "them without this flag, take their defaults",
    )
    parser.add_argument(
        "--purge-example-data",
        action="store_true",
        help="delete every user whose password equals their id (the example data's "
        "users) with their matches, save, and exit; stop the server first",
    )
    parser.add_argument(
        "--print-config",
        action="store_true",
        help="print the effective config as JSON and exit",
    )
    parser.add_argument(
        "--ram-write-back",
        action="store_true",
        help="Pilot RAM-first writes against a private Firestore emulator namespace",
    )
    parser.add_argument(
        "--generate-vapid-keys",
        action="store_true",
        help="generate a VAPID key pair for web push notifications and exit: the "
        "private key goes in the config's push.vapid_private_key (or the "
        "GAME_PLATFORM_VAPID_PRIVATE_KEY environment variable); the public key is "
        "served to browsers by /push/config",
    )
    parser.add_argument("--slot-port", type=int, choices=(8001, 8002), help=argparse.SUPPRESS)
    parser.add_argument("--handoff-fd", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    standby = args.handoff_fd is not None
    if standby and not args.slot_port:
        parser.error("standby requires a slot port")
    if args.generate_vapid_keys:
        private_key, public_key = generate_vapid_keys()
        print(f'push.vapid_private_key: "{private_key}"')
        print(f"public key (served to browsers by /push/config): {public_key}")
        return
    config, runtime, contacts = load_server(args.config) if args.config else (Config(), None, None)
    if runtime:
        if args.print_config:
            parser.error("Private Firebase settings cannot be printed")
        # The supervisor can still carry the pre-migration environment during a rolling reload.
        for key in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_VERIFY_SERVICE_SID",
                    "GAME_PLATFORM_TRANSLATE_API_KEY"):
            os.environ.pop(key, None)
        from game_platform import agent_content
        revision, files = runtime.hydrate(validate=agent_content.validate)
        agent_content.install(files)
        logger.info("Loaded Firebase reference %s", revision)
    if args.ram_write_back and not (
        config.firestore.enabled and os.environ.get("FIRESTORE_EMULATOR_HOST")
    ):
        parser.error("--ram-write-back requires an isolated Firestore emulator")
    ram_write_back = config.firestore.enabled and not args.purge_example_data
    if args.ram_write_back and args.purge_example_data:
        parser.error("The offline data purge requires synchronous mode")
    if args.print_config:
        print(config.model_copy(update={"master_password": ""}).model_dump_json(indent=2))
        return
    if args.slot_port and not config.firestore.enabled:
        parser.error("port handoff requires Firestore query storage")
    push_config = config.push
    if env_key := os.environ.get("GAME_PLATFORM_VAPID_PRIVATE_KEY"):
        push_config = push_config.model_copy(update={"vapid_private_key": env_key})
    if expo_token := os.environ.get("GAME_PLATFORM_EXPO_ACCESS_TOKEN"):
        push_config = push_config.model_copy(update={"expo_access_token": expo_token})

    observability.setup_logging(
        config.log_level, config.monitoring.log_format, config.monitoring.log_file
    )
    monitor = observability.Monitor(config.monitoring)
    store: SavingStore
    query_store = None
    snapshot_watch = None
    analytics = None
    content = None
    prepared = None
    ram_client = None
    muse_review_names = {}
    if config.firestore.enabled:
        if (
            config.firestore.database == "(default)"
            and not config.firestore.allow_default_database_query
            and not os.environ.get("FIRESTORE_EMULATOR_HOST")
        ):
            raise ValueError(
                "Firestore in the default database requires explicit production opt-in after migration"
            )
        from game_platform.firestore_logging import LoggedFirestoreClient
        from game_platform.query_store import QueryStore

        client = LoggedFirestoreClient(
            project=config.firestore.project_id or None,
            database=config.firestore.database,
        )
        from game_platform import deployment_cache

        from game_platform.app_content import Content
        review_settings = client.collection(config.firestore.namespace + "_review_settings")
        muse_review_names = review_settings.document("muse").get().to_dict() or {}
        content = Content(client, config.firestore.namespace)
        content.load()
        prepared = deployment_cache.open_prepared(args.config, config.firestore)
        if standby and prepared is None:
            raise RuntimeError("Standby requires a prepared cache for this revision")
        if ram_write_back:
            from game_platform.write_back_firestore import WriteBackFirestore

            ram_client = WriteBackFirestore(client, durable=True, background_indexes=prepared is not None and not standby)
            if standby:
                ram_client.pause_writes()
            elif args.slot_port:
                ram_client.track_handoffs()
        try:
            query_store = QueryStore(ram_client or client, namespace=config.firestore.namespace)
            store = query_store
        except BaseException:
            if prepared is not None:
                prepared.close()
            if ram_client is not None:
                ram_client.close()
            raise
    else:
        data_file = config.data_file.path.expanduser()
        data_file.parent.mkdir(parents=True, exist_ok=True)
        store = JsonFileStore(
            data_file,
            min_write_interval_seconds=config.data_file.save_interval_seconds,
            backup_interval_seconds=config.data_file.backup_interval_seconds,
            backup_keep=config.data_file.backup_keep,
        )
        logger.info("Using data file %s", data_file)
    # Times every database call, for the metrics line and the store_slow alert.
    store = observability.TimedStore(store, monitor)
    push_notifier: PushNotifier | None = None
    try:
        push_notifier = make_push_notifier(push_config, store=store)
        platform_class = GamePlatform
        if getattr(store, "scalable", False):
            from game_platform.scaling_service import ScalablePlatform

            platform_class = ScalablePlatform
        platform = platform_class(
            store=store,
            muse_review_names=muse_review_names,
            trusted_reporter_contacts=contacts if contacts is not None else configured_reporter_contacts(args.config),
            check_game_schemas=prepared is None,
            push_notifier=push_notifier,
            max_push_subscriptions_per_user=push_config.max_subscriptions_per_user,
            computer_move_delay_seconds=config.computer_move_delay_seconds,
            translator=make_translator(config),
            translation_daily_character_limit=config.translation.daily_character_limit,
            require_game_strings=config.translation.require_strings,
        )
        # Retire old matches before HTTP requests or workers can execute them.
        from game_platform.legacy_games import retire_html_matches

        if not standby:
            retirement = retire_html_matches(platform)
            if retirement["matches_deleted"]:
                logger.info("Retired %d HTML-game matches", retirement["matches_deleted"])
        if args.purge_example_data:
            purge_example_data(platform)
            return
        # Published community games live in the data store, not in games/.
        warn_about_insecure_setup(config, platform)
        builder_key, credit_monitor = load_openai_build_settings(args.config if config.firestore.enabled else None)
        # Budget admissions must serialize in Firestore even while two release
        # slots are alive. The platform's RAM-first transaction is local.
        agent_usage = None
        if config.firestore.enabled:
            budget_store = QueryStore(client, namespace=config.firestore.namespace) if ram_client is not None else store
            agent_usage = AgentUsage(budget_store, feedback_settings=config.bug_reports)
        app = create_app(
            platform,
            debug_tools=config.debug_tools,
            portal_asset_archive=ASSET_ARCHIVE if args.slot_port else None,
            resource_limits=True,
            automation_port=8003 if args.slot_port else config.server.port,
            master_password=config.master_password,
            auth_config=config.auth,
            bug_report_config=config.bug_reports,
            push_config=push_config,
            sms_sender=make_sms_sender(config.auth.sms),
            voice_sender=make_voice_sender(config.auth.sms),
            verify_client=make_verify_client(config.auth.sms),
            email_sender=make_email_sender(config.auth.email),
            cors_allow_origins=config.server.cors_allow_origins,
            public_base_url=config.server.public_base_url,
            pointer_audit_enabled=(config.firestore.enabled
                                   and config.server.public_base_url.rstrip("/") == "https://buildplay.fun"),
            game_builder_api_key=builder_key,
            game_builder_credit_monitor=credit_monitor,
            agent_usage=agent_usage,
            game_builder_codex_user=configured_game_builder_user(args.config) if config.firestore.enabled else "",
            game_builder_origin=f"http://127.0.0.1:{8003 if args.slot_port else config.server.port}",
            monitor=monitor,
        )
        if config.firestore.enabled:
            from game_platform import offline_copy
            snapshot_watch = offline_copy.install(app, client, config.firestore.namespace)
        if config.monitoring.cloud_metrics_enabled:
            # API call counts to Cloud Monitoring (metrics.py): counted by a
            # middleware, published by a background thread, never on the
            # request path. Best-effort: if the VM's account may not write
            # metrics, the reporter logs that once and stays off.
            reporter = metrics.ApiMetricsReporter()
            app.add_middleware(
                metrics.ApiCallMetricsMiddleware, counter=reporter.counter
            )

        if config.firestore.enabled:
            restored = False
            if prepared is not None:
                try:
                    restored = deployment_cache.restore(prepared, platform, client, config.firestore.namespace)
                except Exception:
                    logger.exception("Could not restore prepared language bundles")
            if standby:
                if not restored:
                    raise RuntimeError("Public data changed during staging; retry preparation")
                # No HTTP handlers or durable application workers have run.
                # The kernel can queue connections on the new port during the drain.
                listener = socket.create_server(("127.0.0.1", args.slot_port), backlog=2048)
                with socket.socket(fileno=args.handoff_fd) as control:
                    control.sendall(b"R")
                    if control.recv(1) != b"A":
                        raise RuntimeError("Deployment cancelled before activation")
                    with control.makefile("rb") as stream:
                        report = json.load(stream)
                db = config.firestore
                changes = (report.get("paths") if ram_write_back and
                           report.get("database") == [db.project_id, db.database, db.namespace] else None)
                public_collections = {f"{db.namespace}_{kind}" for kind in (
                    "games", "game_versions", "translations", "translation_bundles", "meta")}
                if changes is None or any(path.split("/", 1)[0] in public_collections for path in changes):
                    if not deployment_cache.still_current(prepared, client, db.namespace):
                        store.clear_cache()
                        restored = False
                if ram_write_back:
                    if changes is None:
                        ram_client.close()
                        ram_client = WriteBackFirestore(client, durable=True, background_indexes=True)
                        ram_client.warm_namespace(db.namespace, store._retired_matches_path())
                    else:
                        ram_client.reconcile_indexes(changes)
                    if changes is None or changes:
                        store.clear_query_results()
                    ram_client.activate_writes()
                    ram_client.track_handoffs()
                    store.client = ram_client
                retire_html_matches(platform)
            if not restored:
                # Populate the shared snapshot before accepting the first request;
                # a background warm-up races the first carousel page requests.
                try:
                    catalog = platform.game_catalog()
                    preload_legacy_catalog(platform, catalog)
                    logger.info("Prewarmed public game catalog with %d games", len(catalog.games))
                except Exception:
                    logger.exception("Could not prewarm the game catalog")
                logger.info("Preloaded %d language bundles", preload_language_bundles(platform))
        # Allocate permanent codes only after the new process owns the database writer.
        try:
            store.ensure_game_codes()
        except Exception:
            logger.exception("Could not backfill game codes")
        if query_store is not None:
            from game_platform.tournament_migration import normalize_review_editions

            try:
                query_store.ensure_player_ranks()
            except Exception:
                logger.exception("Could not index existing leaderboard scores")
            try:
                normalize_review_editions(store)
            except Exception:
                logger.exception("Could not normalize previous tournament editions")
        # Only provision after the new process owns the database writer.
        if args.slot_port or config.server.public_base_url.rstrip("/") == "https://buildplay.fun":
            for store_key in STARTING_TOKENS:
                platform.review_player(store_key)
        # Finish seeding public responses before workers can invalidate them.
        if content is not None:
            content.follow(store)
        if config.monitoring.cloud_metrics_enabled:
            reporter.start()
        monitor.start()
        from game_platform.portal_analytics import FirestoreMinutes, LocalMinutes, sketch_key
        from game_platform.user_acquisition import recent_accounts

        def load_accounts(start, end=None):
            return recent_accounts(store, start - 1, analytics.stopping,
                                   client if config.firestore.enabled else None, config.firestore.namespace, end=end)

        # Only the active slot writes analytics. Keep its I/O off the gameplay cache executor.
        key_base = args.config if config.firestore.enabled else data_file
        app.state.analytics.sketch_key = sketch_key(key_base.expanduser().with_suffix(".analytics.key"))
        analytics = app.state.analytics
        analytics.start(FirestoreMinutes(client, config.firestore.namespace) if config.firestore.enabled
                        else LocalMinutes(data_file.with_suffix(".analytics.sqlite3")), load_accounts)
        platform.resume_computer_moves()
        host = "127.0.0.1" if args.slot_port else config.server.host
        port = args.slot_port or config.server.port
        observability.log_event(
            "server_started",
            f"serving on {host}:{port}",
            host=host,
            port=port,
            store=("firestore_ram_first" if ram_write_back else
                   "firestore" if config.firestore.enabled else "data_file"),
            log_format=config.monitoring.log_format,
            translation=config.translation.provider,
        )
        options = dict(
            host=host,
            port=port,
            timeout_keep_alive=config.server.keep_alive_timeout_seconds,
            ws_max_size=1024, ws_max_queue=2,
            log_level=config.log_level.lower(),
            # Use the logging set up above, so uvicorn's lines are JSON too.
            log_config=None,
        )
        if args.slot_port:
            # Uvicorn re-raises SIGTERM after draining connections. Return to the
            # finally block so workers stop and every accepted write is flushed.
            signal.signal(signal.SIGTERM, lambda *_: None)
            server = uvicorn.Server(uvicorn.Config(app, **options))
            if not standby:
                listener = socket.create_server((host, port), backlog=2048)
            # The outgoing slot has exited. Caddy only targets the public slot.
            with listener, socket.create_server(("127.0.0.1", 8003), backlog=256) as automation:
                server.run(sockets=[listener, automation])
        else:
            uvicorn.run(app, **options)
    finally:
        if analytics is not None:
            analytics.close()
        if snapshot_watch is not None:
            snapshot_watch.unsubscribe()
        if content is not None:
            content.close()
        if prepared is not None:
            prepared.close()
        monitor.stop()
        observability.log_event("server_stopping", "the server is shutting down")
        if "platform" in locals() and hasattr(platform, "close_workers"):
            platform.close_workers()
        # Deliver queued notifications first: subscriptions found dead while draining
        # are dropped by the final write below.
        if push_notifier is not None:
            push_notifier.close()
        # Saves changes made since the last write before exiting.
        try:
            store.close()
        finally:
            if ram_client is not None:
                if args.slot_port:
                    ram_client.close(handoff=True)
                else:
                    ram_client.close()

        # The slot manager exits via os._exit, which bypasses atexit.
        from game_platform.resource_events import flush_limits
        flush_limits()

    if args.slot_port:
        # A receipt is emitted only after the HTTP drain and successful flush.
        directory = Path("/run/buildplay-handoff")
        capture = directory / f"capture-{os.getpid()}"
        report = {}
        if ram_client is not None and capture.exists():
            db = config.firestore
            started = int(capture.read_text())
            report = {"started": started, "database": [db.project_id, db.database, db.namespace],
                      "paths": ram_client.changes_since(started)}
        (directory / f"drained-{os.getpid()}").write_text(json.dumps(report))
        from game_platform.firestore_logging import drain_firestore_logs
        drain_firestore_logs()
        os._exit(0)


if __name__ == "__main__":
    main()
