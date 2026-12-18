import assert from 'node:assert/strict';
import test from 'node:test';
import {CoverQueue,type CoverTask} from '../src/ui/cover-queue';

test('a timed-out visible cover cools down outside the queue slots and retries only once', async t => {
  t.mock.timers.enable({apis:['Date','setTimeout']});
  const queue = new CoverQueue();
  t.after(() => queue.close());
  let attempts = 0;
  let otherStarted = false;
  const stalled: CoverTask[] = Array.from({length:5}, (_, index) => ({
    key: `stalled-${index}`,
    visible: true,
    load: signal => new Promise(resolve => signal.addEventListener('abort', () => resolve(), {once:true})),
  }));
  queue.row('row', () => [
    {key:'retry',visible:true,load:async () => {attempts++; return 'retry';}},
    ...stalled,
    {key:'other',visible:true,load:async () => {otherStarted = true;}},
  ]);

  t.mock.timers.tick(16);
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(attempts, 1);
  assert.equal(otherStarted, false);
  t.mock.timers.tick(16);
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(otherStarted, true);

  t.mock.timers.tick(2500);
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(attempts, 2);
  t.mock.timers.tick(3000);
  assert.equal(attempts, 2);
});

test('a deferred cover waits while offscreen and is canceled when the catalog closes', async t => {
  t.mock.timers.enable({apis:['Date','setTimeout']});
  const queue = new CoverQueue();
  t.after(() => queue.close());
  let attempts = 0;
  let visible = true;
  queue.row('row', () => [{key:'retry',visible,load:async () => {attempts++; return 'retry';}}]);
  t.mock.timers.tick(16);
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(attempts, 1);

  visible = false;
  queue.schedule();
  t.mock.timers.tick(3000);
  assert.equal(attempts, 1);
  visible = true;
  queue.schedule();
  t.mock.timers.tick(16);
  assert.equal(attempts, 2);

  queue.close();
  t.mock.timers.tick(3000);
  assert.equal(attempts, 2);
});

for (const recovered of [true, false]) {
  test(`visible covers back off and ${recovered ? 'stop after recovery' : 'stop after exhausting their budget'}`, async t => {
    t.mock.timers.enable({apis:['Date','setTimeout']});
    const queue = new CoverQueue();
    t.after(() => queue.close());
    let attempts = 0;
    queue.row('row', () => [{
      key: 'cover', visible: true, visibleRetryDelays: [2500, 5000, 10000],
      load: async () => ++attempts === 3 && recovered ? undefined : 'retry',
    }]);

    await advance(16);
    assert.equal(attempts, 1);
    for (const [index, delay] of [2500, 5000, 10000].entries()) {
      await advance(16); // Replan after the preceding attempt settles.
      await advance(delay - 17);
      assert.equal(attempts, Math.min(index + 1, recovered ? 3 : 4));
      await advance(1); // Retry wake-up schedules a new queue pump.
      await advance(16);
      assert.equal(attempts, Math.min(index + 2, recovered ? 3 : 4));
    }
    await advance(60000);
    assert.equal(attempts, recovered ? 3 : 4);

    async function advance(ms: number) {
      t.mock.timers.tick(ms);
      await Promise.resolve();
      await Promise.resolve();
    }
  });
}

test('extended cover retries abort when scrolled offscreen or when the catalog closes', async t => {
  t.mock.timers.enable({apis:['Date','setTimeout']});
  const queue = new CoverQueue();
  t.after(() => queue.close());
  let visible = true;
  const signals: AbortSignal[] = [];
  queue.row('row', () => [{
    key: 'cover', visible, visibleRetryDelays: [2500, 5000, 10000],
    load: async signal => {
      signals.push(signal);
      if (signals.length === 1) return 'retry';
      await new Promise<void>(resolve => signal.addEventListener('abort', () => resolve(), {once:true}));
    },
  }]);

  await advance(16);
  await advance(16);
  await advance(2484);
  await advance(16);
  assert.equal(signals.length, 2);

  visible = false;
  queue.schedule();
  await advance(16);
  assert.equal(signals[1].aborted, true);
  await advance(60000);
  assert.equal(signals.length, 2);

  visible = true;
  queue.schedule();
  await advance(16);
  assert.equal(signals.length, 3);
  queue.close();
  assert.equal(signals[2].aborted, true);
  await advance(60000);
  assert.equal(signals.length, 3);

  async function advance(ms: number) {
    t.mock.timers.tick(ms);
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  }
});

test('a visible transport failure retries quickly once, then backs off', async t => {
  t.mock.timers.enable({apis:['Date','setTimeout']});
  const queue = new CoverQueue();
  t.after(() => queue.close());
  let attempts = 0;
  queue.row('row', () => [{
    key:'cover', visible:true, visibleRetryDelays:[2500,5000],
    load:async () => { attempts++; return 'transport-error'; },
  }]);
  async function advance(ms: number) {
    t.mock.timers.tick(ms);
    await Promise.resolve();
    await Promise.resolve();
  }
  await advance(16);
  await advance(16);
  await advance(233);
  assert.equal(attempts, 1);
  await advance(1);
  await advance(16);
  assert.equal(attempts, 2);
  await advance(16);
  await advance(4983);
  assert.equal(attempts, 2);
  await advance(1);
  await advance(16);
  assert.equal(attempts, 3);
  await advance(60000);
  assert.equal(attempts, 3);
});
