import {confirmPassAndPlay,expectPaintedMarks,expectRewardBadge,pauseForReward,showFully,selectDrawerItem,currentMatchId,ensureMatchMenuOpen,ensureMatchDetailsOpen,ensureMatchDetailsClosed,createGame,createUser,loginAs,uniqueName,chooseComputerDifficulty} from './helpers';
import {test,expect,type APIRequestContext,type Locator,type Page} from '@playwright/test';
import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';

const headers=(user:any)=>({'X-User-Id':user.id,'X-User-Password':user.password});
async function profile(request:APIRequestContext,user:any){const response=await request.get(`/users/${user.id}`,{headers:headers(user)});expect(response.ok(),await response.text()).toBeTruthy();return response.json();}
async function matchDetail(request:APIRequestContext,id:string,user:any){const response=await request.get(`/matches/${id}`,{headers:headers(user)});expect(response.ok(),await response.text()).toBeTruthy();return response.json();}
async function listed(request:APIRequestContext,user:any){const response=await request.get('/matches',{headers:headers(user)});expect(response.ok(),await response.text()).toBeTruthy();return response.json();}
const card=(page:Page,id:string)=>page.getByTestId(`match-card-${id}`);
async function frameCard(row:Locator){
  await row.evaluate(element=>element.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'}));
  await expect(row).toBeInViewport({ratio:1});
}

test.beforeEach(async({baseURL})=>{if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Match-list checks require a disposable loopback server.');});

test('tournament carousels reveal active cards and fetch older results on horizontal scroll',async({page,request},info)=>{
  await page.setViewportSize({width:393,height:852});
  await stubAccountCatalog(page.context());
  await loginAs(page,await createUser(request,uniqueName('Tournament player')));
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{personal_tournaments:true,catalog_carousels:true,game_carousels:true}}));
  const active=Array.from({length:24},(_,index)=>({
    id:'active-'+index,code:'game-'+index,name:'Tournament '+index,tier:'regular',status:'registration',
    entrant_count:24-index,minimum:32,entry_tokens:0,start:null,next_start:null,current_match:null,matches:[],
  }));
  const past=active.slice(0,5).map((row,index)=>({...row,id:'past-'+index,status:'awarded',
    start:new Date(Date.UTC(2026,0,10-index)).toISOString()}));
  const cursors:string[]=[];
  await page.route(url=>url.pathname==='/v2/users/me/tournaments',route=>{
    const query=new URL(route.request().url()).searchParams;
    const cursor=query.get('cursor');
    if(cursor)cursors.push(cursor);
    return route.fulfill({json:cursor?{active:[],items:past.slice(4),next_cursor:null}:
      query.has('history')?{active,items:past.slice(0,4),next_cursor:'older'}:{active,items:[],next_cursor:null}});
  });
  const entries=page.getByTestId('active-tournaments-carousel');
  const history=page.getByTestId('past-tournaments-carousel');
  const scrollRight=(row:Locator)=>row.evaluate(node=>{node.scrollLeft=node.scrollWidth;});
  // The match index loads independently and can push the first past card
  // below the viewport even after both tournament rows have arrived.
  const firstPast=history.getByTestId('my-tournament-past-0');
  await page.goto('/portal#matches').then(()=>Promise.all([
    expect(entries.getByTestId('my-tournament-active-0')).toBeInViewport({ratio:1}),
    expect(firstPast).toBeVisible(),
  ])).then(()=>Promise.all([
    expect(page.getByText('Loading…',{exact:true})).toHaveCount(0),
    expect(firstPast).toBeInViewport({ratio:1}),
  ]));
  await expect(entries.getByTestId('my-tournament-active-23')).toHaveCount(0);
  await expect(page.getByRole('button',{name:/^Show (more|older tournaments)/})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('tournament-carousels-start.png')});
  await scrollRight(entries);
  await expect(entries.getByTestId('my-tournament-active-23')).toBeInViewport({ratio:1});
  await history.scrollIntoViewIfNeeded();
  expect(cursors).toEqual([]);
  await scrollRight(history);
  await expect(history.getByTestId('my-tournament-past-4')).toBeVisible();
  // The last two cards differ mainly in their text. Keep both scroll positions.
  await expect(history.getByTestId('my-tournament-past-3')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('tournament-history-first-page-end.png')});
  await scrollRight(history);
  await expect(history.getByTestId('my-tournament-past-4')).toBeInViewport({ratio:1});
  expect(cursors).toEqual(['older']);
  await page.screenshot({path:info.outputPath('tournament-history-older.png')});
});

