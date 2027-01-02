import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {expectTurnName,expectPaintedMarks,showFully,selectDrawerItem,ensureMatchMenuOpen,createGame,createUser,loginAs,uniqueName} from './helpers';
import {test,expect,type APIRequestContext,type Locator,type Page} from '@playwright/test';
import {logoutAndSignIn,seedAccounts,verifiedSignInFixtures} from './auth-fixtures';
import {randomUUID} from 'node:crypto';
import {fakeWebPush} from './web-push-fixture';

const headers=(user:any)=>({'X-User-Id':user.id,'X-User-Password':user.password});
async function createMatch(request:APIRequestContext,user:any,gameId:string) {
  const response=await request.post('/matches',{headers:headers(user),data:{game_id:gameId}});
  expect(response.ok(),await response.text()).toBeTruthy();return response.json();
}
async function acceptInvite(request:APIRequestContext,host:any,guest:any,matchId:string) {
  const invite=await (await request.post(`/matches/${matchId}/invites`,{headers:headers(host),data:{}})).json();
  const accepted=await request.post(`/invites/${invite.token}/accept`,{headers:headers(guest)});expect(accepted.ok()).toBeTruthy();
}
async function inbox(request:APIRequestContext,user:any) {
  const response=await request.get('/users/me/notifications',{headers:headers(user)});
  expect(response.ok(),await response.text()).toBeTruthy();return response.json();
}
async function unreadTurns(request:APIRequestContext,user:any) {
  const response=await request.get('/users/me/attention',{headers:headers(user)});
  expect(response.ok(),await response.text()).toBeTruthy();return (await response.json()).matches;
}
async function move(request:APIRequestContext,user:any,matchId:string,cell:number,expectedMoveCount:number) {
  const response=await request.post(`/matches/${matchId}/moves`,{headers:headers(user),data:{move:{cell},expected_move_count:expectedMoveCount}});
  expect(response.ok(),await response.text()).toBeTruthy();return response.json();
}
async function openWithRecentGame(page:Page){
  await stubAccountCatalog(page.context());
  const recent=page.getByTestId('recentGames');
  const cover=recent.getByRole('img').first();
  await page.goto('/portal').then(async()=>{
    await page.getByTestId('daily-seed-card').locator('img').first().evaluate((image:HTMLImageElement)=>image.decode());
    await showFully(recent).then(()=>cover.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode()));
  });
  await expect(cover).toBeInViewport({ratio:1});
}
async function visibleInboxEntry(page:Page,id:string){
  // Cards can paint before the web modal exposes its dialog role.
  const testId='notification-'+id;
  const dialog=page.getByRole('dialog',{name:'Notifications',exact:true});
  await dialog.getByTestId(testId).scrollIntoViewIfNeeded();
  // Keep checking the card itself as the inbox closes during navigation.
  const entry=page.getByTestId(testId);
  await expect(entry).toBeVisible();
  await expect(entry).toBeInViewport({ratio:1});
  return entry;
}
async function openInboxEntry(page:Page,id:string,afterClick?:()=>Promise<void>){
  const entry=await visibleInboxEntry(page,id);
  await entry.click().then(afterClick);
}
async function openRematchEntry(page:Page,id:string,path:string,destination:Locator){
  const entry=await visibleInboxEntry(page,id);
  // The previous result also links to a match. Check the new card by ID
  // and capture its action before navigation replaces the inbox.
  await expect(entry).toHaveAccessibleName(/ Open match$/);
  await expect(entry.getByText('Open match',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path});
  // Don't inventory the closing inbox while the screenshot shows the match.
  await entry.click().then(()=>entry.waitFor({state:'hidden'}))
    .then(()=>expect(destination).toBeEnabled());
}
test.beforeEach(async({baseURL})=>{if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Notification acceptance uses only a disposable loopback server.');});

test('the open multiplayer board plays a cue each time the local player gains the turn',async({page,request},info)=>{
  const opponent=await createUser(request,uniqueName('Turn cue opponent'));
  const player=await createUser(request,uniqueName('Turn cue player'));
  const match=await createMatch(request,player,await createGame(request,uniqueName('Turn cue')));
  await acceptInvite(request,player,opponent,match.id);
  await loginAs(page,player);
  await page.addInitScript(()=>{
    if(window!==window.top)return;
    const start=AudioBufferSourceNode.prototype.start;
    AudioBufferSourceNode.prototype.start=function(...args){
      start.apply(this,args);
      const root=document.documentElement;
      root.dataset.turnSounds=String(Number(root.dataset.turnSounds??0)+1);
    };
  });
  const soundCount=()=>page.locator('html').evaluate(node=>Number(node.dataset.turnSounds??0));
  const waiting=()=>expect(page.getByTestId('history-status')).toHaveText(`Waiting for ${opponent.display_name}`);
  await page.goto('/match/'+match.invite_code).then(waiting);
  await expectPaintedMarks(page,0);
  await page.keyboard.press('u');
  expect(await soundCount()).toBe(0);

  await move(request,opponent,match.id,0,0);
  await expectPaintedMarks(page,1);
  await expect.poll(soundCount).toBe(1);
  await page.screenshot({path:info.outputPath('first-cued-turn.png')});
  await page.getByTestId('game-stage').getByRole('button',{name:'Cell 4',exact:true}).click()
    .then(()=>expectPaintedMarks(page,2)).then(waiting);
  expect(await soundCount()).toBe(1);

  await move(request,opponent,match.id,1,2);
  await expectPaintedMarks(page,3);
  await expect.poll(soundCount).toBe(2);
  await page.screenshot({path:info.outputPath('second-cued-turn.png')});
  await page.reload().then(()=>expectPaintedMarks(page,3));
  await page.keyboard.press('u');
  expect(await soundCount()).toBe(0);
  await page.screenshot({path:info.outputPath('quiet-turn-cue-reload.png')});
});

test('notification cards use the chat activity timestamp format',async({page,request})=>{
  await stubAccountCatalog(page.context());
  const user=await createUser(request,uniqueName('Notification dates'));
  await loginAs(page,user);
  const now=await page.evaluate(()=>new Date(2026,11,15,16,0).getTime());
  await page.clock.setFixedTime(now);
  const stamps=await page.evaluate(()=>[
    new Date(2026,11,15,12,34,56),new Date(2026,11,14,12,34,56),
    new Date(2026,11,11,12,34,56),new Date(2026,11,1,12,34,56),
    new Date(2025,11,31,12,34,56),
  ].map(date=>date.toISOString()));
  const items=stamps.map((created_at,index)=>({
    id:'date-'+index,event:'feedback',title:'Feedback update',body:'Sample update',
    url:'/portal#feedback',created_at,read_at:null,
  }));
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:{items,next_cursor:null,unread_count:items.length}}));
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'notifications');
  const labels=['12:34 PM','Yesterday','Friday','Dec 1','Dec 31, 2025'];
  const dialog=page.getByRole('dialog',{name:'Notifications',exact:true});
  for(const [index,label] of labels.entries()){
    const card=dialog.getByTestId('notification-date-'+index);
    await showFully(card);
    await expect(card.getByText(label,{exact:true})).toBeVisible();
    await expect(card.getByText(label,{exact:true})).toBeInViewport({ratio:1});
    await expect(card).toHaveAccessibleName(`Feedback update. Sample update ${label} Open`);
  }
});

