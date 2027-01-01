import {expectPickerPictures,stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {showFully,expectTurnName,selectDrawerItem,ensureMatchDetailsClosed,ensureMatchDetailsOpen,createGame,createUser,createUserWithFixedAvatar,loginAs,uniqueName} from './helpers';
import {test,expect,type Page} from '@playwright/test';

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Player copy checks require a disposable loopback server.');
});

async function cachedName(page:Page,gameId:string,version:number){
  return page.evaluate(({gameId,version})=>{
    for(const key of Object.keys(localStorage).filter(key=>key.startsWith('buildplay.shared.v1.'))){
      const game=JSON.parse(localStorage.getItem(key)!).responses?.[`/games/${gameId}/versions/${version}`];
      if(game)return {name:game.name,id:game.id,version:game.version};
    }
    return null;
  },{gameId,version});
}

test('account settings omit the player code while profile editing and notification controls remain available',async({page,request},info)=>{
  const user=await createUserWithFixedAvatar(request,'Account copy player');
  const headers={'X-User-Id':user.id,'X-User-Password':user.password};
  const response=await request.get(`/users/${user.id}`,{headers});expect(response.ok()).toBeTruthy();
  const profile=await response.json();expect(profile).not.toHaveProperty('referral_code');
  await stubAccountCatalog(page.context());
  await loginAs(page,user);await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  const dialog=page.getByRole('dialog');
  await expect(dialog.getByRole('heading',{name:'Account menu',exact:true})).toBeVisible();
  await expect(dialog.getByRole('heading',{name:user.display_name,exact:true})).toBeVisible();
  await expect(dialog).not.toContainText('Your player code');
  await expect(dialog.getByRole('heading',{name:'Account push notifications',exact:true})).toBeVisible();
  await expect(dialog.getByRole('switch',{name:'Account push notifications',exact:true})).toBeVisible();
  await expect(dialog.getByRole('button',{name:'Log out',exact:true})).toBeVisible();
  const field=dialog.getByRole('textbox',{name:'Display name',exact:true});
  const save=dialog.getByRole('button',{name:'Save',exact:true});
  await dialog.getByRole('button',{name:'Edit profile',exact:true}).click().then(()=>showFully(field));
  await expect(field).toHaveValue(user.display_name);
  await expect(save).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('edit-original-name.png')});
  const nextName='Updated account copy player';
  await field.fill(nextName);
  await expect(field).toHaveValue(nextName);
  await save.scrollIntoViewIfNeeded();
  await expect(field).toBeInViewport({ratio:1});
  await expect(save).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('edit-revised-name.png')});
  const picture=dialog.getByRole('button',{name:'Change profile picture',exact:true});
  await expect(picture).toHaveText('Change profile picture');
  await expect(picture).toHaveAttribute('aria-expanded','false');
  await picture.click().then(()=>expectPickerPictures(page));
  const picker=dialog.getByTestId('avatar-picker');
  await expect(picker.getByRole('button').first()).toBeVisible();
  await expect(picker.getByRole('button')).toHaveCount(9);
  await expect(picture).toHaveAttribute('aria-expanded','true');
  const portrait=dialog.getByTestId('account-avatar-button');
  await expect(portrait).toHaveAttribute('aria-expanded','true');
  await expect(picker).toBeInViewport({ratio:1});
  await expect(field).toHaveValue(nextName);
  await expect(save).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('edit-picture-choices.png')});
  await portrait.click();
  await expect(picker).toHaveCount(0);
  await expect(picture).toHaveAttribute('aria-expanded','false');
  await expect(field).toHaveValue(nextName);
  const identity=dialog.getByRole('heading',{name:nextName,exact:true});
  // Keep the automatic click checkpoint out of the pending Save state.
  await save.click().then(()=>expect(identity).toBeVisible()).then(()=>expect(field).toBeHidden());
  await expect(dialog).not.toContainText('Your player code');
  await identity.scrollIntoViewIfNeeded();
  await expect(identity).toBeInViewport({ratio:1});
  const push=dialog.getByRole('switch',{name:'Account push notifications',exact:true});
  await push.scrollIntoViewIfNeeded();
  await expect(push).toBeInViewport({ratio:1});
  const saved=await request.get(`/users/${user.id}`,{headers});expect(saved.ok()).toBeTruthy();
  expect(await saved.json()).toMatchObject({id:user.id,display_name:nextName});
  await page.screenshot({path:info.outputPath('account-without-player-code.png')});

  // The push switch can fit while the enrollment button is below the dialog fold.
  const enrollment=dialog.getByRole('button',{name:'Enable on this device',exact:true});
  await showFully(enrollment);
  await expect(push).toBeInViewport({ratio:1});
  await expect(dialog.getByRole('switch',{name:'Show message previews',exact:true})).toBeInViewport({ratio:1});
  await expect(enrollment).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('account-notification-controls.png')});
});

