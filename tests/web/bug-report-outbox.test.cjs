const assert = require('node:assert/strict');
const {test} = require('node:test');
const {classifyHttpFailure, createOutbox} = require('../../static/shared/bug-report-outbox.js');

const body = {text: 'The report must reach the server', screenshot: null};
const quotaError = () => new DOMException('Storage is full', 'QuotaExceededError');

function fixture({online = true, writeError = null} = {}) {
  const entries = new Map();
  let locked = false;
  let nextId = 0;
  const storage = {
    async keys() { return [...entries.keys()]; },
    async getItem(key) { return entries.get(key); },
    async setItem(key, value) {
      assert.ok(locked);
      if (writeError) throw writeError;
      entries.set(key, value);
    },
    async removeItem(key) { entries.delete(key); },
  };
  const outbox = createOutbox(storage, async run => {
    assert.ok(!locked);
    locked = true;
    try { return await run(); }
    finally { locked = false; }
  }, () => ++nextId === 1 ? 'report-key' : `report-key-${nextId}`, () => online);
  return {outbox, entries, isLocked: () => locked, goOnline: () => { online = true; }};
}

test('automatic HTTP evidence survives compaction with empty or incomplete request history', async () => {
  const {outbox} = fixture();
  const cases = [
    {history: [], label: 'matches', expected: 'matches'},
    {history: [{status: 0, path: '/private-id'}, {status: null}], label: '/private-id', expected: 'unknown'},
  ];
  for (const {history, label, expected} of cases) {
    const sent = await outbox.submit('account', {automatic: true, diagnostics: {
      automatic_error: {
        kind: 'http_error',
        message: 'redacted',
        httpFailure: {method: 'POST', status: 403, operation: label, url: 'https://example.test/private-id'},
      },
      logs: [{message: 'private-id'}],
      apiCalls: history,
    }}, async report => report, {ask: async () => true, current: () => true});
    assert.deepEqual(sent.diagnostics.automatic_error, {
      kind: 'http_error', message: 'HTTP 403 POST', stack: '', method: 'POST', status: 403, operation: expected,
    });
    assert.deepEqual(sent.diagnostics.apiCalls.map(call => call.status), history.map(() => null));
    assert.doesNotMatch(JSON.stringify(sent), /private-id/);
  }
});

test('automatic invite acceptance evidence keeps only an allowlisted response class', async () => {
  const {outbox} = fixture();
  for (const [operation, status, responseClass, expected] of [
    ['invite_accept', 409, 'malformed', 'malformed'],
    ['invite_accept', 409, 'https://example.test/invites/private-code', undefined],
    ['invite_accept', 409, {detail: 'private-body'}, undefined],
    ['invite_accept', 403, 'malformed', undefined],
    ['invite_revoke', 409, 'malformed', undefined],
  ]) {
    const sent = await outbox.submit('account', {automatic: true, diagnostics: {
      automatic_error: {
        kind: 'http_error', message: 'HTTP 409 POST',
        httpFailure: {method: 'POST', status, operation, inviteAcceptResponseClass: responseClass,
          requestId: '0123456789abcdef', detail: 'private-body'},
      },
    }}, async report => report, {ask: async () => true, current: () => true});
    assert.equal(sent.diagnostics.automatic_error.inviteAcceptResponseClass, expected);
    assert.equal(sent.diagnostics.automatic_error.requestId, status === 409 ? '0123456789abcdef' : undefined);
    assert.doesNotMatch(JSON.stringify(sent), /example\.test|private-code|private-body/);
  }
});