test('a current account still sees a failed notification enrollment',async({page,request})=>{
  await stubAccountCatalog(page.context());
  const alice=await createUser(request,uniqueName('Current enrollment'));
  await fakeWebPush(page);await loginAs(page,alice);
  await page.route('**/push/subscriptions',route=>route.fulfill(route.request().method()==='POST'?{status:503,json:{detail:'Current device enrollment failed.'}}:{json:[]}));
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  await page.getByRole('button',{name:'Enable on this device',exact:true}).click();
  await expect(page.getByText('Not enabled on this device',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Don’t send',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByText('Current device enrollment failed.',{exact:true})).toBeVisible();
  await expect(page.getByText('Current device enrollment failed.',{exact:true})).toBeInViewport({ratio:1});
});

test('a rejected enrollment from the previous account stays out of the next account and report',async({page,request},info)=>{
  await stubAccountCatalog(page.context());
  const alice=await createUser(request,'Enrollment Alice with a long display name');
  const bob=await createUser(request,'Enrollment Bob with a long display name');
  const marker='private-alice-enrollment-failure';
  await fakeWebPush(page);await verifiedSignInFixtures(page,[alice,bob]);await seedAccounts(page,[alice,bob]);
  let release!:()=>void,entered!:()=>void;
  const held=new Promise<void>(resolve=>{release=resolve;}),requested=new Promise<void>(resolve=>{entered=resolve;});
  const subscriptions=new Map<string,any>();
  await page.route('**/push/subscriptions',async route=>{
    const id=route.request().headers()['x-user-id'];
    if(route.request().method()==='POST'){
      if(id===alice.id){entered();await held;return route.fulfill({status:403,json:{detail:marker}});}
      subscriptions.set(id,route.request().postDataJSON());
    }
    return route.fulfill({json:subscriptions.has(id)?[subscriptions.get(id)]:[]});
  });
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  await page.getByRole('button',{name:'Enable on this device',exact:true}).click();await requested;
  await logoutAndSignIn(page,bob);
  const failed=page.waitForResponse(response=>response.url().endsWith('/push/subscriptions')&&response.request().method()==='POST'&&response.status()===403);
  release();await failed;
  const declineReport=page.getByRole('button',{name:'Don’t send',exact:true});
  await expect(declineReport).toBeInViewport({ratio:1});
  await declineReport.click();
  await waitForAccountCatalog(page);
  // A completed current-account enrollment proves that the old operation has
  // finished and the controller queue advanced, without a timing-only wait.
  await selectDrawerItem(page,'account');
  const enabled=page.getByText('Enabled on this device',{exact:true});
  await expect(enabled).toBeVisible();
  await showFully(enabled);
  await page.screenshot({path:info.outputPath('second-account-enrolled.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByText(marker,{exact:false})).toHaveCount(0);
  let report:any;
  await page.route('**/bug-reports',async route=>{report=route.request().postDataJSON();return route.fulfill({status:201,json:{id:'notification-privacy-fixture'}});});
  await page.getByRole('button',{name:'Report a bug or request a feature',exact:true}).click()
    .then(async()=>{
      await page.getByRole('button',{name:'Remove screenshot',exact:true}).waitFor();
      const preview=page.getByRole('img',{name:'Screenshot captured before opening this report',exact:true});
      await preview.evaluate((image:HTMLImageElement)=>image.decode());
      await expect(preview).toBeInViewport({ratio:1});
    });
  await expect(page.getByRole('button',{name:'Send report',exact:true})).toBeDisabled();
  await page.screenshot({path:info.outputPath('second-account-empty-report.png')});
  await page.getByRole('textbox',{name:'Bug or feature request',exact:true}).fill('Bob reports a separate issue after changing accounts.');
  await page.getByRole('button',{name:'Send report',exact:true}).click();
  const conversation=page.getByRole('button',{name:'View conversation',exact:true});
  await expect(page.getByRole('button',{name:'Allow and send',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('second-account-sharing.png')});
  await page.getByRole('button',{name:'Allow and send',exact:true}).click()
    .then(()=>expect(conversation).toBeInViewport({ratio:1}));
  await expect.poll(()=>report).toBeTruthy();
  expect(JSON.stringify(report)).not.toContain(marker);
});

test('a turn update appears in-app with push disabled and opens its match',async({page,request})=>{
  const alice=await createUser(request,uniqueName('Match host')),bob=await createUser(request,uniqueName('Match opponent'));
  await request.patch(`/users/${bob.id}`,{headers:headers(bob),data:{notifications_enabled:false}});
  const match=await createMatch(request,bob,await createGame(request,uniqueName('Turn notification game')));
  await acceptInvite(request,bob,alice,match.id);
  await loginAs(page,bob);await openWithRecentGame(page);
  await move(request,alice,match.id,0,0);
  const entry=(await inbox(request,bob)).items.find((item:any)=>item.event==='turn');expect(entry).toBeTruthy();
  await selectDrawerItem(page,'notifications');
  // The board can mount while the inbox still shows a busy indicator.
  const heading=page.getByRole('heading',{name:'Notifications',exact:true});
  await openInboxEntry(page,entry.id,()=>heading.waitFor({state:'detached'}));
  await expect(page).toHaveURL(new RegExp(`/match/${match.invite_code}$`));
  await expect(page.getByRole('heading',{name:'Notifications',exact:true})).toHaveCount(0);
  await expectPaintedMarks(page,1);
  await expectTurnName(page,bob.display_name);
  await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeInViewport({ratio:1});
  expect((await inbox(request,bob)).items.some((item:any)=>item.id===entry.id)).toBe(false);
});

test('a group chat notification opens over its latest ongoing match',async({page,request},info)=>{
  const host=await createUser(request,uniqueName('Group host'));
  const opponent=await createUser(request,uniqueName('Group opponent'));
  const reader=await createUser(request,uniqueName('Group reader'));
  const title='Friday games';
  const room={id:'c'.repeat(64),title,members:{
    [host.id]:host.display_name,[opponent.id]:opponent.display_name,[reader.id]:reader.display_name,
  }};
  const game=await createGame(request,uniqueName('Group game'));
  const older=await createMatch(request,host,game);
  const latest=await createMatch(request,host,game);
  for(const match of [older,latest])await acceptInvite(request,host,opponent,match.id);
  // Distinguish the latest board from the earlier invitation in the transcript.
  await move(request,opponent,latest.id,0,0);
  const stamp=Date.now();
  const messages=[older,latest].map((match,index)=>({
    id:randomUUID(),room,sender:host.id,kind:'match',match_id:match.id,text:match.invite_code,stamp:stamp+index,
  }));
  const notifications:{id:string;event:string;url:string;title:string;body:string;created_at:string;read_at:null}[]=[];
  const notification=(text:string)=>{
    const id=randomUUID(),time=stamp+messages.length;
    messages.push({id,room,sender:host.id,kind:'text',match_id:undefined,text,stamp:time});
    const entry={id,event:'text',url:'/portal#chat='+room.id+'&sender='+host.id+'&message='+id,
      title,body:text,created_at:new Date(time).toISOString(),read_at:null};
    notifications.unshift(entry);
    return entry;
  };
  // Browser CI uses an in-memory server. The real query-store room lookup is covered by the backend suite.
  const thread='/messenger/rooms/'+room.id;
  await page.route('**'+thread+'/info',route=>route.fulfill({json:room}));
  await page.route('**'+thread+'/latest-match',route=>route.fulfill({json:{match_id:latest.id,before:null}}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>{
    const after=Number(new URL(route.request().url()).searchParams.get('after'));
    return route.fulfill({json:{items:messages.filter(message=>message.stamp>after),older:null,room}});
  });
  await page.route('**/messenger/inbox?*',route=>{
    const after=Number(new URL(route.request().url()).searchParams.get('after'));
    return route.fulfill({json:{items:messages.slice(-1).filter(message=>message.stamp>after),older:null}});
  });
  await page.route('**/messenger/acknowledge',route=>route.fulfill({json:{ok:true}}));
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:{
    items:notifications,next_cursor:null,unread_count:notifications.length,
  }}));
  await page.route(/\/users\/me\/notifications\/[^/]+\/(read|dismiss)$/,route=>{
    const id=new URL(route.request().url()).pathname.split('/').at(-2);
    const index=notifications.findIndex(item=>item.id===id);
    const [entry]=index<0?[]:notifications.splice(index,1);
    return route.fulfill({json:route.request().url().endsWith('/dismiss')?[id]:{...entry,read_at:new Date().toISOString()}});
  });
  const active=notification('Ready for another turn?');
  await loginAs(page,reader);
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'notifications');
  // The notice can paint before the web modal exposes its dialog role.
  const inbox=page.getByRole('dialog',{name:'Notifications',exact:true});
  const chatNotice=inbox.getByTestId('notification-'+active.id);
  await expect(chatNotice.getByText('Open conversation',{exact:true})).toBeVisible();
  await expect(chatNotice).toHaveAccessibleName(/Open conversation$/);
  const bar=page.getByTestId('chat-bar');
  const conversation=bar.getByRole('button',{name:title,exact:true});
  const transcript=page.getByTestId('chat-transcript');
  const pinned=page.getByTestId('chat-pinned-match');
  const matchUrl=new RegExp('/match/'+latest.invite_code+'$');
  const expectPinned=()=>expect(pinned).toBeInViewport({ratio:1});
  const expectSplitInbox=async()=>{
    if(info.project.name==='chromium'){
      await expect(page.getByText(title,{exact:true})).toHaveCount(2);
    }
  };
  const expectLatestBoard=async()=>{
    await expect(page).toHaveURL(matchUrl);
    await expectPaintedMarks(page,1);
    await expect(page.getByTestId('game-stage')).toBeVisible();
    await expect(bar).toHaveCount(0);
  };
  await openInboxEntry(page,active.id,async()=>{
    await expect(conversation).toBeVisible();
    await expect(transcript.getByText('Ready for another turn?',{exact:true})).toBeVisible();
    await expect(page).toHaveURL(matchUrl);
    await expectPinned();
  });
  await page.screenshot({path:info.outputPath('group-chat-notification-with-pinned-match.png')});
  await pinned.click().then(expectLatestBoard);
  await page.screenshot({path:info.outputPath('latest-board-from-notification.png')});

  await page.goto('/portal#chat='+room.id).then(expectPinned).then(expectSplitInbox);
  await page.screenshot({path:info.outputPath('group-chat-with-pinned-match.png')});
  await pinned.click().then(expectLatestBoard);
  await page.goto('/portal#chat='+room.id).then(expectPinned).then(expectSplitInbox);
  await move(request,host,latest.id,3,1);
  await move(request,opponent,latest.id,1,2);
  await move(request,host,latest.id,4,3);
  const finished=await move(request,opponent,latest.id,2,4);
  expect(finished.status).toBe('over');
  await expect(pinned).toHaveCount(0,{timeout:15_000});
  const after=notification('Good game!');
  await page.goto(after.url).then(async()=>{
    // A same-document chat link can finish before the next inbox poll.
    // Check that the open thread consumes this notice before capturing it.
    await expect.poll(()=>notifications.some(item=>item.id===after.id),{timeout:15_000}).toBe(false);
    await expect(transcript.getByText('Good game!',{exact:true})).toBeVisible();
    await expect(conversation).toBeVisible();
    await expect(page.getByTestId('foreground-notification')).toHaveCount(0);
    await expect(page.getByTestId('game-stage')).toHaveCount(0);
    await expect(pinned).toHaveCount(0);
    await expect(page).toHaveURL(new RegExp('#chat='+room.id+'$'));
    await expectSplitInbox();
  });
  await page.screenshot({path:info.outputPath('group-chat-after-match-ended.png')});
});

test('older results for the same game identify their opponents outside the first match page',async({page,request})=>{
  const host=await createUser(request,uniqueName('Inbox reader'));
  const guests=await Promise.all(['First rival','Second rival'].map(name=>createUser(request,name)));
  const items=guests.map((_,index)=>({
    id:randomUUID(),event:'match_over',title:'Tic-Tac-Toe',body:'You lost',match_id:randomUUID(),
    url:'/match/'+(index?'second':'first'),created_at:'2026-12-14T12:00:00Z',read_at:null,
  }));
  await page.setViewportSize({width:820,height:1024});
  await page.clock.setFixedTime(new Date('2026-12-15T12:00:00Z'));
  await loginAs(page,host);
  await stubAccountCatalog(page.context());
  await page.route('**/storage/capabilities',async route=>{
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),messenger_delta:true,match_rows:true}});
  });
  await page.route('**/messenger/presence',route=>route.fulfill({json:{online:[]}}));
  await page.route('**/v2/match-rows?*',route=>route.fulfill({json:{}}));
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:{items,next_cursor:null,unread_count:2}}));
  const lookups:unknown[]=[];
  await page.route('**/messenger/match-changes*',route=>{
    if(route.request().method()==='GET')return route.fulfill({json:{latest:1,items:[],cursor:1,more:false}});
    lookups.push(route.request().postDataJSON().versions);
    return route.fulfill({json:{items:items.map((item,index)=>({
      id:item.match_id,status:'over',players:[{user_id:guests[index].id},{user_id:host.id}],
    })).reverse(),removed:[]}});
  });
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'notifications');
  for(const [index,item] of items.entries()){
    const card=page.getByTestId('notification-'+item.id);
    const title=`${item.title} against ${guests[index].display_name}`;
    await expect(card.getByText(title,{exact:true})).toBeVisible();
    await expect(card).toHaveAccessibleName(title+'. You lost Yesterday Open match');
  }
  expect(lookups).toEqual([Object.fromEntries(items.map(item=>[item.match_id,null]))]);
});

