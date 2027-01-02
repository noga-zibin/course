import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {test,expect,type Page} from '@playwright/test';
import copy from '../src/platform/ui-copy.json';
import {createUser,createUserWithFixedAvatar,loginAs,showFully,stubEmptyInbox,uniqueName,selectDrawerItem} from './helpers';

test.beforeEach(async({page},info)=>{
  page.setDefaultTimeout(10000);
  if(/^(group options|recover from unavailable contact import|call recipient limits|unavailable inbox and thread|personal agent in chat retries)/.test(info.title))return;
  // Intentional server errors may open the real diagnostic consent dialog.
  const decline=page.getByRole('button',{name:/Don.t send/,exact:true});
  await page.addLocatorHandler(decline,async()=>{await decline.click();});
});

async function declineDiagnostics(page:Page){
  // Capture the prompt separately. A background error can be in the
  // viewport while the consent sheet still covers the entire retry row.
  const decline=page.getByRole('button',{name:/^Don.t send$/});
  await expect(page.getByRole('button',{name:'Allow automatic reports',exact:true})).toBeInViewport({ratio:1});
  await expect(decline).toBeInViewport({ratio:1});
  const saved=page.waitForResponse(response=>new URL(response.url()).pathname==='/me/consents'
    &&response.request().method()==='PATCH');
  await decline.click();
  expect((await saved).ok()).toBeTruthy();
  await expect(decline).toBeHidden();
}

test.beforeEach(async({page,baseURL})=>{
  if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
  await stubEmptyInbox(page);
});

// The local lists append synchronously on intersection. Exercise the manual
// fallback with a late observer, then check real automatic paging separately.
async function delayContactBoundary(page:Page,label:string,after=''){
  await page.evaluate(({label,after})=>{
    const Observer=window.IntersectionObserver;
    window.IntersectionObserver=class extends Observer{
      constructor(callback:IntersectionObserverCallback,options?:IntersectionObserverInit){
        super((entries,observer)=>{
          const entry=entries.find(e=>e.isIntersecting&&e.target.textContent===label);
          if(!entry||(after&&!document.body.innerText.includes(after)))return callback(entries,observer);
          window.IntersectionObserver=Observer;
          (window as any).contactBoundary=label;
          // Don't let the observer supply a missing manual action.
          (window as any).deliverBoundary=()=>callback(entries,observer);
        },options);
      }
    };
  },{label,after});
}

test('contacts with no identifiers, paged results, filtering, selection and cancellation',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Contact picker')));
  await page.route('**/auth/config',route=>route.fulfill({json:{google_client_id:'fixture-client'}}));
  await page.addInitScript(()=>{
    (window as any).google={accounts:{oauth2:{hasGrantedAllScopes:()=>true,
      initTokenClient:({callback}:any)=>({requestAccessToken:()=>callback({access_token:'fixture'})})}}};
  });
  let empty=true;
  await page.route('https://people.googleapis.com/**',route=>{
    const last=new URL(route.request().url()).searchParams.has('pageToken');
    if(empty)return route.fulfill({json:{connections:[{names:[{displayName:'No address'}]}]}});
    if(last)return route.fulfill({json:{connections:[{phoneNumbers:[{canonicalForm:'+12125550199'}]}]}});
    return route.fulfill({json:{nextPageToken:'next',connections:Array.from({length:26},(_,i)=>({
      names:[{displayName:'Contact '+(i+1)}],emailAddresses:[{value:'user'+(i+1)+'@example.test'}],
    }))}});
  });
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  // The empty inbox can render before auth/config enables contact import.
  const importContacts=button('Import Google contacts');
  await page.goto('/portal#chats').then(()=>expect(importContacts).toBeEnabled());
  await expect(page.getByText(/^Importing saves contact names/)).toBeInViewport({ratio:1});
  await expect(importContacts).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('contact-import-ready.png')});
  await importContacts.click();
  await expect(page.getByText('No contacts with an email or phone number found.')).toBeVisible();
  await button('Cancel').click();
  empty=false;
  await delayContactBoundary(page,'Show more');
  await importContacts.click();
  await expect(button('Import all (27)')).toBeEnabled();
  await button('Clear selection').click();
  await button('Show more').scrollIntoViewIfNeeded();
  await page.waitForFunction(()=>(window as any).contactBoundary==='Show more');
  await expect(button('Show more')).toBeInViewport({ratio:1});
  await expect(page.getByRole('checkbox')).toHaveCount(25);
  await button('Show more').click();
  await expect(page.getByRole('checkbox')).toHaveCount(27);
  await page.evaluate(()=>(window as any).deliverBoundary());
  const laterContact=page.getByRole('checkbox',{name:/Contact 26/});
  await laterContact.click();
  await expect(laterContact).toBeChecked();
  await showFully(laterContact);
  await page.screenshot({path:info.outputPath('contact-next-page-selection.png')});
  const search=page.getByRole('textbox',{name:'Search contacts'});
  await search.fill('5550199');
  await expect(page.getByRole('checkbox')).toHaveCount(1);
  await page.getByRole('checkbox').click();
  await expect(page.getByRole('checkbox')).toBeChecked();
  await expect(button('Import selected (2)')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('contact-phone-selection.png')});
  await search.fill('user26@');
  await expect(page.getByRole('checkbox')).toBeChecked();
  await expect(laterContact).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('contact-email-selection.png')});
  await search.fill('nobody');
  // The scrollport must include the entire focus ring, even with no results.
  await expect(search).toBeFocused();
  await expect.poll(()=>search.evaluate(input=>{
    const bounds=input.getBoundingClientRect();
    const viewport=input.closest('[data-testid="portal-dialog-scroll"]')!.getBoundingClientRect();
    const style=getComputedStyle(input);
    const ring=Math.max(2,parseFloat(style.outlineWidth)+parseFloat(style.outlineOffset));
    return bounds.left-ring>=viewport.left && bounds.right+ring<=viewport.right;
  })).toBe(true);
  await expect(page.getByRole('checkbox')).toHaveCount(0);
  const noResults=page.getByText('No items found.',{exact:true});
  await expect(noResults).toBeInViewport({ratio:1});
  await expect(button('Import selected (2)')).toBeInViewport({ratio:1});
  await search.fill('');
  await expect(noResults).toHaveCount(0);
  await expect(button('Import selected (2)')).toBeEnabled();
  // Clearing the filter reset the limit. Scroll without pressing Show more.
  await button('Cancel').scrollIntoViewIfNeeded().then(()=>laterContact.waitFor());
  await expect(page.getByRole('checkbox')).toHaveCount(27);
  await expect(laterContact).toBeChecked();
  await button('Cancel').scrollIntoViewIfNeeded();
  await expect(button('Cancel')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('contact-cancel.png')});
  await button('Cancel').click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(button('Import Google contacts')).toBeEnabled();
});

