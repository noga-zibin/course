import {capturePassAndPlaySetup,confirmPassAndPlay,expectCompactPuzzle,expectTurnName,expectPaintedMarks,showFully,stubEmptyInbox} from './helpers';
import {currentMatchId,createGame,createUser,createUserWithFixedAvatar,loginAs,submitGameFixture,uniqueName} from './helpers';
import fs from 'node:fs';
import path from 'node:path';
import {test,expect,type Page,type APIRequestContext} from '@playwright/test';

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Match menu checks require a disposable loopback server.');
});
const historyIds=['history-start','history-previous','history-play','history-next','history-end'];
const matchMenu=(page:Page)=>page.getByRole('dialog',{name:'Match menu',exact:true});
const matchDetails=(page:Page)=>page.getByRole('dialog',{name:'Match details',exact:true});
async function openPlayOption(page:Page,id:string,mode:'pass'|'online'){
  const name=mode==='pass'?'Pass and play':'Invite your friends to play';
  const action=page.getByTestId('play-'+mode).getByRole('button',{name,exact:true});
  // Center only after the final card has extended the scrollable content.
  const ranking=page.getByTestId('game-leaderboard');
  await page.goto(`/portal#game=${id}`).then(()=>Promise.all([
    expect(action).toBeEnabled(),expect(ranking).toBeVisible(),
    expectCompactPuzzle(page,'→','overview'),
  ]));
  await action.scrollIntoViewIfNeeded();
  await expect(action).toBeInViewport({ratio:1});
  return action;
}

async function assertBoardUnchanged(page:Page){
  const current=await page.getByTestId('game-stage').evaluate(node=>{
    const previous=(window as any).__menuBoard;
    const box=node.getBoundingClientRect();
    return {same:previous.svg===node.querySelector('svg'),box:{x:box.x,y:box.y,width:box.width,height:box.height},previous:previous.box};
  });
  expect(current.same).toBe(true);
  for(const key of ['x','y','width','height'] as const)expect(Math.abs(current.box[key]-current.previous[key])).toBeLessThan(1);
}
async function rememberBoard(page:Page){
  await page.getByTestId('game-stage').evaluate(node=>{
    const box=node.getBoundingClientRect();(window as any).__menuBoard={svg:node.querySelector('svg'),box:{x:box.x,y:box.y,width:box.width,height:box.height}};
  });
}

