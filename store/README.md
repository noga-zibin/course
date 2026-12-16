# BuildPlay · App Store and Google Play

![Call. Play. Catch up. Two friends on a call next to a chess knight and pawn.](google-play/feature-graphic.png)

**BuildPlay: Board Games** · English (United States) · Prepared for review

Lead with the moment a friend spots your move. The first screenshot shows two players on video and the board in the same frame. The rest of the page shows how to invite a friend, take turns on different schedules and find another game.

<p>
<img src="google-play/phone/01-call.png" width="24%" alt="Video chat while you play chess">
<img src="google-play/phone/02-checkers.png" width="24%" alt="Take turns in checkers">
<img src="google-play/phone/03-four.png" width="24%" alt="A new round of four in a row">
<img src="google-play/phone/04-friends.png" width="24%" alt="Send a chess invitation in chat">
</p>

## Files for the two listings

| | Apple App Store | Google Play |
|---|---|---|
| Copy | [Name, subtitle, keywords, promotional text and description](apple/en-US/) | [Title, short and full descriptions, release notes, alt text and YouTube copy](google-play/en-US/) |
| Screenshots | [6 iPhone](apple/iphone/) · [7 iPad](apple/ipad/) | [7 phone](google-play/phone/) · [7 small tablet](google-play/tablet-7/) · [7 large tablet](google-play/tablet-10/) |
| Artwork | [Icon reference](apple/icon-reference.png) for comparison with the archive | [Icon](google-play/icon.png) · [Feature graphic](google-play/feature-graphic.png) |
| Optional 20-second videos | [iPhone](apple/iphone-preview.mp4) · [iPad](apple/ipad-preview.mp4) | [YouTube master](google-play/youtube.mp4) · [Captions](google-play/en-US/youtube-captions.srt) |
| Reviewer drafts | [App Review notes](review/apple-notes.txt) · [Game index](review/games.html) | [App access](review/play-access.txt) |

## Handoff for the publisher or Muse

1. **Read the [release checklist](review/RELEASE.md) first.** Resolve the public iOS update channel, iPhone call controls, catalog rights, safety, login, reviewer access and support URL. Complete the [owner decisions](review/OWNER-INPUTS.md) and [privacy worksheet](review/PRIVACY.md) against the actual release builds. The [support page](web-drafts/support.html) and game index are drafts for later hosting.
2. **Use [handoff.json](handoff.json)** for the exact pasteable strings, app identifiers, ordered media paths, dimensions and SHA-256 hashes. Paths are relative to this directory. A null field needs a decision or an approved value. Keep private contacts, credentials and signed declarations in the appropriate consoles. Follow the [upload map](MEDIA.md) for placement, requirements and official sources.
3. **Compare the media with real devices.** The native screens use fictional chats, scripted moves and generated still portraits in simulated camera feeds. The recordings show the interface. Verify a live call between two release devices and replace any shots that differ from shipping behavior. The [capture notes](capture/README.md) document the sources and editing steps.
4. **Stage the listings only after those checks.** Use numeric order within each device folder. Publish the Play video to an approved YouTube channel if using it. Leave the [experiment variants](creative/STRATEGY.md) out of the initial upload. No store submission, public video upload or release is part of this kit.

After editing listing copy or media, run `python3 store/prepare-handoff.py` from the repo root to refresh the inventory. The script checks text limits and PNG dimensions, size and color format. Review video specifications and content separately.