test('a finished match notification shows the recipient result and opens the board',async({page,request},info)=>{
  const host=await createUser(request,uniqueName('Finished notification host'));
  const guest=await createUser(request,uniqueName('Finished notification guest'));
  const match=await createMatch(request,host,await createGame(request,uniqueName('Finished notification')));
  await acceptInvite(request,host,guest,match.id);
  for(const [index,cell] of [0,3,1,4,2].entries())await move(request,index%2?host:guest,match.id,cell,index);
  const entry=(await inbox(request,host)).items.find((item:any)=>item.event==='match_over'&&item.match_id===match.id);
  expect(entry).toBeTruthy();

  await page.setViewportSize({width:390,height:844});
  await loginAs(page,host);
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'notifications');
  const card=page.getByTestId('notification-'+entry.id);
  await expect(card.getByText(`${entry.title} against ${guest.display_name}`,{exact:true})).toBeVisible();
  await expect(card.getByText('You lost',{exact:true})).toBeVisible();
  const action=card.getByText('Open match',{exact:true});
  await action.scrollIntoViewIfNeeded();
  await expect(action).toBeInViewport({ratio:1});
  await expect(card).toHaveAccessibleName(/You lost .+ Open match$/);
  await page.screenshot({path:info.outputPath('finished-match-notification.png')});
  // The finished board can paint behind the still-busy inbox. Capture the
  // navigation only once the dialog has closed and all five marks are ready.
  await action.click()
    .then(()=>expect(page.getByRole('dialog',{name:'Notifications',exact:true})).toBeHidden())
    .then(()=>expectPaintedMarks(page,5));
  await expect(page).toHaveURL(new RegExp(`/match/${match.invite_code}$`));
  const outcome=page.getByTestId('finished-board-outcome');
  await expect(outcome).toContainText('You lost');
  await expect(outcome).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('finished-match-from-notification.png')});
  await expect.poll(async()=>(await inbox(request,host)).items.some((item:any)=>item.id===entry.id)).toBe(false);
});