for(const width of [390,1440])test(`match keeps its fitted board unchanged beneath a closable menu and floating remote at ${width}px`,async({page,request},info)=>{
  await stubEmptyInbox(page);
  // Keep a long unbroken identifier without changing the narrow roster wrap on each run.
  const owner=await createUserWithFixedAvatar(request,'Menu owner 1798652759543-7293857130220');
  // Keep the long, wrapping title stable on the narrow game details screen.
  const gameId=await createGame(request,`Match menu game for ${info.project.name} at ${width}px · ${info.repeatEachIndex}-${info.retry}`);
  const response=await request.get(`/games/${gameId}`);expect(response.ok(),await response.text()).toBeTruthy();
  const game=await response.json();
  await page.setViewportSize({width,height:width===390?667:900});await loginAs(page,owner);
  const pass=await openPlayOption(page,game.id,'pass');
  await showFully(page.getByTestId('game-leaderboard'));
  await expect(page.getByTestId('play-community').getByRole('button')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath(`menu-game-community-and-leaderboard-${width}.png`)});
  await showFully(pass);
  await pass.click();
  await capturePassAndPlaySetup(page,info.outputPath(`menu-pass-setup-${width}.png`));
  await confirmPassAndPlay(page);
  const menu=page.getByTestId('match-menu-button'),group=page.getByTestId('match-floating-controls');
  const title=page.getByRole('heading',{name:game.name,exact:true});
  const firstCell=page.getByRole('button',{name:'Cell 1',exact:true});
  await expect(firstCell).toBeVisible();
  for(const destination of ['games','matches'])await expect(page.getByTestId('header-'+destination)).toHaveCount(0);
  await expect(group).toHaveCount(1);await expect(group.getByRole('button')).toHaveCount(9);
  const infoButton=group.getByTestId('match-details-button');
  await expect(infoButton).toHaveAccessibleName('Match details');
  await expect(group.getByTestId('toolbar-back')).toHaveAccessibleName('Back');
  await expect(group.getByTestId('toolbar-agent')).toHaveCount(0);
  await expect(group.getByTestId('toolbar-match-chat')).toHaveCount(0);
  await expect(group.getByTestId('toolbar-store')).toHaveCount(0);
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  if (width === 1440) {
    for (const id of ['toolbar-brand','history-status']) {
      const box = await group.getByTestId(id).boundingBox();
      expect(box).not.toBeNull();
      expect(Math.abs(box!.x + box!.width / 2 - width / 2)).toBeLessThan(2);
    }
    await expect(group.getByText('Back to games',{exact:true})).toBeVisible();
  }
  await expect(group.getByRole('button',{name:'Back to matches',exact:true})).toHaveCount(0);
  await expect(group.getByTestId('history-status')).toHaveCSS('overflow-wrap','anywhere');
  expect(await group.evaluate(node=>node.getBoundingClientRect().right)).toBeLessThanOrEqual(await page.evaluate(()=>document.documentElement.clientWidth));
  await expect(page.getByText('Your turn',{exact:true})).toHaveCount(0);
  await expect(page.getByText('Game in progress',{exact:true})).toHaveCount(0);
  await expect(menu).toHaveAccessibleName('Match menu');await expect(menu).toHaveAttribute('aria-expanded','false');
  await expect(page.getByTestId('drawer-items')).toHaveCount(0);await expect(title).toHaveCount(0);
  await expect(page.getByRole('button',{name:'How to play',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:/^(?:Focus mode|Exit focus mode|← Previous|Next →|Live board)$/})).toHaveCount(0);
  await expect(page.getByTestId('board-input-pending')).toHaveCount(0);
  await expect(firstCell).toHaveAttribute('aria-disabled','false');
  await expect(firstCell).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath(`menu-opening-board-${width}.png`)});
  await firstCell.click().then(()=>expectPaintedMarks(page,1));
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
  await expect(page.getByTestId('history-previous')).toBeEnabled();
  await rememberBoard(page);const matchUrl=page.url();
  await menu.focus();await page.keyboard.press('Enter');
  await expect(group).toHaveCount(0);await expect(matchMenu(page)).toBeVisible();
  await expect(matchMenu(page).getByTestId('portal-dialog-scroll')).toHaveCSS('scrollbar-gutter','stable');
  await expect(matchMenu(page).getByTestId('drawer-items')).toBeVisible();
  await expect(title).toHaveCount(0);
  await expect(matchMenu(page).getByRole('button',{name:'Share match',exact:true})).toHaveCount(0);
  await expect(matchMenu(page).getByRole('button',{name:'Close dialog',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath(`board-match-menu-${width}.png`)});
  await matchMenu(page).getByRole('button',{name:'Close dialog',exact:true}).click();
  await infoButton.focus();await page.keyboard.press('Enter');
  await expect(matchDetails(page)).toBeVisible();
  await expect(title).toBeVisible();
  await expect(page.getByTestId('drawer-items')).toHaveCount(0);
  await expect(page.getByTestId('match-code')).toHaveCount(0);
  await assertBoardUnchanged(page);
  await expect(matchDetails(page).getByTestId('match-details').getByText(owner.display_name,{exact:true})).toBeVisible();
  await expect(matchDetails(page).getByText('Player 2',{exact:true})).toBeVisible();
  await expect(matchDetails(page).getByText('1 move · 2 players · Pass and play',{exact:true})).toBeVisible();
  await expect(matchDetails(page).getByText('Game in progress',{exact:true})).toBeVisible();
  await expect(matchDetails(page).getByText('Current turn',{exact:true})).toBeVisible();
  const moveCount=matchDetails(page).getByText('1 move · 2 players · Pass and play',{exact:true});
  await moveCount.scrollIntoViewIfNeeded();
  await expect(moveCount).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath(`menu-move-count-${width}.png`)});
  const currentTurn=matchDetails(page).getByText('Current turn',{exact:true});
  await currentTurn.scrollIntoViewIfNeeded();
  await expect(currentTurn).toBeInViewport({ratio:1});
  const share=matchDetails(page).getByRole('button',{name:'Share match',exact:true});
  const rules=matchDetails(page).getByRole('button',{name:'How to play',exact:true});
  await showFully(share);
  await expect(rules).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath(`menu-detail-actions-${width}.png`)});
  await rules.click();
  await expect(page.getByTestId('game-instructions')).toContainText(game.game_logic_rules);
  await expect(page.getByTestId('game-instructions')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath(`menu-rules-${width}.png`)});
  await page.getByRole('dialog',{name:'How to play',exact:true}).getByRole('button',{name:'Close dialog',exact:true}).click();
  await matchDetails(page).getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(menu).toHaveAttribute('aria-expanded','false');await assertBoardUnchanged(page);
  await infoButton.click();await expect(matchDetails(page)).toBeVisible();
  await matchDetails(page).getByRole('button',{name:'How to play',exact:true}).click();
  await expect(page.getByRole('dialog',{name:'How to play',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(matchDetails(page).getByRole('button',{name:'How to play',exact:true})).toBeVisible();
  await matchDetails(page).getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(matchDetails(page)).toHaveCount(0);await expect(menu).toHaveAttribute('aria-expanded','false');
  await expect(title).toHaveCount(0);await expect(page.getByTestId('drawer-items')).toHaveCount(0);
  await assertBoardUnchanged(page);await expect(page.getByTestId('history-previous')).toBeEnabled();
  await menu.click();await expect(matchMenu(page)).toBeVisible();
  await matchMenu(page).getByRole('button',{name:'Close dialog',exact:true}).focus();await page.keyboard.press('Space');
  await expect(matchMenu(page)).toHaveCount(0);await assertBoardUnchanged(page);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();expect(page.url()).toBe(matchUrl);
  await page.screenshot({path:info.outputPath(`board-and-remote-${width}.png`)});
  // A restored toolbar can precede the board. The empty loading grid
  // also has no Cell 1, so wait for the saved move before the checkpoint.
  await page.reload().then(()=>expectPaintedMarks(page,1));
  await expect(menu).toHaveAttribute('aria-expanded','false');
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
  if(width===1440){
    for(const remoteWidth of [280,390,650,768]){
      await page.setViewportSize({width:remoteWidth,height:900});
      await expect(page.getByTestId('header-games')).toHaveCount(0);
      const brand=group.getByTestId('toolbar-brand');
      if(remoteWidth===280)await expect(brand).toHaveCount(0);
      else await expect(brand).toBeInViewport({ratio:1});
      await expect(group.getByTestId('toolbar-account')).toBeInViewport({ratio:1});
      await expect(brand.getByText('BuildPlay',{exact:true})).toHaveCount(0);
      await expect.poll(async()=>{
        const menuBox=await menu.boundingBox(),remote=await page.getByTestId('history-start').boundingBox();
        if(!menuBox||!remote)return null;
        return remote.y>=menuBox.y+menuBox.height;
      }).toBe(remoteWidth<640);
      await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(`board-and-remote-resized-${remoteWidth}.png`)});
    }
    await menu.click();await page.getByTestId('header-matches').click();
    await expect(page.getByRole('button',{name:'Open match',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('menu-return-to-matches.png')});
    await menu.click();
    await expect(page.getByTestId('header-matches')).toHaveAttribute('aria-current','page');
  }
});

