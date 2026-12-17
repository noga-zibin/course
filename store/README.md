# BuildPlay · App Store and Google Play

![Build. Play. Fun. Two friends on a call next to a chess knight and pawn.](google-play/feature-graphic.png)

**BuildPlay: Make & Play Games** · English (United States) · Name approved for both stores

**Social gaming platform with AI creation**

Approved Apple subtitle — **Create with AI, play together**

**Build. Play. Fun.** Ask the AI agent for a two-player race to the moon. Give the rockets a way to steal fuel. When the game is ready, invite a friend and see their reaction over a video call. The first screen shows an illustrative build conversation. The next screens feature games from the catalog.

<p>
<img src="google-play/phone/01-build.png" width="24%" alt="Make a game with an AI agent">
<img src="google-play/phone/02-call.png" width="24%" alt="Video chat while you play chess">
<img src="google-play/phone/05-friends.png" width="24%" alt="Send a game in chat">
<img src="google-play/phone/06-face.png" width="24%" alt="Voice and video calls">
</p>

[Watch the iPhone cut](creative/review/iphone-build-play-fun.mp4) · [Animated preview](creative/review/iphone-build-play-fun.gif) · [Earlier call layout comparison](creative/review/iphone-before-and-after.mp4)

## Files for the two listings

| | Apple App Store | Google Play |
|---|---|---|
| Copy | [Name, subtitle, keywords, promotional text and description](apple/en-US/) | [Title, short and full descriptions, release notes, alt text and YouTube copy](google-play/en-US/) |
| Screenshots | [7 iPhone](apple/iphone/) · [8 iPad](apple/ipad/) | [8 phone](google-play/phone/) · [8 small tablet](google-play/tablet-7/) · [8 large tablet](google-play/tablet-10/) |
| Artwork | [Icon reference](apple/icon-reference.png) for comparison with the archive | [Icon](google-play/icon.png) · [Feature graphic](google-play/feature-graphic.png) |
| Optional 20-second videos | [iPhone](apple/iphone-preview.mp4) · [iPad](apple/ipad-preview.mp4) | [YouTube master](google-play/youtube.mp4) · [Captions](google-play/en-US/youtube-captions.srt) |
| Reviewer drafts | [App Review notes](review/apple-notes.txt) · [Game index](https://buildplay.fun/game-index) | [App access](review/play-access.txt) |

## Handoff for the publisher or Muse

1. **Read the [release checklist](review/RELEASE.md) first.** Verify the public iOS export, physical device calls, catalog rights, moderation, login and reviewer access. Complete the [owner decisions](review/OWNER-INPUTS.md) and [privacy worksheet](review/PRIVACY.md) against the actual release builds. Check the live [support page](https://buildplay.fun/support), [rules](https://buildplay.fun/terms), [child safety standards](https://buildplay.fun/child-safety) and [game index](https://buildplay.fun/game-index).
2. **Use [handoff.json](handoff.json)** for the exact pasteable strings, app identifiers, ordered media paths, dimensions and SHA-256 hashes. Paths are relative to this directory. A null field needs a decision or a private value. The Play video URL is intentionally private. Keep private contacts, credentials and signed declarations in the appropriate consoles. Follow the [upload map](MEDIA.md) for placement, requirements and official sources.
3. **Use the private reviewer logins on the VM.** Muse can read `/home/yoav_zibin/.config/buildplay/store-review-logins.txt` as the VM owner. The first line is for Apple App Review and the second is for Google Play App access. Each address is the entire credential. Keep values out of Git, chat, logs, screenshots and public listings. Enter only the matching address in each console’s private reviewer field. Before submission, test each login while signed out using Email → Log in. No password or code is required. Check the initial 1,000 tokens before spending any. Repeat sign-ins do not reset the balance.
4. **Compare the media with real devices.** The native screens use fictional chats, scripted moves and generated still portraits in simulated camera feeds. The recordings show the interface. Verify a live call between two release devices and replace any shots that differ from shipping behavior. The [capture notes](capture/README.md) document the sources and editing steps.
5. **Stage the listings only after those checks.** Use numeric order within each device folder. The approved Play video is already unlisted on the yoav zibin YouTube channel with English captions. Read the watch URL from `/home/yoav_zibin/.config/buildplay/store-play-video-url.txt` on the VM and use it for the Play listing. Keep the link out of public Git. Do not re-upload. Leave the [experiment variants](creative/STRATEGY.md) out of the initial upload. Muse is [authorized to submit iOS 2.0.0](review/RELEASE.md#apple-submission-authorization) once all release checks pass. Stop and escalate any unresolved issue to the publisher before submitting. Keep automatic release after Apple approval enabled. Google Play timing is independent.

After editing listing copy or media, run `python3 store/prepare-handoff.py` from the repo root to refresh the inventory. The script checks text limits and PNG dimensions, size and color format. Review video specifications and content separately.
