import {expect, test, type Route} from '@playwright/test';
import {expectPaintedMarks, expectTurnName, showFully, createGame, createUser, loginAs, uniqueName} from './helpers';

test('Random opponent plays and rematches in viewable matches', async ({page, request}, info) => {
  const first = await createUser(request, uniqueName('First player'));
  const second = await createUser(request, uniqueName('Second player'));
  const gameId = await createGame(request, uniqueName('Random opponent game'));
  await loginAs(page, first);
  await page.goto(`/portal#game=${gameId}`).then(()=>expect(page.getByTestId('play-random')).toContainText('1500–1599'));
  const waiting = page.waitForResponse(response =>
    response.request().method() === 'POST' && new URL(response.url()).pathname === '/matches/random-opponent');
  const random=page.getByTestId('play-random').getByRole('button', {name:'Random opponent',exact:true});
  await showFully(random);
  await random.click();
  const queued = await waiting;
  expect(queued.ok(), await queued.text()).toBeTruthy();
  const lobby = await queued.json();
  await expect(page.getByText('Waiting for opponents', {exact: true})).toBeVisible();
  await expect(page.getByRole('button', {name: 'Share link', exact: true})).toHaveCount(0);
  await expect(page.getByRole('button', {name: 'Start match', exact: true})).toHaveCount(0);
  const practice=page.getByRole('button', {name: 'Play against the computer', exact: true});
  const browse=page.getByRole('button', {name: 'Play another game', exact: true});
  await expect(practice).toBeEnabled();
  await browse.scrollIntoViewIfNeeded();
  await expect(browse).toBeInViewport({ratio:1});
  await expect(practice).toBeInViewport({ratio:1});
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);

  const started = await request.post('/matches/random-opponent', {
    headers: {'X-User-Id': second.id, 'X-User-Password': second.password},
    data: {game_id: gameId, target_player_count: 2},
  });
  expect(started.ok(), await started.text()).toBeTruthy();
  expect(await started.json()).toMatchObject({id: lobby.id, status: 'ongoing', invite_code: lobby.invite_code});
  await expect(page.getByText('Waiting for opponents', {exact: true})).toHaveCount(0);
  await expect(page.getByTestId('match-menu-button')).toBeVisible();
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);

  await expectTurnName(page,second.display_name);
  const board=page.getByTestId('game-stage').locator('svg').first();
  await expect(board).toBeInViewport({ratio:1});
  await expectPaintedMarks(page,0);
  await page.screenshot({path:info.outputPath('random-opponent-opening.png')});
  for (const [index, cell] of [0, 3, 1, 4, 2].entries()) {
    const player = index % 2 ? first : second;
    const moved = await request.post(`/matches/${lobby.id}/moves`, {
      headers: {'X-User-Id': player.id, 'X-User-Password': player.password},
      data: {move: {cell}, expected_move_count: index},
    });
    expect(moved.ok(), await moved.text()).toBeTruthy();
  }
  await expect(page.getByTestId('finished-board-outcome')).toHaveText(/^You (won|lost)\b/)
    .then(()=>expectPaintedMarks(page,5));
  await page.screenshot({path:info.outputPath('random-opponent-result.png')});
  const rematchPath = `/matches/${lobby.id}/rematch`;
  const rematchRoute = (url: URL) => url.pathname === rematchPath;
  const blockRematchRead = (route: Route) => route.abort();
  await page.route(rematchRoute, async route => {
    const response = await route.fetch();
    if (response.ok()) {
      const next = await response.json();
      await page.route(`**/matches/${next.id}`, blockRematchRead);
    }
    await route.fulfill({response});
  });
  const rematched = page.waitForResponse(response => response.request().method() === 'POST'
    && new URL(response.url()).pathname === rematchPath);
  const playAgain = page.getByRole('button', {name: 'Play again', exact: true});
  await playAgain.click();
  const response = await rematched;
  expect(response.ok(), await response.text()).toBeTruthy();
  const next = await response.json();
  expect(next).toMatchObject({status: 'ongoing', invite_code: expect.stringMatching(/^[a-z]+$/), random_opponent: true});
  expect(next.id).not.toBe(lobby.id);
  await expect(playAgain).toHaveCount(0);
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  await expect(page).toHaveURL(new RegExp('/match/'+next.invite_code+'$'));
  await expect(page.getByTestId('finished-board-outcome')).toHaveCount(0);
  await expect(board).toBeInViewport({ratio:1});
  await expectPaintedMarks(page,0);
  const active=next.players.find((player:{player_index:number})=>next.turn_of_player_indices.includes(player.player_index));
  expect([first.id,second.id]).toContain(active.user_id);
  await expectTurnName(page,active.user_id===first.id?first.display_name:second.display_name);
  // The new match can look identical to the first one. Keep evidence of
  // its own opening board while the follow-up match read is still blocked.
  await page.screenshot({path:info.outputPath('random-opponent-rematch.png')});
  await page.unroute(`**/matches/${next.id}`, blockRematchRead);
  expect((await request.get(`/matches/${next.id}`)).status()).toBe(200);
  await expect(page.getByRole('button',{name:'Don’t send',exact:true})).toHaveCount(0);
});

