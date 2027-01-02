import {test,expect,type APIRequestContext,type Locator,type Page,type TestInfo} from '@playwright/test';
import {createGame,createUser as regularUser,loginAs as regularLogin,showFully,uniqueName} from './helpers';
import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';

async function createUser(request:APIRequestContext,name:string){
  const response=await request.post('/api/clubs/auth/guest',{data:{display_name:name}});
  expect(response.ok()).toBeTruthy();
  return response.json();
}
async function loginAs(page:Page,user:any){
  await page.addInitScript(account=>{
    if(window!==window.top)return;
    localStorage.setItem('buildplay.clubs.accounts.v1',JSON.stringify([account]));
    localStorage.setItem('buildplay.clubs.current-account.v1',account.id);
  },user);
}

test('regular and club sessions stay separate in one browser',async({page,request},info)=>{
  const regular=await regularUser(request,'Regular player');
  await regularLogin(page,regular);
  // The account button renders before the signed-in club list and landing art.
  const landingReady=()=>page.locator('main .hero img').evaluate((image:HTMLImageElement)=>image.decode());
  await page.goto('/clubs').then(landingReady);
  await expect(page.getByRole('button',{name:'Club sign in'})).toBeVisible();
  await page.screenshot({path:info.outputPath('clubs-signed-out.png')});
  await page.getByRole('button',{name:'Create a club'}).click();
  await page.getByLabel('Display name').fill('Club only');
  await page.getByText('Continue as guest').click().then(()=>expect(page.getByLabel('Club name')).toBeVisible());
  const club=await page.evaluate(()=>JSON.parse(localStorage.getItem('buildplay.clubs.accounts.v1')!)[0]);
  expect(club.id).not.toBe(regular.id);
  expect(club.password).not.toBe(regular.password);
  expect(await page.evaluate(()=>localStorage.getItem('game-platform.current-account.v1'))).toBe(regular.id);
  // Other journeys create games while this account returns to the Portal.
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const clubs=page.getByRole('link',{name:'My clubs'});
  await page.getByRole('button',{name:'Menu',exact:true}).click().then(()=>expect(clubs).toBeVisible());
  await showFully(clubs);
  await page.screenshot({path:info.outputPath('portal-my-clubs.png')});
  const account=page.getByRole('button',{name:/Club only/});
  await clubs.click().then(landingReady);
  await expect(account).toBeVisible();
  await expect(account).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('clubs-signed-in.png')});
  const dialog=page.getByRole('dialog');
  await account.click().then(()=>expect(dialog.getByRole('heading',{name:'Clubs account'})).toBeVisible());
  await expect(dialog.getByText('Club only',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByRole('button',{name:'Add email'})).toBeInViewport({ratio:1});
  await expect(dialog.getByRole('button',{name:'Sign out of Clubs'})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('clubs-account-menu.png')});
});

test('legacy club lookup and transfer failures stay inside the menu',async({page,request},info)=>{
  await regularLogin(page,await regularUser(request,'Regular player'));
  await stubAccountCatalog(page.context());
  const endpoint='**/me/legacy-clubs';
  const lookupError='Club lookup unavailable';
  const transferError='Club transfer unavailable';
  let available=false;
  await page.route(endpoint,route=>{
    if(route.request().method()==='POST')return route.fulfill({status:409,json:{detail:transferError}});
    return available ? route.fulfill({json:{available:true}}) : route.fulfill({status:404,json:{detail:lookupError}});
  });
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const menu=page.getByRole('button',{name:'Menu',exact:true});
  const drawer=page.getByTestId('portal-drawer');
  const close=drawer.getByRole('button',{name:'Close dialog',exact:true});
  const [response]=await Promise.all([page.waitForResponse(endpoint),menu.click()]);
  expect(response.request().method()).toBe('GET');
  expect(response.status()).toBe(404);
  await response.finished();
  const move=drawer.getByRole('button',{name:/Move my clubs/});
  await expect(move).toHaveCount(0);
  await expect(close).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('clubs-lookup-unavailable.png')});
  await close.click();
  await expect(page.getByText(lookupError)).toHaveCount(0);

  available=true;
  // Only the final drawer row changes between these three states.
  await menu.click().then(()=>showFully(move));
  await page.screenshot({path:info.outputPath('clubs-transfer-available.png')});
  const retry=drawer.getByRole('button',{name:'Retry moving my clubs',exact:true});
  await move.click().then(()=>showFully(retry));
  await page.screenshot({path:info.outputPath('clubs-transfer-retry.png')});
  await close.click();
  await expect(page.getByText(transferError)).toHaveCount(0);
});

// Keep the confirmation in the gallery, then capture the headings and
// controls beneath it after the club page dismisses it on its own.
async function expectConfirmation(page:Page,text:string){
  const message=page.locator('#message');
  await expect(message).toBeVisible();
  await expect(message).toHaveText(text);
  await expect(message).toBeHidden({timeout:7000});
}

async function captureRowConfirmation(page:Page,row:Locator,info:TestInfo,text:string,file:string){
  const notice=page.locator('#message');
  await expect(row).toBeFocused();
  await expect(row).toBeInViewport({ratio:1});
  await expect(notice).toBeVisible();
  await expect(notice).toHaveText(text);
  await expect(notice).toBeInViewport({ratio:1});
  expect(await row.evaluate(el=>el.getBoundingClientRect().bottom))
    .toBeLessThanOrEqual(await notice.evaluate(el=>el.getBoundingClientRect().top));
  if(info.project.name==='mobile')await expect(page.locator('.line:focus + #message')).toBeVisible();
  await page.screenshot({path:info.outputPath(file)});
}

