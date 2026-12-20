# Weekly BuildPlay game audit · December 19–20, 2026 ET

**All 3,254 cases from the original 814-game snapshot passed on the corrected audit server.** A defect in the disposable server prevented seven games from opening in 24 cases. No game package required a repair or a new published version. The audit made no production data changes.

The [original run](https://github.com/yoav-zibin/course/actions/runs/50573281251) started at 10:00 pm ET on December 19 with seed `2937825404` and commit `de01e17d`. It covered all 1,627 supported game and player-count combinations on desktop Chromium and Pixel 7 mobile Chromium. All browser runs used GitHub-hosted runners and disposable loopback servers.

| Original snapshot | Expected | Initial passes | Startup failures | Corrected passes | Corrected cases with no acknowledged move |
| --- | ---: | ---: | ---: | ---: | ---: |
| Desktop | 1,627 | 1,615 | 12 | 1,627 | 90 |
| Mobile | 1,627 | 1,615 | 12 | 1,627 | 92 |
| Total | 3,254 | 3,230 | 24 | 3,254 | 182 |

## Why the boards failed to open

All seven packages were published at version 1. Each explicitly used public rules state and omitted the optional `viewFor` callback. All 24 network traces showed a successful game download from the disposable server, but its response omitted `public_rules_state`. The Portal consequently called the missing callback before the first move. Screenshots showed the game setup screen. The accessibility snapshots and replay errors confirmed the same alert, including when it was above the mobile viewport. A [replay on the original revision](https://github.com/yoav-zibin/course/actions/runs/50576041532) reproduced all 24 failures using the saved packages and seed.

[Commit `3a442457`](https://github.com/yoav-zibin/course/commit/3a4424576d902525e545e892d0209fe2599863d6) preserves the verified flag, match display settings, walkthrough and catalog metadata when rebuilding a game on the test server. It also carries display settings through development candidates. A shared regression checks that older public declarations and hidden-state games still require their projections. The fix preserves all existing assertions and game rules.

The [candidate run at `6c8240a5`](https://github.com/yoav-zibin/course/actions/runs/50576316897) passed 92 of 92 cases across 21 unchanged packages. Seven required the flag and 15 had custom display settings, with one game in both groups. On the integrated commit, all 24 previously blocked cases opened their boards and recorded 295 acknowledged moves.

## Reconciling the two snapshots

The [fresh catalog run](https://github.com/yoav-zibin/course/actions/runs/50577522861) on `3a442457` finished at 12:59 am ET on December 20. All 3,248 cases across 811 games passed. Of those, 810 packages matched the [original snapshot](https://github.com/yoav-zibin/course/actions/runs/50573281251/artifacts/17344596256) by SHA-256, covering 3,236 original cases. Three original entries were absent, and one retained its version number but changed its name, tutorial HTML, translations and update time. A [separate replay of the four original packages](https://github.com/yoav-zibin/course/actions/runs/50581224067) passed all 18 remaining cases on the same commit.

For both full runs, all 12 shard reports matched their job logs and embedded replays by game ID, version, player count, device and seed. There were no missing, duplicate, unexpected or interrupted cases. The private launcher archive for this run retains both catalogs, package hashes, per-case results, job logs, screenshots and traces. Its `per-game-verification.json` lists the version and verified player counts for each device.

## What the runs establish

Across the 3,254 corrected cases, the replays recorded 233,077 interactions and handoffs, 37,127 acknowledged moves and 563 confirmed finishes. In 182 cases the replay recorded no acknowledged move, including every case for 34 games. Random taps and drags do not type answers or reliably finish multi-step choices. Those cases establish board startup and input handling only.

In 95 ongoing matches the last save request was still outstanding when the replay ended. A [separate GitHub diagnostic](https://github.com/yoav-zibin/course/actions/runs/50589038254) repeated those exact package, player-count and device combinations with the same seed and allowed up to 12 extra seconds for confirmation. All 95 passed. None had a request outstanding at the original checkpoint on replay. The runs did not reproduce a save failure, and the original 95 final acknowledgements remain unconfirmed.

## Shared CI

On the [fix commit](https://github.com/yoav-zibin/course/actions/runs/50577524078), the new regression, all four browser shards and the production runtime passed. Shared CI blocked deployment on missing match-entry references and visual differences from parallel changes to match screens and iOS keyboard suggestions. The [follow-up revision](https://github.com/yoav-zibin/course/actions/runs/50580079821) passed the backend and browser suites. The remaining visual differences were covered by upstream reviews through `82520d80`. The audit changed no screenshot references or release checks.

[Shared CI on `82520d80`](https://github.com/yoav-zibin/course/actions/runs/50583009382) ran the unchanged audit fix and passed the backend and browser suites. The first iPad chat job timed out before uploading its 13 captures. A [retry of that job](https://github.com/yoav-zibin/course/actions/runs/50583009382/attempts/2) recovered all 13. The three comparisons each checked 837 images with zero differences. The [deployment and service health check](https://github.com/yoav-zibin/course/actions/runs/50583009382/job/156107166931) succeeded on that revision.
