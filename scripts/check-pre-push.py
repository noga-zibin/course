"""Run small BuildPlay checks against outgoing Git trees."""
import ast
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
from urllib.request import urlopen

PIN = "tools/restore-copy.py"
ENGLISH = "locales/en.json"
PORTAL = "frontends/portal"
POLICY = f"{PORTAL}/src/platform/privacy-policy.json"
POLICY_SYNC = f"{PORTAL}/scripts/sync-privacy-policy.mjs"
POLICY_FILES = (POLICY, POLICY_SYNC, "static/privacy.html")
LOCALES = ("ar", "de", "es", "fr", "hi", "pt", "zh")
PLACEHOLDER = re.compile(r"\{(\w+)\}")
SNAPSHOT_LIMIT = 1_000_000
STORAGE_CHECK = "scripts/check-device-storage.py"
PORTAL_TESTS = Path(PORTAL) / "tests"
CHECK_PORTAL_TEST_BINDINGS = """
const { readFileSync } = require('node:fs');
const { stripTypeScriptTypes } = require('node:module');
const { SourceTextModule } = require('node:vm');

for (const [path, source] of JSON.parse(readFileSync(0, 'utf8'))) {
    let javascript;
    try {
        javascript = stripTypeScriptTypes(source);
    } catch (error) {
        // Node's type stripper supports only a subset of TypeScript syntax.
        if (['ERR_INVALID_TYPESCRIPT_SYNTAX', 'ERR_UNSUPPORTED_TYPESCRIPT_SYNTAX'].includes(error.code)) {
            continue;
        }
        throw error;
    }
    try {
        new SourceTextModule(javascript);
    } catch (error) {
        if (!(error instanceof SyntaxError)) throw error;
        if (/^Identifier '.+' has already been declared$/.test(error.message)) {
            console.error(`${path}: ${error.message}`);
            process.exitCode = 1;
        }
    }
}
"""


def git(*args):
    return subprocess.check_output(["git", *args])


def blob(revision, path):
    return git("show", f"{revision}:{path}")


def offline_snapshot(revision):
    module = ast.parse(blob(revision, PIN))
    digest = next((
        node.value.value for node in module.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "DIGEST" for target in node.targets)
        and isinstance(node.value, ast.Constant)
    ), None)
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError(f"{PIN}: expected a pinned offline copy digest")

    cache_root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    cache = cache_root / "buildplay-pre-push" / f"{digest}.gz"
    try:
        with cache.open("rb") as stream:
            data = stream.read(SNAPSHOT_LIMIT + 1)
    except FileNotFoundError:
        data = b""
    if len(data) > SNAPSHOT_LIMIT or hashlib.sha256(data).hexdigest() != digest:
        with urlopen(f"https://buildplay.fun/v2/offline-copy/{digest}", timeout=2) as response:
            data = response.read(SNAPSHOT_LIMIT + 1)
        if len(data) > SNAPSHOT_LIMIT or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Offline copy download does not match its pin")
        cache.parent.mkdir(parents=True, exist_ok=True)
        # The hook runs under the same VM lock in every worktree.
        cache.write_bytes(data)

    with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
        limit = 8 * 1024 * 1024
        payload = stream.read(limit + 1)
        if len(payload) > limit:
            raise ValueError("Offline copy exceeds the pre-push size limit")
    return json.loads(payload)


def check_offline_copy(revision):
    with tempfile.TemporaryDirectory(prefix="buildplay-policy-") as directory:
        root = Path(directory)
        for path in POLICY_FILES:
            destination = root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(blob(revision, path))
        subprocess.run(["env", "-u", "NODE_OPTIONS", "node", str(root / POLICY_SYNC), "--check"], check=True)
        blocks = json.loads((root / POLICY).read_bytes())["blocks"]

    snapshot = offline_snapshot(revision)
    english = json.loads(blob(revision, ENGLISH))
    errors = []
    for locale in LOCALES:
        catalog = snapshot["catalogs"].get(locale, {})
        for key in sorted(english.keys() ^ catalog.keys()):
            errors.append(f"{locale}: {'missing' if key in english else 'obsolete'} message {key}")
        for key in english.keys() & catalog.keys():
            translation = catalog[key]
            if (not isinstance(translation, str) or not translation.strip()
                    or set(PLACEHOLDER.findall(english[key])) != set(PLACEHOLDER.findall(translation))):
                errors.append(f"{locale}: empty message or incorrect placeholders for {key}")

        for block in blocks:
            phrase = block["text"]
            translation = snapshot["copy"].get(phrase, {}).get(locale)
            if (not isinstance(translation, str) or not translation.strip()
                    or sorted(PLACEHOLDER.findall(phrase)) != sorted(PLACEHOLDER.findall(translation))):
                errors.append(f"{locale}: missing, empty or incorrect offline privacy translation for {phrase!r}")
    if errors:
        for error in errors[:12]:
            print(error, file=sys.stderr)
        if len(errors) > 12:
            print(f"{len(errors) - 12} more offline copy errors.", file=sys.stderr)
        raise ValueError(f"Refresh the offline dictionaries and update the pin in {PIN}")