test('GET conflict reports keep only an allowlisted operation and safe correlation ID', async () => {
  const {outbox} = fixture();
  const id = '0123456789abcdef';
  for (const [path, requestId, operation, expectedId] of [
    ['/v2/builder/games', id, 'game_catalog', id],
    ['/v2/match-rows', id, 'matches', id],
    ['/v2/matches/private-match/history', id, 'matches', id],
    ['/matches/random-opponent/bracket', id, 'matches', id],
    ['/v2/users/me/invites', id, 'invites', id],
    ['/users/me/recent-games', id, 'game_library', id],
    ['/v2/users/me/recent-games', id, 'game_library', id],
    ['/v2/users/me/recent-games/private-route', id, 'unknown', undefined],
    ['/users/me/saved-games', id, 'game_library', id],
    ['/v2/users/me/saved-games', id, 'game_library', id],
    ['/v2/users/me/referred-users', 'private-header', 'account', undefined],
    ['/v2/matches/private-match/private-route', id, 'unknown', undefined],
  ]) {
    const sent = await outbox.submit('account', {automatic: true, diagnostics: {
      automatic_error: {
        kind: 'http_error', message: `HTTP 409 GET ${path}?q=private-query`,
        httpFailure: {...classifyHttpFailure('GET', path, 409, {requestId}), detail: 'private-body'},
      },
    }}, async report => report, {ask: async () => true, current: () => true});
    assert.deepEqual(sent.diagnostics.automatic_error, {
      kind: 'http_error', message: 'HTTP 409 GET', stack: '', method: 'GET', status: 409, operation,
      ...(expectedId ? {requestId: expectedId} : {}),
    });
    assert.doesNotMatch(JSON.stringify(sent), /private-|\/v2\/|\/matches\/|\/users\//);
  }
});

test('full storage sends an online bug report directly with its submission key', async () => {
  const {outbox, entries, isLocked} = fixture({writeError: quotaError()});
  let sends = 0;
  const receipt = {id: 'received', status: 'open'};
  const submitted = await outbox.submit('account', body, async (sent, key) => {
    assert.deepEqual(sent, body);
    assert.equal(key, 'report-key');
    assert.equal(isLocked(), false);
    ++sends;
    return receipt;
  });
  assert.equal(submitted, receipt);
  assert.equal(sends, 1);
  assert.equal(entries.size, 0);
});

test('an unsaved report rejects if it cannot be sent', async () => {
  const offline = fixture({online: false, writeError: quotaError()});
  await assert.rejects(offline.outbox.submit('account', body, () => assert.fail('Offline network request')), /Reconnect/);
  const online = fixture({writeError: quotaError()});
  await assert.rejects(online.outbox.submit('account', body, async () => {
    throw new Error('Connection lost');
  }), /Connection lost/);
});

test('an offline report is still queued if the durable write succeeds', async () => {
  const {outbox, entries} = fixture({online: false});
  const result = await outbox.submit('account', body, () => assert.fail('Offline network request'));
  assert.equal(result, null);
  assert.deepEqual(JSON.parse(entries.get('buildplay.bug-report.v1.manual.report-key')),
    {id: 'report-key', scope: 'account', body});
});

test('one queue holds at most five reports across accounts and report types', async () => {
  const {outbox, entries, goOnline} = fixture({online: false});
  const noSend = () => assert.fail('Offline network request');
  for (let n = 0; n < 5; n++) {
    await outbox.submit(n % 2 ? 'account' : 'visitor', body, noSend);
  }
  await assert.rejects(outbox.submit('another account', body, noSend), /queue is full/);
  goOnline();
  const receipt = {id: 'delivered', status: 'open'};
  assert.equal(await outbox.submit('another account', body, async () => receipt), receipt);
  assert.equal(entries.size, 5);
});

test('reconnecting after sign-in drains reports using their original scope', async () => {
  const {outbox, entries, goOnline} = fixture({online: false});
  const noSend = () => assert.fail('Offline network request');
  await outbox.submit('visitor', body, noSend);
  await outbox.submit('previous account', body, noSend);
  await outbox.submit('unavailable account', body, noSend);
  await outbox.submit('current account', body, noSend);
  goOnline();
  const sends = [];
  await outbox.flush(scope => {
    if (scope === 'unavailable account') return undefined;
    return async (sent, key) => {
      sends.push([scope, key]);
      assert.deepEqual(sent, body);
      if (scope === 'current account') throw new Error('Connection lost');
      return {id: key, status: 'open'};
    };
  }, true);
  assert.deepEqual(sends, [
    ['visitor', 'report-key'],
    ['previous account', 'report-key-2'],
    ['current account', 'report-key-4'],
  ]);
  assert.deepEqual([...entries.values()].map(raw => JSON.parse(raw).scope),
    ['unavailable account', 'current account']);
});

const automatic = {
  text: 'secret', automatic: true, screenshot: 'secret',
  diagnostics: {
    automatic_error: {kind: 'script_error', message: 'secret', stack: 'TypeError: secret\n at /secret.js:15:8'},
    logs: ['secret'], events: ['secret'], apiCalls: [{url: '/secret', status: 500}],
  },
};
const review = {ask: async () => true, current: () => true};
const unexpected = () => assert.fail('Unexpected request');

test('a queued game report keeps its original bundle and only an allowed stage', async t => {
  const {outbox, goOnline} = fixture({online: false});
  const previous = 'a'.repeat(32);
  let bundle = previous;
  const before = globalThis.document;
  globalThis.document = {querySelector: () => ({getAttribute: () => `/static/app/_expo/static/js/web/index-${bundle}.js`})};
  t.after(() => { if (before === undefined) delete globalThis.document; else globalThis.document = before; });
  const report = stage => ({...automatic, diagnostics: {
    ...automatic.diagnostics,
    context: {platform: 'web', matchId: 'private-match', accountId: 'private-account'},
    automatic_error: {
      kind: 'game_error', gameFailureStage: stage, message: 'private-error',
      stack: 'TypeError: private-error\n at https://example.test/private-url:15:8',
    },
  }});
  await outbox.submit('a', report('scene_preparation'), unexpected, review);
  await outbox.submit('a', report('private-invalid-stage'), unexpected, review);
  await outbox.submit('a', report(undefined), unexpected, review);
  bundle = 'b'.repeat(32);
  goOnline();
  const sent = [];
  await outbox.flush(() => async report => { sent.push(report); });
  assert.deepEqual(sent.map(report => report.diagnostics.context.portalBundle), [previous, previous, previous]);
  assert.deepEqual(sent.map(report => report.diagnostics.automatic_error.gameFailureStage),
    ['scene_preparation', undefined, undefined]);
  assert.ok(sent.every(report => report.diagnostics.automatic_error.stack === '15:8'));
  assert.doesNotMatch(JSON.stringify(sent), /private-|example\.test/);
});

test('concurrent errors wait in memory for one decision and remember a refusal', async () => {
  const {outbox, entries} = fixture();
  let answer, asks = 0;
  const pending = new Promise(resolve => { answer = resolve; });
  const submit = () => outbox.submit('a', automatic, unexpected, {
    ...review, telemetry: unexpected, ask: () => { asks++; return pending; },
  });
  const reports = [submit(), submit()];
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(entries.size, 0);
  assert.equal(asks, 1);
  answer(false);
  await Promise.all(reports);
  await submit();
  assert.equal(asks, 1);
  assert.deepEqual([...entries.values()], ['deny']);
  assert.equal(await outbox.decision('b'), null);
});

test('withdrawal removes only this account’s automatic reports before reconnection', async () => {
  const {outbox, entries, goOnline} = fixture({online: false});
  await outbox.submit('a', automatic, unexpected, review);
  await outbox.submit('a', body, unexpected);
  await outbox.submit('b', automatic, unexpected, review);
  assert.ok(!JSON.stringify([...entries.values()]).includes('secret'));
  await outbox.setDecision('a', false);
  await outbox.setDecision('a', true);
  goOnline();
  const sent = [];
  await outbox.flush(scope => async report => { sent.push([scope, report]); });
  assert.deepEqual(sent[0], ['a', body]);
  assert.equal(sent.length, 2);
  assert.equal(sent[1][0], 'b');
  assert.deepEqual(sent[1][1].diagnostics.automatic_error,
    {kind: 'script_error', message: 'TypeError', stack: '15:8'});
});

test('reports cannot use a replacement grant, an abandoned prompt or an unsaved choice', async () => {
  const {outbox, entries, goOnline} = fixture({online: false});
  let active = true;
  await outbox.submit('a', automatic, unexpected, {
    ask: async () => { active = false; return true; }, current: () => active, telemetry: unexpected,
  });
  assert.equal(entries.size, 0);
  await outbox.submit('a', automatic, unexpected, review);
  await outbox.setDecision('a', true);
  goOnline();
  await outbox.flush(unexpected);
  assert.equal(entries.size, 1);
  const full = fixture({writeError: quotaError()});
  await assert.rejects(full.outbox.submit('a', automatic, unexpected, {...review, telemetry: unexpected}), /full/);
});

test('noise is filtered before consent, storage and telemetry, including old queued reports', async () => {
  const {outbox, entries} = fixture();
  const errors = [
    ...[408,502,503,504].map(status => ({kind:'http_error',message:'HTTP '+status+' GET /health'})),
    {kind:'script_error',message:'Script error. (/:0:0)',stack:'0:0'},
    {kind:'script_error',message:'script_error',stack:''},
    {kind:'unhandled_rejection',message:'Failed to fetch'},
  ];
  for (const error of errors) {
    const report = {...automatic, diagnostics:{automatic_error:error}};
    await outbox.submit('a',report,unexpected,{...review,ask:unexpected,telemetry:unexpected});
  }
  assert.equal(entries.size,0);
  const grant = await outbox.setDecision('a',true);
  errors.forEach((error,index) => entries.set('buildplay.bug-report.v1.auto.'+index,JSON.stringify({
    grant,scope:'a',body:{automatic:true,diagnostics:{automatic_error:error}},
  })));
  await outbox.flush(unexpected);
  assert.deepEqual([...entries.values()],[grant]);
  const sent = [];
  await outbox.submit('a',{...automatic,diagnostics:{automatic_error:{
    kind:'script_error',message:'Script error.',stack:'0:0\n at render (private.js:12:7)',
  }}}, async report => sent.push(report),review);
  assert.deepEqual(sent[0].diagnostics.automatic_error,{kind:'script_error',message:'script_error',stack:'12:7'});
  await outbox.submit('a',{...body,diagnostics:{automatic_error:errors[0]}}, async report => sent.push(report));
  assert.equal(sent.length,2);
});

test('another device revoking and re-enabling automatic reports invalidates queued evidence', async () => {
  const {outbox, entries, goOnline} = fixture({online:false});
  let automaticChoice = 'allow:first';
  const send = Object.assign(async () => unexpected(), {
    consents: {read:async () => ({automatic:automaticChoice})},
  });
  await outbox.submit('a', automatic, send, {...review, ask:unexpected});
  assert.equal(entries.size, 1);
  automaticChoice = 'allow:second';
  goOnline();
  await outbox.flush(() => send);
  assert.equal(entries.size, 0);
  automaticChoice = 'deny';
  await outbox.submit('a', automatic, send, {...review, ask:unexpected, telemetry:unexpected});
  assert.equal(entries.size, 0);
});