test('practice leaves an existing random-opponent request waiting', async ({page, request}) => {
  const player = await createUser(request, uniqueName('Waiting player'));
  const gameId = await createGame(request, uniqueName('Practice while waiting'));
  await loginAs(page, player);
  await page.goto(`/portal#game=${gameId}`).then(()=>expect(page.getByTestId('play-random')).toContainText('1500–1599'));
  const queued = page.waitForResponse(response =>
    response.request().method() === 'POST' && new URL(response.url()).pathname === '/matches/random-opponent');
  const random = page.getByTestId('play-random').getByRole('button', {name: 'Random opponent', exact: true});
  await showFully(random);
  await random.click();
  const lobby = await (await queued).json();
  const browse = page.getByRole('button', {name: 'Play another game', exact: true});
  const practice = page.getByRole('button', {name: 'Play against the computer', exact: true});
  await browse.scrollIntoViewIfNeeded();
  await expect(browse).toBeInViewport({ratio:1});
  await expect(practice).toBeInViewport({ratio:1});
  // Fix the local seat so the gallery compares the same opening position.
  await page.evaluate(()=>{Math.random=()=>0;});
  await practice.click();
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveAttribute('aria-disabled','false');
  await expect(page.getByTestId('game-stage').locator('svg').first()).toBeInViewport({ratio:1});
  const turn = page.getByTestId('history-status');
  await expect(turn).toContainText(player.display_name);
  await expect.poll(() => turn.evaluate(node =>
    node.scrollHeight <= node.clientHeight + 1 && node.scrollWidth <= node.clientWidth + 1)).toBe(true);
  const stillWaiting = await request.get(`/matches/${lobby.id}`, {
    headers: {'X-User-Id': player.id, 'X-User-Password': player.password},
  });
  expect(stillWaiting.ok()).toBeTruthy();
  expect(await stillWaiting.json()).toMatchObject({status: 'waiting_for_players', random_opponent: true});
});

test('multiplayer-only games omit private starts on the game page and in the waiting lobby', async ({page, request}) => {
  const player = await createUser(request, uniqueName('Multiplayer player'));
  const gameId = await createGame(request, uniqueName('Online Tic-tac-toe'), false, ['multiplayer']);
  await loginAs(page, player);
  await page.goto(`/portal#game=${gameId}`).then(()=>expect(page.getByTestId('play-random')).toContainText('1500–1599'));
  await expect(page.getByTestId('play-online')).toBeVisible();
  await expect(page.getByTestId('play-computer')).toHaveCount(0);
  await expect(page.getByTestId('play-pass')).toHaveCount(0);
  const random=page.getByTestId('play-random').getByRole('button', {name:'Random opponent',exact:true});
  await showFully(random);
  await random.click();
  await expect(page.getByText('Waiting for opponents', {exact: true})).toBeVisible();
  await expect(page.getByRole('button', {name: 'Play against the computer', exact: true})).toHaveCount(0);
  await showFully(page.getByRole('button', {name: 'Play another game', exact: true}));
});
