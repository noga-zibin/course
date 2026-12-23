import {test,expect} from '@playwright/test';
import {expectPaintedMarks,showFully,ensureMatchDetailsClosed,ensureMatchDetailsOpen,createGame,createUser,loginAs,uniqueName} from './helpers';

test.use({serviceWorkers:'allow'});

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Offline match checks require a disposable loopback server.');
});

test('match names and playable packages download without catalog entries and survive an offline restart',async({page,request,context},info)=>{
  test.setTimeout(90000);
  const name=uniqueName('Offline library game'),gameId=await createGame(request,name);
  const player=await createUser(request,uniqueName('Offline library player'));
  const opponent=await createUser(request,uniqueName('Offline library opponent'));
  const headers={'X-User-Id':opponent.id,'X-User-Password':opponent.password};
  const created=await request.post('/matches',{headers,data:{game_id:gameId}});
  expect(created.ok(),await created.text()).toBeTruthy();const match=await created.json();
  const joined=await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':player.id,'X-User-Password':player.password},data:{}});
  expect(joined.ok(),await joined.text()).toBeTruthy();

  expect(await joined.json()).toMatchObject({status:'ongoing',move_count:0,turn_of_player_indices:[0]});

  // None of the visible catalog/library lists can provide this match's title.
  let offline=false;
  const catalogPaths=new Set(['/games','/v2/games','/games/popular','/v2/games/popular','/users/me/recent-games','/v2/users/me/recent-games','/users/me/saved-games','/v2/users/me/saved-games']);
  await page.context().route(url=>catalogPaths.has(url.pathname)||url.pathname.startsWith('/v2/games/carousels'),route=>{
    if(offline)return route.abort('internetdisconnected');
    const url=new URL(route.request().url());
    const paged=url.pathname.startsWith('/v2/')&&url.pathname!=='/v2/games/carousels';
    return route.fulfill({json:paged?{items:[],next_cursor:null}:[]});
  });
  let releasePackage!:()=>void;
  const packageGate=new Promise<void>(resolve=>{releasePackage=resolve;});
  const packagePaths=new Set([`/games/${gameId}/versions/${match.game_version}`,`/matches/${match.id}/game`]);
  await context.route(url=>packagePaths.has(url.pathname),async route=>{
    await packageGate;
    await route.continue();
  });
  const card=page.getByTestId(`match-card-${match.id}`);
  try{
    await loginAs(page,player);
    const fallback=card.getByRole('heading',{name:`Match against ${opponent.display_name}`,exact:true});
    await page.goto('/portal#matches').then(()=>expect(fallback).toBeVisible({timeout:30000}));
    await expect(fallback).toBeInViewport({ratio:1,timeout:30000});
    await expect(card.getByRole('button',{name:'Open match',exact:true})).toBeEnabled();
    await page.screenshot({path:info.outputPath('match-before-download.png')});
  }finally{
    releasePackage();
  }
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  const cardTitle=card.getByRole('heading',{name:`${name} against ${opponent.display_name}`,exact:true});
  await expect(cardTitle).toBeInViewport({ratio:1,timeout:30000});
  await page.screenshot({path:info.outputPath('match-downloaded-title.png')});

  const downloaded=()=>page.evaluate(({userId,matchId,gameId,version})=>{
    const key=Object.keys(localStorage).find(key=>key.startsWith('buildplay.shared.v1.')&&key.endsWith(`.${userId}`));
    const data=key?JSON.parse(localStorage.getItem(key)!):null,responses=data?.responses||{};
    const snapshot=responses[`/matches/${matchId}`],game=responses[`/games/${gameId}/versions/${version}`];
    return {
      indexed:Array.isArray(responses['/matches'])&&responses['/matches'].some((item:any)=>item.id===matchId),
      snapshot:!!snapshot&&Object.hasOwn(snapshot,'state')&&snapshot.move_count===0,
      package:game?.id===gameId&&game.version===version&&!!game.server_code&&!!game.declarative_ui,
      name:responses['/portal/match-games']?.[`${gameId}@${version}`]?.name,
      catalogHasGame:(responses['/games']||[]).some((item:any)=>item.id===gameId),
    };
  },{userId:player.id,matchId:match.id,gameId,version:match.game_version});
  await expect.poll(downloaded,{timeout:30000}).toEqual({indexed:true,snapshot:true,package:true,name,catalogHasGame:false});
  await page.evaluate(async()=>{await navigator.serviceWorker.ready;});
  await expect.poll(()=>page.evaluate(()=>!!navigator.serviceWorker.controller)).toBe(true);

  offline=true;await context.setOffline(true);
  await page.reload().then(()=>expect(cardTitle).toBeVisible());
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(cardTitle).toBeVisible();
  await showFully(card);
  await page.screenshot({path:info.outputPath('match-offline-title.png')});
  const firstCell=page.getByRole('button',{name:'Cell 1',exact:true});
  await card.getByRole('button',{name:'Open match',exact:true}).click().then(()=>expect(firstCell).toBeEnabled());
  await ensureMatchDetailsOpen(page);
  await expect(page.getByTestId('match-details')).toBeVisible();
  const pinnedName=page.getByRole('heading',{name,exact:true});
  await showFully(pinnedName);
  await ensureMatchDetailsClosed(page);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  const status=page.getByTestId('history-status');
  const pendingStatus='Saved locally · waiting to sync';
  await firstCell.click().then(()=>expect(status).toHaveText(pendingStatus));
  await expect(page.getByTestId('game-stage').getByRole('button',{name:'Cell 1',exact:true,disabled:false})).toHaveCount(0);
  await ensureMatchDetailsOpen(page);
  const pendingMove=page.getByText(/Your move is saved and waiting for server confirmation/);
  await pendingMove.scrollIntoViewIfNeeded();
  await expect(pendingMove).toBeInViewport({ratio:1});
  const queued=()=>page.evaluate(({userId,matchId,gameId,version})=>{
    const key=Object.keys(localStorage).find(key=>key.startsWith('buildplay.shared.v1.')&&key.endsWith(`.${userId}`));
    const data=key?JSON.parse(localStorage.getItem(key)!):null;
    if(!data?.queues)return null;
    // Sync removes the last entry and saves the acknowledged snapshot in
    // the same write. Distinguish that from missing storage or a conflict.
    if(!Object.prototype.hasOwnProperty.call(data.queues,matchId)){
      return {removed:true,count:data.responses?.[`/matches/${matchId}`]?.move_count,
        conflict:!!data.conflicts?.[matchId],packageSaved:!!data.responses?.[`/games/${gameId}/versions/${version}`]?.server_code};
    }
    return {moves:data.queues[matchId].map((item:any)=>item.body),packageSaved:!!data?.responses?.[`/games/${gameId}/versions/${version}`]?.server_code};
  },{userId:player.id,matchId:match.id,gameId,version:match.game_version});
  await expect.poll(queued).toEqual({moves:[{move:{cell:0},expected_move_count:0}],packageSaved:true});
  await page.reload().then(()=>expect(status).toHaveText(pendingStatus));
  await ensureMatchDetailsOpen(page);
  await pinnedName.scrollIntoViewIfNeeded();
  await expect(pinnedName).toBeInViewport({ratio:1});
  await pendingMove.scrollIntoViewIfNeeded();
  await expect(pendingMove).toBeInViewport({ratio:1});
  await expect.poll(queued).toEqual({moves:[{move:{cell:0},expected_move_count:0}],packageSaved:true});
  await page.screenshot({path:info.outputPath('downloaded-offline-match.png')});
  offline=false;
  await context.setOffline(false);
  await expect.poll(async()=>{
    const response=await request.get(`/matches/${match.id}`,{headers});
    const current=await response.json();
    return {count:current.move_count,turn:current.turn_of_player_indices};
  },{timeout:30000}).toEqual({count:1,turn:[1]});
  // Server acknowledgement can precede both local reconciliation and paint.
  await expect.poll(queued,{timeout:30000}).toEqual({removed:true,count:1,conflict:false,packageSaved:true});
  await expect(pendingMove).toHaveCount(0);
  await showFully(pinnedName);
  await ensureMatchDetailsClosed(page);
  await expect(page.getByTestId('game-stage').locator('g[aria-label="X"]')).toHaveCSS('opacity','1');
  await expectPaintedMarks(page,1);
  await expect(status).toContainText(opponent.display_name);
  await page.screenshot({path:info.outputPath('match-synced-move.png')});
});