test('the phone tournament reminder confirms check-in before the list refreshes',async({page,request},info)=>{
  await page.setViewportSize({width:393,height:852});
  await stubAccountCatalog(page.context());
  const player=await createUser(request,uniqueName('Tournament player'));
  await loginAs(page,player);
  const start=new Date().toISOString();
  const match={id:'tournament-match',code:'pairing',round:1,start,players:[player.display_name,'Opponent'],
    status:'waiting_for_players',result:null,ready_by:new Date(Date.now()+300_000).toISOString()};
  const tournament={id:'test-edition',code:'test-game',name:'Test tournament',tier:'regular',status:'playing',
    entrant_count:10,minimum:10,entry_tokens:0,start,next_start:start,current_match:match,matches:[match]};
  let checkedIn=false;
  let releaseRefresh!:()=>void;
  const refreshGate=new Promise<void>(resolve=>{releaseRefresh=resolve;});
  // Use the account catalog fixture instead of games created by other tests.
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{personal_tournaments:true,catalog_carousels:true,game_carousels:true}}));
  await page.route(url=>url.pathname==='/v2/users/me/tournaments',async route=>{
    if(checkedIn)await refreshGate;
    return route.fulfill({json:{active:[{...tournament,current_match:{...match,checked_in:checkedIn}}],
      items:[],next_cursor:null}});
  });
  const path='/tournaments/test-game/ready';
  await page.route(url=>url.pathname===path,route=>{
    checkedIn=true;
    return route.fulfill({json:{id:tournament.id,status:'playing'}});
  });
  try{
    // The reminder can arrive while the Games catalog is still loading.
    const reminder=page.getByTestId('tournament-reminder');
    const checkIn=reminder.getByRole('button',{name:'I’m ready',exact:true});
    await page.goto('/portal')
      .then(()=>page.getByTestId('daily-seed-play').waitFor())
      .then(()=>waitForAccountCatalog(page))
      .then(()=>checkIn.waitFor());
    await expect(checkIn).toBeInViewport({ratio:1});
    const deadline=reminder.getByText(/^Check in by /);
    await expect(deadline).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('tournament-reminder-check-in.png')});
    const [response]=await Promise.all([
      page.waitForResponse(response=>new URL(response.url()).pathname===path),
      checkIn.click(),
    ]);
    expect(response.request().method()).toBe('POST');
    expect(response.request().postDataJSON()).toEqual({tournament_id:tournament.id,match_code:match.code});
    await expect(page.getByRole('status').filter({hasText:'Ready to play'})).toBeVisible();
    await expect(reminder.getByText('Waiting for your opponent',{exact:true})).toBeVisible();
    await expect(deadline).toHaveCount(0);
    const openMatch=reminder.getByRole('button',{name:'Open match',exact:true});
    await expect(openMatch).toBeEnabled();
    await expect(openMatch).toBeInViewport({ratio:1});
    await expect(page.getByTestId('tournament-page')).toHaveCount(0);
    await page.screenshot({path:info.outputPath('tournament-reminder-checked-in.png')});
  }finally{
    releaseRefresh();
  }
});

test('the tournament countdown hides on its bracket and returns when the player leaves',async({page,request},info)=>{
  await stubAccountCatalog(page.context());
  await loginAs(page,await createUser(request,uniqueName('Tournament player')));
  const game=await createGame(request,uniqueName('Tournament fixture'));
  const response=await request.get('/games/'+game);
  expect(response.ok()).toBeTruthy();
  const {game_code:code}=await response.json();
  const start=new Date(Date.now()+110_000).toISOString();
  const pair={players:['Player','Opponent'],winner:null,yours:true,games:[]};
  const tournament={id:'a'.repeat(32),code,name:'Test tournament',tier:'regular',status:'playing',
    entrant_count:10,minimum:10,entry_tokens:0,start,entered:true,rounds:[{start,pairs:[pair]}]};
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{personal_tournaments:true,catalog_carousels:true,game_carousels:true}}));
  await page.route(url=>url.pathname==='/v2/users/me/tournaments',route=>route.fulfill({json:{
    active:[{...tournament,next_start:start,next_match:{round:1,start,players:pair.players},current_match:null,matches:[]}],
    items:[],next_cursor:null,
  }}));
  await page.route(url=>url.pathname==='/tournaments/'+code,route=>route.fulfill({json:tournament}));
  await page.route(url=>url.pathname===`/tournaments/${code}/history`,route=>route.fulfill({json:{items:[],next_cursor:null}}));
  // Keep the catalog fixture enabled under the tournament capabilities.
  const reminder=page.getByTestId('tournament-reminder');
  await page.goto('/portal')
    .then(()=>page.getByTestId('daily-seed-play').waitFor())
    .then(()=>waitForAccountCatalog(page))
    .then(()=>reminder.waitFor());
  const countdown=reminder.getByTestId('tournament-countdown');
  const goToTournament=reminder.getByRole('button',{name:'Go to tournament'});
  async function captureReminder(checkpoint:string){
    await expect(page.getByTestId('daily-seed-play')).toBeVisible();
    await page.getByTestId('daily-seed-card').locator('img').first()
      .evaluate((image:HTMLImageElement)=>image.decode());
    await expect(countdown).toBeInViewport({ratio:1});
    await expect(goToTournament).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`tournament-countdown-${checkpoint}.png`)});
  }
  await captureReminder('before-bracket');
  await goToTournament.click();
  const summary=page.getByTestId('tournament-summary');
  const summaryCountdown=summary.getByTestId('tournament-countdown');
  await expect(summaryCountdown).toBeInViewport({ratio:1});
  await expect(reminder).toHaveCount(0);
  await page.screenshot({path:info.outputPath('tournament-countdown-in-bracket.png')});
  const pairing=page.getByText('Player vs. Opponent · Your pairing',{exact:true});
  await showFully(pairing);
  await expect(page.getByText('Final',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Scheduled',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('tournament-countdown-pairing.png')});
  await page.goBack();
  await captureReminder('after-bracket');

  // The current-bracket link only learns its edition from the server.
  const bracket=await page.goto(`/tournament/${code}?tier=regular`);
  expect(bracket?.ok()).toBeTruthy();
  await expect(summaryCountdown).toBeVisible();
  await expect(reminder).toHaveCount(0);
});

