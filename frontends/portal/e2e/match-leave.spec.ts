import {test,expect,type APIRequestContext,type Page} from '@playwright/test';
import {currentMatchId,ensureMatchDetailsOpen,createGame,createUser,expectTurnName,loginAs,showFully,uniqueName} from './helpers';

const headers=(user:any)=>({'X-User-Id':user.id,'X-User-Password':user.password});

async function sharedLobby(request:APIRequestContext, openSeat=false) {
  const host=await createUser(request,uniqueName('Leave host')),guest=await createUser(request,uniqueName('Leave guest'));
  const name=uniqueName('Leave game'),gameId=await createGame(request,name,{openSeat});
  const created=await request.post('/matches',{headers:headers(host),data:{game_id:gameId}});
  expect(created.ok(),await created.text()).toBeTruthy();const match=await created.json();
  const invitation=await request.post(`/matches/${match.id}/invites`,{headers:headers(host),data:{}});
  expect(invitation.ok(),await invitation.text()).toBeTruthy();const invite=await invitation.json();
  const accepted=await request.post(`/invites/${invite.token}/accept`,{headers:headers(guest)});
  expect(accepted.ok(),await accepted.text()).toBeTruthy();
  return {host,guest,name,match};
}

async function listedMatches(request:APIRequestContext,user:any) {
  const response=await request.get('/matches',{headers:headers(user)});
  expect(response.ok(),await response.text()).toBeTruthy();return response.json();
}

function paintedBoard(page:Page){
  // The stage mounts with a spinner before the renderer reports its first scene.
  return page.getByTestId('game-stage').and(page.locator('[data-painted-move-count]'));
}

async function openFinishedBoard(page:Page,id:string,name:'Rematch'|'Open rematch'){
  const actions=page.getByTestId('finished-board-actions');
  const button=actions.getByRole('button',{name,exact:true});
  // The action row can appear while the saved game version is still loading.
  // Wait for both before the gallery records the navigation.
  await page.goto(`/portal#match=${id}`).then(()=>Promise.all([
    expect(paintedBoard(page)).toBeVisible(),
    expect(button).toBeEnabled(),
  ]));
  await expect(button).toBeInViewport({ratio:1});
  await expect(actions.getByText('Share match',{exact:true})).toBeInViewport({ratio:1});
  return button;
}

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Match leaving acceptance requires a disposable loopback server.');
});

