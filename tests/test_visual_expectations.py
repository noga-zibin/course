"""Guard both VM release paths and the screenshot comparison contract."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import re

from PIL import Image
import pytest


ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("screens", ROOT / "scripts/visual-expect/screens.py")
screens = module_from_spec(spec)
spec.loader.exec_module(screens)


def test_web_comparisons_gate_both_deployments_independently_of_daily_device_checks():
    workflows = ROOT / ".github/workflows"
    main = (workflows / "ci.yml").read_text()
    manual = (workflows / "deploy-tested.yml").read_text()
    assert "needs: [unit-tests, ui-tests, python-types, production-runtime, web-visuals]" in main.split("\n  deploy:\n")[1]
    for child in ("paired-visual", "chat-visual", "visual-expect"):
        block = re.split(r"\n  [a-z]", main.split(f"uses: ./.github/workflows/{child}.yml", 1)[1], maxsplit=1)[0]
        assert "web_only: true" in block and "revision:" not in block
    gate = main.split("\n  web-visuals:\n")[1].split("\n  deploy:\n")[0]
    assert "name: Visual expectations" in gate and "needs: [paired, chat, compare]" in gate
    assert "success/success/success" in gate and "continue-on-error" not in gate
    assert "'Visual expectations', 'chat / web'" in manual
    assert "paired / capture (web, {size})" in manual and "compare / compare ({size})" in manual
    for workflow in (main, manual):
        assert "post-release-visuals.yml" not in workflow
    native = (workflows / "portal-apps.yml").read_text()
    dispatch = native.split("\n  queue-visuals:\n")[1]
    assert "needs: [android-portal, ios-smoke]" in dispatch
    assert "github.event_name == 'schedule'" in dispatch
    assert "gh workflow run post-release-visuals.yml" in dispatch
    assert '-f revision="$GITHUB_SHA" -f daily_build="$GITHUB_RUN_ID"' in dispatch
    assert "gh workflow run chat-visual.yml" in dispatch
    assert '-f daily_revision="$GITHUB_SHA" -f build_run="$GITHUB_RUN_ID"' in dispatch
    assert "  schedule:" not in (workflows / "chat-visual.yml").read_text()
    review = (workflows / "post-release-visuals.yml").read_text()
    concurrency = review.split("\nconcurrency:\n", 1)[1].split("\npermissions:", 1)[0]
    assert "group: post-release-visuals-${{ github.ref }}-${{ inputs.benchmark && 'benchmark' || 'release' }}" in concurrency
    assert "cancel-in-progress: false" in concurrency and "queue: max" not in concurrency
    assert "needs: [paired, chat, sheets, compare]" in review
    assert "matched_sizes: true" in review and "sizes: all" in review
    for flag in ("share_simulators", "xctest"):
        assert re.search(rf"^      {flag}:\n        description: .+\n        type: boolean\n        default: true$", review, re.M)
    assert "prepared_bundle: true" in review and "prepared_chat: true" in review
    assert review.count("share_simulators: ${{ inputs.share_simulators }}") == 3
    assert review.count("${{ needs.fixtures.outputs.source }}") == 2
    assert "xctest: ${{ inputs.xctest }}" in review
    assert "benchmark_build: ${{ inputs.benchmark && inputs.benchmark_build || '' }}" in review
    assert review.count("inputs.benchmark_build") == 1
    assert "daily_build: ${{ !inputs.benchmark && inputs.daily_build || '' }}" in review
    assert "needs: [paired, chat]" in review.split("\n  sheets:\n")[1].split("\n  compare:\n")[0]
    assert "needs: [paired, chat]" in review.split("\n  compare:\n")[1]
    for name in ("paired-visual", "chat-visual", "paired-sheets", "visual-expect"):
        assert f"uses: ./.github/workflows/{name}.yml" in review
        child = (workflows / f"{name}.yml").read_text()
        assert "continue-on-error: ${{ inputs.revision != '' }}" in child
        assert "Post-release visual warning" in child


def test_deploy_rechecks_main_between_source_maps_and_ssh(tmp_path):
    import os
    import subprocess

    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    deploy = workflow.split("\n  deploy:\n", 1)[1]
    first, rebuild, publish = deploy.split("run: bash deploy/check-main.sh")
    assert "id: before_maps" in first
    assert rebuild.index("deploy/check_portal_source_maps.py") < rebuild.index("id: revision")
    assert "if: steps.before_maps.outputs.current == 'true'" in rebuild.split("id: revision")[1]
    assert "Deploy over SSH" in publish and "Verify deployed service health" in publish
    for step in publish.split("\n      - name: ")[1:]:
        assert "if: steps.revision.outputs.current == 'true'" in step

    gh = tmp_path / "gh"
    gh.write_text("""#!/bin/bash