test('list Leave previews settlement before confirmation and finished Delete preserves the opponent match',async({page,request,browser,baseURL},info)=>{
  test.setTimeout(60000);
  const host={id:`paid-${info.project.name}-${info.retry}-alice`,password:'paid-match-test-wallet'},guest={id:`paid-${info.project.name}-${info.retry}-bob`,password:'paid-match-test-wallet'};
  const beforeHost=await profile(request,host),beforeGuest=await profile(request,guest);
  expect(beforeHost.token_balance).toBeGreaterThanOrEqual(1);expect(beforeGuest.token_balance).toBeGreaterThanOrEqual(1);
  // Random hex suffixes moved the opponent to a different line between
  // captures. Keep the game unique with a fixed-width numeric suffix.
  const name=`List settlement ${Date.now()}-${String(info.workerIndex).padStart(3,'0')}`;
  const gameId=await createGame(request,name);
  const created=await request.post('/matches',{headers:headers(host),data:{game_id:gameId,bet_per_player:1}});expect(created.ok(),await created.text()).toBeTruthy();const match=await created.json();
  const joined=await request.post(`/matches/${match.id}/join`,{headers:headers(guest)});expect(joined.ok(),await joined.text()).toBeTruthy();
  const stakedHost=await profile(request,host),stakedGuest=await profile(request,guest);
  expect(stakedHost.token_balance).toBe(beforeHost.token_balance-1);expect(stakedGuest.token_balance).toBe(beforeGuest.token_balance-1);
  await loginAs(page,{...beforeGuest,...guest});
  await page.clock.install();
  const row=card(page,match.id);
  await page.goto('/portal#matches').then(()=>
    expect(row.getByRole('heading',{name:`${name} against ${beforeHost.display_name}`,exact:true})).toBeVisible());
  await frameCard(row);
  // This account's only match requires an individual payout preview until it ends.
  const select=page.getByRole('button',{name:'Select',exact:true});
  await expect(select).toHaveCount(0);
  await page.screenshot({path:info.outputPath('opponent-names.png')});
  await expect(row.getByRole('button',{name:'Hide from list',exact:true})).toHaveCount(0);await expect(row.getByRole('button',{name:'Delete',exact:true})).toHaveCount(0);
  const mutations:string[]=[];page.on('request',request=>{if(new URL(request.url()).pathname.startsWith(`/matches/${match.id}`)&&!['GET','HEAD'].includes(request.method()))mutations.push(`${request.method()} ${new URL(request.url()).pathname}`);});
  await row.getByRole('button',{name:'Leave',exact:true}).click();await expect(page.getByRole('button',{name:'Preview leaving',exact:true})).toBeVisible();expect(mutations).toEqual([]);
  const firstPreview=page.waitForResponse(response=>new URL(response.url()).pathname===`/matches/${match.id}/maybeLeave`&&response.request().method()==='POST');
  await page.getByRole('button',{name:'Preview leaving',exact:true}).click();expect((await firstPreview).ok()).toBeTruthy();
  await expect(page.getByText('Your payout:',{exact:false})).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Confirm leaving',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('leave-payout.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  const uncommitted=await matchDetail(request,match.id,guest);expect(uncommitted.status).toBe('ongoing');expect(uncommitted.token_pot).toBe(2);expect(uncommitted.players.find((player:any)=>player.user_id===guest.id).active).not.toBe(false);
  expect((await profile(request,host)).token_balance).toBe(stakedHost.token_balance);expect((await profile(request,guest)).token_balance).toBe(stakedGuest.token_balance);
  expect(mutations).toEqual([`POST /matches/${match.id}/maybeLeave`]);
  await row.getByRole('button',{name:'Leave',exact:true}).click();
  const secondPreview=page.waitForResponse(response=>new URL(response.url()).pathname===`/matches/${match.id}/maybeLeave`&&response.request().method()==='POST');
  await page.getByRole('button',{name:'Preview leaving',exact:true}).click();const previewResponse=await secondPreview;expect(previewResponse.ok()).toBeTruthy();const preview=await previewResponse.json();
  expect(preview.pending_leave_payout).toBe(1);
  await pauseForReward(page);
  await page.getByRole('button',{name:'Confirm leaving',exact:true}).click().then(()=>expectRewardBadge(page,'+1 token'));
  await expect(row.getByRole('button',{name:'Delete',exact:true})).toBeVisible();
  await expect(row.getByRole('button',{name:'Leave',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('leave-reward.png')});
  await page.clock.resume();
  await expect(page.getByTestId('token-reward')).toHaveCount(0);
  await frameCard(row);
  await expect(select).toBeEnabled();
  await page.screenshot({path:info.outputPath('left-match.png')});
  const finished=await matchDetail(request,match.id,guest);expect(finished.status).toBe('over');expect(finished.players.find((player:any)=>player.user_id===guest.id).active).toBe(false);
  const afterHost=await profile(request,host),afterGuest=await profile(request,guest);
  expect(afterGuest.token_balance).toBe(stakedGuest.token_balance+preview.pending_leave_payout);expect(afterHost.token_balance+afterGuest.token_balance).toBe(beforeHost.token_balance+beforeGuest.token_balance);
  expect(mutations).toEqual([`POST /matches/${match.id}/maybeLeave`,`POST /matches/${match.id}/maybeLeave`,`POST /matches/${match.id}/playerLeft`]);
  // Compare the same player's filtered view before/after deletion: a departed
  // seat can legitimately receive a different view from the remaining player.
  const opponentBeforeDelete=await matchDetail(request,match.id,host);
  await row.getByRole('button',{name:'Delete',exact:true}).click();await expect(page.getByText('This removes the match from your list. Other players can still see it.',{exact:true})).toBeVisible();
  await expect(page.getByRole('dialog').getByRole('button',{name:'Delete',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('delete-from-list.png')});
  await page.getByRole('button',{name:'Delete',exact:true}).last().click();await expect(row).toHaveCount(0);
  expect((await listed(request,guest)).some((item:any)=>item.id===match.id)).toBe(false);expect((await listed(request,host)).some((item:any)=>item.id===match.id)).toBe(true);
  const preserved=await matchDetail(request,match.id,host);expect(preserved.state).toEqual(opponentBeforeDelete.state);expect(preserved.players).toEqual(opponentBeforeDelete.players);expect(preserved.token_payouts).toEqual(opponentBeforeDelete.token_payouts);
  await page.reload().then(()=>expect(page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true})).toBeInViewport());await expect(card(page,match.id)).toHaveCount(0);
  await page.screenshot({path:info.outputPath('removed-from-list.png')});
  const opponentContext=await browser.newContext({baseURL,viewport:page.viewportSize()!});
  try{
    const opponentPage=await opponentContext.newPage();
    await loginAs(opponentPage,{...afterHost,...host});
    const retained=card(opponentPage,match.id);
    await opponentPage.goto('/portal#matches').then(()=>
      expect(retained.getByRole('heading',{name:`${name} against ${beforeGuest.display_name}`,exact:true})).toBeVisible());
    await frameCard(retained);
    await opponentPage.screenshot({path:info.outputPath('retained-for-opponent.png')});
  }finally{await opponentContext.close();}
});

