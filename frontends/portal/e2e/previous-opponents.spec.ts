import {test, expect} from '@playwright/test';
import {createGame, createUser, loginAs, uniqueName} from './helpers';

test('the host can add a previous opponent and immediately play the first move', async ({page, request}) => {
  const host = await createUser(request, uniqueName('Host'));
  const opponent = await createUser(request, uniqueName('Previous opponent'));
  const gameId = await createGame(request, uniqueName('Previous opponent game'));
  const headers = (user: typeof host) => ({'X-User-Id': user.id, 'X-User-Password': user.password});
  const original = await request.post('/matches', {headers: headers(host), data: {game_id: gameId}});
  expect(original.ok(), await original.text()).toBeTruthy();
  const joined = await request.post(`/matches/${(await original.json()).id}/join`, {headers: headers(opponent)});
  expect(joined.ok(), await joined.text()).toBeTruthy();

  await loginAs(page, host);
  await page.goto(`/portal#game=${gameId}`);
  await page.getByTestId('play-online').getByRole('button', {name: 'Invite your friends to play'}).click();
  await page.getByRole('dialog', {name: 'Multiplayer', exact: true})
    .getByRole('button', {name: 'Invite your friends to play', exact: true}).click();
  await expect(page.getByText('Friends', {exact: true})).toBeVisible();
  await expect(page.getByText(opponent.display_name, {exact: true})).toBeVisible();
  await expect(page.getByText('1500 Elo', {exact: true})).toHaveCount(2);
  const add=page.getByRole('button', {name: 'Add to match', exact: true});
  await add.evaluate(node=>node.scrollIntoView({block:'center',behavior:'instant'}));
  await expect(page.getByText('Friends', {exact: true})).toBeInViewport({ratio:1});
  await expect(page.getByText(opponent.display_name, {exact: true})).toBeInViewport({ratio:1});
  await expect(page.getByText('1500 Elo', {exact: true}).last()).toBeInViewport({ratio:1});
  await expect(add).toBeInViewport({ratio:1});
  await add.click();
  const cell = page.getByRole('button', {name: 'Cell 1', exact: true});
  await expect(cell).toBeVisible();
  const moved = page.waitForResponse(response =>
    response.request().method() === 'POST' && /\/matches\/[^/]+\/moves$/.test(new URL(response.url()).pathname));
  await cell.click();
  const move = await moved;
  expect(move.ok(), await move.text()).toBeTruthy();
  await expect(cell).toHaveCount(0);
  await expect(page.getByTestId('sending-move')).toHaveCount(0);
  await expect(page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true})).toBeInViewport({ratio:1});
});
