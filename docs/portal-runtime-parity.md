# Portal runtime comparison — November 19, 2026

The checked pages and games are mostly equivalent across Chromium, the actual
Android APK in an emulator, and the actual iOS app in Simulator. All 45 complete
saved-game positions matched the common expected positions, including rule state,
move history, player turns, game version and seed. Actual screenshots were also
reviewed side by side.

This is a comparison of application source
`600e8e35ab3d7338055e4f28eaa3d165be4bdba2`, the revision selected when the audit
started. It does not establish parity for later commits or physical devices.

The current [match contract](match-kinds.md) also replaces permanent device-only
practice with private cloud-saved computer/pass-and-play matches. This historical
audit does not verify the later cloud synchronization or kind migration.

The current portal has since removed the footer, Preferences screen and
On this device navigation tab, and moved Privacy into the account dialog.
The coverage and findings below describe the pinned audit revision, including
its retired screens. These UI changes have not been rechecked on native devices
as part of this report.

## Current scope

The shared parity fixture now uses only the offline starter. It checks saved
positions, turns and restart behavior across platforms. Use the separate
synthetic SVG fixture for layout checks. Historical counts above describe
the earlier run and do not apply to today's fixture.
