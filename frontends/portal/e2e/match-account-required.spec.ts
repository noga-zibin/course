import {capturePassAndPlaySetup,confirmPassAndPlay,createGame,expectCompactPuzzle,showFully,uniqueName} from './helpers';
import {test,expect} from '@playwright/test';

test('a game deep link requires login and resumes at the requested game',{tag:'@public-game'},async({page,request,baseURL},info)=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Account checks require a disposable loopback server.');
  const gameName=`Account-required game with a long title · ${info.project.name} ${info.repeatEachIndex}-${info.retry}`;
  const game=await createGame(request,gameName);
  const response=await request.get('/games/'+game);
  expect(response.ok()).toBeTruthy();
  const {game_code}=await response.json();
  const gamePath='/game/'+game_code;
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  const preview=page.locator('#buildplay-home');
  // The server renders Play immediately. This fixture also has a daily
  // puzzle link which arrives after bootstrap and can change the header height.
  const puzzle=preview.locator('a[data-daily-puzzle]');
  await page.goto(gamePath).then(()=>Promise.all([
    puzzle.waitFor({state:'visible'}),
    preview.locator('img.game-cover').evaluate((image:HTMLImageElement)=>image.decode()),
  ]));
  await expect(preview.getByRole('heading',{name:gameName,exact:true})).toBeVisible();
  await expect(login).toBeHidden();
  expect(await preview.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  await page.screenshot({path:info.outputPath('game-link-preview.png')});
  const play=preview.getByRole('link',{name:'Play',exact:true});
  await puzzle.scrollIntoViewIfNeeded();
  await expect(puzzle).toBeInViewport({ratio:1});
  await expect(play).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('game-link-actions.png')});
  if(info.config.metadata.relatedGameFixtures){
    const related=preview.locator('h2 + nav a');
    await expect(related).toHaveCount(5);
    expect(await related.evaluateAll(links=>links.map(link=>link.getAttribute('href')))).toEqual(
      Array.from({length:5},(_,i)=>'/game/directory-example-0'+i));
    await related.last().scrollIntoViewIfNeeded();
    await expect(related.first()).toBeInViewport({ratio:1});
    await expect(related.last()).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('game-link-related.png')});
    await play.scrollIntoViewIfNeeded();
    await expect(play).toBeInViewport({ratio:1});
  }
  await play.click();
  await expect(login).toBeVisible();
  await expect(preview).toBeHidden();
  for(const mode of ['play-computer','play-online','play-pass']){
    await expect(page.getByTestId(mode)).toHaveCount(0);
  }
  const guest=login.getByRole('button',{name:'Play as guest',exact:true});
  await expect(guest).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('game-link-login.png')});
  await guest.click();
  await login.getByRole('textbox').fill('Guest player');
  const continueAsGuest=login.getByRole('button',{name:'Continue as guest',exact:true});
  await expect(continueAsGuest).toBeEnabled();
  await page.screenshot({path:info.outputPath('game-link-guest-details.png')});
  // A transient catalog render can disappear before an ordinary locator check.
  await page.evaluate(()=>{
    const catalog='[data-testid="game-search"]';
    const watch=new MutationObserver(records=>{
      if(document.querySelector(catalog)||records.some(record=>Array.from(record.addedNodes).some(node=>
        node instanceof Element&&(node.matches(catalog)||node.querySelector(catalog))))){
        document.documentElement.dataset.catalogDuringGameLogin='true';
        watch.disconnect();
      }
    });
    watch.observe(document.body,{childList:true,subtree:true});
  });
  const destination=page.getByRole('heading',{name:gameName,exact:true});
  await continueAsGuest.click()
    .then(()=>expect(destination).toBeVisible())
    .then(()=>expectCompactPuzzle(page,'→','overview'));
  await expect(login).toBeHidden();
  await expect(page).toHaveURL(new RegExp(gamePath+'$'));
  await expect(destination).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('resumed-game-detail.png')});
  const invite=page.getByTestId('play-online').getByRole('button');
  await showFully(invite);
  await page.screenshot({path:info.outputPath('resumed-game-multiplayer.png')});
  const leaderboard=page.getByTestId('game-leaderboard');
  await showFully(leaderboard);
  await expect(leaderboard.getByText('No ranked players yet.',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByTestId('play-community').getByRole('button')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('resumed-game-community-and-leaderboard.png')});
  const pass=page.getByTestId('play-pass').getByRole('button');
  await pass.scrollIntoViewIfNeeded();
  await expect(pass).toBeInViewport({ratio:1});
  await pass.click();
  await capturePassAndPlaySetup(page,info.outputPath('resumed-game-setup.png'));
  await confirmPassAndPlay(page);
  const cell=page.getByRole('button',{name:'Cell 1',exact:true});
  await expect(cell).toBeEnabled();
  await expect(cell).toBeInViewport({ratio:1});
  await expect(page.getByTestId('game-stage')).toBeVisible();
  await expect(page.locator('html')).not.toHaveAttribute('data-catalog-during-game-login','true');
  await page.screenshot({path:info.outputPath('resumed-game-opening-board.png')});
});

