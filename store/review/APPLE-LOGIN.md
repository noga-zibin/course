# Sign in with Apple

## Production status on December 16, 2026

Muse confirmed the primary App ID `fun.buildplay.sample` and grouped **BuildPlay Web Login** (`fun.buildplay.login`) with it. Both `buildplay.fun` and `www.buildplay.fun` are registered. The callback is exactly `https://buildplay.fun/auth/oauth/apple/callback`. The dedicated login key is active. Preserve the existing IDs, key, sharing extension, push, app groups and associated domains.

Muse rehearsed locally, then configured production using the [reload procedure](../../README.md#production-configuration-changes). The public auth config lists Apple by name. On the production website Muse verified guest access, explicit linking with Hide My Email, session persistence, backing out of authorization, repeat login after logout, deletion scheduling and undo. Other login choices remained visible. The publisher’s other providers still need a full regression check.

## Remaining verification

- [x] Permanent deletion and Apple grant revocation verified December 17, 2026 around 12:35 PM ET using counts and statuses only: the deletion worker's revocation request was accepted, and a read-only production check found no account-deletion jobs, no users with deletion pending, and no Apple-linked users remaining. Retry behavior after failed revocation has only been reviewed in code.
- [ ] Confirm the main signed IPA contains `com.apple.developer.applesignin` and verify TestFlight processing. Test the [public candidate in the release checklist](RELEASE.md#stop-before-submission-until-these-items-are-resolved) on a signed device. Record the version and build number used for verification.
- [ ] On signed iOS and Android devices verify the hosted flow returns to the initiating app via its one-time ticket. Check cancellation, repeat login, relaunch and the other sign-in methods.
- [ ] Exercise linking an already-linked identity using separate disposable players. Verify the merge outcome.
- [x] Hide My Email relay delivery verified December 17, 2026: the registered domain and admin sender passed SPF checks; a separate active account signed in with Apple and Hide My Email (Verified, Apple linked, no deletion pending) and production stored an Apple private relay address for it. With the publisher's approval, the previous Resend SMTP sender configuration was temporarily restored on production, one test email was sent from the registered admin sender to the relay address, SMTP accepted it, and Apple forwarded it to the underlying inbox within about a second (shown from Apple's relay-masked admin address). The Gmail outbox email configuration was then restored, as directed. Note: current code no longer supports an SMTP email provider (legacy SMTP settings are migrated to the Gmail outbox), so restoring that configuration alone does not reroute application mail; a permanent production sender decision (and code support) is still needed before login-code mail to Hide My Email users can use the registered admin sender.

## Configuration recovery

Keep the existing private VM files `~/.config/buildplay-mobile-ci-handoff/apple-login.p8` and `apple-login-grant.key` in that directory with mode 0600. Preserve the grant encryption key across signing key rotations. Keep secrets out of Git, logs, chat and app bundles. Preserve other providers when restoring the private `auth.oauth.apple` configuration. Consult [Apple’s web setup](https://developer.apple.com/help/account/capabilities/configure-sign-in-with-apple-for-the-web/) before changing identifiers or callbacks.
