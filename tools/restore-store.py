"""Copy the VM store assets and text into a writable checkout for the creative tools."""
from pathlib import Path
import shutil

source = Path("/opt/game-platform/reference/store")
target = Path(__file__).resolve().parents[1] / "store"
if not (source / "handoff.json").is_file():
    raise SystemExit("Load the Firebase store reference on the VM first")
for path in source.rglob("*"):
    if path.is_file():
        dest = target / path.relative_to(source)
        dest.parent.mkdir(exist_ok=True, parents=True)
        if not dest.exists():
            with dest.open("xb") as output, path.open("rb") as data:
                shutil.copyfileobj(data, output)