test('list Leave frees a waiting guest seat while preserving the host lobby',async({page,request},info)=>{
  const host=await createUser(request,uniqueName('List lobby host')),guest=await createUser(request,uniqueName('List lobby guest'));
  const name=uniqueName('List lobby'),gameId=await createGame(request,name,{openSeat:true});
  const created=await request.post('/matches',{headers:headers(host),data:{game_id:gameId}});expect(created.ok()).toBeTruthy();const match=await created.json();
  const joined=await request.post(`/matches/${match.id}/join`,{headers:headers(guest)});expect(joined.ok()).toBeTruthy();
  await loginAs(page,guest);
  // A seated guest sees the waiting instructions. An unseated visitor
  // instead gets Join, as covered by the attribution journeys.
  const details=page.getByTestId('match-details');
  await page.goto('/portal#match='+match.id).then(async()=>{
    await expect(details.getByText(host.display_name,{exact:true})).toBeVisible();
    await expect(details.getByText(guest.display_name,{exact:true})).toBeVisible();
  });
  await expect(details.getByText('Waiting for players',{exact:true})).toBeInViewport({ratio:1});
  await expect(details.getByText('2 of 3 seats filled. The match starts automatically when all seats are filled.',{exact:true})).toBeInViewport({ratio:1});
  await expect(details.getByText('Waiting for the host',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Join match',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('waiting-with-a-seat.png')});
  await showFully(page.getByRole('button',{name:'How to play',exact:true}));
  const leave=page.getByRole('button',{name:'Leave match',exact:true});
  await expect(leave).toBeEnabled();
  await expect(leave).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('waiting-guest-actions.png')});
  const row=card(page,match.id);
  await page.goto('/portal#matches').then(()=>
    expect(row.getByRole('heading',{name:`${name} against ${host.display_name}`,exact:true})).toBeVisible());
  await expect(row.getByRole('heading')).toContainText(host.display_name);
  await frameCard(row);
  const explanation=page.getByText('Your seat will become available to another player.',{exact:true});
  await row.getByRole('button',{name:'Leave',exact:true}).click().then(()=>explanation.waitFor());
  await expect(explanation).toBeInViewport({ratio:1});
  await expect(page.getByText(/Leaving closes this lobby/)).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Preview leaving',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Confirm leaving',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('waiting-guest-confirmation.png')});
  const left=page.waitForResponse(response=>response.request().method()==='POST'&&new URL(response.url()).pathname===`/matches/${match.id}/leave`);
  // Keep the gallery from measuring the pending dialog while it captures the empty list.
  await page.getByRole('button',{name:'Confirm leaving',exact:true}).click().then(async()=>{
    expect((await left).ok()).toBeTruthy();
    await expect(row).toHaveCount(0,{timeout:15000});
  });
  await expect(explanation).toBeHidden();
  await expect(page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true})).toBeInViewport();
  await page.screenshot({path:info.outputPath('waiting-guest-left.png')});
  const remaining=await matchDetail(request,match.id,host);expect(remaining.status).toBe('waiting_for_players');expect(remaining.players.some((player:any)=>player.user_id===guest.id&&player.active!==false)).toBe(false);
  expect((await listed(request,host)).some((item:any)=>item.id===match.id)).toBe(true);expect((await listed(request,guest)).some((item:any)=>item.id===match.id)).toBe(false);
});

