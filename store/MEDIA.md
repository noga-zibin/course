# Upload map and specifications

English (United States). Use the originals from a Git checkout or GitHub’s **Download raw file** action. Preview images in the README and anything under creative/ are for comparing the work. Leave those out of the upload.

## Apple

| Field | Deliverable | Rule or choice |
|---|---|---|
| Name, subtitle, promotional text, keywords and description | [Apple text](apple/en-US/) | 30, 30, 170 characters, 100 UTF-8 bytes and 4,000 characters respectively. Trim the trailing newline. Promotional text is optional. [Apple field reference](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information/) |
| App icon | [Reference](apple/icon-reference.png) | The source is the opaque 1024 × 1024 [native icon](../frontends/portal/assets/icon.png). Verify in the archive. App Store Connect takes it from the build. |
| iPhone | [Portrait screenshots](apple/iphone/) | 1320 × 2868, large Dynamic Island display. Use the matching slot. |
| iPad | [Portrait screenshots](apple/ipad/) | 2064 × 2752, 13-inch display. Required because the native app supports iPad. |
| App previews | [Phone](apple/iphone-preview.mp4) and [tablet](apple/ipad-preview.mp4) | Optional, separate 886 × 1920 and 1200 × 1600 portrait files. Use the matching platform and language slot. Start with poster frames at 1.5 seconds on iPhone and 0.5 seconds on iPad. Check the builder conversation in the processed previews. |
| App Review | [Notes](review/apple-notes.txt) and [catalog](https://buildplay.fun/game-index) | Adapt to actual reviewer access. Put credentials and private contacts in the console only. |

Provide 1–10 images per required set. Apple can scale the large sets for smaller sizes when the interface is the same. Supply extra sizes if the interface materially changes. The first images often appear in search, so show Build first, with the call and board together second. Use the [screenshot table](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/) and [product page guidance](https://developer.apple.com/app-store/product-page/).

Up to three previews per supported size and language. Use actual app footage, with explanatory text or narration as needed. Each must be 15–30 seconds and at most 500 MB. For H.264, use progressive video up to High Profile level 4.0, at most 30 fps, target 10–12 Mbps and stereo AAC at 256 kbps, 44.1 or 48 kHz. Apple places previews before stills. Verify the poster frame, silent playback and processed result before submitting. See [preview technical requirements](https://developer.apple.com/help/app-store-connect/reference/app-information/app-preview-specifications/), [upload procedure](https://developer.apple.com/help/app-store-connect/manage-app-information/upload-app-previews-and-screenshots/) and [review rules 2.3.3–4](https://developer.apple.com/app-store/review/guidelines/#accurate-metadata).

## Google Play

| Field | Deliverable | Rule or choice |
|---|---|---|
| App name, short and full descriptions | [Play text](google-play/en-US/) | 30, 80 and 4,000 characters. The release notes go with the release. [Setup guide](https://support.google.com/googleplay/android-developer/answer/9859152?hl=en) |
| Icon | [PNG](google-play/icon.png) | 512 × 512, 32-bit RGBA, under 1 MB. No baked-in corner mask. |
| Feature graphic | [PNG](google-play/feature-graphic.png) | 1024 × 500, 24-bit RGB, required even when the optional preview is omitted. Room at center for the play control. |
| Phone | [Pictures](google-play/phone/) | 1080 × 1920. Keep the three consecutive gameplay images together after the Build introduction. |
| 7-inch tablet | [Pictures](google-play/tablet-7/) | 1224 × 2176, captured at a smaller Android tablet layout width. |
| 10-inch tablet | [Pictures](google-play/tablet-10/) | 1530 × 2720, captured at a larger Android tablet layout width. |
| Accessibility | [Descriptions](google-play/en-US/alt-text.csv) | Use the matching stem for each size. Keep descriptions under 140 characters. |
| Preview video | [YouTube source](google-play/youtube.mp4), [title](google-play/en-US/youtube-title.txt), [description](google-play/en-US/youtube-description.txt), [captions](google-play/en-US/youtube-captions.srt) | Uploaded unlisted with English captions. Get the watch URL from the [private VM handoff instructions](README.md#handoff-for-the-publisher-or-muse). Recheck embedding, age restrictions, ads and copyright claims before submission. Paste just the single video URL in Play Console. |
| App access | [Draft](review/play-access.txt) | Split between the console fields and add reusable private access as needed. |

Google’s general minimum is two screenshots, up to eight per device type. Use JPEG or opaque 24-bit PNG, within the console’s size limits. Phone dimensions 320–3840 px, longest side at most 2.3 times shortest. For game recommendation formats supply at least three gameplay images at 1080 × 1920 or 1920 × 1080. Keep any extra tagline below 20% of the image. Tablets here use 9:16 native UI with no added caption. Only use tablet slots where the build supports that form factor. Do not submit a tablet image as a foldable or Chromebook capture. Check the device catalog for extra distribution surfaces before opting in.

Google recommends showing gameplay within ten seconds, making at least 80% of the cut representative of use and designing for muted playback. A video unlocks some promotional surfaces but carries no guarantee of placement. Follow [Play preview asset specifications](https://support.google.com/googleplay/android-developer/answer/9866151?hl=en) and [metadata policy](https://support.google.com/googleplay/android-developer/answer/9898842?hl=en).
