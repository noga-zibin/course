# Weekly BuildPlay game audit · December 12, 2026 ET

**819 published games and 3,292 of 3,292 verified roster/device cases.** The all-games run passed 3,290 cases on the first attempt. Solo desktop Pente v6 and four-player mobile Bester Bube v2 hit a shared end-of-match issue. All ten cases for those two published games passed after the Portal repair. It used seed `3128201527` and commit `ced71415`, starting at 10:01 pm ET and finishing at 11:27 pm ET. [All-games workflow](https://github.com/yoav-zibin/course/actions/runs/49059315461) · [Pinned catalog](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16653380615)

## Coverage

The catalog listed 1,646 game/player-count combinations. Each ran on desktop Chromium and Pixel 7 mobile Chromium on GitHub-hosted runners with disposable loopback servers. The 12 reports contained one result for every expected game ID, version, roster and device. Every replay matched the corresponding job log and seed. 3,292 cases opened a board. The first run recorded 219,856 input and handoff actions. For 191 cases, the replay recorded zero acknowledged moves, so those cases provide no evidence of a saved turn. In 34 games this applied to every roster and device. For example, Crossroads Journal requires a nonempty text entry before it enables a choice, and the audit generated pointer and touch events only.

| Profile | Expected | Initial passes | Initial failures | Verified passes including retries | Cases with zero saved moves on first run |
| --- | ---: | ---: | ---: | ---: | ---: |
| Desktop Chromium | 1,646 | 1,645 | 1 | 1,646 | 92 |
| Pixel 7 mobile Chromium | 1,646 | 1,645 | 1 | 1,646 | 99 |

| Shard | Cases | Passed on first run | Failed on first run | Matched replay/log pairs | Results |
| ---: | ---: | ---: | ---: | ---: | --- |
| [1](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339645) | 275 | 275 | 0 | 275 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16654560872) |
| [2](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339632) | 275 | 275 | 0 | 275 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16653594250) |
| [3](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339766) | 275 | 274 | 1 | 275 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16654078443) |
| [4](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339646) | 275 | 275 | 0 | 275 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16653913899) |
| [5](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339623) | 274 | 274 | 0 | 274 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16655156286) |
| [6](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339712) | 274 | 274 | 0 | 274 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16655106519) |
| [7](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339641) | 274 | 274 | 0 | 274 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16655555616) |
| [8](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339704) | 274 | 274 | 0 | 274 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16654724287) |
| [9](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339689) | 274 | 274 | 0 | 274 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16655288190) |
| [10](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339683) | 274 | 273 | 1 | 274 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16656016385) |
| [11](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339729) | 274 | 274 | 0 | 274 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16656470941) |
| [12](https://github.com/yoav-zibin/course/actions/runs/49059315461/job/150907339643) | 274 | 274 | 0 | 274 | [Artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16655369133) |

## Pente v6 and the shared Portal

Solo Pente on desktop reached a five-in-a-row computer win. After 29 inputs, the audit had a coordinate for **Zoom out**. The finished-board toolbar appeared at that location as the next drag began. Releasing the pointer activated **Share match**. The clipboard copy succeeded, but the Portal gave its confirmation the error styling and alert role and recorded it as a visible error. The test failed on the “Invite link copied” alert. The original replay recorded four acknowledged moves when it failed. The network trace shows that the fifth move subsequently synced with HTTP 200 and match status `over`. The screenshot, accessibility tree, and pointer and sync events are in the [shard 3 artifact](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16654078443).

A replay of the pinned package at the original commit and seed reproduced the same alert on action 30. It failed only on solo desktop. Both screenshots show the completed game, the copy confirmation and the focused share button. An earlier replay request queued behind the all-games run was canceled before it started. The replay on the original commit used a separate validation tag so it could run immediately. [Original-commit reproduction](https://github.com/yoav-zibin/course/actions/runs/49062883977)

Commit `2e399a73` gives successful match-link copies a dismissible status message. The Portal also exposes local match completion to the audit. When the audit sees that state before the final cloud acknowledgement, it stops generating board inputs and requires the terminal sync to succeed. The shared spectator-link regression now exercises the Web Share and clipboard paths. It passed on its first attempt on both desktop and mobile. [Repair commit](https://github.com/yoav-zibin/course/commit/2e399a73931dd9c66f62c9fcb34a9df33c06dcb8) · [Shared CI and deployment](https://github.com/yoav-zibin/course/actions/runs/49063156410)

All four Pente v6 cases passed on the exact candidate before it reached `main`. Its pinned package hash matched the original. The solo desktop replay matched all 29 original events through the winning move, then observed five saved moves and match status `over`. The Portal deployed through shared CI, and the compatible iOS TestFlight publish step succeeded. [Exact candidate](https://github.com/yoav-zibin/course/actions/runs/49062506848) · [TestFlight publish](https://github.com/yoav-zibin/course/actions/runs/49063156327)

After deployment, a fresh catalog fetch returned the same Pente ID and v6 package hash. All four cases passed again with the published package. The repair changed shared Portal and audit code, so it required no game-content PATCH. [Published-version rerun](https://github.com/yoav-zibin/course/actions/runs/49064065448)

## Bester Bube v2 on mobile

The four-player game ended in a draw after 20 saved moves. On the original run, a tap at viewport coordinate (294, 117) landed on the finished board’s **Share match** button. The trace shows the successful share request and the same erroneous copy alert as Pente. The terminal save returned HTTP 200. [Shard 10 screenshot, trace and replay](https://github.com/yoav-zibin/course/actions/runs/49059315461/artifacts/16656016385)

Two original-commit reruns using the pinned v2 package and seed passed all six roster/device combinations. Browser timing changed the sampled input sequence, and neither ordinary rerun reproduced the final tap. A fresh fetch after deployment matched the original package hash. All six cases passed on the repaired revision, including 20 acknowledged moves and a terminal result in the four-player mobile case. [First original replay](https://github.com/yoav-zibin/course/actions/runs/49066248138) · [Second original replay](https://github.com/yoav-zibin/course/actions/runs/49066590885) · [Published-version rerun](https://github.com/yoav-zibin/course/actions/runs/49066249914)

A controlled comparison read the saved final tap from the original shard and verified that its coordinate hit the enabled share button on a finished, acknowledged four-player match. The first raw-coordinate attempts reached the button but timed out waiting for a confirmation on both revisions. They are retained as inconclusive diagnostics. [Original raw tap](https://github.com/yoav-zibin/course/actions/runs/49066948785) · [Corrected raw tap](https://github.com/yoav-zibin/course/actions/runs/49066951559)

Activating the verified target at that coordinate reproduced the copy alert on the original Portal. The old build required a click after the touch produced no confirmation. On the repaired Portal, touch produced one status message and zero copy alerts. Both captured 20 acknowledged moves. The screenshots show the red error treatment on the original and the neutral confirmation on the repair. This isolates the confirmation behavior. The timing of the original stray tap did not recur in the two ordinary baseline runs. [Original activation and screenshot](https://github.com/yoav-zibin/course/actions/runs/49067281158) · [Corrected activation and screenshot](https://github.com/yoav-zibin/course/actions/runs/49067284916)

The separate Play AAB workflow initially stopped during Gradle plugin resolution, before application compilation. Its build artifact identified the missing Foojay resolver. The failed-job retry on the same commit built the signed Android bundle and uploaded it to Play internal testing. One unrelated mobile email-linking test in shared CI passed on its built-in retry after a route mock reported that the request had already been handled. The clipboard regression passed without a retry. [Android build and upload](https://github.com/yoav-zibin/course/actions/runs/49063156364) · [Shared browser results](https://github.com/yoav-zibin/course/actions/runs/49063156410)

## Retained evidence

The private launcher directory `20261213T030000Z/evidence/` contains the catalog archive, per-package hashes, job logs, reports with embedded replays, and available screenshots, accessibility snapshots and traces for the original run and retries. The catalog archive SHA-256 is `684f877d3e1babf5f18ed80f907f5b54b62b22adb90f4f9c5a78f9136d5a1180`.

<details>
<summary>Catalog versions and player counts by game</summary>

Each device column lists the player counts with a verified pass for that version.

| Game | Game ID | Version | Supported players | Desktop passed | Mobile passed |
| --- | --- | ---: | --- | --- | --- |
| 1001 | `b972db13-6c02-4cf3-831d-30edfcad4332` | 2 | 2 | 2 | 2 |
| 1830 | `6b586dd4-724c-418f-a5e4-051fda8c010a` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| 1989: Dawn of Freedom | `967455e8-af67-4ba4-b3c3-74f639c4dd80` | 4 | 2 | 2 | 2 |
| 221B Baker Street | `a140bd3a-e699-4454-bc52-f58570a6c525` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| 4 player chess | `9ec4c247-3a06-4099-a529-7912e53f31fa` | 11 | 4 | 4 | 4 |
| 6-Card Golf | `1d267c80-a9ef-4751-9083-627dfb690314` | 3 | 2 | 2 | 2 |
| 7 Wonders: Cities | `4be8cf32-692d-4e27-af3d-85cc0010338e` | 3 | 3, 4, 5, 6, 7, 8 | 3, 4, 5, 6, 7, 8 | 3, 4, 5, 6, 7, 8 |
| A Few Acres of Snow | `0589bcf3-9bac-4597-a946-74780ec8737e` | 2 | 2 | 2 | 2 |
| A House Divided | `9a054693-75db-4fab-93be-c1c23215ba5c` | 4 | 2 | 2 | 2 |
| Aadu Puli Attam | `6c5f4697-1ed7-4d52-a2e2-ce8349c9614a` | 4 | 2 | 2 | 2 |
| Acey-Deucey | `aff5669e-5e38-49f4-b59f-208f1c74034f` | 3 | 2 | 2 | 2 |
| Achi | `e5f761c4-1ab9-4fd8-8dd7-4ca8dded6170` | 3 | 2 | 2 | 2 |
| Acquire | `670ba042-5a03-4459-b594-09fccd4c9804` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Adugo | `6de59849-e102-4c56-ba46-cdd55ffe08c8` | 3 | 2 | 2 | 2 |
| Age of Steam | `8f17c01a-5462-4f18-842f-0e7cf1911310` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Aggravation | `51ac3ade-c79d-4e17-a57e-1d087c50453f` | 13 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Agon | `f0178830-ef57-416a-ba55-cbab8d66a540` | 3 | 2 | 2 | 2 |
| Agram | `64d0ebb3-cd88-44cc-a6f0-eec2274b8fbe` | 2 | 2 | 2 | 2 |
| Alea Evangelii | `cedd2728-9fd9-4bd6-89b7-bbd3975fe7f3` | 3 | 2 | 2 | 2 |
| Alemungula | `46855787-e445-4cde-8cc7-82866d5d7e4c` | 3 | 2 | 2 | 2 |
| Alhambra | `7f8dde79-ad30-4047-a9fa-9616b410c5df` | 14 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Alibi Archive | `1b648430-0177-49c6-be50-80e57e7ae9b0` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Alice Chess | `e279c4c1-a18c-43e1-887e-1241c3fcc0db` | 4 | 2 | 2 | 2 |
| All Fives | `c7d6cbeb-e209-4260-a1b5-fcb0cf14ed0e` | 14 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Alquerque | `ed313b19-3bb0-45b9-906a-e119e5456fe7` | 13 | 2 | 2 | 2 |
| Aluette | `fcc34ae0-7b23-497d-accd-95daaf32955a` | 2 | 4 | 4 | 4 |
| American Mahjong | `8c2b39bd-b75c-4178-93fd-52a5f09af0f2` | 11 | 4 | 4 | 4 |
| Anagrams | `803d10a8-be41-4d08-a70b-ea14c355fae3` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Andernach Chess | `9170baea-0db0-4d7c-a9de-f308bc89bccc` | 5 | 2 | 2 | 2 |
| Annan shogi | `f7fba4e2-5a2b-444d-af93-85de49f40400` | 4 | 2 | 2 | 2 |
| Anti-Monopoly | `2fd42019-48fa-4736-9d60-9f0aa3629a1d` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Ard Ri | `00e49502-f229-494d-85a6-14f4680a3f8e` | 3 | 2 | 2 | 2 |
| Arimaa | `3b2be137-e8dc-4226-aa2b-205e7a83ed9e` | 7 | 2 | 2 | 2 |
| Armenian Draughts | `9d23beb9-2fb7-485c-b624-844148f72402` | 3 | 2 | 2 | 2 |
| Asara | `894d49d8-bc51-4b26-8de0-9251c232f1b7` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Ashtapada | `1f47440e-992e-44e4-8d0f-19298a13a3cc` | 3 | 2 | 2 | 2 |
| Ataxx | `0bd0b8dc-9aeb-4081-9e3c-5da7ae9554e4` | 10 | 2 | 2 | 2 |
| Atomic Chess | `e5549d5d-ab7a-4f31-aed4-3396c1bea2de` | 6 | 2 | 2 | 2 |
| Auction Bridge | `f4336532-0f09-446e-80b6-6a2dbca66b34` | 2 | 4 | 4 | 4 |
| Auction Whist | `5445e658-3052-4e91-b273-6b7e713bce21` | 2 | 4 | 4 | 4 |
| Auf Achse | `ebd5eecd-6291-40b1-89f3-d30a104019f0` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Aurora Stations | `ad4c812e-5583-4c29-b2ba-0ca75bc7fb5f` | 16 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Authors | `8a1e2afa-5445-4aea-a99d-ece1e5d35cde` | 5 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| Axis &amp; Allies: Battle of the Bulge | `3e81a7d8-ba97-4b64-b39b-6ddb7fe6c98e` | 4 | 2 | 2 | 2 |
| Axis &amp; Allies: D-Day | `67a7ea56-3f99-4c75-b323-57c9730b6cd8` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Axis &amp; Allies: Europe | `34ecc38e-7a41-4611-a29d-9f11692c4cdf` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Axis &amp; Allies: Guadalcanal | `b4bb523e-274e-45db-be3d-a6ebecf15728` | 4 | 2 | 2 | 2 |
| Axis &amp; Allies: Pacific | `6def41d5-f3f7-416e-bbfe-18be4e70ab33` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Ayoayo | `2141bbb5-4729-4b2e-9fde-30f830469784` | 11 | 2 | 2 | 2 |
| Azul | `881012c7-c713-4dba-a617-0f7d9b82a48f` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Azul: Stained Glass of Sintra | `8ec6ee12-8803-45b7-8a13-e040f7b1e8e4` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Baccarat | `1e67074e-5219-45f3-9c6c-d9da1df4fd88` | 3 | 2 | 2 | 2 |
| Back to the Future: Back in Time | `d5ea11bf-5b48-4fb2-a61d-e106d182e874` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Backgammon | `5f5293c3-2a3a-4eec-b631-9debf59be0ca` | 15 | 2 | 2 | 2 |
| Bagels | `a21b22bb-fc9d-462e-9201-6128c06e763c` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Bagh Bandi | `fff03bee-ad8f-44ce-9e6d-1054b1bea0b5` | 3 | 2 | 2 | 2 |
| Bagh-Chal | `018018d2-edd6-49ef-84b1-9c6cc7b6f535` | 4 | 2 | 2 | 2 |
| Balloon Cup | `647191df-3e67-4531-8906-007a96b95687` | 2 | 2 | 2 | 2 |
| Balut | `42bd63dd-baad-43b8-a354-c6d9b5d2e0be` | 11 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Banqi | `4d5a12b7-ff99-4b8a-890f-aea9315edd4f` | 9 | 2 | 2 | 2 |
| Bao | `9570c7f2-816b-4d34-b89e-f9f37553da16` | 10 | 2 | 2 | 2 |
| Bar Dice | `9c691eb7-51cb-4050-9399-7ce6550973b1` | 5 | 2, 3, 4, 5, 6, 7, 8, 9, 10 | 2, 3, 4, 5, 6, 7, 8, 9, 10 | 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| Barbu | `78dcc436-11c4-4d49-8c30-3a4e7d7d13c0` | 4 | 4 | 4 | 4 |
| Barbut | `52ce3d15-d2df-4de8-be8e-7b8f07169b31` | 3 | 2 | 2 | 2 |
| Barnyard Relay | `42d54dbe-8543-431c-8c8c-ed2268b904d0` | 4 | 3, 4 | 3, 4 | 3, 4 |
| Bashni | `a4a18476-a2ee-412c-aabc-4696705a7c77` | 4 | 2 | 2 | 2 |
| Basra | `6ac11aac-8f3e-4d6b-9c30-79e7ca8af95b` | 2 | 2 | 2 | 2 |
| Bastra | `515b2eec-7f69-459f-a6b4-6f667dfa54b5` | 2 | 2 | 2 | 2 |
| Battle Cry | `b9bcbd92-11d1-47b4-acbb-12f8f19858f8` | 4 | 2 | 2 | 2 |
| Battle Dice | `1a233bfb-9141-4fa4-a032-f13a29df87a1` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Battle Sheep | `2421b144-2f50-4c51-acd5-61b58ef87e90` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Battleship | `c0db7c63-6643-4643-91c6-c22f4f0a0ced` | 10 | 2 | 2 | 2 |
| Bauernskat | `34dda150-9231-4d6d-b534-a4b97e05d07b` | 3 | 2 | 2 | 2 |
| Bavarian Tarock | `a0f4e7d3-1cca-46c9-aeca-0edafae9d65a` | 2 | 3, 4 | 3, 4 | 3, 4 |
| Beacon Blackout | `775281a7-70ca-4314-bf37-4a6ea12fdd33` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Beat the Landlord | `096152e8-296d-49cc-b662-23a006f7c2ce` | 8 | 3 | 3 | 3 |
| Beetle | `872da4b4-8d18-45e6-92d9-002cadd67f26` | 3 | 2 | 2 | 2 |
| Beggar-My-Neighbour | `24a7f114-8567-49ea-b4cf-e24481c8c991` | 3 | 2 | 2 | 2 |
| Bergen | `b78abbca-59bd-444e-8d5c-034b4432d402` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Berolina Chess | `7327fc1b-1538-4846-8f80-f52be1aca0eb` | 4 | 2 | 2 | 2 |
| Bester Bube | `97697359-6eff-4506-b724-b196eea693eb` | 2 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| Biblios | `3ee92652-d233-4309-9c14-022e5b24efe8` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Bid Euchre | `991a0540-4850-4a21-a0af-f2b822cc7663` | 5 | 4 | 4 | 4 |
| Bierkopf | `f17b6b3f-a930-425b-b3e1-98a9401b176f` | 2 | 4 | 4 | 4 |
| Big Two | `85b02c4a-0bfa-4190-92c2-4a93865d43b7` | 7 | 4 | 4 | 4 |
| Bingo | `19caa9ef-9bcf-46c4-8d3f-02fd160f13a1` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Binokel | `29d5395d-aabc-41be-acb6-eddfc6bf0fd6` | 3 | 2 | 2 | 2 |
| Biriba | `0724bf6d-aa80-4dcb-a94d-c1492c9476c4` | 3 | 2 | 2 | 2 |
| Bisca | `53fcf84d-b6e5-4af2-b17e-417e378f0944` | 2 | 2, 4 | 2, 4 | 2, 4 |
| Bizingo | `24919224-c6b7-4cba-be43-7a344d91037c` | 3 | 2 | 2 | 2 |
| Black Box | `6189242e-529e-43b5-b273-73323639e9a5` | 3 | 2 | 2 | 2 |
| Black Maria | `c0607c4d-a19a-4412-af32-2735b11d06ee` | 3 | 3 | 3 | 3 |
| Black Orchestra | `0da941a6-9ffe-44e6-ab94-13a06d48dbfa` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Black Peter | `fe3b5df9-2d01-452f-b30a-7d07ed708994` | 3 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Blackjack | `a51c6c5b-30f4-46b4-b061-0621ff598588` | 11 | 2, 3, 4, 5, 6, 7 | 2, 3, 4, 5, 6, 7 | 2, 3, 4, 5, 6, 7 |
| Blackjack (Dealer Duel) | `ce677104-8b5d-4b61-8b16-3e4045b31ab0` | 3 | 2 | 2 | 2 |
| Blackjack Table | `1f89dbe5-4ea8-4248-9637-c8afcdb43097` | 4 | 1, 2, 3 | 1, 2, 3 | 1, 2, 3 |
| Blitzkrieg | `2ad15f22-7663-4653-8ca8-ea6954214485` | 4 | 2 | 2 | 2 |
| Block Dominoes | `2ffcbf31-e894-4cf7-a59e-8d49924c53fb` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Blokus | `8f653dbc-f7db-4780-9336-326666101847` | 5 | 2, 4 | 2, 4 | 2, 4 |
| Blokus (Declarative) | `d07f20a3-91b9-4dc7-8639-7ae7a54ed056` | 6 | 2, 4 | 2, 4 | 2, 4 |
| Blue Moon City | `94c45ccc-cf02-4f86-aa42-4204936f9500` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Bo Bing | `17611851-ae1f-4420-b479-fda58a057b08` | 7 | 2 | 2 | 2 |
| Boggle | `7ef83fe8-54d9-4e5b-aedc-3a22ea3a7bae` | 8 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Boku | `cbf6eaff-5899-4552-959c-09f1ca70e443` | 4 | 2 | 2 | 2 |
| Boston | `c82cdbb8-8116-4b29-ab7c-de4f23753882` | 2 | 4 | 4 | 4 |
| Bottom of the 9th | `b8f396d8-4442-4303-af93-c37cd29138d7` | 4 | 2 | 2 | 2 |
| Bourré | `8bc1862a-7472-4273-882a-be643e7eadaa` | 3 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| Brag | `442a937b-879e-4b40-b91d-c2f122b21dbe` | 2 | 3, 4, 5, 6 | 3, 4, 5, 6 | 3, 4, 5, 6 |
| Brandeln | `318ea94f-de34-4d1c-bf51-fb3d72d6a1d5` | 2 | 4 | 4 | 4 |
| Brandubh | `1becec3e-be31-4c5f-9427-53a8e7a5f8fd` | 3 | 2 | 2 | 2 |
| Brass: Lancashire | `b571b00f-7352-4764-9310-f0e3bb6ca81b` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Brazilian Draughts | `2d9e678c-9315-4263-b1c6-02db2658b758` | 6 | 2 | 2 | 2 |
| Brazilian Truco | `0e6247ef-586f-49d9-b73d-fc0e9c5df936` | 2 | 2, 4 | 2, 4 | 2, 4 |
| Breakthrough | `2fb4ca69-25f2-4d3b-ba40-bdb0be28903d` | 3 | 2 | 2 | 2 |
| Bridg-It | `332bffa4-e6a0-446e-b5a9-484e969c2d10` | 3 | 2 | 2 | 2 |
| Brisca | `19bbb1b5-2005-42c6-b751-c20a279e5906` | 3 | 2 | 2 | 2 |
| Briscan | `257a6ef6-3158-44a8-87d9-c15af3dcd5c2` | 2 | 2 | 2 | 2 |
| Brusquembille | `543f7905-0b8c-4094-9336-f7f3a345c465` | 2 | 2 | 2 | 2 |
| Brussels Sprouts | `e4ba9c49-0f9c-4f6d-9aa0-69e75e7d35cf` | 3 | 2 | 2 | 2 |
| Bulls and Cows | `83e1f741-be5a-4951-943d-818a019bbb5d` | 6 | 1, 2 | 1, 2 | 1, 2 |
| Bulls and Cows (Bulgarian) | `8d7471fa-fd7b-412c-9f81-c03dc6ab8112` | 3 | 2 | 2 | 2 |
| Bulls and Cows (Notebook) | `1640b2b8-6a0f-40e9-b0b3-1030ca1fd082` | 2 | 2 | 2 | 2 |
| Bulls and Cows Duel | `c52c2cde-d637-4156-a02d-30fc2af6b0e5` | 2 | 2 | 2 | 2 |
| Bulls and Cows Letters | `88bf60d7-643b-4514-96d3-f74091db63d4` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Bunco | `ea7b11a5-0b81-488e-9fff-6b897e608bf9` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Bura | `7af5b0e5-4ffb-4686-b73f-c3890a1568ff` | 2 | 2 | 2 | 2 |
| Buraco | `29b0a27f-bb27-458e-8a2a-e25fd04a907b` | 2 | 4 | 4 | 4 |
| Burgle Bros. | `b293f444-e995-4965-b3c2-edb517ccc388` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Bête | `65f3dd6f-d586-4bca-a78a-25d71140533b` | 2 | 3, 4, 5, 6 | 3, 4, 5, 6 | 3, 4, 5, 6 |
| Bầu cua cá cọp | `84498279-b3de-4b48-9e56-d67af632fbb7` | 3 | 2 | 2 | 2 |
| Cablecar Couriers | `7ce0ab88-dd8c-42bc-992d-6859e1efebd0` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Cabo | `3e418837-8a99-4cf3-a127-24c1c9ac53ad` | 2 | 2 | 2 | 2 |
| Calabresella | `a81c0177-aaec-40c2-b132-ef96b0bde9ea` | 2 | 3 | 3 | 3 |
| Call Bridge | `9bfbf1d3-1138-44e6-a937-7bf7dc281bbf` | 13 | 4 | 4 | 4 |
| Can't Stop | `429b0515-1cbe-4cd0-9519-e6a0242bec43` | 14 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Canadian Checkers | `ce7e61d2-cc3f-4d5f-95ca-727fdf02852a` | 4 | 2 | 2 | 2 |
| Capablanca Chess | `e8e83274-9903-4669-814f-9a336df0d478` | 4 | 2 | 2 | 2 |
| Carcassonne: The River | `7490fc55-5f88-4c05-ac55-f976b024555b` | 7 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Card Foundry | `1b234916-bafd-4a3d-9622-211cc199a403` | 4 | 3, 4 | 3, 4 | 3, 4 |
| Careers | `00e00ae5-39bc-409b-a234-f80ddc373f6b` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Carrom | `fad182c0-2eb4-40d2-92c8-a799bad6f8ba` | 3 | 2 | 2 | 2 |
| Carrot Dash | `2803870f-bc76-426e-8327-c14b34d4331d` | 2 | 3, 4, 5, 6 | 3, 4, 5, 6 | 3, 4, 5, 6 |
| Cartographers | `14a518fa-51a1-47af-8821-8eb4011470d0` | 8 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Cartographers (Two-Player) | `75e2c2ff-7fcc-4c35-af8c-1ec92ba6c8a1` | 9 | 2 | 2 | 2 |
| Casino | `c35ca213-32eb-46c3-99bd-057d6dc2a3a3` | 2 | 2 | 2 | 2 |
| Casino Hold'em | `d3112588-d856-4862-ac1b-59502af7bddc` | 3 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Casino War | `31cf7a90-88fd-4ace-94f5-099337eea572` | 7 | 1 | 1 | 1 |
| Casino War (Deck Duel) | `06d707ec-2f9b-42a8-84f7-780a10009b79` | 4 | 2 | 2 | 2 |
| Castle Rows | `10bfbf3d-501b-4ff0-ae4e-12b84090200a` | 1 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Catan | `eef4cdd2-ab5a-4e00-a3c9-9e801e7239c9` | 18 | 3, 4 | 3, 4 | 3, 4 |
| Catan: Cities &amp; Knights | `05c3a0f8-45e4-4de4-b150-eec40ddbb5c3` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Catan: Explorers &amp; Pirates | `24bb0fb8-c1f2-488f-ad44-0f25dcabae64` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Catan: Seafarers | `2b0eb3d7-d297-4aee-86e2-306fd5b29b2b` | 7 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Catan: Traders &amp; Barbarians | `ddf64729-967d-43a0-999c-a21a8dec0e2a` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Catch the Ten | `4c198ba6-8c6e-4950-b670-59fe235e33b9` | 6 | 4 | 4 | 4 |
| Categories (Elimination) | `be3b907f-fe30-453b-a0c8-78ddafdca3cf` | 3 | 3, 4, 5, 6, 7, 8, 9, 10 | 3, 4, 5, 6, 7, 8, 9, 10 | 3, 4, 5, 6, 7, 8, 9, 10 |
| Categories (Two-player) | `f34b666f-5f01-41d1-9b82-926280157656` | 3 | 2 | 2 | 2 |
| Cee-lo | `d5abb712-1eff-464a-9d1c-2dc4e9d1c15a` | 13 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Cego | `e7b03b6f-af8f-49b4-a401-2d35c67f668c` | 2 | 4 | 4 | 4 |
| Chancellor chess | `4d76a1fa-3630-4a07-8f0f-2c86cc64e252` | 3 | 2 | 2 | 2 |
| Chapaev | `6c897ef0-d2b5-4024-9db7-5a3729581192` | 4 | 2 | 2 | 2 |
| Chase the Ace | `bcac053c-a452-49e7-8736-899302470e31` | 4 | 2 | 2 | 2 |
| Chaturaji | `afd0bcc9-a810-4347-a7b3-6e6bb73e38e4` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Chaturanga | `578a73cd-2ba0-4da5-bc14-6fb233fe6a70` | 12 | 2 | 2 | 2 |
| Chaupar | `ce9a2d4d-3bfd-46e0-94ce-f9d4ae10e500` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Cheat (BS) | `50aafe00-b37a-4788-81f0-ee8a9552ce3f` | 2 | 3, 4, 5, 6 | 3, 4, 5, 6 | 3, 4, 5, 6 |
| Cheat (Duel) | `c91d806b-d261-4fa5-9eda-400ff6b20089` | 2 | 2 | 2 | 2 |
| Checkers | `04aad4ba-8cf6-4dd5-8d65-9dead4dab5ee` | 8 | 2 | 2 | 2 |
| Chess | `5ceeb4a4-da2f-4218-884e-d485968d9c78` | 11 | 2 | 2 | 2 |
| Chess960 | `d79ef4ac-ee55-4e88-98fe-bcfb4a59efae` | 5 | 2 | 2 | 2 |
| Chicago | `646b085d-c0ff-40e8-bd5e-5f07391c5b81` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Chicken Cha Cha Cha | `ffb18e5f-01ee-44f4-9390-fa586ebebfb3` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Chickenfoot | `bd04e481-919c-4a25-8f17-81921e5d5fbf` | 14 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 |
| Chinchón | `37e94b59-e53e-43dd-9aa5-1b85a7d88fee` | 3 | 2 | 2 | 2 |
| Chinese Dominoes: Tien Gow | `4aa8b9c1-c484-49c2-b3c8-10daf806e7b7` | 4 | 4 | 4 | 4 |
| Choboichi | `e1cdf77b-5d3d-41f7-8698-a5d033da6914` | 4 | 2 | 2 | 2 |
| Chomp | `31bf3f76-59dc-46af-a3ce-d18a2530968f` | 3 | 2 | 2 | 2 |
| Chopsticks | `63c89732-624a-40e8-a716-de4e091c21cf` | 3 | 2 | 2 | 2 |
| Chopsticks (Declarative) | `a16312bd-fc5f-4c76-b8cb-c59fd7744d98` | 4 | 2 | 2 | 2 |
| Chowka Bhara | `0cb6f4aa-a23a-40d8-9953-1b86451380de` | 3 | 2 | 2 | 2 |
| Chu Shogi | `90645e1d-9893-4502-a489-f3a448e22eaf` | 11 | 2 | 2 | 2 |
| Chuck-a-Luck | `969c31ed-75e0-46ac-a5e9-f69897ebf854` | 3 | 2 | 2 | 2 |
| Chutes &amp; Ladders | `88301920-51b3-4588-aa64-f8f6e3150a59` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Chutes &amp; Ladders (Declarative) | `d7f565a1-9193-4619-9733-7bedaa64406e` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Chō-han | `2cce523e-0588-456d-9b4d-004cc92d2eb6` | 3 | 2 | 2 | 2 |
| Cinch | `55fed9ee-54dc-4572-b87d-9fc388a6dcbb` | 2 | 4 | 4 | 4 |
| Circe chess | `4335291b-65c9-4624-a0e0-8e2fe4b5f87f` | 3 | 2 | 2 | 2 |
| Circular Chess | `6db36315-8263-4e9c-85f2-410da698bb59` | 6 | 2 | 2 | 2 |
| Clabber | `dc0ab525-18c5-4ee9-b538-bda87414fc74` | 4 | 4 | 4 | 4 |
| Clue Jr. | `9e450462-0dff-4a1e-b8e2-287957c79fed` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Clue Master Detective | `440d928a-1ea4-4725-b791-3a3fb2f8c0b2` | 8 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Cluedo | `6621df9a-21f8-4861-975d-d28d88cdf1a4` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Codenames | `43c459a8-10f6-42ff-a147-32a16eb1d916` | 10 | 4, 6, 8 | 4, 6, 8 | 4, 6, 8 |
| Codenames (Four Players) | `9ee0ae38-cd34-408c-973a-7981867edefb` | 2 | 4 | 4 | 4 |
| Coinche | `131bf90e-3707-408c-8a01-bbbba28a4701` | 2 | 4 | 4 | 4 |
| Col | `fbfd1e1f-5f6a-493c-86e8-0c6606602a79` | 3 | 2 | 2 | 2 |
| Coloretto | `d8f4cdc3-d640-4c7d-bb81-8526d65b3a5b` | 4 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| Comet | `d3aa4c07-970c-436f-9b46-f388ec3444c7` | 2 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Commands &amp; Colors: Ancients | `484e286d-a6d9-4e1e-8fa4-c178559feb8c` | 2 | 2 | 2 | 2 |
| Conflict of Heroes | `da40fe81-42a6-4347-8a7e-e75026cbffc3` | 4 | 2 | 2 | 2 |
| Congkak | `8a4c712c-7dee-4967-b23e-23257cbafd5d` | 12 | 2 | 2 | 2 |
| Connect Four | `cc6d6f03-6648-4f23-afdd-175c4a0812ca` | 4 | 2 | 2 | 2 |
| Connect Four | `e299b14e-480d-44f3-8132-74282a46cebc` | 12 | 2 | 2 | 2 |
| Connect6 | `ab31bf7f-484a-43bc-826d-386b496e921f` | 9 | 2 | 2 | 2 |
| Conquian | `830f4b4e-7a8e-4600-ad9e-06866c125f9b` | 8 | 2 | 2 | 2 |
| Continental Rummy | `afe65585-b7ec-4943-bce8-607fe6505a4a` | 4 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| Cookie Fu | `075567c0-7fa4-4e6d-930a-587c81cb53e2` | 3 | 2, 3 | 2, 3 | 2, 3 |
| Cootie | `78548b70-be4b-4362-9e9d-4236494b9682` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Cosmic Wimpout | `b66852b8-b7f5-4277-a82b-f2c9bc10d86e` | 3 | 2 | 2 | 2 |
| Cosmic Wimpout (Cube Table) | `c0eddb8c-2918-4d0b-84fb-d1dbb1b72dd9` | 3 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Couch of Power | `af159f4e-a6a7-4835-9fe0-f84f5bb62b4e` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Courier Chess | `06213cd5-06bd-4603-b407-fc22ec78e2c5` | 4 | 2 | 2 | 2 |
| Court Piece | `2fe3cc92-540f-4096-92c4-ced7877f4d35` | 7 | 4 | 4 | 4 |
| Cram | `7a8ebfd1-f278-491b-bd24-03349614f459` | 3 | 2 | 2 | 2 |
| Craps | `cb76dfc6-a1a9-4a2a-9d0c-b978d9bad2d8` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Crazy Eights | `af765df8-d2c2-4074-959d-dbd1a6f0c621` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Crazy Eights (Two Players) | `7fbf24a0-28c2-4d89-bd69-97559ef51088` | 2 | 2 | 2 | 2 |
| Crossroads Journal | `0bdcd009-1a3f-4c3d-a962-eb1e57b5f8e3` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Crosswind Cove | `a5de3b29-f0e8-49cc-adcb-000b02097a79` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Crown and Anchor | `0c6a571b-3060-4779-9844-4681e54323fc` | 3 | 2 | 2 | 2 |
| Crownfields | `3aa17272-bb44-48a2-8396-f59b3fe66304` | 7 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Cuarenta | `4e4ac052-9de3-49ac-b43f-9c67b249d720` | 3 | 2 | 2 | 2 |
| Cucumber | `80e7c0db-e015-4ad4-9bf3-de5c1aacc1fb` | 2 | 2 | 2 | 2 |
| Cucù | `637d9845-bc7f-4180-beda-507ec3a68bff` | 3 | 3 | 3 | 3 |
| Cylinder Chess | `2d403ffb-877c-427b-bb99-8a4b6fdc7221` | 3 | 2 | 2 | 2 |
| Czech Draughts | `99656b6e-f623-4da9-88e6-26f2b3d1bf9f` | 4 | 2 | 2 | 2 |
| Dai Shogi | `feb7e6e8-6c87-4a3e-9494-38f4b1065f73` | 3 | 2 | 2 | 2 |
| Daifugo | `dbd12ef7-d087-46e8-948a-c3ca657cb0de` | 2 | 3 | 3 | 3 |
| Dala | `2491d284-e36f-4617-9d03-7a7a21b67f93` | 4 | 2 | 2 | 2 |
| Dameo | `6f0f1855-d32b-4fc1-b232-5453ba081a3c` | 5 | 2 | 2 | 2 |
| Dara | `a3d6d097-216d-4c8e-aa8c-16cc3d8c2d10` | 11 | 2 | 2 | 2 |
| Dark Souls: The Board Game | `19b40101-6402-4513-b65f-3679ba652f07` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Dawson's Chess | `0fd38a18-64d0-4c90-8ab7-9d46c709332f` | 5 | 2 | 2 | 2 |
| Dayakattai | `5fdd8c19-41f1-4d44-82e6-7a4e813faf4e` | 4 | 2 | 2 | 2 |
| Dead Man's Dice | `3670eda6-7157-4ec1-bd37-d3eb6df9d660` | 6 | 2 | 2 | 2 |
| Dead Man's Draw | `62779de1-98dc-4497-95dd-ffa0cbbe1364` | 2 | 2 | 2 | 2 |
| Demon Dice | `86c66702-27eb-4780-b05a-01cec67250b3` | 6 | 2, 3 | 2, 3 | 2, 3 |
| Diamant | `5936b701-67b3-4b5a-be1a-a7fa4e44592e` | 2 | 3, 4, 5, 6, 7, 8 | 3, 4, 5, 6, 7, 8 | 3, 4, 5, 6, 7, 8 |
| Dice Throne | `ae0341d0-c1c5-4c2f-a6f4-a14f7fde0297` | 6 | 2 | 2 | 2 |
| Diceland | `97341e65-a9d6-4f8d-b891-b7b2589e2400` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Dinosaur Island | `242b1d71-6a0f-4a76-842f-8a559b5283fd` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dobble | `671462d7-06f3-4793-9cd0-0d41d00a24d8` | 7 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dobutsu Shogi | `2c52e88d-f9e7-4210-bb35-233c9d08ef64` | 9 | 2 | 2 | 2 |
| Domaine | `668f5666-1edb-4796-a6f2-981ae43001dd` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Domineering | `a5275b2a-5fab-4d10-ad98-722537e06f94` | 8 | 2 | 2 | 2 |
| Dominion: Adventures | `ccc9d64a-91f6-4f35-ad19-c3f1a7f120d4` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Alchemy | `58af0def-640f-45b4-ba1f-a80a8c99d597` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Allies | `0dbf4ad7-c153-4349-b9e4-acb8aa458c30` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Cornucopia | `65925258-7f49-404b-96ec-e6a4c94dbd1d` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Dark Ages | `2dbee60c-cf14-4d97-a5d7-b475455ee65f` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Empires | `e5d8bc77-5f24-4802-acb7-fd7473060b5b` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Guilds | `76653407-718d-4303-995f-0ab8ef16a67b` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Hinterlands | `173e5e9b-081e-446d-87c3-e1d506c1475c` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Intrigue | `da81c5be-d96a-45f4-9d0c-565ea248db9b` | 6 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Menagerie | `4c94c0b7-c7ec-4ffa-8327-bc76be04dd14` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Nocturne | `8320da1f-b123-48bb-adf7-4ce34b3ba720` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Plunder | `4f166cfc-c08a-419d-9edb-270cbdda61ae` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Prosperity | `66859bb0-89fa-408f-aed3-3aab01eacb6a` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Renaissance | `15caad5c-330c-400e-aed0-0091b887f74f` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dominion: Seaside | `e9748f6a-df2a-4ba8-9694-d2ac733bf333` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Don't Break the Ice | `e2ccf176-c966-4d58-8aa4-fc84fec3ed46` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Doom: The Board Game | `c5916642-edaa-4cbd-8c5d-bb6282dc6803` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Doppelkopf | `a3628672-4987-4257-af67-d3d238ab3e65` | 3 | 4 | 4 | 4 |
| Dordle | `8a4d1761-2f39-43d9-ae9d-43ef77c0d73a` | 4 | 1, 2, 3, 4 | 1, 2, 3, 4 | 1, 2, 3, 4 |
| Dos | `1273748c-c263-4080-bd5b-8a26c5390494` | 11 | 2 | 2 | 2 |
| Dots | `9dc613de-a407-4699-9500-6bc1c1c88554` | 11 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dots and Boxes | `ee37f000-e93c-4454-ae5b-32bc0d215ab0` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dots and Boxes (3×3) | `fe1b356a-fc75-4064-b29d-0c9f5519f07e` | 4 | 2 | 2 | 2 |
| Dragon Castle | `ce19c3f8-dcc2-492a-9bb8-931560765995` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dragon Dice | `170b7b49-67c7-45a9-9eef-7a1710715a36` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Dragonimo | `82364db2-5c74-4fb3-8297-a454fce1d74f` | 3 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Dream Home | `07b65490-a236-4dd0-9d5b-4b4cf9e29ef6` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Dreidel | `b3fa5b4a-967d-40d7-8d3b-5154016f07d1` | 3 | 2 | 2 | 2 |
| Dreierles | `0f0b6cd5-d0f8-4e9a-a768-3ee097a6ba44` | 2 | 3 | 3 | 3 |
| Dreiertarock | `e3ef73dd-34e5-4b7f-9260-7150554be03d` | 3 | 3 | 3 | 3 |
| Drop Dead | `e637920c-25cf-496a-8385-ea5412d937bd` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Duell | `fcc286f2-55a0-411f-86bc-91f4363673a3` | 4 | 2 | 2 | 2 |
| Dunsany's chess | `fa71a87f-73ce-48c8-8edf-497346f8f229` | 4 | 2 | 2 | 2 |
| Duodecim Scripta | `702c90e4-4f73-4537-9e5b-7177c1b2a6fc` | 3 | 2 | 2 | 2 |
| DVONN | `7b0eae77-7151-4913-a264-afe8c087fde5` | 3 | 2 | 2 | 2 |
| Elder Sign | `b3d83492-de21-4487-8ce3-27e8d5bd66a2` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Eleven Men's Morris | `7d0592f2-7707-4911-9241-1dc7d895902c` | 4 | 2 | 2 | 2 |
| Elfer Raus | `5f5c054b-3c99-44f9-849a-1846cb302717` | 2 | 2 | 2 | 2 |
| Embassy chess | `d3dc9e42-9d48-4142-89ea-3ea2b54ea6c2` | 4 | 2 | 2 | 2 |
| Enchanted Forest | `8f88d427-679c-4b31-8f6c-507a9064b644` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Endodoi | `0f472d80-074d-4abe-93bd-ab934607e0e5` | 3 | 2 | 2 | 2 |
| Epaminondas | `d63b512a-e81f-4f6d-b6ec-3bbbab2ace18` | 4 | 2 | 2 | 2 |
| Era Weavers | `6cc7f076-1e28-4362-9a78-dc321ba2d359` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| ERS (Declarative) | `64f3d00a-6917-4da6-8bc9-4d711bd048d6` | 4 | 2, 3, 4, 5, 6, 7 | 2, 3, 4, 5, 6, 7 | 2, 3, 4, 5, 6, 7 |
| Escape Circuit | `07d31102-4474-4ddd-88a7-fe787e7db4b3` | 3 | 2 | 2 | 2 |
| Escoba | `c9ba57fe-37cb-40a1-b2a4-075e76b452c4` | 2 | 2 | 2 | 2 |
| Extinction Chess | `cb4972f9-4b54-4ac6-8cc7-9ceacb59bd73` | 3 | 2 | 2 | 2 |
| Falling Sky | `33a6e4ee-1981-41e1-82b2-067f3b3184d2` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Fallout: The Board Game | `e42f17cd-38c6-4322-bcf3-b6eccefa8c5b` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Farkle | `7ef98cb4-dc49-462e-8141-42d725910de4` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Faro | `000b2730-cd05-44c0-932a-8be6ce28b907` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Felli | `e3847aad-05a4-491a-8153-3798ded7b276` | 3 | 2 | 2 | 2 |
| Fidchell | `a5e2c628-5ab1-4847-ad62-d421b29b8e31` | 3 | 2 | 2 | 2 |
| Fire in the Lake | `e65cae98-a274-4523-95d2-137c99854ece` | 5 | 2, 3 | 2, 3 | 2, 3 |
| Firefly: The Game | `0ac0619c-f0b6-40b9-aacb-a961d5291467` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Five Hundred | `d6ed7753-a0a0-4e7e-8953-5bf26c556096` | 2 | 4 | 4 | 4 |
| Five-Card Draw | `d4d5ed77-c032-4a74-905c-ed26c9becbd2` | 2 | 2 | 2 | 2 |
| Fives and Threes | `7f433ce2-5af1-4d8a-b7b1-f447b3e8a872` | 11 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Flinch | `8686f021-da72-4be7-b177-5fa5cd9b84c5` | 3 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Flipside Lords | `cf005d08-46d0-4cca-86c1-99f3e529d8d2` | 5 | 2 | 2 | 2 |
| Focus | `8607e012-c12b-4f34-9cb7-ba0178883429` | 3 | 2 | 2 | 2 |
| For Sale | `ce8cf242-f89f-43dc-89e6-b8de8add3861` | 2 | 3, 4, 5, 6 | 3, 4, 5, 6 | 3, 4, 5, 6 |
| For the Queen | `3d04f4dc-2c38-4463-b872-6cb42e982832` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Forty-Five | `c0c69a0e-aaec-444a-ab24-39cd675f5662` | 2 | 4 | 4 | 4 |
| Four Card Poker | `b0dd0074-39e4-43d5-8a01-43ff4e4ab469` | 3 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Four Seasons Commons | `c854ea2d-1a36-4eac-8a90-42ed3ea17711` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Fox and Geese (Center Diagonals) | `06736506-1278-4f3f-9d40-b87473b726f9` | 3 | 2 | 2 | 2 |
| Fox and Geese (Declarative) | `cd3db89f-1623-4669-bf1f-5d19244481f1` | 4 | 2 | 2 | 2 |
| Fox and Geese (Orthogonal) | `02a9476e-0cbd-4f87-a70b-4e37399c7dd9` | 3 | 2 | 2 | 2 |
| Fresco | `43ea2734-dec0-4999-816c-27166948f01c` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Friedrich | `67b62bd0-ef22-48cb-9a08-42915830f5d0` | 4 | 2 | 2 | 2 |
| Frisian Draughts | `3a4ef145-ec27-47b5-bd60-209cd7b1b6dc` | 4 | 2 | 2 | 2 |
| Frontier Rails | `83d08532-86cb-4010-ba7b-17e2173ced2d` | 2 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Funemployed | `021eb545-0ebb-4067-9545-2fc7b4b66e78` | 8 | 3, 4 | 3, 4 | 3, 4 |
| Fury of Dracula | `c10ee62f-095a-479b-896b-9e6cd3e1b333` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Fünfzehnern | `2a3a12a0-d0ec-42a3-90c8-3cec09464cdd` | 2 | 4 | 4 | 4 |
| Gaigel | `f088bc97-b9a8-416e-a910-7054034de154` | 2 | 2 | 2 | 2 |
| Game of the Amazons | `5251f8a9-0461-40aa-b263-f389cbd9af63` | 5 | 2 | 2 | 2 |
| Game of the Generals | `df189f8a-83ae-4e8a-9f2a-e1a396da504d` | 4 | 2 | 2 | 2 |
| Ganjifa | `790952dc-98f6-4a64-9187-5aab21c0c337` | 2 | 3 | 3 | 3 |
| General Knowledge Trivia | `4e834f75-b1ec-4838-b1c8-95617489d246` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Generala | `00d3e5dd-95b6-4972-abf3-f9da0f7d6982` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Geography | `33377d4e-683c-46cc-b824-413fd27d3f65` | 4 | 2, 3, 4, 5, 6, 7, 8, 9, 10 | 2, 3, 4, 5, 6, 7, 8, 9, 10 | 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| Geography Trivia | `46839398-11eb-4117-a20e-5e5e47913945` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| German Whist | `0a2bb36a-2929-406c-abd2-fbd5cde744d2` | 3 | 2 | 2 | 2 |
| Gess | `49220182-a101-4fc5-85bb-fa87d284c65c` | 3 | 2 | 2 | 2 |
| Gettysburg | `eafd0454-21a9-4854-b7bc-e09217713e23` | 3 | 2 | 2 | 2 |
| Ghost | `1327b91b-4d8d-4b16-9648-4b399fb60da8` | 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Gift Trap | `b949a0af-bdc3-4f6c-91de-e4383a9abc80` | 2 | 3, 4 | 3, 4 | 3, 4 |
| Gin Rummy | `76a773b9-b39c-4bfc-b9f5-63bdfe49465a` | 10 | 2 | 2 | 2 |
| GIPF | `6a386272-b7df-4dfe-b28a-12952b3a08e5` | 3 | 2 | 2 | 2 |
| Glen More | `c035f00d-1dda-43aa-8991-2946a936ab2e` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Gloomhaven: Forgotten Circles | `6e83f370-a4c8-4eef-8f72-8b5d9c750f31` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Go 13×13 | `ffa5bba8-5996-48ca-87af-27d26919ef04` | 6 | 2 | 2 | 2 |
| Go 19×19 | `6b62ede2-20dd-4ffc-a44f-da9dd2fbfa4c` | 5 | 2 | 2 | 2 |
| Go 9×9 | `2eae798e-0107-4bfb-b215-5e4568dd1162` | 5 | 2 | 2 | 2 |
| Go Fish | `9449f538-4042-4a0a-a961-c1acb29f4ab5` | 10 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Go Fish (Alternate Edition) | `6d9d0269-1e83-4d38-9529-6735e6eb1919` | 7 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Go Fish (Rank Duel) | `c6611d6c-f853-4f61-a521-28f3a0838948` | 2 | 2 | 2 | 2 |
| Go-Stop | `f7f283e4-c640-4ad5-8f6e-fd12a26b5eee` | 2 | 2 | 2 | 2 |
| Gobblet | `6d9124c9-dd2e-40a0-be98-2e6b9dccdae5` | 10 | 2 | 2 | 2 |
| Goita | `b0d6e69b-00c5-4df6-ab87-9c83d241d87d` | 3 | 4 | 4 | 4 |
| Golf (Face-Up Columns) | `f8f35127-856a-4351-a28a-f42d543b0c3c` | 2 | 2 | 2 | 2 |
| Gomoku | `da303ede-4a34-4176-a2a6-6bd4ba444a96` | 10 | 2 | 2 | 2 |
| Gomoku (15×15) | `b3646c65-3485-40e3-bd4d-925f6ed9b56a` | 3 | 2 | 2 | 2 |
| Gong Zhu | `847c6738-cc21-4459-8adc-67297ff8cc4f` | 4 | 4 | 4 | 4 |
| Gonnect | `42977447-e304-458d-9570-f9d898f99d21` | 4 | 2 | 2 | 2 |
| Gonu | `e07646f3-b0d1-4ccf-a620-09230e065b58` | 3 | 2 | 2 | 2 |
| Gothic chess | `e83fa756-4183-493e-996b-bac0b5302fe2` | 4 | 2 | 2 | 2 |
| Grand Bulls and Cows | `e15a319f-8765-4ba1-a02f-432697c1380a` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Grand Chess | `a1b96f5f-96ee-43da-8d3b-256d9aa02bfa` | 3 | 2 | 2 | 2 |
| Grande Acedrex | `42ac312b-4777-4a33-84b3-9b34179ce735` | 4 | 2 | 2 | 2 |
| Greed | `666416d0-a5e9-4eea-8bd7-7ed3fe0a58ed` | 6 | 2 | 2 | 2 |
| Grid Chess | `0e248039-4399-491f-b7c4-450082724950` | 4 | 2 | 2 | 2 |
| Guandan | `50ebb440-5eda-4cd8-85f2-c171e28f8e88` | 11 | 4 | 4 | 4 |
| Guess Who | `3edeeff4-d411-4ed6-b6f3-4f38ae235492` | 14 | 2 | 2 | 2 |
| Gul Bara | `94efc481-08f8-4e35-82f8-b6a499849c04` | 5 | 2 | 2 | 2 |
| Guts | `4cef2a08-10b2-49d2-aa05-9805382e5aa9` | 3 | 3, 4, 5, 6 | 3, 4, 5, 6 | 3, 4, 5, 6 |
| Gwyddbwyll | `572d75d8-769a-4f97-8d95-2bb2b6796af0` | 4 | 2 | 2 | 2 |
| Hackenbush | `dfe9ea4a-c283-43b8-8ae7-22dbcd74d091` | 7 | 2 | 2 | 2 |
| Hackenbush (Green) | `feefeb75-ed42-4c50-a253-57875a54d5b2` | 3 | 2 | 2 | 2 |
| Halma | `460ecb02-4f82-4cbb-832f-ff6b294ea729` | 4 | 2 | 2 | 2 |
| Hanafuda | `ae165fd8-1691-4ce0-8ab7-2003de64d833` | 9 | 2 | 2 | 2 |
| Hanamikoji | `e7d619e6-42fa-4822-b237-fb379a74301e` | 4 | 1, 2 | 1, 2 | 1, 2 |
| Hanamikoji (Duel) | `a79e990f-68a5-4074-a310-acf449b43418` | 2 | 2 | 2 | 2 |
| Hangman | `bc6adadc-c9c6-4dda-a22a-233aa0528f56` | 5 | 2 | 2 | 2 |
| Happy Families | `1b4a85f5-442d-47fa-ae78-454dc8e1a07d` | 2 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| Hare and Hounds | `9880c088-3031-4a20-b1e2-edb1772f7ff6` | 3 | 2 | 2 | 2 |
| Hasami Shogi | `943fbf1f-38cd-4f3d-8a1a-97554bedd1bb` | 3 | 2 | 2 | 2 |
| Havannah (Ring, Bridge &amp; Fork) | `9cc48e41-3746-4bc8-bc24-bcda21886b05` | 3 | 2 | 2 | 2 |
| Hazard | `48ab0f18-765a-46df-8741-8fc991a7ec81` | 3 | 2 | 2 | 2 |
| Hearts | `c5ef8730-9876-4874-8a4d-0cf4065d5a9c` | 10 | 4 | 4 | 4 |
| Heian shogi | `1fc83356-d005-4199-a90c-f57b8a6d6a90` | 5 | 2 | 2 | 2 |
| Here Comes an Old Soldier from Botany Bay | `52ac432d-0aaa-46e1-8bf5-0bab93a6f845` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Here I Stand | `81785c0f-4870-4d30-b900-ab6101009b5d` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Hero Realms | `77966bda-b2cc-443c-acf7-1e2c22a33f88` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| HeroQuest | `5fc48568-385a-4987-a39d-0ee1a707f647` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Heroscape | `6e9dceb3-a2d2-4774-a482-a79d5916255b` | 4 | 2 | 2 | 2 |
| Hex | `23d06957-0e6e-4845-a187-64209e17e6e6` | 7 | 2 | 2 | 2 |
| Hexagonal Chess | `e53bb1ba-df74-4508-b9fe-70a052443afc` | 5 | 2 | 2 | 2 |
| Hexapawn | `5acc0ca6-95d1-4be2-b353-74a5fe4c0e2c` | 3 | 2 | 2 | 2 |
| Hey, That's My Fish! | `38dc3235-b7f8-4434-827d-0ea92042a601` | 3 | 2 | 2 | 2 |
| Hi Ho! Cherry-O | `d5597f8b-93a5-4a07-b805-369fb4779184` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| High Society | `dc9bf377-acd6-4328-9c99-45b43452fb97` | 3 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| History Trivia | `141261c6-4821-451a-93f3-6b1b8177587f` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Hive | `cfe8dfd4-bf49-4317-9a91-9b95d0435d6b` | 5 | 1, 2 | 1, 2 | 1, 2 |
| Hong Kong Mahjong | `db333716-cdc9-442f-aa4d-6e2f3899ffbd` | 16 | 4 | 4 | 4 |
| Horde Chess | `7c3c7b54-6461-4e85-a625-6928b5aedbc3` | 3 | 2 | 2 | 2 |
| Hungarian Tarokk | `47dd71a8-15be-4640-af59-adbf27621214` | 3 | 4 | 4 | 4 |
| Hunt the Thimble | `a8bafa72-ef23-4630-b773-1db6a5d8ff07` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| I Packed My Bag | `5044178a-7501-4cc6-bdfc-21d2848dc9bb` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Igisoro | `2454219c-fdd3-40e0-8c8a-efc2f5386e56` | 3 | 2 | 2 | 2 |
| Imhotep | `fb4cef89-6e99-4217-ab01-75e4c04eebbc` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Imperial | `52736e1a-aa45-4f46-8851-72e04e48cac9` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Impossible Postcards | `b5cdf95b-8195-4c77-be51-a18dc11b229e` | 3 | 3, 4 | 3, 4 | 3, 4 |
| Incan Gold | `5177643d-116d-44a2-bca7-bf8cdf88d994` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Indian Rummy | `ddf7a396-433e-4fec-92c0-e09e19b017e2` | 2 | 2 | 2 | 2 |
| Ingenious | `fd0d9e26-e912-4777-a13d-d03a30f7ab24` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Italian Draughts | `e6f41d60-2813-44d4-aa7b-3d8526b5a1cb` | 4 | 2 | 2 | 2 |
| Jaipur | `71a55e91-f9cf-48bd-a53a-ba6a64d6c759` | 5 | 1, 2 | 1, 2 | 1, 2 |
| Janggi | `544109aa-ca2e-4ee3-b057-8d6165708992` | 13 | 2 | 2 | 2 |
| Jass | `5dcd0df8-3003-43d0-9e55-1ff09a27ea2f` | 2 | 4 | 4 | 4 |
| Jeson Mor | `5842a776-5df9-491d-b263-0d7db10c67b9` | 3 | 2 | 2 | 2 |
| Join Five | `4b3bb73e-89f6-4a2a-a7a5-bc468903e859` | 3 | 2 | 2 | 2 |
| Joking Hazard | `6c3f56da-2fb8-4f5c-925b-8f71131d5454` | 8 | 3, 4 | 3, 4 | 3, 4 |
| Jotto | `47dbdbfc-184c-4510-bc75-a16538343524` | 3 | 2 | 2 | 2 |
| Judkins shogi | `7b88a8af-a4a7-4fe4-9a81-5bbd5fa91cef` | 3 | 2 | 2 | 2 |
| Julepe | `aca8e496-7df6-4503-b4a4-f7d66894d325` | 2 | 3 | 3 | 3 |
| Junction Words | `5fb5db54-129f-4020-963c-4340e5138a7e` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Jungle | `b2fd2252-182a-4946-b61f-e687acb2b825` | 14 | 2 | 2 | 2 |
| Junqi | `f39c5a1c-99cd-4e45-abf0-2c396dd18972` | 9 | 2 | 2 | 2 |
| Kamisado | `e0cf0888-8936-47fb-b8cd-36c4682ad60b` | 3 | 2 | 2 | 2 |
| Karnöffel | `195f759c-1dae-4a31-99ca-6474d1a25269` | 2 | 4 | 4 | 4 |
| Karuba | `6c7f8716-06ca-42d2-9691-061e81fa14bd` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Katro | `aa219e54-8108-40df-ad57-e3a99d337ec4` | 4 | 2 | 2 | 2 |
| Kayles | `a51d0d5d-d5c9-4f26-8401-a4699dd9b7ca` | 7 | 2 | 2 | 2 |
| Kayles (13 pins) | `612303be-4a72-4359-bce0-cab5f649f5e2` | 3 | 2 | 2 | 2 |
| Keltis | `13d92634-a43b-4cc6-ac31-a3518bb2da05` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Keno | `d2854dd3-8d08-4c1d-99d6-99f4b2567ac1` | 3 | 2 | 2 | 2 |
| Kharbaga | `5b3924e8-8681-4ee1-9415-7510922416ea` | 3 | 2 | 2 | 2 |
| Khet | `47cc7da1-583f-439f-acb6-38d78e0bb070` | 3 | 2 | 2 | 2 |
| Kille — Värmland Five-Card Game | `bb3bc4fd-494a-475a-b766-97cb1af475af` | 2 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Kim's Game | `97392eea-d35d-4d42-ad65-6d4ecd995b3d` | 4 | 2, 3, 4, 5, 6, 7, 8, 9, 10 | 2, 3, 4, 5, 6, 7, 8, 9, 10 | 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| King | `0c3d86cf-230b-49fc-990e-682faf68448c` | 3 | 4 | 4 | 4 |
| King of New York | `62abade0-90f9-4e59-9673-9c3db6f60a3f` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| King of the Hill | `449079b8-48c7-4e1a-b843-d94427561957` | 4 | 2 | 2 | 2 |
| Kingdomino | `41e87142-1640-4de7-9bc2-2b8ca33d038c` | 3 | 1, 2, 3, 4 | 1, 2, 3, 4 | 1, 2, 3, 4 |
| Kings in the Corner | `dc5b8251-0b49-466f-b503-babaea9cfa78` | 5 | 2 | 2 | 2 |
| Kingsburg | `6f816cdf-28fb-4731-ad46-3cb3619d6076` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Kismet | `75023fd2-244e-4386-bab7-ed69a743e660` | 13 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Kisolo | `d6d9c54e-1953-411c-a05b-e06f00716e19` | 10 | 2 | 2 | 2 |
| Kitsune Bakuchi | `3e23d402-86bb-4c16-a5c1-0186cc262f0c` | 3 | 2 | 2 | 2 |
| Klaberjass | `bd5d1da1-8d83-40e2-8815-4ae9f7b8d7d9` | 2 | 2 | 2 | 2 |
| Knockout Whist | `9e81a303-6f37-4c7b-baea-81824de8f2f7` | 3 | 2 | 2 | 2 |
| Knüffeln | `d6e02ab5-84c4-48e7-a5ea-ade8014b3b16` | 3 | 4 | 4 | 4 |
| Koi-Koi | `b9753c8d-8d9c-46c4-bd77-c13f460969a5` | 2 | 2 | 2 | 2 |
| Konane | `0c1abcbd-4c84-4925-a796-322ef22ea593` | 11 | 2 | 2 | 2 |
| Kriegspiel | `ed77f01c-c3c1-4c59-806f-0e7e2171cb37` | 2 | 2 | 2 | 2 |
| Königrufen | `fb8da1b3-ef0e-47ab-8683-9816144b3a86` | 3 | 4 | 4 | 4 |
| Labyrinth | `dc2e55be-db64-437f-aadc-b1a16e3efe4d` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Lamlameta | `1aae4e31-7962-4211-ab02-082390a310b4` | 3 | 2 | 2 | 2 |
| Lantern Labyrinth | `8c85ffa4-d4ea-4370-a2ea-163ee42dcd1e` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Lantern Quay | `5ee31421-4059-4a2c-83f8-54deeb5cd5cb` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Lantern Trails | `eb74d08e-b6a0-4986-8301-5dbad509378d` | 4 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 |
| Las Vegas | `3755c93c-2997-4157-a662-936bdde2b517` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Laser Reflection | `98088c5e-94f1-4509-b591-e49ab5811b2b` | 3 | 2 | 2 | 2 |
| Lasker Morris | `cd6c5be7-2959-4c2c-a0f4-c4bf0bc06931` | 4 | 2 | 2 | 2 |
| Last Card | `4d37e30c-ca2d-428a-99b7-54dafac49cb2` | 2 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Last Floe | `c9e1c2ad-5329-4460-b570-b8e9bd49ab37` | 5 | 4 | 4 | 4 |
| Latrunculi | `68c8aa40-15e0-4e16-9d28-f8a77a2856ad` | 3 | 2 | 2 | 2 |
| Laurel Chariots | `25c93f3a-a172-4738-b10f-a0a3bd778c29` | 2 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Lewis &amp; Clark | `c52bfcb9-7586-420f-b45e-bef766e1357e` | 2 | 2 | 2 | 2 |
| Libertalia | `db0db947-6947-4e8c-a6bb-3f9060ec469a` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Lines of Action | `740ddeda-e7b1-4303-807b-154d6a4fd682` | 3 | 2 | 2 | 2 |
| Lingo | `2b153861-650a-4c26-af5c-36d5efcfe27d` | 5 | 2, 4 | 2, 4 | 2, 4 |
| Loaded Questions | `be7c7f75-f18e-420a-9c5e-303b1f8b7247` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Lords of Waterdeep: Scoundrels of Skullport | `fd489e37-b789-4b14-8ad7-7e45a743f2ba` | 4 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Los Alamos Chess | `2419ae10-9734-413a-b974-3da2f66acb2f` | 3 | 2 | 2 | 2 |
| Losing Chess | `ecfa722e-02ad-4990-b7d3-56ddb8fe0fe2` | 3 | 2 | 2 | 2 |
| Lost Cities | `b45ff4c0-de2e-46d4-ac7a-53ae45e35de7` | 2 | 2 | 2 | 2 |
| Lost Cities (Single Round) | `ffd96f36-90fb-4ef4-87db-1d8f75e6a409` | 2 | 2 | 2 | 2 |
| Love Letter | `ba21b9ca-1a64-4805-978c-4c39aa9467a5` | 7 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Ludo | `d6a745c7-bec1-4d0a-9ad5-901896d5ff91` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Ludus Latrunculorum | `e823fd3f-35e9-42f4-b758-4c6c88db4ecd` | 14 | 2 | 2 | 2 |
| Lórum | `daf4d499-226a-4411-aedb-3ff4da67f41e` | 3 | 4 | 4 | 4 |
| Macao | `fc63596e-9368-4c79-93d8-238cac709805` | 4 | 2 | 2 | 2 |
| Macau | `37cd9e7e-6b01-4d03-986c-5aa7844095f3` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Machi Koro | `6c4e11ef-4ada-4fd4-b611-41b4441b6242` | 13 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Madiao | `507f5351-6a96-4420-b426-e0209d66202e` | 3 | 4 | 4 | 4 |
| Madrasi chess | `a5ac3d31-4b27-4108-8b9f-ec30eda2056e` | 3 | 2 | 2 | 2 |
| Mafia | `d17d70f4-afa1-413e-aeef-6c79b02da294` | 2 | 4 | 4 | 4 |
| Maharajah and the Sepoys | `46b4c2a9-da65-4f03-8aff-6e73bc395a9b` | 4 | 2 | 2 | 2 |
| Makao | `d3b3a141-8e5d-4078-995a-71e90670c283` | 2 | 2 | 2 | 2 |
| Makruk | `06970fa5-bfbe-47d8-8adb-0735ea322f64` | 13 | 2 | 2 | 2 |
| Malaysian Checkers | `b195903b-4c87-4498-ad8a-f7556565ae26` | 3 | 2 | 2 | 2 |
| Mall Madness | `ce513239-33eb-4e95-a164-2d12e622e4be` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Mancala (Kalah) | `96189029-0cf8-401e-8320-50e08458cfe9` | 11 | 2 | 2 | 2 |
| Mangala | `e7cb30e7-649f-4ea8-be24-5e45e1d71ecd` | 12 | 2 | 2 | 2 |
| Manhattan | `0e02654c-d0ab-4900-b9a6-bfd939f14557` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Mariage | `eee27630-a296-42a5-9a75-6b82ce46d697` | 2 | 2 | 2 | 2 |
| Marseillais Chess | `857ae766-2e09-4ba5-86b9-2960adc43940` | 4 | 2 | 2 | 2 |
| Mastermind | `71f8e799-e946-4c85-9c0f-ab113778da95` | 7 | 2 | 2 | 2 |
| Mastermind (Shared Code) | `4641508d-a213-4f2f-9fe6-4232147d1273` | 4 | 1, 2, 3, 4 | 1, 2, 3, 4 | 1, 2, 3, 4 |
| Mastermind Duel | `7e8a3ad8-ed95-40ca-987f-e14d21bc720b` | 2 | 2 | 2 | 2 |
| Masterpiece | `ec7697e2-ef0d-4c51-b41f-fa942e2b7f89` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Matador | `d80987cb-cda0-4861-97ee-e294dded92c1` | 9 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Mau-Mau | `ed3e6317-cb5a-420d-9294-e47426ab0975` | 8 | 2 | 2 | 2 |
| Medici | `4fb6e732-66c8-48ee-aa4e-e067380f6507` | 4 | 3, 4, 5, 6 | 3, 4, 5, 6 | 3, 4, 5, 6 |
| Medina | `bbad2d78-c567-4b0a-9b35-41d481619d07` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Mehen | `da9757af-4ab4-4e8e-88ae-eb06f1cec5b5` | 16 | 2 | 2 | 2 |
| Memory pairs | `5cb0e5e5-6583-404f-b5e4-a0c70d396873` | 8 | 2 | 2 | 2 |
| Mensch ärgere Dich nicht | `55c54db2-3baa-4da4-8879-3d065169571c` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Metro | `661b2b16-acb2-4923-aaf8-abd3f58c558e` | 10 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Mexican Train | `97ac7f0f-5566-4f80-96fb-6d14001e1a50` | 8 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 |
| Mexico | `a67f255a-fe36-4f01-b6ac-7989c9473077` | 3 | 2 | 2 | 2 |
| Mia | `3903561a-7257-4d5a-8786-a547dcb420ee` | 9 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Michigan | `670808aa-199f-4c78-9790-61ca5d33a02f` | 7 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 |
| Michigan (Ascending Sequences) | `6b0fdaac-438f-4c85-ad3f-6ab4b6dd1ed8` | 2 | 2 | 2 | 2 |
| MicroMacro: Crime City | `3cfb1d0a-f0d5-4458-ab62-7b9ed50bdf83` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Microshogi | `4b1f2463-5c99-4f0c-8753-0c6ae841638c` | 3 | 2 | 2 | 2 |
| Mille Bornes | `c229e9ce-e6f1-4f55-9b8a-9cd0ecabe910` | 6 | 2, 3 | 2, 3 | 2, 3 |
| Minchiate | `257123b1-0978-4ca0-80ae-53c416b79420` | 5 | 4 | 4 | 4 |
| Mini Bulls and Cows | `f919521f-7714-486e-b16b-7db87b26e2be` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Mini Golf Duels | `2c9aa320-bbf0-43a8-b76e-762f67dbf9d6` | 3 | 2 | 2 | 2 |
| Mini Golf Duels (Declarative) | `df547d72-4116-4a25-b3ae-44e3b4e44a7d` | 5 | 2 | 2 | 2 |
| Mini Mastermind | `96432788-fdba-40d1-b9d9-51b7bda304fa` | 4 | 1, 2, 3, 4 | 1, 2, 3, 4 | 1, 2, 3, 4 |
| Minichess | `0566c500-7ac6-46ac-8d94-d4e80e19f3e7` | 3 | 2 | 2 | 2 |
| Minishogi | `e1801163-402e-4c20-ae9a-91201f028dd9` | 5 | 2 | 2 | 2 |
| Mississippi Stud | `24f8a2b4-7bcc-497a-a54d-331b1564e234` | 3 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Modern Art (Open Auction) | `35499733-cba5-46a2-9357-ff040a455f37` | 3 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| Modern Art (Painting Auction) | `b602a86d-9d90-45e8-bcbd-510b6eb642c7` | 2 | 3, 4 | 3, 4 | 3, 4 |
| Monochromatic Chess | `f198a394-e6d1-407f-b839-4f625a060057` | 4 | 2 | 2 | 2 |
| Monopoly City | `1a94829a-e417-4c3f-b344-c6581412dcb7` | 15 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Monopoly Deal | `fc905885-1fd7-4af2-bc1e-fcee79b0c9b7` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Morabaraba | `9161d33c-4617-4930-a5dd-f1f370b63b6a` | 13 | 2 | 2 | 2 |
| Mouche | `67c765e0-32f5-4b5c-a000-7a4cffc7ac79` | 3 | 2 | 2 | 2 |
| Movie Trivia | `86ab5011-3a8b-4240-9c46-074bf9eb4e44` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Mu Torere | `dfe6fffd-d226-4e73-ab59-7e76d3700631` | 12 | 2 | 2 | 2 |
| Mystery Date | `72b4ee31-7f7a-44a9-8537-304ec046b0de` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Mystery of the Abbey | `669f4a79-14e8-492f-ae13-30ee4885ce53` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Mystic Vale | `bb865e3d-3c48-4fce-8056-e809dbc04a75` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Nain Jaune | `c7d87fcd-5f4c-40b1-b261-672c294da4f2` | 2 | 3, 4, 5, 6, 7, 8 | 3, 4, 5, 6, 7, 8 | 3, 4, 5, 6, 7, 8 |
| Name That Tune | `bfb9889e-d45a-41d1-933a-cf805f8bf074` | 7 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Nard | `f2bb6bc3-e31b-44c0-a80b-f03f10e8d3ea` | 3 | 2 | 2 | 2 |
| Niagara | `7ae651a2-56d3-4c09-93ba-f29c28d4e9ad` | 2 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| Nim | `56bc0171-f7f5-4a54-bf43-97b798a32d8f` | 10 | 2 | 2 | 2 |
| Nine holes | `34e33361-335c-468c-8946-c453d1d30cb2` | 3 | 2 | 2 | 2 |
| Nine Men's Morris | `981859e6-a0e8-48e2-9814-bcbe0ca3806f` | 7 | 1, 2 | 1, 2 | 1, 2 |
| Nine Stars | `ec8c2782-50aa-4f5d-a345-784ae7b3ce70` | 8 | 2 | 2 | 2 |
| Ninety-Nine (Trick-Taking) | `9679551f-f640-43fe-8a08-d7a7116e4404` | 3 | 3 | 3 | 3 |
| No Thanks! | `c6544daa-49e9-4dab-91a1-7bf726630cdb` | 2 | 3, 4, 5, 6, 7 | 3, 4, 5, 6, 7 | 3, 4, 5, 6, 7 |
| Oath: Chronicles of Empire and Exile | `a7a50baf-7676-4713-a039-8114154c4e12` | 2 | 4 | 4 | 4 |
| Oh Hell! | `14f4ea16-1c8e-4526-89cb-fdb7ae3d2e93` | 4 | 3, 4 | 3, 4 | 3, 4 |
| Oicho-Kabu | `0dc18390-231c-40cf-90e3-4703bd0d0be6` | 4 | 2 | 2 | 2 |
| Old Maid | `22c1e198-40dc-414f-b51c-054809ccad52` | 6 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 |
| Old Maid (Blind Draw) | `29e386f9-7abe-46a7-a2c4-6ddeaf0a4110` | 2 | 2 | 2 | 2 |
| Omega Chess | `69fbdf94-8703-4467-8ee8-a0bf1b14d6cd` | 4 | 2 | 2 | 2 |
| Omweso | `7c6c36dc-2083-4ed7-ae02-693cb7bfc260` | 11 | 2 | 2 | 2 |
| One Card | `479776b1-03bd-4fa6-945d-57f613958aff` | 2 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Onitama | `d7967539-2c46-45fe-a12a-0687bc055681` | 8 | 2 | 2 | 2 |
| Orapa Mine | `1f582ac0-a6cc-4fc0-a80b-fd52fa22122e` | 2 | 2 | 2 | 2 |
| Ouk Chatrang | `c867fdb8-3f5c-449d-a438-708e82a99613` | 11 | 2 | 2 | 2 |
| Oware | `b48c72c8-b499-4526-b0e7-d326d76e13f2` | 8 | 2 | 2 | 2 |
| Pachisi | `88763d72-3f53-4788-835e-89d6a64f8c59` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Pai Gow | `ede0cb0c-4e03-41f8-adec-cbcc2531eead` | 2 | 1, 2, 3, 4, 5, 6, 7 | 1, 2, 3, 4, 5, 6, 7 | 1, 2, 3, 4, 5, 6, 7 |
| Pallanguzhi | `d50b020c-1e2d-4fb9-a734-775e4248df43` | 11 | 2 | 2 | 2 |
| Pandemic Legacy | `84a60009-19fc-4305-999a-085be8b44152` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| PanzerBlitz | `119c2e69-cc15-465e-8ff7-4b44052e8fa8` | 3 | 2 | 2 | 2 |
| Paper Soccer | `27fa7868-caea-492e-a387-006d70d02eb9` | 9 | 2 | 2 | 2 |
| Paper Soccer (First to Three) | `6f6f0bdf-d637-402d-b167-0f90a93e0bb4` | 3 | 2 | 2 | 2 |
| Parcheesi | `cfc7c8bd-ce8f-4399-a6ab-f51237f438d0` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Parqués | `a76fe60e-03b3-4482-a73a-08e5e8e80305` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Paskahousu | `a7f46897-8402-48b3-9496-4dcb805a356b` | 2 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Pass the Pigs | `f8ef8d77-9cb9-4f62-b19c-54dad02e55fa` | 3 | 2 | 2 | 2 |
| Patchwork | `fb678d3f-1d01-4af5-851f-9f3a40fb9446` | 5 | 1, 2 | 1, 2 | 1, 2 |
| Patolli | `b3ed58bc-d084-409d-b8d7-1a8a905fd222` | 14 | 2 | 2 | 2 |
| Patrol chess | `5973b9f7-68c1-49f0-aaca-6800992ab856` | 3 | 2 | 2 | 2 |
| Pay Day | `84ceb253-0227-47ad-8256-747eccb3e782` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Pedro | `8cb79485-9d6e-4dcd-8ca9-4a89499b1149` | 7 | 4 | 4 | 4 |
| Pendulum Foundry | `882fad40-0f0d-4b95-a3bf-1efe06e50225` | 7 | 2 | 2 | 2 |
| Pentago | `0689bc72-ffd9-4be7-a15e-5455bb8ed728` | 6 | 2 | 2 | 2 |
| Pente | `7bdaddac-cea2-4b94-8d11-232a7c1ac998` | 6 | 1, 2 | 1, 2 | 1, 2 |
| Perudo | `bab54337-6139-4f65-9c98-19574479e187` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Petteia | `f5fd96e8-ff0b-4851-b5f1-d3a1fa00f724` | 3 | 2 | 2 | 2 |
| Phom | `80ff4b00-d69e-405e-82c1-4bba47032a36` | 2 | 2 | 2 | 2 |
| Phutball | `d46dc80f-cb6a-4026-8d44-779eb6de5e87` | 3 | 2 | 2 | 2 |
| Picaria | `d8a85dba-d277-4e3d-85c5-d447a31ea542` | 3 | 2 | 2 | 2 |
| Pig | `4cf1f12c-70ff-4a41-9df0-d4758a59b84b` | 8 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Pig (30 points) | `e88b208a-a60f-47f2-954e-84fb2e03985a` | 7 | 2 | 2 | 2 |
| Pinochle | `b3e41b89-4c88-4a50-829e-17a84b658284` | 4 | 4 | 4 | 4 |
| Pirate's Cove | `bd03a42c-e3ad-4c5a-87cd-2c0a49d8ff5b` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Pit | `151f1834-75c9-4784-9b21-a637a81b3146` | 2 | 3, 4, 5, 6, 7, 8 | 3, 4, 5, 6, 7, 8 | 3, 4, 5, 6, 7, 8 |
| Plakoto | `24aa11f7-a666-43aa-a5eb-390e8a3f8498` | 4 | 2 | 2 | 2 |
| Ploy | `5f66e296-231e-47de-929d-2309d2053931` | 3 | 2 | 2 | 2 |
| Poch | `5ea5eed5-8748-431c-acd2-4c7343462312` | 2 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| Poker | `52558ab7-e15e-4295-832a-31088ccd2ad1` | 12 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 |
| Poker Dice | `81b7807f-41b1-4755-8306-da4b0c754c9f` | 4 | 2 | 2 | 2 |
| Polignac | `6e5642a6-c735-43d0-8e6a-3dfcf04e42e2` | 2 | 4 | 4 | 4 |
| Pong Hau K'i | `26a5518f-f1b9-48fb-ac0c-4c68015ce51e` | 3 | 2 | 2 | 2 |
| Pool Checkers | `ae79c75b-a026-401d-a9b1-e577cde31a05` | 3 | 2 | 2 | 2 |
| Preference | `1d64b4b5-4ced-4fc1-b27c-00eddcadbff7` | 3 | 3 | 3 | 3 |
| President (Duel) | `bd0119f6-4e95-47d1-b750-407661bb6b9a` | 3 | 2 | 2 | 2 |
| President (Round Series) | `47b774f2-f033-4823-82d2-0983850be004` | 2 | 3, 4, 5, 6, 7, 8 | 3, 4, 5, 6, 7, 8 | 3, 4, 5, 6, 7, 8 |
| Pretty Pretty Princess | `1cfa39a7-10a9-4b78-a423-873c77f580b1` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Progressive Chess | `f30b4335-8f6a-4767-85c7-4f5cae876fe5` | 3 | 2 | 2 | 2 |
| Psychiatrist | `43de8707-65f5-4f75-bdba-bfaaebf51912` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Put | `b58e8007-dd7c-4b51-893d-46b84fa1f4ef` | 2 | 2 | 2 | 2 |
| PÜNCT | `c9f88673-b2c0-45f5-98c0-8e742e4ba681` | 3 | 2 | 2 | 2 |
| Qin | `713d0884-c647-4285-bc02-2cf6e5af2fb7` | 2 | 2 | 2 | 2 |
| Quadrille | `65a48d1d-27a6-402c-8452-eae3e7b5185f` | 3 | 4 | 4 | 4 |
| Quarriors! | `466f4538-0022-4296-b006-b4a1002b559a` | 11 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Quartermaster General | `6eae05a7-d6a4-4d4d-91d8-4e04eb4c137a` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Quartets | `567dfdb9-ed60-4ec8-a04b-0987e4ada219` | 2 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Quarto | `28d4c330-0bea-4144-9bd0-1d6c30e519b9` | 6 | 2 | 2 | 2 |
| Qubic | `59a68887-1a03-4699-85ff-af19047cdd75` | 3 | 2 | 2 | 2 |
| Queendomino | `3d1ada9c-dadc-4f27-a024-e696c71b7e9e` | 8 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Quoridor | `9edbc3e1-03d3-4a05-9861-ad64372bd133` | 8 | 2 | 2 | 2 |
| Ra | `bdfc9d98-a3a4-4869-b118-37fd0858c769` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Racetrack | `5667a0bf-ceaf-4d31-9bba-e39437b207dd` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Racing Kings | `0ecc9d61-0df7-4092-9368-109e36752d73` | 3 | 2 | 2 | 2 |
| Rams | `53502ff0-f38b-4d25-9b27-a4f4a437e4d1` | 2 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| Ramsch | `73c1d468-bdb5-46cc-ae47-ef6fe00f88cc` | 2 | 3 | 3 | 3 |
| Rat-a-Tat Cat | `a28504d2-9cce-4958-ba2f-0ea2a7d9756c` | 3 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Red Dog | `c7eff4c2-c47c-4fc7-93d8-7514cc17ecf3` | 3 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Relative Insanity | `aa26b638-6c5c-40a2-b2e7-dac73d6b66e8` | 2 | 3, 4 | 3, 4 | 3, 4 |
| Relay Nine | `836a86a7-2896-44c4-96fb-786d56bb9f73` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Remigio | `e1f8080e-23e3-42ef-a910-e1367eb8cb75` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Reversi | `d8f87443-1508-4696-9aef-3d2ff285bbe9` | 8 | 2 | 2 | 2 |
| Reversis | `6e3b767f-64f0-4eeb-b339-03788bad1898` | 2 | 4 | 4 | 4 |
| Ricochet Robots | `3be0e069-956d-4320-94fe-c78549a354da` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Riichi Mahjong | `e370e114-3822-4aa3-b760-f84b89f651f5` | 15 | 4 | 4 | 4 |
| Risk Legacy | `9aedcd07-873f-486d-b9f6-0f582645eb46` | 4 | 3, 4 | 3, 4 | 3, 4 |
| Ristikontra | `24c6d58d-22e0-40dd-80b1-4cefd958a872` | 3 | 4 | 4 | 4 |
| Rithmomachy | `1e92320b-712d-4736-ae41-e72c1dabfd77` | 5 | 2 | 2 | 2 |
| Rock Paper Scissors | `58cef656-7b02-4952-b400-3d922f73bb10` | 3 | 2 | 2 | 2 |
| Roll for the Galaxy | `9811c396-3166-4945-9754-a6bc7749354d` | 10 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Rook | `bd32b8ff-0a2e-4c3c-92c1-0f8f86f7a438` | 3 | 4 | 4 | 4 |
| Royal Game of Ur | `c147e88e-6922-4044-8d99-90d48709022b` | 15 | 2 | 2 | 2 |
| Ruff and Honours | `929e4da4-cd60-4158-8b60-cba8a0ad4164` | 2 | 4 | 4 | 4 |
| Rumis | `c5b9bbc7-9aa1-4df3-a80f-c07dc6013ad9` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Rummy 500 | `d340f1d1-31b3-4bde-b5f5-2d10c4a0591d` | 13 | 2, 3, 4, 5, 6, 7 | 2, 3, 4, 5, 6, 7 | 2, 3, 4, 5, 6, 7 |
| Russian Draughts | `73b50fa7-4dfa-4da1-9871-d45dd68722ce` | 3 | 2 | 2 | 2 |
| Russian Fortress Chess | `62379433-e59a-4e1b-b3b8-19e8179a1d81` | 3 | 4 | 4 | 4 |
| Russian Railroads | `0bb7a246-aa7e-46ee-bf73-c71e111e87b7` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Samba | `5de7dcd7-97a0-41fa-a376-b4b84686d714` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Samurai | `6ab87318-7e51-495c-981e-5de9065fc290` | 8 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| San Marco | `cae74384-bbf6-413f-a9eb-d2771e147ddb` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Santorini | `cf74f047-f5e8-43ab-9cf8-308b373bf4b7` | 5 | 1, 2 | 1, 2 | 1, 2 |
| Scattergories | `ce92cc27-6aa1-4ea3-8432-ce3d9cc89ff9` | 8 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Schafkopf | `0e61b6e3-f79e-4d9e-a6cf-6d6e6a9995d3` | 2 | 4 | 4 | 4 |
| Schwimmen | `b16a2e36-123f-4a70-a00e-c7731142e338` | 2 | 2 | 2 | 2 |
| Science Trivia | `4c5810f5-62ce-45c6-b197-d67f62b47875` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Scissors | `7ca82f0e-cea7-4b59-ac7b-7d96caedce11` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Scopa | `48e5246c-863a-4022-af32-118b45546aa6` | 6 | 2 | 2 | 2 |
| Score Four | `e03e3849-c7fb-4f88-a5a0-57a4333f27e5` | 3 | 2 | 2 | 2 |
| Scrabble | `866f8f6a-c036-43aa-9d81-27023fd7e056` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Scruples | `db0f59d3-0e77-495d-beef-9f4aac5f96ee` | 3 | 3, 4 | 3, 4 | 3, 4 |
| Sea Salt &amp; Paper | `a403180c-f37c-44ca-a504-e0fcc494aec1` | 2 | 2 | 2 | 2 |
| Sebastopol | `f06011b5-3444-4a20-af9d-83eac8d9de25` | 10 | 3, 4 | 3, 4 | 3, 4 |
| Sedma | `294a33ac-3a7b-42ff-941e-4a43596bd308` | 2 | 2 | 2 | 2 |
| Seega | `f6206e6c-a71b-4334-a979-6ae91a328906` | 13 | 2 | 2 | 2 |
| Seirawan chess | `774b3d6d-f1cc-4192-86d9-0a41be80cf7e` | 4 | 2 | 2 | 2 |
| Senet | `5292ce7b-b39c-4a1c-a652-473a1e5a5881` | 11 | 2 | 2 | 2 |
| Senterej | `5eb8db35-a0dc-44b3-9640-259e712f8941` | 4 | 2 | 2 | 2 |
| Sergeant Major | `1659e2f4-64da-4001-b57d-83f38ae1f909` | 8 | 3 | 3 | 3 |
| Set | `a7cd9ff0-f8d3-44d6-9f2b-1eea772486f2` | 3 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Sette e mezzo | `1c610f80-5823-4bc4-9da7-39e4de02b671` | 2 | 2 | 2 | 2 |
| Sette e mezzo (Single Deal) | `b45bb643-03ee-49ba-991f-347cbebc0b8f` | 3 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Shatar | `a80478f8-b0be-4a4a-96aa-fbb5a3427c4c` | 10 | 2 | 2 | 2 |
| Shatra | `166ba90a-e4c8-42b4-b3fa-84305a687b98` | 4 | 2 | 2 | 2 |
| Shatranj | `69f949b3-80f8-4022-824a-19957dc2cbad` | 10 | 2 | 2 | 2 |
| Shax | `2f234960-ec14-48e3-9f97-6e166ef279fc` | 4 | 2 | 2 | 2 |
| Ship, Captain, and Crew | `4e0269b3-aab1-431d-b0da-cfd04c94a0f6` | 11 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Shiritori | `0d8c5c97-68e7-4fe3-b7fc-ba308820435a` | 5 | 2, 3, 4, 5, 6, 7, 8, 9, 10 | 2, 3, 4, 5, 6, 7, 8, 9, 10 | 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| Shisima | `95fba15d-bd9c-44b4-a392-0178839eb7c4` | 11 | 2 | 2 | 2 |
| Sho shogi | `faa16bf4-45ef-4fc4-bea2-25330f92a3f1` | 3 | 2 | 2 | 2 |
| Shogun | `de7cd21e-907b-4bec-8124-8c31ff32ae42` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Shut the Box | `6f5251ee-c77b-4273-9c96-3768895698ee` | 16 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Sic Bo | `efd5fa65-d8b6-4bea-b650-f94788ef0498` | 3 | 2 | 2 | 2 |
| Signal Lexicon | `f0fcdea7-f883-42ef-834d-abe9fe599dae` | 3 | 3, 4 | 3, 4 | 3, 4 |
| Sim | `079a76b2-2a42-44b5-9de6-0ccf5fc54328` | 9 | 2 | 2 | 2 |
| Simon Says | `0d5944ed-34ba-48f5-a1c3-f7f08f12c8ca` | 8 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Sittuyin | `05029c9d-c266-426e-b96c-b6dac311d90c` | 15 | 2 | 2 | 2 |
| Six Men's Morris | `98ce6990-74bf-49c9-a830-c11c0a4af1ee` | 11 | 2 | 2 | 2 |
| Six-Card Golf | `916e927b-0e8a-4831-b248-6a2a91208370` | 11 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Skitgubbe | `9f9a696c-9a16-4c8d-8400-b0e717876bff` | 2 | 2 | 2 | 2 |
| Sleeping Queens | `99cdd028-e7ce-4f0d-88a2-365dc58f0689` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Smugglers' Tide | `2638335a-1a83-435b-89c1-0fd064ab75fb` | 3 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Snakes and Ladders | `1da58a86-f2b6-41a4-b582-d8e9ee37c7f3` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Snakes and Ladders | `d01a55a5-c2d9-4f97-b727-efebdbe518f9` | 8 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Sniff | `caf68880-25a8-45b7-b109-19426ebec7b0` | 8 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Snort | `095305a9-e461-4cc1-8f0c-acbe8d85b82b` | 3 | 2 | 2 | 2 |
| Soccer City | `99aff439-ef2c-4079-b24b-35586b7a2fc2` | 4 | 2 | 2 | 2 |
| SOS | `fe2ca717-19c3-4ab0-be80-4c11d869f1ff` | 6 | 2 | 2 | 2 |
| SOS (6×6) | `ebd855dc-bb35-4002-a108-32bce42a8a9f` | 3 | 2 | 2 | 2 |
| Spades | `bd529179-8b31-4710-ae50-75e66a48d8b0` | 6 | 4 | 4 | 4 |
| Spectrum Ladder | `c231e07f-4731-46f2-af18-29eeb2b33e11` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Speed | `2dae9817-7736-4184-b68a-831b98cae188` | 3 | 2 | 2 | 2 |
| Spellbinder | `8c060385-1b74-4865-a152-4e2b5ae49f09` | 3 | 2 | 2 | 2 |
| Spirit Island: Branch &amp; Claw | `c06a9726-1f3d-49ba-a734-fb97dc3c12d8` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Spirit Island: Feather and Flame | `7a9c31eb-99d9-449a-9559-15ad22987610` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Spirit Island: Jagged Earth | `06b77a61-919a-447e-9cf6-f8bc18f0b171` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Spit | `ba65fa18-7c2d-4795-b3ef-2fb7e1f3386e` | 3 | 2 | 2 | 2 |
| Spite and Malice | `7cb1322e-1c9d-4d59-841d-1d52ed5c05ed` | 4 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Splendor | `56db43a3-4ec6-4707-aa76-cdc53c46cf5f` | 5 | 1, 2, 3, 4 | 1, 2, 3, 4 | 1, 2, 3, 4 |
| Spoons | `df474c8a-f7c8-4c6c-8f32-90c7d58b0e37` | 3 | 3, 4 | 3, 4 | 3, 4 |
| Sprouts | `5898ea2f-8b75-418e-8339-970ee603374d` | 3 | 2 | 2 | 2 |
| Spyfall | `8bdbfc0a-5e65-4431-893a-66d01ded7df4` | 2 | 3, 4 | 3, 4 | 3, 4 |
| Stack Duel | `3988e799-53c0-4e22-8049-7ae8e94cf5da` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Star | `ea216726-5b23-4014-9a35-8d81e1a378ad` | 3 | 2 | 2 | 2 |
| Star Count | `ef49f110-b884-46e5-ba99-6947b10bd290` | 3 | 1 | 1 | 1 |
| Star Wars: Destiny | `035dea3e-2234-4b3d-b689-87d253075573` | 11 | 2 | 2 | 2 |
| Stitch &amp; Time | `df50c40b-1267-4e2b-9ca8-a12638a9a364` | 6 | 2 | 2 | 2 |
| Stock Ticker | `4231e4ab-8645-4377-998d-59e07184dfa1` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Straight Face Studio | `197b2b06-b321-47d0-b24b-137ffe276f4e` | 4 | 3, 4 | 3, 4 | 3, 4 |
| Sueca | `8661849e-934e-4325-ba7f-64f4e8a008e8` | 3 | 4 | 4 | 4 |
| Sugoroku | `e249642e-d42b-4658-b433-34a3d07073ed` | 4 | 2 | 2 | 2 |
| Sungka | `49b3a3f1-ebd1-43d2-ae79-f8cbcc54a3c9` | 11 | 2 | 2 | 2 |
| Super Mastermind | `c98a34bf-f725-469d-afc3-7f53ea7b7a79` | 3 | 1, 2, 3, 4 | 1, 2, 3, 4 | 1, 2, 3, 4 |
| Swedish Whist | `31ced960-780e-413e-b189-0ed0068593a4` | 2 | 4 | 4 | 4 |
| Tablanet | `61ad178e-ded1-4435-b04b-fc789a15cb75` | 3 | 2 | 2 | 2 |
| Tablanette | `e1a59d5f-1461-4ad9-86f9-098c16f91c8e` | 2 | 2 | 2 | 2 |
| Tablut | `35fd4f95-d470-412b-9cba-f6c394e13ffd` | 3 | 2 | 2 | 2 |
| Tabula | `5acddbf1-02ea-45c0-98c2-988cd6fecbd6` | 3 | 2 | 2 | 2 |
| Tak | `11eadbfd-1a96-4881-b31a-4a684860dd32` | 6 | 2 | 2 | 2 |
| Take It Easy | `bae5dd85-d038-40d8-a189-b9565ee500e2` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Take-away Nim | `ff4a4668-8ec4-4274-b2d3-508cc64b282c` | 8 | 2 | 2 | 2 |
| Tamerlane Chess | `bc805485-6975-45d1-bd3f-b29dabfd6639` | 3 | 2 | 2 | 2 |
| Tantrix | `d823dfb0-7629-40f4-8ac2-25e2251a0b89` | 8 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Tapp Tarock | `e419284e-5b78-4f2c-87f6-51c755fca209` | 2 | 3 | 3 | 3 |
| Tarneeb | `d850314f-3702-4616-8ce0-ff8beecc0365` | 2 | 4 | 4 | 4 |
| Tarocchi | `b630a73a-a5b3-4ede-91a5-e1a13475eeb2` | 3 | 4 | 4 | 4 |
| Tawlbwrdd | `26484aac-18d9-42f3-9006-43a7edcd8295` | 3 | 2 | 2 | 2 |
| Teeko | `bc33b70f-19a2-40db-8073-4ce1865fb3f0` | 3 | 2 | 2 | 2 |
| Teen Patti | `f2c58bf9-618b-4255-8319-887c4393903b` | 4 | 3, 4, 5, 6 | 3, 4, 5, 6 | 3, 4, 5, 6 |
| Terrace | `5359c204-ad97-479a-a009-9b6951772685` | 4 | 2 | 2 | 2 |
| Texas 42 | `7b3a7298-e909-4dde-af22-6a57551ab9b9` | 10 | 4 | 4 | 4 |
| The Amazing Labyrinth | `9e9703ec-c229-4eaf-9516-ff98254a1dde` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| The Crew: The Quest for Planet Nine | `cd21eabe-2948-4a55-ba5e-306b1fb70235` | 8 | 3, 4 | 3, 4 | 3, 4 |
| The Duke | `6052458c-a65d-4c1b-973e-e78185875373` | 5 | 2 | 2 | 2 |
| The Fox in the Forest | `16f8faec-a6f1-4313-aaae-b34321c78c16` | 2 | 2 | 2 | 2 |
| The Godfather: Corleone's Empire | `9550f664-5fe8-48c3-b584-719ce9c9540d` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| The Little Orchard | `9c58efaa-2b1e-42e8-976b-1f64002fd4a2` | 3 | 1, 2, 3, 4 | 1, 2, 3, 4 | 1, 2, 3, 4 |
| The Princes of Florence | `a0f64b9f-4a1f-4043-a488-075da32fcb0c` | 3 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| The Quacks of Quedlinburg | `a37d8e53-5d67-457e-9f6b-3681ff4b6e47` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| The Resistance | `7f848a02-a886-4ef1-924d-b36d15595ce6` | 3 | 4 | 4 | 4 |
| Thirty-one | `0b35477f-4419-409d-b20e-328ecd839b02` | 9 | 2 | 2 | 2 |
| Thread &amp; Tale | `96ef7b10-924f-4b78-a512-1f450bfdfa04` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Three Kingdoms Chess | `aa63f650-a676-45a3-8450-d826fd4b2236` | 4 | 3 | 3 | 3 |
| Three Men's Morris | `a4f9e4da-c1ca-491f-8c8b-66857a7ce4f7` | 12 | 2 | 2 | 2 |
| Three Thirteen | `910b979b-d42a-42df-9353-ff920e4ada5e` | 1 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Three Thirteen | `a4dd2a36-7836-470c-8d76-b7a9d507536b` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Three-Card Brag | `9f7bc1e7-25bf-4858-ac9e-040c7117f102` | 2 | 2 | 2 | 2 |
| Three-card Monte | `f135e20e-5a32-4eb7-91a6-a7e2e3a55801` | 5 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Three-check Chess | `0492ee12-68e4-4aaa-a74e-ab8561fc9e47` | 6 | 2 | 2 | 2 |
| Through the Ages | `8b93b110-651c-4aea-bf7d-0c69f9480ec2` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Through the Desert | `84575973-a2e7-480b-8087-d6e6cb6b4979` | 10 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Tic-Tac-Toe | `3a3c1981-77a3-4fc4-83c5-a37ff604c240` | 10 | 2 | 2 | 2 |
| Tichu | `b920cb91-0d2f-4952-a7d9-48e17ccd5e6c` | 5 | 4 | 4 | 4 |
| Ticket to Ride: Europe | `12cf77d0-60a9-4e88-8ce3-e59b2dcba445` | 7 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Tiddlywinks | `0d3d122f-4fca-4db7-bf43-4f2acbb74735` | 3 | 2 | 2 | 2 |
| Tidepool Atlas | `2b51928a-f21c-44eb-b47e-9faef2016dca` | 5 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Tikal | `b43e2ad2-b58e-4435-b497-41cafdfd4d4f` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Tiến lên | `a6388ef7-b498-48f7-bbef-bbdf6112f2ed` | 2 | 4 | 4 | 4 |
| Toads and Frogs | `34012599-c02b-4331-8f1c-b31e08c65e5b` | 3 | 2 | 2 | 2 |
| Toguz Korgool | `81721e8f-747f-4815-9d9f-d86d224b2892` | 12 | 2 | 2 | 2 |
| Tombola | `822793d5-1d94-4721-b170-ba31da15fc00` | 4 | 2, 3, 4, 5, 6, 7, 8, 9, 10 | 2, 3, 4, 5, 6, 7, 8, 9, 10 | 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| Tong-its | `a2923d76-ba60-465c-ad3d-f0ba6fe3258f` | 2 | 3 | 3 | 3 |
| Tonk | `f01a6e81-e626-47f7-984f-42902dbebe46` | 2 | 2 | 2 | 2 |
| Torres | `73e79881-6c81-40d8-a245-73ce31980fd5` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Tower of Hanoi | `98a43e00-4810-4d50-8429-39644dcbb4d1` | 3 | 1 | 1 | 1 |
| Tower of Hanoi (Declarative) | `f56168dc-b87a-49fd-99f4-1250c3f0d80f` | 4 | 1 | 1 | 1 |
| Trappola | `4711a186-48ce-45bd-b975-bf6f8cb8e69d` | 2 | 2 | 2 | 2 |
| Treblecross | `47221f15-f8ec-42c3-97da-8980626cac97` | 4 | 2 | 2 | 2 |
| Trekort | `45aa4ac2-08ec-4600-a92e-572126f798dc` | 3 | 2 | 2 | 2 |
| Trente et Quarante | `af5cdc68-ca1e-4349-97c0-97d5cf79ab35` | 3 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Trex | `77524a32-8381-4b28-9500-43a4d28d763c` | 3 | 4 | 4 | 4 |
| Trictrac | `928f83de-58e5-4426-a255-809eddec7582` | 3 | 2 | 2 | 2 |
| Triomphe | `aed43c68-2840-4831-a973-a2875e2e7973` | 2 | 2 | 2 | 2 |
| Trivial Pursuit | `ae0fe2d3-95c1-4a52-be83-5b6100cb091f` | 11 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Trouble Ledger | `356fad5b-442f-446b-a924-0832ebdc8348` | 4 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Tsoro Yematatu | `af9e3c51-4157-402f-908e-2d32c79fb1f1` | 3 | 2 | 2 | 2 |
| Tsuro | `1a9ff178-2195-48ef-9b43-b14197d37abd` | 8 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 | 2, 3, 4, 5, 6, 7, 8 |
| Turkish Draughts | `21ac5ab5-2e84-47de-b58a-22e7cd630e56` | 3 | 2 | 2 | 2 |
| Tute | `e12f976e-d1db-44af-aa90-7e4323bda3b4` | 2 | 2 | 2 | 2 |
| Twelve Men's Morris | `f8845bc0-a552-491f-b2ef-abbd7582246a` | 12 | 2 | 2 | 2 |
| Twenty-nine | `d540a603-fd0c-4c39-8821-2fb7436ca29f` | 2 | 4 | 4 | 4 |
| Twist Five | `4f881744-1ec8-44e1-8ef4-14fad0fe2917` | 4 | 2 | 2 | 2 |
| Twixt | `bbca21aa-9bf6-4a52-afc3-5d994a822f3b` | 3 | 2 | 2 | 2 |
| TZAAR | `bd55df1e-694c-42f1-a7af-50e1c60bbf53` | 4 | 2 | 2 | 2 |
| Ubongo | `b85fa4c1-70e6-410c-9e09-c99f8557a065` | 6 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Uckers | `356fb234-ea98-4051-a8b4-cac28b91f8af` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Ultimate Mastermind | `6a6c8733-aded-4a8f-96fd-1b31b81e99cc` | 3 | 1, 2, 3, 4 | 1, 2, 3, 4 | 1, 2, 3, 4 |
| Uno | `b167b753-0bde-4ce8-960b-063b658bcce4` | 14 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Unstable Unicorns | `f674ec4c-7d50-47d0-ae78-4d8925ba4198` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Vinci | `494ac5c9-39e4-46cf-ae23-89297f8f806d` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Vint | `52ad8dbd-6acf-4dd7-ae21-a4eceec98c8c` | 3 | 4 | 4 | 4 |
| Vira | `7b62b628-83fe-4af2-a34d-6260697af804` | 4 | 3, 4 | 3, 4 | 3, 4 |
| Vändtia | `a1a96d4e-f0e2-45e5-bf3a-9d80ec24e5a6` | 2 | 2 | 2 | 2 |
| Wa Shogi | `adc729ef-74f4-4257-a682-61297b924425` | 3 | 2 | 2 | 2 |
| Walled Meadows | `1839523e-9b91-42c6-b83e-e817c56e339b` | 3 | 2, 3, 4, 5 | 2, 3, 4, 5 | 2, 3, 4, 5 |
| Wallenstein | `2cb5ca66-1a05-4d5a-9aeb-9c6b3ead96ea` | 2 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |
| War | `12f59de6-21d0-4d89-a6ab-3c50345d5b68` | 9 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| War (Declarative) | `1916785e-bb93-4745-bddc-e05fb99aa465` | 3 | 2 | 2 | 2 |
| War (Flip Duel) | `03da8e97-eadc-4e72-8f6c-2a2d4f70b184` | 3 | 2 | 2 | 2 |
| War (Open Battle) | `bb70fd53-ca6b-4f10-ae0e-7ff220910347` | 3 | 2 | 2 | 2 |
| Washington's War | `6eab6c4f-1227-47ca-a608-76fa75932cd3` | 4 | 2 | 2 | 2 |
| Waterloo | `00fcd566-2b44-484b-bf92-afbac3520939` | 4 | 2 | 2 | 2 |
| Watten | `125a8e58-97de-4520-a942-ed6b34f991d8` | 3 | 2 | 2 | 2 |
| What Do You Meme? | `1a265560-3e73-4efb-ad9b-c6e2e6ed48f7` | 8 | 3, 4 | 3, 4 | 3, 4 |
| Wheel of Fortune | `617f44ac-3bcf-464d-b2bd-cb74a2c82e30` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Whist | `495cfc33-148a-4ffd-98e7-14b0a494bc52` | 9 | 4 | 4 | 4 |
| White Elephant Gift Exchange | `4eaffdd3-2256-48b2-9ad3-42b8c52d648c` | 4 | 3, 4 | 3, 4 | 3, 4 |
| Whot! | `53e45500-7dae-4cc7-bee1-3aaa02cd4abb` | 2 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Word Chain | `779526ec-6017-4665-9161-8162710e9e47` | 2 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Word Ladder | `f821bd74-d907-46b6-9b07-054fc76950cc` | 3 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Wordle | `76a30abd-00f7-4deb-8881-06b6fc6e5e29` | 4 | 1, 2, 3, 4 | 1, 2, 3, 4 | 1, 2, 3, 4 |
| Would You Rather | `9d194cfb-928d-4d05-9327-a8db5fc1bc82` | 4 | 3, 4 | 3, 4 | 3, 4 |
| Wythoff's Game | `fe48ade8-a476-44f4-9c2b-6895107f4331` | 3 | 2 | 2 | 2 |
| XCOM: The Board Game | `e38da431-07be-4e7a-9611-362d4df34475` | 4 | 2, 3 | 2, 3 | 2, 3 |
| Y | `0654cacd-1e4e-43ad-93a0-e94ee5d26248` | 4 | 2 | 2 | 2 |
| Yacht | `6823fc51-6d53-4cd9-aa72-61c370b42d26` | 10 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Yahtzee | `fa3650a5-ef8e-4688-9306-ffa270baecd5` | 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| Yaniv | `1724a9f7-cee8-4c00-b1fe-d4326163cd47` | 2 | 2 | 2 | 2 |
| YINSH | `8343f669-f3bd-4c02-a3e9-cbd86d8da2ec` | 6 | 2 | 2 | 2 |
| Yote | `f7955bff-d213-4a08-a3a7-ae2b558adda7` | 5 | 2 | 2 | 2 |
| Yut Nori | `d6b9ecb6-957f-4d1f-8d50-f999faf91047` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Zamma | `f23bbd6a-c5f3-4aa7-83e9-aa5c99812aff` | 11 | 2 | 2 | 2 |
| Zendo | `a389a6e9-c04e-4ec3-a41a-4a7876108bb7` | 9 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Zertz | `2dcdd653-4c4e-4ad0-8046-6a9fecc81a24` | 3 | 2 | 2 | 2 |
| Zombie Dice | `1da3b140-022d-43d5-961f-3e44fd8dcd41` | 12 | 2, 3, 4 | 2, 3, 4 | 2, 3, 4 |
| Zwickern | `f2b1c524-b71a-4805-bda4-1917d639a9eb` | 2 | 2 | 2 | 2 |
| Zwikken | `75c9c93a-8502-4c8d-93b3-88d878926d74` | 2 | 3, 4, 5 | 3, 4, 5 | 3, 4, 5 |

</details>