test('local carousels are newest first, show opponent labels and disappear independently when emptied',async({page,request},info)=>{
  test.setTimeout(60000);
  const owner=await createUser(request,uniqueName('Single-player list owner'));
  await loginAs(page,owner);
  // Both carousels are also absent during boot and while the list is loading.
  const emptyList=page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true});
  await page.goto('/portal#matches').then(()=>expect(emptyList).toBeInViewport());
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(page.getByTestId('computer-local-matches')).toHaveCount(0);await expect(page.getByTestId('pass-local-matches')).toHaveCount(0);
  async function start(computer:boolean,checkpoint?:string){
    const startButton=page.getByRole('button',{name:computer?'Practice with a computer':'Pass and play',exact:true});
    // Capture the single-player page after its starter controls have loaded.
    await page.goto('/portal#local').then(()=>expect(startButton).toBeVisible());
    await startButton.scrollIntoViewIfNeeded();
    await expect(startButton).toBeInViewport({ratio:1});
    // Start both practice games on the human turn, before a random computer opening.
    if(computer)await page.evaluate(()=>{Math.random=()=>0;});
    await startButton.click();
    if(computer)await chooseComputerDifficulty(page);
    else await confirmPassAndPlay(page);
    await expect(page).toHaveURL(/\/match\/[a-z]+$/);
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveAttribute('aria-disabled','false');
    if(checkpoint){
      await expect(page.getByTestId('game-stage').locator('svg').first()).toBeInViewport({ratio:1});
      await expectPaintedMarks(page,0);
      await page.screenshot({path:info.outputPath(checkpoint)});
    }
    return await currentMatchId(page);
  }
  const oldComputer=await start(true,'local-computer-opening.png'),newComputer=await start(true);
  const oldPass=await start(false),newPass=await start(false);
  const marks=page.getByTestId('game-stage').getByRole('img',{name:/^[XO]$/});
  for(const [index,cell] of [1,4,2,5,3].entries()){
    const target=page.getByRole('button',{name:`Cell ${cell}`,exact:true});
    await target.click().then(async()=>{
      // Count assertions trigger gallery checkpoints, including inside this callback.
      await expectPaintedMarks(page,index+1);
      await expect(target).toHaveCount(0);
      await expect(marks).toHaveCount(index+1);
    });
  }
  const actions=page.getByTestId('finished-board-actions');
  const boardResult=actions.getByTestId('finished-board-outcome');
  await expect(boardResult).toHaveText('Winner: '+owner.display_name);
  await expect(boardResult).toBeInViewport({ratio:1});
  await expect(actions.getByRole('button',{name:'Play again',exact:true})).toBeInViewport({ratio:1});
  await expect(actions.getByRole('button',{name:'Share match',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('local-pass-and-play-winner.png')});
  await ensureMatchDetailsOpen(page);
  const outcome=page.getByTestId('match-outcome');
  await expect(outcome).toContainText('won');
  await showFully(outcome);
  await expect(outcome).toBeInViewport({ratio:1});
  await ensureMatchDetailsClosed(page);
  await selectDrawerItem(page,'matches');
  const computers=page.getByTestId('computer-local-matches'),passes=page.getByTestId('pass-local-matches');
  await expect(computers).toBeVisible();await expect(passes).toBeVisible();
  const multiplayer=page.getByRole('heading',{name:'Multiplayer',exact:true});
  await expect(multiplayer).toHaveCount(0);
  await expect(page.getByText(/Choose a game to start your first match/)).toHaveCount(0);
  await page.screenshot({path:info.outputPath('local-carousels.png')});
  expect(await computers.locator('[data-testid^="match-card-"]').evaluateAll(nodes=>nodes.map(node=>node.getAttribute('data-testid')))).toEqual([`match-card-${newComputer}`,`match-card-${oldComputer}`]);
  expect(await passes.locator('[data-testid^="match-card-"]').evaluateAll(nodes=>nodes.map(node=>node.getAttribute('data-testid')))).toEqual([`match-card-${newPass}`,`match-card-${oldPass}`]);
  expect((await computers.boundingBox())!.y).toBeLessThan((await passes.boundingBox())!.y);
  await expect(card(page,newComputer).getByRole('heading',{name:/Tic-tac-toe against Computer/})).toBeVisible();await expect(card(page,newPass).getByRole('heading',{name:'Tic-tac-toe against Player 2',exact:true})).toBeVisible();
  await expect(card(page,newPass).getByRole('button',{name:'Delete',exact:true})).toBeVisible();
  await frameCard(card(page,newComputer));
  await frameCard(card(page,newPass));
  await page.getByRole('button',{name:'Select',exact:true}).click();
  const newComputerCheckbox=card(page,newComputer).getByRole('checkbox',{name:'Select match'});
  const oldComputerCheckbox=card(page,oldComputer).getByRole('checkbox',{name:'Select match'});
  await expect(newComputerCheckbox).toHaveCount(1);
  await expect(oldComputerCheckbox).toHaveCount(1);
  await computers.getByRole('button',{name:'Select all',exact:true}).click();
  await expect(page.getByRole('button',{name:'Delete all in category',exact:true})).toBeEnabled();
  await expect(newComputerCheckbox).toBeChecked();
  await expect(oldComputerCheckbox).toBeChecked();
  await newComputerCheckbox.click();
  await expect(newComputerCheckbox).not.toBeChecked();
  await expect(oldComputerCheckbox).toBeChecked();
  await expect(page.getByRole('button',{name:'Delete selected (1)',exact:true})).toBeEnabled();
  await page.getByRole('button',{name:'Cancel',exact:true}).click();
  async function deleteLocalCard(id:string){
    const target=card(page,id);
    const dialog=page.getByRole('dialog',{name:'Delete this match?',exact:true});
    await target.getByRole('button',{name:'Delete',exact:true}).click();
    await expect(dialog.getByText('This deletes your match from your account and this device.',{exact:true})).toBeVisible();
    // Finish the removal before the post-click checkpoint reads the dialog's controls.
    await dialog.getByRole('button',{name:'Delete',exact:true}).click().then(async()=>{
      await dialog.waitFor({state:'detached'});
      await target.waitFor({state:'detached'});
    });
    await expect(target).toHaveCount(0);
  }
  for(const id of [newComputer,oldComputer])await deleteLocalCard(id);
  await expect(computers).toHaveCount(0);await expect(passes).toBeVisible();
  await frameCard(card(page,newPass));
  await page.screenshot({path:info.outputPath('local-carousels-pass-and-play-remains.png')});
  await deleteLocalCard(newPass);
  await expect(card(page,oldPass)).toBeVisible();
  // Keep the single card distinct from a row with a partially visible neighbor.
  await frameCard(card(page,oldPass));
  await expect(card(page,oldPass).getByRole('button',{name:'Delete',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('last-pass-and-play.png')});
  await deleteLocalCard(oldPass);
  await expect(passes).toHaveCount(0);
  const empty=page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true});
  await page.reload().then(()=>expect(empty).toBeInViewport({ratio:1}));
  await expect(page.getByTestId('computer-local-matches')).toHaveCount(0);await expect(page.getByTestId('pass-local-matches')).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Games',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('local-carousels-empty-after-reload.png')});
});