test('a focused portrait match keeps opted-in zoom controls within reach',async({page,request},info)=>{
  // Varying digits in the first field change the sampled palette of the
  // entire setup dialog. Keep the long name and the focused second field.
  const owner=await createUserWithFixedAvatar(request,'Zoom player 1234567890123-1234567890123');
  const fixture=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../../games/declarative/tictactoe.json'),'utf8'));
  fixture.name=uniqueName('Zoom board');
  fixture.declarative_ui.viewport.camera_controls=true;
  const id=await submitGameFixture(request,fixture);
  await page.setViewportSize({width:390,height:844});
  await loginAs(page,owner);
  const pass=await openPlayOption(page,id,'pass');
  await showFully(page.getByTestId('game-leaderboard'));
  await page.screenshot({path:info.outputPath('portrait-zoom-game-leaderboard.png')});
  await showFully(pass);
  await pass.click();
  await capturePassAndPlaySetup(page,info.outputPath('portrait-zoom-pass-setup.png'));
  await confirmPassAndPlay(page);
  const stage=page.getByTestId('game-stage');
  const cell=stage.getByRole('button',{name:'Cell 1',exact:true});
  await expect(cell).toBeVisible();
  await expectTurnName(page,owner.display_name);
  const canvas=stage.locator('svg').first();
  const fitted=await canvas.getAttribute('viewBox');
  const zoom=stage.getByRole('button',{name:'Zoom in',exact:true});
  await expect(zoom).toBeInViewport({ratio:1});
  await expect(cell).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('portrait-board-fitted.png')});
  await zoom.click();
  await expect(canvas).not.toHaveAttribute('viewBox',fitted!);
  const reset=stage.getByRole('button',{name:'Reset board view',exact:true});
  await expect(reset).toBeInViewport({ratio:1});
  await expect(stage.getByRole('button',{name:'Zoom out',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('portrait-board-zoomed.png')});
  await reset.click();
  await expect(canvas).toHaveAttribute('viewBox',fitted!);
  await expect(cell).toBeInViewport({ratio:1});
  await cell.click().then(()=>expectPaintedMarks(page,1));
  await expect(cell).toHaveCount(0);
  await expectTurnName(page,'Player 2');
  await page.screenshot({path:info.outputPath('portrait-board-reset-first-move.png')});
});

test('a timed match shows its countdown in live play and explains when time expires',async({page,request},info)=>{
  // This fixture changes mocked HTTP data outside the server. Exercise
  // normal polling when the WebSocket transport is unavailable.
  await page.addInitScript(()=>Object.defineProperty(window,'WebSocket',{value:undefined,configurable:true}));
  const owner=await createUser(request,uniqueName('Timed match owner'));
  const guest=await createUser(request,uniqueName('Timed match guest'));
  const gameId=await createGame(request,uniqueName('Timed match game'));
  const headers=(user:{id:string;password:string})=>({'X-User-Id':user.id,'X-User-Password':user.password});
  const creation=await request.post('/matches',{headers:headers(owner),data:{
    game_id:gameId,match_kind:'multiplayer',target_player_count:2,turn_seconds:60,
  }});
  expect(creation.ok(),await creation.text()).toBeTruthy();
  const {id}=await creation.json();
  const join=await request.post(`/matches/${id}/join`,{headers:headers(guest),data:{}});
  expect(join.ok(),await join.text()).toBeTruthy();
  const started=await join.json();
  expect(started.status).toBe('ongoing');
  const active=started.players.find((player:{player_index:number})=>started.turn_of_player_indices.includes(player.player_index));
  const move=await request.post(`/matches/${id}/moves`,{headers:headers(active.user_id===owner.id?owner:guest),data:{move:{cell:0},expected_move_count:0}});
  expect(move.ok(),await move.text()).toBeTruthy();

  await page.setViewportSize({width:390,height:850});
  await loginAs(page,owner);
  const group=page.getByTestId('match-floating-controls');
  const clock=group.getByTestId('match-turn-clock');
  const mark=page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true});
  await page.goto(`/portal#match=${id}`).then(()=>expectPaintedMarks(page,1));
  await expect(mark).toBeVisible();
  await expect(clock).toBeInViewport({ratio:1});
  await expect(clock).toHaveText(/^\d+:\d{2}$/);
  const currentName=active.user_id===owner.id?guest.display_name:owner.display_name;
  const turn=group.getByTestId('history-status');
  await expect(turn).toHaveText(currentName);
  await expect(turn).toBeInViewport({ratio:1});
  await expect.poll(()=>turn.evaluate(node=>node.scrollHeight<=node.clientHeight+1)).toBe(true);
  const turnBox=(await turn.boundingBox())!;
  expect(turnBox.y+turnBox.height).toBeLessThanOrEqual((await clock.boundingBox())!.y+1);
  await group.getByTestId('history-start').click().then(()=>expectPaintedMarks(page,0));
  await expect(group.getByTestId('history-status')).toHaveText('Move 0 of 1');
  await expect(clock).toHaveCount(0);
  await expect(mark).toHaveCount(0);
  await group.getByTestId('history-end').click().then(()=>expectPaintedMarks(page,1));
  await expect(mark).toBeVisible();
  await expect(clock).toBeInViewport({ratio:1});
  const matchEndpoint=(url:URL)=>url.pathname===`/matches/${id}`;
  await page.route(matchEndpoint,async route=>{
    const response=await route.fetch({headers:{...route.request().headers(),'x-buildplay-version':'0'}});
    const match=await response.json();
    await route.fulfill({response,json:{
      ...match,status:'over',end_reason:'timed_out',turn_deadline:null,turn_of_player_indices:null,
    }});
  });
  await expect(group.getByTestId('history-status')).toHaveText('Time expired');
  await expect(clock).toHaveCount(0);
  await expect(group.getByText('Time expired',{exact:true})).toBeInViewport({ratio:1});
  await expectPaintedMarks(page,1);
  await page.screenshot({path:info.outputPath('timed-match-expired-board.png')});
  await page.getByTestId('match-details-button').click();
  const outcome=matchDetails(page).getByTestId('match-outcome');
  await expect(outcome).toHaveText('Time expired');
  await outcome.scrollIntoViewIfNeeded();
  await expect(outcome).toBeInViewport({ratio:1});
});

