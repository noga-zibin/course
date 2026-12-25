import {confirmPassAndPlay,expectPaintedMarks,showFully,selectDrawerItem,currentMatchId,ensureMatchMenuOpen,ensureMatchDetailsOpen,ensureMatchDetailsClosed,createGame,createUser,loginAs,uniqueName,chooseComputerDifficulty} from './helpers';
import {test,expect,type APIRequestContext,type Locator,type Page} from '@playwright/test';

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
  const row=card(page,match.id);
  await page.goto('/portal#matches').then(()=>
    expect(row.getByRole('heading',{name:`${name} against ${beforeHost.display_name}`,exact:true})).toBeVisible());
  await frameCard(row);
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
  await page.getByRole('button',{name:'Confirm leaving',exact:true}).click();await expect(row.getByRole('button',{name:'Delete',exact:true})).toBeVisible();await expect(row.getByRole('button',{name:'Leave',exact:true})).toHaveCount(0);
  await frameCard(row);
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
  await page.goto('/portal#match='+match.id).then(()=>page.getByText('Waiting for the host',{exact:true}).waitFor());
  await expect(page.getByText('Waiting for the host',{exact:true})).toBeInViewport({ratio:1});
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
  await page.getByRole('button',{name:'Confirm leaving',exact:true}).click();
  expect((await left).ok()).toBeTruthy();await expect(row).toHaveCount(0,{timeout:15000});
  await expect(page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true})).toBeInViewport();
  const remaining=await matchDetail(request,match.id,host);expect(remaining.status).toBe('waiting_for_players');expect(remaining.players.some((player:any)=>player.user_id===guest.id&&player.active!==false)).toBe(false);
  expect((await listed(request,host)).some((item:any)=>item.id===match.id)).toBe(true);expect((await listed(request,guest)).some((item:any)=>item.id===match.id)).toBe(false);
});

test('local carousels are newest first, show opponent labels and disappear independently when emptied',async({page,request},info)=>{
  test.setTimeout(60000);
  await loginAs(page,await createUser(request,uniqueName('Single-player list owner')));
  // Both carousels are also absent during boot and while the list is loading.
  const emptyList=page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true});
  await page.goto('/portal#matches').then(()=>expect(emptyList).toBeInViewport());
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(page.getByTestId('computer-local-matches')).toHaveCount(0);await expect(page.getByTestId('pass-local-matches')).toHaveCount(0);
  async function start(computer:boolean){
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
    return await currentMatchId(page);
  }
  const oldComputer=await start(true),newComputer=await start(true),oldPass=await start(false),newPass=await start(false);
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
  for(const id of [newComputer,oldComputer]){await card(page,id).getByRole('button',{name:'Delete',exact:true}).click();await expect(page.getByText('This deletes your match from your account and this device.',{exact:true})).toBeVisible();await page.getByRole('button',{name:'Delete',exact:true}).last().click();await expect(card(page,id)).toHaveCount(0);}
  await expect(computers).toHaveCount(0);await expect(passes).toBeVisible();
  await frameCard(card(page,newPass));
  await card(page,newPass).getByRole('button',{name:'Delete',exact:true}).click();await page.getByRole('button',{name:'Delete',exact:true}).last().click();await expect(card(page,newPass)).toHaveCount(0);await expect(card(page,oldPass)).toBeVisible();
  // Keep the single card distinct from a row with a partially visible neighbor.
  await frameCard(card(page,oldPass));
  await expect(card(page,oldPass).getByRole('button',{name:'Delete',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('last-pass-and-play.png')});
  await card(page,oldPass).getByRole('button',{name:'Delete',exact:true}).click();await page.getByRole('button',{name:'Delete',exact:true}).last().click();await expect(passes).toHaveCount(0);
  await page.reload().then(()=>expect(page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true})).toBeInViewport());
  await expect(page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true})).toBeInViewport();
  await expect(page.getByTestId('computer-local-matches')).toHaveCount(0);await expect(page.getByTestId('pass-local-matches')).toHaveCount(0);
});

