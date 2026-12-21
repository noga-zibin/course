import {expect,test} from '@playwright/test';
import {randomUUID} from 'node:crypto';
import {createUser,loginAs,uniqueName} from './helpers';

test('early video tracks do not hide a stalled call and ICE recovery clears the compact warning',async({page,request,baseURL},info)=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Call checks require a disposable loopback server.');
  const me=await createUser(request,uniqueName('Video caller'));
  const room={id:'c'.repeat(64),title:'',members:{[me.id]:me.display_name,peer:'Other caller'}};
  const thread='/messenger/rooms/'+room.id;
  const now=Date.now();
  const item={id:randomUUID(),sender:me.id,room,kind:'video',text:'',stamp:now};
  await loginAs(page,me);
  await page.route('**/users?ids=peer',r=>r.fulfill({json:[{id:'peer',display_name:'Ada',
    picture_url:'/static/backgrounds/sunny-meadow.png',frame:'frame-tide',
    background:'/static/backgrounds/woodland.png',name_effect:'effect-sunset'}]}));
  await page.route('**/messenger/inbox*',r=>r.fulfill({json:{
    items:new URL(r.request().url()).searchParams.has('after')?[]:[item],older:null,
  }}));
  await page.route('**/messenger/acknowledge',r=>r.fulfill({json:{ok:true}}));
  await page.clock.setFixedTime(now);
  await page.route('**'+thread+'/info',r=>r.fulfill({json:room}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),r=>r.fulfill({json:{
    items:new URL(r.request().url()).searchParams.has('after')?[]:[item],room,older:null,
  }}));
  const peers=[me.id];
  await page.route('**'+thread+'/calls/**',r=>r.fulfill({json:{peers,iceServers:[],events:[]}}));
  await page.addInitScript(()=>{
    Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>new MediaStream()});
    (window as any).RTCPeerConnection=class {
      iceConnectionState='checking';
      constructor(){(window as any).peer=this;}
      set ontrack(handler:(event:{streams:MediaStream[]})=>void){handler({streams:[new MediaStream()]});}
      createOffer(){return {type:'offer',sdp:''};}
      setLocalDescription(){}
      close(){}
    };
  });
  const join=page.getByRole('button',{name:'Join call',exact:true});
  const conversation=page.getByTestId('chat-layout').getByRole('button').filter({hasText:'Ada'}).filter({hasText:'Video call'});
  await page.goto('/portal#chat='+room.id).then(async()=>{
    await expect(join).toBeInViewport({ratio:1});
    if(page.viewportSize()!.width>=820)await expect(conversation).toBeInViewport({ratio:1});
  });
  await join.click();
  await expect(page.getByText('Waiting for others to join…',{exact:true})).toBeVisible();
  peers.push('peer');
  await expect(page.locator('video')).toHaveCount(2);
  const connecting=page.getByText('Connecting…',{exact:true});
  await expect(connecting).toBeVisible();
  await page.screenshot({path:info.outputPath('call-connecting.png')});
  await page.clock.setFixedTime(now+20000);
  const warning=page.getByText('Still trying to connect. Check your network or end the call and try again.',{exact:true});
  await expect(warning).toBeVisible();
  await page.screenshot({path:info.outputPath('call-stalled.png')});
  await page.getByRole('button',{name:'Minimize',exact:true}).click();
  await expect(warning).toBeInViewport({ratio:1});
  const day=page.getByTestId('chat-pinned-day');
  await expect(day).toBeInViewport({ratio:1});
  const pinned=(await day.boundingBox())!;
  const tiles=page.getByTestId('call-tile');
  await expect(tiles).toHaveCount(2);
  const remote=tiles.filter({hasText:'Ada'});
  await expect(remote.locator('.bp-name.effect-sunset')).toHaveText('Ada');
  await expect(remote.getByTestId('cosmetic-frame-frame-tide')).toBeInViewport({ratio:1});
  await expect(remote.getByTestId('player-picture')).toBeVisible();
  await expect(remote.getByTestId('profile-backdrop-image')).toBeVisible();
  for(const tile of await tiles.all()){
    await expect(tile).toBeInViewport({ratio:1});
    expect((await tile.boundingBox())!.y).toBeGreaterThanOrEqual(pinned.y+pinned.height);
  }
  const end=page.getByRole('button',{name:'End call',exact:true});
  await expect(end).toBeEnabled();
  await expect(end).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('call-compact-stalled.png')});
  await page.evaluate(()=>{(window as any).peer.iceConnectionState='completed';});
  await expect(warning).toHaveCount(0);
  await page.screenshot({path:info.outputPath('call-compact-recovered.png')});
  await page.getByRole('button',{name:'Expand',exact:true}).click();
  const connected=page.getByTestId('expanded-call-status');
  await expect(connected).toHaveText('Video call');
  await expect(connected).toBeVisible();
  await page.screenshot({path:info.outputPath('call-connected.png')});
  await page.evaluate(()=>{(window as any).peer.iceConnectionState='disconnected';});
  await expect(connecting).toBeVisible();
  await end.click().then(()=>expect(join).toBeInViewport({ratio:1}));
  await expect(end).toHaveCount(0);
  await expect(tiles).toHaveCount(0);
  if(page.viewportSize()!.width>=820)await expect(conversation).toBeInViewport({ratio:1});
  // The same invitation is visible before joining and after hanging up.
  await page.screenshot({path:info.outputPath('conversation-after-hangup.png')});
});