test('visiting a match clears its updates, including a later turn on the open board',async({page,request},info)=>{
  const alice=await createUser(request,uniqueName('Match visitor'));
  const bob=await createUser(request,uniqueName('Match opponent'));
  const game=await createGame(request,uniqueName('Visited match'));
  const visited=await createMatch(request,alice,game);
  const other=await createMatch(request,alice,game);
  await acceptInvite(request,alice,bob,visited.id);
  await acceptInvite(request,alice,bob,other.id);
  await move(request,bob,visited.id,0,0);
  await move(request,bob,other.id,1,0);
  expect(await unreadTurns(request,alice)).toBe(2);

  await loginAs(page,alice);
  const marks=page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true});
  await page.goto('/match/'+visited.invite_code).then(()=>expectPaintedMarks(page,1));
  await expect(marks).toHaveCount(1);
  await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeEnabled();
  const remaining=async()=>(await inbox(request,alice)).items.map((item:any)=>item.match_id);
  await expect.poll(remaining).toEqual([other.id]);
  expect(await unreadTurns(request,alice)).toBe(1);
  // One remaining turn contributes one Matches badge and one inbox badge.
  await expect(page.getByTestId('match-menu-button').getByText('2',{exact:true})).toBeVisible();

  await move(request,alice,visited.id,3,1);
  await move(request,bob,visited.id,4,2);
  // Cell 3 was also available before either move. Wait for the new board.
  await expect.poll(()=>marks.count(),{timeout:15000}).toBe(2);
  await expectPaintedMarks(page,3);
  // Marks settle before the next player's legal cells light up.
  await expect(page.getByRole('button',{name:'Cell 3',exact:true})).toBeEnabled();
  await expect(marks).toHaveCount(2,{timeout:15000});
  await page.screenshot({path:info.outputPath('quiet-live-board.png')});
  await expect.poll(remaining,{timeout:15000}).toEqual([other.id]);
  expect(await unreadTurns(request,alice)).toBe(1);
  // Reload the board with a warm list cache. A transient list during navigation
  // must never consume the other match's notification.
  await page.reload().then(()=>expectPaintedMarks(page,3));
  await expect(marks).toHaveCount(2);
  await expect(page.getByRole('button',{name:'Cell 3',exact:true})).toBeEnabled();
  await expect(page.getByTestId('toolbar-notifications')).toContainText('Unread notifications: 1');
  await expect(page.getByTestId('foreground-notification')).toHaveCount(0);
  expect(await remaining()).toEqual([other.id]);
  // The restored board should look identical to the live one. Keep both
  // checkpoints so a missing reload cannot pass as a quiet notification.
  await page.screenshot({path:info.outputPath('quiet-reload.png')});
});

test('the Matches page acknowledges only visible turns and leaves both games playable',async({page,request},info)=>{
  const player=await createUser(request,uniqueName('Turn list')),opponent=await createUser(request,uniqueName('Opponent'));
  const game=await createGame(request,uniqueName('Turn list game'));
  for(let i=0;i<2;i++){
    const match=await createMatch(request,player,game);
    await acceptInvite(request,player,opponent,match.id);
    await move(request,opponent,match.id,0,0);
  }
  expect(await unreadTurns(request,player)).toBe(2);
  await page.setViewportSize({width:360,height:800});
  await loginAs(page,player);
  const carousel=page.getByTestId('multiplayer-your-turn-carousel');
  const cards=carousel.locator('[data-testid^="match-card-"]');
  // The navigation checkpoint can otherwise see only the loading message.
  await page.goto('/portal#matches').then(()=>expect(cards).toHaveCount(2));
  await expect(cards.first().getByRole('button',{name:'Open match',exact:true})).toBeInViewport({ratio:1});
  const second=await cards.last().getAttribute('data-testid');
  const unread=async()=>(await inbox(request,player)).items.map((entry:any)=>'match-card-'+entry.match_id);
  await expect.poll(unread).toEqual([second]);
  await expect(page.getByTestId('match-menu-button').getByText('2',{exact:true})).toBeVisible();
  await expect(cards.first().getByRole('button',{name:'Open match',exact:true})).toBeEnabled();
  await page.screenshot({path:info.outputPath('first-visible-turn.png')});
  // Let the scroll checkpoint see both the server acknowledgement and the cleared badge.
  await cards.last().scrollIntoViewIfNeeded().then(async()=>{
    await expect.poll(unread).toEqual([]);
    await expect(page.getByTestId('match-menu-button')).toHaveText('');
  });
  const openSecond=cards.last().getByRole('button',{name:'Open match',exact:true});
  await expect(openSecond).toBeEnabled();
  await expect(openSecond).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('second-turn-acknowledged.png')});
  expect(await unreadTurns(request,player)).toBe(0);
  await page.reload().then(()=>expect(cards).toHaveCount(2));
  await expect(page.getByTestId('toolbar-notifications')).not.toContainText('Unread notifications:');
  await expect(page.getByTestId('match-menu-button')).toHaveText('');
  await page.screenshot({path:info.outputPath('both-turns-after-reload.png')});
});

test('a free rematch starts with both players and the opponent can open it from the inbox',async({page,request},info)=>{
  const alice=await createUser(request,'Rematch host'),bob=await createUser(request,'Rematch recipient');
  const match=await createMatch(request,bob,await createGame(request,uniqueName('Rematch game')));await acceptInvite(request,bob,alice,match.id);
  for(const [index,cell]of [0,3,1,4,2].entries()){
    const moved=await request.post(`/matches/${match.id}/moves`,{headers:headers(index%2?bob:alice),data:{move:{cell},expected_move_count:index}});expect(moved.ok(),await moved.text()).toBeTruthy();
  }
  const requester=await page.context().newPage();
  await loginAs(requester,alice);await requester.goto(`/portal#match=${match.id}`)
    .then(()=>expect(requester.getByTestId('game-stage').locator('g[aria-label="X"]')).toHaveCount(3));
  const created=requester.waitForResponse(response=>response.request().method()==='POST'&&
    new URL(response.url()).pathname===`/matches/${match.id}/rematch`);
  await requester.getByTestId('match-details-button').click();
  const rematchButton=requester.getByRole('dialog',{name:'Match details',exact:true}).getByRole('button',{name:'Rematch',exact:true});
  await showFully(requester.getByTestId('match-details').getByRole('heading').first());
  await showFully(rematchButton);
  await rematchButton.click();
  const rematch=await created;expect(rematch.ok()).toBeTruthy();const next=await rematch.json();
  expect(next.status).toBe('ongoing');
  expect(next.players.map((player:any)=>player.user_id)).toEqual([bob.id,alice.id]);
  await expect(requester).toHaveURL(new RegExp(`/match/${next.invite_code}$`));
  const hostStatus=requester.getByTestId('history-status');
  await expect(hostStatus).toHaveText(`Waiting for ${bob.display_name}`);
  await expect(hostStatus).toBeInViewport({ratio:1});
  const hostBoard=requester.getByTestId('game-stage');
  await expectPaintedMarks(requester,0,hostBoard);
  await expect(hostBoard.locator('svg').first()).toBeInViewport({ratio:1});
  await requester.screenshot({path:info.outputPath('rematch-host-waiting.png')});
  await requester.close();
  const entry=(await inbox(request,bob)).items.find((item:any)=>item.event==='rematch_started');expect(entry).toBeTruthy();
  await loginAs(page,bob);await openWithRecentGame(page);await selectDrawerItem(page,'notifications');
  const board=page.getByTestId('game-stage');
  const firstCell=board.getByRole('button',{name:'Cell 1',exact:true});
  await openRematchEntry(page,entry.id,info.outputPath('free-rematch-notification.png'),firstCell);
  await expect(page).toHaveURL(new RegExp(`/match/${next.invite_code}$`));
  await expect(page.getByTestId('game-stage')).toBeVisible();
  await expect(page.getByRole('heading',{name:'Notifications',exact:true})).toHaveCount(0);
  expect((await inbox(request,bob)).items.some((item:any)=>item.id===entry.id)).toBe(false);
  await expect(firstCell).toBeEnabled();
  await expect(board.locator('svg').first()).toBeInViewport({ratio:1});
  await expectPaintedMarks(page,0,board);
  await page.screenshot({path:info.outputPath('rematch-recipient-opening.png')});
  await move(request,bob,next.id,0,0);
  await expect(page.getByTestId('history-status')).toHaveText(`Waiting for ${alice.display_name}`);
  await expectPaintedMarks(page,1,board);
  await expect(board.getByRole('button',{name:/^Cell [1-9]$/})).toHaveCount(0);
  await expect(board.locator('svg').first()).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('rematch-recipient-waiting.png')});
});

