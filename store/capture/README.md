# Refreshing the store media

The [manual workflow](../../.github/workflows/store-media.yml) records staged scenes on GitHub runners. It uses a disposable checkout, existing simulator and debug hosts, and a dedicated JavaScript bundle. Keep these inputs separate from release signing, review accounts and distribution. Never run the staging hooks in a development or release checkout.

## Source and scope

- [Call and game takes](https://github.com/yoav-zibin/course/actions/runs/49702794984) and [Build takes](https://github.com/yoav-zibin/course/actions/runs/49704887833). The first Apple takes were complete before a logging thread failed during shutdown. [A clean rerun](https://github.com/yoav-zibin/course/actions/runs/49704577013) verified the fix. Raw takes expire after seven days. The edited masters and source recipes stay here.
- The portal supplies the native screens, call controls, player tiles and game views. [prepare.cjs](prepare.cjs) loads selected public package versions and checks the rules and UI code digests against [games.json](games.json). Review any changed game package, code and rights before updating the pins. [entry.tsx](entry.tsx) supplies a staged library, fictional Orbit Race builder thread, chat, invitations and local match states. The Build scene uses an illustrative reply and no actual game creation request. Record the current UI again before release, including any newly added safety actions. These scenes exercise presentation only.
- Maya and Eli are fictional. [callers.jpg](callers.jpg) contains generated adult portraits. The camera tiles use stills in place of a media connection and start in repositioned locations. No customer chat, live call, microphone audio or contact book is involved. Recheck every promoted feature with real devices. Obtain permission for any replacement faces, voices or other content.
- The feature graphic uses the same portraits and custom chess art. Both icons derive from the [app asset](../../frontends/portal/assets/icon.png). The headlines use [Plus Jakarta Sans](../creative/source/Plus-Jakarta-Sans-LICENSE.txt). [music.cjs](../creative/source/music.cjs) synthesizes the instrumental track without samples.
- Edits include trimmed and retimed scenes, text overlays, crops to the store aspect ratios, and Android system status cleanup. The iPad stills use the large store canvas. Keep the [iPhone controls issue](../review/RELEASE.md) open until verified on a production candidate.

## Capture on GitHub

Check that each matrix `source` in the workflow still offers its named artifact. After expiry, point the matrix at fresh, trusted, compatible main-branch runs of [Portal apps](../../.github/workflows/portal-apps.yml). Keep the simulator ZIP and Android debug host names and native dependencies aligned. The staging hooks match source strings in the portal. Review them when the app or call layout changes.

From a checkout with GitHub CLI access, run the following and note the resulting run number.

```sh
gh workflow run store-media.yml --repo yoav-zibin/course --ref main -f platform=both
gh run list --repo yoav-zibin/course --workflow store-media.yml --limit 3
```

## Edit in a scratch directory

Start at the repository root. Set RUN to the numeric run ID after capture completes. Use Node 22, npm, Python 3 and FFmpeg with libx264 and AAC. Set FFMPEG to an executable path if needed.

```sh
repo="$PWD"
source_dir="$repo/store/creative/source"
scratch="$(mktemp -d)"
cd "$scratch"
gh run download "$RUN" -R yoav-zibin/course -n store-android -D android
gh run download "$RUN" -R yoav-zibin/course -n store-iPhone -D apple
gh run download "$RUN" -R yoav-zibin/course -n store-iPad -D apple
# A new capture includes all scenes. The original edit used two sets of takes.
mkdir builder
cp apple/*.mov android/*.png android/*.mp4 builder/
npm install --prefix "$source_dir" --no-package-lock
```

Inspect the raw recordings and numbered Android frames. The exact markers in [apple.cjs](../creative/source/apple.cjs), [google.cjs](../creative/source/google.cjs), [iphone.cjs](../creative/source/iphone.cjs), [ipad.cjs](../creative/source/ipad.cjs) and [gpvid.cjs](../creative/source/gpvid.cjs) are specific to the original takes. Adjust for new launch and animation timings, screen dimensions, controls and system insets. For video, each row gives the input, source start in seconds, output duration, optional title, vertical title position as a fraction of height and playback rate. Keep the cut at 20 seconds or change the music, captions and renderer together.

The commands below overwrite the corresponding deliverables in the checkout. Keep intermediates in the scratch directory.

```sh
node "$source_dir/icons.cjs"
node "$source_dir/feature.cjs"
node "$source_dir/music.cjs"
node "$source_dir/google.cjs"
node "$source_dir/gpvid.cjs"
node "$source_dir/apple.cjs" iPhone
node "$source_dir/apple.cjs" iPad
node "$source_dir/iphone.cjs"
node "$source_dir/ipad.cjs"
cd "$repo"
python3 store/prepare-handoff.py
```

Compare the full galleries at phone size and full resolution. Check for outdated extra files in the folders. Review every cut with audio on and off, including the first and last frames, poster positions and any transitions. Verify the [specifications](../MEDIA.md), alt text, captions, app name and actual release UI again. Keep raw files, sign-in details and local dependencies out of commits.