async function openRoom(page:Page,account:any,group=false,now?:number){
  // Keep the hour-old greeting and both calls on the same local day.
  if(now===undefined){
    now=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
    await page.clock.setFixedTime(now);
  }
  await loginAs(page,account);
  const members={[account.id]:'Me',peer:'Ada',...(group?{other:'Leo'}:{})};
  const room={id:'a'.repeat(64),members,title:group?'Weekend friends':''};
  const thread='/messenger/rooms/'+room.id;
  const items=[
    {room,sender:'peer',id:'greeting',stamp:now-3600000,text:'Welcome! https://example.test/',kind:'text'},
    {room,sender:'peer',id:'call',stamp:now-500000,text:'',kind:'audio'},
    {room,sender:'peer',id:'current',stamp:now-30000,text:'',kind:'video'},
  ];
  // The inbox and transcript must agree, including after starting a call.
  await page.route('**/messenger/inbox*',route=>route.fulfill({json:{items:items.slice(-1),older:null}}));
  await page.route('**'+thread+'/info',route=>route.fulfill({json:room}));
  await page.route('**/messenger/acknowledge',route=>route.fulfill({json:{ok:true}}));
  const stamp=now;
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>{
    if(route.request().method()==='POST'){
      const {nonce,kind,text}=route.request().postDataJSON();
      items.push({room,sender:account.id,id:nonce,stamp,text,kind});
      return route.fulfill({json:{sent:true}});
    }
    return route.fulfill({json:{items,room,older:null}});
  });
  await page.goto('/portal#chat='+room.id).then(async()=>{
    // The gallery checkpoints each awaited assertion. Require both panes
    // together so a slow inbox cannot leave an intermediate empty capture.
    await Promise.all([
      expect(page.getByTestId('chat-transcript')).toContainText(items[0].text),
      page.viewportSize()!.width>=820
        ?expect(page.getByText(group?'Ada: Video call':'Video call',{exact:true})).toBeInViewport({ratio:1})
        :undefined,
    ]);
  });
  await expect(page.getByText('Join call',{exact:true})).toBeVisible();
}

test('group options, participant controls and report outcomes',async({page,request},info)=>{
  let reports=0;
  await page.route('**/users/me/safety-reports',route=>route.fulfill({status:++reports===1?400:200,json:{}}));
  await openRoom(page,await createUser(request,uniqueName('Group member')),true);
  await page.getByTestId('chat-bar').getByRole('button',{name:'Weekend friends'}).click();
  await expect(page.getByText('Participants',{exact:true})).toBeVisible();
  const saveName=page.getByRole('button',{name:'Save group name',exact:true});
  await expect(saveName).toBeDisabled();
  await page.getByRole('textbox',{name:'Group name'}).fill('Weekend chat');
  await expect(saveName).toBeEnabled();
  await expect(saveName).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('group-name-draft.png')});
  await page.getByRole('button',{name:'Report abuse'}).first().click();
  await page.getByRole('button',{name:'Harassment',exact:true}).click()
    .then(()=>page.getByRole('dialog',{name:'Send automatic error reports?',exact:true}).waitFor());
  await page.screenshot({path:info.outputPath('report-diagnostics.png')});
  await declineDiagnostics(page);
  await expect(page.getByText('Report could not be sent. Please email support.')).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Other',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('report-failed.png')});
  await page.getByRole('button',{name:'Other',exact:true}).click();
  await expect(page.getByText('Report queued for review.')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('report-queued.png')});
});

for(const mode of ['Audio','Video']){
  test(mode+' call controls with synthetic media and no remote participants',async({page,request})=>{
    await page.addInitScript(()=>{
      const canvas=document.createElement('canvas');
      const ctx=canvas.getContext('2d')!;
      const draw=()=>{
        ctx.fillStyle='#1b726d';ctx.fillRect(0,0,300,150);
        ctx.fillStyle='white';ctx.font='20px sans-serif';ctx.fillText('Camera fixture',80,80);
      };
      Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{
        getUserMedia:async({video}:{video:boolean})=>{
          const stream=new AudioContext().createMediaStreamDestination().stream;
          if(video){
            const track=canvas.captureStream(5).getVideoTracks()[0];
            stream.addTrack(track);
            // Keep painting until playback actually starts in the attached video.
            const ticker=setInterval(()=>track.readyState==='ended'?clearInterval(ticker):draw(),150);
            draw();
          }
          return stream;
        },
      }});
    });
    await page.route('**/messenger/rooms/*/calls/**',route=>route.fulfill({json:{peers:[],iceServers:[],events:[]}}));
    await openRoom(page,await createUser(request,uniqueName('Caller')));
    const button=(name:string)=>page.getByRole('button',{name,exact:true});
    const preview=page.locator('video').first();
    const cameraIsPainted=()=>preview.evaluate(node=>{
      const video=node as HTMLVideoElement;
      const track=(video.srcObject as MediaStream|null)?.getVideoTracks()[0];
      if(!track||video.readyState<2)return null;
      const canvas=document.createElement('canvas');
      canvas.width=canvas.height=1;
      const context=canvas.getContext('2d')!;
      context.drawImage(video,0,0,1,1);
      const painted=context.getImageData(0,0,1,1).data[1]>50;
      return painted===track.enabled?painted:null;
    });
    // Opening and switching presentation remount the video element.
    // Let the new element receive a frame before the visual checkpoint.
    const waitForCamera=async()=>{
      if(mode==='Video')await expect.poll(cameraIsPainted).toBe(true);
    };
    await button(mode+' call').click().then(waitForCamera);
    await expect(page.getByText('Waiting for others to join…',{exact:true})).toBeVisible();
    const controls=page.getByTestId('call-controls');
    const labels=['End call','Mute',...(mode==='Video'?['Camera off']:[]),'Play a game','Minimize'];
    await expect(controls.getByRole('button')).toHaveText(labels);
    await expect(controls).toBeInViewport({ratio:1});
    await expect(button('Play a game')).toBeDisabled();
    if(mode==='Video'){
      await expect(preview).toHaveJSProperty('videoWidth',300).then(()=>expect.poll(cameraIsPainted).toBe(true));
      await expect(preview).toBeInViewport();
    }
    await button('Mute').click();
    await expect(button('Unmute')).toBeEnabled();
    if(mode==='Video'){
      // The track can change before the browser paints the next frame.
      await button('Camera off').click().then(()=>expect.poll(cameraIsPainted).toBe(false));
      await expect(button('Camera on')).toBeEnabled();
      await button('Camera on').click().then(()=>expect.poll(cameraIsPainted).toBe(true));
    }
    const tile=page.getByTestId('call-tile');
    await button('Minimize').click().then(async()=>{
      await tile.waitFor({state:'visible'});
      await waitForCamera();
      const previewRow=page.getByRole('button').filter({hasText:'Ada'}).filter({hasText:mode+' call'});
      await Promise.all([
        expect(page.getByText('Outgoing · '+mode+' call',{exact:true})).toBeInViewport({ratio:1}),
        page.viewportSize()!.width>=820
          ?expect(previewRow.getByLabel('Sent',{exact:true})).toBeInViewport({ratio:1,timeout:15000})
          :undefined,
      ]);
    });
    const day=page.getByTestId('chat-pinned-day');
    await expect(day).toBeInViewport({ratio:1});
    const pinned=(await day.boundingBox())!;
    expect((await tile.boundingBox())!.y).toBeGreaterThanOrEqual(pinned.y+pinned.height);
    await expect(controls).toBeInViewport({ratio:1});
    await expect(tile).toBeInViewport({ratio:1});
    await expect(tile.getByText('You',{exact:true})).toBeVisible();
    if(page.viewportSize()!.width>=820){
      const bar=(await page.getByTestId('chat-bar').boundingBox())!;
      const box=(await tile.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(bar.x);
      expect(box.y).toBeGreaterThanOrEqual(bar.y+bar.height);
    }
    await button('Expand').click().then(async()=>{
      await tile.waitFor({state:'detached'});
      await waitForCamera();
    });
    await button('Unmute').click();
    await button('End call').click();
    await expect(button('End call')).toHaveCount(0);
  });
}

