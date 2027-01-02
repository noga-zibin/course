import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {confirmPassAndPlay,createGame,createUser,expectPaintedMarks,expectRewardBadge,loginAs,pauseForReward,selectDrawerItem,showFully,showWeeklyChallenge,uniqueName} from './helpers';
import {test,expect,type Page,type APIRequestContext} from '@playwright/test';

const headers=(user:any)=>({'X-User-Id':user.id,'X-User-Password':user.password});
async function profile(request:APIRequestContext,user:any){
  const response=await request.get(`/users/${user.id}`,{headers:headers(user)});
  expect(response.ok(),await response.text()).toBeTruthy();return response.json();
}

async function expectBalance(page:Page,amount:number,visit:string){
  const rewarded=visit==='initial'&&amount>0;
  const dialog=page.getByRole('dialog',{name:'Account menu',exact:true});
  await page.getByTestId('toolbar-account').click().then(async()=>{
    if(rewarded)await page.clock.runFor(320);
    await expect(dialog).toBeVisible();
  });
  const balance=page.getByTestId('account-logins-toggle').getByText(amount+' tokens',{exact:true});
  await expect(balance).toBeVisible();
  const reward=page.getByTestId('token-reward');
  if(rewarded){
    // Prove the same badge follows the dialog, then let it expire before
    // checking the controls it temporarily covers.
    await expect(dialog.getByTestId('token-reward')).toHaveText('+10 tokens');
    await page.screenshot({path:test.info().outputPath('daily-login-reward-dialog.png')});
    await page.clock.resume();
    await expect(reward).toHaveCount(0);
  }else expect(await reward.count()).toBe(0);
  await expect(dialog.getByTestId('login-language')).toBeInViewport({ratio:1});
  // Finish loading the profile before closing it and starting another
  // navigation. A balance alone can still be visible after an image failed.
  const portrait=page.getByTestId('account-profile-card').locator('img').first();
  await portrait.evaluate((image:HTMLImageElement)=>image.decode());
  await balance.scrollIntoViewIfNeeded();
  await expect(balance).toBeInViewport({ratio:1});
  const deletion=page.getByRole('button',{name:'Request account deletion',exact:true});
  await deletion.scrollIntoViewIfNeeded();
  await expect(deletion).toBeInViewport({ratio:1});
  await expect(balance).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('balance-'+visit+'.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
}

test.beforeEach(async({baseURL,context})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Daily reward acceptance requires a disposable loopback server.');
  await stubAccountCatalog(context);
});

test('a retained verified session claims a real daily reward once and retains it across reloads',async({page,request},info)=>{
  const user={id:`daily-reward-${info.project.name}-${info.retry}`,password:'daily-reward-test-wallet'};
  const before=await profile(request,user);
  expect(before).toMatchObject({token_balance:10,free_tokens_granted:10,is_verified:true});
  const claims:string[]=[];page.on('request',request=>{if(request.method()==='POST'&&new URL(request.url()).pathname==='/auth/daily-login')claims.push(request.url());});
  await loginAs(page,{...before,...user});
  await page.clock.install();
  // The first credit is automatic. Stop time at the request boundary
  // while still sending the original request to the disposable server.
  await page.route('**/auth/daily-login',async route=>{
    await pauseForReward(page);
    await route.continue();
  },{times:1});
  const granted=page.waitForResponse(response=>response.request().method()==='POST'&&new URL(response.url()).pathname==='/auth/daily-login');
  await page.goto('/portal').then(()=>expectRewardBadge(page,'+10 tokens')).then(()=>waitForAccountCatalog(page));
  const response=await granted;expect(response.ok()).toBeTruthy();
  expect(await response.json()).toMatchObject({token_balance:20,free_tokens_granted:20,is_verified:true});
  const reward=page.getByTestId('token-reward');
  await expect(page.getByTestId('token-confetti')).toHaveCount(1);
  await page.screenshot({path:info.outputPath('daily-login-reward.png')});
  await expectBalance(page,20,'initial');
  await page.reload().then(()=>waitForAccountCatalog(page));await expectBalance(page,20,'reload');
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await page.reload().then(()=>waitForAccountCatalog(page));await expectBalance(page,20,'after-focus');
  await expect(reward).toHaveCount(0);
  expect(claims).toHaveLength(1);
  expect(await profile(request,user)).toMatchObject({token_balance:20,free_tokens_granted:20,last_token_grant_day:new Date().toISOString().slice(0,10)});

  await page.emulateMedia({reducedMotion:info.project.name==='mobile'?'reduce':'no-preference'});
  await selectDrawerItem(page,'streak');
  const tier=page.getByTestId('streak-milestone-14');
  const claim=tier.getByRole('button',{name:'Claim',exact:true});
  await expect(claim).toBeEnabled();
  await pauseForReward(page);
  await claim.click().then(()=>expectRewardBadge(page,'+80 tokens'));
  await expect(page.getByTestId('token-confetti')).toHaveCount(info.project.name==='mobile'?0:1);
  await expect(tier).toContainText('Claimed');
  await expect.poll(()=>reward.evaluate(el=>getComputedStyle(el.parentElement!).opacity)).toBe('1');
  await info.attach('14-day streak reward',{body:await page.screenshot(),contentType:'image/png'});
  await page.clock.resume();
  await expect(reward).toHaveCount(0);
  await page.screenshot({path:info.outputPath('streak-after-reward.png')});
  await showWeeklyChallenge(page);
  await page.screenshot({path:info.outputPath('weekly-after-reward.png')});
  expect(await profile(request,user)).toMatchObject({token_balance:100});
});

