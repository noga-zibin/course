import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {expect,test} from '@playwright/test';
import {expectChatBubbles,showFully,checkDrawer,createUser,E2E_ADMIN_HEADERS,expectReplyAboveKeyboard,loginAs,mockLiveChange,selectDrawerItem,uniqueName} from './helpers';

test('feedback conversation can be reopened from its notification',async({baseURL,page,request},info)=>{
  if(!baseURL||!['localhost','127.0.0.1'].includes(new URL(baseURL).hostname))throw new Error('Loopback fixture required.');
  const user=await createUser(request,uniqueName('Feedback'));
  await stubAccountCatalog(page.context());
  await loginAs(page,user);
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'build');
  await page.getByRole('textbox',{name:'What game do you want to make?'}).fill('Please make the status easier to read.');
  const sent=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname==='/bug-reports');
  // The account lookup can delay the consent dialog until after the click.
  const consent=page.getByRole('dialog',{name:'Share with OpenAI?',exact:true});
  const allow=consent.getByRole('button',{name:'Allow and send',exact:true});
  await page.getByRole('button',{name:'Start conversation',exact:true}).click().then(()=>allow.waitFor());
  await expect(consent.getByRole('button',{name:'Cancel',exact:true})).toBeInViewport({ratio:1});
  await expect(allow).toBeInViewport({ratio:1});
  await expect(allow).toBeEnabled();
  await page.screenshot({path:info.outputPath('feedback-share-consent.png')});
  // Keep the click checkpoint on the conversation, past the loading screen.
  const reply=page.getByRole('textbox',{name:'Reply',exact:true});
  const firstMessage=page.getByText('Please make the status easier to read.',{exact:true});
  await allow.click().then(async()=>{
    await firstMessage.waitFor();
    await expect(reply).toBeEditable();
  });
  const {id}=await (await sent).json();
  await expect(firstMessage).toBeVisible();
  await reply.fill('This happens on the small screen.');
  await page.screenshot({path:info.outputPath('reply-draft.png')});
  const screenshot=await firstMessage.screenshot();
  const [photos]=await Promise.all([
    page.waitForEvent('filechooser'),page.getByRole('button',{name:'Add attachment'}).click(),
  ]);
  await photos.setFiles({name:'status-screenshot.png',mimeType:'image/png',buffer:screenshot});
  const remove=page.getByRole('button',{name:'Remove status-screenshot.png'});
  await expect(remove).toBeVisible();
  await expect(remove).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Send reply',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('reply-with-attachment.png')});
  const saved=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname==='/me/feedback/'+id+'/messages');
  const photo=page.getByRole('img',{name:'status-screenshot.png',exact:true});
  await page.getByRole('button',{name:'Send reply',exact:true}).click().then(async()=>{
    expect((await saved).ok()).toBeTruthy();
    await photo.evaluate((image:HTMLImageElement)=>image.decode());
  });
  await expect(page.getByRole('textbox',{name:'Reply',exact:true})).toHaveValue('');
  await expect(page.getByText('This happens on the small screen.',{exact:true})).toBeVisible();
  await expect(photo).toBeVisible();
  // On desktop the attachment pushes the author and time above the history.
  const author=page.getByTestId('conversation-history').getByText(/^You ·/).last();
  await showFully(author);
  await expect(page.getByText('This happens on the small screen.',{exact:true})).toBeInViewport({ratio:1});
  await photo.scrollIntoViewIfNeeded();
  await expect(photo).toBeInViewport({ratio:1});
  const viewer=page.getByRole('dialog',{name:'Photo',exact:true});
  const full=viewer.getByRole('img',{name:'status-screenshot.png',exact:true});
  await page.getByRole('button',{name:'Open photo',exact:true}).click().then(()=>
    full.evaluate((image:HTMLImageElement)=>image.decode()));
  await expect(full).toBeVisible();
  await expect(viewer.getByRole('button',{name:'Zoom in',exact:true})).toBeInViewport({ratio:1});
  await viewer.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(viewer).toHaveCount(0);
  const path='/admin/bug-reports/'+id;
  const report=await (await request.get(path,{headers:E2E_ADMIN_HEADERS})).json();
  const update=await request.post(path+'/status',{headers:E2E_ADMIN_HEADERS,data:{
    status:'handling',resolution:'Private review',expected_status:report.status,expected_updated_at:report.updated_at,
    feedback:{run:crypto.randomUUID(),state:'pending',score:2,rationale:'Readability',message:'We reproduced the small-screen issue.'}
  }});
  expect(update.ok(),await update.text()).toBeTruthy();
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await page.getByTestId('toolbar-notifications').click();
  const thread=page.getByTestId('conversation-history');
  const answer=thread.getByText('We reproduced the small-screen issue.',{exact:true});
  // The reopened attachment can still be blank before the thread scrolls to the answer.
  await page.getByRole('dialog').getByRole('button',{name:/Investigation update.*We reproduced the small-screen issue/}).click().then(async()=>{
    await photo.evaluate((image:HTMLImageElement)=>image.decode());
    await showFully(answer);
  });
  await expect(page).toHaveURL(new RegExp('feedback='+id+'$'));
  await expect(page.getByText('We reproduced the small-screen issue.',{exact:true})).toBeVisible();
  await expect(page.getByText('Private review',{exact:true})).toHaveCount(0);
  await expectChatBubbles(thread.getByText('Please make the status easier to read.',{exact:true}),answer);
  await expectChatBubbles(thread.getByText('This happens on the small screen.',{exact:true}),answer);
  await showFully(answer);
  await page.screenshot({path:info.outputPath('reopened-feedback.png')});
  await info.attach('Build conversation',{body:await page.screenshot(),contentType:'image/png'});
  await page.getByRole('button',{name:'Delete conversation',exact:true}).click();
  const dialog=page.getByRole('dialog');
  await dialog.getByRole('button',{name:'Cancel',exact:true}).click();
  await expect(page.getByRole('textbox',{name:'Reply',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Delete conversation',exact:true}).click();
  await dialog.getByRole('button',{name:'Delete conversation',exact:true}).click();
  await expect(page.getByText('No conversations yet.',{exact:true})).toBeVisible();
  const archived=await (await request.get(path,{headers:E2E_ADMIN_HEADERS})).json();
  expect(archived.status).toBe('deleted');
});

test('feedback groups actionable conversations and keeps a long thread reply above the keyboard',async({page,request},info)=>{
  const notify=await mockLiveChange(page,'build');
  const user=await createUser(request,uniqueName('Feedback reader'));
  const today=await page.evaluate(()=>new Date(2026,9,7,16).getTime());
  const messageTimes=await page.evaluate(()=>[
    new Date(2026,9,1,11),new Date(2026,9,6,11),new Date(2026,9,7,12,34),
  ].map(date=>date.toISOString()));
  await page.clock.setFixedTime(today);
  const rows=[
    {id:'1'.repeat(32),title:'Verified report',state:'verified',created_at:'2026-10-03T10:00:00Z'},
    {id:'2'.repeat(32),title:'BuildPlay is checking the fix',state:'pending_verification',created_at:'2026-10-02T10:00:00Z'},
    {id:'3'.repeat(32),title:'Waiting on my answer',state:'pending_user',created_at:'2026-10-01T10:00:00Z'},
    {id:'4'.repeat(32),title:'Fix ready for me to check',state:'pending_user',verification_requested:true,created_at:'2026-10-04T10:00:00Z'},
    {id:'5'.repeat(32),title:'Independent investigation',state:'investigating',created_at:'2026-10-05T10:00:00Z'},
    {id:'6'.repeat(32),title:'Closed without a fix',state:'closed',created_at:'2026-10-06T10:00:00Z'},
  ];
  const selected=rows[2],path='/me/feedback/'+selected.id;
  const events=Array.from({length:12},(_,i)=>({id:String(i),role:'agent',at:messageTimes[i<10?0:i-9],
    state:'pending',text:'Investigation update '+i+' '+('Checked the reported behavior. '.repeat(i===11?24:10))}));
  await page.route('**/me/feedback?*',route=>route.fulfill({json:{trusted:false,owner:false,items:rows}}));
  await page.route('**'+path,route=>route.fulfill({json:{...selected,text:selected.title,milestones:[],screenshot:null}}));
  await page.route('**'+path+'/events?*',route=>route.fulfill({json:{items:events.slice(Number(new URL(route.request().url()).searchParams.get('after'))),total:events.length,state:selected.state}}));
  await page.route('**'+path+'/messages',route=>{
    const {id,text}=route.request().postDataJSON();
    events.push({id,text,role:'reporter',state:'pending',at:new Date(today).toISOString()});
    selected.state='pending';
    return route.fulfill({json:{status:'accepted'}});
  });
  await loginAs(page,user);
  await page.setViewportSize({width:390,height:844});
  await page.goto('/portal#feedback').then(()=>page.getByRole('button',{name:/^Waiting on my answer/}).waitFor());
  const section=(name:string)=>page.getByRole('heading',{name,exact:true}).locator('..');
  await expect(section('Needs your attention').getByRole('button').filter({hasNotText:'Delete conversation'})).toHaveText([/Waiting on my answer.*Awaiting your reply/]);
  await expect(section('In progress').getByRole('button').filter({hasNotText:'Delete conversation'})).toHaveText([/Independent investigation/]);
  await expect(section('Fixed, awaiting verification').getByRole('button').filter({hasNotText:'Delete conversation'})).toHaveText([
    /Fix ready for me to check.*Your verification requested/,
    /BuildPlay is checking the fix.*Awaiting live verification/,
  ]);
  await expect(section('Resolved').getByRole('button').filter({hasNotText:'Delete conversation'})).toHaveText([/Closed without a fix/,/Verified report/]);
  for(const name of ['Fixed, awaiting verification','Resolved']){
    const group=section(name);
    await group.scrollIntoViewIfNeeded();
    await expect(group).toBeInViewport({ratio:1});
  }
  await page.getByRole('button',{name:/^Waiting on my answer/}).click();
  const bug=page.getByTestId('bug-report-button'),bell=page.getByTestId('toolbar-notifications');
  await expect(bug).toBeVisible();
  await expect(page.getByTestId('match-focus-button')).toHaveCount(0);
  const bugBox=(await bug.boundingBox())!,bellBox=(await bell.boundingBox())!;
  expect(Math.abs(bugBox.y-bellBox.y)).toBeLessThan(1);
  expect(Math.abs(bugBox.x+bugBox.width-bellBox.x)).toBeLessThan(1);
  const history=page.getByTestId('conversation-history');
  const pinned=page.getByTestId('build-pinned-day').getByRole('heading');
  await expect(history.getByText('BuildPlay · 12:34 PM',{exact:true})).toBeVisible();
  const atEnd=()=>history.evaluate(node=>node.scrollTop>0&&node.scrollHeight-node.clientHeight-node.scrollTop<=2);
  await expect(history.getByText(/^Investigation update 11 /)).toBeInViewport();
  await expect.poll(atEnd).toBe(true);
  await expect(pinned).toHaveText('Today');
  await expect(history.getByRole('heading',{name:'Today'})).toHaveCount(0);
  events.push({...events[11],id:'next',text:'A new investigation update'});
  await notify();
  await expect(history.getByText('A new investigation update',{exact:true})).toBeInViewport();
  await expect.poll(atEnd).toBe(true);
  await history.evaluate(node=>{node.scrollTop=0;});
  await expect(pinned).toHaveText('Thursday');
  await expect(history.getByRole('heading')).toHaveText(['Yesterday','Today']);
  await expect(history.getByText('Waiting on my answer',{exact:true})).toBeInViewport();
  await page.screenshot({path:info.outputPath('feedback-earliest-day.png')});
  events.push({...events[11],id:'later',text:'Another investigation update'});
  await notify();
  await expect(history.getByText('Another investigation update',{exact:true})).toHaveCount(1);
  await expect(history.getByText('Waiting on my answer',{exact:true})).toBeInViewport();
  expect(await history.evaluate(node=>node.scrollTop)).toBe(0);
  const input=page.getByRole('textbox',{name:'Reply',exact:true}),send=page.getByRole('button',{name:'Send reply',exact:true});
  await input.fill('It worked.');
  await expectReplyAboveKeyboard(page,input,send);
  await page.screenshot({path:info.outputPath('feedback-keyboard-draft.png')});
  await expect(history.getByRole('button',{name:'Delete conversation'})).toHaveCount(0);
  await expect(page.getByTestId('build-stage')).toBeInViewport();
  const saved=page.waitForRequest(r=>r.method()==='POST'&&new URL(r.url()).pathname===path+'/messages');
  // Finish the viewport resize and mount the consent dialog before the click checkpoint.
  const allow=page.getByRole('button',{name:'Allow and send',exact:true});
  await send.click().then(()=>page.evaluate(()=>{
    const viewport=window.visualViewport!;
    Reflect.deleteProperty(viewport,'height');
    Reflect.deleteProperty(viewport,'offsetTop');
    viewport.dispatchEvent(new Event('resize'));
  })).then(()=>allow.waitFor());
  await expect(allow).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('feedback-reply-consent.png')});
  const posted=history.getByText('It worked.',{exact:true});
  await allow.click().then(async()=>{
    await expect(input).toHaveValue('');
    await posted.scrollIntoViewIfNeeded();
  });
  expect((await saved).postDataJSON().text).toBe('It worked.');
  await expect(posted).toBeInViewport({ratio:1});
  await expect(send).toBeDisabled();
  await expect(page.getByTestId('build-stage')).toHaveText('In progress');
  await page.screenshot({path:info.outputPath('feedback-posted.png')});
});