test('call recipient limits, blocked users and retrying saved contacts',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Call organizer')));
  let attempts=0,release!:()=>void;
  const loading=new Promise<void>(resolve=>{release=resolve;});
  await page.route("**/storage/capabilities",route=>route.fulfill({json:{saved_contacts:true}}));
  await page.route('**/messenger/people',route=>route.fulfill({json:[
    ...Array.from({length:8},(_,i)=>({name:'Friend '+(i+1),is_friend:true,id:'f'+i})),
    {name:'Blocked player',blocked:true,id:'blocked'},
  ]}));
  await page.route('**/messenger/contacts/refresh',async route=>{
    if(++attempts===1){
      await loading;
      return route.fulfill({status:400,json:{detail:'Contacts temporarily unavailable'}});
    }
    return route.fulfill({json:{matches:[],next:null,contacts:Array.from({length:51},(_,i)=>({
      name:'Invitee '+(i+1),identifiers:['invitee'+i+'@example.test'],
    }))}});
  });
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  await page.goto('/portal#calls').then(()=>expect(button('New call')).toBeEnabled());
  await expect(page.getByText('No recent calls',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('empty-call-history.png')});
  try{
    await button('New call').click().then(()=>button('Unblock').waitFor());
    await expect(button('Select')).toHaveCount(8);
    await expect(button('Audio call')).toBeDisabled();
    await expect(button('Video call')).toBeDisabled();
    await expect(page.getByText('Loading saved contacts…',{exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('saved-contacts-loading.png')});
  }finally{release();}
  await declineDiagnostics(page);
  await expect(page.getByText('Could not load saved contacts.')).toBeInViewport({ratio:1});
  await expect(button('Retry')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('saved-contacts-retry.png')});
  await delayContactBoundary(page,'More contacts','Invitee 13');
  await button('Retry').click();
  await expect(page.getByText('0 on BuildPlay · 51 to invite')).toBeVisible();
  for(let i=0;i<8;i++){
    await button('Select').first().click();
  }
  const limit=page.getByText('Choose up to seven other players.');
  await expect(limit).toBeVisible();
  await limit.scrollIntoViewIfNeeded();
  await expect(limit).toBeInViewport({ratio:1});
  await expect(button('Audio call')).toBeDisabled();
  await expect(button('Video call')).toBeDisabled();
  // Centering the eighth recipient can scroll the warning out of view.
  await expect(button('Audio call')).toBeInViewport({ratio:1});
  await expect(button('Video call')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('recipient-limit-warning.png')});
  // Leave room for the focus ring below the eighth recipient.
  await showFully(button('Remove').last());
  await expect(button('Remove').last()).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('recipient-limit.png')});
  await button('Remove').first().click();
  await expect(button('Audio call')).toBeEnabled();
  await expect(button('Video call')).toBeEnabled();
  await expect(limit).toHaveCount(0);
  // Short desktop viewports can still be scrolled down to the eighth row.
  await button('Audio call').scrollIntoViewIfNeeded();
  await expect(button('Audio call')).toBeInViewport({ratio:1});
  await expect(button('Video call')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('calls-enabled.png')});
  await showFully(button('Unblock'));
  await expect(button('Unblock')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('blocked-recipient.png')});
  // First let the real observer extend the list, then exercise the button
  // on the next page before its observer can move the action again.
  const nextInvitee=page.getByText('Invitee 13',{exact:true});
  const boundary=page.getByText('Invitee 12',{exact:true});
  await boundary.scrollIntoViewIfNeeded().then(()=>showFully(nextInvitee));
  await expect(nextInvitee).toBeVisible();
  await expect(boundary).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('automatic-contact-page.png')});
  await button('More contacts').scrollIntoViewIfNeeded();
  await page.waitForFunction(()=>(window as any).contactBoundary==='More contacts');
  await expect(button('More contacts')).toBeInViewport({ratio:1});
  await expect(page.getByText('Invitee 51',{exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('manual-contact-page.png')});
  await button('More contacts').click();
  const lastContact=page.getByText('Invitee 51',{exact:true});
  await expect(lastContact).toBeVisible();
  await page.evaluate(()=>(window as any).deliverBoundary());
  await lastContact.scrollIntoViewIfNeeded();
  await expect(lastContact).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('last-saved-contact.png')});
  const search=page.getByLabel('Search people',{exact:true});
  await search.fill('Invitee 51');
  await expect(page.getByText('0 on BuildPlay · 1 to invite',{exact:true})).toBeVisible();
  await expect(lastContact).toBeVisible();
  await expect(button('Invite')).toHaveCount(1);
});

// Hold the network page so the manual action joins a real prefetch instead
// of racing the disappearance of the button on short histories.
function historyPage(){
  let release!:()=>void;
  const ready=new Promise<void>(resolve=>{release=resolve;});
  let requests=0;
  return {
    read(){requests++;return ready;},
    async open(page:Page,label:string,pendingPath:string){
      const more=page.getByRole('button',{name:label,exact:true});
      try{
        await more.scrollIntoViewIfNeeded();
        await expect.poll(()=>requests).toBe(1);
        await expect(more).toBeInViewport({ratio:1});
        await more.click();
        // The gallery can group the busy button with its idle state.
        // Keep the request held until the manual action's spinner is captured.
        await expect(more).toBeDisabled();
        await expect(more).toHaveAttribute('aria-busy','true');
        await expect(more.getByTestId('loading-spinner')).toBeInViewport({ratio:1});
        await page.screenshot({path:pendingPath});
      }finally{release();}
      await expect(more).toHaveCount(0);
      expect(requests).toBe(1);
    },
  };
}