test('a retained guest session receives no daily reward or daily claim requests',async({page,request})=>{
  const user=await createUser(request,'Daily reward guest with a long display name');
  let puzzleReads=0;
  page.on('request',request=>{if(new URL(request.url()).pathname==='/daily-puzzles/today')puzzleReads++;});
  const claims:string[]=[];page.on('request',request=>{if(request.method()==='POST'&&new URL(request.url()).pathname==='/auth/daily-login')claims.push(request.url());});
  await loginAs(page,user);await page.goto('/portal').then(()=>waitForAccountCatalog(page));await expectBalance(page,0,'initial');
  // Loading rows and opening the account dialog must keep both daily cards mounted.
  expect(puzzleReads).toBe(1);
  await page.reload().then(()=>waitForAccountCatalog(page));await expectBalance(page,0,'reload');
  await page.reload().then(()=>waitForAccountCatalog(page));await expectBalance(page,0,'second-reload');expect(claims).toHaveLength(0);
  expect(await profile(request,user)).toMatchObject({token_balance:0,free_tokens_granted:0,is_verified:false});
});

test('My record only fetches account data when signed in', async ({page, request}, info) => {
  const recordRequests: string[] = [];
  page.on('request', pending => {
    if (new URL(pending.url()).pathname === '/me/record') recordRequests.push(pending.method());
  });

  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  await page.goto('/portal#record').then(()=>expect(login).toBeVisible());
  await expect(login.getByRole('button',{name:'Play as guest',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('achievements-requires-sign-in.png')});
  await expect(page.getByText('Win rate', {exact: true})).toHaveCount(0);
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  expect(recordRequests).toEqual([]);

  const user = await createUser(request, 'My record guest with a long display name');
  await loginAs(page, user);
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const loaded = page.waitForResponse(response => new URL(response.url()).pathname === '/me/record');
  await selectDrawerItem(page, 'record');
  const response = await loaded;
  expect(response.ok()).toBeTruthy();
  const record=await response.json();
  expect(record).toMatchObject({display_name: user.display_name});
  await expect(page.getByText('Win rate', {exact: true})).toBeVisible();
  expect(recordRequests).toContain('GET');
  const firstTier=page.getByTestId('pass-tier-first-match');
  await showFully(firstTier);
  await expect(firstTier).toBeInViewport({ratio:1});
  await expect(firstTier.getByText('0/1',{exact:true})).toBeInViewport({ratio:1});
  await firstTier.click();
  await expect(page.getByRole('dialog').getByText('0/1 · Locked',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('first-achievement-locked.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByTestId('pass-tier-three-day-streak')).toHaveCount(0);
  const tiers=page.getByTestId(/^pass-tier-/);
  await expect(tiers).toHaveCount(record.badges.length);
  for(const tier of record.badges){
    const row=page.getByTestId('pass-tier-'+tier.id);
    await row.scrollIntoViewIfNeeded();
    await expect(row).toBeInViewport({ratio:1});
  }
  const empty=page.getByText('No games played yet.',{exact:true});
  await showFully(empty);
  await expect(empty).toBeInViewport({ratio:1});
  await expect(page.getByText('Win rate',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('achievements-empty-record.png')});
});

test('Almost there opens a new multiplayer match from recent games', async ({page, request}, info) => {
  const user = await createUser(request, uniqueName('Achievement player'));
  const gameId = await createGame(request, uniqueName('Recent multiplayer game'));
  const history = await request.post(`/users/me/recent-games/${gameId}`, {headers: headers(user)});
  expect(history.ok()).toBeTruthy();
  await loginAs(page, user);
  const play = page.getByTestId('achievement-play');
  await page.goto('/portal#record').then(() => play.waitFor());
  await expect(page.getByTestId('page-title')).toHaveText('Achievements');
  await expect(play).toHaveAccessibleName('Play');
  await showFully(play);
  await page.screenshot({path:info.outputPath('almost-there-play.png')});
  const started = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === '/matches/random-opponent');
  const opening = page.getByTestId('game-stage').getByRole('button', {name: 'Cell 1', exact: true});
  await play.click().then(() => expect(opening).toBeVisible());
  const response = await started;
  expect(response.ok(), await response.text()).toBeTruthy();
  expect(await response.json()).toMatchObject({game_id:gameId, match_kind:'multiplayer', bet_per_player:0});
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  await expectPaintedMarks(page, 0);
  await expect(opening).toBeInViewport({ratio: 1});
  await page.screenshot({path:info.outputPath('almost-there-multiplayer.png')});
});

test('the streak Play shortcut starts a real match and the next move counts', async ({page, request}, info) => {
  const user = await createUser(request, uniqueName('Streak mission player'));
  await loginAs(page, user);
  const rewardRequests: string[] = [];
  page.on('request', pending => {
    if (new URL(pending.url()).pathname === '/me/daily-panel') rewardRequests.push(pending.url());
  });
  const panel = page.getByTestId('daily-panel');
  const milestones = panel.getByText('Streak milestones', {exact: true});
  await page.goto('/portal#streak').then(() => expect(milestones).toBeVisible());
  await expect(panel.getByText(/Daily grant|Win 1 game today|Play 3 different games today|Keep your streak:/)).toHaveCount(0);
  expect(rewardRequests).toEqual([]);
  await expect(panel.getByTestId('weekly-social')).toContainText('Make a move with each friend to earn 30 tokens.');
  for (const [days, tokens] of [[3, 20], [7, 40], [14, 80], [30, 160]]) {
    await expect(panel.getByText(`0/${days} +${tokens} tokens`, {exact: true})).toBeVisible();
  }
  await expect(panel).not.toContainText('Silver frame');
  await expect(panel.getByText(/Multiplayer finishes count|Resets Mondays|tokens and weekly progress|A freeze covers/i)).toHaveCount(0);
  await expect(panel.getByTestId('daily-buy-freeze')).toBeVisible();
  await expect(panel.getByRole('heading', {name: 'Daily missions', exact: true})).toBeVisible();
  await expect(panel.getByRole('button', {name: /Daily missions/})).toHaveCount(0);
  await expect(panel.getByRole('button', {name: 'Achievements', exact: true})).toHaveCount(0);
  await expect(page.getByTestId('daily-streak-status')).toContainText('Complete any one mission to keep your streak.');
  await expect(page.getByTestId('daily-bonus')).toContainText('0/5');
  await expect(page.getByTestId('mission-challenge_finish')).toContainText('Finish today’s Daily Challenge');
  for (const [id, task] of Object.entries({
    moves: 'Make 5 moves', games: 'Play 2 different games', computer_finish: 'Finish a match against the computer',
    people_finish: 'Finish a multiplayer match', challenge_finish: 'Finish today’s Daily Challenge',
  })) {
    const button = page.getByTestId('mission-' + id).getByRole('button');
    await expect(button).toBeEnabled();
    await expect(button).toHaveText('Play');
    await expect(button).toHaveAccessibleName('Play · ' + task);
  }
  const play = page.getByTestId('daily-mission-play-moves');
  await expect(play).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('streak-mission-play.png')});
  await showWeeklyChallenge(page);
  await page.screenshot({path: info.outputPath('streak-mission-weekly.png')});
  const stage = page.getByTestId('game-stage');
  const opening = stage.getByRole('button', {name: 'Cell 1', exact: true});
  const random = await page.evaluateHandle(() => Math.random);
  await page.evaluate(() => { Math.random = () => 0.125; });
  await play.click().then(() => expect(opening).toBeEnabled());
  await random.evaluate(original => { Math.random = original; });
  await random.dispose();
  await expect(opening).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('streak-mission-opening-board.png')});
  // The first gallery frame after the tap should show the completed
  // exchange, including the computer reply and both settled marks.
  await opening.click().then(() => expectPaintedMarks(page, 2, stage));
  await expect.poll(async () => {
    const response = await request.get('/users/me/daily', {headers: headers(user)});
    if (!response.ok()) return -1;
    const daily = await response.json();
    return daily.missions.find((mission: {id: string}) => mission.id === 'moves')?.progress;
  }).toBe(1);
  await expect(stage.getByRole('button', {name: /^Cell \d$/}).first()).toBeEnabled();
  await expectPaintedMarks(page, 2, stage);
  await page.screenshot({path: info.outputPath('streak-mission-first-exchange.png')});
});