test('every multiplayer category scrolls horizontally and keeps its match state when reopened',async({page,request,isMobile},info)=>{
  test.setTimeout(90000);
  const owner=await createUser(request,uniqueName('Carousel owner')),opponent=await createUser(request,uniqueName('Carousel opponent'));
  const name=uniqueName('Carousel game'),gameId=await createGame(request,name);
  const groups=[
    {id:'your-turn',status:'ongoing',label:'Your turn'},
    {id:'opponent-turn',status:'ongoing',label:'Opponent’s turn'},
    {id:'finished',status:'over',label:'Finished'},
    {id:'waiting',status:'waiting_for_players',label:'Waiting for players'},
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
    await target.getByRole('button',{name:'Open match',exact:true}).click();
    await expect(page).toHaveURL(new RegExp(`/match/${matches.find(match=>match.id===targetId)!.invite_code}$`));
    await expect(page.getByRole('button',{name:/^←\s+Matches$/})).toHaveCount(0);
    if(group.status==='waiting_for_players'){
      await showFully(page.getByRole('button',{name:'Add to match',exact:true}));
      await expect(page.getByText(opponent.display_name,{exact:true})).toBeInViewport({ratio:1});
    }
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

test('a cold match carousel preloads its own next cards on horizontal scroll',async({page,request})=>{
  await page.setViewportSize({width:390,height:720});
  const owner=await createUser(request,uniqueName('List reader'));
  await loginAs(page,owner);
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{
    pagination:true,messenger_delta:true,match_rows:true,catalog_carousels:true,game_carousels:true,
  }}));
  await page.route('**/v2/users/me/*-games?*',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.route('**/messenger/match-changes*',route=>route.fulfill({json:{latest:1}}));
  const items=Array.from({length:8},(_,index)=>({
    id:'history-'+index,game_id:'bundled-tictactoe',game_version:1,match_kind:'multiplayer',
    status:'ongoing',turn_of_player_indices:[0],players:[
      {player_index:0,user_id:owner.id,kind:'human'},
      {player_index:1,user_id:'peer-'+index,kind:'human',name:'Rival '+(index+1)},
    ],
    owner_user_id:owner.id,move_count:0,created_at:new Date(2026,10,20-index).toISOString(),
  }));
  const reads:string[]=[];
  await page.route('**/v2/match-rows?*',route=>{
    const params=new URL(route.request().url()).searchParams,section=params.get('section');
    if(section)reads.push(section);
    return route.fulfill({json:{'your-turn':section
      ?{items:items.slice(3),next_cursor:null}:{items:items.slice(0,3),next_cursor:'more'}}});
  });
  await page.route('**/matches/history-*',route=>{
    const id=new URL(route.request().url()).pathname.split('/').at(-1);
    return route.fulfill({json:{...items.find(item=>item.id===id),state:{}}});
  });
  const row=page.getByTestId('multiplayer-your-turn-carousel');
  await page.goto('/portal#matches').then(()=>expect(card(page,items[0].id)).toBeInViewport({ratio:1}));
  await expect(card(page,items[0].id)).toBeInViewport();
  await expect(card(page,items[0].id).getByRole('heading',{name:/against Rival 1$/})).toBeInViewport({ratio:1});
  await expect(page.getByText('Your turn · 3+',{exact:true})).toBeVisible();
  expect(reads).toEqual([]);
  await page.screenshot({path:test.info().outputPath('partial-turn-count.png')});
  await row.evaluate(node=>{node.scrollLeft=310;});
  await expect(card(page,items[3].id)).toBeVisible();
  await expect(page.getByText('Your turn · 8',{exact:true})).toBeVisible();
  await frameCard(card(page,items[3].id));
  await expect(card(page,items[3].id).getByRole('heading',{name:/against Rival 4$/})).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('loaded-turn-count.png')});
  expect(reads).toEqual(['your-turn']);
});
