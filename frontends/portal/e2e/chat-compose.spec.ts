import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {expectDialogActionReady,expectTurnName,mockLiveChange,showFully,stubEmptyInbox} from './helpers';
import {expect,test,type Page} from '@playwright/test';
import {randomUUID} from 'node:crypto';
import {createGame,createUser,currentMatchId,loginAs,selectDrawerItem,uniqueName} from './helpers';

test('call history shows relative dates and opens private call details',async({page,request},info)=>{
  const owner=await createUser(request,'Call history owner with a long display name');
  const peer=await createUser(request,'Call contact with a long display name');
  await loginAs(page,owner);
  await page.route('**/storage/capabilities',async route=>{
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),messenger_delta:true}});
  });
  await page.route('**/messenger/presence',route=>route.fulfill({json:{online:[peer.id]}}));
  await page.setViewportSize({width:390,height:844});
  const now=await page.evaluate(()=>new Date(2026,11,14,16,0).getTime());
  await page.clock.setFixedTime(now);
  const stamps=await page.evaluate(()=>[14,13,10,6].map(day=>new Date(2026,11,day,12,34,56).getTime()));
  const room={id:'a'.repeat(64),title:'',members:{[owner.id]:owner.display_name,[peer.id]:peer.display_name}};
  const statuses=['answered','unanswered','answered','unanswered'];
  const items=stamps.map((stamp,index)=>({id:randomUUID(),stamp,room,
    sender:index<2?owner.id:peer.id,kind:index%2?'audio':'video',text:''}));
  await page.route('**/messenger/inbox*',r=>r.fulfill({json:{
    items:new URL(r.request().url()).searchParams.has('after')?[]:[...items].reverse(),older:null,
  }}));
  await page.route('**/messenger/acknowledge',r=>r.fulfill({json:{ok:true}}));
  await page.route('**/messenger/call-history',r=>{
    const calls=r.request().postDataJSON().calls as {id:string}[];
    return r.fulfill({json:{calls:calls.map(({id})=>{
      const index=items.findIndex(item=>item.id===id);
      return {outcome:statuses[index],duration_ms:index===0?321000:0};
    })}});
  });
  await page.route('**/users?ids='+peer.id,r=>r.fulfill({json:[{
    id:peer.id,display_name:peer.display_name,email:'private@example.test',phone:'+12125550123',
    picture_url:'/static/avatars/shop/ant.png',frame:'frame-tide',background:'/static/backgrounds/woodland.png',
    name_effect:'effect-aurora',name_color:'#4fd1c5',
  }]}));
  await page.route('**/users/'+peer.id+'?activity=true',route=>route.fulfill({json:{
    id:peer.id,display_name:peer.display_name,online:true,blocked_by_you:false,
    email:'private@example.test',phone:'+12125550123',
    picture_url:'/static/avatars/shop/ant.png',frame:'frame-tide',name_effect:'effect-sunset',
  }}));
  const thread='/messenger/rooms/'+room.id;
  await page.route('**'+thread+'/info',r=>r.fulfill({json:room}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),r=>r.fulfill({json:{items:[],older:null,room}}));
  await page.goto('/portal#calls').then(()=>page.getByText('Missed',{exact:true}).waitFor());
  await expect(page.getByRole('heading',{name:'Calls',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'New call',exact:true})).toBeVisible();
  for(const text of ['12:34 PM','Yesterday','Thursday','Dec 6','Outgoing','No answer','Incoming','Missed']){
    await expect(page.getByText(text,{exact:true})).toBeVisible();
  }
  await page.getByRole('button',{name:'Call info for '+peer.display_name,exact:true}).first().click();
  await expect(page.getByRole('heading',{name:'Call info',exact:true})).toBeVisible();
  await expect(page.getByText('Answered',{exact:true})).toBeVisible();
  await expect(page.getByText(/Monday, December 14, 2026.*12:34:56 PM/)).toBeVisible();
  await expect(page.getByText(/Duration.*05:21/)).toBeVisible();
  for(const name of ['Message','Audio','Video','Profile']){
    await expect(page.getByRole('button',{name,exact:true})).toBeVisible();
  }
  await expect(page.getByText(/Duration.*05:21/)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('answered-video-call.png')});
  await page.getByRole('button',{name:'Profile',exact:true}).click();
  const profile=page.getByRole('dialog',{name:'Profile',exact:true});
  await expect(profile.getByText('Online',{exact:true})).toBeVisible();
  await expect(profile.getByTestId('cosmetic-frame-frame-tide')).toBeVisible();
  await expect(profile.locator('.bp-name.effect-sunset')).toHaveText(peer.display_name);
  await expect(profile.getByTestId('profile-backdrop-image')).toHaveCount(0);
  await expect(profile.getByRole('button',{name:'Block',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('private@example.test',{exact:true})).toHaveCount(0);
  await expect(page.getByText('+12125550123',{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.getByRole('button',{name:'Back to calls',exact:true}).click();
  await expect(page.getByText('Yesterday',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Call info for '+peer.display_name,exact:true}).nth(1).click();
  await expect(page.getByText(/Sunday, December 13, 2026.*12:34:56 PM/)).toBeVisible();
  await expect(page.getByText('No answer',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText(/Duration.*00:00/)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('unanswered-audio-call.png')});
  await page.getByRole('button',{name:'Message',exact:true}).click();
  await expect(page).toHaveURL(new RegExp('#chat='+room.id+'$'));
  await expect(page.getByRole('textbox',{name:'Message',exact:true})).toBeVisible();
  const bar=page.getByTestId('chat-bar');
  await expect(bar.getByTestId('cosmetic-frame-frame-tide').getByTestId('player-picture').locator('img'))
    .toHaveAttribute('src',/shop\/ant\.png/);
  await expect(bar.getByTestId('profile-backdrop-image').locator('img')).toHaveAttribute('src',/woodland\.png/);
  const name=bar.locator('.bp-name.effect-aurora');
  await expect(name).toHaveText(peer.display_name);
  await expect(name).toHaveCSS('background-image',/linear-gradient/);
  expect(await name.evaluate(el=>getComputedStyle(el).getPropertyValue('--name-color'))).toBe('#4fd1c5');
  await bar.getByRole('button',{name:peer.display_name,exact:true}).click();
  await expect(page.getByRole('dialog').getByTestId('cosmetic-frame-frame-tide')).toBeVisible();
});

// Room creation is mocked in these journeys. Serve the same room when the
// transcript opens because the memory server cannot query messenger history.
async function stubNewConversation(page:Page,room:{id:string;title:string;members:Record<string,string>}){
  const path='/messenger/rooms/'+room.id;
  let loaded=false;
  await page.route('**'+path+'/info',route=>route.fulfill({json:room}));
  await page.route(new RegExp(path+'(?:[?].*)?$'),async route=>{
    expect(route.request().method()).toBe('GET');
    await route.fulfill({json:{items:[],older:null,room}});
    loaded=true;
  });
  return ()=>loaded;
}

async function checkNewConversation(page:Page){
  await expect(page.getByText('Send the first message or invite the group to a game.',{exact:true})).toBeVisible();
  await expect(page.getByRole('textbox',{name:'Message',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Messaging requires query storage',{exact:true})).toHaveCount(0);
}

test('chat creation requires another player and sends each recipient once',async({page,request},info)=>{
  const account=await createUser(request,uniqueName('Chat player'));
  await loginAs(page,account);
  await page.route('**/messenger/inbox*',route=>route.fulfill({json:{items:[],older:null}}));
  await page.route('**/messenger/people',route=>route.fulfill({json:[
    {id:'friend',name:'My friend',user_code:'kymf',is_friend:true},
    {id:'opponent',name:'Previous player',user_code:'hnak',is_friend:false},
  ]}));
  await page.addInitScript(()=>{
    Object.defineProperty(navigator,'share',{value:async(data:ShareData)=>{
      document.documentElement.dataset.sharedUrl=data.url;
    }});
  });
  const room={id:'test-room',title:'',members:{[account.id]:'Chat player',friend:'My friend',opponent:'Previous player'}};
  const historyLoaded=await stubNewConversation(page,room);
  await page.route('**/messenger/rooms',route=>route.fulfill({json:room}));
  await page.goto('/portal#chats').then(()=>page.getByRole('button',{name:'New chat',exact:true}).waitFor());
  await page.getByRole('button',{name:'New chat',exact:true}).click();
  await expect(page.getByText('My friend',{exact:true})).toBeVisible();
  await expect(page.getByText('Previous player',{exact:true})).toBeVisible();
  for (const code of ['kymf','hnak']) await expect(page.getByText(code,{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Invite friends',exact:true}).click();
  await expect(page.locator('html')).toHaveAttribute('data-shared-url',new URL('/user/'+account.user_code,page.url()).href);
  await expect(page.getByText('Your user code · '+account.user_code,{exact:true})).toBeVisible();
  await expect(page.getByLabel('User codes',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Share code',exact:true})).toHaveCount(0);
  const open=page.getByRole('button',{name:'Open conversation',exact:true});
  await expect(open).toHaveCount(0);
  const search=page.getByLabel('Search people',{exact:true});
  const remove=page.getByRole('button',{name:'Remove',exact:true});
  await search.fill('My friend');
  const select=page.getByRole('button',{name:'Select',exact:true});
  await expect(select).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('friend-filter.png')});
  await select.click();
  await expect(open).toBeVisible();
  await showFully(remove);
  await expect(remove).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('friend-selected.png')});
  await search.fill('Previous player');
  await showFully(select);
  await page.screenshot({path:info.outputPath('opponent-filter.png')});
  await select.click();
  await expect(open).toBeEnabled();
  await showFully(remove);
  await expect(remove).toBeInViewport({ratio:1});
  await expect(open).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('group-selected.png')});
  const [submitted]=await Promise.all([
    page.waitForRequest(request=>new URL(request.url()).pathname==='/messenger/rooms'&&request.method()==='POST'),
    open.click(),
  ]);
  expect(submitted.postDataJSON().members).toEqual(['friend','opponent']);
  await expect.poll(historyLoaded).toBe(true);
  await checkNewConversation(page);
});

test('Google contact import retries an interrupted upload and shows matched contacts',async({page,request},info)=>{
  // CI uploads the HTML report, not the test's output directory.
  async function captureContacts(name:string){
    const path=info.outputPath(name);
    await page.screenshot({path});
    await info.attach(name,{path,contentType:'image/png'});
  }
  await stubEmptyInbox(page);
  const account=await createUser(request,uniqueName('Contact importer'));
  await loginAs(page,account);
  await page.route('**/auth/config',route=>route.fulfill({json:{google_client_id:'fixture-client'}}));
  await page.addInitScript(()=>{
    (window as any).google={accounts:{oauth2:{
      initTokenClient:({callback,scope}:any)=>({requestAccessToken:()=>{
        if(scope!=='https://www.googleapis.com/auth/contacts.readonly')throw Error('Unexpected permission');
        callback({access_token:'fixture-token'});
      }}),
      hasGrantedAllScopes:()=>true,
    }}};
  });
  let reads=0, uploads=0, deletes=0, saved=false;
  await page.route('https://people.googleapis.com/**',route=>{
    reads++;
    return route.fulfill({json:{connections:[{names:[{displayName:'Private contact name'}],emailAddresses:[{value:'Friend@Example.org'}]},
      {names:[{displayName:'Unselected'}],emailAddresses:[{value:'other@example.org'}]}]}});
  });
  // Keep the pending selection visible until it has been captured on both viewport sizes.
  let releaseUpload!:()=>void;
  const pendingUpload=new Promise<void>(resolve=>{releaseUpload=resolve;});
  await page.route('**/messenger/contacts',async route=>{
    if(route.request().method()==='DELETE'){
      deletes++;
      saved=false;
      return route.fulfill({json:{more:deletes===1}});
    }
    uploads++;
    expect(route.request().method()).toBe('PUT');
    expect(route.request().postDataJSON()).toEqual({contacts:[{name:'Private contact name',identifiers:['friend@example.org']}]});
    saved=true;
    if(uploads===1){
      await pendingUpload;
      return route.abort('connectionreset');
    }
    return route.fulfill({json:{saved:true}});
  });
  await page.route('**/messenger/contacts/refresh',route=>{
    return route.fulfill({json:{next:null,contacts:saved?[{name:'Private contact name',identifiers:['friend@example.org']}]:[],
      matches:saved?[{id:'friend',name:'BuildPlay friend',identifier:'friend@example.org'}]:[]}});
  });
  await page.goto('/portal#chats').then(()=>expect(page.getByRole('button',{name:'Import Google contacts',exact:true})).toBeEnabled());
  const button=page.getByRole('button',{name:'Import Google contacts',exact:true});
  await expect(button).toBeEnabled();
  expect([reads,uploads]).toEqual([0,0]);
  await button.click();
  const first=page.getByRole('checkbox',{name:/Private contact name/});
  const second=page.getByRole('checkbox',{name:/Unselected/});
  const importAll=page.getByRole('button',{name:'Import all (2)',exact:true});
  const clear=page.getByRole('button',{name:'Clear selection',exact:true});
  await expect(first).toBeChecked();
  await expect(second).toBeChecked();
  await expect(importAll).toBeEnabled();
  await second.click();
  await expect(page.getByRole('button',{name:'Import selected (1)',exact:true})).toBeEnabled();
  await page.getByRole('button',{name:'Select all (2)',exact:true}).click();
  await expect(second).toBeChecked();
  await clear.click();
  await page.getByRole('button',{name:'Cancel',exact:true}).click();
  expect(uploads).toBe(0);
  await button.click();
  await expect(importAll).toBeEnabled();
  await clear.click();
  await expect(first).not.toBeChecked();
  await expect(second).not.toBeChecked();
  const emptySelection=page.getByRole('button',{name:'Import selected (0)',exact:true});
  await expect(emptySelection).toBeDisabled();
  await expect(emptySelection).toBeInViewport({ratio:1});
  await expect(second).toBeInViewport({ratio:1});
  await expectDialogActionReady(first);
  await captureContacts('contact-selection-cleared.png');
  await first.click();
  await expect(first).toBeChecked();
  await expect(second).not.toBeChecked();
  const importSelected=page.getByRole('button',{name:'Import selected (1)',exact:true});
  await expectDialogActionReady(importSelected);
  await captureContacts('contact-selected-for-upload.png');
  try{
    await importSelected.click();
    await expect.poll(()=>uploads).toBe(1);
    await expect(importSelected).toHaveAttribute('aria-busy','true');
    await expect(importSelected).toBeDisabled();
    await expect(page.getByRole('button',{name:'Cancel',exact:true})).toBeDisabled();
    await expect(first).toBeChecked();
    await expect(second).not.toBeChecked();
    await expect(importSelected).toBeInViewport({ratio:1});
    const spinner=importSelected.getByTestId('loading-spinner');
    await expect(spinner).toBeVisible();
    await expect(spinner).toBeInViewport({ratio:1});
    await captureContacts('contact-upload-pending.png');
  }finally{releaseUpload();}
  await expect(page.getByText('BuildPlay friend',{exact:true})).toBeVisible();
  await expect(page.getByText('1 on BuildPlay · 0 to invite')).toBeVisible();
  await showFully(page.getByText('BuildPlay friend',{exact:true}));
  await captureContacts('contact-upload-recovered.png');
  expect([reads,uploads]).toEqual([2,2]);
  const search=page.getByLabel('Search people',{exact:true});
  await search.fill('No matching person');
  await expect(page.getByText('BuildPlay friend',{exact:true})).toHaveCount(0);
  await expect(page.getByText(/on BuildPlay · \d+ to invite/)).toHaveCount(0);
  await search.clear();
  await expect(page.getByText('BuildPlay friend',{exact:true})).toBeVisible();
  await expect(page.getByText('1 on BuildPlay · 0 to invite')).toBeVisible();
  await page.getByRole('button',{name:'Delete imported contacts',exact:true}).click();
  expect(deletes).toBe(0);
  await page.getByRole('button',{name:'Delete all imported contacts',exact:true}).click();
  await expect(page.getByText('Imported contacts deleted.',{exact:true})).toBeVisible();
  await expect(page.getByText('BuildPlay friend',{exact:true})).toHaveCount(0);
  await showFully(page.getByText('Imported contacts deleted.',{exact:true}));
  await captureContacts('contact-deletion-receipt.png');
  expect(deletes).toBe(2);
});

test('opening your own chat link explains who to send it to without accepting or reporting it', async ({page,request})=>{
  await stubEmptyInbox(page);
  const sender=await createUser(request,uniqueName('Invite sender'));
  await loginAs(page,sender);
  const unexpected:string[]=[];
  page.on('request',req=>{
    const path=new URL(req.url()).pathname;
    if(path.startsWith('/friends/')||['/messenger/rooms','/bug-reports','/client-errors'].includes(path))unexpected.push(path);
  });
  await page.goto('/user/'+sender.user_code).then(()=>page.getByRole('status').filter({hasText:'You can’t invite yourself.'}).waitFor());
  const notice=page.getByRole('status').filter({hasText:'You can’t invite yourself. Send this link to a friend instead.'});
  await expect(notice).toBeVisible();
  await expect(page.getByRole('button',{name:'Invite friends',exact:true})).toBeVisible();
  await expect(page.getByText("choose another player's code")).toHaveCount(0);
  await expect(page.getByRole('dialog',{name:'Send automatic error reports?'})).toHaveCount(0);
  expect(unexpected).toEqual([]);
});

async function showInviteStarter(page:Page){
  // The warning and challenge push the starter below the desktop fold.
  // Center the row so the cover and its sibling action fit together.
  const starter=page.getByTestId('category-new');
  await showFully(starter);
  await expect(starter.getByRole('img')).toBeInViewport({ratio:1});
  await expect(starter.getByRole('button',{name:/^Game details: /})).toBeInViewport({ratio:1});
}

test('signing in as the sender explains the invite even after leaving the link URL', async ({page,request},info)=>{
  const sender=await createUser(request,uniqueName('Returning sender'));
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  await page.goto('/user/'+sender.user_code).then(()=>login.waitFor());
  await expect(login.getByRole('button',{name:'Play as guest',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('self-invite-login.png')});
  await page.evaluate(async user=>{
    await (window as any).BuildPlayStorage.setItem('game-platform.auth-response',JSON.stringify(user));
  },sender);
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const warning=page.getByRole('status').filter({hasText:'You can’t invite yourself.'});
  await expect(warning).toBeVisible();
  await expect(warning).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('self-invite-warning.png')});
  await showInviteStarter(page);
  await expect.poll(()=>page.evaluate(()=>(window as any).BuildPlayStorage.getItem('game-platform.chat-invite.v1'))).toBeNull();
});

test('a shared user link adds a friend and opens their conversation', async ({page,request},info)=>{
  const owner=await createUser(request,uniqueName('Link recipient'));
  const friend=await createUser(request,uniqueName('Link sender'));
  await loginAs(page,owner);
  await stubEmptyInbox(page);
  const room={id:'test-room',title:'',members:{[owner.id]:owner.display_name,[friend.id]:friend.display_name}};
  const historyLoaded=await stubNewConversation(page,room);
  // The link can open the room before the first inbox frame is captured.
  // Hold only the room response. The real friend request still has to succeed.
  let releaseRoom=()=>{};
  const roomReady=new Promise<void>(resolve=>{releaseRoom=resolve;});
  await page.route('**/messenger/rooms',async route=>{
    await roomReady;
    await route.fulfill({json:room});
  });
  try{
    const [opening]=await Promise.all([
      page.waitForRequest('**/messenger/rooms'),
      page.goto('/user/'+friend.user_code),
    ]);
    expect(opening.method()).toBe('POST');
    expect(opening.postDataJSON().members).toEqual([friend.id]);
    await expect(page.getByText('Your conversations will appear here.',{exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByRole('button',{name:'New chat',exact:true})).toBeEnabled();
    await page.screenshot({path:info.outputPath('shared-link-inbox.png')});
  }finally{
    releaseRoom();
  }
  await expect.poll(historyLoaded).toBe(true);
  const bar=page.getByTestId('chat-bar');
  await bar.getByTestId('player-picture').locator('img').evaluate((image:HTMLImageElement)=>image.decode());
  await checkNewConversation(page);
  await expect(page.getByText(friend.display_name,{exact:true}).first()).toBeVisible();
  await expect(bar.getByRole('button',{name:friend.display_name,exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('shared-link-conversation.png')});
  const people=await request.get('/messenger/people',{headers:{'X-User-Id':owner.id,'X-User-Password':owner.password}});
  expect(await people.json()).toEqual(expect.arrayContaining([expect.objectContaining({id:friend.id,is_friend:true})]));
});

test('a chat invite still connects both players after the sign-in handoff leaves the invite URL', async ({page,request},info)=>{
  const sender=await createUser(request,uniqueName('Chat invite sender'));
  const recipient=await createUser(request,uniqueName('Chat invite recipient'));
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  await page.goto('/user/'+sender.user_code).then(()=>login.waitFor());
  await expect(login.getByRole('button',{name:'Play as guest',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('chat-invite-login.png')});
  await page.evaluate(async user=>{
    await (window as any).BuildPlayStorage.setItem('game-platform.auth-response',JSON.stringify(user));
  },recipient);
  const accepted=page.waitForResponse(response=>new URL(response.url()).pathname==='/friends/'+sender.user_code
    && response.request().method()==='POST');
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  expect((await accepted).ok()).toBeTruthy();
  await showFully(page.getByTestId('daily-seed-play'));
  await showInviteStarter(page);
  await page.screenshot({path:info.outputPath('chat-invite-returned-games.png')});
  const headers={'X-User-Id':sender.id,'X-User-Password':sender.password};
  const people=await request.get('/messenger/people',{headers});
  expect(await people.json()).toEqual(expect.arrayContaining([expect.objectContaining({id:recipient.id,is_friend:true})]));
  const notices=await request.get('/users/me/notifications',{headers});
  expect((await notices.json()).items).toEqual([
    expect.objectContaining({event:'chat_invite_accepted',url:'/portal#friend='+recipient.id}),
  ]);
});

test('a cached conversation resumes both cursors and applies a read receipt without fetching history',async({page,request})=>{
  const user=await createUser(request,uniqueName('Sender'));
  await loginAs(page,user);
  const room={id:'a'.repeat(64),members:{[user.id]:'Sender',other:'Friend'},title:''};
  const thread='/messenger/rooms/'+room.id;
  const message={id:'33bac57c-ae59-478a-ad5e-c428cc475f50',sender:user.id,room,kind:'text',text:'Cached message',stamp:123};
  await page.addInitScript(({userId,thread,message})=>{
    const scope=JSON.stringify([location.origin,userId]);
    localStorage.setItem('buildplay.chat.'+JSON.stringify([scope,thread]),JSON.stringify({
      state:{items:[message],room:message.room,older:null},cursor:123,statusCursor:94,
    }));
  },{userId:user.id,thread,message});
  const requested:string[]=[];
  await page.route('**/messenger/inbox*',route=>route.fulfill({json:{items:[],older:null}}));
  await page.route('**'+thread+'/info',route=>route.fulfill({json:room}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>{
    const params=new URL(route.request().url()).searchParams;
    requested.push(params.toString());
    return route.fulfill({json:{items:[],room,older:null,receipts:{items:params.get('status_after')==='94'?
      [{id:message.id,status:'read',stamp:95}]:[]}}});
  });
  await page.goto('/portal#chat='+room.id).then(()=>page.getByText(message.text,{exact:true}).waitFor());
  await expect(page.getByText(message.text,{exact:true})).toBeVisible();
  await expect(page.getByLabel('Read',{exact:true})).toBeVisible();
  expect(requested[0]).toBe('after=123&status_after=94');
  expect(requested.every(query=>query.includes('after=123'))).toBe(true);
});

test('day headings stay pinned while scrolling messages and an existing multiplayer match',async({page,request},info)=>{
  await page.setViewportSize({width:390,height:844});
  const owner=await createUser(request,uniqueName('Host')),peer=await createUser(request,uniqueName('Friend'));
  const gameName=uniqueName('Chat Tic-tac-toe'),gameId=await createGame(request,gameName);
  const headers=(user:typeof owner)=>({'X-User-Id':user.id,'X-User-Password':user.password});
  const response=await request.post('/matches',{headers:headers(owner),data:{game_id:gameId,target_player_count:2}});
  expect(response.ok()).toBeTruthy();
  const match=await response.json();
  expect((await request.post('/matches/'+match.id+'/join',{headers:headers(peer)})).ok()).toBeTruthy();
  const room={id:'a'.repeat(64),title:'',members:{[owner.id]:owner.display_name,[peer.id]:peer.display_name}};
  const thread='/messenger/rooms/'+room.id;
  await loginAs(page,owner);
  const noon=await page.evaluate(()=>new Date(2026,10,2,12).getTime());
  await page.clock.setFixedTime(noon);
  const stamps=await page.evaluate(()=>[new Date(2026,9,30,12),new Date(2026,10,1,23,55),new Date(2026,10,2,0,5)].map(Number));
  const row={room,sender:owner.id,kind:'text'};
  const items=[{...row,id:'first',stamp:stamps[0],text:'Earlier message'},
    {...row,id:'00000000-0000-5000-8000-000000000001',stamp:stamps[1],kind:'match',text:match.invite_code},
    {...row,id:'later',stamp:stamps[1]+1,text:'Later that evening'},
    ...['Yesterday','Today'].flatMap((day,i)=>Array.from({length:20},(_,j)=>({
      ...row,id:day+j,stamp:stamps[i+1]+2+j,
      ...(day==='Today'&&j===18?{sender:peer.id,text:'מה שלומך?'}:{text:day+' message '+j}),
    })))];
  await page.route('**/messenger/inbox*',r=>r.fulfill({json:{items:[],older:null}}));
  await page.route('**/messenger/acknowledge',r=>r.fulfill({json:{ok:true}}));
  await page.route('**'+thread+'/info',r=>r.fulfill({json:room}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),r=>r.fulfill({json:{
    items:new URL(r.request().url()).searchParams.has('after')?[]:items,older:null,room,
  }}));
  const transcript=page.getByTestId('chat-transcript');
  const outgoing=transcript.getByText('Today message 19',{exact:true});
  const atBottom=()=>transcript.evaluate(node=>node.scrollTop>0&&node.scrollHeight-node.clientHeight-node.scrollTop<=2);
  // The pinned day can appear before the last bubble clears the composer.
  // Check the app's own scroll position before capturing the opened room.
  await page.goto('/portal#chat='+room.id)
    .then(()=>outgoing.waitFor())
    .then(()=>expect.poll(atBottom).toBe(true));
  const headings=page.getByRole('heading').filter({hasText:/^(Friday|Yesterday|Today)$/});
  await expect(page.getByTestId('chat-pinned-day').getByRole('heading')).toHaveText('Today');
  await expect(transcript.getByText('12:00 PM',{exact:true})).toHaveCount(0);
  await expect(transcript.getByText('11:55 PM',{exact:true})).toHaveCount(0);
  await expect(transcript.getByText('12:05 AM',{exact:true}).last()).toBeVisible();
  const incoming=transcript.getByText('מה שלומך?',{exact:true});
  await expect(outgoing).toBeInViewport({ratio:1});
  await expect(incoming).toBeInViewport({ratio:1});
  await expect(incoming).toHaveCSS('direction','rtl');
  const incomingBox=(await incoming.boundingBox())!;
  expect(incomingBox.x+incomingBox.width).toBeLessThan((await outgoing.boundingBox())!.x);
  const chatBar=page.getByTestId('chat-bar');
  await expect(chatBar.getByRole('button',{name:'Audio call',exact:true})).toBeVisible();
  await expect(chatBar.getByRole('button',{name:'Video call',exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('pinned-today-at-bottom.png')});
  await chatBar.getByRole('button',{name:'Menu',exact:true}).click();
  await expect(page.getByTestId('portal-drawer')).toBeVisible();
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect.poll(atBottom).toBe(true);
  const composer=page.getByRole('textbox',{name:'Message',exact:true});
  const send=page.getByRole('button',{name:'Send',exact:true});
  await expect(composer).toBeInViewport({ratio:1});
  await expect(send).toBeInViewport({ratio:1});
  async function verifyPinned(day:string,index:number){
    const message=transcript.getByText(day+' message '+index,{exact:true});
    await message.evaluate(element=>{
      const scroller=element.closest('[data-testid="chat-transcript"]')!;
      scroller.scrollTop+=element.getBoundingClientRect().top-scroller.getBoundingClientRect().top;
    });
    const pill=page.getByTestId('chat-pinned-day');
    await expect(pill.getByRole('heading')).toHaveText(day);
    const bounds=(await pill.boundingBox())!;
    expect(Math.abs(bounds.y+bounds.height-(await transcript.boundingBox())!.y)).toBeLessThan(2);
    await expect(headings.filter({hasText:day})).toHaveCount(1);
  }
  await verifyPinned('Today',3);
  await verifyPinned('Yesterday',6);
  await verifyPinned('Yesterday',2);
  await transcript.evaluate(el=>el.scrollTop=0);
  await expect(headings).toHaveText(['Friday','Yesterday','Today']);
  await expect(page.getByTestId('chat-pinned-day')).toHaveText('Friday');
  await verifyPinned('Today',1);
  await expect(composer).toBeInViewport({ratio:1});
  await expect(send).toBeInViewport({ratio:1});
  const card=page.getByRole('button',{name:gameName+' · Open match',exact:true});
  await expect(card).toHaveCount(1);
  const board=page.getByTestId('game-stage');
  await card.click().then(()=>expect(board.locator('svg').first()).toBeInViewport({ratio:1}));
  await expect(page).toHaveURL(new RegExp('/match/'+match.invite_code+'$'));
  await expectTurnName(page,peer.display_name);
  await expect(board.getByLabel('Loading game board')).toHaveCount(0);
  await expect(page.getByRole('dialog',{name:'Send automatic error reports?'})).toHaveCount(0);
});

test('chat rows show last activity, own checks, unread count and mute state',async({page,request},info)=>{
  const me=await createUser(request,uniqueName('List owner'));
  await loginAs(page,me);
  const group={id:'a'.repeat(64),members:{[me.id]:'Me',peer:'Ada',third:'Bo'},title:'Friday group'};
  const direct={id:'b'.repeat(64),members:{[me.id]:'Me',other:'Eli'},title:''};
  const yesterday=new Date();yesterday.setDate(yesterday.getDate()-1);
  const calls={id:'82e1b5c1-bc34-4021-bfba-b04e24968292',sender:'peer',room:group,kind:'audio',text:'',stamp:+yesterday};
  const own={id:'c157c25b-95c4-4a1a-8fe1-02e7ac8cea81',sender:me.id,room:direct,kind:'text',text:'See you there',stamp:Date.now()};
  let muted=true;
  let title=group.title;
  const groupInfo=()=>({room:group.id,latest:calls.id,sender:calls.sender,unread:3,muted,status:null,title});
  await page.route('**/messenger/inbox*',route=>{
    const first=!new URL(route.request().url()).searchParams.has('after');
    return route.fulfill({json:{items:first?[calls,own]:[],older:null,summaries:{cursor:1,rooms:{
      [group.id]:groupInfo(),[direct.id]:{room:direct.id,latest:own.id,sender:me.id,unread:0,muted:false,status:'read'},
    }}}});
  });
  await page.route('**/messenger/acknowledge',route=>route.fulfill({json:{ok:true}}));
  await page.route(new RegExp('/messenger/rooms/'+group.id+'(?:[?].*)?$'),route=>route.fulfill({json:{
    items:new URL(route.request().url()).searchParams.has('after')?[]:[calls],older:null,room:group,
  }}));
  await page.route('**/mute?muted=false',route=>{muted=false;return route.fulfill({json:groupInfo()});});
  await page.route('**/messenger/rooms/'+group.id+'/info',route=>{
    expect(route.request().method()).toBe('PATCH');
    title=route.request().postDataJSON().title;
    return route.fulfill({json:groupInfo()});
  });
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await expect(page.getByRole('heading',{name:'Games',exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:'Chats',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'New chat',exact:true})).toHaveCount(0);
  await expect(page.getByText('Friday group',{exact:true})).toHaveCount(0);
  await selectDrawerItem(page,'chats');
  await expect(page.getByRole('button',{name:'New chat',exact:true})).toBeVisible();
  const row=page.getByRole('button').filter({has:page.getByText('Friday group',{exact:true})}).first();
  await expect(row.getByText('Yesterday',{exact:true})).toBeVisible();
  await expect(row.getByLabel('Muted',{exact:true})).toBeVisible();
  await expect(row.getByLabel('3 unread messages')).toBeVisible();
  await expect(page.getByLabel('Read',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('muted-unread-row.png')});
  await row.click();
  await expect(page.getByText('Incoming · Audio call',{exact:true})).toBeVisible();
  const bar=page.getByTestId('chat-bar');
  await bar.getByRole('button',{name:'Friday group',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Participants',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Unmute chat',exact:true}).click();
  await expect(page.getByRole('button',{name:'Mute chat',exact:true})).toBeVisible();
  expect(muted).toBe(false);
  await page.screenshot({path:info.outputPath('group-unmuted.png')});
  const groupName=page.getByRole('textbox',{name:'Group name',exact:true});
  const saveName=page.getByRole('button',{name:'Save group name',exact:true});
  title='Name from another device';
  await expect(groupName).toHaveValue(title,{timeout:20000});
  await expect(saveName).toBeDisabled();
  await expect(groupName).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('group-name-from-another-device.png')});
  await groupName.fill('Friday games');
  await expect(saveName).toBeEnabled();
  await expect(saveName).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('group-rename-draft.png')});
  await saveName.click();
  await expect(page.getByRole('heading',{name:'Friday games',exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('group-renamed.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(bar.getByRole('button',{name:'Friday games',exact:true})).toBeVisible();
});

test('a single friend code previews the player before opening a direct chat',async({page,request})=>{
  await stubEmptyInbox(page);
  const me=await createUser(request,uniqueName('Code recipient'));
  const friend=await createUser(request,uniqueName('Code sender'));
  await loginAs(page,me);
  const people=()=>request.get('/messenger/people',{headers:{'X-User-Id':me.id,'X-User-Password':me.password}}).then(r=>r.json());
  const room={id:'direct-room',title:'',members:{[me.id]:me.display_name,[friend.id]:friend.display_name}};
  const historyLoaded=await stubNewConversation(page,room);
  await page.route('**/messenger/rooms',route=>{
    expect(route.request().postDataJSON().members).toEqual([friend.id]);
    return route.fulfill({json:room});
  });
  await page.goto('/portal#chats').then(()=>page.getByRole('button',{name:'New chat',exact:true}).waitFor());
  await page.getByRole('button',{name:'New chat',exact:true}).click();
  await expect(page.getByLabel('Friend’s user code')).toHaveAttribute('placeholder','Friend’s user code');
  await page.getByLabel('Friend’s user code').fill(friend.user_code.toUpperCase());
  await expect(page.getByText(friend.display_name,{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Open conversation',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Start chat',exact:true})).toBeEnabled();
  expect(await people()).not.toEqual(expect.arrayContaining([expect.objectContaining({id:friend.id,is_friend:true})]));
  // The chat header can mount before the composer and call controls.
  await page.getByText(friend.display_name,{exact:true}).click()
    .then(()=>page.getByRole('textbox',{name:'Message',exact:true}).waitFor());
  await expect.poll(historyLoaded).toBe(true);
  await checkNewConversation(page);
  await expect(page.getByTestId('chat-bar').getByRole('button',{name:friend.display_name,exact:true})).toBeVisible();
  expect(await people()).toEqual(expect.arrayContaining([expect.objectContaining({id:friend.id,is_friend:true})]));
});

test('New chat keeps the public look on activity failure and refreshes equipped and removed items',async({page,request},info)=>{
  await stubEmptyInbox(page);
  await loginAs(page,await createUser(request,'Profile viewer'));
  await page.route('**/storage/capabilities',async route=>{
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),messenger_delta:true}});
  });
  const look={picture_url:'/static/avatars/shop/ant.png',frame:'frame-tide',
    background:'/static/backgrounds/woodland.png',name_effect:'effect-aurora',name_color:'#4fd1c5'};
  const person={id:'ada',name:'Ada',is_friend:true,...look};
  await page.route('**/messenger/people',route=>route.fulfill({json:[person]}));
  await page.route('**/messenger/presence',route=>route.fulfill({json:{online:['ada']}}));
  let mode='failed';
  await page.route('**/users/ada?activity=true',route=>mode==='failed'
    ?route.fulfill({status:400,json:{detail:'Activity unavailable'}})
    :route.fulfill({json:{id:'ada',display_name:'Ada',online:true,blocked_by_you:false,
        ...(mode==='updated'?{...look,name_effect:'effect-sunset'}:{})}}));
  const recipient=page.getByRole('button',{name:'Ada',exact:true});
  const decodeLook=async (root:typeof recipient)=>{
    await Promise.all(['player-picture','cosmetic-frame-art-tide','profile-backdrop-image'].map(id=>
      root.getByTestId(id).locator('img').evaluate((image:HTMLImageElement)=>image.decode())));
  };
  await page.goto('/portal#chats').then(()=>page.getByRole('button',{name:'New chat',exact:true}).waitFor());
  await page.getByRole('button',{name:'New chat',exact:true}).click().then(()=>decodeLook(recipient));
  // On desktop the small recipient row can be grouped with the empty inbox.
  await expect(recipient).toBeInViewport({ratio:1});
  await expect(recipient.locator('.bp-name.effect-aurora')).toHaveText('Ada');
  await page.screenshot({path:info.outputPath('public-look-in-new-chat.png')});
  const dialog=page.getByRole('dialog');
  for(const state of ['failed','updated','removed']){
    mode=state;
    // The first HTTP error opens consent after the profile has mounted.
    const decline=page.getByRole('button',{name:'Don’t send',exact:true});
    const ready=state==='failed'?decline:dialog.getByText('Online',{exact:true});
    await recipient.click().then(()=>ready.waitFor());
    if(state==='failed'){
      await expect(decline).toBeInViewport({ratio:1});
      await decline.click();
      await expect(decline).toHaveCount(0);
    }
    await expect(dialog.getByRole('heading',{name:'Ada',exact:true})).toBeInViewport({ratio:1});
    await expect(dialog.getByText(state==='failed'?'Activity unavailable':'Online',{exact:true})).toBeInViewport();
    if(state==='removed'){
      await expect(dialog.getByTestId('player-picture')).toHaveCount(0);
      await expect(dialog.getByTestId('cosmetic-frame-frame-tide')).toHaveCount(0);
      await expect(dialog.getByTestId('profile-backdrop-image')).toHaveCount(0);
      await expect(dialog.locator('.bp-name')).toHaveCount(0);
    }else{
      await decodeLook(dialog);
      const frame=dialog.getByTestId('cosmetic-frame-frame-tide');
      await expect(frame.getByTestId('player-picture').locator('img')).toHaveAttribute('src',/shop\/ant\.png/);
      await expect(dialog.getByTestId('profile-backdrop-image').locator('img')).toHaveAttribute('src',/woodland\.png/);
      const name=dialog.locator(state==='failed'?'.bp-name.effect-aurora':'.bp-name.effect-sunset');
      await expect(name).toHaveText('Ada');
      await expect(name).toHaveCSS('background-image',/linear-gradient/);
    }
    await page.screenshot({path:info.outputPath('profile-'+state+'.png')});
    await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();
    await expect(dialog).toHaveCount(0);
  }
  await page.unrouteAll({behavior:'wait'});
});

test('people can watch an active player and manage guest blocking from Account',async({page,request},info)=>{
  await stubEmptyInbox(page);
  const viewer=await createUser(request,uniqueName('Viewer'));
  const player=await createUser(request,uniqueName('Player'));
  const opponent=await createUser(request,uniqueName('Opponent'));
  const gameName=uniqueName('Tic-tac-toe');
  const game=await createGame(request,gameName);
  const created=await request.post('/matches',{
    headers:{'X-User-Id':player.id,'X-User-Password':player.password},data:{game_id:game},
  });
  expect(created.ok()).toBeTruthy();
  const match=await created.json();
  const joined=await request.post('/matches/'+match.id+'/join',{
    headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password},
  });
  expect(joined.ok()).toBeTruthy();

  const blocked=new Set<string>();
  let guestsBlocked=false;
  await loginAs(page,viewer);
  await page.route('**/storage/capabilities',async route=>{
    const original=await route.fetch();
    await route.fulfill({response:original,json:{...await original.json(),messenger_delta:true}});
  });
  const people=[player,opponent];
  await page.route('**/messenger/people',route=>route.fulfill({json:people.map(person=>({
    id:person.id,name:person.display_name,is_friend:true,blocked:blocked.has(person.id),
  }))}));
  await page.route('**/messenger/presence',route=>route.fulfill({json:{online:[viewer.id,...people.filter(person=>!blocked.has(person.id)).map(person=>person.id)]}}));
  for(const person of people){
    await page.route('**/users/'+person.id+'?activity=true',route=>route.fulfill({json:{
      online:blocked.has(person.id)?null:true,blocked_by_you:blocked.has(person.id),
      current_match:blocked.has(person.id)?null:{id:match.id,game_name:gameName},
    }}));
  }
  await page.route('**/messenger/blocks/*',route=>{
    blocked.add(new URL(route.request().url()).pathname.split('/').at(-1)!);
    return route.fulfill({json:{blocked:true,offer_guest_block:blocked.size===2}});
  });
  await page.route('**/messenger/guest-block',route=>{
    if(route.request().method()==='PUT')guestsBlocked=route.request().postDataJSON().enabled;
    return route.fulfill({json:{enabled:guestsBlocked,offered:blocked.size===2}});
  });

  async function openPeople(){
    await page.goto('/portal#chats').then(()=>page.getByRole('button',{name:'New chat',exact:true}).waitFor());
    await page.getByRole('button',{name:'New chat',exact:true}).click();
  }
  async function openPlayer(person:typeof player){
    const heading=page.getByRole('dialog').getByRole('heading',{name:person.display_name,exact:true});
    await page.getByRole('button',{name:person.display_name,exact:true}).click().then(()=>heading.waitFor());
    await expect(heading).toBeInViewport({ratio:1});
    await expect(page.getByRole('dialog').getByRole('button',{name:'Block',exact:true})).toBeInViewport({ratio:1});
  }
  const dialog=page.getByRole('dialog');
  await openPeople();
  await openPlayer(player);
  // Watch can briefly show the Matches list while the spectator board loads.
  // Keep the click checkpoint on the requested match and its current turn.
  await dialog.getByRole('button',{name:'Watch '+gameName,exact:true}).click().then(async()=>{
    await expect(page).toHaveURL(/#match=|\/match\/[a-z]+$/);
    expect(await currentMatchId(page)).toBe(match.id);
    await expectTurnName(page,opponent.display_name);
    await expect(page.getByTestId('game-stage').locator('svg').first()).toBeInViewport({ratio:1});
  });

  await openPeople();
  await openPlayer(player);
  await dialog.getByRole('button',{name:'Block',exact:true}).click();
  await expect.poll(()=>blocked.size).toBe(1);
  await expect(dialog.getByRole('heading',{name:'Block all guests?'})).toHaveCount(0);
  await openPlayer(opponent);
  await page.screenshot({path:info.outputPath('second-guest-before-block.png')});
  await dialog.getByRole('button',{name:'Block',exact:true}).click();
  await expect(dialog.getByRole('heading',{name:'Block all guests?'})).toBeVisible();
  await dialog.getByRole('button',{name:'Block all guests',exact:true}).click();
  await expect(dialog).toHaveCount(0);
  expect(guestsBlocked).toBe(true);

  await selectDrawerItem(page,'account');
  const allow=dialog.getByRole('button',{name:'Allow guest accounts',exact:true});
  await showFully(allow);
  await expect(allow).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('guests-blocked.png')});
  await allow.click();
  await expect(dialog.getByRole('button',{name:'Block all guests',exact:true})).toBeInViewport({ratio:1});
  expect(guestsBlocked).toBe(false);
  await page.screenshot({path:info.outputPath('guests-allowed.png')});
  // Account can still be loading storage capabilities after the dialog is ready.
  await page.unrouteAll({behavior:'wait'});
});

test('the attachment button opens the browser picker and sends selected photos, videos and files',async({page,request})=>{
  const me=await createUser(request,uniqueName('Media sender'));
  await loginAs(page,me);
  const room={id:'b'.repeat(64),members:{[me.id]:me.display_name,peer:'Ada'},title:''};
  const thread='/messenger/rooms/'+room.id;
  await page.route('**/messenger/inbox*',route=>route.fulfill({json:{items:[],older:null}}));
  await page.route('**'+thread+'/info',route=>route.fulfill({json:room}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>route.fulfill({json:{items:[],older:null,room}}));
  const uploaded:Array<[string|null,string]>=[];
  await page.route('**'+thread+'/attachments/**',async route=>{
    const request=route.request();
    expect(request.method()).toBe('PUT');
    expect(request.postDataBuffer()?.length).toBeGreaterThan(0);
    uploaded.push([new URL(request.url()).searchParams.get('filename'),request.headers()['content-type']]);
    await route.fulfill({json:{sent:true}});
  });
  await page.goto('/portal#chat='+room.id).then(()=>page.getByRole('textbox',{name:'Message',exact:true}).waitFor());
  const message=page.getByRole('textbox',{name:'Message',exact:true});
  await message.fill('Keep this draft');
  const picker=page.getByRole('button',{name:'Add attachment',exact:true});
  const [chooser]=await Promise.all([page.waitForEvent('filechooser'),picker.click()]);
  await expect(page.getByRole('button',{name:/^(Camera|Photos|Files)$/})).toHaveCount(0);
  const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ncZkAAAAASUVORK5CYII=','base64');
  await chooser.setFiles([
    {name:'photo.png',mimeType:'image/png',buffer:png},
    {name:'empty.png',mimeType:'image/png',buffer:Buffer.alloc(0)},
    {name:'clip.mp4',mimeType:'video/mp4',buffer:Buffer.from('sample video bytes')},
  ]);
  await expect.poll(()=>uploaded).toEqual([['photo.png','image/png'],['clip.mp4','video/mp4']]);
  await expect(picker).toBeEnabled();
  await expect(page.getByText('This file is empty or could not be read. Attach it again.',{exact:true})).toBeVisible();
  await expect(page.getByText('empty.png',{exact:true})).toBeVisible();
  await expect(page.getByLabel('Photo attachment preview',{exact:true})).toHaveCount(0);
  await expect(page.getByTestId('chat-send-attachment')).toBeDisabled();
  await expect(page.getByRole('button',{name:'Remove',exact:true})).toBeEnabled();
  await expect(page.getByText('photo.png',{exact:true})).toHaveCount(0);
  await expect(page.getByText('clip.mp4',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Send to Ada',exact:true})).toHaveCount(1);
  const [files]=await Promise.all([page.waitForEvent('filechooser'),picker.click()]);
  await files.setFiles({name:'notes.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.7')});
  await expect.poll(()=>uploaded.at(-1)).toEqual(['notes.pdf','application/pdf']);
  await expect(message).toHaveValue('Keep this draft');
});

test('chat media opens full screen and a report screenshot retains a photo',async({page,request},info)=>{
  // A PDF signature alone opens an empty viewer. Print a complete one-page
  // document before navigating the same Chromium tab to the app.
  await page.setContent('<h1>Match notes</h1><p>Next practice on Friday.</p><div style="height:32px;background:#c43165"></div>');
  const notes=await page.pdf({format:'A5',printBackground:true});
  const me=await createUser(request,uniqueName('Media viewer'));
  await loginAs(page,me);
  const room={id:'e'.repeat(64),members:{[me.id]:me.display_name,peer:'Ada'},title:''};
  const thread='/messenger/rooms/'+room.id;
  const now=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
  await page.clock.setFixedTime(now);
  const items=[
    {id:'document',kind:'file',text:'notes.pdf',room,sender:me.id,stamp:now-2},
    {id:'clip',kind:'movie',text:'sample.webm',room,sender:me.id,stamp:now-1},
    {id:'photo',kind:'photo',text:'sample.png',room,sender:me.id,stamp:now},
  ];
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const media=await page.evaluate(async()=>{
    const canvas=document.createElement('canvas');
    canvas.width=canvas.height=64;
    const context=canvas.getContext('2d')!;
    context.fillStyle='#f000c0';
    context.fillRect(0,0,64,64);
    const stream=canvas.captureStream(10);
    const recorder=new MediaRecorder(stream,{mimeType:'video/webm'});
    const video=new Promise<Blob>(resolve=>{recorder.ondataavailable=event=>resolve(event.data);});
    recorder.start();
    context.fillRect(0,0,64,64);
    await new Promise(resolve=>setTimeout(resolve,250));
    recorder.stop();
    const bytes=Array.from(new Uint8Array(await (await video).arrayBuffer()));
    stream.getTracks().forEach(track=>track.stop());
    return {photo:canvas.toDataURL('image/png').split(',')[1],video:bytes};
  });
  // Keep the inbox one upload behind, as in the iPad capture. The room
  // already confirms the photo, including during subsequent inbox polls.
  await page.route('**/messenger/inbox*',route=>{
    const after=Number(new URL(route.request().url()).searchParams.get('after'));
    return route.fulfill({json:{items:items.slice(0,-1).filter(item=>item.stamp>after),older:null}});
  });
  await page.route('**'+thread+'/info',route=>route.fulfill({json:room}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>route.fulfill({
    json:{items:new URL(route.request().url()).searchParams.has('after')?[]:items,older:null,room},
  }));
  await page.route('**'+thread+'/attachments/**',route=>{
    expect(route.request().headers()['x-user-id']).toBe(me.id);
    const id=route.request().url().split('/').at(-1);
    if(id==='document')return route.fulfill({contentType:'application/pdf',body:notes});
    return id==='photo'?route.fulfill({contentType:'image/png',body:Buffer.from(media.photo,'base64')}):
      route.fulfill({contentType:'video/webm',body:Buffer.from(media.video)});
  });
  const thumbnail=page.getByRole('button',{name:'Open photo',exact:true});
  const photo=thumbnail.getByAltText('sample.png');
  await page.goto('/portal#chat='+room.id).then(async()=>{
    await photo.evaluate((image:HTMLImageElement)=>image.decode());
    if(page.viewportSize()!.width>=820){
      const preview=page.getByRole('button').filter({hasText:'Ada'}).filter({has:page.getByText('Photo',{exact:true})});
      await expect(preview).toBeInViewport({ratio:1});
    }
  });
  await expect(photo).toBeVisible();
  await expect.poll(()=>photo.evaluate(node=>(node as HTMLImageElement).naturalWidth)).toBe(64);
  // The transcript can clip a thumbnail while its image is already loaded.
  // Bring the photo into view, then check that the sampled point is paintable.
  await photo.scrollIntoViewIfNeeded();
  const sample=await photo.evaluate(node=>{
    const bounds=node.getBoundingClientRect();
    return {x:bounds.x+bounds.width/2,y:bounds.y+bounds.height/2};
  });
  await expect.poll(()=>photo.evaluate((node,{x,y})=>document.elementFromPoint(x,y)===node,sample)).toBe(true);
  if(info.project.name==='pdf'){
    // Full Chromium opens an OS picker that Playwright cannot answer. Decline
    // sharing and verify the actual DOM fallback, including decoded photo pixels.
    await page.evaluate(()=>{
      Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{value:async()=>{
        throw new DOMException('Permission denied','NotAllowedError');
      }});
    });
  }
  const screenshot=page.getByRole('img',{name:'Screenshot captured before opening this report'});
  if(page.viewportSize()!.width>=820){
    await page.getByTestId('bug-report-button').click().then(()=>expect(screenshot).toBeVisible());
  }else{
    await page.getByTestId('chat-bar').getByRole('button',{name:'Menu',exact:true}).click();
    await page.getByRole('button',{name:'Report a bug',exact:true}).click().then(()=>expect(screenshot).toBeVisible());
  }
  const [red,green,blue]=await screenshot.evaluate(async(node,{x,y})=>{
    const image=node as HTMLImageElement;
    await image.decode();
    const canvas=document.createElement('canvas');
    canvas.width=canvas.height=1;
    const context=canvas.getContext('2d')!;
    const scale=image.naturalWidth/window.innerWidth;
    context.drawImage(image,Math.floor(x*scale),Math.floor(y*scale),1,1,0,0,1,1);
    return Array.from(context.getImageData(0,0,1,1).data);
  },sample);
  expect(red).toBeGreaterThan(200);
  expect(green).toBeLessThan(40);
  expect(blue).toBeGreaterThan(150);
  await page.screenshot({path:info.outputPath('report-with-chat-photo.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();

  await thumbnail.click();
  await expect(page.getByRole('heading',{name:'Photo',exact:true})).toBeVisible();
  const openedPhoto=page.getByAltText('sample.png').last();
  await expect.poll(()=>openedPhoto.evaluate(node=>(node as HTMLImageElement).naturalWidth)).toBe(64);
  await expect.poll(async()=>{
    const bounds=await openedPhoto.boundingBox();
    return !!bounds&&bounds.width>0&&bounds.width===bounds.height;
  }).toBe(true);
  const original=(await openedPhoto.boundingBox())!.width;
  await page.getByRole('button',{name:'Zoom in',exact:true}).click();
  await expect.poll(async()=>(await openedPhoto.boundingBox())!.width).toBeGreaterThan(original);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(thumbnail).toBeVisible();

  await page.getByRole('button',{name:'Play video',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Video',exact:true})).toBeVisible();
  const player=page.locator('video[aria-label="sample.webm"]');
  await expect(player).toBeVisible();
  await expect.poll(()=>player.evaluate(video=>(video as HTMLVideoElement).currentTime)).toBeGreaterThan(0);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(player).toHaveCount(0);
  const download=page.getByRole('link',{name:'Download notes.pdf',exact:true});
  await page.getByRole('button',{name:'notes.pdf',exact:true}).click().then(async()=>{
    await download.waitFor({state:'visible'});
    if(info.project.name!=='pdf')return;
    // Loading the iframe does not prove that Chromium painted the document.
    // Wait for the printed rule below the notes before the visual checkpoint.
    expect(await page.evaluate(()=>navigator.pdfViewerEnabled)).toBe(true);
    const viewer=page.locator('iframe[title="notes.pdf"]');
    await expect.poll(async()=>{
      const png=await viewer.screenshot({scale:'css'});
      return page.evaluate(async encoded=>{
        const image=new Image();
        image.src='data:image/png;base64,'+encoded;
        await image.decode();
        const canvas=document.createElement('canvas');
        canvas.width=image.width;canvas.height=image.height;
        const context=canvas.getContext('2d')!;
        context.drawImage(image,0,0);
        const pixels=context.getImageData(0,0,image.width,image.height).data;
        let count=0;
        for(let i=0;i<pixels.length;i+=4){
          if(Math.abs(pixels[i]-196)<12&&Math.abs(pixels[i+1]-49)<12&&Math.abs(pixels[i+2]-101)<12)count++;
        }
        return count;
      },png.toString('base64'));
    },{timeout:15000,message:'Printed rule below the PDF notes is visible'}).toBeGreaterThan(500);
  });
  await expect(page.getByRole('heading',{name:'notes.pdf',exact:true})).toBeVisible();
  const pdf=page.locator('iframe[title="notes.pdf"]');
  await expect(pdf).toHaveAttribute('src',/^blob:/);
  await expect(pdf).toBeInViewport({ratio:1});
  if(await page.evaluate(()=>navigator.pdfViewerEnabled===false)){
    await expect(page.getByText('Download this file to open it on your device.',{exact:true})).toBeInViewport({ratio:1});
  }
  await expect(download).toHaveAttribute('href',(await pdf.getAttribute('src'))!);
  const frameBox=(await pdf.boundingBox())!,linkBox=(await download.boundingBox())!;
  expect(linkBox.y+linkBox.height).toBeLessThanOrEqual(frameBox.y);
  await expect(download).toHaveAttribute('download','notes.pdf');
  await expect(download).toBeInViewport({ratio:1});
  const bytes=await download.evaluate(async link=>{
    const response=await fetch((link as HTMLAnchorElement).href);
    return Array.from(new Uint8Array(await response.arrayBuffer()));
  });
  expect(Buffer.from(bytes).equals(notes)).toBe(true);
  await page.screenshot({path:info.outputPath('chat-document.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByRole('textbox',{name:'Message',exact:true})).toBeVisible();
});

test('phone chat keeps Send in view while typing',async({page,request})=>{
  await page.setViewportSize({width:390,height:844});
  const me=await createUser(request,uniqueName('Phone sender'));
  await loginAs(page,me);
  await stubEmptyInbox(page);
  const room={id:'c'.repeat(64),members:{[me.id]:me.display_name,peer:'Ada'},title:''};
  const thread='/messenger/rooms/'+room.id;
  await page.route('**'+thread+'/info',route=>route.fulfill({json:room}));
  const now=Date.now();
  const items=[
    {room,id:'earlier',kind:'text',text:'Yesterday reply',stamp:now-86400000,sender:me.id,status:'read'},
    {room,id:'latest',kind:'text',text:'Today reply',stamp:now,sender:'peer'},
  ];
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>route.fulfill({json:{items,older:null,room}}));
  await page.route('**/messenger/acknowledge',route=>route.fulfill({json:{ok:true}}));
  await page.goto('/portal#chat='+room.id).then(()=>page.getByText('Today reply',{exact:true}).waitFor());
  const input=page.getByRole('textbox',{name:'Message',exact:true});
  const send=page.getByRole('button',{name:'Send',exact:true});
  const pinned=page.getByTestId('chat-pinned-day');
  const bar=page.getByTestId('chat-bar');
  const checkMessages=async()=>{
    await expect(pinned.getByRole('heading')).toHaveText('Yesterday');
    const header=(await bar.boundingBox())!;
    expect(Math.abs((await pinned.boundingBox())!.y-header.y-header.height)).toBeLessThan(2);
    let bottom=header.y+header.height;
    for(const text of ['Yesterday','Yesterday reply','Today','Today reply']){
      const row=(text==='Yesterday'?pinned:page.getByTestId('chat-transcript')).getByText(text,{exact:true});
      await expect(row).toBeInViewport({ratio:1});
      const box=(await row.boundingBox())!;
      expect(box.y).toBeGreaterThanOrEqual(bottom);
      bottom=box.y+box.height;
    }
  };
  await checkMessages();
  // Emulated phones don't reproduce iOS focus zoom. Check the font before tapping.
  await expect(input).toBeVisible();
  await expect(page.getByTestId('chat-layout')).toHaveCSS('touch-action','pan-x pan-y');
  expect(await input.evaluate(el=>parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(16);
  await input.click();
  await page.setViewportSize({width:390,height:390});
  await checkMessages();
  await input.fill('A draft long enough to scroll inside the message field. '.repeat(4));
  await expect(input).toBeFocused();
  await expect(input).toBeInViewport({ratio:1});
  await expect(send).toBeEnabled();
  await expect(send).toBeInViewport({ratio:1});
});

test('pasting a photo sends it immediately and keeps the message text',async({page,request})=>{
  const me=await createUser(request,uniqueName('Photo sender'));
  await loginAs(page,me);
  const room={id:'c'.repeat(64),members:{[me.id]:me.display_name,peer:'Ada'},title:''};
  const thread='/messenger/rooms/'+room.id;
  await page.route('**/messenger/inbox*',r=>r.fulfill({json:{items:[],older:null}}));
  await page.route('**'+thread+'/info',r=>r.fulfill({json:room}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),r=>r.fulfill({json:{items:[],older:null,room}}));
  let uploads=0;
  await page.route('**'+thread+'/attachments/**',async route=>{
    uploads++;
    expect(route.request().method()).toBe('PUT');
    expect(route.request().headers()['content-type']).toBe('image/png');
    expect(route.request().postDataBuffer()?.length).toBeGreaterThan(0);
    await route.fulfill({json:{sent:true}});
  });
  const message=page.getByRole('textbox',{name:'Message',exact:true});
  await page.goto('/portal#chat='+room.id).then(()=>expect(message).toBeEditable());
  await message.fill('My caption');
  await message.evaluate(input=>{
    const canvas=document.createElement('canvas');
    return new Promise<void>(resolve=>canvas.toBlob(blob=>{
      const clipboardData=new DataTransfer();
      clipboardData.items.add(new File([blob!],'clipboard.png',{type:'image/png'}));
      input.dispatchEvent(new ClipboardEvent('paste',{clipboardData,bubbles:true,cancelable:true}));
      resolve();
    }));
  });
  await expect.poll(()=>uploads).toBe(1);
  await expect(page.getByText('clipboard.png',{exact:true})).toHaveCount(0);
  await expect(message).toHaveValue('My caption');

  await message.evaluate(input=>{
    const clipboardData=new DataTransfer();
    clipboardData.items.add(new File([],'empty.png',{type:'image/png'}));
    input.dispatchEvent(new ClipboardEvent('paste',{clipboardData,bubbles:true,cancelable:true}));
  });
  await expect(page.getByText('This file is empty or could not be read. Attach it again.',{exact:true})).toBeVisible();
  await expect(page.getByText('empty.png',{exact:true})).toBeVisible();
  await expect(page.getByLabel('Photo attachment preview',{exact:true})).toHaveCount(0);
  await expect(page.getByTestId('chat-send-attachment')).toBeDisabled();
  await expect(page.getByRole('button',{name:'Remove',exact:true})).toBeEnabled();
  await expect(message).toHaveValue('My caption');
  await page.getByRole('button',{name:'Remove',exact:true}).click();
  await expect(page.getByText('empty.png',{exact:true})).toHaveCount(0);
  await expect(message).toHaveValue('My caption');
  expect(uploads).toBe(1);
});

test('a chat message sent offline survives navigation and is delivered once on reconnect',async({page,context,request})=>{
  await stubEmptyInbox(page);
  const account=await createUser(request,uniqueName('Offline sender'));
  await loginAs(page,account);
  const room={id:'e'.repeat(64),members:{[account.id]:account.display_name,peer:'Ada'},title:''};
  const path='/messenger/rooms/'+room.id;
  const nonces:string[]=[];
  const delivered:{id:string;sender:string;kind:string;text:string;stamp:number;room:typeof room}[]=[];
  await page.route('**'+path+'/info',route=>route.fulfill({json:room}));
  await page.route(new RegExp(path+'(?:[?].*)?$'),async route=>{
    if(route.request().method()==='POST'){
      const {nonce,text}=route.request().postDataJSON();
      expect(text).toBe('Saved for Ada');
      nonces.push(nonce);
      delivered.push({id:nonce,sender:account.id,room,kind:'text',text,stamp:Date.now()});
      await route.fulfill({json:{sent:true}});
    }else{
      const after=Number(new URL(route.request().url()).searchParams.get('after'));
      await route.fulfill({json:{room,items:delivered.filter(item=>item.stamp>after),older:null}});
    }
  });
  // Hold an unrelated startup request past reconnect. The catalog refresh
  // can still be in progress after its first outbox check has finished.
  let release!:()=>void,waiting=false;
  const held=new Promise<void>(resolve=>{release=resolve;});
  await page.route('**/auth/config',async route=>{
    waiting=true;
    await held;
    await route.fulfill({json:{}});
  },{times:1});
  const input=page.getByLabel('Message',{exact:true});
  try{
    await page.goto('/portal#chat='+room.id).then(()=>input.waitFor());
    await expect.poll(()=>waiting).toBe(true);
    await input.fill('Saved for Ada');
    await context.setOffline(true);
    await input.dispatchEvent('keydown',{key:'Enter',isComposing:true});
    await expect(input).toHaveValue('Saved for Ada');
    await input.press('Enter');
    await expect(input).toHaveValue('');
    await expect(page.getByText('Saved locally · waiting to sync',{exact:true})).toBeVisible();
    expect(nonces).toEqual([]);
    await page.getByTestId('chat-bar').getByRole('button',{name:'Ada',exact:true}).click();
    const options=page.getByRole('dialog');
    await expect(options.getByRole('heading',{name:'Participants',exact:true})).toBeInViewport({ratio:1});
    if(page.viewportSize()!.width>=820){
      // Wide conversations return through the chat bar instead of the dialog.
      await options.getByRole('button',{name:'Close dialog',exact:true}).click();
      await expect(options).toHaveCount(0);
    }
    await page.getByRole('button',{name:'Chats',exact:true}).click();
    await expect(page.getByTestId('toolbar-brand')).toBeVisible();
    await context.setOffline(false);
    await expect.poll(()=>nonces.length).toBe(1);
  }finally{release();}
  // Leaving the conversation now records the inbox in browser history.
  await expect(page).toHaveURL(/#chats$/);
  const newChat=page.getByRole('button',{name:'New chat',exact:true});
  await page.reload().then(()=>expect(newChat).toBeVisible());
  await page.goBack().then(()=>expect(page.getByText('Saved for Ada',{exact:true})).toBeInViewport({ratio:1}));
  await expect(page).toHaveURL('/portal#chat='+room.id);
  await expect(input).toBeVisible();
  await expect(page.getByText('Saved locally · waiting to sync',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Next page',exact:true})).toBeInViewport({ratio:1});
  expect(nonces).toHaveLength(1);
});

test('choosing a conversation for a shared photo reveals the draft after the messages load',async({page,request})=>{
  const user=await createUser(request,uniqueName('Photo sender'));
  await loginAs(page,user);
  await page.setViewportSize({width:390,height:844});
  const room={id:'f'.repeat(64),members:{[user.id]:'Photo sender',peer:'Photo recipient'},title:''};
  const thread='/messenger/rooms/'+room.id;
  // Crossing midnight hides the times on yesterday's messages and changes how many fit above the draft.
  const now=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
  await page.clock.setFixedTime(now);
  const items=Array.from({length:24},(_,index)=>({
    id:'00000000-0000-4000-8000-'+String(index).padStart(12,'0'),
    sender:user.id,room,kind:'text',text:'Earlier message '+index,stamp:now-24000+index,
  }));
  await page.route('**/messenger/inbox*',route=>{
    const first=!new URL(route.request().url()).searchParams.has('after');
    return route.fulfill({json:{items:first?[items[items.length-1]]:[],older:null}});
  });
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>{
    const first=!new URL(route.request().url()).searchParams.has('after');
    return route.fulfill({json:{items:first?items:[],room,older:null}});
  });

  await page.goto('/portal#chats').then(()=>page.getByRole('button',{name:/Photo recipient/}).waitFor());
  const key='/portal/share/00000000-0000-4000-8000-000000000099?at=1';
  await page.evaluate(async key=>{
    const form=new FormData();
    const png=Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ncZkAAAAASUVORK5CYII='),char=>char.charCodeAt(0));
    form.append('files',new File([png],'shared-photo.png',{type:'image/png'}));
    const cache=await caches.open('buildplay-incoming');
    await cache.put(key,new Response(form));
  },key);
  await page.goto('/portal?incoming='+encodeURIComponent(key)).then(()=>page.getByText('Choose a conversation for your shared items.',{exact:true}).waitFor());
  await expect(page.getByText('Choose a conversation for your shared items.',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:/Photo recipient/}).click();

  await expect(page.getByText('Earlier message 23',{exact:true})).toBeAttached();
  await expect(page.getByLabel('Photo attachment preview',{exact:true})).toBeInViewport();
  await expect(page.getByRole('button',{name:'Send to Photo recipient',exact:true})).toBeInViewport();
  await expect(page.getByTestId('chat-pinned-day').getByRole('heading')).toHaveText('Today');
});

test('the chat game picker fills with favorites first and paginates past duplicate suggestions',async({page,request})=>{
  const user=await createUser(request,uniqueName('Picker player'));
  const room={id:'a'.repeat(64),title:'',members:{[user.id]:user.display_name,other:'Friend'}};
  const thread='/messenger/rooms/'+room.id;
  const favorite=(n:number)=>({id:'favorite-'+n,name:'Favorite '+n,allowed_player_counts:[2]});
  const popular=(n:number)=>({id:'popular-'+n,name:'Weekly game '+n,allowed_player_counts:[2]});
  const requested:string[]=[];
  await loginAs(page,user);
  await page.route('**/messenger/inbox*',route=>route.fulfill({json:{items:[],older:null}}));
  await page.route('**'+thread+'/info',route=>route.fulfill({json:room}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>route.fulfill({json:{items:[],room,older:null}}));
  await page.route('**/v2/users/me/saved-games?*',route=>{
    const params=new URL(route.request().url()).searchParams;
    if(params.get('limit')!=='12'&&!params.has('cursor'))return route.fallback();
    requested.push('favorites:'+params.toString());
    return route.fulfill({json:params.has('cursor')
      ? {items:[favorite(2)],next_cursor:null}
      : {items:[favorite(1),{id:'solo',name:'Solo favorite',allowed_player_counts:[1]}],next_cursor:'favorite-tail'}});
  });
  await page.route('**/v2/games/popular?*',route=>{
    const params=new URL(route.request().url()).searchParams;
    requested.push('popular:'+params.toString());
    return route.fulfill({json:params.has('cursor')
      ? {items:[popular(10)],next_cursor:'unused-tail'}
      : {items:[favorite(1),...Array.from({length:9},(_,i)=>popular(i+1))],next_cursor:'popular-tail'}});
  });

  const friend=page.getByTestId('chat-bar').getByRole('button',{name:'Friend',exact:true});
  await page.goto('/portal#chat='+room.id).then(()=>expect(friend).toBeEnabled());
  await friend.click();
  const suggestions=page.getByRole('button',{name:/^(Favorite |Weekly game )/});
  // The search field mounts before the last cursor page arrives.
  await page.getByRole('button',{name:'Play',exact:true}).click()
    .then(()=>suggestions.nth(11).waitFor());
  const done=page.getByRole('button',{name:'Done',exact:true});
  await expect(done).toBeInViewport({ratio:1});
  await expect(suggestions).toHaveText([
    'Favorite 1','Favorite 2',...Array.from({length:10},(_,i)=>'Weekly game '+(i+1)),
  ]);
  await expect(page.getByRole('button',{name:'Solo favorite',exact:true})).toHaveCount(0);
  await expect(suggestions.first()).toBeInViewport({ratio:1});
  await expect(suggestions.nth(1)).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('game-picker-favorites.png')});
  // The picker has its own scroll area. Text assertions include offscreen rows.
  for(const suggestion of await suggestions.all()){
    await showFully(suggestion);
  }
  await expect(suggestions.last()).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('game-picker-last-page.png')});
  await showFully(done);
  await done.click();
  await expect(suggestions).toHaveCount(0);
  await expect(page.getByRole('textbox',{name:'Message',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('game-picker-closed.png')});
  expect(requested).toEqual([
    'favorites:limit=12','favorites:limit=11&cursor=favorite-tail',
    'popular:limit=10','popular:limit=1&cursor=popular-tail',
  ]);
});

test('random chat needs both players and keeps safety controls available',async({page,request})=>{
  const notify=await mockLiveChange(page,'chat');
  const owner=await createUser(request,'Player'),peer=await createUser(request,'Opponent');
  await loginAs(page,owner);
  await page.setViewportSize({width:375,height:740});
  const room={id:'f'.repeat(64),title:'',members:{[owner.id]:owner.display_name,[peer.id]:peer.display_name}};
  const thread='/messenger/rooms/'+room.id;
  let mine=false,theirs=false;
  const communication=()=>({allowed:mine&&theirs,peers:{[peer.id]:mine}});
  await page.route('**/messenger/inbox*',r=>r.fulfill({json:{items:[],older:null}}));
  await page.route('**'+thread+'/info',r=>r.fulfill({json:room}));
  await page.route('**'+thread+'/consent',r=>{
    const body=r.request().postDataJSON();
    expect(body.peer).toBe(peer.id);
    mine=body.allowed;
    return r.fulfill({json:communication()});
  });
  // The last call stays in the transcript when either player revokes chat.
  const previousCall={id:'past-call',sender:owner.id,room,kind:'audio',text:'',stamp:Date.now()-300000};
  await page.route(new RegExp(thread+'(?:[?].*)?$'),r=>r.fulfill({json:{
    items:mine&&theirs?[previousCall]:[],older:null,room,communication:communication(),
  }}));
  await page.goto('/portal#chat='+room.id).then(()=>page.getByRole('button',{name:'Allow chat',exact:true}).waitFor());
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  const composer=page.getByRole('textbox',{name:'Message'});
  await expect(button('Allow chat')).toBeInViewport();
  await expect(composer).toHaveCount(0);
  await expect(button('Audio call')).toHaveCount(0);
  await button('Conversation options').click();
  await expect(button('Report abuse')).toBeVisible();
  await expect(button('Block')).toBeVisible();
  await button('Close dialog').click();
  await button('Allow chat').click();
  await expect(page.getByText('Waiting for the other player')).toBeVisible();
  await expect(composer).toHaveCount(0);
  await expect(button('Turn off chat')).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('waiting-for-chat-consent.png')});
  theirs=true;
  await notify();
  await expect(composer).toBeInViewport();
  await expect(button('Video call')).toBeInViewport();
  await expect(button('Call again')).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('mutual-chat-call-history.png')});
  await button('Conversation options').click();
  await button('Turn off chat').click();
  await expect(page.getByRole('dialog').getByRole('button',{name:'Allow chat'})).toBeVisible();
  await button('Close dialog').click();
  await expect(composer).toHaveCount(0);
  await expect(page.getByText('Outgoing · Audio call',{exact:true})).toBeInViewport({ratio:1});
  await expect(button('Call again')).toHaveCount(0);
  await expect(button('Join call')).toHaveCount(0);
  await expect(button('Allow chat')).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('revoked-chat-call-history.png')});
});

for(const short of [false,true])test(short?'a short conversation fills its viewport from one earlier page':
  'scrolling up preloads one older chat page and keeps the same message in view',async({page,request})=>{
  await page.setViewportSize({width:390,height:680});
  const me=await createUser(request,uniqueName('History'));
  await loginAs(page,me);
  const room={id:'e'.repeat(64),members:{[me.id]:me.display_name,peer:'Ada'},title:''};
  const thread='/messenger/rooms/'+room.id;
  await page.route('**/messenger/inbox*',route=>route.fulfill({json:{items:[],older:null}}));
  await page.route('**'+thread+'/info',route=>route.fulfill({json:room}));
  const pages:string[]=[];
  const boundary=short?46:24;
  const now=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
  await page.clock.setFixedTime(now+60000);
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>{
    const params=new URL(route.request().url()).searchParams,before=params.get('before');
    if(before)pages.push(before);
    const start=before?boundary-24:boundary;
    const items=params.has('after')?[]:Array.from({length:before?24:48-start},(_,index)=>({
      id:String(start+index),text:'Entry '+(start+index),kind:'text',sender:me.id,room,stamp:now+start+index,
    }));
    return route.fulfill({json:{room,items,older:before?null:1}});
  });
  await page.goto('/portal#chat='+room.id).then(()=>page.getByTestId('chat-transcript').getByText('Entry 47',{exact:true}).waitFor());
  const transcript=page.getByTestId('chat-transcript');
  const entry=(index:number)=>transcript.getByText('Entry '+index,{exact:true});
  await expect(entry(47)).toBeInViewport();
  let readingOffset=0;
  if(!short){
    expect(pages).toEqual([]);
    await page.screenshot({path:test.info().outputPath('history-at-end.png')});
    readingOffset=await transcript.evaluate(node=>{node.scrollTop=80;return node.scrollHeight-node.scrollTop;});
  }
  await expect(entry(boundary-1)).toHaveCount(1);
  await expect(entry(short?47:26)).toBeInViewport();
  if(!short)await expect.poll(async()=>Math.abs(
    await transcript.evaluate(node=>node.scrollHeight-node.scrollTop)-readingOffset)).toBeLessThanOrEqual(1);
  await page.screenshot({path:test.info().outputPath(short?'history-filled.png':'history-prepended.png')});
  expect(pages).toEqual(['1']);
});
