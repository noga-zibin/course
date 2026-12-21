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

test('synchronous transport work does not shorten the next request interval', async t => {
  t.mock.timers.enable({apis: ['Date', 'setTimeout']});
  t.mock.method(performance, 'now', () => Date.now());
  const calls: string[] = [];
  const base = 'https://local.test';
  let second!: Promise<Response>;
  const fetcher: typeof fetch = async input => {
    calls.push(String(input));
    if (calls.length === 1) {
      second = read('/users/me');
      t.mock.timers.tick(12);
    }
    return new Response('ok');
  };
  const read = (path: string) => pacedFetch(fetcher, base, path, {
    method: 'GET', headers: {}, signal: new AbortController().signal,
  });
  enablePacing(fetcher, base);
  const first = read('/games');
  t.mock.timers.tick(99);
  assert.deepEqual(calls, [base + '/games']);
  t.mock.timers.tick(1);
  assert.deepEqual(calls, [base + '/games', base + '/users/me']);
  await Promise.all([first, second]);
});

test('without pacing, only a refused read gets one retry', async t => {
  t.mock.timers.enable({apis:['setTimeout']});
  let attempts=0;
  const fetcher:typeof fetch=async input=>{
    attempts++;
    const headers:Record<string,string>=String(input).endsWith('/limited')?{}:{'X-BuildPlay-Busy':'1'};
    return new Response(null,{status:429,headers});
  };
  const send=(path:string,method='GET')=>pacedFetch(fetcher,'https://example.test',path,{
    method,headers:{},signal:new AbortController().signal,
  });
  const pending=send('/matches/sample/previous-opponents');
  await Promise.resolve();
  assert.equal(attempts,1);
  t.mock.timers.tick(1250);
  assert.equal((await pending).status,429);
  assert.equal(attempts,2);
  await send('/limited');
  await send('/matches','POST');
  assert.equal(attempts,4);
});

test('reports local queue overflow on the next send without another request', async () => {
  const calls: Headers[] = [];
  const fetcher: typeof fetch = async (_input, options) => {
    calls.push(new Headers(options?.headers));
    return new Response('ok');
  };
  const base = 'https://queue.test';
  enablePacing(fetcher, base);
  const controller = new AbortController();
  const send = (signal: AbortSignal) => pacedFetch(fetcher, base, '/me', {method: 'GET', headers: {}, signal});
  await send(new AbortController().signal);
  const survivor = send(new AbortController().signal);
  const discarded = Promise.allSettled(Array.from({length: 99}, () => send(controller.signal)));
  await assert.rejects(send(controller.signal), /queue full/);
  controller.abort();
  await Promise.all([survivor, discarded]);
  assert.equal(calls.length, 2);
  assert.equal(calls[1].get('X-BuildPlay-Queue-Full'), '1');
});