test('trusted reviewers can decide from the approvals list or a report',async({page,request},info)=>{
  const user=await createUser(request,uniqueName('Approval reviewer'));
  const prefix='/me/feedback-approvals';
  const timestamp='2026-12-12T18:00:00+00:00';
  const proposals=[{id:'a'.repeat(32),title:'Portal navigation suggestion',draft_name:'Board draft',proposal:'Place match settings under the main menu.'},
    {id:'b'.repeat(32),title:'Portal sign-in suggestion',game_id:'tic-tac-toe',game_name:'Tic-tac-toe',proposal:'Show account choices before the sign-in form.'}]
    .map(item=>({...item,state:'pending_owner',created_at:timestamp,updated_at:timestamp,requested_at:timestamp,
      requester:{id:'player-1',display_name:'Alex',created_at:timestamp,locale:'en',user_code:'ABC123',email:'',
        logins:[{kind:'google',emails:['alex@example.test']}]}}));
  let trusted=false;
  const choices:unknown[]=[];
  await page.route('**/users/me/attention',route=>route.fulfill({json:{matches:0,build:0,feedback:0,
    ...(trusted?{approvals:proposals.length}:{})}}));
  await page.route('**'+prefix,route=>route.fulfill({json:{items:proposals}}));
  await page.route('**'+prefix+'/*',route=>{
    const id=new URL(route.request().url()).pathname.split('/').pop();
    const index=proposals.findIndex(item=>item.id===id);
    if(index<0)return route.fulfill({status:404});
    if(route.request().method()==='POST'){
      choices.push(route.request().postDataJSON());
      proposals.splice(index,1);
      return route.fulfill({json:{status:'accepted'}});
    }
    return route.fulfill({json:{...proposals[index],text:'Full report about sign-in.',screenshot:null,milestones:[]}});
  });
  const events=Array.from({length:10},(_,i)=>({id:'turn-'+i,at:timestamp,role:'reporter',state:'open',
    text:'Sign-in screen observation '+i}));
  events.push({id:'review',at:timestamp,role:'agent',state:'pending_owner',text:'A trusted reviewer needs to approve this change.'});
  await page.route('**'+prefix+'/*/events?*',route=>route.fulfill({json:{total:events.length,state:'pending_owner',
    items:events.slice(Number(new URL(route.request().url()).searchParams.get('after')))}}));
  await loginAs(page,user);
  await page.setViewportSize({width:390,height:844});
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const attention=page.waitForResponse('**/users/me/attention');
  await checkDrawer(page,async()=>{
    await attention;
    await expect(page.getByTestId('header-approvals')).toHaveCount(0);
  });
  trusted=true;
  await checkDrawer(page,async()=>{
    await expect(page.getByTestId('header-approvals').getByText('2',{exact:true})).toBeVisible();
    await showFully(page.getByTestId('header-approvals'));
    await page.screenshot({path:info.outputPath('review-count.png')});
  });
  await selectDrawerItem(page,'approvals');
  await expect(page.getByText('New game · Board draft')).toBeVisible();
  await expect(page.getByRole('link',{name:'alex@example.test'})).toHaveCount(2);
  const game=page.getByRole('link',{name:'Existing game · Tic-tac-toe'});
  await expect(game).toHaveAttribute('href','/game/tic-tac-toe');
  await page.getByRole('button',{name:'Approve',exact:true}).first().click();
  await expect(page.getByRole('heading',{name:'Portal navigation suggestion'})).toHaveCount(0);
  await page.getByRole('link',{name:'View report'}).click();
  await expect(page).toHaveURL(new RegExp('#approvals='+proposals[0].id+'$'));
  await expect(page.getByText('Full report about sign-in.')).toBeVisible();
  await expect(game).toHaveAttribute('href','/game/tic-tac-toe');
  await expect(page.getByText('alex@example.test',{exact:true})).toBeVisible();
  await expect(page.getByText('A trusted reviewer needs to approve this change.')).toBeInViewport();
  await expect(page.getByText(proposals[0].proposal)).toBeInViewport();
  await expect(page.getByRole('button',{name:'Approve',exact:true})).toBeInViewport();
  const decline=page.getByRole('button',{name:'Decline',exact:true});
  await expect(decline).toBeInViewport();
  await expect(page.getByRole('textbox',{name:'Reply',exact:true})).toHaveCount(0);
  const original=page.getByText('Full report about sign-in.',{exact:true});
  await showFully(original);
  await expect(original).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('original-request.png')});
  await page.getByRole('button',{name:'Requested by · Alex'}).click();
  await expect(page.getByRole('link',{name:'alex@example.test'})).toHaveAttribute('href','mailto:alex@example.test');
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  // The initial and final scroll positions omit observations 3 through 7.
  for(let index=0;index<10;index++){
    const entry=page.getByText('Sign-in screen observation '+index,{exact:true}).locator('..');
    await entry.scrollIntoViewIfNeeded();
    await expect(entry).toBeInViewport({ratio:1});
  }
  await showFully(decline);
  await expect(decline).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Approve',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('review-decision.png')});
  await decline.click();
  await expect(page.getByText('No feedback awaiting approval.')).toBeVisible();
  expect(choices).toEqual([{decision:'approved',version:timestamp},{decision:'declined',version:timestamp}]);
});

