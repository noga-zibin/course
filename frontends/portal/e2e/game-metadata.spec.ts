import {test,expect,type APIRequestContext,type Page} from '@playwright/test';
import {showFully,ensureMatchDetailsOpen,createGame,createUser,loginAs,uniqueName} from './helpers';

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Game metadata checks require a disposable loopback server.');
});

async function cachedPackageIdentity(page:Page,gameId:string,version:number){
  return page.evaluate(({gameId,version})=>{
    for(const key of Object.keys(localStorage).filter(key=>key.startsWith('buildplay.shared.v1.'))){
      const game=JSON.parse(localStorage.getItem(key)!).responses?.[`/games/${gameId}/versions/${version}`];
      if(game)return {id:game.id,version:game.version};
    }
    return null;
  },{gameId,version});
}

async function updatePackage(request:APIRequestContext,gameId:string,description:string,allStatePublic:boolean){
  const data={description,all_state_public:allStatePublic};
  let response=await request.patch(`/games/${gameId}`,{data});
  for(let attempt=0;response.status()===429&&attempt<10;attempt++){
    await new Promise(resolve=>setTimeout(resolve,1000));response=await request.patch(`/games/${gameId}`,{data});
  }
  expect(response.status(),await response.text()).toBe(200);return response.json();
}

test('player screens hide game revisions while saved matches retain their exact package',async({page,request,hasTouch},info)=>{
  test.setTimeout(120000);
  const name=uniqueName('Game metadata'),gameId=await createGame(request,name);
  const original=await request.get(`/games/${gameId}`);expect(original.ok()).toBeTruthy();
  const game=await original.json();expect(game.version).toBe(1);
  const host=await createUser(request,'Game metadata player'),opponent=await createUser(request,'Game metadata opponent');
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const created=await request.post('/matches',{headers,data:{game_id:gameId}});
  expect(created.ok(),await created.text()).toBeTruthy();const match=await created.json();expect(match.game_version).toBe(1);
  const joined=await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password},data:{}});
  expect(joined.ok(),await joined.text()).toBeTruthy();
  const started=await joined.json();
  expect(started.game_version).toBe(1);
  // Seats are randomized. Inspect the playable board for the participant on turn.
  const active=started.players.find((player:{player_index:number})=>started.turn_of_player_indices.includes(player.player_index));
  expect([host.id,opponent.id]).toContain(active.user_id);
  await loginAs(page,active.user_id===host.id?host:opponent);
  const detailDownload=page.waitForResponse(response=>new URL(response.url()).pathname===`/games/${gameId}`&&response.status()===200);
  await page.goto(`/portal#game=${gameId}`).then(()=>page.getByTestId('play-online').waitFor());
  expect((await(await detailDownload).json()).version).toBe(1);
  await expect(page.getByTestId('play-online')).toBeVisible();
  for(const width of [390,1440]){
    await page.setViewportSize({width,height:900});
    const title=page.getByRole('heading',{name,exact:true}),metadata=title.locator('..');
    await expect(title).toBeInViewport({ratio:1});
    await expect(metadata.getByText(game.description,{exact:true})).toBeInViewport({ratio:1});
    const pass=metadata.getByRole('button',{name:'2 players · Pass and play',exact:true});
    await expect(pass).toBeInViewport({ratio:1});
    await expect(pass).toHaveText('2 players · Pass and play');
    expect(await page.locator('body').innerText()).not.toMatch(/\bv\s*1\b|\bversion\s*1\b/i);
    const overview=`game-detail-metadata-${width}.png`;
    await info.attach(overview,{
      body:await page.screenshot({path:info.outputPath(overview)}),contentType:'image/png',
    });
    if(width===390){
      if(hasTouch)await pass.tap();else await pass.click();
      const setup=page.getByRole('dialog',{name:'Pass and play',exact:true});
      await expect(setup.getByRole('textbox')).toHaveCount(2);
      await setup.getByRole('button',{name:'Cancel',exact:true}).click();
      await expect(setup).toBeHidden();
      const invite=page.getByTestId('play-online').getByRole('button',{name:'Invite your friends to play',exact:true});
      await showFully(invite);
      await expect(invite).toBeEnabled();
      const actions='game-detail-metadata-phone-actions.png';
      await info.attach(actions,{
        body:await page.screenshot({path:info.outputPath(actions)}),contentType:'image/png',
      });
      await showFully(title);
    }
  }
  const leaderboard=page.getByTestId('game-leaderboard');
  await expect(leaderboard.getByText('No ranked players yet.',{exact:true})).toBeVisible();
  await showFully(leaderboard);
  await expect(page.getByTestId('play-community').getByRole('button')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('metadata-community-and-leaderboard.png')});
  await expect.poll(()=>cachedPackageIdentity(page,gameId,1)).toEqual({id:gameId,version:1});

  // State visibility changes the playable package; wording alone keeps its version.
  expect((await updatePackage(request,gameId,'Updated catalog wording for a later release.',!game.all_state_public)).version).toBe(2);
  const cell=page.getByRole('button',{name:'Cell 1',exact:true});
  await page.goto(`/portal#match=${match.id}`).then(()=>expect(cell).toBeInViewport({ratio:1}));
  await expect(cell).toHaveAttribute('aria-disabled','false');
  await ensureMatchDetailsOpen(page);
  const matchTitle=page.getByRole('heading',{name,exact:true});
  await matchTitle.scrollIntoViewIfNeeded();
  await expect(matchTitle).toBeInViewport({ratio:1});
  const moves=page.getByTestId('match-details').getByText(/^0 moves · 2 players · Multiplayer/);
  await moves.scrollIntoViewIfNeeded();
  await expect(moves).toBeInViewport({ratio:1});
  const details=page.getByTestId('match-details');
  for(const player of [host,opponent])await showFully(details.getByText(player.display_name,{exact:true}));
  await expect(details.getByText('Current turn',{exact:true})).toBeInViewport({ratio:1});
  expect(await page.locator('body').innerText()).not.toMatch(/\bv\s*[12]\b|\bversion\s*[12]\b/i);
  await expect.poll(()=>cachedPackageIdentity(page,gameId,1)).toEqual({id:gameId,version:1});
  const preserved=await request.get(`/matches/${match.id}`,{headers});expect(preserved.ok()).toBeTruthy();
  expect(await preserved.json()).toMatchObject({id:match.id,game_id:gameId,game_version:1,status:'ongoing',move_count:0});
  await page.screenshot({path:info.outputPath('pinned-game-metadata.png')});
});