test('opening a paid rematch request leaves the stake untouched until the opponent accepts',async({page,request},info)=>{
  const wallet=(name:string)=>({id:`paid-rematch-${info.project.name}-${info.retry}-${name}`,password:'paid-match-test-wallet'});
  const alice=wallet('alice'),bob=wallet('bob'),gameId=await createGame(request,uniqueName('Paid rematch'));
  const original=await request.post('/matches',{headers:headers(bob),data:{game_id:gameId,bet_per_player:1}});
  expect(original.ok(),await original.text()).toBeTruthy();
  const match=await original.json();
  await acceptInvite(request,bob,alice,match.id);
  for(const [index,cell]of [0,3,1,4,2].entries())await move(request,index%2?bob:alice,match.id,cell,index);
  const profile=async()=>(await request.get(`/users/${bob.id}`,{headers:headers(bob)})).json();
  const before=await profile();
  const response=await request.post(`/matches/${match.id}/rematch`,{headers:headers(alice)});
  expect(response.ok(),await response.text()).toBeTruthy();
  const next=await response.json();
  const entry=(await inbox(request,bob)).items.find((item:any)=>item.event==='rematch_request'&&item.match_id===next.id);
  expect(entry).toBeTruthy();
  await loginAs(page,{...before,...bob});
  const originalCard=page.getByTestId(`match-card-${match.id}`);
  await page.goto('/portal#matches').then(()=>showFully(originalCard));
  await expect(originalCard.getByRole('button',{name:'Open match',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('paid-rematch-original.png')});
  await selectDrawerItem(page,'notifications');
  const accept=page.getByRole('button',{name:'Accept rematch',exact:true});
  await openRematchEntry(page,entry.id,info.outputPath('paid-rematch-notification.png'),accept);
  await expect(page).toHaveURL(new RegExp(`/match/${next.invite_code}$`));
  await expect(page.getByRole('heading',{name:'Notifications',exact:true})).toHaveCount(0);
  await page.reload().then(()=>expect(accept).toBeEnabled());
  // The previous game's unread result belongs in the inbox, not over the new game.
  await expect(page.getByTestId('toolbar-notifications')).toContainText('Unread notifications: 1');
  await expect(page.getByTestId('foreground-notification')).toHaveCount(0);
  const decline=page.getByRole('button',{name:'Decline rematch',exact:true});
  await decline.scrollIntoViewIfNeeded();
  await expect(page.getByText('1 token per person',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('1 token in the pot',{exact:true})).toBeInViewport({ratio:1});
  await expect(decline).toBeInViewport({ratio:1});
  await expect(accept).toBeInViewport({ratio:1});
  expect((await profile()).token_balance).toBe(before.token_balance);
  await page.screenshot({path:info.outputPath('paid-rematch-offer.png')});
  await accept.click().then(()=>expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeEnabled());
  await expect(page.getByTestId('game-stage')).toBeVisible();
  expect((await profile()).token_balance).toBe(before.token_balance-1);
});

test('the inbox updates automatically, keeps one named opponent update per match, and clears it when opened',async({page,request},info)=>{
  test.setTimeout(90000);
  const alice=await createUser(request,uniqueName('Moving opponent')),bob=await createUser(request,uniqueName('Inbox player'));
  const match=await createMatch(request,bob,await createGame(request,uniqueName('Live inbox game')));await acceptInvite(request,bob,alice,match.id);
  // This fixture starts with the host's join notification already read.
  const joined=(await inbox(request,bob)).items.find((item:any)=>item.event==='player_joined');
  const read=await request.post(`/users/me/notifications/${joined.id}/read`,{headers:headers(bob)});
  expect(read.ok()).toBeTruthy();
  await loginAs(page,bob);await openWithRecentGame(page);await selectDrawerItem(page,'notifications');
  const dialog=page.getByRole('dialog'),rows=dialog.locator('[data-testid^="notification-"]');
  await expect(page.getByText('No notifications yet.',{exact:true})).toBeVisible();
  for(const name of ['Refresh','Open','Mark read'])await expect(dialog.getByRole('button',{name,exact:true})).toHaveCount(0);

  await move(request,alice,match.id,0,0);
  const first=(await inbox(request,bob)).items[0];expect(first.event).toBe('turn');
  await expect(page.getByTestId(`notification-${first.id}`)).toBeVisible({timeout:15000});
  await expect(rows).toHaveCount(1);
  await move(request,bob,match.id,3,1);await move(request,alice,match.id,1,2);
  const updated=await inbox(request,bob);expect(updated.items).toHaveLength(1);
  const latest=updated.items[0];expect(latest.id).not.toBe(first.id);
  expect(latest.body).toContain(`${alice.display_name} moved. Your turn`);
  const notification=page.getByTestId(`notification-${latest.id}`);
  await expect(notification).toBeVisible({timeout:15000});await expect(rows).toHaveCount(1);
  await expect(page.getByTestId(`notification-${first.id}`)).toHaveCount(0);
  await expect(notification).toContainText(`${alice.display_name} moved. Your turn`);

  let refused=false;
  await page.route(`**/users/me/notifications/${latest.id}/read`,route=>{
    if(!refused){refused=true;return route.fulfill({status:503,json:{detail:'Please try opening this notification again.'}});}
    return route.continue();
  });
  // Record the rejected read with its error, after the row stops showing progress.
  await notification.click()
    .then(()=>expect(notification).toContainText('Please try opening this notification again.'))
    .then(()=>expect(notification).toBeEnabled());
  await expect(page.getByText('Please try opening this notification again.',{exact:true})).toHaveCount(1);
  expect((await inbox(request,bob)).items.map((item:any)=>item.id)).toEqual([latest.id]);
  await expect(page.getByRole('button',{name:'Don’t send',exact:true})).toHaveCount(0);
  await notification.click().then(()=>expectPaintedMarks(page,3));await expect(page).toHaveURL(new RegExp(`/match/${match.invite_code}$`));
  await expect(page.getByRole('heading',{name:'Notifications',exact:true})).toHaveCount(0);
  const availableCell=page.getByTestId('game-stage').getByRole('button',{name:'Cell 3',exact:true});
  await expect(availableCell).toBeInViewport({ratio:1});
  expect((await inbox(request,bob)).items).toEqual([]);
  await ensureMatchMenuOpen(page);
  await selectDrawerItem(page,'notifications');
  await expect(page.getByText('No notifications yet.',{exact:true})).toBeVisible();await expect(rows).toHaveCount(0);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.reload().then(()=>expect(availableCell).toBeEnabled()).then(()=>expectPaintedMarks(page,3));
  await expect(availableCell).toBeInViewport({ratio:1});
  // The restored board and cleared inbox should match their pre-reload views.
  // Keep separate evidence of both even when the gallery sees identical content.
  await page.screenshot({path:info.outputPath('notification-board-reloaded.png')});
  await ensureMatchMenuOpen(page);
  await selectDrawerItem(page,'notifications');
  await expect(page.getByText('No notifications yet.',{exact:true})).toBeVisible();
  await expect(rows).toHaveCount(0);
  await page.screenshot({path:info.outputPath('notification-inbox-reloaded.png')});

  await move(request,bob,match.id,4,3);await move(request,alice,match.id,8,4);
  const next=(await inbox(request,bob)).items[0];expect(next.id).not.toBe(latest.id);
  // The board behind the inbox and the new row refresh independently.
  // Keep the last alert with the settled five-mark board in the gallery.
  const newTurn=page.getByTestId(`notification-${next.id}`);
  await expect(newTurn).toBeVisible({timeout:15000})
    .then(()=>expectPaintedMarks(page,5));
  await expect(rows).toHaveCount(1);
  await expect(newTurn).toBeInViewport({ratio:1});
  await expect(newTurn).toContainText(`${alice.display_name} moved. Your turn`);
  await page.screenshot({path:info.outputPath('notification-new-turn.png')});
});

test('a guest opens the invitation without an empty list and can play again when the host replies without a blocking prompt',async({page,request},info)=>{
  const host=await createUser(request,uniqueName('Invitation host'));
  const match=await createMatch(request,host,await createGame(request,uniqueName('Guest handoff')));
  await verifiedSignInFixtures(page,[]);
  await fakeWebPush(page);
  await page.addInitScript(()=>{
    const observer=new MutationObserver(()=>{
      if(document.body?.textContent?.includes('Choose a game to start your first match, or enter an invite code above.')){
        document.documentElement.dataset.emptyMatches='shown';
        observer.disconnect();
      }
    });
    observer.observe(document,{subtree:true,childList:true,characterData:true});
  });
  await page.goto('/match/'+match.invite_code);
  const confirmation=page.getByTestId('confirm-guest-login');
  const submit=confirmation.getByRole('button',{name:'Continue as guest',exact:true});
  const alternatives=page.getByRole('button',{name:'Try a different login method',exact:true});
  await page.getByRole('button',{name:'Play as guest',exact:true}).click().then(()=>showFully(alternatives));
  await expect(submit).toBeDisabled();
  await expect(submit).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('guest-invite-empty.png')});
  await confirmation.getByRole('textbox',{name:/Your name|Display name/}).fill('Invited guest');
  await expect(submit).toBeEnabled();
  await expect(submit).toBeInViewport({ratio:1});
  await expect(alternatives).toBeInViewport({ratio:1});
  // The filled name and enabled action occupy very little of a desktop frame.
  await page.screenshot({path:info.outputPath('guest-invite-ready.png')});
  const first=page.getByRole('button',{name:'Cell 1',exact:true});
  await submit.click().then(()=>expect(first).toBeEnabled({timeout:15000}));
  expect(await page.locator('html').getAttribute('data-empty-matches')).toBeNull();
  const prompt=page.getByRole('heading',{name:'Know when it’s your turn',exact:true});
  await first.click().then(()=>expectPaintedMarks(page,1));
  await expectTurnName(page,host.display_name);
  await expect(prompt).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'Match updates',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('guest-invite-turn-handoff.png')});
  await move(request,host,match.id,3,1);
  const second=page.getByRole('button',{name:'Cell 2',exact:true});
  await expect(prompt).toHaveCount(0,{timeout:15000}).then(()=>expect(second).toBeEnabled());
  await expect(page.getByTestId('game-stage').getByRole('img',{name:'O',exact:true})).toBeInViewport({ratio:1});
  await expectPaintedMarks(page,2);
  await page.screenshot({path:info.outputPath('guest-invite-host-reply.png')});
  await second.click().then(()=>expectPaintedMarks(page,3));
  await expect(page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true})).toHaveCount(2);
  await expectTurnName(page,host.display_name);
  await expect.poll(async()=>{
    const response=await request.get('/matches/'+match.id,{headers:headers(host)});
    return (await response.json()).move_count;
  }).toBe(3);
  await page.screenshot({path:info.outputPath('guest-invite-second-turn.png')});
  expect(await page.evaluate(()=>(window as any).__notificationPrompts)).toBe(0);
});

