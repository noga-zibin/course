import {expect, test, type Page, type Route, type TestInfo} from '@playwright/test';
import {expectCompactPuzzle, expectPaintedMarks, expectTurnName, showFully, createGame, createUser, ensureMatchDetailsClosed, ensureMatchDetailsOpen, ensureMatchMenuOpen, loginAs, uniqueName, chooseComputerDifficulty} from './helpers';

// Play controls, cover and puzzle load independently. Finish the navigation
// checkpoint before scrolling the preview out of view for the leaderboard.
async function openRankedGame(page:Page,gameId:string,name:string) {
  const cover=page.getByTestId('game-detail-scroll').getByRole('img',{name,exact:true});
  await page.goto(`/portal#game=${gameId}`)
    .then(()=>expect(page.getByTestId('play-random')).toContainText('1500–1599'))
    .then(()=>cover.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode()))
    .then(()=>expectCompactPuzzle(page,'→','overview'));
  await expect(cover).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('ranked-game-overview.png')});
}

async function captureRankedGameDetails(page:Page,info:TestInfo) {
  const leaderboard=page.getByTestId('game-leaderboard');
  await expect(leaderboard.getByText('No ranked players yet.',{exact:true})).toBeVisible();
  await showFully(leaderboard);
  await expect(page.getByTestId('play-community').getByRole('button')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('random-opponent-community-and-leaderboard.png')});
}

async function startRandomOpponent(page:Page,info:TestInfo) {
  const card=page.getByTestId('play-random');
  const random=card.getByRole('button',{name:'Random opponent',exact:true});
  await showFully(random);
  // Keep the pending action visible until it has its own capture, even
  // when the loopback server would return the opening board immediately.
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  await page.route(url=>url.pathname==='/matches/random-opponent',async route=>{
    await gate;
    await route.continue();
  },{times:1});
  try {
    const pending=card.getByRole('button',{name:'Finding a match…',exact:true});
    await random.click().then(()=>expect(pending).toBeDisabled());
    await expect(pending).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('random-opponent-finding.png')});
  } finally {
    release();
  }
}