test('standalone club and invitation use no Portal assets', async ({page,browser,baseURL,request},info) => {
  const assets:string[]=[];
  page.on('request',request=>assets.push(request.url()));
  const name=info.config.metadata.visualClubs
    ? `Visual Table ${info.project.name} ${info.repeatEachIndex}-${info.retry}` : uniqueName('Table');
  await page.goto('/clubs').then(()=>expect(page.getByRole('button',{name:'Create a club'})).toBeVisible());
  await page.getByRole('button',{name:'Create a club'}).click();
  await page.getByLabel('Display name').fill('Club host');
  await page.getByText('Continue as guest').click().then(()=>expect(page.getByLabel('Club name')).toBeVisible());
  await expect(page.getByLabel(/Meetings/)).toHaveCount(0);
  const create=page.getByRole('button',{name:'Create club',exact:true});
  if(info.project.name==='mobile')await expect(create).toBeInViewport({ratio:1});
  await page.getByLabel('Club name').fill(name);
  await showFully(create);
  await page.screenshot({path:info.outputPath('club-create-ready.png')});
  await create.click().then(()=>expect(page.getByText('1 member',{exact:true})).toBeVisible());
  await page.getByRole('button',{name:'Invite members'}).click()
    .then(()=>expect(page.locator('#qr canvas')).toBeVisible());
  await expect(page.locator('#qr canvas')).toBeInViewport({ratio:1});
  const link=await page.getByLabel('Share link').inputValue();
  expect(link).toContain('#invite=');
  expect(assets.some(url=>url.includes('/static/app/'))).toBe(false);
  await page.getByLabel('Close',{exact:true}).click();
  const guest=await browser.newPage({baseURL});
  try {
    await guest.goto(link).then(()=>expect(guest.getByLabel('Display name')).toBeVisible());
    await guest.getByLabel('Display name').fill('Club guest');
    await guest.getByText('Continue as guest').click().then(()=>expect(guest.getByRole('button',{name:'Join club'})).toBeVisible());
    await guest.getByRole('button',{name:'Join club'}).click()
      .then(()=>expect(guest.getByRole('button',{name:'Play',exact:true})).toBeVisible());
    await expectConfirmation(guest,'Saved');
    await guest.screenshot({path:info.outputPath('club-joined.png')});
    await page.reload().then(()=>expect(page.getByText('2 members',{exact:true})).toBeVisible());
    await page.getByRole('button',{name:'Members',exact:true}).click();
    await expect(page.getByText('Club guest',{exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    const title=uniqueName('Club fixture');
    const game=await createGame(request,title);
    await page.getByRole('button',{name:'Manage',exact:true}).click();
    await page.getByRole('button',{name:'Add game'}).click();
    await page.getByLabel('Find a game').fill(title);
    await expect(page.getByLabel('Choose a game')).toHaveValue(game);
    await page.screenshot({path:info.outputPath('club-game-selected.png')});
    await page.getByRole('button',{name:'Save game'}).click()
      .then(()=>expect(page.getByRole('main').getByText(title,{exact:true})).toBeVisible());
    const savedGame=page.locator('.line').filter({has:page.getByText(title,{exact:true})});
    await captureRowConfirmation(page,savedGame,info,'Club game saved.','club-game-confirmation.png');
    await expectConfirmation(page,'Club game saved.');
    await page.screenshot({path:info.outputPath('club-game-saved.png')});
    for(const member of [page,guest]){
      const seat=member===page?'host':'guest';
      const play=member.getByRole('button',{name:'Play',exact:true});
      await member.reload().then(()=>expect(play).toBeVisible());
      const selected=member.getByRole('combobox',{name:'Game',exact:true});
      await play.click().then(()=>expect(selected).toHaveValue(game));
      const find=member.getByRole('button',{name:'Find opponent'});
      // Centering just the button cuts the selected game off on phones.
      await showFully(member.locator('section').filter({has:find}));
      await expect(selected).toBeInViewport({ratio:1});
      await expect(find).toBeVisible();
      await expect(find).toBeInViewport({ratio:1});
      await member.screenshot({path:info.outputPath(`club-${seat}-find.png`)});
      if(member===guest){
        const join=member.getByRole('button',{name:'Join table',exact:true});
        const offer=member.locator('.line').filter({has:join});
        await expect(offer).toContainText(title);
        await showFully(offer);
        await expect(find).toBeInViewport({ratio:1});
        await member.screenshot({path:info.outputPath('club-guest-offer.png')});
      }
      await find.click().then(()=>expect(member.getByRole('button',{name:'Refresh',exact:true})).toBeVisible());
      // Check the dashboard's own scroll position before moving to the details below.
      const result=member===page ? member.getByRole('button',{name:'Close',exact:true})
        : member.getByRole('link',{name:'Open game'});
      const row=member.locator('.line').filter({has:result});
      await expect(row).toContainText(title);
      const resultText=member===page?'Waiting for more players.':'Game started.';
      await captureRowConfirmation(member,row,info,resultText,`club-${seat}-confirmation.png`);
      await expectConfirmation(member,resultText);
      await expect(row).toBeInViewport({ratio:1});
      await member.screenshot({path:info.outputPath(`club-${seat}-result.png`)});
      await showFully(member.getByText('2 members',{exact:true}));
    }
    const board=page.getByRole('link',{name:'Open game'});
    // Reload from the top so browser scroll restoration can't leave the
    // paired dashboard at Club details while the new game loads.
    await page.evaluate(()=>window.scrollTo({top:0,behavior:'instant'}));
    await page.reload().then(()=>expect(board).toHaveAttribute('href',/^\/portal\?club=[a-z0-9-]+#match=/));
    await expect(guest.getByRole('link',{name:'Open game'})).toHaveAttribute('href',(await board.getAttribute('href'))!);
    await expect(page.getByRole('banner')).toBeInViewport({ratio:1});
    await expect(board).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('club-host-dashboard.png')});
    await showFully(page.locator('.line').filter({has:board}));
    await page.screenshot({path:info.outputPath('club-host-paired.png')});
    expect(assets.some(url=>url.includes('/static/app/'))).toBe(false);
  } finally {await guest.close();}
});

test('an organizer can review a club before claiming and stays signed in', async ({page,request},info) => {
  const organizer=await createUser(request,'Practice host');
  const slug='setup-'+crypto.randomUUID();
  const endpoint='/api/clubs/'+slug;
  const profile={name:'Practice group',description:'Pair up for friendly games.',color:'blue'};
  const created=await request.post('/api/clubs',{
    headers:{'X-User-Id':organizer.id,'X-User-Password':organizer.password},
    data:{...profile,slug}
  });
  expect(created.ok()).toBeTruthy();
  const key='x'.repeat(43);
  let claims=0;
  await page.route('**'+endpoint+'/preview',async route=>{
    expect(route.request().postDataJSON()).toEqual({key});
    await route.fulfill({json:{profile,games:[{name:'Practice',sizes:[2],rules:'Play in pairs.'}],
      notice:'Welcome to the club.',expires:2000000000,recipient:'a…@example.org'}});
  });
  await page.route('**'+endpoint+'/claim',async route=>{
    expect(route.request().postDataJSON()).toEqual({key});
    claims++;
    await route.fulfill({json:{user_id:organizer.id,display_name:organizer.display_name,
      account_type:"club",password:organizer.password,linked_accounts:[]}});
  });
  const claim=page.getByRole('button',{name:'Claim club',exact:true});
  await page.goto('/clubs/'+slug+'#claim='+key).then(()=>expect(claim).toBeVisible());
  await expect(page.getByText('Welcome to the club.',{exact:true})).toBeVisible();
  await expect(page.getByText('Play in pairs.',{exact:true})).toBeVisible();
  expect(page.url()).not.toContain(key);
  await page.screenshot({path:info.outputPath('club-organizer-preview.png')});
  // The expiry is below the initial phone viewport.
  await showFully(page.locator('section').filter({has:claim}));
  await expect(page.getByText(/^Invitation expires /)).toBeInViewport({ratio:1});
  await expect(page.getByText(/^Invitation expires /)).toHaveText(/\d+:\d{2}/);
  await expect(claim).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-organizer-claim.png')});
  expect(claims).toBe(0);

  // Claim reloads the document. Wait for the signed-in dashboard before
  // the gallery reads its controls, then prove it survives another reload.
  const invite=page.getByRole('button',{name:'Invite members'});
  const manage=page.getByRole('button',{name:'Manage',exact:true});
  await page.evaluate(()=>window.scrollTo({top:0,behavior:'instant'}));
  await claim.click().then(()=>expect(invite).toBeVisible());
  await expect(invite).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-organizer-signed-in.png')});
  await page.reload().then(()=>expect(manage).toBeVisible());
  await expect(manage).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-organizer-reloaded.png')});
  expect(claims).toBe(1);
});

async function createClubWithPlayer(request:APIRequestContext,slug='events-'+crypto.randomUUID()){
  const owner=await createUser(request,'Club owner');
  const player=await createUser(request,'Club player');
  const game=await createGame(request,uniqueName('Club game'));
  const endpoint='/api/clubs/'+slug;
  const headers=(user:typeof owner)=>({'X-User-Id':user.id,'X-User-Password':user.password});
  const post=async(user:typeof owner,data:object,path=endpoint)=>{
    const response=await request.post(path,{headers:headers(user),data});
    expect(response.ok(),await response.text()).toBeTruthy();
  };
  await post(owner,{slug,name:'Club events',privacy:'public'},'/api/clubs');
  await post(player,{action:'join'});
  await post(owner,{action:'game',game});
  const read=async(user:typeof owner)=>(await request.get(endpoint,{headers:headers(user)})).json();
  return {owner,player,game,slug,post,read};
}

test('both invitation buttons check for a reset or lost access before showing a private link',async({page,request},info)=>{
  const address=info.config.metadata.visualClubs
    ? `visual-invite-${info.project.name}-${info.repeatEachIndex}-${info.retry}` : undefined;
  const {owner,player,slug,post,read}=await createClubWithPlayer(request,address);
  const target=(await read(player)).member;
  await post(owner,{action:'role',target,role:'admin'});
  await post(owner,{action:'profile',profile:{name:'Club events',privacy:'private'}});
  await page.clock.install();
  await loginAs(page,player);
  const manage=page.getByRole('button',{name:'Manage',exact:true});
  await page.goto('/clubs/'+slug).then(()=>expect(manage).toBeVisible());
  await manage.click();
  const draft=page.getByLabel('Welcome and club rules');
  await draft.fill('Still editing');
  const invite=page.getByRole('button',{name:'Invite',exact:true});
  const hero=page.getByRole('button',{name:'Invite members'});
  const link=page.getByLabel('Share link');
  const qr=page.locator('#qr canvas');
  let previous=(await read(owner)).invite;
  let previousCode='';
  for(const button of [invite,hero]){
    await post(owner,{action:'rotate'});
    const current=(await read(owner)).invite;
    expect(Boolean(current) && current!==previous).toBe(true);
    previous=current;
    await button.click().then(()=>expect(qr).toBeVisible());
    await expect(qr).toBeInViewport({ratio:1});
    expect((await link.inputValue()).endsWith('#invite='+current)).toBe(true);
    const code=await qr.evaluate(el=>(el as HTMLCanvasElement).toDataURL());
    expect(code!==previousCode).toBe(true);
    previousCode=code;
    await page.screenshot({path:info.outputPath(button===invite?'invite-manage.png':'invite-header.png')});
    await page.keyboard.press('Escape');
    await expect(link).toHaveCount(0);
    await expect(draft).toHaveValue('Still editing');
  }
  const message=page.locator('#message');
  async function captureNotice(anchor:string,file:string){
    await expect(page.locator(anchor)).toBeFocused();
    await expect(page.locator(anchor+' + #message')).toHaveCSS('position','static');
    await expect(page.locator(anchor)).toBeInViewport({ratio:1});
    await expect(message).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(file)});
  }
  // Keep notices visible through the gallery captures, including the footer.
  await page.clock.pauseAt(new Date(await page.evaluate(()=>Date.now()+1000)));
  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'Reset link'}).click()
    .then(()=>expect(message).toHaveText('Private link reset. The previous link no longer works.'));
  const reset=(await read(owner)).invite;
  expect(Boolean(reset) && reset!==previous).toBe(true);
  await expect(draft).toHaveValue('Still editing');
  await captureNotice('#invitations','invite-reset.png');

  await page.route('**/api/clubs/'+slug,route=>route.fulfill({
    status:503,json:{detail:'Unable to check invitations.'},
  }),{times:1});
  await hero.click().then(()=>expect(message).toHaveText('Unable to check invitations.'));
  await expect(link).toHaveCount(0);
  await expect(draft).toHaveValue('Still editing');
  await captureNotice('#club-sections','invite-read-failed.png');

  await post(owner,{action:'role',target,role:'member'});
  await invite.click().then(()=>expect(message).toContainText('Only the owner and admins'));
  await expect(link).toHaveCount(0);
  await expect(hero).toHaveCount(0);
  await expect(invite).toHaveCount(0);
  await expect(manage).toHaveCount(0);
  await captureNotice('#club-sections','invite-access-lost.png');
  await page.evaluate(()=>window.scrollTo(0,document.documentElement.scrollHeight));
  const privacy=page.getByRole('link',{name:'Privacy',exact:true});
  await expect(privacy).toBeInViewport({ratio:1});
  expect(await message.evaluate(el=>el.getBoundingClientRect().bottom))
    .toBeLessThanOrEqual(await privacy.evaluate(el=>el.getBoundingClientRect().top));
  await page.screenshot({path:info.outputPath('invite-access-lost-footer.png')});
  await page.clock.fastForward(5000);
  await expect(message).toBeHidden();
  await expect(page.locator('#club-sections')).toBeFocused();
});

