# Player avatars and match feedback

The web portal assigns one of 1,000 animal avatars for every account. The server saves the URL in `User.picture_url`. Existing provider pictures and missing pictures are replaced during the startup
account migration. Later provider logins preserve the assigned animal avatar. Ten red animal avatars identify computers, with the word
“Computer” retained beside them. The same stable player-ID mapping is used in the
portal and game context. Game clients receive picture URLs but choose whether to
render them.

`static/avatars/manifest.json` describes all 1,010 generated PNGs (96 × 96).
User variants combine 20 animals, five palettes, five accessories and two expressions.
Assets total about 7.7 MB; the service worker caches only pictures actually requested,
not the entire catalog. New profile selection uses cosmetic randomness outside
`ctx.random`; game logic and its seeded randomness are unchanged.

In the web match menu, **Sound off / Sound on** saves a browser-local preference.
Sounds default off. When enabled, short synthesized cues distinguish piece moves,
placements, captures, hits and misses, card actions and dice rolls. Battleship misses make a watery splash; hits make a short, low explosion. A cue plays only after a newly
accepted move; initial loads, repeated polls, history playback and reconnects stay
silent. Browsers require a user gesture before audio can play. No audio assets or
third-party requests are required.

New pieces pulse in, cards flip, dice roll, moving pieces lift slightly, and captured
pieces shrink away. These effects supplement each game's authored animations. OS
reduced-motion preferences disable the motion. No animation changes a move, result
or timing rule.

## Verification

- Python tests cover asset counts/dimensions, persisted assignment, legacy-account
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
