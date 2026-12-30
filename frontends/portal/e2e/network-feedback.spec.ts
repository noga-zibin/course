import {expectPaintedMarks,showFully,selectDrawerItem,checkDrawer,createGame,createUser,loginAs,uniqueName} from './helpers';
import {expect,test,type APIRequestContext,type Locator,type Page,type Request} from '@playwright/test';
import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {verifiedSignInFixtures} from './auth-fixtures';

test.use({serviceWorkers:'block'});

async function holdRequest(page:Page,matches:(request:Request)=>boolean) {
  let count=0;
  let release!:()=>void;
  const held=new Promise<void>(resolve=>{release=resolve;});
  const origin=new URL(page.url()).origin;
  await page.route(url=>url.origin===origin,async route=>{
    if(!matches(route.request())) return route.fallback();
    count++;
    await held;
    await route.fallback();
  });
  return {count:()=>count,release};
}
const path=(request:Request)=>new URL(request.url()).pathname;
const spinner=(control:Locator)=>control.getByTestId('loading-spinner');

async function createLobby(request:APIRequestContext) {
  // Keep the waiting status on its own line even with narrow random digits.
  const name=uniqueName('Slow network multiplayer game'),gameId=await createGame(request,name);
  const owner=await createUser(request,uniqueName('Slow network owner'));
  const headers={'X-User-Id':owner.id,'X-User-Password':owner.password};
  const response=await request.post('/matches',{headers,data:{game_id:gameId,target_player_count:2}});
  expect(response.ok(),await response.text()).toBeTruthy();
  return {name,gameId,owner,match:await response.json()};
}

test('creating an invite shows immediate feedback and accepts one press',async({page,request},info)=>{
  const gameId=await createGame(request,uniqueName('Slow invite game'));
  await loginAs(page,await createUser(request,uniqueName('Slow invite owner')));
  const invite=page.getByTestId('play-online').getByRole('button',{name:'Invite your friends to play'});
  const leaderboard=page.getByTestId('game-leaderboard');
  // The leaderboard adds scroll range below the choices after the invite is enabled.
  await page.goto(`/portal#game=${gameId}`).then(async()=>{
    await expect(invite).toBeEnabled();
    await expect(leaderboard.getByText('No ranked players yet.',{exact:true})).toBeVisible();
  });
  await showFully(leaderboard);
  await expect(page.getByTestId('play-community').getByRole('button')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('invite-community-and-leaderboard.png')});
  // A wrapped game name can put the bottom of Invite below the fold.
  await showFully(page.getByTestId('play-online'));
  await expect(invite).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('invite-choice.png')});
  await invite.click();
  const create=page.getByRole('dialog',{name:'Multiplayer'}).getByRole('button',{name:'Create invite'});
  const posts=await holdRequest(page,request=>request.method()==='POST'&&path(request)==='/matches');
  const download=await holdRequest(page,request=>request.method()==='GET'&&path(request)===`/games/${gameId}`);
  const ready=page.getByText('Your lobby is ready',{exact:true});
  const saving=page.getByRole('alert').filter({hasText:'Saving match…'});
  try{
    await create.click();
    await expect(spinner(create)).toBeVisible({timeout:1000});
    await expect(create).toBeDisabled();
    await page.screenshot({path:info.outputPath('creating-invite.png')});
    await expect.poll(download.count).toBe(1);
    await create.dispatchEvent('click');
    download.release();
    await expect(spinner(saving)).toBeVisible();
    await expect(spinner(saving)).toBeInViewport({ratio:1});
    await expect(ready).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Share link',exact:true})).toHaveCount(0);
    await showFully(page.getByText(/1 of 2 seats filled/));
    await page.screenshot({path:info.outputPath('saving-invite.png')});
    await expect.poll(posts.count).toBe(1);
  }finally{download.release();posts.release();}
  await expect(page.getByRole('heading',{name:'Your lobby is ready'})).toBeVisible();
  await expect(saving).toHaveCount(0);
  const share=page.getByRole('button',{name:'Share link',exact:true});
  await share.scrollIntoViewIfNeeded();
  await expect(share).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Copy code',exact:true})).toBeInViewport({ratio:1});
  await showFully(ready);
  await page.screenshot({path:info.outputPath('saved-invite.png')});
  await showFully(page.getByRole('button',{name:'How to play',exact:true}));
  const leave=page.getByRole('button',{name:'Leave match',exact:true});
  await expect(leave).toBeEnabled();
  await expect(leave).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('saved-invite-actions.png')});
  expect(posts.count()).toBe(1);
});

