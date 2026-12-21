# Matched screenshot review

The website audit records browser checkpoints, including repeated assertions and pages with no native route. This review has its own inventory. Each entry in [cases.json](cases.json) must have a screenshot in every requested runtime and size. A missing screenshot, failed action, application exception or incorrect resolution fails the job.

Run both workflows on GitHub Actions using a compatible **Portal apps** run. The build must still have the Android APK and iOS simulator artifacts. Both workflows check native compatibility before replacing the bundled JavaScript in disposable copies.

```sh
gh workflow run paired-visual.yml --ref main -f build_run=RUN_ID -f sizes=all
gh workflow run chat-visual.yml --ref main -f build_run=RUN_ID -f matched_sizes=true
```

| Logical size | WebKit | iOS simulator | Android emulator |
|---|---|---|---|
| Phone, 393 × 852 | 3× | iPhone 16 | Pixel 7, 480 dpi |
| Tablet, 820 × 1180 | 2× | iPad Air 11-inch | Pixel Tablet, 320 dpi |
| Laptop, 1376 × 1032 | 2× | iPad Pro 13-inch in landscape | Pixel Tablet, 320 dpi |

The wide native views exercise tablet layouts at laptop dimensions. The native clients retain their own system bars, safe areas and fonts. Use `sizes=phone` for a faster review of just the first row. Add `-f recovery_only=true` to run only settings, recovery, recipient profiles, walkthrough controls and the related store screens, numbered from 000 in that run’s inventory. Leave this option off for full reviews.

The recovery section simulates storage and network failures. It exercises confirmation, success and failure messages using local service results. Report and Build submissions stay on the runner. No real reports are filed and no accounts are deleted.

## Inspect the results

Download the `comparison-sheets` artifact for side-by-side previews and a copy of the inventory. Each paired capture artifact has numbered PNGs starting at 000, in the order of the sections and cases. Open the same number on web, iOS and Android. Check `errors.json` before using a frame. A failed action can leave the previously visible dialog on screen. Compare the date order, controls, names, images, scrolling and visible content. A valid image size cannot prove those details. The matched chat walkthrough uses named checkpoints from [the device flow](../chat-visual/flow.yaml). Each stage must exist on all nine targets.

## What these runs exercise

* The paired workflow mounts production components with synthetic data. Plus signs in case keys separate actions. Controls are addressed by test ID, accessibility label or displayed text. An equals sign changes a field. The runner invokes callbacks directly, including for controls outside the viewport. It does not establish that a user can tap them. Check the resulting screen before approving a state.
* The CI export adapts the website fixtures, instruments the controls and replaces live services. Public reader documents come from the disposable backend. The native privacy page uses its bundled policy. Contacts are fictional. Call controls have no camera, microphone or signaling session. Provider login, real purchases and backend delivery stay outside this check.
* The dedicated chat workflow drives the UI with Playwright and Maestro, including software keyboards, scrolling and photo, video and audio attachments. WebKit models the phone and tablet keyboards with smaller visible viewports. The operating system draws the native keyboards. The default scheduled chat and [website checks](../chat-visual/README.md) keep their existing reviewed references.
* The two manual matrices check the shared inventory. Use the separate instrumented browser report for source coverage. A browser assertion, an individual line of code and a visible UI state are different units.