test('Members refreshes role labels and removal controls on focus and while open',async({page,request},info)=>{
  const {owner,player,slug,post,read}=await createClubWithPlayer(request);
  const admin=await createUser(request,'Club admin');
  await post(admin,{action:'join'});
  const viewer=(await read(admin)).member;
  const target=(await read(player)).member;
  await post(owner,{action:'role',target:viewer,role:'admin'});
  await page.clock.install();
  await loginAs(page,admin);
  const members=page.getByRole('button',{name:'Members',exact:true});
  await page.goto('/clubs/'+slug).then(()=>expect(members).toBeVisible());
  await members.click();
  const row=page.locator('.line').filter({has:page.getByText('Club player',{exact:true})});
  const remove=row.getByRole('button',{name:'Remove'});
  const manage=page.getByRole('button',{name:'Manage',exact:true});
  await expect(manage).toBeVisible();
  await expect(row).toContainText('member · joined');
  await expect(remove).toBeVisible();
  await page.screenshot({path:info.outputPath('members-admin.png')});

  await post(owner,{action:'role',target,role:'director'});
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await expect(row).toContainText('director · joined');
  await expect(remove).toHaveCount(0);
  await expect(manage).toBeVisible();
  await page.screenshot({path:info.outputPath('members-director-on-focus.png')});

  await post(owner,{action:'role',target,role:'member'});
  await page.clock.fastForward(31000);
  await expect(row).toContainText('member · joined');
  await expect(remove).toBeVisible();
  // The restored action looks like the initial roster. Keep both checkpoints.
  await page.screenshot({path:info.outputPath('members-remove-restored.png')});

  await post(owner,{action:'role',target:viewer,role:'member'});
  await page.clock.fastForward(31000);
  await expect(manage).toHaveCount(0);
  await expect(remove).toHaveCount(0);
  await expect(row).toBeVisible();
  await expect(page.locator('.line').filter({hasText:'Club admin (you)'})).toContainText('member · joined');
  await page.screenshot({path:info.outputPath('members-viewer-demoted.png')});
});

