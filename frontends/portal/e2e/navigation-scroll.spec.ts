import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {capturePassAndPlaySetup,confirmPassAndPlay,expectCompactPuzzle,showFully,selectDrawerItem,createGame,createUser,loginAs,uniqueName} from './helpers';
import {test,expect} from '@playwright/test';

test('destination navigation resets scrolling after a long saved-game list without a footer',async({page,request,baseURL},info)=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Navigation checks require a disposable loopback server.');
  await loginAs(page,await createUser(request,uniqueName('Navigation owner')));
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const pass=page.getByRole('button',{name:'Pass and play',exact:true});
  const saves=page.getByRole('button',{name:'Open match',exact:true});
  for(let i=0;i<3;i++){
    await page.goto('/portal#local').then(()=>expect(pass).toBeEnabled()).then(()=>expect(saves).toHaveCount(i));
    const board=page.getByTestId('game-stage').locator('svg').first();
    await pass.click();
    if(i===0){
      await capturePassAndPlaySetup(page,info.outputPath('saved-list-first-setup.png'));
    }
    await confirmPassAndPlay(page).then(()=>board.waitFor());
    await expect(board).toBeInViewport({ratio:1});
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  }
  await page.goto('/portal#local').then(()=>expect(saves).toHaveCount(3));
  await expect(page.getByRole('button',{name:'Preferences',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Privacy',exact:true})).toHaveCount(0);
  await expect(page.getByText('● Online',{exact:true})).toHaveCount(0);
  // The three saves form one horizontal row and fit without scrolling on desktop.
  const viewport=page.viewportSize()!;
  await page.setViewportSize({...viewport,height:390});
  const practice=page.getByRole('button',{name:'Practice with a computer',exact:true});
  await practice.evaluate(node=>node.scrollIntoView({block:'end',behavior:'instant'}));
  await expect(practice).toBeInViewport({ratio:1});
  await expect(page.getByRole('heading',{name:'Single-player matches',exact:true})).not.toBeInViewport();
  await page.screenshot({path:info.outputPath('scrolled-local-matches-short-viewport.png')});
  await selectDrawerItem(page,'matches');
  // Check the reset immediately, but take the first gallery sample only
  // after the cloud index has stopped shifting the saved-game row.
  const matches=page.getByRole('heading',{name:'Matches',exact:true});
  await expect(matches).toBeInViewport({ratio:1})
    .then(()=>expect(saves).toHaveCount(3))
    .then(()=>expect(page.getByText('Loading…',{exact:true})).toHaveCount(0));
  await expect(matches).toBeInViewport({ratio:1});
  await expect(page.getByRole('textbox',{name:'Match code or link',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('matches-scroll-reset-short-viewport.png')});
  await page.setViewportSize(viewport);
  // Opening a dialog retains the page underneath; switching destinations does not.
  await selectDrawerItem(page,'account');
  const close=page.getByRole('button',{name:'Close dialog',exact:true});
  await expect(close).toBeInViewport({ratio:1});
  await close.click();
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeInViewport({ratio:1});
  await page.goto('/portal#local').then(()=>expect(saves).toHaveCount(3));
  const challenge=page.getByTestId('daily-seed-card');
  await page.goto('/portal#settings').then(()=>challenge.locator('img').first().evaluate((image:HTMLImageElement)=>image.decode()));
  // The retired route opens at the top of Games. On a 390px-high screen
  // the game details action is below the cover, so check the reset before scrolling.
  await expect(page.getByRole('combobox',{name:'Search games',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('games-scroll-reset-after-settings-route.png')});
  const recent=page.getByTestId('recentGames');
  // Center the card body so the artwork and the separate action both fit.
  await showFully(recent.getByRole('link'));
  await expect(recent.getByRole('button',{name:/^Game details: /})).toBeInViewport({ratio:1});
  await expect(page.getByRole('heading',{name:'Preferences',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('games-scroll-reset-recently-played.png')});
  // Inserting Recently played used to leave a second puzzle above the
  // challenge. The extra card can be outside the phone viewport.
  const puzzle=page.getByTestId('daily-puzzle-card');
  await expect(puzzle).toHaveCount(1);
  await showFully(puzzle);
  await expect(puzzle.getByTestId('play-puzzle')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('games-scroll-reset-puzzle.png')});
  await showFully(challenge.getByTestId('daily-seed-play'));
  await expect(challenge.getByTestId('daily-seed-play')).toBeInViewport({ratio:1});
  await expect(puzzle).toHaveCount(1);
  await page.screenshot({path:info.outputPath('games-scroll-reset-challenge.png')});
});

test('game details keep all play options reachable at tablet widths',async({page,request,baseURL},info)=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Navigation checks require a disposable loopback server.');
  const game=await createGame(request,uniqueName('Tablet scroll fixture'));
  await loginAs(page,await createUser(request,uniqueName('Tablet scroll player')));
  await page.setViewportSize({width:820,height:1180});
  // The leaderboard loads independently of the play options. Include it
  // in the first tall-tablet capture before testing the shorter viewport.
  const ranking=page.getByText('No ranked players yet.',{exact:true});
  await page.goto(`/portal#game=${game}`).then(()=>ranking.waitFor({state:'visible'}))
    .then(()=>expectCompactPuzzle(page,'→','overview'));
  const scroll=page.getByTestId('game-detail-scroll');
  const pass=page.getByTestId('play-pass').getByRole('button');
  const random=page.getByTestId('play-random').getByRole('button');
  const community=page.getByTestId('play-community').getByRole('button');
  await expect(pass).toBeInViewport({ratio:1});
  await expect(random).toBeInViewport({ratio:1});
  for(const mode of ['computer','online']){
    await expect(page.getByTestId('play-'+mode).getByRole('button')).toBeInViewport({ratio:1});
  }
  await expect(community).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('tall-tablet-play-options.png')});
  const first=await page.getByTestId('play-computer').boundingBox();
  const second=await page.getByTestId('play-pass').boundingBox();
  expect(second!.y-first!.y).toBeLessThan(285);

  // A shorter viewport still has to scroll all the way past the second row.
  await page.setViewportSize({width:820,height:390}).then(()=>expectCompactPuzzle(page,'→','overview'));
  await expect(random).not.toBeInViewport({ratio:1});
  await showFully(pass);
  await expect(random).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('short-tablet-second-play-row.png')});
  const area=(await scroll.boundingBox())!;
  await page.mouse.move(area.x+area.width/2,area.y+area.height/2);
  await page.mouse.wheel(0,1500);
  await expect(community).toBeInViewport({ratio:1});
  await expect(community).toBeEnabled();
  await expect(ranking).toBeInViewport({ratio:1});
  await expect.poll(()=>scroll.evaluate(node=>Math.abs(node.scrollHeight-node.clientHeight-node.scrollTop))).toBeLessThan(2);
  await page.screenshot({path:info.outputPath('short-tablet-community-and-leaderboard.png')});
});