test('daily Play opens challenge preparation, computer play and matchmaking from their own rows', async ({page, request}, info) => {
  const user = await createUser(request, uniqueName('Daily missions'));
  const gameId = await createGame(request, uniqueName('Recent game'));
  const history = await request.post(`/users/me/recent-games/${gameId}`, {headers: headers(user)});
  expect(history.ok()).toBeTruthy();
  await loginAs(page, user);
  await page.route('**/daily-seed/today', route => route.fulfill({json: {
    date:'2026-12-18', game_id:gameId, game_version:1, game_name:'Daily game', has_cover:false,
    seed:42, status:'not_played', streak:{current:0, best:0},
  }}));
  const challenge = page.getByTestId('daily-mission-play-challenge_finish');
  const openMissions = () => page.goto('/portal#streak').then(() => Promise.all([
    expect(page.getByTestId('daily-seed-play')).toBeEnabled(),
    expect(challenge).toBeEnabled(),
  ]));
  await openMissions();
  await page.screenshot({path: info.outputPath('daily-mission-overview.png')});
  await showFully(challenge);
  await page.screenshot({path: info.outputPath('daily-mission-actions.png')});
  const ranked = page.getByTestId('daily-ranked-start');
  await challenge.click().then(() => expect(ranked).toBeEnabled());
  await expect(ranked).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('daily-mission-preparation.png')});
  await page.getByRole('button', {name:'Close dialog', exact:true}).click();

  const stage = page.getByTestId('game-stage');
  const ready = async () => {
    await Promise.all([
      expect(stage).toBeVisible(),
      expect(stage.getByRole('button', {name: 'Cell 1', exact: true})).toBeEnabled(),
    ]);
    await expect(stage.locator('svg').first()).toBeInViewport({ratio: 1});
    await expectPaintedMarks(page, 0, stage);
  };
  // Take the first seat as in the other mission journeys, so a computer
  // opening cannot race the board screenshot.
  const random = await page.evaluateHandle(() => Math.random);
  await page.evaluate(() => { Math.random = () => 0.125; });
  await page.getByTestId('daily-mission-play-computer_finish').click().then(ready);
  await random.evaluate(original => { Math.random = original; });
  await random.dispose();
  await expect(page.getByTestId('daily-seed-banner')).toHaveCount(0);
  await page.screenshot({path: info.outputPath('daily-mission-computer.png')});
  await openMissions();
  const started = page.waitForResponse(r => r.request().method() === 'POST' && new URL(r.url()).pathname === '/matches/random-opponent');
  await page.getByTestId('daily-mission-play-people_finish').click().then(async () => {
    const match = await (await started).json();
    expect(match).toMatchObject({game_id:gameId, match_kind:'multiplayer', bet_per_player:0});
    await expect(page).toHaveURL(url => url.pathname === '/match/' + match.invite_code);
    await ready();
  });
  await page.screenshot({path: info.outputPath('daily-mission-multiplayer.png')});
});