test('refreshing and clearing published Quick notes keep the unsent draft',async({page,request},info)=>{
  const {owner,player,slug,post,read}=await createClubWithPlayer(request);
  await loginAs(page,owner);
  const input=page.getByLabel('Last 10 notes only');
  const notes=page.locator('section').filter({has:input});
  const draft='Anyone free after dinner?';
  await page.goto('/clubs/'+slug).then(()=>expect(input).toBeVisible());
  // Filling alone scrolls just the text into view. Show the whole card so
  // the published note, draft and actions can be checked together.
  await showFully(notes);
  await input.fill(draft);
  await page.screenshot({path:info.outputPath('club-notes-draft.png')});
  await post(player,{action:'chat',text:'Earlier note'});
  const earlier=page.getByText('Earlier note',{exact:true});
  await page.getByRole('button',{name:'Refresh',exact:true}).click()
    .then(()=>expect(earlier).toBeVisible()).then(()=>showFully(notes));
  await expect(input).toHaveValue(draft);
  await page.screenshot({path:info.outputPath('club-notes-refreshed.png')});

  page.once('dialog',dialog=>dialog.accept());
  await page.getByRole('button',{name:'Clear notes',exact:true}).click()
    .then(()=>expect(earlier).toHaveCount(0)).then(()=>showFully(notes));
  await expect(input).toHaveValue(draft);
  expect((await read(player)).chat).toEqual([]);
  await expectConfirmation(page,'Saved');
  await page.screenshot({path:info.outputPath('club-notes-cleared.png')});
  await page.getByRole('button',{name:'Post',exact:true}).click()
    .then(()=>expect(notes.getByText(draft,{exact:true})).toBeVisible()).then(()=>showFully(notes));
  await expect(input).toHaveValue('');
  await expectConfirmation(page,'Saved');
  await page.screenshot({path:info.outputPath('club-notes-posted.png')});
});

test('Play shows private challenges on refresh without losing a draft',async({page,request},info)=>{
  const {owner,player,game,slug,post,read}=await createClubWithPlayer(request);
  const target=(await read(player)).member;
  const host=(await read(owner)).member;
  await page.clock.install();
  await loginAs(page,player);
  const play=page.getByRole('button',{name:'Play',exact:true});
  await page.goto('/clubs/'+slug).then(()=>expect(play).toBeVisible());
  const opponent=page.getByRole('combobox',{name:'Opponent',exact:true});
  const pace=page.getByRole('combobox',{name:'Pace',exact:true});
  await play.click().then(()=>expect(pace).toBeVisible());
  // Keep the focused opponent and the challenge action together on short screens.
  const draft=page.locator('section').filter({has:pace});
  await showFully(draft);
  await pace.selectOption('3600');
  await opponent.selectOption(host);
  await opponent.focus();
  await expect(page.getByText('Your opponent can accept or decline under Open tables.')).toBeVisible();
  await expect(page.getByRole('button',{name:'Find opponent'})).toBeHidden();
  await expect(page.getByText('No open tables right now.')).toBeVisible();

  await post(owner,{action:'offer',game,target});
  await page.clock.fastForward(31000);
  const decline=page.getByRole('button',{name:'Decline',exact:true});
  await expect(decline).toBeVisible();
  await expect(opponent).toBeFocused();
  await expect(opponent).toHaveValue(host);
  await expect(pace).toHaveValue('3600');
  // The incoming offer is below the draft. Show both without moving focus.
  const challenge=page.getByRole('button',{name:'Challenge',exact:true});
  await showFully(draft);
  await expect(challenge).toBeInViewport({ratio:1});
  await expect(pace).toBeInViewport({ratio:1});
  await expect(opponent).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-challenge-draft.png')});
  const tables=page.locator('section').filter({has:page.getByRole('heading',{name:'Open tables',exact:true})});
  await showFully(tables);
  await expect(decline).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Accept',exact:true})).toBeInViewport({ratio:1});
  await expect(opponent).toBeFocused();
  await page.screenshot({path:info.outputPath('club-challenge-incoming.png')});
  await decline.click().then(()=>expect(decline).toBeHidden());
  const status=page.getByRole('status');
  await expect(status).toHaveText('Challenge declined.');
  await expect(tables).toBeFocused();
  await page.clock.fastForward(5000);
  await expect(status).toBeHidden();

  // Declining the incoming challenge must not reset our own unsent draft.
  await expect(opponent).toHaveValue(host);
  await expect(pace).toHaveValue('3600');
  await showFully(draft);
  await page.screenshot({path:info.outputPath('club-challenge-after-decline.png')});
  await challenge.click().then(()=>expect(status).toHaveText('Challenge sent.'));
  const sent=page.locator('.line').filter({has:page.getByRole('button',{name:'Close',exact:true})});
  await captureRowConfirmation(page,sent,info,'Challenge sent.','club-challenge-confirmation.png');
  await page.clock.fastForward(5000);
  await expect(status).toBeHidden();
  const close=page.getByRole('main').getByRole('button',{name:'Close',exact:true});
  await play.click().then(()=>expect(close).toBeVisible());
  await showFully(tables);
  await expect(close).toBeInViewport({ratio:1});
  await expect(tables).toContainText('1 hour per move');
  await expect(sent).toContainText(/closes .*\d+:\d{2}/);
  await page.screenshot({path:info.outputPath('club-challenge-sent.png')});
  const [offer]=(await read(owner)).offers;
  expect(offer.target).toBe(host);
  expect(offer.clock).toBe(3600);
  await post(owner,{action:'cancel_table',target:offer.id});
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await expect(close).toBeHidden();
  const empty=page.getByText('No open tables right now.');
  await expect(empty).toBeVisible();
  await showFully(tables);
  await expect(empty).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-challenge-cleared.png')});
});