test('earlier conversation history, emoji and attachment viewers including recoverable errors',async({page,request},info)=>{
  const user=await createUser(request,uniqueName('Attachment viewer'));
  await loginAs(page,user);
  const room={id:'c'.repeat(64),members:{[user.id]:'Sam',peer:'Ada'},title:''};
  const thread='/messenger/rooms/'+room.id;
  const files=['notes.txt','download.bin','tone.wav','unavailable.txt'];
  const now=Date.now();
  const items=files.map((text,i)=>({room,id:'file'+i,sender:'peer',kind:'file',text,stamp:now-5000+i}));
  await page.route('**'+thread+'/info',r=>r.fulfill({json:room}));
  await page.route('**/messenger/acknowledge',r=>r.fulfill({json:{ok:true}}));
  const history=historyPage();
  await page.route(new RegExp(thread+'(?:[?].*)?$'),async route=>{
    const before=route.request().url().includes('before=');
    if(before)await history.read();
    return route.fulfill({json:{items:before?[{room,id:'earlier',sender:'peer',kind:'match',text:'invite',game_name:'Tic-tac-toe',
      stamp:now-86400000,match_event:'invited'}]:items,room,older:before?null:1}});
  });
  let retry=false;
  let releaseText!:()=>void;
  let textReady:Promise<void>;
  await page.route('**'+thread+'/attachments/**',async route=>{
    const url=route.request().url();
    if(url.endsWith('file3')&&!retry){
      retry=true;
      return route.fulfill({status:404});
    }
    if(url.endsWith('file1'))return route.fulfill({contentType:'application/octet-stream',body:'binary'});
    if(url.endsWith('file2'))return route.fulfill({contentType:'audio/wav',body:'deliberately invalid sample'});
    await textReady;
    return route.fulfill({contentType:'text/plain',body:'Example attachment text'});
  });
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  await page.goto('/portal#chat='+room.id).then(()=>button('Earlier messages').waitFor());
  await history.open(page,'Earlier messages',info.outputPath('earlier-messages-pending.png'));
  await expect(page.getByText('Game invitation',{exact:true})).toBeVisible();
  await expect(page.getByText('Game invitation',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('earlier-messages-loaded.png')});
  await button('Emoji').click();
  await expect(button('🐶')).toBeVisible();
  await expect(button('🐶')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('history-emoji.png')});
  await button('Emoji').click();
  for(const file of files){
    textReady=new Promise<void>(resolve=>{releaseText=resolve;});
    try{
      await button(file).click();
      if(file==='unavailable.txt'){
        await expect(page.getByText('Attachment unavailable')).toBeVisible();
        await expect(button('Retry attachment')).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath('attachment-unavailable.png')});
        await button('Retry attachment').click();
      }
      if(file.endsWith('.txt')){
        await expect(page.getByText('Loading attachment…',{exact:true})).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath(`attachment-loading-${file}.png`)});
      }
    }finally{releaseText();}
    if(file.endsWith('.txt')){
      await expect(page.getByText('Example attachment text')).toBeVisible();
    }else if(file.endsWith('.bin')){
      await expect(page.getByText('Download this file to open it on your device.')).toBeVisible();
    }else{
      await expect(page.getByText('This audio could not be played.')).toBeVisible();
    }
    // These short viewer messages can all match the loading screen in the gallery.
    await expect(page.getByRole('link',{name:'Download '+file,exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`attachment-result-${file}.png`)});
    await button('Close dialog').click();
  }
});

test('older group calls, participants and muting an unread room from the inbox',async({page,request},info)=>{
  const user=await createUser(request,uniqueName('Group organizer'));
  await loginAs(page,user);
  const group={id:'b'.repeat(64),title:'Friday club',members:{[user.id]:'Sam',peer:'Ada',second:'Leo'}};
  const older={id:'d'.repeat(64),title:'Book club',members:{...group.members,third:'Jo'}};
  const now=Date.now();
  const muted=new Set([older.id]);
  const summary=(room:string)=>({room,muted:muted.has(room),unread:2});
  for(const room of [group,older]){
    await page.route('**/messenger/rooms/'+room.id+'/mute?*',route=>{
      expect(route.request().method()).toBe('PUT');
      const value=new URL(route.request().url()).searchParams.get('muted');
      expect(value).toBe(String(room===group));
      if(value==='true')muted.add(room.id);
      else muted.delete(room.id);
      return route.fulfill({json:summary(room.id)});
    });
  }
  const calls=historyPage(),conversations=historyPage();
  await page.route('**/messenger/inbox*',async route=>{
    const before=route.request().url().includes('before=');
    if(before)await (new URL(route.request().url()).searchParams.has('summary_after')?conversations:calls).read();
    const room=before?older:group;
    return route.fulfill({json:{
      items:[{sender:'peer',id:before?'last':'first',stamp:now-(before?86400000:300000),
        room,kind:before?'audio':'video',text:''}],
      older:before?null:2,summaries:{cursor:1,rooms:{[room.id]:summary(room.id)}},
    }});
  });
  await page.route('**/messenger/acknowledge',route=>route.fulfill({json:{ok:true}}));
  await page.route('**/messenger/call-history',route=>route.fulfill({json:{
    calls:route.request().postDataJSON().calls.map(()=>({outcome:'answered',duration_ms:69000})),
  }}));
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  await page.goto('/portal#calls').then(()=>button('Earlier activity').waitFor());
  await calls.open(page,'Earlier activity',info.outputPath('earlier-activity-pending.png'));
  await expect(button('Call info for Book club')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('older-group-call.png')});
  await button('Call info for Friday club').click();
  // The tablet call detail can look like the list at gallery thumbnail size.
  await expect(page.getByText('Answered',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText(/Duration.*01:09/)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('group-call-info.png')});
  await button('Profile').click();
  const dialog=page.getByRole('dialog').last();
  await expect(dialog.getByText('Ada',{exact:true})).toBeVisible();
  await expect(dialog.getByText('Leo',{exact:true})).toBeVisible();
  await page.goto('/portal#chats').then(()=>button('Earlier conversations').waitFor());
  await conversations.open(page,'Earlier conversations',info.outputPath('earlier-conversations-pending.png'));
  await expect(page.getByText('Book club',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('older-conversations.png')});
  for(const [title,action] of [['Friday club','Mute chat'],['Book club','Unmute chat']]){
    const change=action==='Mute chat'?'mute':'unmute';
    await page.getByText(title,{exact:true}).click({delay:800});
    await expect(button(action)).toBeVisible();
    await page.screenshot({path:info.outputPath(`${change}-choice.png`)});
    await button(action).click();
    await expect(dialog).toHaveCount(0);
    const row=page.getByRole('button').filter({has:page.getByText(title,{exact:true})});
    await expect(row.getByLabel('2 unread messages',{exact:true})).toBeVisible();
    await expect(row.getByLabel('Muted',{exact:true})).toHaveCount(action==='Mute chat'?1:0);
    await page.screenshot({path:info.outputPath(`${change}-unread-row.png`)});
    await page.getByText(title,{exact:true}).click({delay:800});
    await expect(button(action==='Mute chat'?'Unmute chat':'Mute chat')).toBeVisible();
    await page.screenshot({path:info.outputPath(`${change}-reverse-choice.png`)});
    await button('Close dialog').click();
  }
});