test('Random opponent plays and rematches in viewable matches', async ({page, request}, info) => {
  const first = await createUser(request, uniqueName('First player'));
  const second = await createUser(request, uniqueName('Second player'));
  const gameName = uniqueName('Random opponent game');
  const gameId = await createGame(request, gameName);
  await loginAs(page, first);
  await openRankedGame(page,gameId,gameName);
  await expect(page.getByTestId('play-random')).toContainText('Find opponents rated 1500–1599 in this game.');
  await captureRankedGameDetails(page,info);
  const waiting = page.waitForResponse(response =>
    response.request().method() === 'POST' && new URL(response.url()).pathname === '/matches/random-opponent');
  await startRandomOpponent(page,info);
  const queued = await waiting;
  expect(queued.ok(), await queued.text()).toBeTruthy();
  const lobby = await queued.json();
  expect(lobby).toMatchObject({status:'ongoing', move_count:0, turn_of_player_indices:[0]});
  expect(lobby.players[0].user_id).toBe(first.id);
  expect(lobby.players[1]).toMatchObject({vacant:true, user_id:null});
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  await expectTurnName(page,first.display_name);
  const board=page.getByTestId('game-stage').locator('svg').first();
  await expect(board).toBeInViewport({ratio:1});
  await expectPaintedMarks(page,0);
  await page.screenshot({path:info.outputPath('random-opponent-opening.png')});

  const opening = page.waitForResponse(response => response.request().method() === 'POST'
    && new URL(response.url()).pathname === `/matches/${lobby.id}/moves`);
  await page.getByRole('button', {name:'Cell 1', exact:true}).click()
    .then(() => expectPaintedMarks(page,1))
    .then(() => expect(page.getByTestId('history-status')).toHaveText('Waiting for opponents'));
  const movedFirst = await opening;
  expect(movedFirst.ok(), await movedFirst.text()).toBeTruthy();
  await expect(page.getByTestId('history-status')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('random-opponent-waiting-after-opening.png')});

  const started = await request.post('/matches/random-opponent', {
    headers: {'X-User-Id': second.id, 'X-User-Password': second.password},
    data: {game_id: gameId, target_player_count: 2},
  });
  expect(started.ok(), await started.text()).toBeTruthy();
  expect(await started.json()).toMatchObject({
    id: lobby.id, status: 'ongoing', invite_code: lobby.invite_code,
    move_count: 1, turn_of_player_indices: [1],
  });
  await expect(page.getByTestId('match-menu-button')).toBeVisible();
  await expectTurnName(page,second.display_name);
  await expectPaintedMarks(page,1);
  // Joining changes the waiting label while the opening mark stays put.
  await page.screenshot({path:info.outputPath('random-opponent-joined.png')});
  for (const [index, cell] of [3, 1, 4, 2].entries()) {
    const player = index % 2 ? first : second;
    const moved = await request.post(`/matches/${lobby.id}/moves`, {
      headers: {'X-User-Id': player.id, 'X-User-Password': player.password},
      data: {move: {cell}, expected_move_count: index + 1},
    });
    expect(moved.ok(), await moved.text()).toBeTruthy();
  }
  await expect(page.getByTestId('finished-board-outcome')).toHaveText('You won')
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
  const playAgain = page.getByRole('button', {name: 'Rematch', exact: true});
  // The old board has five moves and the new stage mounts before it paints.
  await playAgain.click().then(() =>
    expect(page.getByTestId('game-stage')).toHaveAttribute('data-painted-move-count','0'));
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

test('practice leaves an existing random-opponent request waiting', async ({page, request}, info) => {
  const player = await createUser(request, uniqueName('Waiting player'));
  const gameName = uniqueName('Practice while waiting');
  const gameId = await createGame(request, gameName);
  await loginAs(page, player);
  await openRankedGame(page,gameId,gameName);
  if(info.project.name==='mobile'){
    // This longer title wraps above the play modes. Check before scrolling to the leaderboard.
    const computer=page.getByTestId('play-computer').getByRole('button',{name:'Play against the computer',exact:true});
    await expect(computer).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('ranked-game-first-action.png')});
  }
  await captureRankedGameDetails(page,info);
  const queued = page.waitForResponse(response =>
    response.request().method() === 'POST' && new URL(response.url()).pathname === '/matches/random-opponent');
  await startRandomOpponent(page,info);
  const response = await queued;
  expect(response.ok(), await response.text()).toBeTruthy();
  const lobby = await response.json();
  expect(lobby.players[1]).toMatchObject({vacant:true,user_id:null});
  await expectTurnName(page,player.display_name);
  await expect(page.getByTestId('game-stage').locator('svg').first()).toBeInViewport({ratio:1});
  await expectPaintedMarks(page,0);
  await page.screenshot({path:info.outputPath('random-opponent-before-practice.png')});
  await ensureMatchDetailsOpen(page);
  const leave=page.getByRole('dialog',{name:'Match details',exact:true}).getByRole('button',{name:'Leave match',exact:true});
  await showFully(leave);
  await expect(leave).toBeEnabled();
  await page.screenshot({path:info.outputPath('random-opponent-unmatched-details.png')});
  await ensureMatchDetailsClosed(page);
  await ensureMatchMenuOpen(page);
  const browse = page.getByRole('button', {name: 'Play another game', exact: true});
  const practice = page.getByRole('button', {name: 'Play against the computer', exact: true});
  await browse.scrollIntoViewIfNeeded();
  await expect(browse).toBeInViewport({ratio:1});
  await expect(practice).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('random-opponent-practice-menu.png')});
  // Fix the local seat so the gallery compares the same opening position.
  await page.evaluate(()=>{Math.random=()=>0;});
  await practice.click();
  const difficulty=page.getByRole('dialog',{name:'Computer difficulty',exact:true});
  for(const name of ['Easy','Medium','Hard']){
    await expect(difficulty.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('random-opponent-practice-difficulty.png')});
  await chooseComputerDifficulty(page);
  // The waiting match also has an empty board and an enabled first cell.
  await expect(page).toHaveURL(url=>/\/match\/[a-z]+$/.test(url.href)&&url.pathname!=='/match/'+lobby.invite_code);
  await expect(page.getByTestId('game-stage')).toHaveAttribute('data-painted-move-count','0');
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveAttribute('aria-disabled','false');
  await expect(page.getByTestId('game-stage').locator('svg').first()).toBeInViewport({ratio:1});
  const turn = page.getByTestId('history-status');
  await expect(turn).toContainText(player.display_name);
  await expect.poll(() => turn.evaluate(node =>
    node.scrollHeight <= node.clientHeight + 1 && node.scrollWidth <= node.clientWidth + 1)).toBe(true);
  await expectPaintedMarks(page,0);
  await page.screenshot({path:info.outputPath('computer-practice-while-queued.png')});
  const stillWaiting = await request.get(`/matches/${lobby.id}`, {
    headers: {'X-User-Id': player.id, 'X-User-Password': player.password},
  });
  expect(stillWaiting.ok()).toBeTruthy();
  expect(await stillWaiting.json()).toMatchObject({status: 'ongoing', random_opponent: true,
    move_count: 0, turn_of_player_indices:[0]});
});

test('multiplayer-only games omit private starts on the game page and on the opening board', async ({page, request},info) => {
  const player = await createUser(request, uniqueName('Multiplayer player'));
  const gameName = uniqueName('Online Tic-tac-toe');
  const gameId = await createGame(request, gameName, {supportedMatchKinds:['multiplayer']});
  await loginAs(page, player);
  await openRankedGame(page,gameId,gameName);
  await expect(page.getByTestId('play-online')).toBeVisible();
  await expect(page.getByTestId('play-computer')).toHaveCount(0);
  await expect(page.getByTestId('play-pass')).toHaveCount(0);
  await captureRankedGameDetails(page,info);
  await startRandomOpponent(page,info);
  await expectTurnName(page,player.display_name);
  const stage=page.getByTestId('game-stage');
  const firstCell=stage.getByRole('button',{name:'Cell 1',exact:true});
  const board=stage.locator('svg').first();
  await expect(firstCell).toBeEnabled();
  await expect(board).toBeInViewport({ratio:1});
  await expectPaintedMarks(page,0,stage);
  await page.screenshot({path:info.outputPath('multiplayer-only-opening.png')});
  // The waiting label can precede the end of the opening mark's pulse.
  await firstCell.click().then(()=>expectPaintedMarks(page,1,stage));
  const status=page.getByTestId('history-status');
  await expect(status).toHaveText('Waiting for opponents');
  await expect(status).toBeInViewport({ratio:1});
  await expect(board).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('multiplayer-only-waiting-after-opening.png')});
  await ensureMatchMenuOpen(page);
  await expect(page.getByRole('button', {name: 'Play against the computer', exact: true})).toHaveCount(0);
  await showFully(page.getByRole('button', {name: 'Play another game', exact: true}));
  await page.screenshot({path:info.outputPath('multiplayer-only-match-menu.png')});
});
