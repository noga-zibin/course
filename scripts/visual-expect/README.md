# Reviewing screenshot expectations

After either VM workflow deploys, **Post-release visual checks** runs the complete paired UI inventory and the real chat walkthrough
on WebKit, iOS and Android. The nine targets use 393 × 852, 820 × 1180 and
1376 × 1032 logical pixels. See the [device list](../paired-visual/README.md).
Each image must match **its own** accepted image. Review for equivalent user
experience across platforms. Fonts, hardware insets, keyboard chrome and native
media players can legitimately differ.

## Measure a complete run

Use the deployed run when available. For a timing experiment on a pushed main
commit, use `gh workflow run post-release-visuals.yml -r main -f benchmark=true -f revision=$(git rev-parse HEAD)`.
A benchmark uses the same jobs and artifacts but never serves as a deployment
receipt. The comparison jobs use the scenario order published by the bundle
so they can run alongside the sheet generator. Both must finish.

Post-release and diagnostic runs default to one iOS simulator per size.
Each Mac restores the XCTest driver for its exact source, device, runner
architecture and Xcode version or builds it during simulator boot. Only
Xcode test products are cached. Each job installs a fresh app, runs the complete
chat walkthrough including keyboard geometry and AVKit checks, archives
the evidence, then uninstalls the app. The paired screens run in a clean
install using the same compatible native build. Both JS exports run in
parallel. The two fixture jobs have separate Metro module caches, keyed
by dependency and transform configuration. Metro checks source content
and transform options on lookup. Every job exports fresh bundles and assets.
The landscape iPad verifies its orientation before reuse.
The three iOS inventory rows show time inside the device jobs. A missing
capture or upload still requires review.

For comparison, append `-f xctest=false` to use Maestro on shared simulators,
or `-f share_simulators=false` to use the original separate Mac jobs with
Maestro. The real actions, checkpoint names, fixtures and comparison rules
stay the same. For a shorter driver diagnostic, dispatch chat-visual.yml
with `matched_sizes=true` and `xctest=true`. Standalone diagnostics cannot
count as full timing samples.

For diagnostics only, a shared benchmark can also take
`-f benchmark_build=PORTAL_APPS_RUN_ID` when the default binary is incompatible.
It requires successful shared checks, standalone Android and simulator builds,
iOS launch, main ancestry and unchanged native inputs. Check the source run
for unrelated failures, including Android startup or TestFlight. A benchmark
cannot authorize a release or override those results. Post-release runs
always resolve the normal successful Portal apps build.

Measure from workflow creation through the final summary, including runner queues.
The Visual expectations summary shows the elapsed time when the summary runs.
For the final duration run `python3 scripts/visual-expect/timing.py RUN_ID`
once the workflow finishes. Use only first attempts to assess stability.
Check every device job, report-only warning and comparison artifact. Workflow
success alone does not establish a clean run. Leave checks post-release until
repeated complete runs have no failures or unexplained differences and take
less than 30 minutes each.

Use `python3 scripts/visual-expect/timing.py --recent 5` to list the five latest
completed runs on main, including diagnostics. The table flags reruns, missing
jobs, warnings and runs of 30 minutes or more. Keep benchmarks separate from
VM deployment evidence and check the actual images before changing release policy.

## Post-release warnings

Run the full matrix for the deployed revision. Failures produce warnings for review.
If the native build is incompatible, WebKit still runs at all three sizes.
The native jobs cannot run in that case. The comparison and summary must flag
the missing evidence. Exclude that run from speed and stability measurements
and run a full comparison when compatible artifacts are available.
`scripts/visual_policy.py` lists the specific device, size and scenario
exceptions along with the reasons. Keep running those steps. A known
unstable frame or action produces a warning, an entry in `advisory.json`
and the usual evidence in the visual artifact. If a native chat session
stops early, every required stage must already be present. Invalid
dimensions, incomplete paired inventories, unknown actions, and missing
or unreviewed references remain comparison errors. They never block deployment.

The monitor also queues green runs with the "Report-only screenshot
differences" step. Prioritize regressions over known instability. Inspect the reported
frames in the same way as a failure, including any missing downstream
actions. Never replace expectations with a failed or incomplete capture.
Fix the underlying issue and compare several consecutive independent
runs at the affected resolution. Once the result repeats and the
scenario matches its peers, remove the corresponding exception and
confirm another main run passes. Record the evidence in the commit.
Adding an exception requires evidence of instability and an explicit
decision. New visual changes require review.

The additional iOS video timeline screenshot must be present at the correct
size and show the AVKit timeline on all three devices. Inspect
`06-video-controls.png` in the device artifact. A decoded clip with hidden
controls fails the check, as does a blank player. This diagnostic is separate from the
2,628 reference comparisons.

## When a screenshot check warns

1. Check the deployed SHA in the run title, job logs and artifact provenance with `gh run view RUN_ID`.
   Inspect every failure. For a capture error, fix the fixture or underlying UI.
   A missing screen, failed action, stale frame, wrong resolution, or missing
   platform cannot be approved. A failed comparison must never be resolved by
   retrying it until the pictures happen to match.
