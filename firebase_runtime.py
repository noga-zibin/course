"""Authenticated Firestore releases shared by server startup and VM provisioning."""
import hashlib
import grp
import json
import os
from pathlib import Path
import re
import tempfile
import uuid
import zlib

from cryptography.fernet import Fernet

ROOT = Path("/opt/game-platform")
BOOTSTRAP = ROOT / "config.json"
REFERENCE = ROOT / "reference"
CHUNK = 512 * 1024


def relative(name):
    path = Path(name)
    if path.is_absolute() or not path.parts or ".." in path.parts or str(path) != name:
        raise ValueError("Invalid runtime path")
    return path


def atomic(path, data, mode=0o600, owner=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        try:
            stream.write(data)
            stream.flush()
            if owner:
                os.fchown(stream.fileno(), *owner)
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
            os.replace(stream.name, path)
        finally:
            Path(stream.name).unlink(missing_ok=True)


class Runtime:
    """Bind every encrypted object to its project, database, namespace and purpose."""

    def __init__(self, bootstrap, client=None):
        connection = bootstrap["firestore"]
        project, database, namespace = (connection[k] for k in ("project_id", "database", "namespace"))
        if (set(bootstrap) != {"firestore", "runtime_key"} or len(connection) != 3
                or not project or not database or not re.fullmatch(r"[a-zA-Z0-9_-]+", namespace)):
            raise ValueError("Invalid Firebase connection")
        self.connection = connection
        self.cipher = Fernet(bootstrap["runtime_key"])
        if client is None:
            from google.cloud import firestore
            client = firestore.Client(project=project, database=database)
        self.collection = client.collection(namespace + "_runtime")
        self.identity = json.dumps(connection, sort_keys=True).encode() + b"\0"

    def _seal(self, name, data):
        token = self.cipher.encrypt(self.identity + name.encode() + b"\0" + data)
        if len(token) > 1_000_000:
            raise ValueError("Runtime object exceeds the document limit")
        return {"encrypted": token}

    def _open(self, name, record):
        raw = self.cipher.decrypt(record["encrypted"])
        prefix = self.identity + name.encode() + b"\0"
        if not raw.startswith(prefix):
            raise ValueError("Wrong runtime object")
        return raw[len(prefix):]

    def read(self, section, revision=None):
        ref = self.collection.document(section)
        if revision is None:
            revision = self._open(section, ref.get(timeout=15).to_dict()).decode()
        if not re.fullmatch("[a-f0-9]{32}", revision):
            raise ValueError("Invalid runtime revision")
        record = ref.collection("versions").document(revision).get(timeout=15).to_dict()
        raw = self._open(section + "/" + revision, record)
        return revision, json.loads(zlib.decompress(raw))

    def publish(self, section, value, previous=None):
        """Compare-and-swap only after a byte-preserving round trip."""
        from google.cloud import firestore
        revision = uuid.uuid4().hex
        ref = self.collection.document(section)
        data = zlib.compress(json.dumps(value, ensure_ascii=False).encode())
        ref.collection("versions").document(revision).create(self._seal(section + "/" + revision, data))
        if self.read(section, revision)[1] != value:
            raise ValueError("Runtime verification failed")
        pointer = self._seal(section, revision.encode())
        if previous is None:
            ref.create(pointer)
        else:
            snapshot = ref.get()
            if self._open(section, snapshot.to_dict()).decode() != previous:
                raise ValueError("Concurrent update. Refresh before editing.")
            ref.update(pointer, option=firestore.LastUpdateOption(snapshot.update_time))
        return revision

    def media(self, digest, size):
        if not re.fullmatch("[a-f0-9]{64}", digest) or not 0 < size <= 128 * 1024**2:
            raise ValueError("Invalid media manifest")
        chunks = self.collection.document("media").collection(digest)
        data = bytearray()
        for i in range(0, size, CHUNK):
            record = chunks.document(str(i)).get(timeout=30).to_dict()
            data.extend(self._open(f"{digest}/{i}", record))
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Media verification failed")
        return data

    def upload(self, data):
        digest = hashlib.sha256(data).hexdigest()
        chunks = self.collection.document("media").collection(digest)
        for i in range(0, len(data), CHUNK):
            chunks.document(str(i)).set(self._seal(f"{digest}/{i}", data[i:i + CHUNK]))
        if self.media(digest, len(data)) != data:
            raise ValueError("Media round trip failed")
        return [digest, len(data)]

    def settings(self):
        return self.validate_settings(self.read("settings")[1])

    def validate_settings(self, private):
        from game_platform.config import Config
        try:
            if set(private) != {"config", "contacts"}:
                raise ValueError
            config = Config.model_validate(private["config"])
            db = config.firestore
            if (not db.enabled or not config.master_password.strip() or
                    any(getattr(db, k) != v for k, v in self.connection.items())):
                raise ValueError
            contacts = private["contacts"]
            if not isinstance(contacts, list) or not all(isinstance(c, str) and c.strip() for c in contacts):
                raise ValueError
            return config, frozenset(c.strip().lower() for c in contacts)
        except Exception:
            # Pydantic diagnostics can include the entire private input.
            raise RuntimeError("Could not verify Firebase server settings") from None

    def hydrate(self, destination=REFERENCE, *, validate=None):
        """Stage only nonsecret reference files. Never export private settings or job data."""
        revision, bundle = self.read("reference")
        files = bundle["files"]
        if not files.get("AGENTS.md") or not all(isinstance(v, str) for v in files.values()):
            raise ValueError("Missing agent reference")
        if validate:
            validate(files)
        base = destination.parent / "references"
        base.mkdir(exist_ok=True, mode=0o750)
        if destination == REFERENCE:
            os.chown(base, 0, grp.getgrnam("yoav_zibin").gr_gid)
            base.chmod(0o750)
        target = base / revision
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=base) as staging:
                stage = Path(staging)
                for name, text in files.items():
                    path = stage / relative(name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(text.encode())
                for name, (digest, size) in bundle["media"].items():
                    path = stage / relative(name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    prior = destination / name
                    if prior.is_file() and hashlib.sha256(prior.read_bytes()).hexdigest() == digest:
                        os.link(prior, path)
                    else:
                        path.write_bytes(self.media(digest, size))
                for path in stage.rglob("*"):
                    path.chmod(0o755 if path.is_dir() else 0o644)
                stage.chmod(0o755)
                try:
                    stage.rename(target)
                except OSError:
                    if not target.is_dir():
                        raise
        # A cached directory must not hide a stale or altered prompt.
        for name, text in files.items():
            if (target / relative(name)).read_bytes() != text.encode():
                raise RuntimeError("Reference cache differs from Firebase")
        link = base / uuid.uuid4().hex
        link.symlink_to(target)
        os.replace(link, destination)
        return revision, files


def connect(path=BOOTSTRAP):
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_mode & 0o077:
            raise ValueError("Firebase connection must be private")
        return Runtime(json.load(stream))
