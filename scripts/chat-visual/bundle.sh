#!/usr/bin/env bash
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true ]] || exit 1
tmp="$RUNNER_TEMP/chat"
mkdir -p "$tmp"
# Use the same synthetic inputs across runner updates. See media/generate.sh.
cp scripts/chat-visual/media/{pattern.png,clip.mp4,android.mp4,tone.wav} "$tmp/"
# Preserve the exact avatar from df0eea396:static/avatars/shop/ant.png.
cp scripts/chat-visual/media/ant.png "$tmp/"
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
sed -i 's/new Date()/new Date(2026,11,19,10,15,0)/g' fixture.tsx src/ui/{Chats,ChatTranscript}.tsx ../../static/shared/activity-timestamp.js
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
s/<VideoView player={player}/<VideoView testID={ended?"chat-video-ended":undefined} player={player}/' src/ui/ChatVideoDialog.native.tsx
grep -q 'player.addListener("playToEnd"' src/ui/ChatVideoDialog.native.tsx
grep -q chat-video-ended src/ui/ChatVideoDialog.native.tsx
sed -i 's/expanded={animalsOpen}/testID={animalsOpen?"chat-emoji-open":"chat-emoji-closed"} expanded={animalsOpen}/' src/ui/Chats.tsx
grep -q chat-emoji-closed src/ui/Chats.tsx
# Keep the Android fixture's open marker tied to the button's release event.
# The tray can already be visible while the button still paints pressed.
sed -i '
  /export function Button(/,/^}$/ {
    /const pending = busy || working;/a\
  const [emojiPressed,setEmojiPressed]=useState(false);\
  const watchEmojiRelease=Platform.OS==="android" && (testID==="chat-emoji-open" || testID==="chat-emoji-closed");
    s/testID={testID}$/testID={watchEmojiRelease \&\& emojiPressed \&\& testID==="chat-emoji-open" ? undefined : testID}/
    /disabled={disabled || pending} onPress/i\
    onPressIn={watchEmojiRelease ? () => setEmojiPressed(true) : undefined}\
    onPressOut={watchEmojiRelease ? () => setEmojiPressed(false) : undefined}
  }
' src/ui/components.tsx
grep -q 'testID={watchEmojiRelease && emojiPressed' src/ui/components.tsx
grep -q 'onPressOut={watchEmojiRelease' src/ui/components.tsx
# iOS exposes the keyboard return key as another button called Send.
sed -i "s/<Button compact label={copyText('Send')}/<Button compact testID='chat-composer-send' label={copyText('Send')}/" src/ui/Chats.tsx
grep -q chat-composer-send src/ui/Chats.tsx
if [[ ${MATCHED_SIZES:-false} == true ]]; then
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
else
  # The sent photo reserves space before its deferred thumbnail mounts and
  # decodes. Expose the actual load event on the accessible photo button.
  sed -i '
    /^  if(kind===.photo.)return/i\
  const [thumbnailLoaded,setThumbnailLoaded]=useState(false);
    /Open photo/s/<Pressable /<Pressable testID={thumbnailLoaded?"chat-thumbnail-loaded":undefined} /
    s/<Image accessibilityLabel={name} source={source}/<Image onLoad={()=>setThumbnailLoaded(true)} accessibilityLabel={name} source={source}/
  ' src/ui/ChatAttachment.native.tsx
  grep -q 'testID={thumbnailLoaded?"chat-thumbnail-loaded":undefined}' src/ui/ChatAttachment.native.tsx
  grep -q 'onLoad={()=>setThumbnailLoaded(true)}' src/ui/ChatAttachment.native.tsx
  # Keep an independent receipt from the real photo dismissal callback. A
  # synthesized XCTest event alone doesn't show that React Native handled it.
  sed -i '/title={copyText(.Photo.)}/s/onClose={()=>setOpen(false)}/onClose={()=>{\
    setOpen(false);\
    if(Platform.OS==="ios"){\
      try { new File(Paths.cache,"chat-photo-close-handled").create({overwrite:true}); }\
      catch { console.warn("Could not record the photo dismissal callback"); }\
    }\
  }}/' src/ui/ChatAttachment.native.tsx
  grep -q 'chat-photo-close-handled' src/ui/ChatAttachment.native.tsx
  # Observe the real draft and Menu release in the standalone iOS fixture.
  # A leading space passes a substring lookup, and the attachment can be
  # ready while Pressable still paints the pressed background.
  # Record input events after the current turn so diagnostic I/O does not
  # run inside the touch or focus handler.
  sed -i '
    1i\
import {File as VisualReceipt,Paths as VisualPaths} from "expo-file-system";
    /^function ChatIcon(/i\
function recordComposerEvent(event: "touch" | "release" | "cancel" | "focus" | "blur") {\
  setTimeout(()=>{\
    try { new VisualReceipt(VisualPaths.cache,"chat-composer-"+event).create({overwrite:true}); }\
    catch { console.warn("Could not record composer event",event); }\
  },0);\
}
    /value={draft} maxLength={2000}/i\
        testID={Platform.OS==="ios" && draft==="Typing a reply"?"chat-draft-exact":undefined}\
        {...(Platform.OS==="ios"?{\
          onTouchStart:()=>recordComposerEvent("touch"),\
          onTouchEnd:()=>recordComposerEvent("release"),\
          onTouchCancel:()=>recordComposerEvent("cancel"),\
          onFocus:()=>recordComposerEvent("focus"),\
          onBlur:()=>recordComposerEvent("blur"),\
        }:{})}
    /^function ChatIcon(/a\
  const [menuReleased,setMenuReleased]=useState(false);
    /accessibilityLabel={copyText(label)} accessibilityHint={hint}/a\
    {...(Platform.OS==="ios" && label==="Menu"?{\
      onPressIn:()=>setMenuReleased(false),onPressOut:()=>setMenuReleased(true),\
      testID:menuReleased?"chat-menu-released":undefined,\
    }:{})}
  ' src/ui/Chats.tsx
  grep -q 'const \[menuReleased,setMenuReleased\]' src/ui/Chats.tsx
  grep -q chat-draft-exact src/ui/Chats.tsx
  grep -q 'onFocus:()=>recordComposerEvent("focus")' src/ui/Chats.tsx
  grep -q chat-menu-released src/ui/Chats.tsx
fi
if [[ ${WEB_ONLY:-false} == true ]]; then
  CI=1 npx --no-install expo export --platform web --output-dir "$tmp/dist"
  exit 0
fi
CI=1 npx --no-install expo export --platform all --output-dir "$tmp/dist"
mkdir -p "$tmp/native"
for platform in ios android; do
  cp "$tmp/dist/_expo/static/js/$platform/"*.hbc "$tmp/native/$platform.hbc"
done
