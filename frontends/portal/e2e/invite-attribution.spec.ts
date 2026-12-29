import {showFully,expectTurnName,checkDrawer,createGame,createUser,E2E_ADMIN_HEADERS,uniqueName} from './helpers';
import {test,expect,type APIRequestContext,type Page} from '@playwright/test';
import {verifiedSignInFixtures} from './auth-fixtures';

test.beforeEach(async({baseURL})=>{if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Invite attribution checks require a disposable loopback server.');});
async function lobby(request:APIRequestContext,scenario:string){
  // The large three-line heading made even fixed-length random digits
  // change the layout sample. Keep a distinct long title per fixture.
  const {project,repeatEachIndex,retry}=test.info();
  const name=`Multiplayer invitation game for ${scenario} on ${project.name} · ${repeatEachIndex}-${retry}`;
  const host=await createUser(request,uniqueName('Invite host')),gameId=await createGame(request,name);
  const response=await request.post('/matches',{headers:{'X-User-Id':host.id,'X-User-Password':host.password},data:{game_id:gameId}});expect(response.ok(),await response.text()).toBeTruthy();return {host,name,match:await response.json()};
}
async function checkUnjoinedLobby(page:Page,code:string,joinPath:string,sharePath:string){
  await expect(page.getByRole('button',{name:'Back to matches',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Leave match',exact:true})).toHaveCount(0);
  const join=page.getByRole('button',{name:'Join match',exact:true});
  const share=page.getByRole('button',{name:'Share link',exact:true});
  await expect(join).toBeInViewport({ratio:1});
  await expect(join).toBeEnabled();
  await expect(page.getByText('Your lobby is ready',{exact:true})).toHaveCount(0);
  expect((await join.boundingBox())!.y).toBeLessThan((await share.boundingBox())!.y);
  await page.screenshot({path:joinPath});
  await showFully(share);
  const matchCode=page.getByTestId('match-code');
  await expect(matchCode).toHaveText(code);
  await expect(matchCode).toBeInViewport({ratio:1});
  await expect(matchCode).toHaveCSS('direction','ltr');
  // The invite code must take up the same space regardless of its letters.
  const [narrowCode,wideCode]=await matchCode.evaluate(node=>{
    const context=document.createElement('canvas').getContext('2d')!;
    const style=getComputedStyle(node);
    context.font=`${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    return ['iiii','wwww'].map(text=>context.measureText(text).width);
  });
  expect(narrowCode).toBe(wideCode);
  await expect(page.getByRole('button',{name:'Copy code',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Friends who open this link join an available seat or watch the match.',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:sharePath});
}

async function attribution(request:APIRequestContext,id:string){
  const response=await request.get(`/admin/recruitment/${id}`,{headers:E2E_ADMIN_HEADERS});
  expect(response.status()).toBe(200);
  return (await response.json()).node;
}

for(const kind of ['match','invite'] as const)test(`anonymous ${kind} link survives guest signup and credits the match host`,async({page,request},info)=>{
  const {host,match,name:gameName}=await lobby(request,'guest '+kind),name=uniqueName('Recruited guest'),calls:{path:string;visitor:string|undefined}[]=[];
  await verifiedSignInFixtures(page,[]);
  page.on('request',request=>{const path=new URL(request.url()).pathname;if(path===`/matches/${match.id}`||path.startsWith('/invites/')||path==='/users')calls.push({path,visitor:request.headers()['x-visitor-id']});});
  const submit=page.getByRole('button',{name:'Continue as guest',exact:true});
  const alternatives=page.getByRole('button',{name:'Try a different login method',exact:true});
  const displayName=page.getByRole('textbox',{name:/Your name|Display name/});
  const guest=page.getByRole('button',{name:'Play as guest',exact:true});
  await page.goto(kind==='invite'?`/match/${match.invite_code}`:`/portal#match=${match.id}`)
    .then(()=>expect(page.getByRole('button',{name:'Test Google sign-in',exact:true})).toBeInViewport({ratio:1}));
  await expect(guest).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath(`guest-${kind}-login-ready.png`)});
  await guest.click().then(()=>showFully(alternatives));
  await expect(displayName).toBeInViewport({ratio:1});
  await expect(submit).toBeInViewport({ratio:1});
  await displayName.fill(name);
  await expect(displayName).toHaveValue(name);
  const created=page.waitForResponse(response=>response.request().method()==='POST'&&new URL(response.url()).pathname==='/users');
  await alternatives.scrollIntoViewIfNeeded();
  await expect(alternatives).toBeInViewport({ratio:1});
  await expect(submit).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath(`guest-${kind}-signup-ready.png`)});
  // The saved-account cases below hold the loading screens open. Here the
  // response may finish between frames, so capture the actual destination.
  await submit.click().then(()=>kind==='invite'
    ? expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeInViewport({ratio:1})
    : expect(page.getByRole('heading',{name:gameName,exact:true})).toBeInViewport());
  const user=await(await created).json();
  if(kind==='invite'){
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeInViewport({ratio:1});
    await expectTurnName(page,name);
    await page.screenshot({path:info.outputPath('guest-invite-opening-board.png')});
  }else{
    await expect(page.getByRole('heading',{name:gameName,exact:true})).toBeInViewport();
    await checkUnjoinedLobby(page,match.invite_code,info.outputPath('guest-match-join.png'),info.outputPath('guest-match-share.png'));
  }
  await checkDrawer(page,()=>expect(page.getByTestId('header-account')).toHaveAccessibleDescription(name));
  await expect.poll(()=>attribution(request,user.id)).toMatchObject({inviter_user_id:host.id,invite_source:1,via_match_id:match.id});
  const storedMatch=await request.get(`/matches/${match.id}`);const players=(await storedMatch.json()).players;
  if(kind==='invite')await expect.poll(async()=>{const response=await request.get(`/matches/${match.id}`);return(await response.json()).players.some((player:any)=>player.user_id===user.id);}).toBe(true);
  else expect(players.some((player:any)=>player.user_id===user.id)).toBe(false);
  const visitors=calls.map(call=>call.visitor);expect(visitors.length).toBeGreaterThanOrEqual(2);expect(visitors.every(Boolean)).toBe(true);expect(new Set(visitors).size).toBe(1);
  expect((await page.evaluate(()=>JSON.parse(localStorage.getItem('game-platform.accounts.v1')!)))[0]).not.toHaveProperty('referral_code');
});

for(const kind of ['match','invite'] as const)test(`a saved existing account receives attribution after opening an anonymous ${kind} link`,async({page,request},info)=>{
  const {host,name,match}=await lobby(request,'saved '+kind),existing=await createUser(request,uniqueName('Existing recruit'));
  let release!:()=>void,started!:()=>void;const gate=new Promise<void>(resolve=>{release=resolve;}),anonymousStarted=new Promise<void>(resolve=>{started=resolve;});
  let releaseSignedIn!:()=>void;
  const signedInGate=new Promise<void>(resolve=>{releaseSignedIn=resolve;});
  const source=kind==='invite'?`/invites/${match.invite_code}`:`/matches/${match.id}`;
  if(kind==='invite'){
    await page.route(`**${source}/accept`,async route=>{
      await signedInGate;
      await route.continue();
    });
  }
  await page.route(`**${source}`,async route=>{
    if(route.request().headers()['x-user-id']){
      if(kind==='match')await signedInGate;
      return route.continue();
    }
    const response=await route.fetch();
    started();await gate;await route.fulfill({response});
  });
  await page.addInitScript(account=>{if(window!==window.top)return;localStorage.setItem('game-platform.accounts.v1',JSON.stringify([account]));localStorage.setItem('game-platform.current-account.v1','visitor');},existing);
  try{
    await page.goto(kind==='invite'?`/match/${match.invite_code}`:`/portal#match=${match.id}`);await anonymousStarted;
    // The source detail has not returned, so rendered selectedMatch cannot be
    // the account handoff's only source of match/invitation context.
    const signIn=page.getByRole('button',{name:`Sign in as ${existing.display_name}`,exact:true});
    if(kind==='match'){
      await expect(signIn).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('saved-account-match-sign-in.png')});
    }
    await signIn.click();
    if(kind==='invite'){
      await expect(page.getByText('Loading match invitation…',{exact:true})).toBeInViewport();
      releaseSignedIn();
    }else{
      await expect(page.getByText('Loading BuildPlay…',{exact:true})).toBeInViewport();
      await expect(page.getByRole('heading',{name:'Matches',exact:true})).toHaveCount(0);
      await page.screenshot({path:info.outputPath('saved-account-match-held-loading.png')});
      releaseSignedIn();
      await expect(page.getByRole('heading',{name,exact:true})).toBeInViewport();
      await checkUnjoinedLobby(page,match.invite_code,info.outputPath('saved-account-match-join.png'),info.outputPath('saved-account-match-share.png'));
    }
    await checkDrawer(page,()=>expect(page.getByTestId('header-account')).toHaveAccessibleDescription(existing.display_name));
    await expect.poll(()=>attribution(request,existing.id)).toMatchObject({inviter_user_id:host.id,invite_source:1,via_match_id:match.id});
    await expect.poll(()=>page.evaluate(()=>localStorage.getItem('game-platform.invite-match.v1')||localStorage.getItem('game-platform.invite-token.v1'))).toBeNull();
    release();
    if(kind==='invite'){
      const first=page.getByRole('button',{name:'Cell 1',exact:true});
      await expect(first).toBeInViewport({ratio:1});
      await expect(first).toBeEnabled();
      await expectTurnName(page,existing.display_name);
    }
    await expect.poll(async()=>{
      const response=await request.get('/admin/conversion-funnel/events',{headers:E2E_ADMIN_HEADERS,params:{match_id:match.id}});
      expect(response.status()).toBe(200);
      const {items}=await response.json();
      return items.filter((event:{event:string})=>event.event==='link_opened').length;
    }).toBe(1);
  }finally{releaseSignedIn();release();}
});
