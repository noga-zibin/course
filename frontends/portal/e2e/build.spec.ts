import {expect, test} from '@playwright/test';
import {showFully, createGame, createUser, loginAs, mockLiveChange, selectDrawerItem, uniqueName} from './helpers';

test('Build clears its history error after a successful retry',async({page,request},info)=>{
  const user=await createUser(request,uniqueName('Build history'));
  await loginAs(page,user);
  const title='Earlier conversation';
  // The live connection can reconcile history again as soon as it is ready.
  // Keep the outage in effect until the player has seen the error.
  let unavailable=true;
  await page.route('**/me/feedback?*',route=>{
    if(unavailable)return route.fulfill({status:503,json:{detail:'History temporarily unavailable'}});
    const now=new Date().toISOString();
    return route.fulfill({json:{items:[{id:'a'.repeat(32),title,state:'closed',created_at:now,updated_at:now}]}});
  });
  const error=page.getByText('History temporarily unavailable',{exact:true});
  const retry=page.getByRole('button',{name:'Try again',exact:true});
  await page.goto('/portal#build').then(()=>retry.waitFor());
  await expect(error).toBeVisible();
  await expect(error).toBeInViewport({ratio:1});
  await expect(retry).toBeInViewport({ratio:1});
  await expect(page.getByText(title,{exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('build-history-outage.png')});
  // Let the real poll recover history. Jumping the whole page clock also
  // expires live heartbeats and in-flight API requests, forcing offline mode.
  unavailable=false;
  const conversation=page.getByRole('button').filter({has:page.getByText(title,{exact:true})});
  // Allow one 30-second fallback poll plus the usual five seconds to render.
  await expect(conversation).toBeVisible({timeout:35_000});
  await expect(page.getByText(/^Offline · pending saves/)).toHaveCount(0);
  await expect(conversation).toBeInViewport({ratio:1});
  await expect(error).toHaveCount(0);
  await expect(retry).toHaveCount(0);
  await page.screenshot({path:info.outputPath('build-history-recovered.png')});
});

test('Build retains the older page error and retry across a first-page refresh',async({page,request},info)=>{
  const notify=await mockLiveChange(page,'build');
  await loginAs(page,await createUser(request,uniqueName('Build pages')));
  await page.clock.setFixedTime(new Date('2026-12-21T12:00:00Z'));
  const item=(n:number,title:string)=>{
    const at=new Date(Date.UTC(2026,11,18,15,0,-n)).toISOString();
    return {id:String(n).padStart(32,'0'),title,state:'closed',created_at:at,updated_at:at};
  };
  const older='Earlier design notes';
  const message='Older conversations temporarily unavailable';
  const refreshed='Updated board request';
  let retrying=false,refresh=false,available=false;
  let release=()=>{};
  const clicked=new Promise<void>(resolve=>{release=resolve;});
  const cursors:string[]=[];
  await page.route('**/me/feedback?*',async route=>{
    const cursor=new URL(route.request().url()).searchParams.get('cursor');
    if(cursor===null){
      if(!retrying)return route.fulfill({status:503,json:{detail:'History temporarily unavailable'}});
      // A live wakeup during the click must not remove its target.
      await clicked;
      const items=Array.from({length:8},(_,i)=>item(i+1,refresh&&i===0?refreshed:`Board request ${i+1}`));
      return route.fulfill({json:{items,next_cursor:'older/page'}});
    }
    cursors.push(cursor);
    return available?route.fulfill({json:{items:[item(9,older)],next_cursor:null}})
      :route.fulfill({status:503,json:{detail:message}});
  });
  const last=page.getByRole('button',{name:'Delete conversation: Board request 8',exact:true});
  const error=page.getByText(message,{exact:true});
  const retry=page.getByRole('button',{name:'Try again',exact:true});
  await page.goto('/portal#build').then(()=>retry.waitFor());
  retrying=true;
  await retry.click().finally(release).then(()=>last.waitFor());
  await expect(page.getByText('History temporarily unavailable',{exact:true})).toHaveCount(0);
  await expect(page.getByText('Board request 1',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-first-page-recovered.png')});
  // Jumping straight to the boundary skips the middle conversations. The
  // first scroll to row eight also triggers pagination, so finish positioning
  // its retry before recording the bottom of the list.
  await showFully(page.getByText('Board request 4',{exact:true}));
  await page.screenshot({path:info.outputPath('build-first-page-middle.png')});
  await showFully(last).then(()=>showFully(retry));
  await expect(error).toBeInViewport({ratio:1});
  await expect(last).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-older-failed.png')});

  refresh=true;
  await notify();
  await expect(page.getByText(refreshed,{exact:true})).toBeVisible();
  await expect(error).toBeInViewport({ratio:1});
  await expect(retry).toBeInViewport({ratio:1});
  expect(cursors).toEqual(['older/page']);
  await page.screenshot({path:info.outputPath('build-older-after-refresh.png')});
  available=true;
  const restored=page.getByText(older,{exact:true});
  await retry.click().then(()=>restored.waitFor());
  await showFully(page.getByRole('button',{name:'Delete conversation: '+older,exact:true}));
  await expect(restored).toBeInViewport({ratio:1});
  await expect(last).toBeInViewport({ratio:1});
  await expect(retry.or(error)).toHaveCount(0);
  await expect(page.getByText(refreshed,{exact:true})).toHaveCount(1);
  expect(cursors).toEqual(['older/page','older/page']);
  await page.screenshot({path:info.outputPath('build-older-recovered.png')});
  await showFully(page.getByText(refreshed,{exact:true}));
  await page.screenshot({path:info.outputPath('build-refreshed-title.png')});
});

test('Build keeps the draft private and retryable if sharing preferences cannot load',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Build draft')));
  const text='Add a two-player practice board.';
  const sent:string[]=[];
  await page.route('**/bug-reports',route=>{
    sent.push(route.request().postDataJSON().text);
    return route.fulfill({status:201,json:{id:'a'.repeat(32),status:'open'}});
  });
  const input=page.getByRole('textbox',{name:'What game do you want to make?'});
  await page.goto('/portal#build').then(()=>Promise.all([
    expect(input).toBeEditable(),
    expect(page.getByText('No conversations yet.',{exact:true})).toBeVisible(),
  ]));
  await input.fill(text);
  const start=page.getByRole('button',{name:'Start conversation',exact:true});
  await expect(start).toBeEnabled();
  await page.screenshot({path:info.outputPath('build-before-preferences.png')});
  const problem='Sharing preferences unavailable.';
  await page.route('**/me/consents',route=>route.fulfill({status:503,json:{detail:problem}}));
  const notice=page.getByText(problem,{exact:true});
  await start.click().then(()=>notice.waitFor());
  await expect(notice).toBeVisible();
  await expect(input).toHaveValue(text);
  await expect(start).toBeEnabled();
  await showFully(notice);
  await page.screenshot({path:info.outputPath('build-preferences-failed.png')});
  await page.unroute('**/me/consents');
  const allow=page.getByRole('button',{name:'Allow and send',exact:true});
  await start.click().then(()=>allow.waitFor());
  await expect(allow).toBeInViewport({ratio:1});
  await expect(notice).toHaveCount(0);
  const cancel=page.getByRole('dialog').getByRole('button',{name:'Cancel',exact:true});
  await expect(cancel).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-preferences-recovered.png')});
  await cancel.click().then(()=>allow.waitFor({state:'detached'}));
  await expect(input).toHaveValue(text);
  await expect(input).toBeInViewport({ratio:1});
  await expect(start).toBeEnabled();
  await expect(notice).toHaveCount(0);
  await page.screenshot({path:info.outputPath('build-cancelled-preferences.png')});
  expect(sent).not.toContain(text);
});

test('Build identifies a queued message and clears the notice for the next draft',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Build queue')));
  const text='Add a practice board.';
  await page.route('**/bug-reports',route=>route.request().postDataJSON().text===text
    ?route.abort('internetdisconnected'):route.continue());
  const input=page.getByRole('textbox',{name:'What game do you want to make?'});
  await page.goto('/portal#build').then(()=>expect(input).toBeInViewport({ratio:1}));
  await input.fill(text);
  const consent=page.getByRole('dialog',{name:'Share with OpenAI?',exact:true});
  const allow=consent.getByRole('button',{name:'Allow and send',exact:true});
  // The account lookup can finish after the gallery's click checkpoint.
  await page.getByRole('button',{name:'Start conversation',exact:true}).click().then(()=>allow.waitFor());
  await expect(consent.getByRole('button',{name:'Cancel',exact:true})).toBeInViewport({ratio:1});
  await expect(allow).toBeInViewport({ratio:1});
  await expect(allow).toBeEnabled();
  await page.screenshot({path:info.outputPath('build-queue-consent.png')});
  const queued=page.getByText('Message queued.',{exact:true});
  await allow.click().then(()=>expect(queued).toBeVisible());
  await expect(consent).toHaveCount(0);
  await expect(input).toHaveValue('');
  await showFully(queued);
  await page.screenshot({path:info.outputPath('build-message-queued.png')});
  await input.fill('Change the board color.');
  await expect(queued).toHaveCount(0);
  await expect(input).toHaveValue('Change the board color.');
  await expect(page.getByRole('button',{name:'Start conversation',exact:true})).toBeEnabled();
  await page.screenshot({path:info.outputPath('build-next-draft.png')});
});

test('Build starts a game or report in one conversation and follows the selected game',async({page,request},info)=>{
  const user=await createUser(request,uniqueName('Build'));
  await loginAs(page,user);
  const id='a'.repeat(32),text='Improve the board contrast.',path='/me/feedback/'+id;
  const gameId=await createGame(request,uniqueName('Build link'));
  const response=await request.get('/games/'+gameId);
  expect(response.ok()).toBeTruthy();
  const {game_code}=await response.json();
  const notes={name:'board-notes.txt',mime:'text/plain'};
  const contents='Use a purple board.';
  let sent=false;
  await page.route('**/bug-reports',route=>{
    expect(route.request().postDataJSON()).toMatchObject({text,diagnostics:{},attachments:[
      {...notes,data:Buffer.from(contents).toString('base64')}]});
    sent=true;
    return route.fulfill({status:201,json:{id,status:'open'}});
  });
  await page.route('**'+path,route=>route.fulfill({json:{id,text,state:'open',attachments:[notes],milestones:[],created_at:new Date().toISOString()}}));
  await page.route('**'+path+'/attachments/initial/0',route=>route.fulfill({contentType:notes.mime,body:contents}));
  await page.route('**'+path+'/events?*',route=>route.fulfill({json:{total:0,items:[],state:'investigating',
    build_stage:'designing',game_id:gameId,game_code,game_name:'Board'}}));
  const requests:string[]=[];
  page.on('request',request=>requests.push(new URL(request.url()).pathname));
  const input=page.getByRole('textbox',{name:'What game do you want to make?'});
  await page.goto('/portal#build').then(()=>expect(input).toBeEditable());
  await input.fill(text);
  const [files]=await Promise.all([page.waitForEvent('filechooser'),page.getByRole('button',{name:'Add attachment'}).click()]);
  await files.setFiles({name:notes.name,mimeType:notes.mime,buffer:Buffer.from(contents)});
  const remove=page.getByRole('button',{name:'Remove '+notes.name,exact:true});
  await expect(remove).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-attached-draft.png')});
  const start=page.getByRole('button',{name:'Start conversation'});
  const cancel=page.getByRole('dialog').getByRole('button',{name:'Cancel'});
  const allow=page.getByRole('button',{name:'Allow and send',exact:true});
  // Let the account lookup mount consent before each click checkpoint.
  await start.click().then(()=>cancel.waitFor());
  await cancel.click().then(()=>cancel.waitFor({state:'detached'}));
  expect(sent).toBe(false);
  await expect(input).toHaveValue(text);
  await expect(remove).toBeInViewport({ratio:1});
  await start.click().then(()=>allow.waitFor());
  await allow.click().then(()=>page.getByTestId('build-stage').waitFor());
  await expect(page.getByTestId('build-stage')).toHaveText('Building the game');
  await expect(page.getByRole('link',{name:'Play Board'})).toHaveAttribute('href','/game/'+game_code);
  await expect(page.getByTestId('conversation-history').getByRole('button',{name:'Delete conversation'})).toBeVisible();
  const attachment=page.getByTestId('conversation-history').getByRole('button',{name:notes.name,exact:true});
  await attachment.scrollIntoViewIfNeeded();
  await expect(attachment).toBeInViewport({ratio:1});
  const viewer=page.getByRole('dialog',{name:notes.name,exact:true});
  await attachment.click().then(()=>expect(viewer.getByText(contents,{exact:true})).toBeInViewport({ratio:1}));
  await expect(viewer.getByRole('link',{name:'Download '+notes.name})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-open-attachment.png')});
  await viewer.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(viewer).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Send reply',exact:true})).toBeInViewport({ratio:1});
  expect(requests).not.toContain('/me/game-builds');
});

test('Build remembers approval across devices until withdrawn, separately for each account',async({page,request,baseURL,browser},info)=>{
  if(!baseURL||!['localhost','127.0.0.1'].includes(new URL(baseURL).hostname))throw new Error('Loopback fixture required.');
  const alice=await createUser(request,'Alice with a long Build display name');
  const bob=await createUser(request,'Bob with a separate Build account');
  // Capture each fresh account only after both the editor and its history load.
  const openEmptyBuild=async(tab:typeof page)=>{
    const input=tab.getByRole('textbox',{name:'What game do you want to make?'});
    await tab.goto('/portal#build').then(()=>Promise.all([
      expect(input).toBeEditable(),
      expect(tab.getByText('No conversations yet.',{exact:true})).toBeVisible(),
    ]));
    return input;
  };
  await loginAs(page,alice);
  const draft=await openEmptyBuild(page);
  const allow=page.getByRole('button',{name:'Allow and send',exact:true});
  const requestApproval=async()=>{
    // Wait for the account lookup before measuring the dialog fade.
    await page.getByRole('button',{name:'Start conversation',exact:true}).click().then(()=>allow.waitFor());
    await expect(allow).toBeInViewport({ratio:1});
    await expect(page.getByRole('button',{name:'Cancel',exact:true})).toBeInViewport({ratio:1});
  };
  const close=page.getByRole('button',{name:'Close dialog',exact:true});
  await draft.fill('Show shorter move descriptions.');
  await requestApproval();
  await expect(page.getByText(/this and future Build conversations/)).toBeVisible();
  await page.screenshot({path:info.outputPath('build-initial-consent.png')});
  await allow.click().then(()=>page.getByTestId('conversation-history').getByText('Show shorter move descriptions.',{exact:true}).waitFor());
  await expect(page.getByTestId('conversation-history').getByText('Show shorter move descriptions.',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-approved-on-first-device.png')});
  const back=page.getByRole('button',{name:'Back to Build',exact:true});
  await back.click();
  const second=await browser.newContext({baseURL,viewport:page.viewportSize()!});
  const fresh=await second.newPage();
  await loginAs(fresh,alice);
  const previousRequest=fresh.getByText('Show shorter move descriptions.',{exact:true});
  await fresh.goto('/portal#build').then(()=>previousRequest.waitFor());
  await expect(previousRequest).toBeInViewport({ratio:1});
  await fresh.screenshot({path:info.outputPath('build-history-on-second-device.png')});
  await fresh.getByRole('textbox',{name:'What game do you want to make?'}).fill('Use larger text on the board.');
  const history=fresh.getByTestId('conversation-history');
  await fresh.getByRole('button',{name:'Start conversation',exact:true}).click()
    .then(()=>history.getByText('Use larger text on the board.',{exact:true}).waitFor());
  await expect(history).toContainText('Use larger text on the board.');
  await expect(history.getByText('Use larger text on the board.',{exact:true})).toBeInViewport({ratio:1});
  await fresh.screenshot({path:info.outputPath('build-approved-on-second-device.png')});
  await second.close();

  // A second account uses the same browser storage.
  const other=await page.context().newPage();
  await loginAs(other,bob);
  const otherDraft=await openEmptyBuild(other);
  await otherDraft.fill('Please improve the contrast.');
  await other.getByRole('button',{name:'Start conversation',exact:true}).click()
    .then(()=>other.getByRole('button',{name:'Allow and send',exact:true}).waitFor());
  await showFully(other.getByRole('button',{name:'Allow and send',exact:true}));
  await expect(other.getByRole('button',{name:'Cancel',exact:true})).toBeInViewport({ratio:1});
  await other.screenshot({path:info.outputPath('build-other-account-consent.png')});
  await other.close();

  await page.reload();
  await selectDrawerItem(page,'account');
  const reset=page.getByRole('button',{name:'Ask again next time',exact:true});
  const permissions=page.getByRole('button',{name:'Permissions',exact:true});
  await expect(permissions).toHaveAttribute('aria-expanded','false');
  await expect(reset).toHaveCount(0);
  await permissions.click();
  // Center between the identity and its consent control. Scrolling directly
  // to the control can leave the account name above the dialog viewport.
  const identity=page.getByRole('dialog').getByText(alice.display_name,{exact:true});
  await reset.waitFor();
  await showFully(page.getByRole('button',{name:'Edit profile',exact:true}));
  // A wrapped account name can leave the last few pixels of the expanded
  // permissions control clipped. Reveal just that edge, keeping both visible.
  await reset.evaluate(node=>node.scrollIntoView({block:'nearest',behavior:'instant'}));
  await expect(identity).toBeInViewport({ratio:1});
  await expect(reset).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-consent-active.png')});
  await reset.click().then(()=>reset.waitFor({state:'detached'}));
  await expect(reset).toHaveCount(0);
  await expect(permissions).toHaveCount(0);
  await expect(identity).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-consent-withdrawn.png')});
  await close.click();
  await draft.fill('Show the move number.');
  await requestApproval();
  await allow.scrollIntoViewIfNeeded();
  await expect(allow).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-renewed-consent.png')});
  await close.click();
  await expect(allow).toBeHidden();
  await draft.scrollIntoViewIfNeeded();
  await expect(draft).toHaveValue('Show the move number.');
  await expect(draft).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-retained-draft.png')});
  for(const text of ['Use larger text on the board.','Show shorter move descriptions.']){
    const previous=page.getByText(text,{exact:true});
    await showFully(page.getByRole('button',{name:'Delete conversation: '+text,exact:true}));
    await expect(previous).toBeInViewport({ratio:1});
  }
  await requestApproval();
  await expect(allow).toBeVisible();
});