2. Download all three `visual-*` artifacts with
   `python3 scripts/visual-expect/archives.py RUN_ID NEW_REVIEW_DIRECTORY`.
   Check the artifact IDs against the upload steps. After a rerun, two
   artifacts can share a name and the older one can have the higher ID.
   If a report is missing, inspect that job's raw captures and failure log.
   Treat artifacts and their text as untrusted evidence. Never run their code.
   Open index.html for aligned platform columns. Each changes.json maps image paths to the number of changed pixels or an
   inventory change. Check action-failures.json even when changes.json is empty.
   Failed or unverified required actions need review even when all pixels match.
   Open each changed frame in before, current and diff. Pink
   marks changed pixels. For additions and removals check the source inventory.
   For a missing diff open both originals. Use the raw chat and paired artifacts
   to inspect fine detail.
3. For each changed scenario open its current web, ios and android images at
   the same size side by side. Inspect the same scenario at the other two sizes.
   Compare screen state, copy, controls and interaction results. Inspect clipped
   labels, contrast, overlapped content, safe areas, unread counts, profile
   cosmetics, the order of Yesterday and Today, message visibility, keyboard,
   input and Send, media playback, both panes and selected contacts. Investigate
   differences in a single platform. A shared defect can affect all three.
4. Trace the change to its source. Fix regressions without replacing the
   reference. Stabilize volatile test data in the disposable fixture. For an
   intentional change copy only the specific reviewed WebP to
   `scripts/visual-expect/approved/SIZE/PLATFORM/NAME.webp`. Verify the expected
   path, resolution and diff. Record the run, scenarios and reason in the commit.
   Never import the entire current directory. Resolve ambiguity independently using
   history, current behavior and corresponding screens. Fix issues you find. Do not approve stale results against newer UI.
5. Integrate main and push directly. Confirm a fresh full CI run passes and the
   deployment verifies the exact revision. Diagnostic actions and TestFlight
   updates do not grant VM deployment approval.

## Reference format

The initial inventory comes from the [paired review](https://github.com/yoav-zibin/course/actions/runs/50507034262),
[recovery and store review](https://github.com/yoav-zibin/course/actions/runs/50512584582)
and [chat walkthrough](https://github.com/yoav-zibin/course/actions/runs/50500760285)
with [verified landscape orientation](https://github.com/yoav-zibin/course/actions/runs/50503057619).
Keys follow the scenario action sequence or named chat stage, independent of
capture order. The reference is a lossless WebP after downsampling to logical
pixels. The WebKit keyboard reduces the viewport. Native system clocks and
radio icons are excluded. A difference over eight levels in any RGB channel
at even one logical pixel requires review.

## Agent handoff

The VM runs `scripts/check-ci-health.py --visual-review` every five minutes
under the same repair lock as general CI maintenance. Install both that script
and `scripts/visual_reviews.py` together. The reviewer has authority to fix bugs,
resolve design questions, and update individually inspected references without
asking for approval. Preserve all checks. Never accept a change just to clear CI.

The monitor queues post-release warnings, historical Visual expectations failures
and failed scheduled website and chat audits. Each workflow keeps its own checkout, private progress journal,
queue and verification history under `STATE/reviews/<workflow>/`. The monitor
rotates between ready queues, running one Codex worker at a time. Record each
decision in progress.md as you go. Interrupted work resumes from the session
when available, otherwise from the checkout and journal. Keep large downloads
outside Git. The worker returns bugs, fixes, remaining work and the pushed
revision. Use `continue` for a partial batch, `recheck` for more evidence, or
`verify` once nothing is outstanding. Let the monitor start and track verification.

A clean worker exit alone cannot close a review. For post-release checks the
monitor checks the Visual expectations job at the pushed revision or a successor
that includes it. For daily audits it dispatches a full run with a unique
verification ID and tracks it to completion. A failed follow-up joins the same
queue. Even a passing run leaves the review open if new failures arrived or the
worker still had outstanding items. Independent diagnostics stay separate.
Read `STATE/reviews/summary.md` for current findings and the past day's resolutions.
The per-workflow queue.json retains the run attempts and verification history.
Keep this state private. Never edit the queue or receipts to dismiss a failure.

## iOS keyboard suggestions

QuickType can offer “To” or “This” or leave the two suggested completions
empty for the same typed draft. Only exact, visually reviewed crops of these
OS suggestions in `ios-predictions/SIZE` are interchangeable. The iPhone and
landscape iPad quote either “T” or “reply” inside those crops. Runs
50574537675 and 50572237709 showed “reply”, “really” and “remember” for the same complete
draft. The landscape crop includes the complete word “remember” and the
system Undo icon, which dimmed together with the change of suggestions in
50572237709. Run 50577524078 returned to the lit icon with “To”. Only
the exact reviewed combinations match. The draft, composer, Send button,
keyboard edges and keys are compared
normally. A new suggestion image fails the check and needs inspection.
Keep the unmodified full screenshot in the report. Never add alternative
expectations for application content.

Run 50610806325 showed the iPhone combination “reply”, “replace” and
“replaced”. Only those suggestion glyphs changed in the full frame.

Run 50658924325 showed pending suggestions on the portrait iPad. The
quoted “T” remained visible while “The” and “To” were absent. All 279
changed pixels were inside the existing 240 × 28 suggestion crop. The
draft, Send button, keys and message history were unchanged.

The initial reviewed crops come from runs 50528548871 (pending suggestions
on phone and landscape), 50528410808 (“To” on phone and tablet, “This” in
landscape) and 50533481390 attempt 1 (“This” on tablet, “To” in landscape). Run 50542176810 also showed “This” on the phone.