test('Build fetches another page only as the reader approaches the last conversation',async({page,request})=>{
  await loginAs(page,await createUser(request,uniqueName('History reader')));
  await page.setViewportSize({width:390,height:680});
  const cursors:string[]=[];
  await page.route('**/me/feedback?*',route=>{
    const params=new URL(route.request().url()).searchParams;
    const cursor=params.get('cursor')||'';
    cursors.push(cursor);
    const items=Array.from({length:Number(params.get('limit'))},(_,i)=>{
      const index=i+(cursor?8:0);
      return {id:String(index).padStart(32,'0'),title:'Request '+index,state:'closed',
        created_at:new Date(2026,10,20-index).toISOString()};
    });
    return route.fulfill({json:{items,next_cursor:cursor?null:'next'}});
  });
  await page.goto('/portal#build').then(()=>page.getByText('Request 0',{exact:true}).waitFor());
  await expect(page.getByText('Request 0',{exact:true})).toBeVisible();
  expect(cursors).not.toContain('next');
  await page.screenshot({path:test.info().outputPath('initial-conversations.png')});
  await page.getByText('Request 7',{exact:true}).scrollIntoViewIfNeeded();
  await expect(page.getByText('Request 8',{exact:true})).toBeVisible();
  await showFully(page.getByText('Request 8',{exact:true}));
  await expect(page.getByText('Request 7',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('conversation-page-boundary.png')});
  expect(cursors.filter(cursor=>cursor==='next')).toHaveLength(1);
});