test('every multiplayer category scrolls horizontally and keeps its match state when reopened',async({page,request,isMobile},info)=>{
  test.setTimeout(90000);
  const owner=await createUser(request,uniqueName('Carousel owner')),opponent=await createUser(request,uniqueName('Carousel opponent'));
  const name=uniqueName('Carousel game'),gameId=await createGame(request,name);
  const groups=[
    {id:'your-turn',status:'ongoing',label:'Your turn'},
    {id:'opponent-turn',status:'ongoing',label:'Opponent’s turn'},
    {id:'waiting',status:'waiting_for_players',label:'Waiting for players'},
    {id:'finished',status:'over',label:'Finished'},
  ];
  const saved=new Map<string,any[]>();
  for(const group of groups){
    const matches=[];
    for(let i=0;i<2;i++){
      const created=await request.post('/matches',{headers:headers(owner),data:{game_id:gameId}});expect(created.ok(),await created.text()).toBeTruthy();const match=await created.json();
      if(group.status!=='waiting_for_players'){
        const joined=await request.post(`/matches/${match.id}/join`,{headers:headers(opponent)});expect(joined.ok(),await joined.text()).toBeTruthy();
        if(group.id==='your-turn'){
          const moved=await request.post(`/matches/${match.id}/moves`,{headers:headers(opponent),data:{move:{cell:0},expected_move_count:0}});expect(moved.ok(),await moved.text()).toBeTruthy();
        }else if(group.status==='over'){
          const left=await request.post(`/matches/${match.id}/leave`,{headers:headers(opponent)});expect(left.ok(),await left.text()).toBeTruthy();
        }
      }
      matches.push(await matchDetail(request,match.id,owner));
    }
    saved.set(group.id,matches);
  }
  await loginAs(page,owner);
  const firstRow=page.getByTestId('multiplayer-your-turn-carousel');
  await page.goto('/portal#matches').then(()=>
    expect(firstRow.getByRole('heading',{name:`${name} against ${opponent.display_name}`,exact:true})).toHaveCount(2));
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:/^(Your turn|Opponent’s turn|Waiting for players|Finished) · 2$/}))
    .toHaveText(groups.map(group=>`${group.label} · 2`));
  await expect(page.getByText(/^(?:On this device|Saved on this device)$/)).toHaveCount(0);
  const mutations:string[]=[];page.on('request',request=>{if(/^\/matches(?:\/|$)/.test(new URL(request.url()).pathname)&&!['GET','HEAD'].includes(request.method()))mutations.push(request.method());});
  for(const group of groups){
    const carousel=page.getByTestId(`multiplayer-${group.id}-carousel`),matches=saved.get(group.id)!;
    await expect(carousel).toBeVisible();
    await expect(page.getByRole('heading',{name:`${group.label} · 2`,exact:true})).toBeVisible();
    for(const match of matches){
      await expect(card(page,match.id)).toHaveCount(1);
      await expect(carousel.getByTestId(`match-card-${match.id}`).getByText(group.label,{exact:true})).toBeVisible();
    }
    const cards=carousel.locator('[data-testid^="match-card-"]');await expect(cards).toHaveCount(2);
    const geometry=await cards.evaluateAll(nodes=>nodes.map(node=>{const r=node.getBoundingClientRect();return{x:r.x,y:r.y,width:r.width};}));
    expect(Math.abs(geometry[0].y-geometry[1].y)).toBeLessThan(1);expect(geometry[0].width).toBe(300);expect(geometry[1].x-geometry[0].x).toBeGreaterThanOrEqual(300);
    expect(await carousel.evaluate(node=>['auto','scroll'].includes(getComputedStyle(node).overflowX))).toBe(true);
    if(isMobile){
      expect(await carousel.evaluate(node=>node.scrollWidth>node.clientWidth)).toBe(true);
      await carousel.evaluate(node=>{node.scrollLeft=node.scrollWidth;});expect(await carousel.evaluate(node=>node.scrollLeft)).toBeGreaterThan(0);
    }
    const target=cards.last(),targetId=(await target.getAttribute('data-testid'))!.replace('match-card-','');
    await frameCard(target);
    await expect(page.getByRole('heading',{name:`${group.label} · 2`,exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`multiplayer-${group.id}-last-card.png`)});
    // The stage mounts before its board. Keep the first gallery snapshot
    // and its controls on the same rendered screen.
    const stage=page.getByTestId('game-stage').and(page.locator('[data-painted-move-count]'));
    const board=stage.getByLabel('Game board. Use pieces and highlighted destinations.');
    const opened=group.status==='waiting_for_players'?page.getByTestId('match-details'):board;
    await target.getByRole('button',{name:'Open match',exact:true}).click().then(()=>expect(opened).toBeVisible());
    await expect(page).toHaveURL(new RegExp(`/match/${matches.find(match=>match.id===targetId)!.invite_code}$`));
    await expect(page.getByRole('button',{name:/^←\s+Matches$/})).toHaveCount(0);
    if(group.status==='waiting_for_players'){
      await showFully(page.getByRole('button',{name:'Add to match',exact:true}));
      await expect(page.getByText(opponent.display_name,{exact:true})).toBeInViewport({ratio:1});
    }else{
      await expect(board).toBeInViewport({ratio:1});
      await expectPaintedMarks(page,group.id==='your-turn'?1:0);
      if(group.status==='over')await expect(page.getByTestId('finished-board-outcome')).toBeInViewport({ratio:1});
    }
    await page.screenshot({path:info.outputPath(`multiplayer-${group.id}-opened.png`)});
    await ensureMatchMenuOpen(page);
    await expect(page.getByTestId('header-matches')).toBeInViewport({ratio:1});
    await selectDrawerItem(page,'matches');await expect(carousel).toBeVisible();
    for(const before of matches){
      const after=await matchDetail(request,before.id,owner);
      expect(after).toMatchObject({status:before.status,move_count:before.move_count,turn_of_player_indices:before.turn_of_player_indices,players:before.players,state:before.state});
    }
  }
  expect(mutations).toEqual([]);
  await expect(page.getByRole('button',{name:'Don’t send',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('all-match-carousels.png'),fullPage:true});
});

