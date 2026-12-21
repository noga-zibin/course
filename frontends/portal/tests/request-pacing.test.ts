import {test} from 'node:test';
import assert from 'node:assert/strict';
import {enablePacing, pacedFetch} from '../src/core/request-pacing';

test('sends first immediately, batches compatible reads, separates accounts and writes', async () => {
  const calls: {url: string; time: number}[] = [];
  const fetcher: typeof fetch = async input => {
    calls.push({url: String(input), time: performance.now()});
    return new Response(String(input).includes('/batch?') ?
      '[{"status":200,"body":1},{"status":404,"body":2}]' : '3');
  };
  const base = 'https://local.test';
  enablePacing(fetcher, base);
  const read = (path: string, account = 'a', method = 'GET') => pacedFetch(fetcher, base, path, {
    method, headers: {'X-User-Id': account}, signal: new AbortController().signal,
  });
  const result = Promise.all([read('/games'), read('/matches'), read('/users/me'), read('/users/me', 'b'), read('/matches','b','POST')]);
  assert.equal(calls.length, 1);
  const responses = await result;
  assert.equal(calls.length, 4);
  for (let i = 1; i < calls.length; i++) assert.ok(calls[i].time - calls[i-1].time >= 99);
  assert.deepEqual(JSON.parse(new URL(calls[1].url).searchParams.get('requests')!), ['/matches', '/users/me']);
  assert.deepEqual(await Promise.all(responses.map(r => r.json())), [3, 1, 2, 3, 3]);
  assert.equal(responses[2].status, 404);
});