test('a permanent community link resumes at the active match after guest login',async({page,request},info)=>{
  const gameId=await createGame(request,uniqueName('Community link'));
  const response=await request.get('/games/'+gameId);
  expect(response.ok()).toBeTruthy();
  const {game_code}=await response.json();
  expect(game_code).toMatch(/^community-link/);
  const path='/community/'+game_code;

  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  const guest=login.getByRole('button',{name:'Play as guest',exact:true});
  await page.goto(path).then(()=>expect(login).toBeVisible());
  await expect(guest).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('community-link-login.png')});
  const name=login.getByRole('textbox');
  await guest.click().then(()=>expect(name).toBeInViewport({ratio:1}));
  await name.fill('Community guest');
  const continueAsGuest=login.getByRole('button',{name:'Continue as guest',exact:true});
  await expect(continueAsGuest).toBeEnabled();
  await expect(continueAsGuest).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('community-link-guest-details.png')});
  const joined=page.waitForResponse(response=>response.request().method()==='POST'&&
    new URL(response.url()).pathname==='/matches'+path);
  // The login dialog closes before the Community route finishes joining.
  // Keep both navigation checkpoints on the assigned board.
  const turn=page.getByTestId('community-turn');
  const board=page.getByTestId('game-stage').locator('svg').first();
  const ready=async()=>{
    await turn.waitFor({state:'visible'});
    await board.waitFor({state:'visible'});
  };
  await continueAsGuest.click().then(ready);
  const first=await (await joined).json();
  expect(first.target_player_count).toBe(2);
  expect(first.community_player_index).toEqual(expect.any(Number));
  expect([0,1]).toContain(first.community_player_index);
  const cell=page.getByRole('button',{name:'Cell 1',exact:true});
  async function captureBoard(checkpoint:string,seat:number=first.community_player_index){
    const yourTurn=first.turn_of_player_indices.includes(seat);
    await expect(turn.getByText(`Community match · You play as Player ${seat+1}`,{exact:true})).toBeInViewport({ratio:1});
    await expect(turn.getByText(yourTurn?'Your turn':'Waiting for another player',{exact:true})).toBeInViewport({ratio:1});
    await expect(board).toBeInViewport({ratio:1});
    const cells=page.getByTestId('game-stage').getByRole('button',{name:/^Cell [1-9]$/});
    await expect(cells).toHaveCount(yourTurn?9:0);
    await expect(page.getByTestId('history-hint')).toHaveCount(yourTurn?1:0);
    if(yourTurn)await expect(cell).toBeEnabled();
    else await expect(cell).toHaveCount(0);
    await page.screenshot({path:info.outputPath(`community-${checkpoint}.png`)});
  }
  await captureBoard('after-login');
  await expect(page).toHaveURL(new RegExp(path+'$'));

  const rejoined=page.waitForResponse(response=>response.request().method()==='POST'&&
    new URL(response.url()).pathname==='/matches'+path);
  await page.reload().then(ready);
  expect(await (await rejoined).json()).toMatchObject({
    id:first.id,community_player_index:first.community_player_index,
    turn_of_player_indices:first.turn_of_player_indices,
  });
  await captureBoard('after-reload');

  // The real guest's seat varies with the account and game IDs. After checking
  // both live joins, show the other side of the same public opening too.
  const otherSeat=1-first.community_player_index;
  const opposite={...first,community_player_index:otherSeat};
  await page.route(url=>url.pathname==='/matches'+path||url.pathname==='/matches/'+first.id,
    route=>route.fulfill({json:opposite}));
  await page.reload().then(ready);
  await captureBoard('opposite-seat-preview',otherSeat);
});

test('the legacy single-player route stays locked while signed out',async({page,baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Account checks require a disposable loopback server.');
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  await page.goto('/portal#local').then(()=>expect(login).toBeVisible());
  for(const mode of ['Pass and play','Practice with a computer']){
    await expect(page.getByRole('button',{name:mode,exact:true})).toHaveCount(0);
  }
  await expect(page).toHaveURL(/#local$/);
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
});
