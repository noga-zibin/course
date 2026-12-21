"""Inspect revisions and publish a verified change from stdin. Never print private payloads."""
import argparse
import json
import sys

from game_platform import agent_content
from game_platform.firebase_runtime import connect, relative
from game_platform.runtime_vm import plan


def merge(current, patch):
    if not isinstance(current, dict) or not isinstance(patch, dict):
        return patch
    return {**current, **{key: merge(current.get(key), value) for key, value in patch.items()}}


def change(runtime, section, revision, *, name=None, restore=None, stream=None):
    actual, before = runtime.read(section)
    if actual != revision:
        raise ValueError("Refresh the revision before editing")
    if restore:
        _, value = runtime.read(section, restore)
    elif section == "reference":
        name = relative(name).as_posix()
        if name in before["media"] or name.startswith("."):
            raise ValueError("Expected a reference file")
        text = stream.read().decode()
        if not text.strip():
            raise ValueError("Empty reference")
        value = {**before, "files": {**before["files"], name: text}}
    else:
        patch = json.load(stream)
        if not isinstance(patch, dict) or not patch:
            raise ValueError("Expected a nonempty object")
        value = merge(before, patch)
    if section == "settings":
        runtime.validate_settings(value)
    elif section == "reference":
        agent_content.validate(value["files"])
        for path, old in before["files"].items():
            if path.startswith("prompts/"):
                new = value["files"][path]
                if not new.strip() or agent_content.tokens(new) != agent_content.tokens(old):
                    raise ValueError("Invalid template fields")
    else:
        plan(value["system"], initial=True)
        plan(value["home"], user=True, initial=True)
    if before == value:
        return revision
    return runtime.publish(section, value, revision)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("section", choices=("reference", "settings", "jobs"))
    parser.add_argument("--base", help="Expected current revision. Omit to show the current revision.")
    option = parser.add_mutually_exclusive_group()
    option.add_argument("--put", help="Reference path to replace with UTF-8 stdin")
    option.add_argument("--patch", action="store_true", help="Merge JSON stdin into settings or jobs")
    option.add_argument("--restore", help="Publish a previously verified revision")
    args = parser.parse_args()
    editing = bool(args.put or args.patch or args.restore)
    if (editing != bool(args.base) or (args.put and args.section != "reference")
            or (args.patch and args.section == "reference")):
        parser.error("Use --base with --restore, --put for reference files or --patch for settings/jobs")
    try:
        runtime = connect()
        if editing:
            revision = change(runtime, args.section, args.base, name=args.put, restore=args.restore,
                              stream=sys.stdin.buffer)
            print(revision)
            if args.section == "reference":
                runtime.hydrate(validate=agent_content.validate)
        else:
            print(runtime.read(args.section)[0])
    except Exception as error:
        raise SystemExit(f"Runtime operation failed ({type(error).__name__}). Check revision and input.") from None


if __name__ == "__main__":
    main()