test('first confirmed turn handoff leaves the board interactive and profile controls register and disable web push',async({page,request},info)=>{
  const alice=await createUser(request,uniqueName('Notification player')),bob=await createUser(request,uniqueName('Other player'));
  const match=await createMatch(request,bob,await createGame(request,uniqueName('Consent game')));await acceptInvite(request,bob,alice,match.id);
  await fakeWebPush(page);await loginAs(page,alice);
  // The match list can paint before the deep link opens the playable board.
  const firstCell=page.getByRole('button',{name:'Cell 1',exact:true});
  await page.goto(`/portal#match=${match.id}`).then(()=>expect(firstCell).toBeEnabled());
  await expect(firstCell).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('before-first-turn.png')});
  const playCell=async(name:string)=>{
    const [response]=await Promise.all([
      page.waitForResponse(response=>response.request().method()==='POST'&&new URL(response.url()).pathname===`/matches/${match.id}/moves`),
      page.getByRole('button',{name,exact:true}).click(),
    ]);
    expect(response.ok(),await response.text()).toBeTruthy();
  };
  await playCell('Cell 1');
  const prompt=page.getByRole('heading',{name:'Know when it’s your turn',exact:true});
  await expectTurnName(page,bob.display_name);
  await expectPaintedMarks(page,1);
  await expect(prompt).toHaveCount(0);
  await page.screenshot({path:info.outputPath('first-turn-handoff.png')});
  expect(await page.evaluate(()=>(window as any).__notificationPrompts)).toBe(0);
  const moved=await request.post(`/matches/${match.id}/moves`,{headers:headers(bob),data:{move:{cell:3},expected_move_count:1}});expect(moved.ok()).toBeTruthy();
  await playCell('Cell 2');
  await expect(prompt).toHaveCount(0);
  await expectPaintedMarks(page,3);
  await expect(prompt).toHaveCount(0);
  // The opponent has replied since the first handoff. The queued reminder
  // belongs off the board and must no longer describe the original turn.
  await selectDrawerItem(page,'matches');
  await expect(prompt).toBeVisible();
  const reminder=page.getByRole('dialog',{name:'Know when it’s your turn',exact:true});
  await expect(reminder.getByText(/^Want to enable push notifications/)).toBeVisible();
  const enable=reminder.getByRole('button',{name:'Enable notifications',exact:true});
  const defer=reminder.getByRole('button',{name:'Not now',exact:true});
  await expect(enable).toBeEnabled();
  await expect(enable).toBeInViewport({ratio:1});
  await expect(defer).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('deferred-turn-reminder.png')});
  await defer.click().then(()=>expect(reminder).toHaveCount(0));
  expect(await page.evaluate(()=>(window as any).__notificationPrompts)).toBe(0);
  await page.getByTestId('match-card-'+match.id).getByRole('button',{name:'Open match',exact:true})
    .click().then(()=>expectPaintedMarks(page,3));
  await ensureMatchMenuOpen(page);
  await selectDrawerItem(page,'account');
  const previews=page.getByRole('switch',{name:'Show message previews',exact:true});
  await expect(previews).toBeChecked();
  await previews.evaluate(element=>element.scrollIntoView({block:'center',behavior:'instant'}));
  await expect(previews).toBeInViewport({ratio:1});
  await previews.click();
  await expect(previews).not.toBeChecked();
  await page.screenshot({path:info.outputPath('previews-hidden.png')});
  const toggle=page.getByRole('switch',{name:'Account push notifications',exact:true});await expect(toggle).toBeChecked();
  let finishSave!:()=>void;
  const pendingSave=new Promise<void>(resolve=>{finishSave=resolve;});
  await page.route('**/users/'+alice.id,async route=>{
    const request=route.request();
    if(request.method()==='PATCH'&&request.postDataJSON().notifications_enabled===false)await pendingSave;
    await route.fallback();
  });
  try{
    await toggle.click();
    await expect(toggle).toBeDisabled();
    await expect(page.getByRole('dialog').getByRole('progressbar',{name:'Loading…',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('push-preference-saving.png')});
  }finally{finishSave();}
  await expect(toggle).not.toBeChecked();
  await expect(page.getByText('Push notifications are off for your account.',{exact:true})).toBeInViewport({ratio:1});
  await expect.poll(async()=>(await (await request.get(`/users/${alice.id}`,{headers:headers(alice)})).json()).notifications_enabled).toBe(false);
  await toggle.click();await expect(toggle).toBeChecked();await expect(page.getByText('Enabled on this device',{exact:true})).toBeVisible();
  await expect(page.getByText('Enabled on this device',{exact:true})).toBeInViewport({ratio:1});
  await expect(previews).not.toBeChecked();
  await page.screenshot({path:info.outputPath('registered-without-previews.png')});
  await previews.click();
  await expect(previews).toBeChecked();
  await page.screenshot({path:info.outputPath('previews-restored.png')});
  expect(await page.evaluate(()=>(window as any).__notificationPrompts)).toBe(1);
  const subscriptions=await request.get('/push/subscriptions',{headers:headers(alice)});expect((await subscriptions.json()).length).toBe(1);
  await toggle.click();await expect(toggle).not.toBeChecked();
  await expect(page.getByText('Push notifications are off for your account.',{exact:true})).toBeInViewport({ratio:1});
  await expect.poll(async()=>(await (await request.get('/push/subscriptions',{headers:headers(alice)})).json()).length).toBe(0);
  await page.screenshot({path:info.outputPath('unregistered-with-previews.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.reload().then(()=>expectPaintedMarks(page,3));
  await expect(page.getByTestId('history-status')).toHaveText(`Waiting for ${bob.display_name}`);
  await expectTurnName(page,bob.display_name);
  await expect(page.getByTestId('game-stage').getByLabel('Game board. Use pieces and highlighted destinations.')).toBeVisible();
  await expect(page.getByTestId('game-stage').getByLabel('Loading game board')).toHaveCount(0);
  await expect(prompt).toHaveCount(0);
  await page.screenshot({path:info.outputPath('handoff-reload.png')});
});

test('a late refresh of the previous match cannot undo opening a turn notification',async({page,request})=>{
  const owner=await createUser(request,uniqueName('Notification recipient'));
  const other=await createUser(request,uniqueName('Notification opponent'));
  const game=await createGame(request,uniqueName('Notification navigation'));
  const waiting=await createMatch(request,owner,game);
  const ongoing=await createMatch(request,owner,game);
  await acceptInvite(request,owner,other,ongoing.id);
  await move(request,other,ongoing.id,0,0);
  const item=(await inbox(request,owner)).items.find((entry:any)=>entry.event==='turn'&&entry.match_id===ongoing.id);
  expect(item).toBeTruthy();
  await loginAs(page,owner);
  const lobbyCode=page.getByTestId('match-code');
  await page.goto('/portal#match='+waiting.id).then(()=>Promise.all([
    expect(page).toHaveURL(new RegExp('/match/'+waiting.invite_code+'$')),
    expect(lobbyCode).toBeVisible(),
    expect(lobbyCode).toHaveText(waiting.invite_code),
  ]));
  await selectDrawerItem(page,'notifications');
  let releaseNew!:()=>void,releaseOld!:()=>void;
  const opening=new Promise<void>(resolve=>{releaseNew=resolve;});
  const polling=new Promise<void>(resolve=>{releaseOld=resolve;});
  const previewPath='/invites/'+ongoing.invite_code;
  await page.route('**'+previewPath,async route=>{await opening;await route.continue();});
  const requested=page.waitForRequest(request=>new URL(request.url()).pathname===previewPath);
  await openInboxEntry(page,item.id);
  await requested;
  const oldPoll=page.waitForRequest(request=>new URL(request.url()).pathname==='/matches/'+waiting.id);
  await page.route('**/matches/'+waiting.id,async route=>{await polling;await route.continue();});
  try {
    await oldPoll;
    releaseNew();
    // The new board can be playable under the outgoing notification dialog.
    // Keep the old poll held until the player can actually see the board.
    await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeEnabled().then(()=>
      page.getByTestId('notification-'+item.id).waitFor({state:'hidden'}));
    const finished=page.waitForResponse(response=>new URL(response.url()).pathname==='/matches/'+waiting.id);
    releaseOld();await (await finished).finished();
    // The next poll must follow the notification's board after the old response settles.
    const next=await page.waitForRequest(request=>new URL(request.url()).pathname.match(/^\/matches\/[^/]+$/)!==null);
    expect(new URL(next.url()).pathname).toBe('/matches/'+ongoing.id);
    await expect(page).toHaveURL(new RegExp('/match/'+ongoing.invite_code+'$'));
    await expectPaintedMarks(page,1);
    await expectTurnName(page,owner.display_name);
    await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeEnabled();
  } finally {releaseNew();releaseOld();}
});

test('dismissing a floating chat alert preserves its badge and opening a new alert enters the conversation',async({page,request},info)=>{
  test.setTimeout(60_000);
  const user=await createUser(request,uniqueName('Chat recipient'));
  const room='a'.repeat(64),sender='friend';
  const conversation={id:room,members:{[user.id]:user.display_name,friend:'Ada'},title:''};
  const messageId=(id:string)=>'00000000-0000-4000-8000-'+(id==='first'?'000000000001':'000000000002');
  const item=(id:string)=>({id,event:'text',title:'Ada',body:id,url:`/portal#chat=${room}&sender=${sender}&message=${messageId(id)}`,created_at:new Date().toISOString(),read_at:null});
  let items:ReturnType<typeof item>[]=[];
  await loginAs(page,user);
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:{items,next_cursor:null,unread_count:items.length}}));
  await page.route('**/messenger/acknowledge',route=>route.fulfill({json:{ok:true}}));
  await page.route('**/messenger/rooms/'+room+'/info',route=>route.fulfill({json:conversation}));
  // The memory server has no query storage. Use the same notifications
  // for the inbox preview and the transcript opened by the second alert.
  await page.route(url=>url.pathname==='/messenger/inbox'||url.pathname==='/messenger/rooms/'+room,route=>{
    const url=new URL(route.request().url());
    const messages=items.map(entry=>({
      id:messageId(entry.id),sender,room:conversation,kind:'text',text:entry.body,stamp:Date.parse(entry.created_at),
    }));
    const feed=url.pathname==='/messenger/inbox'?messages.slice(0,1):messages;
    return route.fulfill({json:{items:url.searchParams.has('after')?[]:feed,older:null,room:conversation}});
  });
  await page.route('**/users/me/notifications/second/read',route=>route.fulfill({json:{ok:true}}));
  const initial=page.waitForResponse(response=>response.url().includes('/users/me/notifications?'));
  // The first notification poll can finish while Matches is still loading.
  const empty=page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true});
  await page.goto('/portal#matches').then(()=>expect(empty).toBeInViewport({ratio:1}));
  await initial;
  await page.screenshot({path:info.outputPath('before-first-chat-alert.png')});
  items=[item('first')];
  await expect(page.getByTestId('notification-first')).toBeVisible({timeout:15000});
  await page.screenshot({path:info.outputPath('first-chat-alert.png')});
  await page.getByRole('button',{name:'Dismiss',exact:true}).click();
  await expect(page.getByTestId('notification-first')).toHaveCount(0);
  await expect(page.getByTestId('toolbar-notifications')).toContainText('Unread notifications: 1');
  await page.screenshot({path:info.outputPath('dismissed-chat-badge.png')});
  items=[item('second'),...items];
  const alert=page.getByTestId('notification-second');
  await expect(alert).toBeVisible({timeout:15000});
  await page.screenshot({path:info.outputPath('second-chat-alert.png')});
  await alert.click();
  await expect(page).toHaveURL(new RegExp('#chat='+room+'$'));
  await expect(page.getByTestId('chat-bar').getByRole('button',{name:'Ada',exact:true})).toBeVisible();
  const transcript=page.getByTestId('chat-transcript');
  await expect(transcript.getByText('first',{exact:true})).toBeInViewport({ratio:1});
  await expect(transcript.getByText('second',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Messaging requires query storage',{exact:true})).toHaveCount(0);
});

