"""Compare a full Pyright JSON report with the checked-in diagnostic baseline."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "pyright-baseline.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Full report from pyright --outputjson")
    parser.add_argument("--update-baseline", action="store_true", help="Record current diagnostics")
    args = parser.parse_args()

    report = json.loads(args.report.read_text())
    file_count = report["summary"]["filesAnalyzed"]
    if not file_count:
        print("Pyright did not analyze any Python files.", file=sys.stderr)
        return 1

    current: dict[str, Counter[str]] = defaultdict(Counter)
    diagnostics: dict[tuple[str, str], list[tuple[int, str]]] = defaultdict(list)
    for diagnostic in report["generalDiagnostics"]:
        if diagnostic["severity"] not in {"error", "warning"}:
            continue
        path = Path(diagnostic["file"]).resolve().relative_to(ROOT).as_posix()
        rule = diagnostic.get("rule", diagnostic["severity"])
        current[path][rule] += 1
        diagnostics[path, rule].append(
            (diagnostic["range"]["start"]["line"] + 1, diagnostic["message"])
        )

    if args.update_baseline:
        lines = [
            f"  {json.dumps(path)}: {json.dumps(current[path], sort_keys=True)}"
            for path in sorted(current)
        ]
        BASELINE.write_text("{\n" + ",\n".join(lines) + "\n}\n")
        return 0

    baseline = json.loads(BASELINE.read_text())
    regressions = 0
    for path, counts in sorted(current.items()):
        for rule, count in sorted(counts.items()):
            previous = baseline.get(path, {}).get(rule, 0)
            if count <= previous:
                continue
            regressions += count - previous
            print(f"{path} [{rule}] has {count} diagnostics (baseline {previous})")
            for line, message in diagnostics[path, rule]:
                print(f"  {path}:{line}: {message}")

    total = sum(counts.total() for counts in current.values())
    print(f"Pyright analyzed {file_count} Python files with {total} diagnostics.")
    if regressions:
        print(f"{regressions} diagnostics exceed the baseline.", file=sys.stderr)
        return 1
    remaining = sum(sum(counts.values()) for counts in baseline.values())
    if total < remaining:
        print("Some baseline diagnostics are resolved. Use --update-baseline to record the improvement.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
