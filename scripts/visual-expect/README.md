# Reviewing screenshot expectations

A main push runs the complete paired UI inventory and the real chat walkthrough
on WebKit, iOS and Android. The nine targets use 393 × 852, 820 × 1180 and
1376 × 1032 logical pixels. See the [device list](../paired-visual/README.md).
Each image must match **its own** accepted image. Review for equivalent user
experience across platforms. Fonts, hardware insets, keyboard chrome and native
media players can legitimately differ.

## When CI stops

1. Check the push SHA, job logs and artifact provenance with `gh run view RUN_ID`.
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
   Failed or unverified actions block release even when all pixels match.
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
   Never import the entire current directory. If the change is ambiguous, keep
   the failure and ask the owner. Do not approve stale results against newer UI.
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

The maintenance VM invokes `scripts/check-ci-health.py --visual-review` with its
existing workspace and state directory under the repair lock every five minutes.
The reviewer looks for failed main push runs, including superseded commits,
and checks the Visual expectations job. It dispatches a Codex review with the
run URL and SHA and shares per-attempt receipts with hourly CI maintenance.
Neither the watcher nor the CI comparator can mark an image as approved.
Only a new commit with corrected UI or individually reviewed images and a
successful pipeline can ship. A reviewer outage keeps changed output blocked.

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

The initial reviewed crops come from runs 50528548871 (pending suggestions
on phone and landscape), 50528410808 (“To” on phone and tablet, “This” in
landscape) and 50533481390 attempt 1 (“This” on tablet, “To” in landscape). Run 50542176810 also showed “This” on the phone.
