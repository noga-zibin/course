# Sign in with Apple activation

BuildPlay uses the existing OAuth provider registry, Apple’s hosted authorization page and a system browser authentication session on mobile. The new provider stays hidden until configured. Existing Google, GitHub, Discord, email, phone and guest access remain available. No production key has been added.

## Account holder or administrator

1. In Apple Developer, confirm the existing app identifier `fun.buildplay.sample` and its team. Enable Sign in with Apple on the primary app. Review provisioning changes and group the website with that app. Create or select the associated Services ID, verify `buildplay.fun`, and register exactly `https://buildplay.fun/auth/oauth/apple/callback`. Configure private relay senders for BuildPlay mail. Follow [Apple’s configuration guide](https://developer.apple.com/documentation/signinwithapple/configuring-your-environment-for-sign-in-with-apple) and [web setup](https://developer.apple.com/help/account/capabilities/configure-sign-in-with-apple-for-the-web/).
2. Create a dedicated Sign in with Apple key for that primary app, or identify an existing one. Store it in private credential storage. Keep its contents out of Git, support messages, screenshots and CI logs. The distribution, push and App Store Connect keys serve different purposes.
3. Review [Apple’s deletion requirements](https://developer.apple.com/support/offering-account-deletion-in-your-app/). The current provider flow exchanges a code and keeps the linked identity. It does not retain a revocation token. Before activating, implement and verify Apple grant revocation at permanent deletion, including merged accounts and the 24-hour undo window. Review the user-facing data disclosure and [Sign in with Apple button design](https://developer.apple.com/design/human-interface-guidelines/sign-in-with-apple).

## Private configuration and rehearsal

In the server's private `auth.oauth.apple` section, set `client_id` to the Services ID, `redirect_uri` to the HTTPS callback above, and supply `team_id`, `key_id` and the PEM `private_key` privately. The backend derives a short-lived client secret. Set the group together. Do not expose a partially configured provider. Use the [staged reload instructions](../../README.md#production-configuration-changes) on production after staging succeeds.

Check that only the provider name appears in the public auth config. Exercise first authorization, Hide My Email, repeat sign-in, cancellation, relaunch, signed-in linking after explicit confirmation and deletion with a disposable account. Confirm the mobile app receives the account and never displays the provider subject as a player name. Verify native callbacks on devices with the production app installed. Test the other providers as well. The hosted flow and automatic account linking need final device and review checks before any compliance claim.