def unchecked_specs(source):
    """Find the direct, unguarded importlib pattern without importing any tests."""
    if "spec_from_file_location" not in source:
        return {}
    found = {}
    for scope in ast.walk(ast.parse(source)):
        if not isinstance(scope, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for first, second in zip(scope.body, scope.body[1:]):
            match first, second:
                case (ast.Assign(targets=[ast.Name(id=spec)], value=ast.Call(func=create)),
                      ast.Assign(value=ast.Call(func=load, args=[ast.Name(id=argument)]))):
                    if (spec == argument
                            and ast.unparse(create) in ("spec_from_file_location", "importlib.util.spec_from_file_location")
                            and ast.unparse(load) in ("module_from_spec", "importlib.util.module_from_spec")):
                        name = scope.name if not isinstance(scope, ast.Module) else "<module>"
                        found.setdefault(name, []).append((first.lineno, spec))
    return found


def check_test_loaders(base, path, source):
    current = unchecked_specs(source)
    if not current:
        return
    # Existing tests have a Pyright allowance. Compare by function so line
    # shifts don't block unrelated changes or conceal a new unchecked test.
    previous = git("ls-tree", "-z", base, "--", f":(literal){path}")
    old = unchecked_specs(blob(base, path).decode("utf-8")) if previous.startswith(b"100") else {}
    for name, calls in current.items():
        if len(calls) > len(old.get(name, [])):
            line, spec = calls[-1]
            raise ValueError(f"{path}:{line} in {name}: guard the import before module_from_spec "
                             f"with 'assert {spec} is not None and {spec}.loader is not None'")


def diff_base(remote_revision):
    base = remote_revision if remote_revision.strip("0") else "refs/remotes/origin/main"
    if subprocess.run(["git", "cat-file", "-e", f"{base}^{{commit}}"],
                      stderr=subprocess.DEVNULL).returncode:
        base = "refs/remotes/origin/main"
    return base


def changed_files(revision, base):
    paths = git("diff", "--no-renames", "--name-only", "-z", base, revision, "--")
    return {os.fsdecode(path) for path in paths.split(b"\0") if path}


def check_revision(revision, remote_revision):
    base = diff_base(remote_revision)
    paths = changed_files(revision, base)
    if paths.intersection((PIN, ENGLISH, *POLICY_FILES)):
        check_offline_copy(revision)

    if not paths:
        return
    storage = runpy.run_path(str(Path(__file__).with_name("check-device-storage.py")))
    portal_tests = {
        path for path in paths
        if Path(path).parent == PORTAL_TESTS and path.endswith(".test.ts")
    }
    python_tests = {path for path in paths if path.startswith("tests/test_") and path.endswith(".py")}
    candidates = [
        path for path in sorted(paths)
        if Path(path).suffix in storage["SOURCE"]
        and not {"tests", "e2e", "androidTest"}.intersection(Path(path).parts)
        and path != STORAGE_CHECK
    ]
    if candidates or portal_tests or python_tests:
        # List the surviving blobs in one call. Deletions and submodules are not source files.
        files = git("ls-tree", "-rz", "--format=%(objectmode) %(path)", revision, "--",
                    *(f":(literal){path}" for path in sorted(set(candidates) | portal_tests | python_tests)))
        failures = 0
        test_sources = []
        for entry in files.split(b"\0"):
            mode, _, filename = entry.partition(b" ")
            if mode in (b"100644", b"100755"):
                path = os.fsdecode(filename)
                source = blob(revision, path).decode("utf-8")
                if path in python_tests:
                    check_test_loaders(base, path, source)
                elif path in portal_tests:
                    test_sources.append((path, source))
                else:
                    failures += not storage["check"](Path(path), source)
        if failures:
            raise ValueError("Device storage access check failed")
        if test_sources and subprocess.run(
            ["env", "-u", "NODE_OPTIONS", "node", "--disable-warning=ExperimentalWarning",
             "--experimental-vm-modules", "-e", CHECK_PORTAL_TEST_BINDINGS],
            input=json.dumps(test_sources).encode(),
        ).returncode:
            raise ValueError("Portal test binding check failed")


def main():
    checked = set()
    for line in sys.stdin:
        _, revision, remote_ref, remote_revision = line.split()
        if not remote_ref.startswith("refs/heads/") or not revision.strip("0"):
            continue
        if (revision, remote_revision) not in checked:
            check_revision(revision, remote_revision)
            checked.add((revision, remote_revision))
            print(f"BuildPlay pre-push checks passed for {revision[:12]}.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"BuildPlay pre-push: {exc}")