test('Home and Play follow the focused game through a turn change and completion',async({page,request},info)=>{
  const {player,game,slug,read}=await createClubWithPlayer(request);
  const data=await read(player);
  const table={game:data.games[game],players:Object.keys(data.members),clock:0};
  const current={...table,id:'current',turn:false};
  const other={...table,id:'other',turn:true};
  data.tables=[current,other];
  await page.clock.install();
  await page.route('**/api/clubs/'+slug,route=>route.fulfill({json:data}));
  await loginAs(page,player);
  await page.goto('/clubs/'+slug);
  const games=page.locator('#your-games');
  const board=page.locator('#board-current a');
  const first=games.getByRole('link',{name:/Open game/}).first();
  for (const section of ['Home','Play']) {
    if (section==='Play') await page.getByRole('button',{name:'Play',exact:true}).click();
    await expect(first).toHaveAttribute('href',/#match=other$/);
    // Enter by keyboard so the focus outline is visible even after clicking Play.
    await board.scrollIntoViewIfNeeded();
    await first.press('Tab');
    await expect(board).toBeFocused();
    await expect(page.locator('#board-current a:focus-visible')).toBeVisible();
    await expect(board).toBeInViewport({ratio:1});
    const prefix='club-'+section.toLowerCase();
    await page.screenshot({path:info.outputPath(prefix+'-waiting.png')});
    if (section==='Home') {
      data.notice='The next round starts tomorrow';
      await page.clock.fastForward(31000);
      await expect(page.getByText(data.notice)).toBeVisible();
      await expect(board).toBeFocused();
      await expect(board).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('club-home-notice-focus.png')});
    }
    current.turn=true;
    await page.clock.fastForward(31000);
    await expect(first).toHaveAttribute('href',/#match=current$/);
    await expect(board).toBeFocused();
    await expect(page.locator('#board-current a:focus-visible')).toBeVisible();
    await expect(board).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(prefix+'-turn.png')});

    data.tables=[other];
    await page.clock.fastForward(31000);
    await expect(board).toHaveCount(0);
    await expect(games).toBeFocused();
    await expect(first).toHaveAttribute('href',/#match=other$/);
    await expect(page.locator('#your-games:focus-visible')).toBeVisible();
    // Preserve the focus handoff before centering the list. At gallery scale
    // the remaining row can look like the earlier two-game layout.
    await expect(games).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(prefix+'-completion-focus.png')});
    await showFully(games);
    await page.screenshot({path:info.outputPath(prefix+'-completed.png')});
    if (section==='Home') {
      current.turn=false;
      data.tables=[current,other];
      await page.clock.fastForward(31000);
      await expect(board).toBeVisible();
      await expect(games).toBeFocused();
      await showFully(games);
      await page.screenshot({path:info.outputPath('club-home-games-restored.png')});
    }
  }
});

test('polling keeps keyboard focus on the same challenge on Home and Play',async({page,request},info)=>{
  const {owner,player,game,slug,post,read}=await createClubWithPlayer(request);
  const target=(await read(player)).member;
  await post(owner,{action:'offer',game,target,clock:3600});
  const [first]=(await read(player)).offers;
  await page.clock.install();
  await loginAs(page,player);
  const offer=page.locator('#offer-'+first.id);
  const decline=offer.getByRole('button',{name:'Decline'});
  await page.goto('/clubs/'+slug).then(()=>decline.waitFor());
  await offer.getByRole('button',{name:'Accept'}).press('Tab');
  await expect(decline).toBeFocused();
  await expect(decline).toBeInViewport({ratio:1});
  // A new notice confirms that Home actually refreshed with the same offer.
  await post(owner,{action:'notice',text:'Registration starts tomorrow'});
  await page.clock.fastForward(31000);
  await expect(page.getByText('Registration starts tomorrow')).toBeVisible();
  await expect(decline).toBeFocused();
  await expect(decline).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-home-challenge-poll.png')});

  await page.getByRole('button',{name:'Play',exact:true}).click();
  await offer.getByRole('button',{name:'Accept'}).press('Tab');
  await expect(decline).toBeFocused();
  await expect(decline).toBeInViewport({ratio:1});
  await post(owner,{action:'offer',game,target,clock:86400});
  await page.clock.fastForward(31000);
  const actions=page.getByRole('button',{name:'Decline'});
  await expect(actions).toHaveCount(2);
  await expect(decline).toBeFocused();
  await expect(decline).toBeInViewport({ratio:1});
  // After checking the restored focus, show both offers together.
  const tables=page.locator('#open-tables');
  await tables.scrollIntoViewIfNeeded();
  await expect(tables).toBeInViewport({ratio:1});
  await expect(decline).toBeFocused();
  await page.screenshot({path:info.outputPath('club-play-two-challenges.png')});
  await post(owner,{action:'cancel_table',target:first.id});
  await page.clock.fastForward(31000);
  await expect(decline).toHaveCount(0);
  await expect(actions).toHaveCount(1);
  await expect(tables).toBeFocused();
  await expect(actions).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-play-remaining-challenge.png')});
});

