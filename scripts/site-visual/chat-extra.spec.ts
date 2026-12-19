import {test,expect,type Page} from '@playwright/test';
import {createUser,loginAs,stubEmptyInbox,uniqueName} from './helpers';

test.beforeEach(async({page,baseURL})=>{
  if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
  await stubEmptyInbox(page);
});

test('contacts with no identifiers, paged results, filtering, selection and cancellation',async({page,request})=>{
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
  await page.goto('/portal#chats');
  await button('Import Google contacts').click();
  await expect(page.getByText('No contacts with an email or phone number found.')).toBeVisible();
  await button('Cancel').click();
  empty=false;
  await button('Import Google contacts').click();
  await expect(button('Import all (27)')).toBeEnabled();
  await button('Clear selection').click();
  await button('Show more').scrollIntoViewIfNeeded();
  await expect(button('Show more')).toBeInViewport();
  await button('Show more').click();
  await page.getByRole('checkbox',{name:/Contact 26/}).click();
  const search=page.getByRole('textbox',{name:'Search contacts'});
  await search.fill('5550199');
  await expect(page.getByRole('checkbox')).toHaveCount(1);
  await page.getByRole('checkbox').click();
  await search.fill('user26@');
  await expect(page.getByRole('checkbox')).toBeChecked();
  await search.fill('nobody');
  await expect(page.getByRole('checkbox')).toHaveCount(0);
  await search.fill('');
  await expect(button('Import selected (2)')).toBeEnabled();
  await button('Cancel').click();
});

async function openRoom(page:Page,account:any,group=false){
  await loginAs(page,account);
  const members={[account.id]:'Me',peer:'Ada',...(group?{other:'Leo'}:{})};
  const room={id:'a'.repeat(64),members,title:group?'Weekend friends':''};
  const thread='/messenger/rooms/'+room.id;
  const items=[
    {room,sender:'peer',id:'greeting',stamp:Date.now()-3600000,text:'Welcome! https://example.test/',kind:'text'},
    {room,sender:'peer',id:'call',stamp:Date.now()-500000,text:'',kind:'audio'},
    {room,sender:'peer',id:'current',stamp:Date.now()-30000,text:'',kind:'video'},
  ];
  await page.route('**'+thread+'/info',route=>route.fulfill({json:room}));
  await page.route('**/messenger/acknowledge',route=>route.fulfill({json:{ok:true}}));
  await page.route(new RegExp(thread+'(?:[?].*)?$'),route=>route.fulfill({
    json:route.request().method()==='POST'?{sent:true}:{items,room,older:null},
  }));
  await page.goto('/portal#chat='+room.id);
  await expect(page.getByText('Join call',{exact:true})).toBeVisible();
}

test('group options, participant controls and report outcomes',async({page,request})=>{
  let reports=0;
  await page.route('**/users/me/safety-reports',route=>route.fulfill({status:++reports===1?400:200,json:{}}));
  await openRoom(page,await createUser(request,uniqueName('Group member')),true);
  await page.getByTestId('chat-bar').getByRole('button',{name:'Weekend friends'}).click();
  await expect(page.getByText('Participants',{exact:true})).toBeVisible();
  await page.getByRole('textbox',{name:'Group name'}).fill('Weekend chat');
  await page.getByRole('button',{name:'Report abuse'}).first().click();
  await page.getByRole('button',{name:'Harassment',exact:true}).click();
  await expect(page.getByText('Report could not be sent. Please email support.')).toBeVisible();
  await page.getByRole('button',{name:'Other',exact:true}).click();
  await expect(page.getByText('Report queued for review.')).toBeVisible();
});

for(const mode of ['Audio','Video']){
  test(mode+' call controls with synthetic media and no remote participants',async({page,request})=>{
    await page.addInitScript(()=>{
      const canvas=document.createElement('canvas');
      const ctx=canvas.getContext('2d')!;
      ctx.fillStyle='#1b726d';ctx.fillRect(0,0,300,150);
      ctx.fillStyle='white';ctx.font='24px sans-serif';ctx.fillText('Camera fixture',50,80);
      Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{
        getUserMedia:async({video}:{video:boolean})=>{
          const stream=new AudioContext().createMediaStreamDestination().stream;
          if(video)stream.addTrack(canvas.captureStream(5).getVideoTracks()[0]);
          return stream;
        },
      }});
    });
    await page.route('**/messenger/rooms/*/calls/**',route=>route.fulfill({json:{peers:[],iceServers:[],events:[]}}));
    await openRoom(page,await createUser(request,uniqueName('Caller')));
    const button=(name:string)=>page.getByRole('button',{name,exact:true});
    await button(mode+' call').click();
    await expect(page.getByText('Waiting for others to join…',{exact:true})).toBeVisible();
    await button('Mute').click();
    await expect(button('Unmute')).toBeEnabled();
    if(mode==='Video'){
      await button('Camera off').click();
      await button('Camera on').click();
    }
    await button('Minimize').click();
    await button('Expand').click();
    await button('Unmute').click();
    await button('End call').click();
    await expect(button('End call')).toHaveCount(0);
  });
}
