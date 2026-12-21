#!/usr/bin/env bash
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true ]] || exit 1
tmp="$RUNNER_TEMP/chat"
mkdir -p "$tmp"
# Small synthetic media, never real contacts, files or conversations.
ffmpeg -loglevel error -f lavfi -i testsrc2=size=240x180 -frames:v 1 "$tmp/pattern.png"
ffmpeg -loglevel error -loop 1 -framerate 12 -i "$tmp/pattern.png" -t 3 -c:v libx264 -pix_fmt yuv420p "$tmp/clip.mp4"
# The API 35 emulator uses Goldfish for both H.264 and VP9. Use MPEG-4
# Part 2 for the Android fixture so that decoding can run in software.
# Leave time to expose the controls and pause on a frame while decoding.
ffmpeg -loglevel error -loop 1 -framerate 12 -i "$tmp/pattern.png" -t 24 -c:v mpeg4 -q:v 2 -pix_fmt yuv420p "$tmp/android.mp4"
ffmpeg -loglevel error -f lavfi -i sine=frequency=440:duration=1 "$tmp/tone.wav"
git show df0eea39676a51127702ed711e67b5314cdb3a06:static/avatars/shop/ant.png > "$tmp/ant.png"
python3 - "$tmp" <<'PY'
from pathlib import Path
import sys,base64,json,mimetypes
root=Path(sys.argv[1])
def image(path):
    return 'data:image/png;base64,'+base64.b64encode(path.read_bytes()).decode()
Path('frontends/portal/look.json').write_text(json.dumps({
    'picture_url':image(root/'ant.png'),'frame':'frame-tide','name_effect':'effect-sunset',
    'background':image(Path('static/backgrounds/woodland.png')),
}))
Path('frontends/portal/media.json').write_text(json.dumps([
  dict(name=name,mime=mimetypes.guess_type(name)[0],data=base64.b64encode((root/name).read_bytes()).decode())
  for name in ['pattern.png','clip.mp4','tone.wav','android.mp4']]))
PY
cp scripts/chat-visual/{fixture.tsx,mailbox.*.ts} frontends/portal/
cd frontends/portal
npm ci
printf "%s\n" "import {registerRootComponent} from 'expo'; import Fixture from './fixture'; registerRootComponent(Fixture);" > index.ts
echo "export {uploadFile} from '../../fixture';" > src/platform/chat-share.native.ts
# Keep the transcript and its calendar on the same day across midnight.
sed -i 's/new Date()/new Date(2026,11,19,10,15,0)/g' fixture.tsx src/ui/Chats.tsx ../../static/shared/activity-timestamp.js
# Expose real component state to Maestro in the disposable bundle. The
# viewer can mount before the photo decoder supplies its dimensions.
sed -i 's/<Image source={source} accessibilityLabel={name}/<Image testID={fit>0?"chat-photo-ready":undefined} source={source} accessibilityLabel={name}/' src/ui/ChatPhotoViewer.tsx
grep -q chat-photo-ready src/ui/ChatPhotoViewer.tsx
# Every frame in the iOS clip is identical. Expose the native end event
# before autoplay starts so visual stability cannot stand in for completion.
sed -i '/^  const player=useVideoPlayer/a\
  const [ended,setEnded]=useState(false);\
  useEffect(()=>{\
    if(Platform.OS!=="ios")return;\
    const listener=player.addListener("playToEnd",()=>setEnded(true));\
    return ()=>listener.remove();\
  },[player]);
s/<VideoView player={player}/<VideoView testID={ended?"chat-video-ended":undefined} player={player}/' src/ui/ChatAttachment.native.tsx
grep -q 'player.addListener("playToEnd"' src/ui/ChatAttachment.native.tsx
grep -q chat-video-ended src/ui/ChatAttachment.native.tsx
sed -i 's/expanded={animalsOpen}/testID={animalsOpen?"chat-emoji-open":"chat-emoji-closed"} expanded={animalsOpen}/' src/ui/Chats.tsx
grep -q chat-emoji-closed src/ui/Chats.tsx
# iOS exposes the keyboard return key as another button called Send.
sed -i "s/<Button compact label={copyText('Send')}/<Button compact testID='chat-composer-send' label={copyText('Send')}/" src/ui/Chats.tsx
grep -q chat-composer-send src/ui/Chats.tsx
# The external audio viewer displays the cache filename. Keep its random
# prefix fixed in the matched export only. The standard smoke test still
# exercises production unique filenames.
if [[ ${MATCHED_SIZES:-false} == true ]]; then
  sed -i "s/randomUUID()+'-'+clean/'a8888f08-95ae-4a01-851d-693a19271118-'+clean/" src/ui/ChatAttachment.native.tsx
  grep -q a8888f08 src/ui/ChatAttachment.native.tsx
  # Android can freeze the underlying window as soon as the translucent
  # player opens. Let the press finish painting first and keep the
  # filename in its disabled state while Maestro inspects the player.
  sed -i '/^          setOpeningViewer(true);/a\          await new Promise(resolve=>setTimeout(resolve,500));' src/ui/ChatAttachment.native.tsx
  grep -q 'setTimeout(resolve,500)' src/ui/ChatAttachment.native.tsx
  sed -i "/^        setOpeningViewer(false);/i\        if(Platform.OS==='android')await new Promise(resolve=>setTimeout(resolve,30000));" src/ui/ChatAttachment.native.tsx
  grep -q 'setTimeout(resolve,30000)' src/ui/ChatAttachment.native.tsx
  # Freeze the blinking caret in matched captures only. Preserve focus,
  # predictive text, keyboard, draft and the production submit action.
  sed -i 's/value={draft} maxLength={2000}/caretHidden value={draft} maxLength={2000}/' src/ui/Chats.tsx
  grep -q 'caretHidden value={draft}' src/ui/Chats.tsx
fi
CI=1 npx --no-install expo export --platform all --output-dir "$tmp/dist"
mkdir -p "$tmp/native"
for platform in ios android; do
  cp "$tmp/dist/_expo/static/js/$platform/"*.hbc "$tmp/native/$platform.hbc"
done
