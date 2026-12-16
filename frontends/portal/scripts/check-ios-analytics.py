"""Reject Analytics dependencies and linked Firebase Analytics code in iOS builds."""

from pathlib import Path
import re
import sys


# Google Sign-In links GoogleUtilities. GULAppDelegateSwizzler embeds this
# diagnostic even without Firebase. Each architecture can contain a copy.
SWIZZLER_MESSAGE = (
    b"To log deep link campaigns manually, call the methods in FIRAnalytics+AppDelegate.h.\0"
)


def check_analytics(lockfile, executable):
    pod = re.search(r"(?m)^\s*- (Firebase/Analytics\w*|FirebaseAnalytics\w*|GoogleAppMeasurement\w*)",
                    lockfile.read_text())
    if pod:
        raise SystemExit(f"Unexpected Analytics dependency in {lockfile}: {pod[1]}")
    binary = executable.read_bytes()
    if binary.count(b"FIRAnalytics") != binary.count(SWIZZLER_MESSAGE):
        raise SystemExit(f"Unexpected FIRAnalytics reference in {executable}")


if __name__ == "__main__":
    check_analytics(Path(sys.argv[1]), Path(sys.argv[2]))