test('a foreground turn banner leaves the portrait board touch targets clear',async({page,request})=>{
  const owner=await createUser(request,uniqueName('Turn alert recipient'));
  const other=await createUser(request,uniqueName('Turn alert opponent'));
  const game=await createGame(request,uniqueName('Portrait turn alert'));
  const match=await createMatch(request,owner,game);
  const notifiedMatch=await createMatch(request,owner,game);
  await acceptInvite(request,owner,other,match.id);
  await move(request,other,match.id,0,0);
  await loginAs(page,owner);
  await page.setViewportSize({width:402,height:714});
  const item={id:'portrait-turn',event:'turn',title:'Your turn',body:'Your opponent played.',
    url:'/match/'+notifiedMatch.invite_code,created_at:new Date().toISOString(),read_at:null};
  let items:typeof item[]=[];
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:{items,next_cursor:null,unread_count:items.length}}));
  const initial=page.waitForResponse(response=>response.url().includes('/users/me/notifications?'));
  await page.goto('/portal#match='+match.id).then(()=>expectPaintedMarks(page,1));
  await initial;
  const cell=page.getByRole('button',{name:'Cell 2',exact:true});
  await expect(cell).toBeEnabled();
  items=[item];
  const banner=page.getByTestId('foreground-notification');
  await expect(banner).toBeVisible({timeout:15000});
  const board=page.getByTestId('game-stage');
  await expect.poll(async()=>{
    const boardBox=await board.boundingBox(),alertBox=await banner.boundingBox();
    return !!boardBox&&!!alertBox&&boardBox.y+boardBox.height<=alertBox.y;
  }).toBe(true);
  await cell.click({trial:true});
  await banner.getByRole('button',{name:'Dismiss',exact:true}).click();
  await expect(banner).toHaveCount(0);
  await expect(page.getByTestId('toolbar-notifications')).toContainText('Unread notifications: 1');
});