[[ "$*" == "api repos/example/repo/git/ref/heads/main --jq .object.sha" ]] || exit 2
echo "$MAIN"
exit "$STATUS"
""")
    gh.chmod(0o755)
    tested = "a" * 40
    output = tmp_path / "output"
    env = dict(os.environ, GITHUB_REPOSITORY="example/repo", GITHUB_SHA=tested,
               GITHUB_OUTPUT=str(output), PATH=f"{tmp_path}:{os.environ['PATH']}")

    def check(main, status=0):
        output.write_text("")
        result = subprocess.run(["bash", ROOT / "deploy/check-main.sh"],
                                env=dict(env, MAIN=main, STATUS=str(status)), capture_output=True)
        return result.returncode, output.read_text().strip()

    assert check(tested) == (0, "current=true")
    assert check("b" * 40) == (0, "current=false")
    assert check("") == (1, "")
    assert check(tested, status=3) == (3, "")


@pytest.mark.parametrize("requested, expected, inspected", [
    ("", "202", ["303", "202"]),
    ("101", "101", ["101"]),
    ("303", "", ["303"]),
])
def test_visual_build_prefers_newest_complete_run_and_respects_pins(tmp_path, requested, expected, inspected):
    import os
    import subprocess
    from textwrap import dedent

    # The stale build also has both binaries. The newest run is archive-only.
    gh = tmp_path / "gh"
    gh.write_text(dedent("""\
        #!/bin/bash
        set -eu
        [[ "$1" == api ]]
        if [[ "$2" == 'repos/example/repo/actions/workflows/portal-apps.yml/runs?branch=main&status=success&per_page=100&page=1' ]]; then
            [[ -z "$PIN" ]]
            echo '{"workflow_runs":[{"run_number":1,"id":101},{"run_number":3,"id":303},{"run_number":2,"id":202}]}'
        else
            [[ "$2" == --paginate && "$3" =~ /runs/([0-9]+)/artifacts ]]
            run=${BASH_REMATCH[1]}
            echo "$run" >> inspected
            if [[ "$run" != 303 ]]; then
                printf '%s\\n' BuildPlay-android-apk BuildPlay-ios-simulator
            fi
        fi
    """))
    gh.chmod(0o755)
    env = dict(os.environ, GITHUB_REPOSITORY="example/repo", PIN=requested,
               PATH=f"{tmp_path}:{os.environ['PATH']}")
    result = subprocess.run(["bash", ROOT / "scripts/visual-expect/portal-build.sh", requested],
                            cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == (0 if expected else 1), result.stderr
    assert result.stdout.strip() == expected
    assert (tmp_path / "inspected").read_text().splitlines() == inspected


@pytest.mark.parametrize("suite", ["paired", "chat"])
def test_native_input_mismatch_reports_the_build_without_exporting_it(suite, tmp_path):
    import subprocess
    from textwrap import dedent

    workflow = (ROOT / f".github/workflows/{suite}-visual.yml").read_text()
    source = workflow.split("- id: source\n", 1)[1].split("\n      - ", 1)[0]
    script = dedent(source.split("run: |\n", 1)[1])
    # Exercise the workflow's error handling without querying GitHub.
    setup = """
        RUN=123 CHECK_BUILDS=false GITHUB_REPOSITORY=example/repo GITHUB_SHA=workflow-sha
        GITHUB_SERVER_URL=https://github.com GITHUB_OUTPUT=output GITHUB_STEP_SUMMARY=summary
        gh() { echo build-sha; }
        git() {
            case "$1" in
                show)
                    [[ "$2" == "workflow-sha:scripts/visual-expect/portal-build.sh" ]] || return 99
                    echo 'echo "$1"'
                    ;;
                rev-parse) echo deployed-sha ;;
                merge-base) return 0 ;;
                diff) return "$DIFF_STATUS" ;;
                *) exit 99 ;;
            esac
        }
    """
    for status in (1, 128, 0):
        result = subprocess.run(["bash", "-eu", "-c", f"DIFF_STATUS={status}\n" + setup + script],
                                cwd=tmp_path, capture_output=True, text=True)
        assert result.returncode == status, result.stderr
        if status:
            assert not (tmp_path / "output").exists()
        else:
            assert (tmp_path / "output").read_text() == "run=123\n"
    summary = (tmp_path / "summary").read_text()
    assert summary.count("Portal apps 123") == 1
    assert "build-sha" in summary and "deployed-sha" in summary


@pytest.mark.parametrize("workflow", ["paired-visual", "chat-visual", "portal-interactions", "portal-android-responses"])
def test_native_compatibility_after_removing_the_two_guides(workflow, tmp_path):
    import subprocess

    source = (ROOT / f".github/workflows/{workflow}.yml").read_text()
    # Use the real workflow pathspec, including shell expansion, against a
    # disposable index. The guide deletions coexist with every later change.
    commands = source.replace("\\\n", " ").splitlines()
    diff, = [line for line in commands if "git diff --exit-code" in line and "frontends/portal/{" in line]
    paths = diff.split(" -- ", 1)[1].split(" || ", 1)[0]
    portal = tmp_path / "frontends/portal"
    guides = [portal / "modules/game-runtime/README.md", portal / "patches/README.md"]
    for path in guides:
        path.parent.mkdir(parents=True)
        path.write_text("Guide")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    tree = subprocess.check_output(["git", "write-tree"], cwd=tmp_path, text=True).strip()
    for path in guides:
        path.unlink()

    def status():
        subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
        return subprocess.run(["bash", "-eu", "-c", f"git diff --cached --quiet {tree} -- {paths}"],
                              cwd=tmp_path).returncode

    assert status() == 0
    inputs = ["modules/game-runtime/runtime.cpp", "modules/game-runtime/other.md", "package-lock.json"]
    if workflow.endswith("-visual"):
        inputs.append("patches/accessibility.json")
    for name in inputs:
        path = portal / name
        path.write_text("changed")
        assert status() == 1, name
        path.unlink()


@pytest.mark.parametrize("suite", ["paired", "chat"])
def test_fixture_cache_excludes_exports_and_captures(suite):
    workflow = (ROOT / f".github/workflows/{suite}-visual.yml").read_text()
    cache = workflow.split("- name: Reuse Metro transforms")[1].split("\n      - ")[0]
    assert "if: inputs.bundle_only" in cache
    path = "${{ runner.temp }}/visual-metro"
    assert f"path: {path}\n" in cache
    assert f"EXPO_METRO_CACHE_OUTPUT_DIR: {path}\n" in workflow
    assert f"key: visual-metro-{suite}-" in cache
    assert "package*.json" in cache and "metro.config.*" in cache
    assert "restore-keys" not in cache
    assert "cache-hit" not in workflow


@pytest.mark.parametrize("failure", ["", "npm", "pip"])
def test_paired_export_requires_both_installs(tmp_path, failure):
    import subprocess
    from textwrap import dedent

    workflow = (ROOT / ".github/workflows/paired-visual.yml").read_text()
    export = workflow.split("- name: Export paired web and native fixtures", 1)[1]
    setup = dedent(export.split("run: |\n", 1)[1].split("python3 tools/restore-copy.py", 1)[0])
    (tmp_path / "frontends/portal").mkdir(parents=True)
    stubs = """
        npm() { [[ "$1" == ci && "$failure" != npm ]] && touch ../../node-ready; }
        pip() { [[ "$1" == install && "$failure" != pip ]] && touch python-ready; }
    """
    result = subprocess.run(["bash", "-eu", "-c", f"failure={failure}\n" + stubs + setup +
                             "\ntouch exporting"], cwd=tmp_path)
    assert (result.returncode == 0) == (not failure)
    assert (tmp_path / "exporting").exists() == (not failure)
    if not failure:
        assert (tmp_path / "node-ready").exists() and (tmp_path / "python-ready").exists()


def test_shared_inventory_uses_only_the_same_exported_ios_bundle():
    workflows = ROOT / ".github/workflows"
    paired = (workflows / "paired-visual.yml").read_text()
    chat = (workflows / "chat-visual.yml").read_text()
    assert "name: ios-inventory-bundle\n          path: ${{ runner.temp }}/review/ios.hbc" in paired
    assert "with: {name: ios-inventory-bundle, path: paired-bundle}" in chat
    assert "with: {name: paired-export, path: bundle}" in paired
    assert 'cp bundle/ios.hbc "$app/main.jsbundle"' in (ROOT / "scripts/paired-visual/simulator.sh").read_text()


def test_xctest_preserves_the_complete_chat_journey():
    chat = ROOT / "scripts/chat-visual"
    flow = (chat / "flow.yaml").read_text()
    swift = (chat / "ios/ChatTests.swift").read_text()
    # The teardown diagnostic precedes the journey in source and runs only on failure.
    assert re.search(r'if let run = testRun, run\.totalFailureCount > 0 \{\s*capture\("failure", settle: 0\)', swift)
    stages = re.findall(r'^\s*- takeScreenshot: (\S+)$', flow, re.M)
    assert re.findall(r'^\s*capture\("([^"]+)"', swift, re.M) == ["failure", *stages]
    # A screenshot RPC can jump directly to teardown. Verify the order in
    # which the driver invokes steps, and that resuming at the next step
    # cannot skip assertions or gestures after the interrupted request.
    order = swift.split("var steps = [", 1)[1].split("].makeIterator()", 1)[0]
    steps = re.findall(r'\w+', order)
    assert len(steps) == len(set(steps)) == len(stages)
    for step, stage in zip(steps, stages):
        body = swift.split(f"private func {step}() {{", 1)[1].split("\n    }", 1)[0]
        assert body.strip().splitlines()[-1].strip().startswith(f'capture("{stage}"')
    assert "keyboard.frame.minY" in swift and "app.frame.contains(control.frame)" in swift
    assert "XCUIScreen.main.screenshot()" in swift


@pytest.mark.parametrize(("device", "stage"), [("ipad", "06-video-viewer"), ("wide", "07-audio")])
def test_held_chat_frame_requires_an_explicit_request_for_each_sample(tmp_path, monkeypatch, device, stage):
    import subprocess

    spec = spec_from_file_location("checkpoints", ROOT / "scripts/chat-visual/ios/capture-checkpoints.py")
    assert spec is not None and spec.loader is not None
    host = module_from_spec(spec)
    spec.loader.exec_module(host)
    assert stage in host.HELD_STAGES[device]
    ready = tmp_path / f"chat-host-{stage}.ready"
    frame = ready.with_suffix(".png")
    samples = []

    def screenshot(command, **kwargs):
        assert not ready.exists() and not frame.exists()
        assert command[:-1] == ["xcrun", "simctl", "io", "device", "screenshot"]
        assert kwargs == {"check": True, "timeout": 90}
        samples.append(command[-1])
        Path(command[-1]).write_bytes(b"banner" if len(samples) == 1 else b"clear")

    monkeypatch.setattr(subprocess, "run", screenshot)
    for expected in (b"banner", b"clear"):
        ready.touch()
        host.capture_if_requested("device", tmp_path, stage)
        host.capture_if_requested("device", tmp_path, stage)
        assert frame.read_bytes() == expected
        frame.unlink()
    assert len(samples) == 2

    def timeout(command, **kwargs):
        Path(command[-1]).write_bytes(b"partial")
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    ready.touch()
    host.capture_if_requested("device", tmp_path, stage)
    assert not ready.exists() and not frame.exists()
    assert not (tmp_path / f"chat-host-{stage}-pending.png").exists()
    assert ready.with_suffix(".error").read_text() == f"CoreSimulator failed to capture {stage} (timed out after 90s)"


def test_ipad_host_capture_requires_a_complete_successful_journey(tmp_path, monkeypatch):
    import subprocess
    import sys

    chat = ROOT / "scripts/chat-visual"
    stages = re.findall(r'^\s*- takeScreenshot: (\S+)$', (chat / "flow.yaml").read_text(), re.M)
    assert stages[-1] == "07-audio-viewer"
    driver = (chat / "ios/run.sh").read_text()
    export = driver.split('python3 - "$work/proofs" ', 1)[1].split("\n", 1)[1].split("\nPY\n", 1)[0]
    shots = tmp_path / "shots"
    shots.mkdir()
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("DEVICE", "ipad")
    monkeypatch.setenv("MATCHED_SIZES", "true")
    captures = []

    def screenshot(command, **kwargs):
        assert command[:-1] == ["xcrun", "simctl", "io", "device", "screenshot"]
        assert kwargs["check"]
        captures.append(command[-1])
        Path(command[-1]).write_bytes(b"audio viewer")

    monkeypatch.setattr(subprocess, "run", screenshot)
    (tmp_path / "frame").write_bytes(b"earlier")
    early = [dict(suggestedHumanReadableName=f"chat-frame-{s}.png", exportedFileName="frame")
             for s in stages[:-1]]
    receipt = dict(suggestedHumanReadableName="chat-proof-tablet-audio-ready_1")
    banner = dict(suggestedHumanReadableName="chat-banner-06-video-viewer-1_0_ID.png", exportedFileName="frame")

    def collect(items, status="0"):
        (tmp_path / "manifest.json").write_text(json.dumps([{"attachments": items}]))
        monkeypatch.setattr(sys, "argv", ["-", str(tmp_path), str(shots), "device", status])
        exec(export, {})

    without_video = [item for item in early if "06-video-viewer" not in item["suggestedHumanReadableName"]]
    for invalid in (early, early + [receipt, receipt], early[1:] + [receipt], without_video + [banner, receipt]):
        with pytest.raises(SystemExit, match="Quick Look receipt"):
            collect(invalid)
    with pytest.raises(SystemExit, match="Missing checkpoints"):
        collect(early + [receipt], status="1")
    assert not captures
    collect(early + [banner, receipt])
    assert (shots / "diagnostics/banner-06-video-viewer-1.png").read_bytes() == b"earlier"
    assert len(captures) == 1
    assert (shots / "07-audio-viewer.png").read_bytes() == b"audio viewer"

    (shots / "07-audio-viewer.png").unlink()
    captures.clear()

    def timed_out(command, **kwargs):
        captures.append(command)
        Path(command[-1]).write_bytes(b"incomplete frame")
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timed_out)
    with pytest.raises(SystemExit, match="CoreSimulator timed out .* capturing 07-audio-viewer"):
        collect(early + [receipt])
    assert len(captures) == 1
    assert not (shots / "07-audio-viewer.png").exists()
    assert sorted(p.stem for p in shots.glob("*.png")) == sorted(stages[:-1])
    assert "07-audio-viewer" in (shots / "xctest-errors.log").read_text()


def test_xctest_cache_only_reuses_matching_test_products():
    workflow = (ROOT / ".github/workflows/chat-visual.yml").read_text()
    cache = workflow.split("- name: Reuse the exact XCTest driver")[1].split("      - if:")[0]
    assert "path: ${{ runner.temp }}/chat-test/build/Build/Products\n" in cache
    key = next(line for line in cache.splitlines() if "key:" in line)
    for part in ("runner.arch", "steps.toolchain.outputs.build", "matrix.device", "hashFiles('scripts/chat-visual/ios/**')"):
        assert part in key
    assert "restore-keys" not in cache
    driver = (ROOT / "scripts/chat-visual/ios/run.sh").read_text()
    assert "xcodebuild test-without-building -xctestrun" in driver
    assert 'simctl launch "$sim"' in driver


@pytest.mark.parametrize("channel", range(3))
def test_screen_contrast_uses_exact_channel_range_inside_client_area(channel):
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    image = Image.new("RGBA", (600, 700), (0, 0, 0, 255))
    box = (0, 50, 600, 650)
    image.paste("white", (0, 0, 600, 50))
    assert notice.has_contrast(image)
    assert not notice.has_contrast(image, box)
    pixel = [0, 0, 0, 0]
    for value in (32, 33):
        pixel[channel] = value
        # Outside the sample, inside the client region. Alpha varies too.
        image.putpixel((599, 649), tuple(pixel))
        assert notice.has_contrast(image, box) == (value > 32)


def test_focused_inventory_keeps_the_before_frame_for_each_action(tmp_path):
    import shutil
    import subprocess

    source = ROOT / "scripts/paired-visual"
    module = spec_from_file_location("notice", source / "notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    folder = tmp_path / "scripts/paired-visual"
    folder.mkdir(parents=True)
    shutil.copy(source / "cases.json", folder)
    subprocess.run(["bash", source / "recovery.sh"], cwd=tmp_path, check=True)
    inventory = json.loads((folder / "cases.json").read_text())
    earlier = set()
    for section in inventory.values():
        for key in section:
            if key in ("shop+Manage equipped items", "shop+Search the shop=bee"):
                # Both reference frames show the Bee favorited earlier.
                assert "shop+store-favorite-avatar-bee" in earlier
            if key in notice.PRE_ACTION:
                assert notice.PRE_ACTION[key] in earlier, key
            if key.startswith(("build+What", "build-failed+", "build-queued+")):
                assert "build-loading" in earlier
            earlier.add(key)
    assert {"platform-saved-payout", "platform-saved-timer", "platform-edge-edit", "avatars",
            "platform-edge-stakes+Invite your friends to play+Match options+5 ✦+3 min",
            "login", "signin", "signin+Guest", "signin+Phone number", "signin+Email=sam@example.test",
            "signin+Email=sam@example.test+Send verification code", "platform-edge-region",
            "platform-edge-region+Choose phone country or region",
            "platform-edge-region+Choose phone country or region+Search countries or regions=Canada",
            "platform-edge-region+Choose phone country or region+Search countries or regions=No such place",
            "avatars-error", "shop+Manage equipped items", "shop+Search the shop=bee",
            "platform-edge-edit+Request account deletion",
            "platform-edge-edit-disconnect+Request account deletion"} <= earlier


def test_reference_inventory_covers_every_target():
    keys, stages = screens.inventory()
    expected = {screens.slug(key) for key in keys} | {"chat-" + stage for stage in stages}
    approved = screens.ROOT / "approved"
    assert set(screens.LAYOUTS) == {"phone", "tablet", "laptop"}
    assert set(screens.PLATFORMS) == {"web", "ios", "android"}
    for size in screens.LAYOUTS:
        for platform in screens.PLATFORMS:
            assert {p.stem for p in (approved / size / platform).glob("*.webp")} == expected


def test_unrelated_additions_cannot_replace_a_missing_daily_capture(tmp_path):
    groups = json.loads((ROOT / "scripts/paired-visual/cases.json").read_text())
    while len(groups["Daily play"]) >= screens.MINIMUM_CASES["Daily play"]:
        key, title = groups["Daily play"].popitem()
        groups["Matches"][key] = title
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(groups))
    with pytest.raises(ValueError, match="Daily play"):
        screens.cases(path, check_coverage=True)


def test_ipad_date_descenders_do_not_hide_client_changes():
    before = Image.new("RGB", (820, 1180), "navy")
    after = before.copy()
    after.putpixel((94, 21), (255, 255, 255))
    assert screens.compare(before, after, "ios")[0] is None
    assert screens.compare(before, after, "web")[0] == 1
    after.putpixel((94, 22), (255, 255, 255))
    after.putpixel((177, 21), (255, 255, 255))
    assert screens.compare(before, after, "ios")[0] == 2


@pytest.mark.parametrize("channel", range(3))
def test_clean_comparison_skips_mask_but_detects_single_channel_change(channel, monkeypatch):
    before = Image.new("RGB", (393, 852), (10, 30, 50))
    after = Image.new("RGB", before.size, (18, 22, 58))
    with monkeypatch.context() as patch:
        patch.setattr(screens.ImageChops, "lighter", lambda *_: pytest.fail("Unnecessary mask"))
        assert screens.compare(before, after, "web") == (None, None)
    corner = (392, 851)
    color = list(before.getpixel(corner))
    color[channel] -= 9
    after.putpixel(corner, tuple(color))
    pixels, mask = screens.compare(before, after, "web")
    assert pixels == 1
    assert mask.getbbox() == (392, 851, 393, 852)


def test_changes_are_blocking_and_references_are_read_only(tmp_path, monkeypatch):
    raw = tmp_path / "screen.png"
    ref = tmp_path / "expected/web/chat-02-keyboard.webp"
    ref.parent.mkdir(parents=True)
    image = Image.new("RGB", (1179, 1578), "navy")
    image.save(raw)
    monkeypatch.setattr(screens, "captures", lambda *_: [("web", "chat-02-keyboard", raw)])

    def compare(name):
        return screens.run("phone", tmp_path, ref.parent.parent, tmp_path / name)

    assert compare("new") == 1
    assert not ref.exists()
    ref.write_bytes((tmp_path / "new/current/web" / ref.name).read_bytes())
    original = ref.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(screens, "compare", lambda *_: pytest.fail("Redundant pixel comparison"))
        assert compare("same") == 0
    assert (tmp_path / "same/current/web" / ref.name).read_bytes() == original
    image.paste("white", (900, 1200, 903, 1203))
    image.save(raw)
    assert compare("changed") == 1
    assert json.loads((tmp_path / "changed/changes.json").read_text()) == {"web/" + ref.name: 1}
    assert (tmp_path / "changed/diff/web" / ref.name).is_file()
    assert (tmp_path / "changed/before/web" / ref.name).read_bytes() == ref.read_bytes() == original
    image.resize((1179, 2556)).save(raw)
    with pytest.raises(ValueError, match="dimensions"):
        compare("wrong-size")
    raw.unlink()
    with pytest.raises(FileNotFoundError):
        compare("missing")


def test_web_gate_requires_chat_and_inventory_without_needing_native_devices(tmp_path, monkeypatch):
    monkeypatch.setattr(screens, "inventory", lambda: (["thread"], ["01-history"]))
    manifest = tmp_path / "comparison-sheets/cases.json"
    manifest.parent.mkdir()
    manifest.write_text('{"chat":{"thread":"Thread"}}')
    paired = tmp_path / "paired-web-phone"
    chat = tmp_path / "chat-web/web-iphone/01-history.png"
    paired.mkdir()
    chat.parent.mkdir(parents=True)
    raw = Image.new("RGB", (1179, 2556), "navy")
    raw.save(paired / "000.png")
    raw.save(chat)
    errors = paired / "errors.json"
    errors.write_text("[]")
    expected = tmp_path / "expected"
    for platform in screens.PLATFORMS:
        (expected / platform).mkdir(parents=True)
        for name in ("thread", "chat-01-history"):
            raw.resize((393, 852)).save(expected / platform / (name + ".webp"), lossless=True)

    def gate(name):
        return screens.run("phone", tmp_path, expected, tmp_path / name, web_only=True)

    assert gate("web") == 0
    assert screens.run("phone", tmp_path, expected, tmp_path / "all") == 1
    errors.write_text('[{"key":"thread","failure":"stale conversation"}]')
    assert gate("failed-action") == 1
    errors.write_text("[]")
    raw.paste("white", (0, 0, 3, 3))
    raw.save(chat)
    assert gate("changed") == 1
    assert (tmp_path / "changed/diff/web/chat-01-history.webp").is_file()
    chat.unlink()
    assert gate("missing") == 1
    assert json.loads((tmp_path / "missing/changes.json").read_text()) == {
        "web/chat-01-history.webp": "missing capture"
    }


def test_unavailable_suggestions_cannot_use_a_photo_of_the_inbox():
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    approved = screens.ROOT / "approved"
    for size in screens.LAYOUTS:
        for platform in screens.PLATFORMS:
            folder = approved / size / platform
            with Image.open(folder / "platform-chat-inbox.webp") as image:
                assert not notice.picker_error(image), folder
            with Image.open(folder / "platform-chat-games.webp") as image:
                assert notice.picker_error(image), folder
            for key, base in notice.PRE_ACTION.items():
                with Image.open(folder / (screens.slug(base)+".webp")) as before, \
                     Image.open(folder / (screens.slug(key)+".webp")) as after:
                    assert not notice.action_visible(key, before, before)
                    assert notice.action_visible(key, before, after), (folder, key)


def test_reordered_captures_cannot_be_relabelled(tmp_path):
    manifest = tmp_path / "comparison-sheets/cases.json"
    manifest.parent.mkdir()
    keys, _ = screens.inventory()
    keys[2], keys[4] = keys[4], keys[2]
    manifest.write_text(json.dumps({"states": dict.fromkeys(keys)}))
    with pytest.raises(ValueError, match="capture order"):
        list(screens.captures("phone", tmp_path))


def test_failed_paired_export_still_reports_chat_and_all_missing_frames(tmp_path, monkeypatch):
    workflow = (ROOT / ".github/workflows/paired-visual.yml").read_text()
    bundle = workflow.split("\n  capture:\n")[0]
    assert "uses: actions/checkout@v4\n        id: checkout" in bundle
    upload = bundle.split("name: paired-inventory")[0].rsplit("uses: actions/upload-artifact@v4", 1)[1]
    assert "!cancelled() && (inputs.web_only || inputs.revision != '') && steps.checkout.outcome == 'success'" in upload

    monkeypatch.setattr(screens, "inventory", lambda: (["thread"], ["01-history"]))
    manifest = tmp_path / "comparison-sheets/cases.json"
    manifest.parent.mkdir()
    manifest.write_text('{"chat":{"thread":"Thread"}}')
    expected = tmp_path / "expected"
    image = Image.new("RGB", (12, 20), "navy")
    monkeypatch.setattr(screens, "normalize", lambda path, *_: Image.open(path).convert("RGB"))
    for folder in ("chat-web/web-iphone", "chat-iphone", "chat-pixel-phone"):
        path = tmp_path / folder / "01-history.png"
        path.parent.mkdir(parents=True)
        image.save(path)
    for platform in screens.PLATFORMS:
        path = expected / platform / "chat-01-history.webp"
        path.parent.mkdir(parents=True)
        image.save(path, lossless=True)
    report = tmp_path / "report"
    assert screens.run("phone", tmp_path, expected, report) == 1
    assert json.loads((report / "changes.json").read_text()) == {
        f"{platform}/thread.webp": "missing capture" for platform in screens.PLATFORMS
    }
    for platform in screens.PLATFORMS:
        assert (report / "current" / platform / "chat-01-history.webp").is_file()


def test_stopped_emulator_preserves_other_devices_without_using_debug_frame(tmp_path, monkeypatch):
    manifest = tmp_path / "comparison-sheets/cases.json"
    manifest.parent.mkdir()
    manifest.write_text('{"group": {"inbox": "Inbox"}}')
    monkeypatch.setattr(screens, "inventory", lambda: (["inbox"], []))
    for platform in screens.PLATFORMS:
        folder = tmp_path / f"paired-{platform}-phone"
        folder.mkdir()
        (folder / "errors.json").write_text("[]")
        (folder / ("debug.png" if platform == "ios" else "000.png")).touch()
    assert list(screens.captures("phone", tmp_path)) == [
        ("web", "inbox", tmp_path / "paired-web-phone/000.png"),
        ("ios", "inbox", None),
        ("android", "inbox", tmp_path / "paired-android-phone/000.png"),
    ]
    (tmp_path / "paired-ios-phone/000.png").touch()
    with pytest.raises(ValueError, match="unexpected captures"):
        list(screens.captures("phone", tmp_path))


@pytest.mark.parametrize('width,height', [(1640,2360), (2752,2064)])
def test_android_tablet_controls_must_be_below_the_composer(width, height):
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    image = Image.new("RGB", (width, height), "#141b27")
    image.paste("#ececef", (0, height-112, width, height))
    x = width*3//4
    image.paste("#777777", (x, height-156, x+32, height-124))
    assert not notice.tablet_navigation_visible(image)
    image.paste("#444444", (x, height-72, x+32, height-40))
    assert notice.tablet_navigation_visible(image)


def test_android_invite_error_requires_complete_footer_above_keyboard():
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    assert module is not None and module.loader is not None
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    image = Image.new("RGB", (1179, 2556), "#141b27")
    # Three physical pixels per dp, as in the phone keyboard diagnostic.
    image.paste("#ffaaaa", (130, 1051, 1049, 1054))
    image.paste("#ffaaaa", (180, 1115, 600, 1145))
    image.paste("#ffaaaa", (130, 1207, 1049, 1210))
    assert not notice.invite_error_visible(image, 520, 393)
    image.paste("#c6f432", (130, 1234, 1049, 1366))
    assert notice.invite_button_rows(image, 520, 393) == (1234, 1365)
    assert notice.invite_error_visible(image, 520, 393)
    assert not notice.invite_error_visible(image, 450, 393)  # button partially hidden
    image.paste("#141b27", (130, 1207, 1049, 1210))
    assert not notice.invite_error_visible(image, 520, 393)  # missing bottom border


def test_incomplete_chat_fails_and_keeps_other_devices_for_review(tmp_path, monkeypatch):
    path = tmp_path / 'android.png'
    Image.new("RGB", (1179, 2556), 'navy').save(path)
    name = 'chat-05-photo-viewer'
    monkeypatch.setattr(screens, 'captures', lambda *_: [('ios', name, None), ('android', name, path)])
    expected = tmp_path / 'expected'
    output = tmp_path / 'review'
    assert screens.run('phone', tmp_path, expected, output) == 1
    assert json.loads((output / 'changes.json').read_text()) == {
        f'ios/{name}.webp': 'missing capture', f'android/{name}.webp': 'added',
    }
    assert (output / 'current/android' / (name+'.webp')).is_file()
    assert 'missing capture' in (output/'index.html').read_text()


@pytest.mark.parametrize('record', [None, '{', '[{"failure":"stale frame"}]'])
def test_action_failure_blocks_even_if_all_pixels_match_and_keeps_siblings(tmp_path, monkeypatch, record):
    monkeypatch.setattr(screens, 'inventory', lambda: (['thread'], []))
    monkeypatch.setattr(screens, 'normalize', lambda *args: Image.new('RGB', (10, 10), 'navy'))
    manifest = tmp_path / 'comparison-sheets/cases.json'
    manifest.parent.mkdir()
    manifest.write_text('{"chat":{"thread":"Thread"}}')
    expected = tmp_path / 'expected'
    for platform in screens.PLATFORMS:
        folder = tmp_path / f'paired-{platform}-phone'
        folder.mkdir()
        (folder / '000.png').touch()
        if platform != 'ios' or record is not None:
            (folder / 'errors.json').write_text(record if platform == 'ios' else '[]')
        (expected / platform).mkdir(parents=True)
        Image.new('RGB', (10, 10), 'navy').save(expected / platform / 'thread.webp', lossless=True)
    report = tmp_path / 'review'
    assert screens.run('phone', tmp_path, expected, report) == 1
    assert json.loads((report / 'changes.json').read_text()) == {}
    assert 'paired-ios-phone' in (report / 'action-failures.json').read_text()
    assert 'paired-ios-phone' in (report / 'index.html').read_text()
    assert (report / 'current/android/thread.webp').is_file()


def test_only_exact_reviewed_ios_word_suggestions_can_vary():
    for size, area in screens.PREDICTIONS.items():
        choices = list((screens.ROOT / 'ios-predictions' / size).glob('*.webp'))
        assert len(choices) >= 2
        before = Image.new('RGB', screens.LAYOUTS[size][2:4], 'navy')
        after = before.copy()
        for frame, choice in zip((before, after), choices):
            with Image.open(choice) as crop:
                frame.paste(crop, area)
        alternate = screens.reviewed_predictions(before, after, size)
        assert screens.compare(alternate, after, 'ios')[0] is None
        assert screens.compare(before, after, 'ios')[0] > 0
        after.putpixel((area[0],area[1]-1), (255,0,0))
        assert screens.compare(screens.reviewed_predictions(before, after, size), after, 'ios')[0] == 1
        after.putpixel(area[:2], (255,0,0))
        assert screens.reviewed_predictions(before, after, size) is before


def test_rerun_selects_evidence_by_creation_time_not_id():
    module = spec_from_file_location("archives", ROOT / "scripts/visual-expect/archives.py")
    archives = module_from_spec(module)
    module.loader.exec_module(archives)
    reports = [
        dict(name='visual-phone', id=8, created_at='2026-12-19T20:47:20Z', expired=False),
        dict(name='visual-phone', id=2, created_at='2026-12-19T21:08:03Z', expired=False),
        dict(name='other', id=3, created_at='2026-12-19T21:09:00Z', expired=False),
    ]
    assert archives.newest(reports, 'visual-phone') == 2
    reports[1]['expired'] = True
    with pytest.raises(ValueError, match='expired'):
        archives.newest(reports, 'visual-phone')
    with pytest.raises(ValueError, match='Missing'):
        archives.newest(reports, 'visual-tablet')


@pytest.mark.parametrize("width", [1179, 1640, 2752])
def test_ios_banner_detection_before_advancing_the_inventory(width):
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    assert module is not None and module.loader is not None
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    header = Image.new("RGB", (width, 200), "#10141f")
    header.paste("white", (20, 4, 250, 40))
    header.paste("white", (width-200, 4, width-20, 40))
    assert not notice.ios_banner_visible(header)
    mid = width // 2
    top, bottom = (165, 186) if width == 1179 else (24, 40)
    full = header.copy()
    full.paste("#cccccc", (mid-360, top, mid+360, bottom))
    assert notice.ios_banner_visible(full)
    if width != 1179:
        header.paste("#888888", (mid-180, 4, mid+180, 16))
        assert notice.ios_banner_visible(header)


@pytest.mark.parametrize('key', ['platform-edge-download', 'shop-partial+More+Collections'])
def test_ios_header_alone_cannot_confirm_loaded_cards(key):
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    for size, (_, _, width, height, scale, _) in screens.LAYOUTS.items():
        path = screens.ROOT / 'approved' / size / 'ios' / (screens.slug(key)+'.webp')
        with Image.open(path) as image:
            full = image.resize((width*scale, height*scale))
            assert not notice.stale_chat_frame(key, full), path
            full.paste('#10141f', (0, 180*scale, full.width, full.height-60*scale))
            assert notice.stale_chat_frame(key, full), path


@pytest.mark.parametrize("size", screens.LAYOUTS)
def test_ios_ranked_result_rejects_stale_daily_challenge_actions(size):
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    assert module is not None and module.loader is not None
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    _, _, width, height, scale, _ = screens.LAYOUTS[size]
    for key in ("today-ranked", "today-started", "today-not_played"):
        path = screens.ROOT / "approved" / size / "ios" / (key + ".webp")
        with Image.open(path) as image:
            full = image.resize((width*scale, height*scale), Image.Resampling.NEAREST)
            assert notice.ranked_result_visible(full) == (key == "today-ranked"), path


@pytest.mark.parametrize('screen', ['record', 'platform-saved-record'])
def test_ios_achievements_requires_painted_progress(screen):
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    for size in screens.LAYOUTS:
        for key in (screen, "platform-edge-records", "record-failed"):
            with Image.open(screens.ROOT / "approved" / size / "ios" / (key+'.webp')) as image:
                assert notice.stale_chat_frame(screen, image) == (key != screen), (size, key)
                if key == 'platform-edge-records':
                    # The saved record can show only the loading header,
                    # without the leaderboard of the preceding screen.
                    image.paste('#10141f', (0, 250, image.width, image.height))
                    assert notice.stale_chat_frame(screen, image), size


@pytest.mark.parametrize("size,scale,key,closed,labels", [
    ("laptop", 2, "messages+New chat", "messages", [(225, 685, 305, 721)]),
    # Mask each country row, Show more and the iPad Phone number label
    # independently. On iPhone the last two buttons share one row.
    ("phone", 3, "platform-edge-region+Choose phone country or region", "platform-edge-region",
     [(54, y-8, 155, y+8) for y in (294, 344, 394, 444, 494, 544, 594)] + [(180, 586, 265, 602)]),
    ("tablet", 2, "platform-edge-region+Choose phone country or region", "platform-edge-region",
     [(150, y-8, 258, y+8) for y in (430, 480, 530, 580)] + [(180, 622, 260, 638), (168, 671, 258, 687)]),
    ("laptop", 2, "platform-edge-region+Choose phone country or region", "platform-edge-region",
     [(740, y-18, 925, y+18) for y in (356, 406, 456, 506)] + [(458, 548, 538, 564), (446, 597, 536, 613)]),
])
def test_ios_picker_requires_all_button_rows(size, scale, key, closed, labels):
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    folder = screens.ROOT / f"approved/{size}/ios"
    for state in (key, closed):
        with Image.open(folder / (screens.slug(state) + ".webp")) as image:
            frame = image.resize((image.width*scale, image.height*scale))
            assert notice.ios_picker_ready(key, frame) == (state == key)
            if state == key:
                for label in labels:
                    box = tuple(scale*x for x in label)
                    original = frame.crop(box)
                    frame.paste("#10141f", box)
                    assert not notice.ios_picker_ready(key, frame), label
                    frame.paste(original, box)


def test_ios_rating_requires_the_summary_then_both_voting_controls():
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    setup, prompt = "platform-edge-stakes", "platform-edge-rating"
    for size, (_, _, width, height, scale, _) in screens.LAYOUTS.items():
        for state in (setup, prompt):
            path = screens.ROOT / "approved" / size / "ios" / (state + ".webp")
            with Image.open(path) as image:
                frame = image.resize((width*scale, height*scale))
                for key in (setup, prompt):
                    assert notice.ios_rating_ready(key, frame) == (key == state), path
                # Simulate the partial setup card or either missing vote.
                for left, right in ([(60, 96)] if state == setup else [(235, 275), (290, 330)]):
                    partial = frame.copy()
                    partial.paste("#10141f", (left*scale, 45*scale, right*scale, 250*scale))
                    assert not notice.ios_rating_ready(state, partial), path


def test_daily_reward_requires_painted_controls_after_loading():
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    for size, (_, _, width, height, scale, _) in screens.LAYOUTS.items():
        for platform in screens.PLATFORMS:
            folder = screens.ROOT / "approved" / size / platform
            with Image.open(folder / "ready.webp") as ready, Image.open(folder / "claimed.webp") as claimed:
                top = notice.daily_claim_top(ready)
                assert top is not None, folder
                assert notice.action_visible("claimed", ready, claimed), folder
                for key, image in (("ready", ready), ("claimed", claimed)):
                    assert notice.daily_controls_visible(key, image), folder
                    assert notice.daily_controls_visible(key, image.resize((width*scale, height*scale))), folder
                claimed.paste("#10141f", (width-110, top, width, top+40))
                assert not notice.action_visible("claimed", ready, claimed), folder
            with Image.open(folder / "loading.webp") as loading:
                assert not notice.daily_controls_visible("ready", loading), folder

        # A full-width progress track cannot stand in for either button.
        for factor in (1, scale):
            frame = Image.new("RGB", (width*factor, height*factor), "#10141f")
            frame.paste("#c6f432", (0, 300*factor, frame.width, 308*factor))
            frame.paste("#c6f432", (30*factor, frame.height-90*factor, 200*factor, frame.height-50*factor))
            assert not notice.daily_controls_visible("ready", frame)
            frame.paste("#c6f432", ((width-95)*factor, 400*factor, (width-35)*factor, 440*factor))
            assert notice.daily_controls_visible("ready", frame)
            assert not notice.daily_controls_visible("claimed", frame)
            frame.paste("#10141f", (0, frame.height-90*factor, 220*factor, frame.height))
            assert not notice.daily_controls_visible("ready", frame)


def test_android_reward_ticket_needs_the_painted_controls(tmp_path, monkeypatch):
    import io
    import runpy
    import subprocess
    import sys

    source = ROOT / "scripts/paired-visual"
    script = tmp_path / "native.py"
    script.write_text((source / "native.py").read_text())
    keys = ["ready", "claimed", "following"]
    (tmp_path / "cases.json").write_text(json.dumps({"sample": keys}))
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(source))
    monkeypatch.setattr(sys, "argv", [str(script), "android", str(tmp_path)])
    monkeypatch.setenv("SIZE", "tablet")
    tickets = []

    def request(command, **kwargs):
        tickets.append(command[2].split()[2])

    def device(command, **kwargs):
        if command[1] == "shell":
            return "fun.buildplay.debug"
        if command[2] == "cat":
            if not tickets:
                return b'{"ready":true}'
            ticket = tickets[-1]
            return json.dumps({"ticket": ticket, "key": keys[int(ticket)], "failure": ""}).encode()
        assert command[2] == "screencap"
        frame = Image.new("RGB", (820, 1180), "#10141f")
        if tickets[-1] == "0":  # Claim visible, but the challenge is below the fold.
            frame.paste("#c6f432", (730, 800, 790, 840))
        else:  # The challenge appears, but the claimed row has moved away.
            frame.paste("#c6f432", (30, 1080, 200, 1120))
            frame.paste("white", (730, 600, 790, 610))
        data = io.BytesIO()
        frame.save(data, "PNG")
        return data.getvalue()

    monkeypatch.setattr(subprocess, "run", request)
    monkeypatch.setattr(subprocess, "check_output", device)
    with pytest.raises(SystemExit, match="2 failed checkpoints"):
        runpy.run_path(str(script), run_name="__main__")
    assert tickets == ["0", "1", "2"]
    assert len(list((tmp_path / "shots").glob("*.png"))) == 3
    errors = json.loads((tmp_path / "shots/errors.json").read_text())
    assert [error["key"] for error in errors] == ["ready", "claimed"]
    assert "challenge" in errors[0]["failure"] and "same row" in errors[1]["failure"]


def test_inline_missions_show_the_correct_daily_and_weekly_progress():
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    for size, (_, _, width, height, scale, _) in screens.LAYOUTS.items():
        for platform in screens.PLATFORMS:
            keys = ("platform-edge-counted", "platform-edge-streak")
            for key, other in (keys, keys[::-1]):
                path = screens.ROOT / "approved" / size / platform / (key + ".webp")
                with Image.open(path) as image:
                    assert not notice.stale_chat_frame(key, image), path
                    assert notice.stale_chat_frame(other, image), path
                    frame = image.resize((width*scale, height*scale))
                    assert not notice.stale_chat_frame(key, frame), path
                    for top, bottom in ((190, 355), (370, 600)):
                        partial = frame.copy()
                        partial.paste("#10141f", (0, top*scale, frame.width, bottom*scale))
                        assert notice.stale_chat_frame(key, partial), path

        # A full stripe below the completed challenge cannot substitute
        # for the weekly track in the compact layout.
        frame = Image.new("RGB", (width, height), "#10141f")
        frame.paste("#c6f432", (14, 222, width-14, 230))
        frame.paste("#c6f432", (27, 550, width-27, 558))
        assert notice.stale_chat_frame("platform-edge-counted", frame)
        frame.paste("#c6f432", (27, 378, width-27, 386))
        assert not notice.stale_chat_frame("platform-edge-counted", frame)


def test_reactions_require_three_painted_chips():
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    for size, (_, _, width, height, scale, _) in screens.LAYOUTS.items():
        for platform in screens.PLATFORMS:
            path = screens.ROOT / "approved" / size / platform / "platform-reactions.webp"
            with Image.open(path) as image:
                assert notice.reactions_visible(image), path
                frame = image.resize((width*scale, height*scale))
                assert notice.reactions_visible(frame), path
                # The Android tablet captured only the first chip despite
                # onLayout reporting both of the remaining senders.
                frame.paste("#10141f", (0, 100*scale, frame.width, frame.height))
                assert not notice.reactions_visible(frame), path


@pytest.mark.parametrize("prefix", ["", "Play "])
def test_native_startup_opens_the_catalog_link_on_current_and_baseline_builds(tmp_path, monkeypatch, prefix):
    import sys
    from unittest.mock import MagicMock, Mock

    drivers = ROOT / "scripts/native-interactions"
    spec = spec_from_file_location("startup_android", drivers / "startup_android.py")
    assert spec is not None and spec.loader is not None
    # No emulator, video decoder or fixture server is needed for control lookup.
    for dependency in ("numpy", "startup_frames", "android"):
        monkeypatch.setitem(sys.modules, dependency, Mock())
    startup = module_from_spec(spec)
    spec.loader.exec_module(startup)
    monkeypatch.setattr(startup, "urlopen", MagicMock())
    monkeypatch.setattr(startup, "time", Mock())
    monkeypatch.setattr(startup, "press", Mock())
    center = Mock(return_value=(120, 180))
    monkeypatch.setattr(startup, "center", center)
    device = Mock()
    title = "Backgammon"  # Existing startup fixture
    label = prefix + title
    device.adb.return_value = f"""<hierarchy>
        <node text="{title}" clickable="false" bounds="[10,20][60,40]"/>
        <node content-desc="Game details: {title}" clickable="true" bounds="[20,310][220,350]"/>
        <node content-desc="{label}" clickable="true" bounds="[20,60][220,300]"/>
    </hierarchy>"""
    device.record_shell.side_effect = RuntimeError("stop at details tap")
    with pytest.raises(RuntimeError, match="stop at details tap"):
        startup.run(device, "new", tmp_path / "sample")
    center.assert_called_once_with((20, 60, 220, 300))
    device.record_shell.assert_called_once_with(tmp_path / "sample", "details", "cmd input tap 120 180", seconds=4)

    ios = (drivers / "InteractionTests/StartupTests.swift").read_text()
    assert f"let labels = {json.dumps(startup.CATALOG_LABELS)}" in ios
    assert 'NSPredicate(format: "label IN %@", labels as NSArray)' in ios
    assert "catalogCard.waitForExistence" in ios and "let card = catalogCard" in ios


def test_ios_catalog_requires_the_favorite_action_after_the_personal_rows_moved():
    from PIL import ImageDraw
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    assert module is not None and module.loader is not None
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    for size, left, top in [('phone', 33, 730), ('tablet', 47, 697), ('laptop', 115, 697)]:
        _, _, width, height, scale, _ = screens.LAYOUTS[size]
        image = Image.new('RGB', (width, height), '#111827')
        draw = ImageDraw.Draw(image)
        # A previous challenge button or a short loading bar cannot qualify.
        draw.rectangle((30, 445, 215, 483), fill='#caff33')
        draw.rectangle((left, top, left+115, top+4), fill='#caff33')
        assert not notice.catalog_details_visible(image)
        draw.rectangle((left, top, left+115, top+38), fill='#caff33')
        assert notice.catalog_details_visible(image)
        assert notice.catalog_details_visible(image.resize((width*scale, height*scale)))


def test_ios_catalog_requires_the_first_game_card():
    module = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(module)
    module.loader.exec_module(notice)
    for size in screens.LAYOUTS:
        for key in ('catalog', 'platform-saved-welcome'):
            path = screens.ROOT / 'approved' / size / 'ios' / (key+'.webp')
            with Image.open(path) as image:
                assert not notice.stale_chat_frame(key, image), path
                assert notice.stale_chat_frame(key, Image.new("RGB", image.size, '#111827'))

    # Exercise the real simulator resolutions and the shifted PageContent
    # origins. A same-color underline or an incomplete cover must fail.
    from PIL import ImageDraw
    for width, height, scale, key, x, y in [
        (393, 852, 3, 'platform-saved-welcome', 160, 634),
        (1376, 1032, 2, 'platform-saved-welcome', 228, 525),
        (1376, 1032, 2, 'catalog', 228, 414),
        (393, 852, 3, 'catalog', 160, 718),
        (820, 1180, 2, 'catalog', 173, 635),
    ]:
        frame = Image.new('RGB', (width*scale, height*scale), '#111827')
        draw = ImageDraw.Draw(frame)
        points = [((x+dx)*scale, (y+dy)*scale) for dx, dy in
                  [(-19, 0), (0, -19), (19, 0), (0, 19), (-19, 0)]]
        draw.line([points[0], points[2]], fill='#55ccff', width=scale)
        assert notice.stale_chat_frame(key, frame)
        draw.line(points[:3], fill='#55ccff', width=scale)
        assert notice.stale_chat_frame(key, frame)
        draw.line(points[2:], fill='#55ccff', width=scale)
        assert not notice.stale_chat_frame(key, frame)


def test_diagnostic_changes_keep_evidence_but_only_stable_diffs_fail(tmp_path, monkeypatch):
    from visual_policy import TARGETS
    diagnostic = 'sample-action'
    monkeypatch.setitem(TARGETS, ('laptop', 'android', diagnostic), 'test only')
    source = tmp_path / 'changed.png'
    expected = tmp_path / 'expected'
    (expected/'android').mkdir(parents=True)
    for name in [diagnostic, 'messages']:
        Image.new('RGB', (8,8), 'navy').save(expected/'android'/(name+'.webp'), lossless=True)
    image = Image.new('RGB', (8,8), 'navy')
    image.putpixel((2,3), (255,255,255))
    image.save(source)
    monkeypatch.setattr(screens, 'normalize', lambda path,*_: Image.open(path).convert('RGB'))
    captures = [('android', diagnostic, source), ('android', 'messages', expected/'android/messages.webp')]
    monkeypatch.setattr(screens, 'captures', lambda *_: captures)
    report = tmp_path/'diagnostic'
    assert screens.run('laptop', tmp_path, expected, report) == 0
    key = 'android/'+diagnostic+'.webp'
    assert key in json.loads((report/'advisory.json').read_text())
    assert json.loads((report/'changes.json').read_text()) == {key:1}
    for stage in ('before','current','diff'):
        assert (report/stage/key).is_file()
    assert screens.run('tablet', tmp_path, expected, tmp_path/'other-size') == 1
    captures[1] = ('android', 'messages', source)
    assert screens.run('laptop', tmp_path, expected, tmp_path/'mixed') == 1
    captures[1] = ('android', 'messages', expected/'android/messages.webp')
    monkeypatch.delitem(TARGETS, ('laptop','android',diagnostic))
    assert screens.run('laptop', tmp_path, expected, tmp_path/'promoted') == 1


def test_interrupted_maestro_requires_every_blocking_frame(tmp_path, monkeypatch):
    from visual_policy import TARGETS, interrupted_chat
    assert not interrupted_chat('iphone', tmp_path)
    _, stages = screens.inventory()
    for stage in stages:
        (tmp_path/(stage+'.png')).touch()
    # Even a complete gallery cannot replace the separate AVKit timeline check.
    assert not interrupted_chat('iphone', tmp_path)
    monkeypatch.setitem(TARGETS, ('phone', 'ios', 'chat-06-video-controls'), 'test only')
    assert interrupted_chat('iphone', tmp_path)
    assert not interrupted_chat('ipad', tmp_path)
    (tmp_path/'03-sent.png').unlink()
    assert not interrupted_chat('iphone', tmp_path)


@pytest.mark.parametrize("paint", ["immediate", "delayed", "late", "playing", "stalled", "missing"])
def test_android_audio_waits_for_real_player_and_preserves_stale_evidence(tmp_path, monkeypatch, paint):
    from io import BytesIO

    spec = spec_from_file_location("audio_player", ROOT / "scripts/chat-visual/audio_player.py")
    player = module_from_spec(spec)
    spec.loader.exec_module(player)
    shot = tmp_path / "07-audio-viewer.png"
    previous = tmp_path / "before-player-paint.png"
    frame = Image.new("RGB", (2752, 2064), "black")
    if paint in ("playing", "stalled"):
        # The 534-pixel bar from 51300486231 already met the green pixel count.
        frame.paste("lime", (912, 927, 1446, 967))
    frame.save(shot)
    stale = shot.read_bytes()
    frame.paste("lime", (912, 927, 1813, 967))
    with BytesIO() as buf:
        frame.save(buf, format="PNG")
        ready = buf.getvalue()
    if paint == "immediate":
        shot.write_bytes(ready)

    calls = []
    def capture(command, **kwargs):
        assert command == ["adb", "exec-out", "screencap", "-p"]
        calls.append(command)
        if paint == "late" and len(calls) == 8:
            return ready
        return ready if paint in ("delayed", "playing") and len(calls) == 2 else stale

    monkeypatch.setattr(player.subprocess, "check_output", capture)
    monkeypatch.setattr(player.time, "sleep", lambda _: None)
    if paint in ("missing", "stalled"):
        with pytest.raises(SystemExit, match="never appeared"):
            player.wait_for_player(shot)
        assert shot.read_bytes() == stale
        assert (tmp_path / "last-player-paint.png").read_bytes() == stale
    else:
        player.wait_for_player(shot)
        assert shot.read_bytes() == ready
        if paint in ("delayed", "playing", "late"):
            assert previous.read_bytes() == stale
            assert len(calls) == (8 if paint == "late" else 2)
        else:
            assert not calls and not previous.exists()


@pytest.mark.parametrize(("decoded", "timeline", "problem"), [
    (True, False, "video timeline missing"),
    (False, True, "missing decoded color bars"),
    (True, True, None),
])
def test_ios_controls_require_decoded_video_and_timeline(tmp_path, monkeypatch, decoded, timeline, problem):
    import runpy

    chat = ROOT / "scripts/chat-visual"
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(chat))
    devices = {"iphone": (1179, 2556), "ipad": (1640, 2360), "wide": (2752, 2064)}
    for device, (width, height) in devices.items():
        folder = tmp_path / "captures" / ("chat-" + device)
        folder.mkdir(parents=True)
        frame = Image.new("RGB", (width, height), "black")
        if decoded:
            frame.paste("red", (0, height // 3, width // 2, height * 2 // 3))
            frame.paste("blue", (width // 2, height // 3, width, height * 2 // 3))
        if timeline:
            frame.paste("white", (width // 5, height * 94 // 100, width * 4 // 5, height * 95 // 100))
        frame.save(folder / "06-video-controls.png")
    # The other stages are absent even when the controls frame is complete.
    with pytest.raises(SystemExit) as failure:
        runpy.run_path(str(chat / "check-matched.py"))
    for device in devices:
        prefix = f"{device} 06-video-controls · "
        errors = [line for line in str(failure.value).splitlines() if line.startswith(prefix)]
        assert errors == ([prefix + problem] if problem else [])


def test_report_only_exceptions_are_known_and_narrow():
    from visual_policy import TARGETS, advisory
    keys, stages = screens.inventory()
    names = {screens.slug(key) for key in keys} | {'chat-'+stage for stage in stages}
    for size, platform, name in TARGETS:
        assert size in screens.LAYOUTS and platform in screens.PLATFORMS and name in names
    for size in screens.LAYOUTS:
        for platform in screens.PLATFORMS:
            assert not advisory(size, platform, 'messages_New_chat')
            assert not advisory(size, platform, 'platform-chat-games')
            for stage in [*stages, '06-video-controls']:
                assert not advisory(size, platform, 'chat-'+stage)
            for name in ('platform-reactions', 'platform-edge-rating_game-vote-down',
                         'platform-saved-bulk_Select_Select_all', 'platform-chat-games_Done',
                         'platform-chat-draft', 'platform-chat-inbox', 'platform-chat-roster', 'boards'):
                assert not advisory(size, platform, name)


def test_known_action_exception_cannot_hide_unexpected_failure(monkeypatch):
    from visual_policy import TARGETS, action_advisory
    monkeypatch.setitem(TARGETS, ('laptop','android','boards'), 'test only')
    error = {'key':'boards','failure':'decode timed out'}
    assert action_advisory('laptop','android',error,['boards'])
    assert not action_advisory('laptop','android',error,['other'])
    assert not action_advisory('laptop','ios',error,['boards'])
    assert not action_advisory('laptop','android',{},['boards'])
    assert not action_advisory('laptop','android',{'key':'platform-reactions','failure':'stale'},
                               ['boards','platform-reactions'])


def test_post_release_timings_include_queue_and_distinguish_advisories(capsys):
    spec = spec_from_file_location("timing", ROOT / "scripts/visual-expect/timing.py")
    timing = module_from_spec(spec)
    spec.loader.exec_module(timing)
    run = dict(created_at="2026-12-20T10:00:00Z", updated_at="2026-12-20T10:31:10Z",
               status="completed", run_attempt=1)
    jobs = [dict(name=name, created_at="2026-12-20T10:01:00Z", started_at="2026-12-20T10:03:04Z",
                 completed_at="2026-12-20T10:15:09Z", conclusion="success", steps=[])
            for name in timing.REQUIRED]
    assert len(jobs) == len(set(timing.REQUIRED)) == 23
    assert timing.summary(run, jobs, None) == 0
    output = capsys.readouterr().out
    assert "31m 10s" in output and "0 of 23 jobs need review" in output
    assert "paired / capture (ios, laptop) | success | 2m 04s | 12m 05s" in output
    web_only = [job for job in jobs if not job["name"].startswith((
        "paired / capture (ios,", "paired / capture (android,", "chat / device ("))]
    assert timing.summary(run, web_only, None) == 12
    web_output = capsys.readouterr().out
    assert "paired / capture (web, phone) | success" in web_output
    assert "chat / device (iphone) | missing" in web_output
    jobs[0]["steps"] = [dict(name="Report-only screenshot differences", conclusion="success")]
    assert timing.summary(run, jobs, None) == 0
    assert "1 of 23 jobs need review" in capsys.readouterr().out
    jobs[1]["steps"] = [dict(name="Post-release visual warning", conclusion="success")]
    jobs[2]["conclusion"] = "skipped"
    jobs[3]["conclusion"] = "failure"
    assert timing.summary(run, jobs[:-1], None) == 4
    assert "5 of 23 jobs need review" in capsys.readouterr().out


def test_partial_rerun_recovers_only_original_queue_timestamp(monkeypatch, capsys):
    spec = spec_from_file_location("timing", ROOT / "scripts/visual-expect/timing.py")
    timing = module_from_spec(spec)
    spec.loader.exec_module(timing)
    run = dict(id=1, created_at="2026-12-20T10:00:00Z", updated_at="2026-12-20T11:00:00Z",
               status="completed", run_attempt=2)
    original = dict(name="chat / device (iphone)", created_at="2026-12-20T10:01:00Z",
                    started_at="2026-12-20T10:03:04Z", completed_at="2026-12-20T10:15:09Z",
                    conclusion="success", steps=[])
    copied = dict(original, created_at="2026-12-20T10:31:00Z",
                  steps=[dict(name="Post-release visual warning", conclusion="success")])
    fresh = dict(copied, name="chat / device (wide)", started_at="2026-12-20T10:32:00Z",
                 completed_at="2026-12-20T10:45:00Z", steps=[])
    attempts = {1: [original, dict(original, name=fresh["name"]), dict(original, name="chat / web")],
                2: [copied, fresh]}
    monkeypatch.setattr(timing.subprocess, "check_output", lambda args: json.dumps(
        {"jobs": attempts[int(args[-1].split("/")[-2])]}))
    jobs = timing.jobs_for("runs", run)
    timing.summary(run, jobs, None)
    output = capsys.readouterr().out
    assert "chat / device (iphone) | failure | 2m 04s | 12m 05s" in output
    assert "chat / device (wide) | success | 1m 00s | 13m 00s" in output
    assert "chat / web | missing" in output
    assert "Rerun. Exclude" in output


def test_timing_sample_requires_complete_first_attempt_strictly_under_30_minutes():
    spec = spec_from_file_location("timing", ROOT / "scripts/visual-expect/timing.py")
    timing = module_from_spec(spec)
    spec.loader.exec_module(timing)
    run = dict(created_at="2026-12-20T10:00:00Z", updated_at="2026-12-20T10:29:59Z",
               status="completed", conclusion="success", run_attempt=1)
    jobs = [dict(name=name, conclusion="success", steps=[])
            for name in (*timing.REQUIRED, "Visual expectations")]
    assert timing.sample(run, jobs) == ("29m 59s", [])
    assert timing.sample(dict(run, updated_at="2026-12-20T10:30:00Z"), jobs)[1] == ["outside time target"]
    assert timing.sample(dict(run, run_attempt=2), jobs)[1] == ["rerun"]
    assert timing.sample(run, jobs[:-1])[1] == ["Visual expectations (missing)"]
    jobs[-2]["steps"] = [dict(name="Report-only screenshot differences", conclusion="success")]
    jobs[-1]["steps"] = [dict(name="Post-release visual warning", conclusion="success")]
    assert timing.sample(run, jobs)[1] == ["compare / compare (laptop) (review)", "Visual expectations (failure)"]


def test_shared_simulator_run_still_requires_all_23_results(capsys):
    spec = spec_from_file_location("timing", ROOT / "scripts/visual-expect/timing.py")
    timing = module_from_spec(spec)
    spec.loader.exec_module(timing)
    start = "2026-12-20T10:00:00Z"
    end = "2026-12-20T10:24:30Z"
    run = dict(created_at=start, updated_at=end, status="completed", run_attempt=1)
    jobs = [dict(name=name, created_at=start, started_at=start, completed_at=end,
                 conclusion="success", steps=[]) for name in timing.REQUIRED
            if not name.startswith("paired / capture (ios,")]
    jobs[0]["name"] = "fixtures / bundle"
    devices = [job for job in jobs if job["name"].startswith("chat / device (")
               and "pixel" not in job["name"]]
    for device in devices:
        device["steps"] = [dict(name=verb+" paired iOS inventory", conclusion="success",
                                started_at="2026-12-20T10:14:00Z", completed_at=end)
                           for verb in ("Capture", "Upload")]
    assert timing.summary(run, jobs, None) == 0
    assert "paired / capture (ios, laptop) | success | 0m 00s | 10m 30s" in capsys.readouterr().out
    jobs[1]["name"] = "chat-fixtures / bundle"
    jobs.append(dict(jobs[1], name="chat / bundle", conclusion="skipped"))
    assert timing.summary(run, jobs, None) == 0
    jobs[1]["steps"] = [dict(name="Post-release visual warning", conclusion="success")]
    assert timing.summary(run, jobs, None) == 1
    jobs[1]["steps"] = []
    devices[0]["steps"].pop()
    devices[1]["steps"][0]["conclusion"] = "skipped"
    devices[2]["steps"][1]["conclusion"] = "failure"
    assert timing.summary(run, jobs, None) == 3


def test_split_simulators_preserve_direct_results_even_when_chat_skips_inventory(capsys):
    spec = spec_from_file_location("timing", ROOT / "scripts/visual-expect/timing.py")
    timing = module_from_spec(spec)
    spec.loader.exec_module(timing)
    start = "2026-12-20T10:00:00Z"
    end = "2026-12-20T10:24:30Z"
    run = dict(created_at=start, updated_at=end, status="completed", run_attempt=1)
    jobs = [dict(name=name, created_at=start, started_at=start, completed_at=end,
                 conclusion="success", steps=[]) for name in timing.REQUIRED]
    jobs[0]["name"] = "fixtures / bundle"
    jobs[1]["name"] = "chat-fixtures / bundle"
    for job in jobs:
        if job["name"].startswith("chat / device ("):
            job["steps"] = [dict(name=verb+" paired iOS inventory", conclusion="skipped")
                            for verb in ("Capture", "Upload")]
    assert timing.summary(run, jobs, None) == 0
    assert "Separate simulators" in capsys.readouterr().out
    phone = next(job for job in jobs if job["name"] == "paired / capture (ios, phone)")
    phone["conclusion"] = "failure"
    assert timing.summary(run, jobs, None) == 1
    jobs.remove(phone)
    assert timing.summary(run, jobs, None) == 1


def test_unassigned_mac_counts_as_queue_time_and_missing_inventory(capsys):
    spec = spec_from_file_location("timing", ROOT / "scripts/visual-expect/timing.py")
    timing = module_from_spec(spec)
    spec.loader.exec_module(timing)
    start = "2026-12-21T15:01:10Z"
    run = dict(created_at=start, updated_at="2026-12-21T15:16:18Z", status="completed",
               conclusion="success", run_attempt=1)
    ipad = dict(name="chat / device (ipad)", created_at=start, started_at=start,
                completed_at=run["updated_at"], conclusion="cancelled", steps=[], runner_id=0, runner_name="")
    jobs = [dict(name="fixtures / bundle", conclusion="success", steps=[]), ipad]
    assert timing.summary(run, jobs, None) == len(timing.REQUIRED) - 1
    report = capsys.readouterr().out
    assert "No runner picked up chat / device (ipad)." in report
    assert "chat / device (ipad) | cancelled before runner assignment | 15m 08s | —" in report
    assert "paired / capture (ios, tablet) | missing" in report
    assert "chat / device (ipad) (cancelled before runner assignment)" in timing.sample(run, jobs)[1]
    assert timing.outcome(dict(ipad, runner_id=7)) == "cancelled"


@pytest.mark.parametrize("case, expected_calls, status", [
    ("startup", 2, 0), ("twice", 2, 7), ("assertion", 1, 7),
    ("captured", 1, 7), ("running", 1, 7), ("connected", 1, 0),
])
def test_maestro_recovery_only_before_first_command(tmp_path, case, expected_calls, status):
    import os
    import subprocess
    (tmp_path / "shots").mkdir()
    script = tmp_path / "fake-maestro.sh"
    script.write_text("""