test('accepting a withdrawn challenge leaves focus on the refreshed tables without an error report prompt',async({page,request},info)=>{
  const {owner,player,game,slug,post,read}=await createClubWithPlayer(request);
  const target=(await read(player)).member;
  await post(owner,{action:'offer',game,target});
  const [offer]=(await read(player)).offers;
  await page.clock.install();
  await loginAs(page,player);
  const accept=page.getByRole('button',{name:'Accept',exact:true});
  await page.goto('/clubs/'+slug).then(()=>expect(accept).toBeVisible());
  const note=page.locator('[data-form=chat] input');
  await note.fill('Unsent draft');
  await accept.focus();
  // Keep the real notice visible while the gallery records both positions.
  await page.clock.pauseAt(new Date(await page.evaluate(()=>Date.now()+1000)));
  await post(owner,{action:'cancel_table',target:offer.id});
  const response=page.waitForResponse(r=>r.url().endsWith('/api/clubs/'+slug) && r.request().method()==='POST');
  const status=page.getByRole('status');
  await accept.press('Enter').then(()=>expect(status).toHaveText('Table unavailable.'));
  expect((await response).status()).toBe(404);
  await expect(page.locator('#open-tables')).toBeFocused();
  await expect(accept).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Decline',exact:true})).toHaveCount(0);
  await expect(page.locator('[data-bug-overlay]')).toBeHidden();
  await expect(note).toHaveValue('Unsent draft');
  await expect(status).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-table-unavailable.png')});
  if(info.project.name==='mobile'){
    await expect(page.locator('#open-tables:focus + #message')).toBeVisible();
    // Bring the full form into the shot without moving keyboard focus.
    const submit=page.getByRole('button',{name:'Post',exact:true});
    await page.locator('section').filter({has:submit}).evaluate(el=>el.scrollIntoView({block:'end'}));
    await expect(submit).toBeInViewport({ratio:1});
    await expect(status).toBeInViewport({ratio:1});
    expect(await status.evaluate(el=>el.getBoundingClientRect().bottom))
      .toBeLessThanOrEqual(await note.evaluate(el=>el.getBoundingClientRect().top));
    await page.screenshot({path:info.outputPath('club-table-unavailable-draft.png')});
  }
  await page.clock.fastForward(5000);
  await expect(status).toBeHidden();
  await expect(page.locator('#open-tables')).toBeFocused();
  await expect(note).toHaveValue('Unsent draft');
});

test('opening registration focuses the new event even when names repeat',async({page,request},info)=>{
  const {owner,game,slug,post}=await createClubWithPlayer(request);
  const start=Math.floor(Date.now()/1000)+86400;
  for(const text of ['Cup','League A','League B','League C']){
    await post(owner,{action:'event',game,start,text,format:'knockout'});
  }
  await loginAs(page,owner);
  const events=page.getByRole('button',{name:'Events',exact:true});
  const schedule=page.getByRole('button',{name:'Schedule competition',exact:true});
  const name=page.getByLabel('Event name');
  await page.goto('/clubs/'+slug).then(()=>expect(events).toBeVisible());
  await events.click().then(()=>expect(schedule).toBeVisible());
  await schedule.click().then(()=>expect(name).toBeVisible());
  await name.fill('Cup');
  await page.getByRole('combobox',{name:'Format',exact:true}).selectOption('round');
  // Check the whole form before Playwright can scroll the submit button into view.
  const open=page.getByRole('button',{name:'Open registration',exact:true});
  await expect(name).toBeInViewport({ratio:1});
  await expect(open).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-registration-ready.png')});
  const created=page.locator('section.card').filter({has:page.getByRole('heading',{name:'Cup',exact:true})})
    .filter({hasText:'Round robin'});
  await open.click().then(()=>expect(created).toBeFocused());
  await expect(created.getByRole('button',{name:'Register',exact:true})).toBeInViewport({ratio:1});
  const confirmation=page.getByRole('status');
  await expect(confirmation).toHaveText('Registration opened.');
  await expect(confirmation).toBeInViewport({ratio:1});
  const privacy=page.getByRole('link',{name:'Privacy',exact:true});
  await expect(privacy).toBeInViewport({ratio:1});
  const link=await privacy.boundingBox();
  const notice=await confirmation.boundingBox();
  expect(link && notice && (link.x+link.width<=notice.x || link.y+link.height<=notice.y)).toBe(true);
  await page.screenshot({path:info.outputPath('club-registration-confirmation.png')});
  await expect(page.locator('#message')).toBeHidden({timeout:7000});
  await expect(created).toBeInViewport({ratio:1});
  const count=created.getByText('0/32 players',{exact:true});
  await expect(count).toBeInViewport({ratio:1});
  if(info.project.name==='mobile'){
    const date=created.getByText(/^Starts /);
    await expect(date).toBeInViewport({ratio:1});
    const {top,height,lineHeight}=await count.evaluate(el=>{
      const rect=el.getBoundingClientRect();
      return {top:rect.top,height:rect.height,lineHeight:parseFloat(getComputedStyle(el).lineHeight)};
    });
    expect(height).toBeLessThanOrEqual(lineHeight);
    expect(top).toBeGreaterThanOrEqual(await date.evaluate(el=>el.getBoundingClientRect().bottom));
  }
  await page.screenshot({path:info.outputPath('club-registration-open.png')});
});

test('stopping repeats keeps the event focused and cancelling returns focus to scheduling',async({page,request})=>{
  const {owner,game,slug,post}=await createClubWithPlayer(request);
  const start=Math.floor(Date.now()/1000)+86400;
  await post(owner,{action:'event',game,start,text:'Weekly Cup',repeat:'weekly'});
  await loginAs(page,owner);
  const events=page.getByRole('button',{name:'Events',exact:true});
  await page.goto('/clubs/'+slug).then(()=>expect(events).toBeVisible());
  const cup=page.locator('section.card').filter({has:page.getByRole('heading',{name:'Weekly Cup'})});
  const status=page.getByRole('status');
  await events.click().then(()=>expect(cup).toContainText('Repeats weekly'));
  await cup.getByRole('button',{name:'Stop repeating'}).click().then(()=>expect(cup).toBeFocused());
  await expect(status).toHaveText('This event won’t repeat.');
  await expect(cup).not.toContainText('Repeats weekly');
  await expect(cup.getByRole('button',{name:'Register',exact:true})).toBeInViewport();
  await expect(cup.getByRole('button',{name:'Stop repeating'})).toHaveCount(0);

  page.once('dialog',dialog=>dialog.accept());
  await cup.getByRole('button',{name:'Cancel event'}).click().then(()=>expect(cup).toHaveCount(0));
  await expect(status).toHaveText('Event cancelled.');
  await expect(page.getByRole('button',{name:'Schedule competition'})).toBeFocused();
});