test('feedback updates light the bell quietly and can be cleared together',async({page,request},info)=>{
  await stubAccountCatalog(page.context());
  const user=await createUser(request,uniqueName('Feedback inbox'));
  await loginAs(page,user);
  await page.setViewportSize({width:390,height:667});
  const item=(id:string,report:string)=>({id,event:'feedback',title:'Report update',body:id,
    url:'/portal#feedback='+report.repeat(32),created_at:'2026-12-01T12:00:00Z',read_at:null});
  let items:ReturnType<typeof item>[]=[];
  await page.route('**/users/me/attention',route=>route.fulfill({json:{
    matches:0,feedback:items.length?1:0,streak:1,
  }}));
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:{items,next_cursor:null,unread_count:items.length}}));
  await page.route('**/users/me/notifications/latest/clear',route=>{
    const dismissed=items.map(entry=>entry.id);
    items=[];
    return route.fulfill({json:dismissed});
  });
  const initial=page.waitForResponse(response=>response.url().includes('/users/me/notifications?'));
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await initial;
  items=[item('latest','a'),item('other','b'),item('older','a')];
  const bell=page.getByTestId('toolbar-notifications');
  await expect(bell).toContainText('Unread notifications: 2',{timeout:15000});
  await expect(bell.locator('svg')).toHaveCSS('stroke','rgb(255, 104, 104)');
  await expect(page.getByTestId('foreground-notification')).toHaveCount(0);
  const menu=page.getByTestId('match-menu-button');
  await expect(menu.getByText('4',{exact:true})).toBeVisible({timeout:20000});
  // The menu count can settle after the bell. Keep the unread badges in
  // the gallery even when the surrounding catalog matches the cleared view.
  const unreadBadge=bell.getByText('2',{exact:true});
  await expect(unreadBadge).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('feedback-bell-unread.png')});
  await bell.click();
  await expect(page.getByTestId('notification-latest')).toBeVisible();
  await expect(page.getByTestId('notification-latest')).toBeInViewport({ratio:1});
  await expect(page.getByTestId('notification-other')).toBeInViewport({ratio:1});
  await expect(page.getByTestId('notification-older')).toHaveCount(0);
  const clearLabel='Clear all notifications';
  const inbox=page.getByRole('dialog',{name:'Notifications',exact:true});
  const clear=inbox.getByRole('button',{name:clearLabel,exact:true});
  const confirmation=page.getByRole('dialog',{name:clearLabel,exact:true});
  await clear.click();
  await expect(confirmation).toBeVisible();
  await confirmation.getByRole('button',{name:'Cancel',exact:true}).click();
  await expect(confirmation).toHaveCount(0);
  await expect(inbox.getByTestId('notification-latest')).toBeVisible();
  await clear.click();
  await confirmation.getByRole('button',{name:clearLabel,exact:true}).click();
  await expect(confirmation).toHaveCount(0);
  await expect(page.getByText('No notifications yet.',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(bell).toBeVisible();
  await expect(bell).not.toContainText('Unread notifications:');
  await expect(bell.locator('svg')).not.toHaveCSS('stroke','rgb(255, 104, 104)');
  await expect(unreadBadge).toHaveCount(0);
  await expect(menu.getByText('1',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('feedback-bell-cleared.png')});
});

test('opening feedback and chat clears only notifications for the loaded destinations',async({page,request})=>{
  const user=await createUser(request,uniqueName('Destination notifications'));
  const report='a'.repeat(32),room='c'.repeat(64),otherRoom='d'.repeat(64);
  const created_at='2026-01-01T12:00:00Z';
  const item=(id:string,event:string,url:string)=>({id,event,url,title:id,body:id,created_at,read_at:null});
  let items=[
    item('Feedback update','feedback','/portal#feedback='+report),
    item('Chat update','text','/portal#chat='+room),
    item('Other chat','text','/portal#chat='+otherRoom),
    item('Call','audio','/portal#chat='+room),
  ];
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:{items,next_cursor:null,unread_count:items.length}}));
  await page.route('**/users/me/notifications/*/dismiss',route=>{
    const id=decodeURIComponent(new URL(route.request().url()).pathname.split('/').at(-2)!);
    items=items.filter(entry=>entry.id!==id);
    return route.fulfill({json:[id]});
  });
  await page.route('**/me/feedback?*',route=>route.fulfill({json:{trusted:true,owner:false,items:[
    {id:report,title:'Feedback fixture',created_at,updated_at:created_at,state:'verified'},
  ]}}));
  await page.route('**/messenger/rooms/'+room+'/info',route=>route.fulfill({json:{
    id:room,title:'Visited chat',members:{[user.id]:user.display_name,friend:'Ada',other:'Bo'},
  }}));
  await page.route('**/messenger/inbox?*',route=>route.fulfill({json:{items:[],older:null}}));
  await page.route('**/messenger/rooms/'+room+'*',route=>{
    if(new URL(route.request().url()).pathname==='/messenger/rooms/'+room)return route.fulfill({json:{items:[],older:null}});
    return route.fallback();
  });
  await loginAs(page,user);
  await page.goto('/portal#feedback')
    .then(()=>expect(page.getByText('Feedback fixture',{exact:true})).toBeVisible());
  const bell=page.getByTestId('toolbar-notifications');
  await expect(bell).toContainText('Unread notifications: 3');
  expect(items.map(entry=>entry.id)).toEqual(['Chat update','Other chat','Call']);
  await page.goto('/portal#chat='+room);
  const bar=page.getByTestId('chat-bar');
  await expect(bar.getByRole('button',{name:'Visited chat',exact:true})).toBeVisible();
  await expect.poll(()=>items.map(entry=>entry.id)).toEqual(['Other chat','Call']);
  // Keep the acknowledgement in flight so a duplicate banner cannot disappear
  // before the assertion. Other conversations and calls must stay unread.
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  await page.route('**/users/me/notifications/incoming/dismiss',async route=>{
    await pending;
    await route.fallback();
  });
  const dismiss=page.waitForRequest('**/users/me/notifications/incoming/dismiss',{timeout:15_000});
  items.unshift(item('incoming','text','/portal#chat='+room));
  try {
    await dismiss;
    // Let the foreground effect paint while the server still reports the item unread.
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    await expect(page.getByTestId('foreground-notification')).toHaveCount(0);
  } finally {release();}
  await expect.poll(()=>items.map(entry=>entry.id)).toEqual(['Other chat','Call']);
  await page.getByRole('button',{name:'Menu',exact:true}).click();
  await expect(page.getByTestId('header-notifications')).toContainText('Unread notifications: 2');
  expect(items.map(entry=>entry.id)).toEqual(['Other chat','Call']);
});