const coldCarousels=[
  {section:'finished',label:'Finished',title:'a cold finished carousel shows the server total before and after horizontal paging'},
  {section:'your-turn',label:'Your turn',title:'a cold turn carousel pages matches without a server total'},
] as const;
for(const {section,label,title} of coldCarousels){
  test(title,async({page,request},info)=>{
    await page.setViewportSize({width:390,height:720});
    const owner=await createUser(request,uniqueName('List reader'));
    await loginAs(page,owner);
    await page.route('**/storage/capabilities',route=>route.fulfill({json:{
      pagination:true,messenger_delta:true,match_rows:true,catalog_carousels:true,game_carousels:true,
    }}));
    await page.route('**/v2/users/me/*-games?*',route=>route.fulfill({json:{items:[],next_cursor:null}}));
    // The loopback backend lacks the paginated startup fallback and presence store.
    await page.route('**/v2/matches?*',route=>route.fulfill({json:{items:[],next_cursor:null}}));
    await page.route('**/messenger/presence',route=>route.fulfill({json:{online:[owner.id]}}));
    await page.route('**/messenger/match-changes*',route=>route.fulfill({json:{latest:1}}));
    const finished=section==='finished';
    const initialState={board:Array<number>(9).fill(-1),turn:0,winner:-1,over:false};
    const winningCells=[0,3,1,4,2];
    const items=Array.from({length:8},(_,index)=>({
      id:'history-'+index,game_id:'bundled-tictactoe',game_version:1,match_kind:'multiplayer',
      ...(finished?{status:'over',end_reason:'finished',outcome:{kind:'win',winner_indices:[0]},move_count:winningCells.length,turn_of_player_indices:null}
        :{status:'ongoing',move_count:0,turn_of_player_indices:[0]}),
      players:[
        {player_index:0,user_id:owner.id,kind:'human'},
        {player_index:1,user_id:'peer-'+index,kind:'human',name:'Rival '+(index+1)},
      ],
      owner_user_id:owner.id,created_at:new Date(2026,10,20-index).toISOString(),
    }));
    const reads:string[]=[];
    await page.route('**/v2/match-rows?*',route=>{
      const requestedSection=new URL(route.request().url()).searchParams.get('section');
      if(requestedSection)reads.push(requestedSection);
      return route.fulfill({json:{[section]:{items:requestedSection?items.slice(3):items.slice(0,3),
        next_cursor:requestedSection?null:'more',
        ...(finished?{total:items.length,non_tournament_total:items.length}:{})}}});
    });
    const histories=new Map(items.map(match=>{
      const board=[...initialState.board];
      const moves=finished?winningCells.map((cell,index)=>{
        const playerIndex=index%2;
        const over=index===winningCells.length-1;
        board[cell]=playerIndex;
        return {
          move_number:index+1,player_index:playerIndex,made_by_user_id:match.players[playerIndex].user_id,
          created_at:match.created_at,move:playerIndex===0?{cell}:null,
          new_state:{board:[...board],turn:1-playerIndex,winner:over?0:-1,over},
          next_turn_player_indices:over?null:[1-playerIndex],
        };
      }):[];
      return [match.id,moves] as const;
    }));
    await page.route(url=>/^\/matches\/history-\d+$/.test(url.pathname),route=>{
      const id=new URL(route.request().url()).pathname.split('/').at(-1)!;
      return route.fulfill({json:{...items.find(item=>item.id===id),state:histories.get(id)?.at(-1)?.new_state??initialState}});
    });
    // Match rows can prefetch recent moves for offline use, including these synthetic matches.
    await page.route(url=>/^\/v2\/matches\/history-\d+\/history$/.test(url.pathname),route=>{
      const url=new URL(route.request().url());
      const id=url.pathname.split('/')[3];
      const moves=histories.get(id)!;
      const start=Number(url.searchParams.get('start')??0);
      const stop=start+Number(url.searchParams.get('limit')??50);
      return route.fulfill({json:{
        initial_state:initialState,initial_turn_player_indices:[0],
        items:moves.slice(start,stop),total:moves.length,next_start:stop<moves.length?stop:null,
      }});
    });
    const row=page.getByTestId(`multiplayer-${section}-carousel`);
    await page.goto('/portal#matches').then(()=>expect(card(page,items[0].id)).toBeInViewport({ratio:1}));
    await expect(card(page,items[0].id)).toBeInViewport();
    await expect(card(page,items[0].id).getByRole('heading',{name:/against Rival 1$/})).toBeInViewport({ratio:1});
    await expect(page.getByRole('heading',{name:finished?'Finished · 8':'Your turn',exact:true})).toBeInViewport({ratio:1});
    if(finished){
      await expect(card(page,items[0].id).getByTestId('match-outcome')).toHaveText('You won');
    }
    expect(reads).toEqual([]);
    const diagnostics=page.getByRole('button',{name:'Don’t send',exact:true});
    await expect(diagnostics).toHaveCount(0);
    await page.screenshot({path:info.outputPath(`first-page-${section}-count.png`)});
    await row.evaluate(node=>{node.scrollLeft=310;});
    await expect(card(page,items[3].id)).toBeVisible();
    await expect(page.getByRole('heading',{name:`${label} · 8`,exact:true})).toBeInViewport({ratio:1});
    await frameCard(card(page,items[3].id));
    await expect(card(page,items[3].id).getByRole('heading',{name:/against Rival 4$/})).toBeInViewport({ratio:1});
    await expect(diagnostics).toHaveCount(0);
    await page.screenshot({path:info.outputPath(`second-page-${section}-count.png`)});
    expect(reads).toEqual([section]);
  });
}
