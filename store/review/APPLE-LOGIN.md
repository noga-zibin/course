# Sign in with Apple

## Production status on December 16, 2026

Muse confirmed the primary App ID `fun.buildplay.sample` and grouped **BuildPlay Web Login** (`fun.buildplay.login`) with it. Both `buildplay.fun` and `www.buildplay.fun` are registered. The callback is exactly `https://buildplay.fun/auth/oauth/apple/callback`. The dedicated login key is active. Preserve the existing IDs, key, sharing extension, push, app groups and associated domains.

Muse rehearsed locally, then configured production using the [reload procedure](../../README.md#production-configuration-changes). The public auth config lists Apple by name. On the production website Muse verified guest access, explicit linking with Hide My Email, session persistence, backing out of authorization, repeat login after logout, deletion scheduling and undo. Other login choices remained visible. The publisher’s other providers still need a full regression check.

## Verification record

The publisher confirmed mobile login, account merging and email delivery on December 17, 2026 ET. See the [build verification record](RELEASE.md#publisher-verification) for the outstanding production build check.

- [x] Permanent deletion and Apple grant revocation verified December 17, 2026 around 12:35 PM ET using counts and statuses only: the deletion worker's revocation request was accepted, and a read-only production check found no account-deletion jobs, no users with deletion pending, and no Apple-linked users remaining. Retry behavior after failed revocation has only been reviewed in code.
- [ ] Confirm the main signed IPA contains `com.apple.developer.applesignin` and verify TestFlight processing. Test the [public candidate in the release checklist](RELEASE.md#stop-before-submission-until-these-items-are-resolved) on a signed device. Record the version and build number used for verification.
- [x] The publisher confirmed mobile sign-in testing. For the production build, check the one-time ticket return, cancellation, repeat login, relaunch and other sign-in methods.
- [x] The publisher confirmed the account merge check. Keep account details private.
- [x] On December 17, 2026, a separate active account used Sign in with Apple and Hide My Email. Apple forwarded a test message and a real production login code through the [Resend outbox](../../docs/outbound-mail.md). iCloud recorded SPF, DKIM and DMARC passes for the original message, with DKIM and DMARC aligned to `buildplay.fun`. Gmail authenticated Apple's forwarded copy. The direct login code reached the inbox.
- [ ] Verify inbox placement of relayed codes with a second consenting tester. On December 17, Gmail put all six relayed codes in one tester's Spam folder, while two ordinary notices sent through the same relay reached Inbox. Removing Reply-To, using a link-free code, adding HTML and explaining Hide My Email did not resolve placement. Check the final mailbox before recording an inbox pass. The sign-in screen now points relay users to the forwarding mailbox and its spam folder.

## Configuration recovery

Keep the existing private VM files `~/.config/buildplay-mobile-ci-handoff/apple-login.p8` and `apple-login-grant.key` in that directory with mode 0600. Preserve the grant encryption key across signing key rotations. Keep secrets out of Git, logs, chat and app bundles. Preserve other providers when restoring the private `auth.oauth.apple` configuration. Consult [Apple’s web setup](https://developer.apple.com/help/account/capabilities/configure-sign-in-with-apple-for-the-web/) before changing identifiers or callbacks.