test('opening a match from its card shows immediate feedback on both open controls',async({page,request},info)=>{
  const {owner,match,name}=await createLobby(request);
  await loginAs(page,owner);
  await page.goto('/portal#matches').then(()=>expect(page.getByTestId(`match-card-${match.id}`).getByRole('heading')).toContainText(name));
  const card=page.getByTestId(`match-card-${match.id}`);
  const link=card.getByRole('link'),button=card.getByRole('button',{name:'Open match',exact:true});
  await card.scrollIntoViewIfNeeded();
  await expect(link).toBeInViewport({ratio:1});
  await expect(button).toBeInViewport({ratio:1});
  let release!:()=>void;
  const held=new Promise<void>(resolve=>{release=resolve;});
  let reads=0;
  await page.route(url=>url.pathname===`/matches/${match.id}`,async route=>{
    const request=route.request();
    if(request.method()==='GET'&&request.headers()['x-link-open']==='1'){
      reads++;
      await held;
    }
    await route.fallback();
  });
  try{
    await link.click();
    await expect(spinner(link)).toBeVisible({timeout:1000});
    await expect(spinner(link)).toBeInViewport({ratio:1});
    await expect(spinner(button)).toBeInViewport({ratio:1});
    await expect(button).toBeDisabled();
    await page.screenshot({path:info.outputPath('opening-match-card.png')});
    await button.dispatchEvent('click');
    release();
    await expect(page.getByRole('heading',{name,exact:true})).toBeInViewport({ratio:1});
    const lobby=page.getByText('Your lobby is ready',{exact:true});
    await lobby.scrollIntoViewIfNeeded();
    await expect(lobby).toBeInViewport({ratio:1});
    await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('opened-match-invite.png')});
    // The invitation now precedes the roster. Visit the actions below it too.
    await showFully(page.getByRole('button',{name:'How to play',exact:true}));
    const leave=page.getByRole('button',{name:'Leave match',exact:true});
    await expect(leave).toBeEnabled();
    await expect(leave).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('opened-match-actions.png')});
    expect(reads).toBe(1);
  }finally{release();}
});

test('seeking match history shows immediate feedback while the frame loads',async({page,request},info)=>{
  const {owner,match}=await createLobby(request);
  const guest=await createUser(request,uniqueName('Slow history guest'));
  const headers={'X-User-Id':guest.id,'X-User-Password':guest.password};
  const join=await request.post(`/matches/${match.id}/join`,{headers});
  expect(join.ok(),await join.text()).toBeTruthy();
  const moved=await request.post(`/matches/${match.id}/moves`,{headers,data:{move:{cell:0},expected_move_count:0}});
  expect(moved.ok(),await moved.text()).toBeTruthy();
  await loginAs(page,owner);
  await page.goto(`/portal#match=${match.id}`).then(()=>expectPaintedMarks(page,1));
  const previous=page.getByTestId('history-previous');
  await expect(previous).toBeEnabled();
  await page.screenshot({path:info.outputPath('history-before-seek.png')});
  const reads=await holdRequest(page,request=>path(request).endsWith(`/matches/${match.id}/history`));
  try{
    await previous.click();
    await expect(spinner(previous)).toBeVisible({timeout:1000});
    await expect(previous).toBeDisabled();
    await expect.poll(reads.count).toBe(1);
    await expect(spinner(previous)).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('history-seek-pending.png')});
  }finally{reads.release();}
  // The turn label changes before the outgoing mark finishes fading.
  await expect(page.getByTestId('history-status')).toHaveText('Move 0 of 1').then(()=>expectPaintedMarks(page,0));
  await expect(spinner(previous)).toHaveCount(0);
  expect(reads.count()).toBe(1);
  await page.screenshot({path:info.outputPath('history-empty-board.png')});
});

