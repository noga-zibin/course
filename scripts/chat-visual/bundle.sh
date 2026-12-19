#!/usr/bin/env bash
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true ]] || exit 1
tmp="$RUNNER_TEMP/chat"
mkdir -p "$tmp"
# Small synthetic media, never real contacts, files or conversations.
ffmpeg -loglevel error -f lavfi -i testsrc2=size=240x180 -frames:v 1 "$tmp/pattern.png"
ffmpeg -loglevel error -f lavfi -i testsrc2=size=240x180:rate=12 -t 3 -c:v libx264 -pix_fmt yuv420p "$tmp/clip.mp4"
ffmpeg -loglevel error -f lavfi -i sine=frequency=440:duration=1 "$tmp/tone.wav"
python3 - "$tmp" <<'PY'
from pathlib import Path
import sys,base64,json,mimetypes
root=Path(sys.argv[1])
Path('frontends/portal/media.json').write_text(json.dumps([
  dict(name=name,mime=mimetypes.guess_type(name)[0],data=base64.b64encode((root/name).read_bytes()).decode())
  for name in ['pattern.png','clip.mp4','tone.wav']]))
PY
cp scripts/chat-visual/{fixture.tsx,mailbox.*.ts} frontends/portal/
cd frontends/portal
npm ci
printf "%s\n" "import {registerRootComponent} from 'expo'; import Fixture from './fixture'; registerRootComponent(Fixture);" > index.ts
echo "export {uploadFile} from '../../fixture';" > src/platform/chat-share.native.ts
CI=1 npx --no-install expo export --platform all --output-dir "$tmp/dist"
mkdir -p "$tmp/native"
for platform in ios android; do
  cp "$tmp/dist/_expo/static/js/$platform/"*.hbc "$tmp/native/$platform.hbc"
done