test('mixed script group, long name and typed reply in right-to-left mode',async({page,request},info)=>{
  const user=await createUserWithFixedAvatar(request,'Sam Rivera');
  await loginAs(page,user);
  const now=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
  await page.clock.setFixedTime(now);
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  const account=page.getByRole('dialog',{name:'Account menu'});
  const night=account.getByRole('button',{name:/Theme:.*Game Night/});
  await night.click().then(()=>expect(night).toHaveAttribute('aria-pressed','true'));
  await account.getByTestId('login-language').click();
  await account.getByRole('button',{name:/Arabic · العربية$/}).click().then(()=>
    expect(page.locator('html')).toHaveAttribute('dir','rtl'));
  await page.keyboard.press('Escape');
  const room={id:'e'.repeat(64),title:'أصدقاء في نيويورك — Friday afternoon conversation',
    members:{[user.id]:'Sam',peer:'آدم',third:'Noa'}};
  const item={id:'welcome',sender:'peer',room,stamp:now-60000,kind:'text',text:'مرحباً — 8 PM?'};
  const thread='/messenger/rooms/'+room.id;
  await page.route('**/messenger/inbox*',r=>r.fulfill({json:{items:[item],older:null}}));
  await page.route('**'+thread+'/info',r=>r.fulfill({json:room}));
  await page.route('**/messenger/acknowledge',r=>r.fulfill({json:{ok:true}}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),r=>r.fulfill({json:{room,older:null,items:[item]}}));
  await page.goto('/portal#chat='+room.id).then(async()=>{
    await expect(page.getByTestId('chat-transcript')).toContainText(item.text);
    if(page.viewportSize()!.width>=820){
      await expect(page.getByText(room.members.peer+': '+item.text,{exact:true})).toBeInViewport({ratio:1});
    }
  });
  await expect(page.locator('html')).toHaveAttribute('dir','rtl');
  const input=page.getByTestId('chat-layout').getByRole('textbox').last();
  await input.fill('نعم — 8 PM');
  await expect(input).toHaveValue('نعم — 8 PM');
  await expect(input).toBeInViewport({ratio:1});
  const send=page.getByRole('button',{name:copy.Send.ar,exact:true});
  await expect(send).toBeEnabled();
  await expect(send).toBeInViewport({ratio:1});
  // The text and enabled Send cover too little area to stand out at gallery scale.
  await page.screenshot({path:info.outputPath('rtl-typed-reply.png')});
  const bar=page.getByTestId('chat-bar');
  for(const name of [room.title,copy['Audio call'].ar,copy['Video call'].ar]){
    await expect(bar.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
  }
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width+1);
});

test('recover from unavailable contact import, failed recipient list and unknown friend code',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Contact recovery')));
  await page.route('**/auth/config',route=>route.fulfill({json:{google_client_id:'fixture-client'}}));
  await page.route('https://accounts.google.com/**',route=>route.abort());
  let retry=false;
  await page.route('**/messenger/people',route=>retry
    ?route.fulfill({json:[{id:'f1',name:'Sam Example',is_friend:true}]})
    :route.fulfill({status:400,json:{detail:'People unavailable'}}));
  await page.route('**/friends/unknown',route=>route.fulfill({status:404,json:{detail:'Unknown friend code'}}));
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  const failure=page.getByText('Could not load contact import.');
  await page.goto('/portal#chats').then(()=>expect(failure).toBeVisible());
  await expect(button('Import Google contacts')).toBeDisabled();
  await expect(button('Retry')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('contact-import-unavailable.png')});
  await page.evaluate(()=>{(window as any).google={accounts:{oauth2:{}}};});
  await button('Retry').click();
  await expect(failure).toBeHidden();
  await expect(button('Import Google contacts')).toBeEnabled();
  await page.screenshot({path:info.outputPath('contact-import-recovered.png')});
  await button('New chat').click()
    .then(()=>page.getByRole('dialog',{name:'Send automatic error reports?',exact:true}).waitFor());
  await declineDiagnostics(page);
  await expect(page.getByText('People unavailable')).toBeInViewport({ratio:1});
  await expect(button('Retry')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('people-unavailable.png')});
  retry=true;
  await button('Retry').click();
  await expect(page.getByText('Sam Example')).toBeVisible();
  await page.screenshot({path:info.outputPath('retry-people.png')});
  await page.getByLabel('Friend’s user code').fill('unknown')
    .then(()=>expect(page.getByText('Unknown friend code')).toBeVisible());
  await page.screenshot({path:info.outputPath('unknown-code.png')});
  await page.getByLabel('Friend’s user code').fill('');
  await expect(page.getByText('Unknown friend code')).toBeHidden();
  await page.screenshot({path:info.outputPath('cleared-code.png')});
});

for(const event of ['audio','video']){
  test('incoming '+event+' invitation, caller identity and decline',async({page,request})=>{
    const user=await createUser(request,uniqueName('Incoming call'));
    await loginAs(page,user);
    const room='a'.repeat(64),message='82e1b5c1-bc34-4021-bfba-b04e24968292';
    const url='/portal#chat='+room+'&sender=peer&message='+message+'&call='+event;
    const items=[{id:'incoming',event,title:'Incoming call',body:'Ada',url,created_at:new Date().toISOString(),read_at:null}];
    await page.route('**/users/me/notifications?*',route=>route.fulfill({json:{items,next_cursor:null,unread_count:1}}));
    await page.route('**/users/me/notifications/incoming/read',route=>route.fulfill({json:{ok:true}}));
    await page.route('**/messenger/acknowledge',route=>route.fulfill({json:{ok:true}}));
    const path='/messenger/rooms/'+room+'/calls/'+message;
    await page.route('**'+path+'/invitation',route=>route.fulfill({json:{ringing:true,members:{[user.id]:'Sam',peer:'Ada'}}}));
    await page.route('**'+path+'/decline',route=>route.fulfill({json:{ok:true}}));
    const dialog=page.getByRole('dialog').filter({hasText:'Incoming '+event+' call'});
    // An early inbox capture can deduplicate the identical post-decline view.
    await page.goto('/portal#chats').then(()=>expect(dialog).toBeVisible());
    await expect(dialog.getByText('Ada',{exact:true})).toBeVisible();
    await expect(dialog.getByRole('button',{name:'Accept call'})).toBeEnabled();
    await expect(dialog.getByRole('button',{name:'Accept call'})).toBeInViewport({ratio:1});
    await expect(dialog.getByRole('button',{name:'Decline call'})).toBeInViewport({ratio:1});
    const declined=page.waitForRequest(req=>req.method()==='POST'&&req.url().endsWith(path+'/decline'));
    await dialog.getByRole('button',{name:'Decline call'}).click();
    await declined;
    await expect(dialog).toBeHidden();
    await expect(page.getByText('Incoming '+event+' call',{exact:true})).toHaveCount(0);
    await expect(page.getByRole('button',{name:'New chat',exact:true})).toBeInViewport({ratio:1});
  });
}

