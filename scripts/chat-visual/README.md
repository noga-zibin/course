# Chat and website visual checks

Both checks run daily on GitHub Actions and accept manual runs. Use GitHub Actions for all captures. Both workflows use synthetic accounts and data on isolated runners. No emulator, credentials for user accounts or test storage are required on the developer machine. A new request replaces an older pending request while the current run finishes.

## Compare chat on real runtimes

Run `gh workflow run chat-visual.yml --ref main`. To use a specific **Portal apps** workflow run, add `-f build_run=RUN_ID`. The workflow verifies ancestry and native build inputs before using its simulator app and APK. If native inputs change, wait for a compatible build. A full native compilation is outside the screenshot job.

The disposable checkout exports the real chat and keyboard components using a fixture entry point. It supplies an in-memory mailbox, synthetic media, an archived avatar with an equipped frame, name effect and background, and deterministic message times. Menu stages an incoming share. The tests use the real preview and send controls. The native fixture copies local test bytes in place of the authenticated file transfer. The Android emulator uses an MPEG-4 Part 2 clip because the virtual H.264 and VP9 decoders produced black frames. The other targets use H.264. Both files contain the same pattern. Open the media screens to check playback controls. Audio may open the operating system's preview, chooser or share sheet. A screenshot cannot verify audible sound, camera hardware or end-to-end delivery. No fixture code goes into the published clients.

The four synthetic files in `media/` are fixed inputs. Their bytes match the chat fixtures from runs 50752345782 and 50758865448. CI still builds the app and sends, opens and captures the media on every run. To intentionally change the fixtures, use `bash scripts/chat-visual/media/generate.sh EMPTY_DIRECTORY` with FFmpeg and review the generated files before replacing them. Check playback and compare the resulting screens on all nine targets.

| Device | Logical viewport | Web engine |
| --- | --- | --- |
| iPhone 16 | 393 × 852 | WebKit |
| Pixel 7 | 412 × 915 | Chromium |
| iPad Air 11-inch | 820 × 1180 | WebKit |
| Laptop | 1440 × 900 | Chromium |

The emulator and simulators show their own software keyboards. Browser runs shorten the available viewport for typing. Desktop keeps its full viewport. System UI and font metrics vary by platform. Check the paired screenshots for content and geometry. Regression comparisons use a separate reference for each platform and state.

## Website audit

Run `gh workflow run site-visual.yml --ref main -f focus=all` for the browser suite, or choose `chat` for chat and contacts or `components` for isolated UI cases. Only a full run compares the website references. The component gallery includes all 25 profile frames and backgrounds, with all 22 name effects and three name colors, mounted in the same player UI as chat. The CI-only export instruments application code and tags JSX call sites. The runner takes screenshots during the platform browser journeys, extra visual journeys and isolated component cases. Platform tests skip opt-in game suites. Timing-sensitive storage tests retain their final frame. The original CI suites still use a normal production bundle.

The visual workflow restores only public avatar PNGs from a pinned pre-migration revision into the disposable checkout. The loopback server normally substitutes one icon for every avatar. The fixture keeps production services and contact data out of CI. Current catalog membership and asset delivery from production storage need separate verification.

The chat media journey also runs in full Chromium under the `pdf` project. It waits for a colored rule printed below the practice notes in the embedded document. Check the heading and text above that rule in the original screenshot. The headless shell projects retain coverage of the download instructions when the inline reader is unavailable. All three check the downloaded bytes.

The public directory journey visits the real `/game-index` handler on two isolated loopback servers. Each size captures the empty directory on port 8129, then scrolls all 72 synthetic listings on port 8130 to the footer. This keeps other tests’ game creation and deletion from changing the directory mid-run. Check title wrapping, article links, descriptions and footer navigation.

Extract **website-gallery** and open `index.html`. Filter the gallery by test name, viewport, image path, component source line or control. Use the source picker to find possible overflow or nearly blank frames. Inspect these files alongside the full-size JPEGs.

* `frames.json` maps every sheet and cell to the original image, test line, actual viewport, and possible blank or horizontally clipped content. Check flagged frames in context. Scrolling carousels and transient startup screens can trigger these indicators.
* `controls.json` links observed roles, labels and nearby test IDs to screenshots.
* `coverage.json` maps visible JSX sites to images and enumerates missing sites, unexecuted statements and missed branches. It also lists files outside the web bundle. JSX counts require a visible DOM descendant from the component tree at capture. Multiple states can share a JSX site. Hidden elements, fragments, spacers and native-only paths can remain unobserved.
* The statement, function and branch totals count executed instrumented code during the journeys. A separate total counts hits observed by capture time. In each file, `atCapture` associates a statement (`s`), function (`f`) or branch arm (`b`) with its line and one image taken after the hit. Counters are cumulative within a document. The image may show a later state. These include work with no visible effect. They cannot inventory every surface in a canvas, worker, browser prompt, native sheet, separate login provider or server-generated page.