test('toggling push notifications shows immediate feedback and restores the control',async({page,request},info)=>{
  const owner=await createUser(request,uniqueName('Slow notification settings owner'));
  await loginAs(page,owner);
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  const toggle=page.getByRole('switch',{name:'Account push notifications',exact:true});
  await expect(toggle).toBeChecked();
  await showFully(toggle);
  const writes=await holdRequest(page,request=>request.method()==='PATCH'&&path(request)===`/users/${owner.id}`);
  const pending=page.getByRole('progressbar',{name:'Loading…',exact:true});
  try{
    await toggle.click();
    await expect(pending).toBeVisible({timeout:1000});
    await expect(toggle).toBeDisabled();
    await expect(pending).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('push-pending.png')});
    await expect.poll(writes.count).toBe(1);
  }finally{writes.release();}
  await expect(toggle).not.toBeChecked();
  await expect(toggle).toBeEnabled();
  await expect(pending).toHaveCount(0);
  await expect(toggle).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('push-updated.png')});
  expect(writes.count()).toBe(1);
});

test('retrying previous opponents keeps the button visible and prevents a second retry',async({page,request},info)=>{
  const {owner,match}=await createLobby(request);
  let attempts=0;
  let release!:()=>void;
  const held=new Promise<void>(resolve=>{release=resolve;});
  await page.route(`**/matches/${match.id}/previous-opponents`,async route=>{
    attempts++;
    if(attempts===1) return route.fulfill({status:503,json:{detail:'Fixture unavailable'}});
    await held;
    await route.fulfill({json:[]});
  });
  await loginAs(page,owner);
  const retry=page.getByRole('button',{name:'Retry',exact:true});
  const error=page.getByText('Could not load previous opponents.',{exact:true});
  await page.goto(`/portal#match=${match.id}`).then(()=>error.waitFor());
  await expect(retry).toBeVisible();
  await showFully(retry);
  await expect(error).toBeInViewport({ratio:1});
  await expect(retry).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Don’t send',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('opponents-error.png')});
  try{
    await retry.click();
    await expect(spinner(retry)).toBeVisible({timeout:1000});
    await expect(spinner(retry)).toBeInViewport({ratio:1});
    await expect(retry).toBeInViewport({ratio:1});
    await expect(retry).toBeDisabled();
    await page.screenshot({path:info.outputPath('opponents-retrying.png')});
    await retry.dispatchEvent('click');
    await expect.poll(()=>attempts).toBe(2);
  }finally{release();}
  await expect(retry).toHaveCount(0);
  await expect(error).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeInViewport({ratio:1});
  await showFully(page.getByText('1 of 2 seats filled. The match starts automatically when all seats are filled.',{exact:true}));
  await expect(page.getByText('Your lobby is ready',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('opponents-recovered.png')});
  expect(attempts).toBe(2);
});

test('Google sign-in shows immediate feedback and ignores duplicate provider callbacks',async({page,request},info)=>{
  const account=await createUser(request,uniqueName('Slow Google sign-in'));
  await stubAccountCatalog(page.context());
  await verifiedSignInFixtures(page,[account]);
  const signIn=page.getByRole('button',{name:'Test Google sign-in',exact:true});
  await page.goto('/portal').then(()=>expect(signIn).toBeInViewport({ratio:1}));
  const posts=await holdRequest(page,request=>path(request)==='/auth/google');
  await page.evaluate(id=>{(window as any).__testGoogle.token=id;},account.id);
  try{
    await expect(signIn).toBeEnabled();
    await expect(signIn).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('google-sign-in-ready.png')});
    await signIn.click();
    const busy=page.getByRole('progressbar',{name:'Loading…',exact:true});
    await expect(busy).toBeVisible({timeout:1000});
    await expect(busy).toBeInViewport({ratio:1});
    await expect.poll(posts.count).toBe(1);
    await page.screenshot({path:info.outputPath('google-sign-in-pending.png')});
    await page.evaluate(id=>(window as any).__testGoogle.current({credential:id}),account.id);
  }finally{posts.release();}
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(account.display_name));
  await waitForAccountCatalog(page);
  await expect(page.getByRole('heading',{name:'Games',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('google-sign-in-returned-games.png')});
  expect(posts.count()).toBe(1);
});