test('call WebView displays local and remote cameras, compact locations and departure',async({page})=>{
  // Substitute only the native transport and media streams. The page and
  // bridge handlers are the exact files loaded by the native call overlay.
  await page.addInitScript(()=>{
    const w=window as any;
    w.ReactNativeWebView={postMessage(raw:string){
      const message=JSON.parse(raw);
      if(message.type==='ready')w.mediaReady=true;
      if(message.type==='request')w.buildPlayMedia({type:'result',id:message.id,value:{ok:true}});
    }};
  });
  // An empty WebView is transparent over the native call tiles. Do not
  // capture the browser's white backing page as a standalone call screen.
  const response=await page.goto('/static/call-media.html');
  expect(response?.ok()).toBe(true);
  await page.waitForFunction(()=>(window as any).mediaReady);
  const startCameras=()=>page.evaluate(()=>{
    const w=window as any;
    function camera(color:string){
      const canvas=document.createElement('canvas');
      canvas.width=320;canvas.height=240;
      const ctx=canvas.getContext('2d')!;
      const stream=canvas.captureStream(10);
      const draw=()=>{
        ctx.fillStyle=color;ctx.fillRect(0,0,320,240);
        ctx.fillStyle='#ffffff';ctx.beginPath();ctx.arc(160,120,27,0,2*Math.PI);ctx.fill();
      };
      draw();const timer=setInterval(draw,100);
      stream.getTracks()[0].addEventListener('ended',()=>clearInterval(timer));
      return stream;
    }
    const local=camera('#38796f'),peer=camera('#6a58a4');
    w.BuildPlayCall.start=({changed,request,ended}:any)=>{
      changed({account:local,peer});
      void request('GET','status');
      w.leave=()=>changed({account:local});
      return {camera:(enabled:boolean)=>{local.getVideoTracks()[0].enabled=enabled;},
        mute:(value:boolean)=>{w.muted=value;},close:()=>{
          changed({});[local,peer].forEach(s=>s.getTracks().forEach(t=>t.stop()));ended();
        }};
    };
    w.buildPlayMedia({type:'start',me:'account',members:{peer:'Ada'}});
  });
  const frames=(local:'live'|'off',peer:boolean)=>page.waitForFunction(({local,peer})=>{
    const videos=document.querySelectorAll<HTMLVideoElement>('article video');
    if(videos.length!==(peer?2:1))return false;
    const ctx=document.createElement('canvas').getContext('2d')!;
    return Array.from(videos).every((video,index)=>{
      if(video.readyState<2)return false;
      ctx.drawImage(video,10,10,1,1,0,0,1,1);
      const [r,g,b]=ctx.getImageData(0,0,1,1).data;
      if(index===1)return b>130 && b>r && b>g;
      return local==='off'?Math.max(r,g,b)<25:g>90 && b>80 && r<90;
    });
  },{local,peer},{timeout:5000});
  await startCameras();
  await frames('live',true);
  for(const tile of ['You','Ada']){
    const card=page.locator('article').filter({hasText:tile});
    await expect(card.locator('video')).toHaveJSProperty('videoWidth',320);
    await expect(card).toBeInViewport({ratio:1});
  }
  await page.evaluate(()=>{
    const send=(window as any).buildPlayMedia;
    send({type:'layout',compact:true,positions:{account:{x:20,y:20},peer:{x:150,y:20}}});
    send({type:'mute',value:true});send({type:'camera',value:false});
  });
  await frames('off',true);
  await expect(page.locator('main.compact article').last()).toHaveCSS('left','150px');
  await expect(page.getByText('Ada')).toBeVisible();
  await page.evaluate(()=>{
    const w=window as any;
    w.buildPlayMedia({type:'camera',value:true});
    w.buildPlayMedia({type:'layout',compact:false,positions:{}});
    w.leave();
  });
  await frames('live',false);
  await expect(page.locator('article')).toHaveCount(1);
  await expect(page.getByText('You')).toBeInViewport();
  // Current native shells position the video beneath their own profile
  // overlay. Check it separately from the fallback text-label layout above.
  await page.evaluate(()=>(window as any).buildPlayMedia({type:'layout',compact:true,
    nativeLabels:true,positions:{account:{x:24,y:40,width:110,height:94}}}));
  await frames('live',false);
  const tile=page.locator('article');
  await expect.poll(()=>tile.boundingBox()).toEqual({x:24,y:40,width:110,height:94});
  await expect(tile.locator('b')).toBeHidden();
  // The native shell removes this transparent WebView on hangup. Check
  // teardown synchronously before disposing of the corresponding tab.
  const remaining=await page.evaluate(()=>{
    (window as any).buildPlayMedia({type:'close'});
    return document.querySelectorAll('article').length;
  });
  expect(remaining).toBe(0);
  await page.close();
});

test('unavailable inbox and thread recover without announcing an empty conversation',async({page,request},info)=>{
  const user=await createUser(request,'Chat viewer');
  await loginAs(page,user);
  const now=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
  await page.clock.setFixedTime(now);
  const room={id:'c'.repeat(64),title:'',members:{[user.id]:'Sam',peer:'Ada'}};
  const item={room,sender:'peer',id:'hello',stamp:now-300000,text:'See you Saturday',kind:'text'};
  let inboxReady=false,roomReady=false;
  const text=(value:string)=>page.getByText(value,{exact:true});
  await page.route('**/messenger/acknowledge',route=>route.fulfill({json:{ok:true}}));
  await page.route('**/messenger/inbox*',route=>inboxReady
    ?route.fulfill({json:{items:[item],older:null}})
    :route.fulfill({status:400,json:{detail:'Inbox unavailable'}}));
  const thread='/messenger/rooms/'+room.id;
  await page.route('**'+thread+'/info',route=>route.fulfill({json:room}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>roomReady
    ?route.fulfill({json:{items:[item],room,older:null}})
    :route.fulfill({status:400,json:{detail:'Conversation unavailable'}}));

  await page.goto('/portal#calls').then(()=>page.getByRole('dialog',{name:'Send automatic error reports?',exact:true}).waitFor());
  await declineDiagnostics(page);
  await expect(text('Inbox unavailable')).toBeInViewport({ratio:1});
  await expect(text('No recent calls')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('calls-unavailable.png')});
  await page.goto('/portal#chats');
  await expect(text('Inbox unavailable')).toBeInViewport({ratio:1});
  await expect(text('Your conversations will appear here.')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('inbox-unavailable.png')});
  inboxReady=true;
  await expect(text(item.text)).toBeVisible({timeout:15000});
  await expect(text('Inbox unavailable')).toHaveCount(0);
  await expect(text(item.text)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('inbox-recovered.png')});
  await text(item.text).click();
  await expect(text('Conversation unavailable')).toBeInViewport({ratio:1});
  await expect(page.getByText(/Send the first message/)).toHaveCount(0);
  const composer=page.getByRole('textbox',{name:'Message',exact:true});
  await expect(composer).toBeInViewport({ratio:1});
  await expect(composer).not.toBeEditable();
  await expect(page.getByRole('button',{name:'Send',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('thread-unavailable.png')});
  roomReady=true;
  await expect(page.getByTestId('chat-transcript').getByText(item.text)).toBeInViewport({ratio:1,timeout:15000});
  await expect(text('Conversation unavailable')).toHaveCount(0);
  await expect(composer).toBeEditable();
  await expect(composer).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('thread-recovered.png')});
});