test('Play at 1/2 different games opens a previous title and the first move completes the mission', async ({page, request}, info) => {
  const user = await createUser(request, uniqueName('Different games'));
  const previous = await createGame(request, uniqueName('Previous game'));
  const history = await request.post(`/users/me/recent-games/${previous}`, {headers: headers(user)});
  expect(history.ok()).toBeTruthy();
  await loginAs(page, user);
  const pass = page.getByRole('button', {name: 'Pass and play', exact: true});
  await page.goto('/portal#local').then(() => expect(pass).toBeEnabled());
  await pass.click();
  await confirmPassAndPlay(page);
  const stage = page.getByTestId('game-stage');
  for (const [index, cell] of [1, 4, 2, 5, 7, 3].entries()) {
    await stage.getByRole('button', {name: `Cell ${cell}`, exact: true}).click()
      .then(() => expectPaintedMarks(page, index + 1, stage));
  }
  const daily = async () => (await request.get('/users/me/daily', {headers: headers(user)})).json();
  await expect.poll(async () => (await daily()).missions.find((m: {id: string}) => m.id === 'moves').done).toBe(true);
  const row = page.getByTestId('mission-games');
  await page.goto('/portal#streak').then(() => expect(row).toContainText('1/2'));
  const play = row.getByRole('button');
  await expect(play).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('different-games-one-of-two.png')});
  // Use the same first seat as the streak shortcut so both projects
  // capture the empty board and the computer reply in the previous title.
  const opening = stage.getByRole('button', {name: 'Cell 1', exact: true});
  const random = await page.evaluateHandle(() => Math.random);
  await page.evaluate(() => { Math.random = () => 0.125; });
  await play.click().then(() => expect(opening).toBeEnabled());
  await random.evaluate(original => { Math.random = original; });
  await random.dispose();
  await expectPaintedMarks(page, 0, stage);
  await page.screenshot({path: info.outputPath('different-games-opening.png')});
  await opening.click().then(() => expectPaintedMarks(page, 2, stage))
    .then(() => expect(stage.getByRole('button', {name: /^Cell [1-9]$/}).first()).toBeEnabled());
  await page.screenshot({path: info.outputPath('different-games-first-exchange.png')});
  await expect.poll(async () => (await daily()).played_game_ids).toEqual(['bundled-tictactoe', previous]);
  expect((await daily()).missions.find((m: {id: string}) => m.id === 'games').done).toBe(true);
  await page.goto('/portal#streak').then(() => expect(row).toContainText('2/2'));
  await expect(row).toBeInViewport({ratio: 1});
  await expect(row.getByRole('button')).toHaveCount(0);
  await page.screenshot({path: info.outputPath('different-games-complete.png')});
  await showWeeklyChallenge(page);
  await page.screenshot({path: info.outputPath('different-games-weekly.png')});
});