for(const ending of ['played','left'] as const)test(`a guest can leave a finished match after they ${ending} without hiding it from the host`,async({page,request})=>{
  const {host,guest,name,match}=await sharedLobby(request);
  if(ending==='played'){
    for(const [index,cell] of [0,3,1,4,2].entries()){
      const moved=await request.post(`/matches/${match.id}/moves`,{headers:headers(index%2?host:guest),data:{move:{cell},expected_move_count:index}});
      expect(moved.ok(),await moved.text()).toBeTruthy();
    }
  }else{
    const preview=await request.post(`/matches/${match.id}/maybeLeave`,{headers:headers(guest)});
    expect(preview.ok(),await preview.text()).toBeTruthy();
    const departed=await request.post(`/matches/${match.id}/playerLeft`,{headers:headers(guest)});
    expect(departed.ok(),await departed.text()).toBeTruthy();const result=await departed.json();
    expect(result.status).toBe('over');expect(result.players.find((player:any)=>player.user_id===guest.id).active).toBe(false);
  }
  expect((await listedMatches(request,guest)).some((item:any)=>item.id===match.id)).toBe(true);
  await loginAs(page,guest);
  await openFinishedBoard(page,match.id,'Rematch');
  await ensureMatchDetailsOpen(page);
  await expect(page.getByRole('button',{name:'Leave match',exact:true})).toBeVisible();
  // The top drawer and the Leave action can both cut off the match
  // title. Capture the full title and roster between those two views.
  await showFully(page.getByRole('heading',{name,exact:true}));
  const drawer=page.getByRole('dialog',{name:'Match details',exact:true}).getByTestId('match-details');
  await showFully(drawer.getByText(guest.display_name,{exact:true}));
  await expect(drawer.getByText(host.display_name,{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Delete match',exact:true})).toHaveCount(0);
  const leave=page.getByRole('button',{name:'Leave match',exact:true});
  await leave.evaluate(element=>element.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'}));
  await expect(leave).toBeInViewport({ratio:1});
  await leave.click();
  await expect(page.getByText('This removes the match from your list. Other players can still see it.',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Preview leaving',exact:true})).toHaveCount(0);
  const empty=page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true});
  const confirm=page.getByRole('button',{name:'Confirm leaving',exact:true});
  await expect(confirm).toBeInViewport({ratio:1});
  await confirm.click().then(()=>expect(empty).toBeInViewport({ratio:1}));
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(empty).toBeInViewport({ratio:1});
  await expect(page.getByTestId(`match-card-${match.id}`)).toHaveCount(0);
  expect((await listedMatches(request,guest)).some((item:any)=>item.id===match.id)).toBe(false);
  expect((await listedMatches(request,host)).some((item:any)=>item.id===match.id)).toBe(true);
  const preserved=await request.get(`/matches/${match.id}`,{headers:headers(host)});
  expect(preserved.ok()).toBeTruthy();expect((await preserved.json()).status).toBe('over');
  await page.reload().then(()=>expect(empty).toBeInViewport({ratio:1}));
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true})).toBeInViewport();
  await expect(page.getByTestId(`match-card-${match.id}`)).toHaveCount(0);
});

test('an old board opens the live rematch and starts a new round once it ends',async({page,request},info)=>{
  const {host,guest,match}=await sharedLobby(request);
  const resign=async(id:string)=>{
    const path=`/matches/${id}`;
    const preview=await request.post(path+'/maybeLeave',{headers:headers(guest)});
    expect(preview.ok(),await preview.text()).toBeTruthy();
    const result=await request.post(path+'/playerLeft',{headers:headers(guest)});
    expect((await result.json()).status).toBe('over');
  };
  await resign(match.id);
  const path=`/matches/${match.id}/rematch`;
  const first=await (await request.post(path,{headers:headers(host)})).json();
  expect(first.status).toBe('ongoing');
  const expectLiveBoard=async(tab:Page,round:'live'|'new')=>{
    const board=paintedBoard(tab);
    // Both viewers wait for the host in the existing round. The next
    // round rotates the first move back to the guest.
    await Promise.all([
      expect(tab.getByTestId('finished-board-actions')).toHaveCount(0),
      expectTurnName(tab,round==='live'?host.display_name:guest.display_name),
    ]);
    await expect(board).toHaveAttribute('data-painted-move-count','0');
    await expect(board).toBeVisible();
    await expect(board.locator('svg').first()).toBeInViewport({ratio:1});
    const cells=board.getByRole('button',{name:/^Cell [1-9]$/});
    await expect(cells).toHaveCount(round==='live'?0:9);
    if(round==='new')await expect(cells.first()).toBeEnabled();
  };
  const spectator=await page.context().newPage();
  await loginAs(spectator,await createUser(request,uniqueName('Rematch spectator')));
  const watch=await openFinishedBoard(spectator,match.id,'Open rematch');
  await spectator.screenshot({path:info.outputPath('spectator-open-rematch.png')});
  await watch.click().then(()=>expectLiveBoard(spectator,'live'));
  expect(await currentMatchId(spectator)).toBe(first.id);
  await spectator.screenshot({path:info.outputPath('spectator-live-rematch.png')});
  await spectator.close();

  await loginAs(page,guest);
  const rematch=async(round:'live'|'new')=>{
    const button=await openFinishedBoard(page,match.id,'Rematch');
    await page.screenshot({path:info.outputPath(`rematch-from-finished-board-${round}.png`)});
    const response=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname===path);
    await button.click().then(()=>expectLiveBoard(page,round));
    const next=await (await response).json();
    expect(next.status).toBe('ongoing');
    await expect(page).toHaveURL(new RegExp('/match/'+next.invite_code+'$'));
    await page.screenshot({path:info.outputPath(`rematch-${round}-board.png`)});
    return next;
  };
  expect((await rematch('live')).id).toBe(first.id);
  await resign(first.id);
  const next=await rematch('new');
  expect([match.id,first.id]).not.toContain(next.id);
  expect(next.players.map((player:any)=>player.user_id).sort()).toEqual([host.id,guest.id].sort());
});

test('the host uses Leave match to close a waiting lobby',async({page,request})=>{
  const {host,guest,match}=await sharedLobby(request,true);
  await loginAs(page,host);
  const guestName=page.getByText(guest.display_name,{exact:true});
  await page.goto(`/portal#match=${match.id}`).then(()=>expect(guestName).toBeInViewport({ratio:1}));
  await expect(page.getByRole('button',{name:'Start match',exact:true})).toBeEnabled();
  await expect(guestName).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Delete match',exact:true})).toHaveCount(0);
  const inviteHelp=page.getByText('Friends who open this link join an available seat or watch the match.',{exact:true});
  await inviteHelp.scrollIntoViewIfNeeded();
  await expect(inviteHelp).toBeInViewport({ratio:1});
  await page.getByRole('button',{name:'Leave match',exact:true}).click();
  await expect(page.getByText('Leaving closes this lobby for everyone and refunds any tokens.',{exact:true})).toBeInViewport({ratio:1});
  const empty=page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true});
  const confirm=page.getByRole('button',{name:'Confirm leaving',exact:true});
  await expect(confirm).toBeInViewport({ratio:1});
  await confirm.click().then(()=>expect(empty).toBeInViewport({ratio:1}));
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(empty).toBeInViewport({ratio:1});
  await expect(page.getByTestId(`match-card-${match.id}`)).toHaveCount(0);
  for(const user of [host,guest])expect((await listedMatches(request,user)).some((item:any)=>item.id===match.id)).toBe(false);
  expect((await request.get(`/matches/${match.id}`,{headers:headers(guest)})).status()).toBe(404);
});