test('refreshing Events keeps collapsed divisions and summary focus while updating registration',async({page,request},info)=>{
  const {owner,player,game,slug,post,read}=await createClubWithPlayer(request);
  const start=Math.floor(Date.now()/1000)+86400;
  await post(owner,{action:'event',game,start,text:'League',format:'league',divisions:2});
  const target=(await read(owner)).events[0].id;
  for(const user of [owner,player])await post(user,{action:'register',target});
  for(const name of ['Third player','Fourth player']){
    const user=await createUser(request,name);
    await post(user,{action:'join'});
    await post(user,{action:'register',target});
  }
  await post(owner,{action:'start',target});
  await page.clock.install();
  await loginAs(page,player);
  await page.goto('/clubs/'+slug);
  await page.getByRole('button',{name:'Events',exact:true}).click();
  const first=page.locator('summary').filter({hasText:'Division 1'});
  const second=page.locator('summary').filter({hasText:'Division 2'});
  await first.focus();
  await first.press('Enter');
  await expect(page.locator('details:not([open]) > summary')).toHaveText('Division 1 · Round 1');

  await post(owner,{action:'event',game,start,text:'Next cup',format:'knockout'});
  await page.clock.fastForward(31000);
  const cup=page.locator('section.card').filter({has:page.getByRole('heading',{name:'Next cup'})});
  await expect(cup).toContainText('0/32 players');
  await expect(cup.locator('.event-start')).toHaveText(/^Starts .*\d+:\d{2}/);
  await expect(first).toBeFocused();
  await expect(page.locator('details[open] > summary')).toHaveText('Division 2 · Round 1');
  // The new event is below the league. Record the focused summary before
  // scrolling, then restore the reader's position for the next refresh.
  await expect(first).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-division-after-poll.png')});
  const top=await page.evaluate(()=>window.scrollY);
  await showFully(cup);
  await expect(cup.getByText('0/32 players',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-cup-after-poll.png')});
  await page.evaluate(y=>window.scrollTo(0,y),top);

  const next=(await read(owner)).events.find((e:{name:string})=>e.name==='Next cup');
  await post(owner,{action:'register',target:next.id});
  await second.focus();
  await page.evaluate(()=>window.dispatchEvent(new Event('focus')));
  await expect(cup).toContainText('1/32 players');
  await expect(second).toBeFocused();
  await expect(page.locator('details:not([open]) > summary')).toHaveText('Division 1 · Round 1');
  await expect(second).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-division-after-focus.png')});
  await showFully(cup);
  await expect(cup.getByText('1/32 players',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-cup-after-focus.png')});
});

test('Events advances while an earlier round is open and returns focus when the season ends',async({page,request},info)=>{
  const {player,game,slug,read}=await createClubWithPlayer(request);
  const data=await read(player);
  const players=Object.keys(data.members);
  const pair={players,result:'win',winner:data.member};
  const cup={
    id:'cup',name:'Cup',game:data.games[game],status:'playing',format:'knockout',
    entrants:players,repeat:'once',clock:86400,
    groups:[{round:2,pairs:[{players,match:'current'}],history:[{round:1,pairs:[pair]}]}],
  };
  data.events=[cup];
  data.tables=[{event:cup.id,id:'current',players,game:cup.game,turn:false}];
  await page.clock.install();
  await page.route('**/api/clubs/'+slug,route=>route.fulfill({json:data}));
  await loginAs(page,player);
  await page.goto('/clubs/'+slug);
  const events=page.getByRole('button',{name:'Events',exact:true});
  await events.click();
  const board=page.getByRole('link',{name:/Open game/});
  await board.focus();
  data.tables[0].turn=true;
  await page.clock.fastForward(31000);
  await expect(page.getByText('Your turn',{exact:true})).toBeVisible();
  await expect(board).toBeFocused();
  data.tables[0].id='replay';
  cup.groups[0].pairs[0].match='replay';
  await page.clock.fastForward(31000);
  await expect(board).toHaveAttribute('href','/portal?club='+slug+'#match=replay');
  await expect(page.locator('#event-cup')).toBeFocused();

  const first=page.getByText('Round 1',{exact:true});
  await first.focus();
  await first.press('Enter');
  const result=page.locator('details details[open] .line');
  await expect(result).toBeVisible();
  // The summary can receive focus at the viewport edge with its result below it.
  await showFully(result);
  await expect(first).toBeFocused();
  await expect(first).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-round-before-advance.png')});

  data.tables=[];
  cup.groups[0].round=3;
  cup.groups[0].history.push({round:2,pairs:[pair]});
  await page.clock.fastForward(31000);
  await expect(page.getByText('Round 3',{exact:true})).toBeVisible();
  await expect(first).toBeFocused();
  await expect(result).toBeVisible();
  await expect(page.locator('details details:not([open]) > summary')).toHaveText('Round 2');
  await showFully(result);
  await expect(first).toBeInViewport({ratio:1});
  await expect(page.getByText('Round 3',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Round 2',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-round-after-advance.png')});

  data.events=[];
  data.latest=cup.id;
  await page.clock.fastForward(31000);
  await expect(page.getByText('No upcoming events yet.')).toBeVisible();
  await expect(events).toBeFocused();
  await expect(events).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-season-ended.png')});
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button',{name:'Standings',exact:true})).toBeFocused();
});

test('Home shortcuts reveal the section heading and keep keyboard navigation in order',async({page,request},info)=>{
  const {player,slug,read,game:gameId}=await createClubWithPlayer(request);
  const data=await read(player);
  const rows=Array.from({length:20},(_,i)=>({name:'Player '+(i+1),wins:1,draws:0,losses:0,points:3}));
  await page.route('**/api/clubs/'+slug,route=>route.fulfill({json:{...data,rankings:{all:rows}}}));
  if(info.project.name==='mobile')await page.setViewportSize({width:320,height:568});
  await loginAs(page,player);
  await page.goto('/clubs/'+slug);
  const home=page.getByRole('button',{name:'Home',exact:true});
  for(const [shortcut,heading] of [['View standings','Club standings'],['Find a game','Play a clubmate']]){
    const button=page.getByRole('button',{name:shortcut,exact:true});
    await button.evaluate(el=>el.scrollIntoView({block:'center'}));
    await button.press('Enter');
    const title=page.getByRole('heading',{name:heading,exact:true});
    await expect(title).toBeFocused();
    await expect(title).toBeInViewport({ratio:1});
    expect(await title.evaluate(el=>parseFloat(getComputedStyle(el).outlineOffset))).toBeGreaterThan(0);
    const game=page.getByRole('combobox',{name:'Game',exact:true});
    await expect(game).toBeInViewport({ratio:1});
    const section=shortcut==='View standings'?'standings':'play';
    await expect(game).toHaveValue(section==='standings'?'all':gameId);
    await expect(game).toHaveCSS('text-overflow','ellipsis');
    await page.screenshot({path:info.outputPath(`shortcut-${section}-heading.png`)});
    await page.keyboard.press('Tab');
    await expect(game).toBeFocused();
    await page.screenshot({path:info.outputPath(`shortcut-${section}-game.png`)});
    await home.press('Enter');
    await expect(home).toBeFocused();
    await page.screenshot({path:info.outputPath(`shortcut-${section}-home.png`)});
    await page.keyboard.press('Tab');
    await expect(page.getByRole('button',{name:'Play',exact:true})).toBeFocused();
    await page.screenshot({path:info.outputPath(`shortcut-${section}-next-tab.png`)});
  }
});

test('filtering standings keeps keyboard focus and expanded season rounds',async({page,request},info)=>{
  const {player,game,slug,read}=await createClubWithPlayer(request);
  const data=await read(player);
  const row={name:'Club player',wins:1,draws:0,losses:0,points:3};
  const endpoint='/api/clubs/'+slug;
  await page.clock.install();
  let newest='cup';
  await page.route('**'+endpoint,route=>route.fulfill({json:{
    ...data,latest:newest,rankings:{all:[row],[game]:[{...row,elo:1212}]},
  }}));
  const players=Object.keys(data.members);
  const pair={players,result:'win',winner:data.member};
  await page.route('**'+endpoint+'/season/cup',route=>route.fulfill({json:{
    id:'cup',name:'Cup',status:'completed',ended:1700000000,game:data.games[game],
    format:'knockout',clock:0,entrants:players,groups:[{
      round:2,pairs:[pair],history:[{round:1,pairs:[pair]}],champion:data.member,
    }],
  }}));
  await loginAs(page,player);
  await page.goto('/clubs/'+slug);
  await page.getByRole('button',{name:'Standings',exact:true}).click();
  const latest=page.getByRole('button',{name:'Show latest season'});
  await showFully(latest);
  await page.screenshot({path:info.outputPath('club-standings-latest.png')});
  await latest.click();
  await page.getByText('Round 1',{exact:true}).click();
  const result=page.locator('details details[open] .line');
  await expect(result).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-round-expanded.png')});
  const filter=page.getByRole('combobox',{name:'Game',exact:true});
  await filter.focus();
  for(const [value,heading,score] of [[game,'Elo','1212'],['all','Pts','3']]){
    await filter.selectOption(value);
    await expect(filter).toBeFocused();
    await expect(filter).toHaveValue(value);
    await expect(page.locator('th').last()).toHaveText(heading);
    await expect(page.locator('td').last()).toHaveText(score);
    await expect(result).toBeVisible();
    // Browser focus can leave the expanded round below the desktop viewport.
    // Frame it with the score and keep both filter selections in the gallery.
    await page.locator('label').filter({has:filter}).evaluate(label=>label.scrollIntoView({block:'start'}));
    await expect(filter).toBeInViewport({ratio:1});
    await expect(result).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`club-standings-${heading}.png`)});
  }

  // While a reader studies the old cup, a result arrives, then the season ends.
  row.draws=1;
  row.points=4;
  await page.clock.fastForward(31000);
  await expect(page.locator('td').last()).toHaveText('4');
  await expect(filter).toBeFocused();
  await expect(result).toBeVisible();
  // A one-digit update can otherwise share the earlier three-point layout.
  await page.screenshot({path:info.outputPath('club-standings-updated.png')});
  newest='final';
  await page.route('**'+endpoint+'/season/final',route=>route.fulfill({json:{
    id:'final',name:'Final',previous:'cup',status:'completed',ended:1700000100,game:data.games[game],
    format:'knockout',clock:0,entrants:players,groups:[{round:1,pairs:[pair],champion:data.member}],
  }}));
  await page.clock.fastForward(31000);
  await expect(latest).toHaveAttribute('data-id','final');
  await expect(filter).toBeFocused();
  await expect(result).toBeVisible();
  await expect(latest).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-new-season-available.png')});
  await latest.click().then(()=>expect(page.locator('#event-final')).toBeFocused());
  await expect(page.locator('h3')).toHaveCount(2);
  await expect(result).toBeVisible();
  await expect(latest).toHaveCount(0);
  await page.screenshot({path:info.outputPath('club-new-season-open.png')});
});

