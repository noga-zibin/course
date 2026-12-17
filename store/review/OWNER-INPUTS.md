# Decisions for the publisher

Record the answers in the private launch record or store consoles. Keep identity documents, phone numbers, passwords, one-time codes and private diagnostics out of Git.

| Needed from the owner | Suggested starting point | Evidence to retain |
|---|---|---|
| Regional eligibility | Document exclusions separately for each store | Availability, rights, licenses, trader status, developer verification, agreements and tax details |
| Legal identity | Confirm seller and legal contact details in both consoles | Rights/licensing record for the catalog, call portraits, icon, text and music |
| Age, safety and commerce | Review all available titles, creator access, chats, token economy and purchase paths | Completed ratings, effective age restrictions, moderation ownership, safety contacts and incident response |
| Privacy | Confirm the actual data inventory and consent flows with the release operator | Dated policy, SDK review, deletion results and final disclosure exports |
| Reviewer access | One shared demo player per store. Test with a guest on a second device. | Working, reusable sign-in instructions and a named person reachable during review |
| Build selection | Public iOS channel and production-signed Android package | Source revisions, archive and bundle identifiers, version numbers, device rehearsal and console diagnostics |
| Release timing | Release iOS 2.0.0 automatically after Apple approval, independently of Google Play | Verify submission conditions and support coverage before sending to Apple |

## Decisions recorded

- Muse may publish [Apple App Privacy](APPLE-PRIVACY.md#publication-authorization) after verification. Escalate material discrepancies first. The publisher separately [authorized Muse to submit iOS 2.0.0](RELEASE.md#apple-submission-authorization) once all checks pass. Escalate any unresolved issue before submission.

- On December 16, 2026, the publisher approved Apple’s standard end-user license agreement for all App Store territories. Keep BuildPlay’s existing Terms of Service for platform use.

- The publisher approved the Apple review contact. Muse will enter the details privately using the [release checklist](RELEASE.md). Keep them out of public listings and Git.

- Each store has a dedicated review player with a one-time grant of 1,000 tokens. The private review address serves as the entire login credential. Enter only the matching address in each store’s private review fields. Keep the address out of public listings, logs and Git. Use synthetic content. Reviewers share account history. Verify sign-in, balance, calls, free matches and the builder before submission.

- Gameplay and social features remain available without sharing with OpenAI. Ask before sharing Build conversations and attachments. Remember approval for future conversations and replies per account on this device until the player withdraws it in Account. Ask separately for every manual bug report and let players review the draft and omit the screenshot. Ask about automatic reports only at the first reportable error. Remember either answer per account on this device. Show the setting in Account after that decision. Withdrawal deletes pending automatic reports for that account on the device.

- Contact discovery is optional. Explain the upload before requesting access. Preselect all available contacts for matching only. Show the count and allow clearing or changing the selection before the user confirms the upload. Require a separate individual action for invitations. Allow deletion of imported contacts at any time. Disclose Contacts in both store forms and verify the signed apps against the [privacy worksheet](PRIVACY.md).

- The publisher approved retaining the full catalog subject to final rights review. Use distinct public titles and keep former names as hidden search aliases. Require original artwork, code and written instructions for future games. Investigate rights complaints promptly and disable affected games when necessary. Withhold games with unresolved rights concerns from store distribution. On December 16, 2026 the publisher approved a private audit and similar changes throughout the catalog. Replace third-party branding and distinctive story elements with original names, writing and artwork, including localized instructions and board labels. Preserve gameplay, search aliases and required credits. Verify each update against the live package. Retain games with sufficient evidence of independent creation. Bring each questionable game to the publisher before excluding it. Hold release while unresolved cases remain accessible. Keep individual evidence and decisions outside Git.
- The publisher approved **© 2026 Yoav Zibin** for the BuildPlay app on both platforms. Enter `2026 Yoav Zibin` in App Store Connect. Review catalog and media rights separately.
- Distribute worldwide wherever eligible on both stores. Exclude territories with unresolved licensing, regulatory, game content, token or other requirements until cleared.
- Offer free downloads on both stores. Launch without new subscriptions or paid features. Keep the current token economy, stakes, rewards and cosmetics unchanged. BuildPlay tokens have no monetary value. You cannot buy them with money or exchange them for money, physical prizes or anything else of real-world value. The publisher approved disclosing the token ledger under Purchase history in Google Play Data safety. Verify store eligibility separately before submission.
- Position BuildPlay as a **Social gaming platform with AI creation**. Use Games on Apple with Board and Strategy as subcategories. On Google Play, select Game and the Board category.
- Use **BuildPlay: Make & Play Games** for both en-US store listings and **Create with AI, play together** for the Apple subtitle and Google Play short description. Both en-US drafts were verified in the consoles on December 16, 2026.

- Keep the existing iOS app record and permanent bundle identifier `fun.buildplay.sample`.
- Open player links from both `buildplay.fun` and `www.buildplay.fun` in the installed app, including public information and account deletion instructions. Leave authentication callbacks, APIs, verification and administration on the server. Before release, test both domains from Messages with the app closed and open, signed out and signed in, on a signed iPhone and a Play-installed Android phone. Check Privacy offline, follow a game directory link, and verify the browser fallback with the app removed.
- The publisher monitors admin@buildplay.fun for support, abuse and child safety concerns.
- Keep existing sign-in choices and enable [Sign in with Apple](APPLE-LOGIN.md) using a dedicated login key.
- Retain the games catalog and token mechanics. Launch both native apps for adults 18 and over. On Apple, use the higher rating override where needed and available. On Google Play, select only 18 and over and enable Restrict Minor Access. Answer both age questionnaires from the complete accessible content and enforce any necessary age or country restrictions. An audience choice alone does not clear game rights or token stakes.
- Lead with **Build. Play. Fun.** Show the agent conversation, then playing with friends over voice or video.

## Handling reports

Check the monitored inbox and delivery failures daily. Prioritize child safety and imminent threats immediately. Review only the minimum necessary records. Never request harmful media. Record the decision privately, take appropriate action, and follow applicable escalation and reporting obligations. Establish backup coverage and test with a harmless report before opening distribution. Publish any approved policy changes on the [community rules](https://buildplay.fun/terms) and [child safety](https://buildplay.fun/child-safety) pages.
