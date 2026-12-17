# Apple App Privacy draft for Muse

Open BuildPlay in App Store Connect and verify bundle ID `fun.buildplay.sample`. Open **App Privacy** and compare the existing answers with this draft. Save edits as a draft until the checks below pass. Put [the reviewer explanation](apple-notes.txt) in App Review Information on the version page. The privacy label covers data types and purposes. The notes and [public policy](https://buildplay.fun/privacy) name the providers.

App Store Connect confirmed **https://buildplay.fun/privacy** for en-US on December 16, 2026. The questionnaire still needs verification in the signed-in console. Answer **Yes** to collection. Include guests and data retained by partners. For each type below, select **App Functionality** and **Linked to the User**. Account, guest and device identifiers can connect these records to a user. Add the purposes listed in the last column where indicated.

| Apple data types | What BuildPlay retains | Additional purposes |
|---|---|---|
| Name, Email Address, Phone Number | Profile and selected login methods | None |
| Contacts | Selected phone or Google contacts and social connections | None |
| Emails or Text Messages | Private and group chat, feedback and builder conversations | None |
| Photos or Videos, Audio Data | Profile images, uploaded media, report screenshots and audio attachments | None |
| Search History | Game search terms in server request logs | None |
| Gameplay Content | Matches, moves and user-created games | None |
| Customer Support, Other User Content | Reports, support requests, game prompts, feedback and other uploaded files | None |
| User ID | Account, guest, sign-in and player identifiers | Analytics and Developer’s Advertising or Marketing for first-party campaign attribution |
| Device ID | Notification tokens and persistent client identifiers | Analytics for visitor measurement where the identifier is used |
| Purchase History | Token credits and spending. Tokens have no monetary value and cannot be bought with or exchanged for money. | None |
| Product Interaction, Other Usage Data | Game activity, invitations, call events, campaign visits and conversions | Analytics and Developer’s Advertising or Marketing for campaign measurement |
| Crash Data, Performance Data, Other Diagnostic Data | Consented errors, API timings, device and debugging details | Analytics for diagnosing failures |

**Tracking** — Proposed answer is No for each type. Before saving that answer, confirm that neither BuildPlay nor its partners link app data with other companies’ data for targeted advertising or ad measurement, or provide it to data brokers. First-party campaign reporting and sending a prompt to OpenAI do not establish tracking by themselves.

**Retention checks** — The [client](../../frontends/portal/src/core/index.ts) sends game searches as `q`. The [server](../../observability.py) includes this parameter in API logs and can associate it with the requester. Include Search History while this logging is active. Check call and relay logs separately. Live calls are unrecorded. Audio Data and Photos or Videos above cover stored uploads. Check for additional types or purposes in the signed archive, production SDK settings and partner terms before publication.

**Permission checks** — Follow [the provider and consent worksheet](PRIVACY.md). Include retained inputs and reports even when the player opts in or Google allows a sharing exception. Recheck the public notice, the signed iOS consent prompts and the App Privacy preview together. Return any mismatches for review.

## Publication authorization

On December 16, 2026, the publisher authorized Muse to publish **App Privacy only** once the preview matches production behavior, the signed iOS build, partner practices and the public policy. If evidence is missing, keep the draft. Escalate material discrepancies to the publisher before publication.

After publishing, reopen App Privacy and verify the published answers. Record the date and outcome in the release checklist. Keep private evidence outside Git. Complete the remaining [Apple submission checks](RELEASE.md#apple-submission-authorization) before submitting the app for review.

See [Apple’s data type, purpose and tracking definitions](https://developer.apple.com/app-store/app-privacy-details/) and [App Review Guideline 5.1.2](https://developer.apple.com/app-store/review/guidelines/#data-use-and-sharing).
