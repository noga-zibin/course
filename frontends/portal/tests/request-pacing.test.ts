import {test} from 'node:test';
import assert from 'node:assert/strict';
import {enablePacing, pacedFetch, type RequestPriority} from '../src/core/request-pacing';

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

for (const promote of [false, true]) test(`a board package gets the next paced send ahead of catalog reads (promoted=${promote})`, async t => {
  t.mock.timers.enable({apis: ['Date', 'setTimeout']});
  t.mock.method(performance, 'now', () => Date.now());
  const base = 'https://board.test';
  const calls: string[] = [];
  const fetcher: typeof fetch = async input => {
    const url = new URL(String(input));
    calls.push(url.pathname);
    return new Response(url.pathname === '/batch'
      ? '[{"status":200,"body":1},{"status":200,"body":2}]' : '3');
  };
  const read = (path: string, priority: RequestPriority = false) => pacedFetch(fetcher, base, path, {
    method: 'GET', headers: {}, signal: new AbortController().signal,
  }, priority);
  enablePacing(fetcher, base);
  const packagePriority = {foreground: false};
  const pending = Promise.all([
    read('/auth/config'),
    read('/v2/users/me/saved-games'),
    read('/v2/users/me/recent-games'),
    read('/games/sample/versions/1', promote ? packagePriority : true),
  ]);

  t.mock.timers.tick(99);
  assert.deepEqual(calls, ['/auth/config']);
  if (promote) packagePriority.foreground = true;
  t.mock.timers.tick(1);
  assert.deepEqual(calls, ['/auth/config', '/games/sample/versions/1']);
  t.mock.timers.tick(100);
  assert.deepEqual(calls, ['/auth/config', '/games/sample/versions/1', '/batch']);
  assert.deepEqual(await Promise.all((await pending).map(response => response.json())), [3, 1, 2, 3]);
});

test('cold catalog reads share the next send after gameplay, ahead of background work', async t => {
  t.mock.timers.enable({apis: ['Date', 'setTimeout']});
  t.mock.method(performance, 'now', () => Date.now());
  const base = 'https://catalog.test';
  const sends: string[][] = [];
  const fetcher: typeof fetch = async input => {
    const url = new URL(String(input));
    const batch = url.searchParams.get('requests');
    const paths: string[] = batch ? JSON.parse(batch) : [url.pathname];
    sends.push(paths);
    return Response.json(batch ? paths.map(body => ({status:200, body})) : url.pathname);
  };
  enablePacing(fetcher, base);
  const read = (path: string, priority: RequestPriority = false) => pacedFetch(fetcher, base, path, {
    method: 'GET', headers: {}, signal: new AbortController().signal,
  }, priority);
  const rows = ['/v2/games/carousels', '/v2/users/me/saved-games?limit=50', '/v2/users/me/recent-games?limit=10'];
  const pending = Promise.all([
    read('/daily-puzzles/today'), read('/push/config'), ...rows.map(path => read(path, 'catalog')),
    read('/users/me'), read('/games/sample/versions/1', true),
  ]);
  t.mock.timers.tick(100);
  assert.deepEqual(sends, [['/daily-puzzles/today'], ['/games/sample/versions/1']]);
  t.mock.timers.tick(100);
  assert.deepEqual(sends[2], rows);
  t.mock.timers.tick(100);
  t.mock.timers.tick(100);
  assert.deepEqual(sends.slice(3), [['/push/config'], ['/users/me']]);
  assert.deepEqual(await Promise.all((await pending).map(response => response.json())),
    ['/daily-puzzles/today', '/push/config', ...rows, '/users/me', '/games/sample/versions/1']);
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

test('a refused live move reports its retry and honors Retry-After with the same request key', async t => {
  t.mock.timers.enable({apis:['setTimeout']});
  const calls: RequestInit[] = [], notices: boolean[] = [];
  const fetcher: typeof fetch = async (_path, options) => {
    calls.push(options!);
    return calls.length === 1
      ? new Response(null,{status:429,headers:{
        'X-BuildPlay-Busy':'1','Retry-After':'3','X-BuildPlay-Retry-Receipt':'1234567890abcdef',
      }})
      : new Response(null,{status:201});
  };
  const options = {method:'POST',body:'{"move":1}',headers:{'Idempotency-Key':'move-1'},
    signal:new AbortController().signal};
  const pending = pacedFetch(fetcher,'https://play.test','/matches/sample/moves',options,false,
    active => notices.push(active));
  await Promise.resolve();
  assert.deepEqual(notices,[true]);
  t.mock.timers.tick(2999);
  assert.equal(calls.length,1);
  t.mock.timers.tick(251);
  assert.equal((await pending).status,201);
  assert.equal(calls.length,2);
  assert.deepEqual(calls[0],options);
  assert.equal(calls[1].body,options.body);
  assert.equal(new Headers(calls[1].headers).get('Idempotency-Key'),'move-1');
  assert.match(new Headers(calls[1].headers).get('X-BuildPlay-Gameplay-Retry')!,/^1234567890abcdef:1:\d+$/);
  assert.deepEqual(notices,[true,false]);
});

test('a five-second gameplay wait reports its retry count even before the next retry', async t => {
  t.mock.timers.enable({apis:['Date','setTimeout']});
  t.mock.method(performance,'now',()=>Date.now());
  const calls: Request[] = [];
  const receipt = '1234567890abcdef';
  const fetcher: typeof fetch = async (url, options) => {
    const request = new Request(url,options);
    const path = new URL(request.url).pathname;
    calls.push(request);
    if (path === '/client-errors') return new Response(null,{status:202});
    return new Response(null,{status:429,headers:{
      'X-BuildPlay-Busy':'1','Retry-After':'10','X-BuildPlay-Retry-Receipt':receipt,
    }});
  };
  const controller = new AbortController();
  const options = {method:'POST',headers:{'X-Visitor-Id':'player','X-User-Password':'fixture'},
    signal:controller.signal};
  const pending = pacedFetch(fetcher,'https://play.test','/matches/sample/moves',options);
  await Promise.resolve();
  t.mock.timers.tick(5000);
  assert.equal(calls.length,1);
  t.mock.timers.tick(10);
  await Promise.resolve();
  const reports = calls.filter(call=>new URL(call.url).pathname==='/client-errors');
  assert.equal(reports.length,1);
  assert.equal(reports[0].headers.has('X-User-Password'),false);
  assert.equal(reports[0].headers.get('X-BuildPlay-Gameplay-Retry'),`${receipt}:0:5010`);
  assert.equal(reports[0].headers.get('Content-Type'),'application/json');
  assert.deepEqual(await reports[0].json(),{});
  controller.abort();
  assert.equal((await pending).status,429);
  assert.equal(calls.length,2);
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
  const send = (signal: AbortSignal, path = '/me', method = 'GET') =>
    pacedFetch(fetcher, base, path, {method, headers: {}, signal});
  await send(new AbortController().signal);
  const survivor = send(new AbortController().signal);
  const discarded = Promise.allSettled(Array.from({length: 99}, () => send(controller.signal)));
  await assert.rejects(send(controller.signal), /queue full/);
  const gameplay = send(new AbortController().signal,'/matches/live/moves','POST');
  controller.abort();
  await Promise.all([gameplay, survivor, discarded]);
  assert.equal(calls.length, 3);
  assert.equal(calls[1].get('X-BuildPlay-Queue-Full'), '1');
});