for(const retry of [false,true])test(retry?'feedback history clears a failed prefetch after a manual retry':
  'long feedback opens on the latest page and keeps the reading position when prepending',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Thread reader')));
  await page.setViewportSize({width:390,height:720});
  const id='b'.repeat(32),path='/me/feedback/'+id;
  const at='2026-11-30T12:00:00Z',state='closed';
  const events=Array.from({length:32},(_,i)=>({id:String(i),role:'agent',at,state,text:'Reply '+i}));
  await page.route('**'+path,route=>route.fulfill({json:{id,text:'First request',created_at:at,
    state,milestones:[],turn_count:events.length}}));
  const reads:number[]=[];
  const failure='Earlier replies unavailable.';
  await page.route('**'+path+'/events?*',route=>{
    const after=Number(new URL(route.request().url()).searchParams.get('after'));
    reads.push(after);
    if(retry&&after===0&&reads.filter(value=>value===0).length===1){
      return route.fulfill({status:503,json:{detail:failure}});
    }
    return route.fulfill({json:{items:events.slice(after,after+16),total:events.length,state}});
  });
  const history=page.getByTestId('conversation-history');
  const reply=(i:number)=>history.getByText('Reply '+i,{exact:true});
  await page.goto('/portal#feedback='+id).then(()=>expect(reply(31)).toBeInViewport({ratio:1}));
  await page.screenshot({path:info.outputPath('feedback-latest.png')});
  expect(reads[0]).toBe(16);
  expect(reads).not.toContain(0);
  const earlier=history.getByRole('button',{name:'Earlier messages',exact:true});
  const notice=history.getByText(failure,{exact:true});
  let readingOffset=0;
  if(retry){
    await history.evaluate(node=>{node.scrollTop=0;});
    await showFully(notice);
    await expect(earlier).toBeInViewport({ratio:1});
    await expect(reply(16)).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('feedback-retry.png')});
    await earlier.click();
  }else{
    readingOffset=await history.evaluate(node=>{node.scrollTop=80;return node.scrollHeight-node.scrollTop;});
  }
  await expect(reply(15)).toHaveCount(1);
  await expect(notice).toHaveCount(0);
  await expect(earlier).toHaveCount(0);
  await expect(reply(18)).toBeInViewport();
  if(!retry)await expect.poll(async()=>Math.abs(
    await history.evaluate(node=>node.scrollHeight-node.scrollTop)-readingOffset)).toBeLessThanOrEqual(1);
  await page.screenshot({path:info.outputPath('feedback-prepended.png')});
  await showFully(reply(15));
  await expect(reply(16)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('feedback-boundary.png')});
  expect(reads.filter(after=>after===0)).toHaveLength(retry?2:1);
});