test('a multiplayer move blocks board input while the remote can review and leave',async({page,request},info)=>{
  const owner=await createUser(request,uniqueName('Slow move host'));
  const guest=await createUser(request,uniqueName('Slow move guest'));
  const gameId=await createGame(request,uniqueName('Slow move game'));
  const headers=(user:typeof owner)=>({'X-User-Id':user.id,'X-User-Password':user.password});
  const creation=await request.post('/matches',{headers:headers(owner),data:{game_id:gameId,target_player_count:2}});
  expect(creation.ok(),await creation.text()).toBeTruthy();
  const {id}=await creation.json();
  const join=await request.post(`/matches/${id}/join`,{headers:headers(guest),data:{}});
  expect(join.ok(),await join.text()).toBeTruthy();
  const started=await join.json();
  const playerToMove=(match:typeof started)=>match.players.find((player:{player_index:number})=>
    match.turn_of_player_indices.includes(player.player_index)).user_id===owner.id?owner:guest;
  const path=`/matches/${id}/moves`;
  const opening=await request.post(path,{headers:headers(playerToMove(started)),data:{move:{cell:0},expected_move_count:0}});
  expect(opening.ok(),await opening.text()).toBeTruthy();
  await loginAs(page,playerToMove(await opening.json()));
  const stage=page.getByTestId('game-stage');
  const nextCell=stage.getByRole('button',{name:'Cell 3',exact:true});
  await page.goto(`/portal#match=${id}`).then(()=>expect(nextCell).toBeVisible());

  let release!:()=>void, posts=0;
  const held=new Promise<void>(resolve=>{release=resolve;});
  const isMove=(url:URL)=>url.pathname===path;
  await page.route(isMove,async route=>{
    if(route.request().method()!=='POST'){await route.continue();return;}
    posts++;
    await held;
    await route.continue();
  });
  try{
    await expect(nextCell).toBeVisible();
    const cell=await nextCell.boundingBox();
    expect(cell).not.toBeNull();
    await stage.getByRole('button',{name:'Cell 2',exact:true}).click();
    const spinner=stage.getByTestId('sending-move');
    await expect(spinner).toBeVisible();
    await expect(spinner).toHaveAccessibleName('Sending move…');
    await expect(stage.locator('[inert]')).toHaveCount(1);
    const x=cell!.x+cell!.width/2,y=cell!.y+cell!.height/2;
    await page.mouse.click(x,y);
    await page.mouse.move(x,y);
    await page.mouse.down();
    await page.mouse.move(x+25,y+25,{steps:3});
    await page.mouse.up();
    await expect.poll(()=>posts).toBe(1);

    await page.getByTestId('history-previous').click().then(()=>expectPaintedMarks(page,0));
    await expect(page.getByTestId('history-status')).toHaveText('Move 0 of 1');
    await expect(spinner).toBeVisible();
    await page.screenshot({path:info.outputPath('sending-move-history.png')});
    await page.getByTestId('history-end').click().then(()=>expectPaintedMarks(page,1));
    // The live position differs from the first history frame by one mark.
    await expect(spinner).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('sending-move-live.png')});
    await page.getByTestId('match-menu-button').click();
    await matchMenu(page).getByTestId('header-matches').click();
    await expect(page).toHaveURL(/#matches$/);
    await expect(spinner).toHaveCount(0);
    await expect(page.getByText(/Online · pending saves: 1\./)).toBeInViewport({ratio:1});
    const pendingCard=page.getByTestId(`match-card-${id}`);
    await expect(pendingCard.getByRole('button',{name:'Leave',exact:true})).toBeDisabled();
    const pendingMessage=pendingCard.getByText('Sync or resolve pending actions before leaving or deleting this match.',{exact:true});
    await pendingMessage.scrollIntoViewIfNeeded();
    await expect(pendingMessage).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('pending-move-card.png')});

    const acknowledged=page.waitForResponse(response=>isMove(new URL(response.url()))&&response.request().method()==='POST');
    release();
    const reply=await acknowledged;
    expect(reply.ok(),await reply.text()).toBeTruthy();
    await expect(page).toHaveURL(/#matches$/);
    const updatedCard=page.getByTestId('multiplayer-opponent-turn-carousel').getByTestId(`match-card-${id}`);
    await expect(updatedCard.getByRole('button',{name:'Leave',exact:true})).toBeEnabled();
    await updatedCard.getByRole('button',{name:'Open match',exact:true}).scrollIntoViewIfNeeded();
    await expect(updatedCard.getByRole('button',{name:'Open match',exact:true})).toBeInViewport({ratio:1});
    await expect(updatedCard.getByRole('button',{name:'Leave',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('acknowledged-move-card.png')});
    expect(posts).toBe(1);
  }finally{release();}
});