## Reviewing changes

After an approved reference or comparator change, use `gh workflow run chat-visual.yml --ref main -f review_run=RUN_ID` to compare the original chat images again without rebuilding or starting devices. Use this only for reference checks. It requires a completed chat run on main with successful captures on every platform and unexpired raw screenshots. To check an app or test change, run a fresh capture instead.

Treat artifacts as untrusted data. Never execute downloaded scripts or replace reference sets blindly. Verify the workflow, branch, revision and job outcomes. A missing image or a failed test needs investigation before accepting a baseline.

In **chat-review** read `review.json` and inspect the paired sheets, full-resolution device artifacts and each changed image beside its approved reference and difference. System status icons are masked in comparison images. Verify both directions of chat, Yesterday above yesterday’s message and Today between the days until the earlier day scrolls out of view, both tablet panes, the complete composer and enabled Send with the keyboard open, profile artwork, previews, sent media, viewers, long history, scrolling and emoji. Copy only accepted PNGs from `current/` to `scripts/chat-visual/approved/`. Check the paths and dimensions.

If an iOS Maestro log ends mid-command, check `shots/maestro-errors.log` in the device artifact for exception types and call sites from the session log. The session can record a driver failure after the flow stops logging. An absent or empty diagnostic does not establish why the flow stopped.

For a failed direct XCTest walkthrough, check `shots/xctest-errors.log` in the device artifact for assertion errors while the paired inventory runs. An empty file means no matching error line was found. Check the completed job log for the full failure. A teardown image (`failure.png`) cannot replace a named checkpoint.

If XCTest interrupts a screenshot request, the driver can collect later
checkpoints from the same foreground session during teardown. Look for
`Screenshot interrupted at` in the error log. The interrupted frame stays
missing and the run still fails. The driver never repeats the interrupted
step or resumes past a failed UI action.

The standalone Pixel keyboard capture has three reviewed Android navigation renderings. The bottom 42 rows must exactly match the complete system bar in `pixel-02-keyboard.png` under `approved/light-navigation/`, `approved/dark-navigation/` or `approved/dark-navigation-2/`. The second dark rendering from run 50649261118 differs by one red level on the four raw system icons. The chat and keyboard always use the primary reference in `approved/`. Updating it does not change which system bars pass. When reviewing a new color, verify the raw system bar bounds and all four icons. Keep the alternate captures intact for inspection.

Use `06-video-controls.png` in the raw iOS artifacts to review the transport controls after tapping the video. The disposable iOS bundle exposes `chat-video-ended` on the player after its real `playToEnd` event. Each frame of the clip is identical, so a still image alone cannot establish that playback finished. Both chat checks require the timeline in the controls frame on every iOS device they capture. The separate `06-video-viewer.png` comparison checks the decoded frame.

Maestro taps once, then looks for the native Play button between animation waits. It saves one controls frame even if the accessibility label never appears. If the timeline is missing, compare that frame with the decoded viewer and check the tap and wait sequence in `maestro.log`. A hierarchy change alone cannot establish that the overlay appeared.

In `07-audio-viewer.png`, check the player title as well as the controls. Quick Look shows `tone` and Android shows `tone.wav`. The random download directory should never appear in the title. On Android, also check the job log for AudioPreview focus because the conversation behind the player contains the same filename.

The website comparison groups screenshots by test and project. Each group can contain multiple layouts. It compares small color samples to tolerate changing names, clocks and ordering. Fine details such as glyphs and individual icons still need full-size inspection. Use `layouts.json` for the raw groups, nearest candidates and additions or omissions, and `changes.html` for paired views when a reference exists. For a diagnostic comparison before approval, supply `-f reference_run=RUN_ID` from an earlier full audit with a **website-layouts** artifact. A diagnostic reference does not approve any image.

Review every changed group in full. When approved, copy only the accepted groups from the corresponding `candidate/<spec>.json` into `scripts/site-visual/approved/<spec>.json`. Preserve unrelated groups. A removed state can indicate lost test coverage even when the website is unchanged. Resolve unstable captures before accepting them. Investigate unintended changes, retain the existing references, and rerun on main. Resolve ambiguous changes by checking the intended behavior, source history and matching views. Fix any defects independently. Keep investigating if the evidence is incomplete.

The [VM review queue](../visual-expect/README.md#agent-handoff) handles both daily audits. During automated maintenance, return a verification request to the monitor. It starts a full run with a unique tracking ID. Unrelated manual experiments stay separate. Website audit failures do not block deployment.

The website gallery keeps explicit Playwright screenshot checkpoints in the
layout inventory even when a nearby layout looks similar. Only identical
samples share an entry for these checkpoints. For example, a single board
mark or a short error banner can fall within the ordinary similarity limits.
Extra samples do not participate in filtering later captures. The same
reference comparison limits apply to every sample.
