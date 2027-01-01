import {capturePassAndPlaySetup,confirmPassAndPlay,expectPaintedMarks,showFully,currentMatchId,ensureMatchDetailsClosed,ensureMatchDetailsOpen,createGame,createUser,createUserWithFixedAvatar,loginAs,uniqueName,chooseComputerDifficulty} from './helpers';
import {test,expect} from '@playwright/test';

test.use({serviceWorkers:'allow'});

const headers=(user:any)=>({'X-User-Id':user.id,'X-User-Password':user.password});

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Cloud save checks require a disposable loopback server.');
});

for(const source of ['bundled','downloaded'])test(`pass-and-play keeps offline turns through restart and resumes from cloud on another device (${source})`,async({page,request,context,browser,baseURL,isMobile,hasTouch},info)=>{
  test.setTimeout(90000);
  // Keep the wrapping title and portrait stable. Both affect the sampled
  // palette of the play buttons even when their pixels are unchanged.
  const createOwner=source==='downloaded'?createUserWithFixedAvatar:createUser;
  const owner=await createOwner(request,uniqueName('Cloud handoff owner'));
  const stranger=await createUser(request,uniqueName('Cloud handoff stranger'));
  const title=`Cloud offline game ${info.project.name}-handoff-round-${info.repeatEachIndex}-try-${info.retry}`;
  const gameId=source==='downloaded'?await createGame(request,title):null;
  await loginAs(page,owner);
  // The leaderboard changes how far the play options can scroll. Wait for
  // the downloaded game's ranking before centering the pass-and-play button.
  if(gameId){
    const leaderboard=page.getByTestId('game-leaderboard');
    const ranking=leaderboard.getByText('No ranked players yet.',{exact:true});
    await page.goto(`/portal#game=${gameId}`).then(()=>expect(ranking).toBeVisible());
    await showFully(leaderboard);
    await page.screenshot({path:info.outputPath('cloud-downloaded-leaderboard.png')});
  }else await page.goto('/portal#local');
  const pass=page.getByRole('button',{name:'Pass and play',exact:true});
  await showFully(pass);
  await pass.click();
  await capturePassAndPlaySetup(page,info.outputPath('cloud-pass-and-play-setup.png'));
  await confirmPassAndPlay(page);
  const openingCell=page.getByRole('button',{name:'Cell 1',exact:true});
  await expect(openingCell).toBeEnabled();
  await expect(openingCell).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Cell 9',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('cloud-opening-board.png')});
  const id=await currentMatchId(page);
  await ensureMatchDetailsOpen(page);
  const savedLabel=page.getByText('Saved in the cloud',{exact:true});
  await expect(savedLabel).toBeVisible();
  await showFully(savedLabel);
  await expect(savedLabel).toBeInViewport({ratio:1});
  // The finished board also offers Share behind the open drawer.
  const share=page.getByRole('dialog',{name:'Match details',exact:true}).getByRole('button',{name:'Share match',exact:true});
  await showFully(share);
  await expect(share).toBeEnabled();
  await expect(page.getByRole('button',{name:'Join match',exact:true})).toHaveCount(0);
  await page.evaluate(async()=>{await navigator.serviceWorker.ready;});
  await expect.poll(()=>page.evaluate(()=>!!navigator.serviceWorker.controller)).toBe(true);

  await context.setOffline(true);await ensureMatchDetailsClosed(page);
  for(const [index,cell] of [1,4,2].entries()){
    await page.getByRole('button',{name:`Cell ${cell}`,exact:true}).click()
      .then(()=>expectPaintedMarks(page,index+1));
  }
  const board=page.getByTestId('game-stage');
  const crosses=board.getByRole('img',{name:'X',exact:true});
  const circle=board.getByRole('img',{name:'O',exact:true});
  await expect(crosses).toHaveCount(2);
  await expect(circle).toBeInViewport({ratio:1});
  await ensureMatchDetailsOpen(page);
  const pending=page.getByText('Saved locally · waiting to sync',{exact:true});
  await expect(pending).toBeVisible();
  await showFully(pending);
  await expect(pending).toBeInViewport({ratio:1});
  await expect(page.getByText(/3 moves/)).toBeVisible();
  await page.reload().then(()=>expect(crosses).toHaveCount(2)).then(()=>expectPaintedMarks(page,3));
  await ensureMatchDetailsClosed(page);
  await expect(circle).toBeInViewport({ratio:1});
  const resumedCell=page.getByRole('button',{name:'Cell 5',exact:true});
  await expect(resumedCell).toBeVisible();
  await expect(resumedCell).toBeEnabled();
  await expect(resumedCell).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('offline-restarted-board.png')});
  await ensureMatchDetailsOpen(page);
  await expect(page.getByText(/3 moves/)).toBeVisible();
  await expect(page.getByText('Saved locally · waiting to sync',{exact:true})).toBeVisible();
  await showFully(pending);
  await expect(pending).toBeInViewport({ratio:1});
  await expect(page.getByText(/3 moves/)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('offline-private-save.png')});
  await context.setOffline(false);
  await ensureMatchDetailsOpen(page);
  await expect(page.getByText('Saved in the cloud',{exact:true})).toBeVisible({timeout:30000});
  await showFully(savedLabel);
  await expect(savedLabel).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('synced-private-save.png')});
  // The instructions action can push sharing below the saved status.
  // Keep both views after reconnect and after the other device finishes.
  await showFully(share);
  await expect(share).toBeEnabled();
  await page.screenshot({path:info.outputPath('synced-private-share.png')});
  const saved=await request.get(`/matches/${id}`,{headers:headers(owner)});
  expect(saved.ok(),await saved.text()).toBeTruthy();
  expect(await saved.json()).toMatchObject({match_kind:'pass_and_play',move_count:3,single_player_state:{move_count:3}});
  expect((await (await request.get(`/matches/${id}`)).json()).single_player_state).toBeNull();
  expect((await request.get(`/matches/${id}`,{headers:headers(stranger)})).status()).toBe(200);
  expect((await request.post(`/matches/${id}/join`,{headers:headers(stranger)})).ok()).toBeFalsy();
  const other=await browser.newContext({baseURL,viewport:page.viewportSize()!,isMobile,hasTouch});
  try{
    const second=await other.newPage();
    await loginAs(second,owner);
    await second.goto(`/portal#match=${id}`)
      .then(()=>expect(second.getByTestId('game-stage').getByRole('img',{name:'X',exact:true})).toHaveCount(2,{timeout:30000}))
      .then(()=>expectPaintedMarks(second,3));
    await expect(second.getByRole('button',{name:'Cell 5',exact:true})).toBeEnabled();
    await expect(second.getByRole('button',{name:'Cell 5',exact:true})).toBeInViewport({ratio:1});
    await second.screenshot({path:info.outputPath('cloud-resumed-board.png')});
    await ensureMatchDetailsOpen(second);
    const resumed=second.getByText(/3 moves/);
    await resumed.scrollIntoViewIfNeeded();
    await expect(resumed).toBeInViewport({ratio:1});
    await ensureMatchDetailsClosed(second);
    for(const [index,cell] of [5,3].entries()){
      const target=second.getByRole('button',{name:`Cell ${cell}`,exact:true});
      // The gallery samples both devices. Let the original device receive
      // each turn before the next move can replace it in the cloud.
      const count=index+4;
      const original=page.getByTestId('match-details').getByText(new RegExp('^'+count+' moves'));
      await target.click().then(()=>expectPaintedMarks(second,count))
        .then(()=>original.waitFor({state:'visible',timeout:30000}));
      await showFully(original);
      await page.screenshot({path:info.outputPath(`cloud-received-${count}.png`)});
      await expect(target).toHaveCount(0);
      if(count===4){
        const winningCell=second.getByRole('button',{name:'Cell 3',exact:true});
        await expect(winningCell).toBeEnabled();
        await expect(winningCell).toBeInViewport({ratio:1});
        await second.screenshot({path:info.outputPath('cloud-four-move-board.png')});
      }
    }
    const actions=second.getByTestId('finished-board-actions');
    await expect(actions.getByTestId('finished-board-outcome')).toContainText(`Winner: ${owner.display_name}`);
    for(const name of ['Play again','Share match']){
      await expect(actions.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
    }
    await second.screenshot({path:info.outputPath('cloud-finished-board.png')});
    await ensureMatchDetailsOpen(second);
    const outcome=second.getByTestId('match-outcome');
    await outcome.scrollIntoViewIfNeeded();
    await expect(outcome).toBeInViewport({ratio:1});
    const synced=second.getByText('Saved in the cloud',{exact:true});
    await expect(synced).toBeVisible({timeout:30000});
    await synced.scrollIntoViewIfNeeded();
    await expect(synced).toBeInViewport({ratio:1});
    const finished=await request.get(`/matches/${id}`,{headers:headers(owner)});
    expect(await finished.json()).toMatchObject({status:'over',move_count:5,single_player_state:{move_count:5}});
    await second.screenshot({path:info.outputPath('cloud-save-another-device.png')});
    const secondShare=second.getByRole('dialog',{name:'Match details',exact:true}).getByRole('button',{name:'Share match',exact:true});
    await showFully(share);
    await showFully(secondShare);
    await expect(share).toBeEnabled();
    await expect(secondShare).toBeEnabled();
    await expect(share).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('finished-private-share.png')});
    await second.screenshot({path:info.outputPath('finished-private-share-other-device.png')});
  }finally{await other.close();}
});