test('legacy title tags stay hidden for cached pinned matches after the catalog name changes',async({page,request},info)=>{
  test.setTimeout(90000);
  const name=uniqueName('Legacy game title'),rawName=`${name} (Declarative)`,gameId=await createGame(request,rawName);
  const originalResponse=await request.get(`/games/${gameId}/versions/1`);expect(originalResponse.ok()).toBeTruthy();
  const original=await originalResponse.json();expect(original.name).toBe(rawName);
  const host=await createUser(request,'Legacy title host'),opponent=await createUser(request,'Legacy title opponent');
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const created=await request.post('/matches',{headers,data:{game_id:gameId}});expect(created.ok(),await created.text()).toBeTruthy();
  const match=await created.json();
  const joined=await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password},data:{}});expect(joined.ok(),await joined.text()).toBeTruthy();
  await loginAs(page,opponent);
  const firstCell=page.getByRole('button',{name:'Cell 1',exact:true});
  await page.goto(`/portal#match=${match.id}`).then(()=>expect(firstCell).toBeVisible());
  await expect(page.getByTestId('game-stage')).toBeVisible();await ensureMatchDetailsOpen(page);
  const pinnedTitle=page.getByRole('heading',{name,exact:true});
  await expect(page.getByTestId('match-details')).toBeVisible();
  await showFully(pinnedTitle);
  await expect(pinnedTitle).toBeInViewport({ratio:1});
  await expect(page.getByRole('heading',{name:rawName,exact:true})).toHaveCount(0);await ensureMatchDetailsClosed(page);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  await expect.poll(()=>cachedName(page,gameId,1)).toEqual({id:gameId,version:1,name:rawName});

  // A visibility change creates a later package while the older match stays pinned.
  const updated=await request.patch(`/games/${gameId}`,{data:{name,all_state_public:!original.all_state_public}});
  expect(updated.status(),await updated.text()).toBe(200);expect((await updated.json()).version).toBe(2);
  await page.route(`**/games/${gameId}/versions/1`,route=>route.abort());
  await page.reload().then(()=>expect(firstCell).toBeVisible());
  await expect(page.getByTestId('game-stage')).toBeVisible();await ensureMatchDetailsOpen(page);
  await expect(page.getByTestId('match-details')).toBeVisible();
  // The cached details dialog should look identical to the online one. Preserve both
  // views explicitly so gallery deduplication cannot hide a missing reload.
  await page.screenshot({path:info.outputPath('cached-pinned-details.png')});
  await showFully(pinnedTitle);
  await expect(pinnedTitle).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('cached-pinned-title.png')});
  await expect(page.getByRole('heading',{name:rawName,exact:true})).toHaveCount(0);await ensureMatchDetailsClosed(page);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  await expect.poll(()=>cachedName(page,gameId,1)).toEqual({id:gameId,version:1,name:rawName});
  const pinned=await request.get(`/games/${gameId}/versions/1`);expect(pinned.ok()).toBeTruthy();
  expect(await pinned.json()).toEqual(original);
  const current=await request.get(`/matches/${match.id}`,{headers});expect(current.ok()).toBeTruthy();
  expect(await current.json()).toMatchObject({id:match.id,game_id:gameId,game_version:1,status:'ongoing',move_count:0});
  await page.screenshot({path:info.outputPath('legacy-pinned-title.png')});
});

test('a slow profile lookup shows a loading label until the opponent name arrives',async({page,request})=>{
  const gameId=await createGame(request,uniqueName('Delayed player profile'));
  const host=await createUser(request,uniqueName('Delayed opponent'));
  const joiner=await createUser(request,uniqueName('Delayed profile viewer'));
  const created=await request.post('/matches',{
    headers:{'X-User-Id':host.id,'X-User-Password':host.password},
    data:{game_id:gameId,target_player_count:2},
  });
  expect(created.ok()).toBeTruthy();
  const match=await created.json();
  const joined=await request.post(`/matches/${match.id}/join`,{
    headers:{'X-User-Id':joiner.id,'X-User-Password':joiner.password},data:{},
  });
  expect(joined.ok()).toBeTruthy();
  const running=await joined.json();
  expect(running.status).toBe('ongoing');
  const first=running.players.find((seat:{player_index:number})=>seat.player_index===running.turn_of_player_indices[0]);
  const opponent=first.user_id===host.id?host:joiner;
  const viewer=opponent===host?joiner:host;
  let releaseProfile!:()=>void;
  const profileReady=new Promise<void>(resolve=>{releaseProfile=resolve;});
  await page.route(url=>url.pathname==='/users'&&(url.searchParams.get('ids')??'').split(',').includes(opponent.id),async route=>{
    await profileReady;
    await route.continue();
  });
  await loginAs(page,viewer);
  try{
    const board=page.getByTestId('game-stage').getByLabel('Game board. Use pieces and highlighted destinations.');
    await page.goto(`/portal#match=${match.id}`).then(()=>board.waitFor({state:'visible'}));
    await expect(page.getByTestId('game-stage')).toBeVisible();
    await expect(page.getByTestId('history-status')).toHaveText('Current turn · Loading…');
  }finally{releaseProfile();}
  await expect(page.getByTestId('history-status')).toHaveText(`Waiting for ${opponent.display_name}`);
  await expectTurnName(page,opponent.display_name);
});