test('floating history remote hides unavailable actions, seeks frames and returns to live after playback',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Remote history owner')));
  const start=page.getByRole('button',{name:'Pass and play',exact:true});
  await page.goto('/portal#local').then(()=>expect(start).toBeInViewport({ratio:1}));
  // Keep the practice seed repeatable so the real computer suggests the same opening.
  const random=await page.evaluateHandle(()=>Math.random);
  await page.evaluate(()=>{Math.random=()=>0.125;});
  try{
    await start.click();
    await capturePassAndPlaySetup(page,info.outputPath('history-pass-and-play-setup.png'));
    await confirmPassAndPlay(page)
      .then(()=>expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible());
  }finally{
    await random.evaluate(original=>{Math.random=original;});
    await random.dispose();
  }
  for(const id of historyIds)await expect(page.getByTestId(id)).toHaveCount(0);
  const hint=page.getByTestId('history-hint'),proceed=page.getByTestId('hint-proceed');
  await expect(hint).toHaveAccessibleName('Suggest a move');
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveAttribute('aria-disabled','false');
  await expect(page.getByTestId('board-input-pending')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('history-opening-board.png')});
  await hint.click();
  await expect(page.getByText('See what the computer would play?')).toBeVisible();
  await expectPaintedMarks(page,0);
  await expect(proceed).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('history-hint-prompt.png')});
  // Capture the suggested move after the preview pulse, before Cancel restores the board.
  await proceed.click()
    .then(()=>expect(page.getByText('Play this move?')).toBeVisible())
    .then(()=>expectPaintedMarks(page,1));
  await expect(proceed).toHaveAccessibleName('Play');
  await expect(proceed).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('history-hint-preview.png')});
  await page.getByRole('button',{name:'Cancel',exact:true}).click();
  await expectPaintedMarks(page,0);
  await expect(page.getByTestId('history-previous')).toHaveCount(0);
  await expect(page.getByTestId('history-status')).toHaveText(/^Current turn|Finished$/);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  for(const [index,cell] of [1,4,2].entries()){
    const target=page.getByRole('button',{name:`Cell ${cell}`,exact:true});await target.click().then(()=>expectPaintedMarks(page,index+1));await expect(target).toHaveCount(0);
    await expect(page.getByTestId('sending-move')).toHaveCount(0);
  }
  await expect(page.getByTestId('history-start')).toBeEnabled();await expect(page.getByTestId('history-previous')).toBeEnabled();
  await expect(page.getByTestId('history-next')).toHaveCount(0);await expect(page.getByTestId('history-end')).toHaveCount(0);
  // The remote updates its counter before the board finishes the seek.
  await page.getByTestId('history-start').click().then(()=>expectPaintedMarks(page,0));
  await expect(hint).toHaveCount(0);
  await expect(page.getByText('Move 0 of 3',{exact:true})).toBeVisible();
  await expect(page.getByTestId('history-start')).toHaveCount(0);await expect(page.getByTestId('history-previous')).toHaveCount(0);
  await expect(page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true})).toHaveCount(0);
  await expect(page.getByTestId('history-next')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('history-replay-before-first-move.png')});
  await page.getByTestId('history-next').click().then(()=>expectPaintedMarks(page,1));
  await expect(page.getByText('Move 1 of 3',{exact:true})).toBeVisible();
  await expect(page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true})).toHaveCount(1);
  await page.getByTestId('history-next').click().then(()=>expectPaintedMarks(page,2));
  await expect(page.getByText('Move 2 of 3',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('history-replay-second-move.png')});
  await page.getByTestId('history-previous').click().then(()=>expectPaintedMarks(page,1));
  await expect(page.getByText('Move 1 of 3',{exact:true})).toBeVisible();
  await page.getByTestId('history-end').click().then(()=>expectPaintedMarks(page,3));
  await expect(page.getByTestId('history-status')).toHaveText(/^Current turn|Finished$/);
  await expect(page.getByTestId('history-end')).toHaveCount(0);await expect(page.getByRole('button',{name:'Cell 3',exact:true})).toBeVisible();
  const nextMove=page.getByRole('button',{name:'Cell 3',exact:true});
  await nextMove.click().then(()=>expectPaintedMarks(page,4));await expect(nextMove).toHaveCount(0);
  await expect(page.getByTestId('history-play')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('live-before-playback.png')});
  await page.getByTestId('history-start').click().then(()=>expectPaintedMarks(page,0));
  await page.getByTestId('history-play').click();await expect(page.getByTestId('history-play')).toHaveAccessibleName('Pause history');
  await page.getByTestId('history-play').click();await expect(page.getByTestId('history-play')).toHaveAccessibleName('Play history');
  await page.getByTestId('history-play').click();
  await expect(page.getByTestId('history-play')).toHaveAccessibleName('Pause history');
  await expect(page.getByTestId('history-status')).toHaveText(/^Current turn|Finished$/,{timeout:15000});
  await expectPaintedMarks(page,4);
  await expect(page.getByTestId('history-play')).toHaveCount(0);
  await expect(page.getByTestId('history-end')).toHaveCount(0);await expect(page.getByRole('button',{name:'Cell 5',exact:true})).toBeVisible();
  // The live board was also visible before playback. Keep both checkpoints.
  await page.screenshot({path:info.outputPath('live-after-playback.png')});
  await expect(page.getByRole('button',{name:/^(?:← Previous|Next →|Live board)$/})).toHaveCount(0);
});

async function leavingGame(request:APIRequestContext){
  const payload=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../../games/declarative/tictactoe.json'),'utf8'));
  payload.name=uniqueName('Menu lobby game');payload.allows_leave_mid_match=true;
  return submitGameFixture(request,payload);
}

