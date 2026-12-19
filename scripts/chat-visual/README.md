# Chat and website visual checks

Use GitHub Actions for all captures. Both workflows run against synthetic accounts and data on isolated runners. No emulator or test storage is needed on a developer machine.

## Compare chat on real runtimes

Run `gh workflow run chat-visual.yml --ref main`. To use a specific **Portal apps** workflow run, add `-f build_run=RUN_ID`. The workflow verifies ancestry and native build inputs before using its simulator app and APK. If native inputs have changed, wait for a compatible build. A full native compilation is outside the screenshot job.

The disposable checkout exports the real chat and keyboard components using a fixture entry point. The fixture supplies an in-memory mailbox, local sample files and deterministic message times. The menu stages a share instead of opening the OS picker. Tests use the actual preview and send controls. No fixture code is included in the published clients. Video and audio viewer checks use real files in the browser. Native attachment checks cover sending and the resulting message controls.

Compare the iPhone 16, Pixel 7 and iPad Air 11-inch captures with the web at their logical screen sizes, plus laptop web at 1440 × 900. The emulator and simulators show their own software keyboards. Browser runs shorten the available viewport for typing. Desktop keeps its full viewport. System UI and font metrics vary between platforms.

## Website audit

Run `gh workflow run site-visual.yml --ref main -f focus=all` for the browser suite, or choose `chat` for chat and contacts. The CI-only export instruments application code and tags JSX call sites. The runner captures checkpoints in the existing platform journeys and extra visual journeys. Timing-sensitive storage tests retain their end frame. The original CI suites use a normal production bundle.

Extract **website-gallery** and open `index.html`. Review the sheets and use `frames.json` to locate individual images and original test lines. Inspect `coverage.json` for source locations with missing screenshots, unexecuted statements and missed branches. A JSX location is counted when the collector finds a visible DOM descendant through the React component tree. A component can produce many UI states from the same line. Text in a canvas, cross-origin content, OS dialogs, and workers cannot be inventoried by that measure. An executed line alone provides no visual evidence.

## Reviewing changes

In **chat-review**, read `review.json` and inspect the native/web sheets, full-resolution images in the device artifacts, and each changed image beside its approved reference and difference. System status icons are masked in the comparison. Verify both directions of chat, Yesterday and Today, the complete composer and Send button with the keyboard open, attachment previews and sent media, long history, scrolling and emoji. Check both tablet panes. Investigate a missing image as a failed capture.

Only after visual approval, copy the specific accepted PNGs from `current/` into `scripts/chat-visual/approved/`. Check the paths and dimensions. Never copy arbitrary archive contents, execute an artifact, or replace the reference set blindly. Re-run the workflow on main. For an unintended change, fix the application or unstable capture and verify against the unchanged references. Leave ambiguous changes for the owner. Manual diagnostics do not trigger the automatic CI repair worker.
