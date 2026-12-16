"""Keep the iOS Analytics guard strict when Google Sign-In is linked."""

import importlib.util
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "frontends/portal/scripts/check-ios-analytics.py"
spec = importlib.util.spec_from_file_location("ios_analytics", SCRIPT)
analytics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analytics)


@pytest.fixture
def build(tmp_path):
    lockfile = tmp_path / "Podfile.lock"
    lockfile.write_text("PODS:\n  - GoogleUtilities/AppDelegateSwizzler (8.1.5)\n")
    executable = tmp_path / "BuildPlay"
    executable.write_bytes(b"\xff\0" + analytics.SWIZZLER_MESSAGE * 2)
    return lockfile, executable


def test_swizzler_diagnostic_in_both_simulator_slices(build):
    analytics.check_analytics(*build)


@pytest.mark.parametrize("reference", [b"_OBJC_CLASS_$_FIRAnalytics\0", b"FIRAnalytics+AppDelegate.h.\0"])
def test_other_references_still_fail_alongside_diagnostic(build, reference):
    lockfile, executable = build
    executable.write_bytes(executable.read_bytes() + reference)
    with pytest.raises(SystemExit, match="Unexpected FIRAnalytics"):
        analytics.check_analytics(lockfile, executable)


@pytest.mark.parametrize("pod", ["Firebase/Analytics", "FirebaseAnalytics/Core", "GoogleAppMeasurement"])
def test_analytics_pods_fail_even_without_binary_symbols(build, pod):
    lockfile, executable = build
    lockfile.write_text(f"PODS:\n  - GoogleSignIn (10.1.0):\n    - {pod} (~> 12.0)\n")
    with pytest.raises(SystemExit, match="Unexpected Analytics dependency"):
        analytics.check_analytics(lockfile, executable)