test('a spectator can watch a cloud-saved computer match via its share button',async({page,request,browser,isMobile,hasTouch},info)=>{
  const owner=await createUser(request,uniqueName('Cloud computer owner'));
  await loginAs(page,owner);
  const start=page.getByRole('button',{name:'Practice with a computer',exact:true});
  // The gallery records navigation before the first click waits for its target.
  await page.goto('/portal#local').then(()=>expect(start).toBeInViewport({ratio:1}));
  await expect(page.getByRole('button',{name:'Pass and play',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('cloud-computer-start.png')});
  // Give the computer the first move with a repeatable practice seed.
  // Verify the spectator receives the played position, even on a cold load.
  const random=await page.evaluateHandle(()=>Math.random);
  await page.evaluate(()=>{Math.random=()=>0.75;});
  const mark=page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true});
  await start.click();
  const difficulty=page.getByRole('dialog',{name:'Computer difficulty',exact:true});
  for(const name of ['Easy','Medium','Hard'])await expect(difficulty.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('cloud-computer-difficulty.png')});
  await difficulty.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page).toHaveURL(/#local$/);
  await expect(mark).toHaveCount(0);
  await start.click()
    .then(()=>chooseComputerDifficulty(page))
    .then(()=>expect(mark).toBeVisible({timeout:30000})).then(()=>expectPaintedMarks(page,1));
  await random.evaluate(original=>{Math.random=original;});
  await random.dispose();
  await ensureMatchDetailsOpen(page);
  await expect(page.getByText('Saved in the cloud',{exact:true})).toBeVisible({timeout:30000});
  const id=await currentMatchId(page);
  const response=await request.get(`/matches/${id}`,{headers:headers(owner)});
  expect(response.ok(),await response.text()).toBeTruthy();const match=await response.json();
  expect(match.match_kind).toBe('computer');
  expect(match.single_player_state.computer_difficulty).toBe('easy');
  expect(match.players.filter((player:any)=>player.kind==='human').map((player:any)=>player.user_id)).toEqual([owner.id]);
  expect(match.players.some((player:any)=>player.kind==='computer')).toBe(true);
  expect(match.invite_code).toMatch(/^[a-z]+$/);
  const share=page.getByRole('button',{name:'Share match',exact:true});
  await showFully(share);
  await expect(share).toBeEnabled();
  expect((await (await request.get(`/matches/${id}`)).json()).single_player_state).toBeNull();
  await page.evaluate(()=>{
    Object.defineProperty(navigator,'share',{configurable:true,value:async(data:ShareData)=>{
      document.documentElement.dataset.sharedMatch=data.url;
    }});
  });
  await share.click();
  await expect(page.locator('html')).toHaveAttribute('data-shared-match',page.url());
  // A browser without Web Share confirms the clipboard copy as a status message.
  await page.evaluate(()=>{Object.defineProperty(navigator,'share',{configurable:true,value:undefined});});
  await share.click();
  await ensureMatchDetailsClosed(page);
  await expect(page.getByRole('status').filter({hasText:'Invite link copied.'})).toBeVisible();
  await expect(page.getByRole('alert').filter({hasText:'Invite link copied.'})).toHaveCount(0);
  const spectator=await browser.newPage({viewport:page.viewportSize()!,isMobile,hasTouch});
  try{
    await loginAs(spectator,await createUser(request,uniqueName('Cloud computer spectator')));
    const sharedMark=spectator.getByTestId('game-stage').getByRole('img',{name:'X',exact:true});
    await spectator.goto(page.url()).then(()=>expect(sharedMark).toBeVisible({timeout:30000}))
      .then(()=>expectPaintedMarks(spectator,1));
    await expect(sharedMark).toBeInViewport({ratio:1});
    await expect(spectator.getByTestId('game-stage')).toBeVisible();
    await expect(spectator.getByTestId('game-stage').locator('[role="button"][aria-disabled="false"]')).toHaveCount(0);
    await spectator.screenshot({path:info.outputPath('cloud-computer-spectator-board.png')});
  }finally{await spectator.close();}
  await expect(page.getByRole('status').filter({hasText:'Invite link copied.'})).toHaveCount(0,{timeout:8000});
});