test('direct chat and call profiles show the same public badges, outfit and current match',async({page,request})=>{
  const user=await createUser(request,'Sam');
  const now=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
  await page.clock.setFixedTime(now);
  const room={id:'a'.repeat(64),title:'',members:{[user.id]:'Me',peer:'Ada'}};
  // The in-memory server has no live presence service. Enable the same
  // capability as the hosted client and supply the two players locally.
  await page.route('**/storage/capabilities',async route=>{
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),messenger_delta:true}});
  });
  await page.route('**/messenger/presence',route=>route.fulfill({json:{online:[user.id,'peer']}}));
  await page.route('**/users?ids=peer',route=>route.fulfill({json:[{id:'peer',display_name:'Ada',
    picture_url:'/static/avatars/shop/ant.png',frame:'frame-tide',
    background:'/static/backgrounds/woodland.png',name_effect:'effect-sunset'}]}));
  await page.route('**/users/peer?activity=true',route=>route.fulfill({json:{
    online:true,showcased_badges:['first-match','first-win'],
    current_match:{id:'current',game_name:'Tic-tac-toe'},
  }}));
  const verifyProfile=async()=>{
    const dialog=page.getByRole('dialog').last();
    await expect(dialog.getByTestId('cosmetic-frame-frame-tide')).toBeInViewport({ratio:1});
    await expect(dialog.locator('.bp-name.effect-sunset')).toHaveText('Ada');
    await expect(dialog.getByTestId('cosmetic-frame-frame-tide').getByTestId('player-picture').locator('img'))
      .toHaveAttribute('src',/shop\/ant\.png/);
    await expect(dialog.getByTestId('profile-backdrop-image').locator('img')).toHaveAttribute('src',/woodland\.png/);
    await expect(dialog.getByText(/First match/)).toBeInViewport({ratio:1});
    await expect(dialog.getByText(/First victory/)).toBeInViewport({ratio:1});
    await expect(dialog.getByRole('button',{name:'Watch Tic-tac-toe'})).toBeInViewport({ratio:1});
  };
  await openRoom(page,user,false,now);
  await page.getByTestId('chat-bar').getByRole('button',{name:'Ada',exact:true}).click();
  await verifyProfile();
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  const call={room,sender:'peer',id:'previous',stamp:now-600000,text:'',kind:'audio'};
  await page.route('**/messenger/inbox*',route=>route.fulfill({json:{items:[call],older:null}}));
  await page.route('**/messenger/call-history',route=>route.fulfill({json:{
    calls:[{outcome:'answered',duration_ms:69000}],
  }}));
  await page.goto('/portal#calls');
  await page.getByRole('button',{name:'Call info for Ada',exact:true}).click();
  await page.getByRole('button',{name:'Profile',exact:true}).click();
  await verifyProfile();
});

function agentEntry(page:Page){
  return page.viewportSize()!.width<820
    ?page.getByTestId('chat-bar').getByRole('button',{name:'Personal agent'})
    :page.getByTestId('toolbar-agent');
}

async function enablePersonalAgent(page:Page){
  await page.route('**/storage/capabilities*',async route=>{
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),personal_agent:true}});
  });
}

test('personal agent in chat retries initial load, dismisses a game and confirms a reminder',async({page,request},info)=>{
  await enablePersonalAgent(page);
  const decisions:{token:string;accept:boolean}[]=[];
  const now=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
  await page.clock.setFixedTime(now);
  // A completed turn appends both bubbles. Dismissing a proposal only
  // clears the action, so the next response must retain earlier turns.
  const history:{role:string;text:string;stamp:number}[]=[];
  let loads=0;
  await page.route('**/personal-agent/decision',route=>{
    decisions.push(route.request().postDataJSON());
    return route.fulfill({json:{}});
  });
  await page.route('**/personal-agent',route=>{
    if(route.request().method()==='GET'){
      if(++loads===1)return route.fulfill({status:400,json:{detail:'Agent unavailable'}});
      return route.fulfill({json:{history:[],busy:false,version:'1',
        action:{kind:'computer',id:'bundled-tictactoe',label:'Tic-tac-toe',players:2,token:'play'}}});
    }
    const {context,consent,message}=route.request().postDataJSON();
    expect(consent).toBe(true);
    expect(JSON.parse(context).room).toBe('a'.repeat(64));
    const draft=message==='Ask Ada about Friday.';
    const stamp=draft?now-60000:now;
    history.push({role:'user',text:message,stamp},
      {role:'assistant',text:draft?'Here’s a draft for Ada.':'Here’s the reminder.',stamp});
    if(draft)return route.fulfill({json:{
      history,busy:false,version:'2',
      action:{kind:'send',id:'a'.repeat(64),label:'Ada',text:'Can you play on Friday?',token:'draft'}}});
    return route.fulfill({json:{history,busy:false,version:'3',
      action:{kind:'remind',id:'game',label:'Tic-tac-toe',minutes:15,interval:60,token:'timer'}}});
  });
  await openRoom(page,await createUser(request,'Sam'),false,now);
  const entry=agentEntry(page);
  await expect(entry).toBeInViewport({ratio:1});
  await entry.click();
  const dialog=page.getByRole('dialog').filter({hasText:'Personal agent'});
  const button=(name:string)=>dialog.getByRole('button',{name,exact:true});
  await expect(button('Allow and continue')).toBeVisible();
  await expect(button('Allow and continue')).toBeInViewport({ratio:1});
  await expect(button('Cancel')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('agent-sharing.png')});
  expect(loads).toBe(0);
  await button('Allow and continue').click().then(()=>
    page.getByRole('dialog',{name:'Send automatic error reports?',exact:true}).waitFor());
  await page.screenshot({path:info.outputPath('agent-diagnostics.png')});
  await declineDiagnostics(page);
  await expect(dialog.getByText('Agent unavailable',{exact:true})).toBeInViewport({ratio:1});
  await expect(button('Refresh')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('agent-retry.png')});
  expect(loads).toBe(1);
  await button('Refresh').click();
  await expect(dialog.getByText('Play against the computer',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText('Tic-tac-toe',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText('2 players')).toBeVisible();
  await expect(button('Confirm')).toBeInViewport({ratio:1});
  await expect(button('Dismiss')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('agent-game.png')});
  expect(loads).toBe(2);
  await button('Dismiss').click();
  await expect(button('Confirm')).toHaveCount(0);
  expect(decisions).toEqual([{token:'play',accept:false}]);
  await dialog.getByPlaceholder('Ask me anything…').fill('Ask Ada about Friday.');
  await expect(button('Send')).toBeEnabled();
  await page.screenshot({path:info.outputPath('agent-message-draft.png')});
  await button('Send').click();
  await expect(dialog.getByText('Send message',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByTestId('agent-pinned-day')).toHaveText('Today');
  await expect(dialog.getByText('Here’s a draft for Ada.',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText('Ada',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText('Can you play on Friday?',{exact:true})).toBeInViewport({ratio:1});
  await expect(button('Confirm')).toBeInViewport({ratio:1});
  await expect(button('Dismiss')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('agent-message.png')});
  await button('Dismiss').click();
  await expect(button('Confirm')).toHaveCount(0);
  await dialog.getByPlaceholder('Ask me anything…').fill('Remind me about my match.');
  await expect(button('Send')).toBeEnabled();
  await page.screenshot({path:info.outputPath('agent-reminder-draft.png')});
  await button('Send').click();
  await expect(dialog.getByText('Set reminder',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText('In 15 minutes · Every 60 minutes')).toBeInViewport({ratio:1});
  await expect(button('Confirm')).toBeInViewport({ratio:1});
  await expect(button('Dismiss')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('agent-reminder.png')});
  await button('Confirm').click();
  await expect(dialog.getByText('Reminder set.')).toBeInViewport({ratio:1});
  for(const text of ['Ask Ada about Friday.','Here’s a draft for Ada.','Remind me about my match.','Here’s the reminder.']){
    await expect(dialog.getByText(text,{exact:true})).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('agent-confirmed.png')});
  expect(decisions).toEqual([{token:'play',accept:false},{token:'draft',accept:false},{token:'timer',accept:true}]);
  await button('Close dialog').click();
  await expect(page.getByText('Join call',{exact:true})).toBeVisible();
});