echo started >> calls
if [[ $1 == connected ]] || [[ $1 == startup && $(wc -l < calls) == 2 ]]; then exit 0; fi
if [[ $1 == assertion ]]; then echo 'Assertion failed'; exit 7; fi
if [[ $1 == captured ]]; then mkdir shots/takeScreenshot; fi
if [[ $1 == running ]]; then echo 'Running on iPhone'; fi
echo 'LocalXCTestInstaller$IOSDriverTimeoutException'
echo 'at MaestroSessionManager.newSession(MaestroSessionManager.kt:106)'
exit 7
""")
    result = subprocess.run(["bash", ROOT / "scripts/chat-visual/start-driver.sh", "bash", script, case],
                            cwd=tmp_path, env=dict(os.environ, RUNNER_TEMP=str(tmp_path),
                                                   GITHUB_WORKSPACE=str(tmp_path)))
    assert result.returncode == status
    assert len((tmp_path / "calls").read_text().splitlines()) == expected_calls


@pytest.mark.parametrize("failure", ["", "uninstall", "install", "status_bar"])
def test_shared_simulator_preparation_requires_each_step(tmp_path, failure):
    import os
    import subprocess
    script = r"""
set -euo pipefail
source scripts/paired-visual/simulator.sh
cd "$RUNNER_TEMP"
mkdir -p bundle visual/BuildPlay.app
echo inventory > bundle/ios.hbc
codesign() { grep -qx inventory visual/BuildPlay.app/main.jsbundle && touch signed; }
python3() { touch tools; }
xcrun() {
  [[ "$1" == simctl && "$3" == shared ]] || return 8
  echo "$2" >> steps
  if [[ "$2" == install ]]; then
    [[ -f uninstall && -f signed && -f tools ]] || return 9
  fi
  if [[ "$2" == "$FAIL" ]]; then return 7; fi
  touch "$2"
}
prepare_simulator Paired tablet
[[ -f status_bar && -f install ]] && touch ready
"""
    result = subprocess.run(["bash", "-c", script], cwd=ROOT,
                            env=dict(os.environ, RUNNER_TEMP=str(tmp_path), SIMULATOR="shared", FAIL=failure))
    assert result.returncode == (7 if failure else 0)
    assert (tmp_path / "ready").exists() == (not failure)
    if failure == "uninstall":
        assert (tmp_path / "steps").read_text().splitlines() == ["uninstall"]


def test_sheet_workers_preserve_failed_rows_and_original_dimensions(tmp_path):
    import shutil
    import subprocess
    import sys

    driver = tmp_path / "scripts/paired-visual"
    driver.mkdir(parents=True)
    for script in ("check.py", "notice.py"):
        shutil.copy(ROOT / "scripts/paired-visual" / script, driver)
    shutil.copy(ROOT / "scripts/visual_policy.py", driver.parent)
    (driver / "cases.json").write_text(json.dumps({"Example": {"first": "First", "second": "Second"}}))
    image = Image.new("RGB", (1179, 2556), "black")
    image.save(tmp_path / "empty.png")
    image.paste("white", (0, 0, 500, 1000))
    image.save(tmp_path / "valid.png")
    for platform in ("web", "ios", "android"):
        folder = tmp_path / "evidence" / f"paired-{platform}-phone"
        folder.mkdir(parents=True)
        (folder / "errors.json").write_text("[]")
        for index in (0, 1):
            source = "empty.png" if platform == "ios" else "valid.png"
            shutil.copy(tmp_path / source, folder / f"{index:03}.png")
    result = subprocess.run([sys.executable, driver / "check.py", "phone"], cwd=tmp_path,
                            text=True, capture_output=True)
    assert result.returncode == 1, result.stderr
    assert [line for line in result.stdout.splitlines() if ": " in line] == [
        "paired-ios-phone/000.png: empty screen", "paired-ios-phone/001.png: empty screen",
    ]
    assert (tmp_path / "review/000.jpg").is_file()


def test_ios_equipped_items_require_expanded_store_panel():
    spec = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(spec)
    spec.loader.exec_module(notice)
    for size in screens.LAYOUTS:
        folder = screens.ROOT / 'approved' / size / 'ios'
        for key in ('shop', 'shop+Manage equipped items'):
            with Image.open(folder / (screens.slug(key)+'.webp')) as image:
                scale = 3 if size == 'phone' else 2
                with image.resize((image.width*scale, image.height*scale), Image.Resampling.NEAREST) as device:
                    for frame in (image, device):
                        assert notice.ios_store_ready('shop', frame) == (key == 'shop'), (size, key)
                        assert notice.ios_store_ready('shop+Manage equipped items', frame) == (key != 'shop'), (size, key)


def test_ios_toolbar_requires_board_below_loading_spinner():
    spec = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(spec)
    spec.loader.exec_module(notice)
    for size in screens.LAYOUTS:
        with Image.open(screens.ROOT / 'approved' / size / 'ios' / 'toolbar.webp') as frame:
            for scale in (1, 3 if size == 'phone' else 2):
                with frame.resize((frame.width*scale, frame.height*scale), Image.Resampling.NEAREST) as image:
                    assert notice.toolbar_board_visible(image), (size, scale)
                    # Keep the toolbar, a bright spinner and the bottom inset.
                    w, h = image.size
                    image.paste('black', (0, h//2, w, h*9//10))
                    image.paste('white', (w//2, h*44//100, w//2+12*scale, h*46//100))
                    assert not notice.toolbar_board_visible(image), (size, scale)


def test_daily_standings_require_the_selected_day_to_paint():
    spec = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(spec)
    spec.loader.exec_module(notice)
    for size in screens.LAYOUTS:
        folder = screens.ROOT / 'approved' / size / 'ios'
        for key, day in [('today-ranked', None), ('today-ranked+Leaderboard', False),
                         ('today-ranked+Leaderboard+Yesterday', True)]:
            with Image.open(folder / (screens.slug(key)+'.webp')) as frame:
                scale = 3 if size == 'phone' else 2
                with frame.resize((frame.width*scale, frame.height*scale), Image.Resampling.NEAREST) as device:
                    for yesterday in (True, False):
                        assert notice.daily_standings_visible(device, yesterday) == (day is yesterday), (size, key)
                    # Keep the dialog and date controls but remove the list.
                    device.paste('black', (0, 400*scale, device.width, device.height))
                    assert not notice.daily_standings_visible(device, True)
                    assert not notice.daily_standings_visible(device, False)


def test_ios_audio_controls_replace_the_recipient_picker():
    spec = spec_from_file_location("notice", ROOT / "scripts/paired-visual/notice.py")
    notice = module_from_spec(spec)
    spec.loader.exec_module(notice)
    for size in screens.LAYOUTS:
        folder = screens.ROOT / 'approved' / size / 'ios'
        for key in ('audio', 'calls+New call', 'calls+New call+Select'):
            with Image.open(folder / (screens.slug(key)+'.webp')) as frame:
                assert notice.stale_chat_frame('audio', frame) == (key != 'audio'), (size, key)
                scale = 3 if size == 'phone' else 2
                with frame.resize((frame.width*scale, frame.height*scale), Image.Resampling.NEAREST) as device:
                    assert notice.stale_chat_frame('audio', device) == (key != 'audio'), (size, key)


def test_consecutive_ios_reference_frames_are_distinct():
    keys, _ = screens.inventory()
    for size in screens.LAYOUTS:
        previous = None
        for key in keys:
            path = screens.ROOT / "approved" / size / "ios" / (screens.slug(key)+".webp")
            with Image.open(path) as image:
                current = image.convert("RGB").tobytes()
            assert previous != current, path
            previous = current


@pytest.mark.parametrize("case", ["banner", "render_error", "action_error", "timeout", "inbox_timeout", "build_timeout",
                                  "delayed_paint", "stuck_paint", "blank", "delayed_filter", "stuck_filter"])
def test_shared_ios_tickets_survive_banner_and_app_restart(tmp_path, monkeypatch, case):
    import runpy
    import subprocess
    import sys
    import time

    source = ROOT / "scripts/paired-visual"
    script = tmp_path / "native.py"
    script.write_text((source / "native.py").read_text())
    timeout = case.endswith("timeout")
    paint = case.endswith("_paint")
    keys = {
        "timeout": ["alpha", "stalled", "beta"],
        "inbox_timeout": ["alpha", "platform-chat-inbox", "platform-chat-roster", "beta"],
        "build_timeout": ["alpha", "build-loading", "build+What game do you want to make?=Draft", "beta"],
    }.get(case, ["alpha", "beta"])
    if case.endswith("_filter"):
        keys = ["contacts", "contacts+Clear selection", "contacts+Search contacts=Ada", "following"]
    (tmp_path / "cases.json").write_text(json.dumps({"sample": keys}))
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(source))
    monkeypatch.setattr(sys, "argv", [str(script), "device", str(tmp_path)])
    monkeypatch.setenv("SIMULATOR", "device")
    monkeypatch.setenv("SIZE", "tablet" if case == "blank" else "phone")
    request = tmp_path / "request.txt"
    reply = tmp_path / "result.json"
    reply.write_text('{"ready":true}')
    replace = Path.replace
    tickets, shots = [], []
    keyboard_tickets = ("invite-keyboard-ready", "invite-keyboard-bank")

    def respond(path, target):
        replaced = replace(path, target)
        if target == request:
            ticket = request.read_text()
            if ticket in keyboard_tickets:
                reply.write_text(json.dumps({"ticket": ticket, "keyboard": {"height": 300}}))
                return replaced
            tickets.append(ticket)
            result = dict(ticket=ticket, key=keys[int(ticket)])
            if timeout and ticket == "1":
                return replaced
            if case == "render_error" and ticket == "0":
                result.update(renderFailed=True, failure="React exception")
            if case == "action_error" and ticket == "0":
                result.update(failure="Missing control")
            reply.write_text(json.dumps(result))
        return replaced

    def simulator(command, **kwargs):
        if command[2] == "launch":
            assert not request.exists() and not reply.exists()
            reply.write_text('{"ready":true}')
        elif command[2] == "io":
            ticket = request.read_text()
            if ticket in keyboard_tickets:
                Image.new("RGB", (1179, 420)).save(command[-1])
                return
            shots.append(ticket)
            # A banner clears to a blank reset before the client paints.
            banner = case in ("banner", "render_error") and len(shots) == 1
            width = 1640 if case == "blank" else 1179
            image = Image.new("RGB", (width, 420), "white" if banner else "black")
            if case == "blank":
                # The iPad status bar alone cannot prove that the client painted.
                image.putpixel((20, 20), (255, 255, 255))
            if case.endswith("_filter"):
                # The first search frame shows the unfiltered list. It is
                # different from the immediately preceding cleared selection.
                stale = ticket == "2" and (case == "stuck_filter" or shots.count("2") == 1)
                x = 0 if stale else 150 * int(ticket)
                image.paste("white", (x, 220, x+100, 300))
            elif paint:
                # The status bar changes before the app. A one-pixel
                # difference in the app must still count as a new frame.
                image.putpixel((20, 20), (len(shots), 0, 0))
                image.putpixel((200, 220), (255, 255, 255))
                if case == "delayed_paint" and len(shots) >= 3:
                    image.putpixel((201, 220), (1, 0, 0))
            elif timeout or ticket != "0" or case == "action_error" or (case == "banner" and len(shots) > 2):
                image.putpixel((200+int(shots[-1]), 220), (255, 255, 255))
            image.save(command[-1])
        else:
            assert command[2] == "terminate"

    monkeypatch.setattr(Path, "replace", respond)
    monkeypatch.setattr(subprocess, "run", simulator)
    now = 0

    def advance(_):
        nonlocal now
        now += 10

    monkeypatch.setattr(time, "monotonic", lambda: now)
    monkeypatch.setattr(time, "sleep", advance)
    diagnostics = tmp_path / "shots/diagnostics"
    if case.endswith("_filter"):
        if case == "stuck_filter":
            with pytest.raises(SystemExit, match="1 failed checkpoints"):
                runpy.run_path(str(script), run_name="__main__")
            errors = json.loads((tmp_path / "shots/errors.json").read_text())
            assert [(e["key"], e["failure"]) for e in errors] == [
                (keys[2], "Action has not replaced the initial view")]
            assert shots.count("2") == 4
        else:
            runpy.run_path(str(script), run_name="__main__")
            assert shots.count("2") == 2
        assert tickets == ["0", "1", "2", "3"]
        assert shots[-1] == "3"
        assert (diagnostics / "prepaint-002-1.png").read_bytes() == (tmp_path / "shots/000.png").read_bytes()
        return
    if case in ("blank", "action_error"):
        with pytest.raises(SystemExit, match="1 failed checkpoints"):
            runpy.run_path(str(script), run_name="__main__")
        assert tickets == ["0", "1"]
        assert shots == ["0"] * (4 if case == "blank" else 1) + ["1"]
        errors = json.loads((tmp_path / "shots/errors.json").read_text())
        reason = "Empty iOS client area" if case == "blank" else "Missing control"
        assert [(e["key"], e["failure"]) for e in errors] == [("alpha", reason)]
        return
    if case == "delayed_paint":
        runpy.run_path(str(script), run_name="__main__")
        assert tickets == ["0", "1"] and shots == ["0", "1", "1"]
        return
    if case == "stuck_paint":
        with pytest.raises(SystemExit, match="1 failed checkpoints"):
            runpy.run_path(str(script), run_name="__main__")
        assert tickets == ["0", "1"] and shots == ["0"] + ["1"] * 4
        errors = json.loads((tmp_path / "shots/errors.json").read_text())
        assert [(e["key"], e["failure"]) for e in errors] == [("beta", "iOS still showing previous frame")]
        return
    if timeout:
        failures = 1 if case == "timeout" else 2
        with pytest.raises(SystemExit, match=f"{failures} failed checkpoints"):
            runpy.run_path(str(script), run_name="__main__")
        assert tickets == [str(i) for i in range(len(keys))]
        folder = tmp_path / "shots"
        assert {p.name for p in folder.glob("*.png")} == {f"{i:03}.png" for i in range(len(keys)) if i != 1}
        assert (folder / "diagnostics/timeout-001.png").exists()
        errors = json.loads((folder / "errors.json").read_text())
        assert [e["key"] for e in errors] == keys[1:1+failures]
        assert "No device response for ticket 1" in errors[0]["failure"]
        if failures == 2:
            assert errors[1]["failure"] == f"Missing comparison capture for {keys[1]}"
        return
    if case == "render_error":
        with pytest.raises(SystemExit, match="1 failed checkpoints"):
            runpy.run_path(str(script), run_name="__main__")
        assert tickets == ["0", "1"] and shots == ["0", "0", "1"]
        errors = json.loads((tmp_path / "shots/errors.json").read_text())
        assert [(e["key"], e["failure"]) for e in errors] == [("alpha", "React exception")]
        return
    runpy.run_path(str(script), run_name="__main__")
    assert shots == ["0", "0", "0", "1"]
    assert tickets == ["0", "1"]
    for attempt, shade in [(1, 255), (2, 0)]:
        with Image.open(diagnostics / f"prepaint-000-{attempt}.png") as rejected:
            assert rejected.getextrema() == ((shade, shade),) * 3
    assert json.loads((tmp_path / "shots/errors.json").read_text()) == []
    keyboard_receipts = json.loads((diagnostics / "invite-keyboard.json").read_text())
    assert keyboard_receipts == {ticket: {"ticket": ticket, "keyboard": {"height": 300}}
                                 for ticket in keyboard_tickets}
    assert all((diagnostics / f"{ticket}.png").is_file() for ticket in keyboard_tickets)


@pytest.mark.parametrize("event,same_commit,accepted", [
    ("schedule", True, True), ("schedule", False, False), ("workflow_dispatch", True, False),
])
def test_daily_native_pin_requires_the_scheduled_revision(tmp_path, event, same_commit, accepted):
    import os
    import subprocess

    gh = tmp_path / "gh"
    gh.write_text("""#!/bin/bash
