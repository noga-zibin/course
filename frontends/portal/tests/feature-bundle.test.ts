import {test} from 'node:test';
import assert from 'node:assert/strict';
import {
  authFromHandoffMessage,
  authFromStorageValue,
  configuredOAuthProviders,
  oauthStartUrl,
  storePurchaseBody,
  validAuthResponse,
} from '../src/core/feature-bundle';

test('OAuth provider buttons come only from the auth config, in registry order', () => {
  assert.deepEqual(configuredOAuthProviders(null), []);
  assert.deepEqual(configuredOAuthProviders({}), []);
  assert.deepEqual(configuredOAuthProviders({oauth_providers: []}), []);
  assert.deepEqual(
    configuredOAuthProviders({oauth_providers: ['github', 'instagram', 'unknown-provider']}),
    [
      {name: 'instagram', label: 'Instagram'},
      {name: 'github', label: 'GitHub'},
    ],
  );
  assert.equal(
    oauthStartUrl('https://buildplay.example', 'github'),
    'https://buildplay.example/auth/oauth/github/start',
  );
});

test('auth handoff accepts only buildplay-auth messages from the portal origin', () => {
  const auth = {user_id: 'alice', password: 'synthetic-secret', linked_accounts: []};
  assert.equal(authFromHandoffMessage({type: 'buildplay-auth', auth}, 'https://buildplay.example', 'https://buildplay.example'), auth);
  assert.equal(authFromHandoffMessage({type: 'buildplay-auth', auth}, 'https://evil.example', 'https://buildplay.example'), null);
  assert.equal(authFromHandoffMessage({type: 'something-else', auth}, 'https://buildplay.example', 'https://buildplay.example'), null);
  assert.equal(authFromHandoffMessage({type: 'buildplay-auth', auth: {user_id: 'alice'}}, 'https://buildplay.example', 'https://buildplay.example'), null);
  assert.equal(authFromHandoffMessage(null, 'https://buildplay.example', 'https://buildplay.example'), null);
});

test('stored auth responses parse defensively', () => {
  const auth = {user_id: 'bob', password: 'synthetic-secret'};
  assert.deepEqual(authFromStorageValue(JSON.stringify(auth)), auth);
  assert.equal(authFromStorageValue(null), null);
  assert.equal(authFromStorageValue('not json'), null);
  assert.equal(authFromStorageValue(JSON.stringify({user_id: 'bob'})), null);
  assert.equal(validAuthResponse({id: 'carol', password: 'synthetic-secret'})?.id, 'carol');
  assert.equal(validAuthResponse({user_id: '', password: 'x'}), null);
});

test('store purchases carry the item and an idempotency key', () => {
  assert.deepEqual(storePurchaseBody('avatar-1', 'key-1'), {item_id: 'avatar-1', idempotency_key: 'key-1'});
});
