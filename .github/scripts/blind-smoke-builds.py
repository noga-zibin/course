"""Prepare a blind smoke run from two successful main CI builds."""

import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import tarfile
import zipfile


REPOSITORY = "yoav-zibin/course"
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_TAR = 64 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def api(path, *, binary=False):
    flags = ["--allow-escape-sequences"] if binary else []
    data = subprocess.check_output(["gh", "api", *flags, f"repos/{REPOSITORY}/{path}"])
    return data if binary else json.loads(data)


def verified_run(run_id):
    run = api(f"actions/runs/{run_id}")
    require(run["id"] == int(run_id) and
            run["repository"]["full_name"] == run["head_repository"]["full_name"] == REPOSITORY,
            "Unexpected run or repository")
    expected = dict(name="CI/CD", path=".github/workflows/ci.yml", event="push",
                    head_branch="main", status="completed", conclusion="success")
    require(all(run[key] == value for key, value in expected.items()), "Expected successful main push CI")
    sha = run["head_sha"]
    require(re.fullmatch(r"[0-9a-f]{40}", sha), "Invalid commit")
    comparison = api(f"compare/{sha}...main")
    require(comparison["merge_base_commit"]["sha"] == sha and comparison["status"] in ("ahead", "identical"),
            "CI commit is outside main history")
    listing = api(f"actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    require(listing["total_count"] == len(listing["jobs"]), "Incomplete CI job list")
    for name in ("Shared portal and web build", "production-runtime", "unit-tests", "ui-tests"):
        jobs = [j for j in listing["jobs"] if j["name"] == name]
        require(len(jobs) == 1 and jobs[0]["head_sha"] == sha and jobs[0]["conclusion"] == "success",
                f"Missing successful CI job for {name}")
    return run


def portal_archive(run):
    listing = api(f"actions/runs/{run['id']}/artifacts?per_page=100")
    require(listing["total_count"] == len(listing["artifacts"]), "Incomplete artifact list")
    matches = [item for item in listing["artifacts"] if item["name"] == "BuildPlay-web"]
    require(len(matches) == 1 and not matches[0]["expired"], "Expected one unexpired BuildPlay-web artifact")
    artifact = matches[0]
    origin = artifact["workflow_run"]
    require(origin["id"] == run["id"] and origin["head_sha"] == run["head_sha"] and
            origin["head_branch"] == "main" and
            origin["repository_id"] == origin["head_repository_id"] == run["repository"]["id"],
            "Portal artifact does not belong to the selected CI run")
    require(0 < artifact["size_in_bytes"] <= MAX_ARCHIVE, "Invalid artifact size")
    archive = api(f"actions/artifacts/{artifact['id']}/zip", binary=True)
    require(len(archive) == artifact["size_in_bytes"] and artifact["digest"] == "sha256:" + digest(archive),
            "Portal ZIP does not match GitHub metadata")
    with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
        member, = zipped.infolist()
        require(member.orig_filename == "portal-web.tar.gz" and 0 < member.file_size <= MAX_ARCHIVE
                and stat.S_IFMT(member.external_attr >> 16) in (0, stat.S_IFREG), "Unexpected ZIP member")
        with gzip.GzipFile(fileobj=zipped.open(member)) as compressed:
            payload = compressed.read(MAX_TAR + 1)
    require(len(payload) <= MAX_TAR, "Portal tarball expands beyond the size limit")
    return artifact, payload


def portal_files(payload, sha):
    # Validate everything before creating the app. Never restore archive links or permissions.
    seen, files = set(), {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as tar:
        for item in tar:
            path = PurePosixPath(item.name)
            require(path.parts[:1] == ("app",) and ".." not in path.parts and "\\" not in item.name
                    and str(path) == item.name and path not in seen, "Unsafe or duplicate Portal path")
            seen.add(path)
            require(len(seen) <= 10000 and path.suffix.lower() != ".map", "Unexpected Portal contents")
            if item.isdir():
                continue
            require(item.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and not item.issparse()
                    and len(path.parts) > 1 and 0 <= item.size <= MAX_TAR, "Expected regular app files")
            source = tar.extractfile(item)
            if source is None:
                raise ValueError("Missing Portal file content")
            with source:
                files[str(path.relative_to("app"))] = source.read()
    require(PurePosixPath("app") in seen and "index.html" in files and "previous-entry.json" not in files,
            "Expected a clean Portal build")
    require(json.loads(files["version.json"])["commit"] == sha, "Portal version mismatch")
    entry = json.loads(files["entry.json"])
    require(entry["scripts"], "Missing Portal startup scripts")
    for key, suffix in (("scripts", "js"), ("chunks", "js"), ("styles", "css")):
        urls = entry.get(key, [])
        require(isinstance(urls, list), "Invalid Portal entry")
        for url in urls:
            require(re.fullmatch(rf"/static/app/_expo/static/{suffix}/web/[A-Za-z0-9._-]+\.{suffix}", url)
                    and url.removeprefix("/static/app/") in files, "Invalid or missing Portal entry asset")
    return files


def main():
    require(os.environ["GITHUB_REPOSITORY"] == REPOSITORY and os.environ["GH_TOKEN"], "Expected course CI")
    ids = [os.environ[key] for key in ("HOST_CI_RUN_ID", "PORTAL_CI_RUN_ID")]
    require(all(re.fullmatch(r"[1-9][0-9]{0,19}", value) for value in ids), "Expected two numeric CI run IDs")
    host, portal = map(verified_run, ids)
    artifact, payload = portal_archive(portal)
    files = portal_files(payload, portal["head_sha"])
    hashes = {name: digest(data) for name, data in files.items()}
    identity = dict(host_ci_run_id=host["id"], host_attempt=host["run_attempt"], host_sha=host["head_sha"],
                    portal_ci_run_id=portal["id"], portal_attempt=portal["run_attempt"], portal_sha=portal["head_sha"],
                    artifact_id=artifact["id"], artifact_sha256=artifact["digest"].removeprefix("sha256:"),
                    portal_assets_sha256=hashes["entry.json"], app_files=hashes,
                    app_tree_sha256=digest(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()))

    root = Path(os.environ["RUNNER_TEMP"])
    app = root / "app"
    app.mkdir()
    for name, data in files.items():
        target = app / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
    evidence = root / "blind-portal"
    evidence.mkdir(exist_ok=True)
    require(not evidence.is_symlink(), "Expected a regular evidence directory")
    with (evidence / "identity.json").open("x") as stream:
        print(json.dumps(identity, indent=2, sort_keys=True), file=stream)
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"host_sha={host['head_sha']}", file=output)


if __name__ == "__main__":
    main()