test('a multiplayer lobby starts on the final join and exposes names, navigation and leaving in a closable menu',async({page,browser,request,baseURL},info)=>{
  await stubEmptyInbox(page);
  let publishChatChange: (()=>void) | undefined;
  await page.routeWebSocket('**/v2/live',socket=>{
    socket.connectToServer();
    publishChatChange=()=>socket.send('chat');
  });
  const gameId=await leavingGame(request);
  const host=await createUser(request,uniqueName('Menu lobby host')),guest=await createUser(request,uniqueName('Menu lobby guest'));
  await loginAs(page,host);
  const invite=await openPlayOption(page,gameId,'online');
  await showFully(page.getByTestId('game-leaderboard'));
  await page.screenshot({path:info.outputPath('match-menu-lobby-leaderboard.png')});
  await showFully(invite);
  const created=page.waitForResponse(response=>new URL(response.url()).pathname==='/matches'&&response.request().method()==='POST');
  await invite.click();
  const share=page.getByRole('button',{name:'Share link',exact:true});
  await page.getByRole('dialog',{name:'Multiplayer',exact:true}).getByRole('button',{name:'Create invite',exact:true}).click()
    .then(()=>expect(share).toBeEnabled());
  const response=await created;
  expect(response.ok(),await response.text()).toBeTruthy();const match=await response.json();
  expect(match.target_player_count).toBe(2);
  const seats=page.getByText('1 of 2 seats filled. The match starts automatically when all seats are filled.',{exact:true});
  await expect(seats).toBeVisible();
  await showFully(share);
  await seats.scrollIntoViewIfNeeded();
  await expect(seats).toBeInViewport({ratio:1});
  await expect(page.getByTestId('match-menu-button')).toBeVisible();await expect(page.getByRole('button',{name:'Start match',exact:true})).toHaveCount(0);
  await expect(page.getByTestId('match-menu-button')).toHaveAccessibleName('Menu');
  await expect(share).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('match-menu-host-waiting.png')});
  const leaveLobby=page.getByRole('button',{name:'Leave match',exact:true});
  await showFully(leaveLobby);
  await expect(leaveLobby).toBeEnabled();
  await page.screenshot({path:info.outputPath('match-menu-host-leave.png')});
  const guestContext=await browser.newContext({baseURL,viewport:page.viewportSize()});
  try{
    const guestPage=await guestContext.newPage();await loginAs(guestPage,guest);
    const lobby=guestPage.getByTestId('match-details');
    const join=lobby.getByRole('button',{name:'Join match',exact:true,disabled:false});
    // The Matches route also has Menu and Join. Wait for the invited roster
    // and its enabled action together before the first gallery checkpoint.
    await guestPage.goto(`/portal#match=${match.id}`).then(()=>Promise.all([
      expect(lobby.getByText(host.display_name,{exact:true})).toBeVisible(),
      expect(join).toBeEnabled(),
      expect(guestPage.getByTestId('match-menu-button')).toBeVisible(),
    ]));
    await showFully(guestPage.getByText('Friends who open this link join an available seat or watch the match.',{exact:true}));
    await join.scrollIntoViewIfNeeded();
    await expect(join).toBeInViewport({ratio:1});
    await guestPage.screenshot({path:info.outputPath('match-menu-guest-join.png')});
    // The gallery records both tabs after the click. Wait for both opening
    // scenes, even on the tab that has no playable cells this turn.
    await join.click().then(()=>Promise.all([page,guestPage].map(playerPage=>
      expect(playerPage.getByTestId('game-stage')).toHaveAttribute('data-painted-move-count','0'))));
    for(const playerPage of [page,guestPage]){
      await expect(playerPage.getByTestId('game-stage')).toBeVisible();await expect(playerPage.getByTestId('drawer-items')).toHaveCount(0);
      await expect(playerPage.getByTestId('match-menu-button')).toHaveAttribute('aria-expanded','false');
    }
    const room={id:'a'.repeat(64),title:'',members:{[host.id]:host.display_name,[guest.id]:guest.display_name}};
    await page.route('**/messenger/rooms',route=>route.fulfill({json:room}));
    await page.route('**/messenger/acknowledge',route=>route.fulfill({json:{ok:true}}));
    const thread='/messenger/rooms/'+room.id;
    const messages=Array.from({length:24},(_,i)=>({
      room,id:'match-chat-'+i,stamp:Date.now()+i,sender:guest.id,kind:'text',text:'Match message '+i,
    }));
    await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>{
      if(route.request().method()==='POST'){
        const {nonce,text}=route.request().postDataJSON();
        const message={room,id:nonce,stamp:messages.at(-1)!.stamp+1,sender:host.id,kind:'text',text};
        messages.push(message);
        return route.fulfill({json:message});
      }
      const after=Number(new URL(route.request().url()).searchParams.get('after'));
      return route.fulfill({json:{room,older:null,items:messages.filter(item=>item.stamp>after)}});
    });
    const current=await request.get('/matches/'+match.id,{headers:{'X-User-Id':host.id,'X-User-Password':host.password}});
    expect(current.ok(),await current.text()).toBeTruthy();
    const started=await current.json();
    const hostSeat=started.players.find((player:{user_id:string})=>player.user_id===host.id);
    const hostStarts=started.turn_of_player_indices.includes(hostSeat.player_index);
    const firstPlayer=hostStarts?page:guestPage;
    await expect(firstPlayer.getByRole('button',{name:'Cell 1',exact:true})).toBeEnabled();
    await expect(firstPlayer.getByRole('button',{name:'Cell 9',exact:true})).toBeInViewport({ratio:1});
    await expect((hostStarts?guestPage:page).getByTestId('history-hint')).toHaveCount(0);
    await expect(firstPlayer.getByTestId('history-hint')).toBeInViewport({ratio:1});
    await firstPlayer.screenshot({path:info.outputPath('match-menu-opening-turn.png')});
    await firstPlayer.getByTestId('history-hint').click();
    const proceed=firstPlayer.getByTestId('hint-proceed');
    await expect(proceed).toHaveAccessibleName('Preview');
    await expect(proceed).toBeInViewport({ratio:1});
    await firstPlayer.screenshot({path:info.outputPath('match-menu-hint-prompt.png')});
    // Keep the confirmed preview even when its single mark looks like a
    // nearby board sample. Wait for both the control and the painted board.
    await proceed.click().then(()=>expect(proceed).toHaveAccessibleName('Play'))
      .then(()=>expectPaintedMarks(firstPlayer,1));
    await expect(proceed).toBeInViewport({ratio:1});
    await firstPlayer.screenshot({path:info.outputPath('match-menu-hint-preview.png')});
    await firstPlayer.getByRole('button',{name:'Cancel',exact:true}).click()
      .then(()=>expectPaintedMarks(firstPlayer,0));
    await expect(proceed).toHaveCount(0);
    await firstPlayer.screenshot({path:info.outputPath('match-menu-hint-cancelled.png')});
    if(!hostStarts){
      await guestPage.getByRole('button',{name:'Cell 1',exact:true}).click()
        .then(()=>Promise.all([expectPaintedMarks(guestPage,1),expectPaintedMarks(page,1)]));
    }
    const matchUrl=page.url();
    await page.setViewportSize({width:260,height:667});
    await expect(page.getByTestId('toolbar-brand')).toHaveCount(0);
    await expect(page.getByTestId('toolbar-match-chat')).toHaveCount(0);
    await expect(page.getByTestId('toolbar-account')).toBeInViewport({ratio:1});
    await page.setViewportSize({width:390,height:667});
    await expect(page.getByTestId('toolbar-match-chat')).toHaveAccessibleName('Chats');
    const chat=page.getByTestId('match-chat');
    const board=page.getByTestId('game-stage');
    const rememberPhoneBoard=async()=>{
      // The dock and the board's header clearance update independently on resize.
      await expect(page.getByTestId('match-floating-controls')).toHaveCSS('height','92px');
      await expect.poll(()=>board.evaluate(node=>{
        const dock=document.querySelector('[data-testid="match-floating-controls"]');
        return dock!==null&&node.getBoundingClientRect().top>=dock.getBoundingClientRect().bottom;
      })).toBe(true);
      await rememberBoard(page);
    };
    await rememberPhoneBoard();
    const bar=chat.getByTestId('chat-bar');
    const composer=chat.getByRole('textbox',{name:'Message',exact:true});
    const send=chat.getByRole('button',{name:'Send',exact:true});
    const expand=bar.getByRole('button',{name:'Full screen',exact:true});
    const restore=bar.getByRole('button',{name:'Exit full screen',exact:true});
    const openChat=()=>page.getByTestId('toolbar-match-chat').click()
      .then(async()=>{
        await expect(chat.getByText(messages.at(-1)!.text,{exact:true})).toBeInViewport({ratio:1});
        await expect.poll(()=>chat.getByTestId('chat-transcript').evaluate(node=>
          node.scrollTop>0&&node.scrollHeight-node.clientHeight-node.scrollTop<=2)).toBe(true);
      });
    await openChat();
    await expect(bar.getByRole('button',{name:guest.display_name,exact:true})).toBeVisible();
    await expect(page.getByTestId('match-menu-button')).toBeVisible();
    await expect(composer).toBeInViewport({ratio:1});
    await expect(send).toBeInViewport({ratio:1});
    const phoneBoard=(await board.boundingBox())!;
    const phoneChat=(await chat.boundingBox())!;
    expect(phoneChat.width).toBe(390);
    expect(phoneChat.y).toBeGreaterThanOrEqual(phoneBoard.y+phoneBoard.height-1);
    expect(phoneChat.height).toBeLessThan(phoneBoard.height);
    await page.screenshot({path:info.outputPath('phone-match-chat.png')});

    const emoji=chat.getByRole('button',{name:'Emoji',exact:true});
    await expect(chat.getByTestId('reaction-picker')).toHaveCount(0);
    await composer.focus();
    await page.keyboard.press('Tab');
    await expect(emoji).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(chat.getByRole('button',{name:'Laugh',exact:true})).toBeEnabled();
    await expect(composer).toBeInViewport({ratio:1});
    await expect(send).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('phone-match-chat-reactions.png')});
    await page.keyboard.press('Enter');
    await expect(chat.getByTestId('reaction-picker')).toHaveCount(0);

    await composer.fill('Playing with chat open');
    await expand.click();
    await expect(board).toBeHidden();
    await expect(page.getByTestId('match-menu-button')).toHaveCount(0);
    expect(await bar.boundingBox()).toMatchObject({x:0,y:0,width:390});
    await expect(composer).toHaveValue('Playing with chat open');
    await page.screenshot({path:info.outputPath('full-screen-match-chat.png')});
    await restore.click();
    await expect(board).toBeVisible();
    await expect(composer).toHaveValue('Playing with chat open');
    await expect(send).toBeInViewport({ratio:1});
    await bar.getByRole('button',{name:'Close',exact:true}).click();
    await expect(chat).toHaveCount(0);
    await assertBoardUnchanged(page);
    expect(page.url()).toBe(matchUrl);

    await page.bringToFront();
    await page.setViewportSize({width:820,height:1180});
    await openChat();
    const tabletBoard=(await board.boundingBox())!;
    const tabletChat=(await chat.boundingBox())!;
    expect(tabletChat.x).toBeGreaterThanOrEqual(tabletBoard.x+tabletBoard.width-1);
    expect(tabletChat.y).toBeCloseTo(tabletBoard.y,0);
    expect(tabletChat.width).toBeLessThan(tabletBoard.width);
    await expect(composer).toBeInViewport({ratio:1});
    await expect(composer).toHaveValue('Playing with chat open');
    await bar.getByRole('button',{name:'Close',exact:true}).click();
    await expect(chat).toHaveCount(0);
    await openChat();
    await expect(composer).toHaveValue('Playing with chat open');
    const sent=page.waitForResponse(response=>new URL(response.url()).pathname===thread&&response.request().method()==='POST');
    await send.click();
    const receipt=await sent;
    expect(receipt.ok()).toBeTruthy();
    expect(await receipt.json()).toMatchObject({text:'Playing with chat open'});
    // The mocked POST bypasses the server's live notification.
    publishChatChange?.();
    await expect(composer).toHaveValue('');
    await expect(chat.getByText('Playing with chat open',{exact:true})).toBeInViewport({ratio:1});
    await board.getByRole('button',{name:hostStarts?'Cell 1':'Cell 2',exact:true}).click()
      .then(()=>expectPaintedMarks(page,hostStarts?1:2));
    await expect(composer).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('tablet-match-chat.png')});
    await bar.getByRole('button',{name:'Close',exact:true}).click();
    await expect(chat).toHaveCount(0);
    await page.setViewportSize({width:390,height:667});
    await expect(board).toBeVisible();
    await rememberPhoneBoard();

    // The same match chat can still open the conversation list.
    await openChat();
    await expect(bar.getByRole('button',{name:guest.display_name,exact:true})).toBeVisible();
    await expect(chat.getByRole('textbox',{name:'Message',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('reopened-match-chat.png')});
    await bar.getByRole('button',{name:guest.display_name,exact:true}).click();
    const options=page.getByRole('dialog',{name:guest.display_name,exact:true});
    const participant=options.getByTestId('chat-participant').filter({hasText:guest.display_name});
    const participantName=participant.getByText(guest.display_name,{exact:true});
    const report=participant.getByRole('button',{name:'Report abuse',exact:true});
    await showFully(participant);
    await expect(participantName).toBeInViewport({ratio:1});
    const nameBox=(await participantName.boundingBox())!;
    for(const action of [report,participant.getByRole('button',{name:'Block',exact:true})]){
      await expect(action).toBeInViewport({ratio:1});
      expect((await action.boundingBox())!.y).toBeGreaterThanOrEqual(nameBox.y+nameBox.height);
    }
    await page.screenshot({path:info.outputPath('match-chat-participant-actions.png')});
    await options.getByRole('button',{name:'Chats',exact:true}).click()
      .then(()=>chat.getByRole('button',{name:'New chat',exact:true}).waitFor());
    await expect(chat.getByTestId('reaction-picker')).toHaveCount(0);
    await expect(chat.getByRole('button',{name:'New chat',exact:true})).toBeInViewport({ratio:1});
    await expect(bar.getByRole('button',{name:'Close',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('match-chat-inbox.png')});
    await bar.getByRole('button',{name:'Close',exact:true}).click();
    await expect(chat).toHaveCount(0);
    await assertBoardUnchanged(page);
    expect(page.url()).toBe(matchUrl);
    await page.getByTestId('match-details-button').click();await expect(matchDetails(page)).toBeVisible();
    const details=matchDetails(page).getByTestId('match-details');
    await showFully(details.getByRole('heading').first());
    const hostName=details.getByText(host.display_name,{exact:true});
    const guestName=details.getByText(guest.display_name,{exact:true});
    await showFully(hostName);
    await showFully(guestName);
    await expect(hostName).toBeInViewport({ratio:1});
    await expect(details.getByText('1500 Elo',{exact:true})).toHaveCount(2);
    await page.screenshot({path:info.outputPath('match-menu-player-names.png')});
    await expect(details.getByRole('button',{name:'Delete',exact:true})).toHaveCount(0);
    const leave=matchDetails(page).getByRole('button',{name:'Resign',exact:true});
    await leave.scrollIntoViewIfNeeded();
    await expect(leave).toBeInViewport({ratio:1});
    await leave.click();
    const leaveDialog=page.getByRole('dialog',{name:'Resign this match?',exact:true});
    await expect(leaveDialog.getByRole('button',{name:'Preview leaving',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('match-menu-preview-leaving.png')});
    await page.getByRole('button',{name:'Close dialog',exact:true}).click();
    await expect(matchDetails(page).getByRole('button',{name:'Resign',exact:true})).toBeVisible();
    await page.getByRole('button',{name:'Close dialog',exact:true}).click();
    await expect(matchDetails(page)).toHaveCount(0);
    const matchCard=page.getByTestId(`match-card-${match.id}`);
    await page.getByTestId('match-menu-button').click();
    await matchMenu(page).getByTestId('header-matches').click().then(()=>matchCard.waitFor());
    await expect(page).toHaveURL(/#matches$/);
    await showFully(matchCard.getByRole('button',{name:'Open match',exact:true}));
    await expect(matchCard.getByRole('button',{name:'Leave',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('match-menu-multiplayer-match-card.png')});
    await page.goto('/portal#local');await page.getByRole('button',{name:'Pass and play',exact:true}).click();
    await capturePassAndPlaySetup(page,info.outputPath('match-menu-local-setup.png'));
    await confirmPassAndPlay(page);
    await expect(page.getByTestId('match-menu-button')).toHaveAttribute('aria-expanded','false');await expect(matchMenu(page)).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeEnabled();
    await expect(page.getByRole('button',{name:'Cell 9',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('match-menu-local-opening-board.png')});
  }finally{await guestContext.close();}
});

test('a private match can be deleted from its details while the match is ongoing',async({page,request},info)=>{
  const owner=await createUser(request,uniqueName('Private match owner'));
  const gameId=await createGame(request,uniqueName('Private match menu'));
  await loginAs(page,owner);
  const pass=await openPlayOption(page,gameId,'pass');
  await showFully(page.getByTestId('game-leaderboard'));
  await page.screenshot({path:info.outputPath('private-match-game-leaderboard.png')});
  await showFully(pass);
  await pass.click();
  await capturePassAndPlaySetup(page,info.outputPath('private-match-pass-setup.png'));
  await confirmPassAndPlay(page);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  const matchId=await currentMatchId(page);
  const menu=page.getByTestId('match-details-button');
  await menu.click();
  const remove=matchDetails(page).getByRole('button',{name:'Delete',exact:true});
  await remove.scrollIntoViewIfNeeded();
  await expect(remove).toBeInViewport({ratio:1});
  await expect(remove).toBeEnabled();
  await showFully(matchDetails(page).getByTestId('match-details').getByRole('heading').first());
  await showFully(remove);
  await expect(matchDetails(page).getByRole('button',{name:'Back to matches',exact:true})).toHaveCount(0);
  await expect(matchDetails(page).getByRole('button',{name:'Resign',exact:true})).toHaveCount(0);
  await remove.click();
  const confirm=page.getByRole('dialog',{name:'Delete this match?',exact:true});
  await expect(confirm).toBeVisible();
  await expect(confirm.getByRole('button',{name:'Delete',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('private-match-delete-confirmation.png')});
  await confirm.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(remove).toBeVisible();
  await expect(page.getByTestId('game-stage')).toBeVisible();

  let release!:()=>void;
  const delay=new Promise<void>(resolve=>{release=resolve;});
  const endpoint=(url:URL)=>url.pathname===`/matches/${matchId}`;
  await page.route(endpoint,async route=>{
    if(route.request().method()==='DELETE')await delay;
    await route.continue();
  });
  try{
    await remove.click();
    const deleted=page.waitForResponse(response=>endpoint(new URL(response.url()))&&response.request().method()==='DELETE');
    await confirm.getByRole('button',{name:'Delete',exact:true}).click();
    await expect(page.getByTestId('game-stage')).toHaveCount(0);
    await expect(confirm).toHaveCount(0);
    const card=page.getByTestId(`match-card-${matchId}`);
    await card.scrollIntoViewIfNeeded();
    await expect(card).toBeInViewport({ratio:1});
    await expect(card.getByRole('link')).toBeDisabled();
    await expect(card.getByRole('button',{name:'Open match',exact:true})).toBeDisabled();
    await expect(card.getByRole('button',{name:'Delete',exact:true})).toHaveAttribute('aria-busy','true');
    await page.screenshot({path:info.outputPath('private-match-deleting.png')});
    release();
    expect((await deleted).ok()).toBe(true);
    await expect(card).toHaveCount(0);
    await expect(page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('private-match-deleted.png')});
  }finally{release();}
});