test('a dated puzzle opens on the real board without a login and can be retried', {tag:'@public-game'}, async ({page,request},info)=>{
  const name=`Daily finish ${info.project.name} ${info.repeatEachIndex}-${info.retry}`;
  const id=await createGame(request,name);
  const response=await request.get('/daily-puzzles/today',{params:{game_id:id}});
  expect(response.ok()).toBeTruthy();
  const card=await response.json();
  expect(card.limit).toBeGreaterThanOrEqual(2);
  expect(card.limit).toBeLessThanOrEqual(4);
  const teaser=page.locator('a[data-daily-puzzle]');
  await page.clock.install();
  await page.goto('/game/'+id).then(()=>Promise.all([
    teaser.waitFor({state:'visible'}),
    page.locator('#buildplay-home img.game-cover').evaluate((image:HTMLImageElement)=>image.decode()),
  ]));
  await expect(teaser).toHaveAttribute('href',card.path);
  await page.screenshot({path:info.outputPath('puzzle-teaser.png')});
  const cells=page.getByRole('button',{name:/^Cell \d+$/});
  await teaser.click().then(()=>expect(cells.first()).toBeEnabled());
  await expect(page).toHaveURL(new RegExp(card.path+'$'));
  const details=page.getByTestId('match-details-button');
  await details.click();
  await expect(page.getByTestId('share-puzzle')).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Games',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Close dialog'}).click();
  await expect(page.getByTestId('history-previous')).toBeDisabled();
  await expect(cells.first()).toBeEnabled();
  const count=await cells.count();
  const board=page.locator('body');
  const marks=9-count;
  await expectPaintedMarks(page,marks,board);
  await page.screenshot({path:info.outputPath('puzzle-opening.png')});
  // Hold the opponent's turn after the 400 ms placement pulse and before
  // the 550 ms reply. The gallery also captures the click itself.
  await page.clock.pauseAt(new Date(Date.now()+1000));
  await cells.first().click()
    .then(()=>expect(page.getByText('Opponent’s turn',{exact:true})).toBeVisible())
    .then(()=>expect(board.locator('g[aria-label="X"],g[aria-label="O"]')).toHaveCount(marks+1))
    .then(()=>page.clock.runFor(480))
    .then(()=>expectPaintedMarks(page,marks+1,board));
  await expect(page.getByText('1 move',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('puzzle-first-move.png')});
  await page.clock.resume();
  await expectPaintedMarks(page,marks+2,board);
  await page.screenshot({path:info.outputPath('puzzle-reply.png')});
  const restored=async()=>{
    await expect(cells).toHaveCount(count);
    await expect(cells.first()).toBeEnabled();
    await expect(page.getByText('0 moves',{exact:true})).toBeVisible();
    await expectPaintedMarks(page,marks,board);
  };
  await page.getByTestId('history-previous').click().then(restored);
  const replyPainted=()=>expectPaintedMarks(page,marks+2,board);
  await page.getByTestId('history-next').click().then(replyPainted);
  await page.getByTestId('history-start').click().then(restored);
  await page.getByTestId('history-end').click().then(replyPainted);
  const play=page.getByTestId('history-play');
  await play.click().then(()=>expect(play).toHaveAccessibleName('Pause history'));
  await expect(play).toHaveAccessibleName('Play history');
  await expectPaintedMarks(page,marks+2,board);
  await page.getByTestId('history-start').click().then(restored);
  await cells.last().click().then(replyPainted);
  await expect(page.getByTestId('history-next')).toBeDisabled();
  await page.screenshot({path:info.outputPath('puzzle-branched-reply.png')});
  await page.getByTestId('history-previous').click().then(restored);
  await details.click();
  await page.getByRole('button',{name:'Try again',exact:true}).click().then(restored);
  await page.screenshot({path:info.outputPath('puzzle-restarted.png')});
  await page.reload().then(restored);
  await expect(details).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('puzzle-reloaded.png')});
});

