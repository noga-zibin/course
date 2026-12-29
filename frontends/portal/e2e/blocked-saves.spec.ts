import {randomUUID} from 'node:crypto';
import {expect, test} from '@playwright/test';
import {createGame, createUser, loginAs, uniqueName} from './helpers';
import {stubAccountCatalog, waitForAccountCatalog} from './account-catalog';

test('review and retry a blocked lobby that is absent from the match list', async ({page, request, baseURL}, info) => {
  if (!baseURL || !['127.0.0.1', 'localhost'].includes(new URL(baseURL).hostname)) {
    throw new Error('This check requires a disposable loopback server.');
  }
  const owner = await createUser(request, uniqueName('Save review player'));
  const gameName = 'Save review Tic-tac-toe';
  const gameId = await createGame(request, gameName);
  const retryId = randomUUID(), otherId = randomUUID(), retryKey = randomUUID();
  const reason = 'The lobby could not be saved. Its creation is preserved on this device.';
  const otherReason = 'The player count in this saved lobby needs review.';
  const key = `buildplay.shared.v1.${encodeURIComponent(baseURL)}.${owner.id}`;
  await loginAs(page, owner);
  // The unsynced lobby only has its game ID. Include its Tic-tac-toe
  // fixture in the catalog so the review dialog can resolve the name.
  await stubAccountCatalog(page.context(), {id: gameId, name: gameName});
  await page.addInitScript(({key, gameId, retryId, retryKey, otherId, reason, otherReason}) => {
    if (window !== window.top || localStorage.getItem(key)) return;
    const creation = (id: string, requestId: string) => ({
      requestId, body: {game_id: gameId, client_match_id: id, match_kind: 'multiplayer', target_player_count: 2},
    });
    localStorage.setItem(key, JSON.stringify({
      version: 1, responses: {}, queues: {}, local: {}, archives: [], archivedMatches: [], selectedId: null,
      creations: {[retryId]: creation(retryId, retryKey), [otherId]: creation(otherId, otherId)},
      conflicts: {[retryId]: {message: reason}, [otherId]: {message: otherReason}},
    }));
  }, {key, gameId, retryId, retryKey, otherId, reason, otherReason});

  const writes: {match: string; key: string}[] = [];
  page.on('request', sent => {
    if (sent.method() !== 'POST' || new URL(sent.url()).pathname !== '/matches') return;
    writes.push({match: sent.postDataJSON().client_match_id, key: sent.headers()['idempotency-key']});
  });
  const ready = async () => {
    await page.getByTestId('daily-seed-play').waitFor();
    await waitForAccountCatalog(page);
  };
  await page.goto('/portal#games').then(ready);
  await expect(page.getByText(/pending saves: 2\./)).toBeVisible();
  await page.reload().then(ready);
  const reviewSaves = page.getByRole('button', {name: 'Review saves', exact: true});
  await expect(page.getByText(/pending saves: 2\./)).toBeInViewport({ratio: 1});
  await expect(reviewSaves).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('blocked-saves-home-notice.png')});
  await reviewSaves.click();
  const review = page.getByRole('dialog', {name: 'Review pending saves', exact: true});
  const affected = review.getByTestId(`blocked-save-${retryId}`);
  const unrelated = review.getByTestId(`blocked-save-${otherId}`);
  for (const [row, message] of [[affected, reason], [unrelated, otherReason]] as const) {
    await expect(row.getByText(gameName, {exact: true})).toBeInViewport({ratio: 1});
    await expect(row.getByText(message, {exact: true})).toBeInViewport({ratio: 1});
    await expect(row.getByRole('button', {name: 'Retry save', exact: true})).toBeInViewport({ratio: 1});
  }
  await page.screenshot({path: info.outputPath('blocked-saves-both-lobbies.png')});
  expect(writes).toEqual([]);

  const response = page.waitForResponse(received => received.request().method() === 'POST'
    && new URL(received.url()).pathname === '/matches');
  await affected.getByRole('button', {name: 'Retry save', exact: true}).click();
  const saved = await response;
  expect(saved.ok(), await saved.text()).toBeTruthy();
  expect(writes).toEqual([{match: retryId, key: retryKey}]);
  await expect(affected).toHaveCount(0);
  await expect(unrelated).toBeVisible();
  const read = () => page.evaluate(key => JSON.parse(localStorage.getItem(key)!), key);
  await expect.poll(async () => (await read()).creations[retryId]).toBeUndefined();
  const data = await read();
  expect(data.conflicts[retryId]).toBeUndefined();
  expect(data.creations[otherId].body.client_match_id).toBe(otherId);
  expect(data.conflicts[otherId].message).toBe(otherReason);
  await expect(unrelated.getByRole('button', {name: 'Retry save', exact: true})).toBeEnabled();
  await expect(unrelated).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('blocked-save-unrelated-lobby-remains.png')});
});
