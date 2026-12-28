import {test, expect} from '@playwright/test';
import {expectPaintedMarks, showFully, createGame, createUser, loginAs, uniqueName} from './helpers';

test('the host can add a previous opponent and immediately play the first move', async ({page, request}, info) => {
  const host = await createUser(request, uniqueName('Host'));
  const opponent = await createUser(request, uniqueName('Previous opponent'));
  const gameId = await createGame(request, uniqueName('Previous opponent game'));
  const headers = (user: typeof host) => ({'X-User-Id': user.id, 'X-User-Password': user.password});
  const original = await request.post('/matches', {headers: headers(host), data: {game_id: gameId}});
  expect(original.ok(), await original.text()).toBeTruthy();
  const joined = await request.post(`/matches/${(await original.json()).id}/join`, {headers: headers(opponent)});
  expect(joined.ok(), await joined.text()).toBeTruthy();

  await loginAs(page, host);
  const invite=page.getByTestId('play-online').getByRole('button', {name: 'Invite your friends to play'});
  await page.goto(`/portal#game=${gameId}`).then(()=>invite.waitFor());
  const leaderboard=page.getByTestId('game-leaderboard');
  await expect(leaderboard.getByText('No ranked players yet.', {exact: true})).toBeVisible();
  await showFully(leaderboard);
  await expect(page.getByTestId('play-community').getByRole('button')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('previous-opponents-community-and-leaderboard.png')});
  await showFully(invite);
  await invite.click();
  const createInvite=page.getByRole('dialog', {name: 'Multiplayer', exact: true})
    .getByRole('button', {name: 'Create invite', exact: true});
  await expect(createInvite).toBeInViewport({ratio:1});
  await expect(createInvite).toBeEnabled();
  await page.screenshot({path:info.outputPath('previous-opponent-invite-setup.png')});
  await createInvite.click()
    .then(()=>page.getByText('Friends', {exact: true}).waitFor());
  const share=page.getByRole('button',{name:'Share link',exact:true});
  await expect(page.getByText('Your lobby is ready',{exact:true})).toBeInViewport({ratio:1});
  await expect(share).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('previous-opponent-lobby-ready.png')});
  await expect(page.getByText('Friends', {exact: true})).toBeVisible();
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
  await expect(page.getByText('0 tokens in the pot')).toHaveCount(0);
  await expect(page.getByText(opponent.display_name, {exact: true})).toBeVisible();
  await expect(page.getByText('1500 Elo', {exact: true})).toHaveCount(2);
  const add=page.getByRole('button', {name: 'Add to match', exact: true});
  await add.evaluate(node=>node.scrollIntoView({block:'center',behavior:'instant'}));
  await expect(page.getByText('Friends', {exact: true})).toBeInViewport({ratio:1});
  await expect(page.getByText(opponent.display_name, {exact: true})).toBeInViewport({ratio:1});
  await expect(page.getByText('1500 Elo', {exact: true}).last()).toBeInViewport({ratio:1});
  await expect(add).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('previous-opponent-in-lobby.png')});
  const cell = page.getByRole('button', {name: 'Cell 1', exact: true});
  await add.click().then(()=>cell.waitFor());
  await expect(cell).toBeVisible();
  await expect(cell).toBeEnabled();
  await page.screenshot({path:info.outputPath('previous-opponent-host-opening-turn.png')});
  const moved = page.waitForResponse(response =>
    response.request().method() === 'POST' && /\/matches\/[^/]+\/moves$/.test(new URL(response.url()).pathname));
  // The real response can arrive during a capture. Keep both the pending
  // state and the acknowledged board observable on fast loopback servers.
  let release!:()=>void;
  const held=new Promise<void>(resolve=>{release=resolve;});
  await page.route(/\/matches\/[^/]+\/moves$/,async route=>{
    if(route.request().method()==='POST')await held;
    await route.continue();
  });
  try{
    const sending=page.getByTestId('sending-move');
    await cell.click().then(()=>expect(sending).toBeInViewport({ratio:1}));
    await page.screenshot({path:info.outputPath('previous-opponent-first-move-pending.png')});
  }finally{release();}
  const move = await moved;
  expect(move.ok(), await move.text()).toBeTruthy();
  await expectPaintedMarks(page,1);
  await expect(cell).toHaveCount(0);
  await expect(page.getByTestId('sending-move')).toHaveCount(0);
  const turn=page.getByTestId('history-status');
  await expect(turn).toContainText(opponent.display_name);
  await expect.poll(()=>turn.evaluate(node=>node.scrollHeight<=node.clientHeight+1&&node.scrollWidth<=node.clientWidth+1)).toBe(true);
  await expect(page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('previous-opponent-first-move-painted.png')});
});