test('personal agent keeps older undated messages above the first dated exchange',async({page,request},info)=>{
  await enablePersonalAgent(page);
  const stamp=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
  await page.clock.setFixedTime(stamp);
  // Stored conversations can predate timestamps. Never put Today above
  // those messages or invent times for them.
  const history=[
    {role:'user',text:'Who did I play last time?'},
    {role:'assistant',text:'You played Ada.'},
    {role:'user',text:'When can we play again?',stamp},
    {role:'assistant',text:'Ada is free on Friday.',stamp},
  ];
  await page.route('**/personal-agent',route=>route.fulfill({json:{history,busy:false,action:null,version:'1'}}));
  await openRoom(page,await createUser(request,'Sam'),false,stamp);
  await agentEntry(page).click();
  const transcript=page.getByTestId('agent-history');
  const today=transcript.getByRole('heading');
  // The empty greeting can appear between consent and the history response.
  await page.getByRole('button',{name:'Allow and continue'}).click()
    .then(()=>transcript.getByText(history[0].text,{exact:true}).waitFor());
  await expect(today).toHaveText(['Today']);
  await expect(page.getByTestId('agent-pinned-day')).toHaveCount(0);
  const [oldRequest,oldReply,requestToday,replyToday]=history.map(row=>transcript.getByText(row.text,{exact:true}));
  const times=transcript.getByText(/10:15/);
  await expect(times).toHaveCount(2);
  const lines=[oldRequest,oldReply,today,requestToday,times.first(),replyToday,times.last()];
  let bottom=0;
  for(const line of lines){
    await expect(line).toBeInViewport({ratio:1});
    const box=(await line.boundingBox())!;
    expect(box.y).toBeGreaterThanOrEqual(bottom);
    bottom=box.y+box.height;
  }
  await page.screenshot({path:info.outputPath('agent-undated-history.png')});
});

test('revoke personal agent sharing from Account and reopen chat without consent',async({page,request},info)=>{
  await enablePersonalAgent(page);
  let requests=0;
  await page.route('**/personal-agent',route=>{
    requests++;
    return route.fulfill({json:{history:[],busy:false,action:null,version:null}});
  });
  const account=await createUser(request,'Sam');
  const now=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
  await page.clock.setFixedTime(now);
  await openRoom(page,account,false,now);
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  const narrow=page.viewportSize()!.width<820;
  const enter=agentEntry(page);
  await enter.click();
  const greeting=page.getByTestId('agent-history').getByText('What would you like to do?',{exact:false});
  const composer=page.getByRole('dialog').getByPlaceholder('Ask me anything…');
  // The checkpoint after the click can otherwise catch consent still being saved.
  await button('Allow and continue').click().then(()=>greeting.waitFor());
  await expect(composer).toBeEditable();
  await expect.poll(()=>requests).toBe(1);
  await expect(greeting).toBeInViewport({ratio:1});
  await expect(composer).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('sharing-agent-greeting.png')});
  await button('Close dialog').click();
  if(narrow){
    await page.getByTestId('chat-bar').getByRole('button',{name:'Menu',exact:true}).click();
    await page.getByTestId('header-account').click();
  }else await selectDrawerItem(page,'account');
  await button('Permissions').click();
  const prompt=page.getByText(/You allowed your personal agent to share/);
  await showFully(prompt);
  const revoke=button('Ask again next time');
  await expect(revoke).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('sharing-permitted.png')});
  await revoke.click();
  await expect(prompt).toHaveCount(0);
  await page.screenshot({path:info.outputPath('sharing-revoked.png')});
  if(narrow){
    const account=page.getByRole('dialog',{name:'Account menu',exact:true});
    const enableDevice=account.getByRole('button',{name:'Enable on this device',exact:true});
    await showFully(enableDevice);
    await expect(account.getByText('Show message previews',{exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('sharing-revoked-notification-controls.png')});
  }
  await button('Close dialog').click();
  await enter.click();
  await expect(button('Allow and continue')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('sharing-ask-again.png')});
  await button('Cancel').click();
  expect(requests).toBe(1);
});

test('report a personal agent reply from the dialog header and recover from a failed submission',async({page,request},info)=>{
  await enablePersonalAgent(page);
  const stamp=await page.evaluate(()=>new Date(2026,11,19,10,15).getTime());
  await page.clock.setFixedTime(stamp);
  const history=[
    {role:'user',text:'When can we play?',stamp},
    {role:'assistant',text:'Ada is free on Friday.',stamp,report_ref:'reply-42'},
  ];
  await page.route('**/personal-agent',route=>route.fulfill({json:{history,busy:false,action:null,version:'1'}}));
  const reports:unknown[]=[];
  let finish!:()=>void;
  const pending=new Promise<void>(resolve=>{finish=resolve;});
  await page.route('**/bug-reports',async route=>{
    reports.push(route.request().postDataJSON());
    if(reports.length===1)return route.fulfill({status:400,json:{detail:'Report unavailable'}});
    await pending;
    return route.fulfill({status:201,json:{id:'reply-report',status:'open'}});
  });
  await openRoom(page,await createUser(request,'Sam'),false,stamp);
  await agentEntry(page).click();
  const reply=page.getByTestId('agent-history').getByText('Ada is free on Friday.');
  // Record the reply being reported once consent and history have both loaded.
  await page.getByRole('button',{name:'Allow and continue'}).click().then(()=>reply.waitFor());
  await expect(reply).toBeInViewport({ratio:1});
  const report=page.getByRole('button',{name:'Report an agent reply',exact:true});
  await expect(report).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('reply-report.png')});
  await report.click();
  const dialog=page.getByRole('dialog',{name:'Report an agent reply',exact:true});
  const concern=dialog.getByRole('textbox',{name:'Concern about the reply'});
  const send=dialog.getByRole('button',{name:'Send report',exact:true});
  const close=dialog.getByRole('button',{name:'Close dialog'});
  await expect(dialog.getByText(/Tell us which reply concerned you and why/)).toBeInViewport({ratio:1});
  await expect(concern).toBeInViewport({ratio:1});
  await expect(send).toBeDisabled();
  await page.screenshot({path:info.outputPath('reply-confirm.png')});
  await close.click();
  await expect(reply).toBeInViewport({ratio:1});
  expect(reports).toEqual([]);
  await report.click();
  const text='The answer gave a day without saying how it knew.';
  await concern.fill(text);
  await send.click();
  await dialog.getByRole('button',{name:'Allow and send'}).click();
  await expect(dialog.getByText('Report unavailable',{exact:true})).toBeInViewport({ratio:1});
  await expect(send).toBeEnabled();
  await page.screenshot({path:info.outputPath('reply-failed.png')});
  try{
    await send.click();
    await expect.poll(()=>reports.length).toBe(2);
    await expect(send).toBeDisabled();
    await page.screenshot({path:info.outputPath('reply-sending.png')});
  }finally{finish();}
  await expect(dialog.getByText('Thanks! Your report was sent.')).toBeInViewport({ratio:1});
  await expect(send).toHaveCount(0);
  await page.screenshot({path:info.outputPath('reply-queued.png')});
  expect(reports).toEqual([1,2].map(()=>expect.objectContaining({
    text,screenshot:null,diagnostics:expect.objectContaining({context:expect.objectContaining({reportSource:'personal-agent'})}),
  })));
  expect(JSON.stringify(reports)).not.toMatch(/reply-42|Ada is free on Friday/);
});