set -eu
if [[ "$2" == repos/example/repo/actions/runs/123 ]]; then
  echo "$RUN_JSON"
elif [[ "$2" == --paginate && "$3" == */runs/123/artifacts* ]]; then
  echo BuildPlay-android-apk
  echo BuildPlay-ios-simulator
else
  exit 1
fi
""")
    gh.chmod(0o755)
    info = dict(head_branch="main", event=event, path=".github/workflows/portal-apps.yml",
                head_sha=("a" if same_commit else "b") * 40)
    env = dict(os.environ, GITHUB_REPOSITORY="example/repo", RUN_JSON=json.dumps(info),
               DAILY_REVISION="a" * 40, PATH=f"{tmp_path}:{os.environ['PATH']}")
    result = subprocess.run(["bash", ROOT / "scripts/visual-expect/portal-build.sh", "123"],
                            cwd=tmp_path, env=env, capture_output=True, text=True)
    assert (result.returncode == 0) == accepted, result.stderr
    assert result.stdout.strip() == ("123" if accepted else "")


def test_standalone_browser_chat_checks_all_browser_references_without_native_inputs(tmp_path):
    import subprocess
    import sys

    website = (ROOT / ".github/workflows/site-visual.yml").read_text()
    assert "  push:\n    branches: [main]" in website and "  schedule:" not in website
    chat = website.split("\n  chat-web:\n")[1].split("\n  build:\n")[0]
    assert "web_only: true" in chat and "matched_sizes: false" in chat
    assert "uses: ./.github/workflows/chat-visual.yml" in chat
    source = ROOT / "scripts/chat-visual"
    # Empty evidence should report every browser frame and no simulator-only requirements.
    result = subprocess.run([sys.executable, source / "compare.py", tmp_path, tmp_path / "report", "--web-only"],
                            text=True, capture_output=True)
    assert result.returncode == 1
    report = json.loads((tmp_path / "report/review.json").read_text())
    expected = {path.name for path in (source / "approved").glob("web-*.png")}
    assert len(expected) >= 52 and set(report["missing"]) == expected
    assert not report["problems"]