test('puzzle archive and bulb advance a verified line one decision at a time',async({page,request},info)=>{
  const game=await createGame(request,uniqueName('Puzzle hints'));
  const response=await request.get('/daily-puzzles/today',{params:{game_id:game}});
  expect(response.ok()).toBeTruthy();
  const card=await response.json();
  expect(card).toMatchObject({game_id:game,path:expect.stringMatching(/^\/puzzle\//)});
  // Both fixture runs must exercise two replies. Routine CI also checks
  // history-end, while the gallery branches to a losing final decision.
  if(info.config.metadata.fixedPuzzles||info.config.metadata.visualPuzzles)expect(card.limit).toBe(3);
  // Hold only the position request so the first frame always shows the
  // puzzle loader, independent of how fast the application starts.
  await page.clock.install();
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  await page.route(url=>url.pathname===card.path.replace('/puzzle/','/daily-puzzles/'),async route=>{
    await gate;
    await route.continue();
  });
  try{
    await page.goto(card.path).then(()=>expect(page.getByText('Loading puzzle…',{exact:true})).toBeVisible());
    await expect(page.getByRole('button',{name:'Games',exact:true})).toHaveCount(0);
    await page.screenshot({path:info.outputPath('puzzle-loading.png')});
  }finally{release();}

  const board=page.locator('body');
  const cells=page.getByRole('button',{name:/^Cell \d+$/});
  const hint=page.getByTestId('puzzle-hint');
  await cells.first().waitFor();
  const initial=9-await cells.count();
  const ready=async()=>{
    await expectPaintedMarks(page,initial,board);
    await expect(hint).toBeEnabled();
    await expect(hint).toBeInViewport({ratio:1});
  };
  await ready();
  await page.screenshot({path:info.outputPath('hints-opening.png')});
  const dates=page.getByTestId('puzzle-archive').getByRole('button',{name:/^\d{4}-\d{2}-\d{2}$/});
  const back=page.getByRole('button',{name:'Back to puzzle'});
  await page.getByTestId('match-details-button').click();
  await page.getByTestId('previous-puzzles').click().then(()=>expect(dates).toHaveCount(30));
  await expect(back).toBeInViewport({ratio:1});
  await expect(dates.first()).toBeInViewport({ratio:1});
  await expect(dates.nth(6)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('archive-latest.png')});
  // The dialog is shorter than the old archive page. Keep the middle
  // weeks in view between the first seven and last nine dates.
  for(const center of [10,17]){
    await showFully(dates.nth(center));
    await expect(dates.nth(center-3)).toBeInViewport({ratio:1});
    await expect(dates.nth(center+3)).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`archive-middle-${center}.png`)});
  }
  await dates.last().scrollIntoViewIfNeeded();
  await expect(dates.nth(21)).toBeInViewport({ratio:1});
  await expect(dates.last()).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('archive-oldest.png')});
  await back.click().then(ready);
  await page.screenshot({path:info.outputPath('hints-return.png')});
  for(let n=1;n<=card.limit;n++){
    // Let the mark finish its 400 ms pulse before the 550 ms reply.
    await page.clock.pauseAt(new Date(await page.evaluate(()=>Date.now()+1000)));
    const marks=initial+2*n-1;
    await hint.click()
      .then(()=>expect(board.locator('g[aria-label="X"],g[aria-label="O"]')).toHaveCount(marks))
      .then(()=>page.clock.runFor(480))
      .then(()=>expectPaintedMarks(page,marks,board));
    await expect(page.getByText(n===1?'1 move':n+' moves',{exact:true})).toBeVisible();
    if(n<card.limit){
      await expect(hint).toBeDisabled();
      await page.screenshot({path:info.outputPath(`hint-${n}.png`)});
      await page.clock.resume();
      await expectPaintedMarks(page,marks+1,board);
      await expect(hint).toBeEnabled();
      await page.screenshot({path:info.outputPath(`hint-reply-${n}.png`)});
    }
  }
  await expect(page.getByText('Solved in '+card.limit+' moves',{exact:true})).toBeVisible();
  await expect(hint).toHaveCount(0);
  await page.screenshot({path:info.outputPath('hints-solved.png')});
  await page.clock.resume();

  // Sharing the solved result now lives in the details dialog.
  const details=page.getByRole('dialog',{name:'Puzzle details',exact:true});
  await page.getByTestId('match-details-button').click().then(()=>expect(details).toBeVisible());
  await expect(details.getByText('Solved in '+card.limit+' moves',{exact:true})).toBeInViewport({ratio:1});
  await expect(details.getByTestId('share-puzzle')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('hints-solved-details.png')});
  await details.getByRole('button',{name:'Close dialog'}).click();
  await page.getByTestId('history-previous').click()
    .then(()=>expectPaintedMarks(page,initial+2*(card.limit-1),board));
  await expect(hint).toBeEnabled();
  await expect(page.getByTestId('history-next')).toBeEnabled();
  if(info.config.metadata.visualPuzzles){
    // The gallery's forced line ends with X3. X6 leaves play open after
    // decision three, so the budget must stop the attempt before O moves.
    await page.getByRole('button',{name:'Cell 6',exact:true}).click()
      .then(()=>expectPaintedMarks(page,initial+5,board));
    await expect(page.getByText('Puzzle failed',{exact:true})).toBeVisible();
    await expect(page.getByTestId('history-next')).toBeDisabled();
    await page.screenshot({path:info.outputPath('puzzle-failed.png')});
  } else {
    await page.getByTestId('history-end').click();
    await expect(page.getByText('Solved in '+card.limit+' moves',{exact:true})).toBeVisible();
  }
  await page.getByRole('button',{name:'Try again',exact:true}).click().then(ready);
  await expect(page.getByTestId('history-previous')).toBeDisabled();
  await page.screenshot({path:info.outputPath('hints-restarted.png')});
});