test('a member can find the selected competition and open their long-clock game after an early start',async({page,request},info)=>{
  const {owner,player,game,slug,post,read}=await createClubWithPlayer(request);
  const start=Math.floor(Date.now()/1000)+86400;
  await post(owner,{action:'event',game,start,text:'Cup',format:'knockout',clock:259200});
  await post(owner,{action:'event',game,start,text:'League',format:'league',divisions:4});
  const data=await read(owner);
  const target=data.events.find((event:{name:string})=>event.name==='Cup').id;
  for(const user of [owner,player])await post(user,{action:'register',target});
  await post(owner,{action:'start',target});

  await loginAs(page,player);
  const board=page.getByRole('link',{name:/Open game/});
  await page.goto('/clubs/'+slug).then(()=>expect(board).toHaveAttribute('href',/^\/portal\?club=[a-z0-9-]+#match=/));
  const href=await board.getAttribute('href');
  await expect(page.locator('.line').filter({has:board})).toContainText(/Move due .*\d+:\d{2}/);
  const view=(name:string)=>page.locator('.line').filter({has:page.getByText(name,{exact:true})})
    .getByRole('button',{name:'View',exact:true});
  await view('League').click();
  const league=page.locator('section.card').filter({has:page.getByRole('heading',{name:'League'})});
  await expect(league).toBeFocused();
  await expect(league).toContainText('Up to 4 divisions');
  await expect(league.getByRole('button',{name:'Register'})).toBeInViewport();
  await expect(league.getByRole('link')).toHaveCount(0);
  await page.getByRole('button',{name:'Home',exact:true}).click();
  await view('Cup').click();
  const cup=page.locator('section.card').filter({has:page.getByRole('heading',{name:'Cup'})});
  await expect(cup).toBeFocused();
  await expect(cup).not.toContainText('Starts');
  await expect(cup).not.toContainText('/32');
  await expect(cup.getByRole('link',{name:/Open game/})).toHaveAttribute('href',href!);
  // The clock can appear while the saved game is still loading. Wait for
  // the opening board to paint before the gallery records navigation.
  const stage=page.getByTestId('game-stage');
  await page.goto(href!).then(()=>expect(stage).toHaveAttribute('data-painted-move-count','0'));
  await expect(stage.locator('svg').first()).toBeInViewport({ratio:1});
  const clock=page.getByTestId('match-turn-clock');
  await expect(clock).toHaveText(/^7[12]:[0-5]\d:[0-5]\d$/);
  await expect(clock).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('club-long-clock.png')});
  const brand=page.getByTestId('toolbar-brand');
  await expect(page.getByTestId('toolbar-account')).toHaveCount(0);
  await expect(page.getByTestId('toolbar-notifications')).toHaveCount(0);
  await expect(page.getByTestId('toolbar-match-chat')).toHaveCount(0);
  await expect(brand).toHaveAccessibleName(/Back to club/);
  if(page.viewportSize()!.width>=1160)await expect(brand.getByTestId('toolbar-return-label')).toHaveText('Back to club');
  await brand.click().then(()=>expect(board).toHaveAttribute('href',href!));
  await expect(page).toHaveURL('/clubs/'+slug);
});
