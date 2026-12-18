# Player avatars and match feedback

The backend assigns a profile image and saves its stable URL in
`User.picture_url`. Provider logins preserve the assigned avatar. Computer
opponents have a separate image pool and retain a Computer label.
[Firestore inventory](app-content.md#avatar-artwork-and-inventory) controls
assignment, shop listings and artwork. The checked-in manifests preserve
legacy IDs and paths. Cosmetic randomness stays independent of seeded gameplay.

In the web match menu, **Sound off / Sound on** saves a browser-local preference.
Sounds default off. When enabled, short synthesized cues distinguish piece moves,
placements, captures, hits and misses, card actions and dice rolls. Misses make a watery splash; hits make a short, low explosion. A cue plays only after a newly
accepted move; initial loads, repeated polls, history playback and reconnects stay
silent. Browsers require a user gesture before audio can play. No audio assets or
third-party requests are required.

New pieces pulse in, cards flip, dice roll, moving pieces lift slightly, and captured
pieces shrink away. These effects supplement each game's authored animations. OS
reduced-motion preferences disable the motion. No animation changes a move, result
or timing rule.

## Verification

- Python tests cover asset selection, replacement, retirement, persisted assignment, legacy-account
  backfill, provider-picture replacement and repeat-login persistence and stable computer selection.
- JavaScript tests cover event transitions, duplicate suppression and silent replay,
  offline, account/match switch cases.
- Browser checks should enable synthesized audio, make moves in board, card and dice
  games, confirm repeated updates and history playback stay silent, save/reload the
  preference, and check reduced-motion behavior on desktop and mobile emulation.

For a manual check, open a match, use the match menu to turn sound on, and make a
move. Check that polling stays silent. Reload, browse match history, then
disconnect/reconnect: old events should not replay. Try the same sequence with sound
off and reduced motion enabled. Real iPhone/iPad Safari audio should also be checked
before presenting; automated Chrome emulation does not replace that check.
