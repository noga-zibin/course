import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {test,expect,type Locator,type Page} from '@playwright/test';
import {readFileSync} from 'node:fs';
import path from 'node:path';
import copy from '../src/platform/ui-copy.json';
import {capturePassAndPlaySetup,confirmPassAndPlay,expectPaintedMarks,createGame,createUser,createUserWithFixedAvatar,loginAs,selectDrawerItem,showFully,showWeeklyChallenge,waitForStoreAvatars,waitForStoreFrames,stubEmptyInbox,uniqueName} from './helpers';

const hugeBalance=9_876_543_210_123;
function notificationPage(count:number,turn={title:'Your turn',body:'A match is waiting.'}){
  const items=Array.from({length:Math.min(count,50)},(_,index)=>({
    id:'header-notification-'+index,event:'turn',...turn,
    url:'/portal#match=header-match-'+index,match_id:'header-match-'+index,
    created_at:new Date(2026,10,19,12,0,index).toISOString(),read_at:null,
  }));
  return {items,next_cursor:count>items.length?'header-next-page':null,unread_count:count};
}

const avatar='data:image/svg+xml;base64,'+Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><circle cx="16" cy="16" r="16" fill="#70d5ff"/></svg>').toString('base64');
const translated=(source:string,locale:string)=>locale==='en'?source:(copy as Record<string,Record<string,string>>)[source]?.[locale]??source;
test.beforeEach(async({baseURL})=>{if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Header checks require a disposable loopback server.');});

async function centerStoreCheckpoint(locator:Locator){
  await locator.evaluate(element=>element.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'}));
  await expect(locator).toBeInViewport({ratio:1});
}

async function showCatalogPlay(page:Page){
  await showFully(page.getByTestId('daily-seed-play'));
  await showFully(page.getByTestId('category-new').getByRole('button',{name:/^Game details: /}));
}

async function showStorePurchases(page:Page){
  // Keep the tab overview and also capture each enabled purchase before
  // a successful response or conflict changes its label or availability.
  await showFully(page.locator('[data-testid^="store-item-avatar-"]').first());
  await showFully(page.getByRole('button',{name:'Frames',exact:true}));
  await page.getByRole('button',{name:'Frames',exact:true}).click().then(()=>waitForStoreFrames(page));
  await showFully(page.getByTestId('store-item-frame-bronze'));
}

test('the Store shows the exact wallet balance and updates it when a purchase succeeds', async ({page,request},info)=>{
  const user=await createUser(request,'Store wallet fixture');
  await loginAs(page,user);
  let ready!:()=>void;
  const loading=new Promise<void>(resolve=>{ready=resolve;});
  let wallet={token_balance:1245,owned_cosmetic_ids:['frame-gold'],equipped_cosmetic_ids:['frame-gold']};
  await page.route('**/users/me/store',async route=>{
    await loading;
    await route.fulfill({json:wallet});
  });
  // Keep Buy pending until the gallery has captured the disabled button and spinner.
  let releasePurchase!:()=>void;
  const purchase=new Promise<void>(resolve=>{releasePurchase=resolve;});
  await page.route('**/users/me/cosmetics/frame-bronze',async route=>{
    await purchase;
    wallet={...wallet,token_balance:1225,owned_cosmetic_ids:['frame-gold','frame-bronze']};
    return route.fulfill({json:wallet});
  });
  await page.route('**/users/me/cosmetics/frame-silver',route=>{
    wallet={...wallet,token_balance:15};
    return route.fulfill({status:409,json:{detail:"you don't have enough tokens"}});
  });
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await showCatalogPlay(page);
  await openMatchMenu(page);
  await page.getByTestId('header-store').click();
  const balance=page.getByTestId('store-token-balance');
  const equipped=page.getByTestId('store-equipped');
  try {
    await expect(page.getByText('Loading…',{exact:true})).toBeVisible();
    await expect(equipped).toHaveCount(0);
  } finally {
    ready();
  }
  await expect(balance.getByText('1,245',{exact:true})).toBeVisible().then(()=>waitForStoreAvatars(page));
  await expect(equipped.getByText('1/5',{exact:true})).toBeInViewport({ratio:1});
  await showStorePurchases(page);
  const bronze=page.getByTestId('store-item-frame-bronze');
  const buyBronze=bronze.getByRole('button',{name:/Buy/});
  try {
    await buyBronze.click().then(()=>expect(buyBronze).toBeDisabled());
    await expect(buyBronze.getByTestId('loading-spinner')).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('bronze-purchase-pending.png')});
  } finally {
    releasePurchase();
  }
  // The wallet can update before the profile refresh releases the Wear button.
  const wearBronze=bronze.getByRole('button',{name:'Wear',exact:true});
  await expect(wearBronze).toBeEnabled();
  await expect(wearBronze).toBeInViewport({ratio:1});
  await expect(bronze.getByText('Owned',{exact:true})).toBeInViewport({ratio:1});
  const purchasedBalance=balance.getByText('1,225',{exact:true});
  await expect(purchasedBalance).toBeVisible();
  await page.screenshot({path:info.outputPath('bronze-purchase-complete.png')});
  await centerStoreCheckpoint(balance);
  const silver=page.getByTestId('store-item-frame-silver');
  await showFully(silver);
  const reconciledBalance=balance.getByText('15',{exact:true});
  const buySilver=silver.getByRole('button',{name:/Buy/});
  await buySilver.click().then(()=>expect(reconciledBalance).toBeVisible())
    .then(()=>expect(buySilver.getByTestId('loading-spinner')).toHaveCount(0));
  await expect(buySilver).toBeDisabled();
  await centerStoreCheckpoint(silver);
  await centerStoreCheckpoint(balance);
});

test('the Store reconciles purchase conflicts with the server wallet and disables unaffordable items', async ({page,request},info)=>{
  const user=await createUserWithFixedAvatar(request,'Store purchase conflict fixture');
  await loginAs(page,user);
  let wallet={token_balance:100,owned_cosmetic_ids:[] as string[],equipped_cosmetic_ids:[] as string[]};
  const purchases:string[]=[];
  // Keep the pending wallet and queued artwork distinct from the ready Store.
  // Either request can otherwise finish during the first gallery checkpoint.
  let releaseWallet!:()=>void, releaseArt!:()=>void;
  const walletReady=new Promise<void>(resolve=>{releaseWallet=resolve;});
  const artReady=new Promise<void>(resolve=>{releaseArt=resolve;});
  await page.route('**/users/me/store',async route=>{
    await walletReady;
    await route.fulfill({json:wallet});
  });
  await page.route('**/users/me/cosmetics/frame-bronze',route=>{
    purchases.push('frame-bronze');
    // Another session bought it first, so the server reports a conflict.
    wallet={...wallet,owned_cosmetic_ids:['frame-bronze']};
    return route.fulfill({status:409,json:{detail:'you already own this item'}});
  });
  await page.route('**/users/me/cosmetics/frame-silver',route=>{
    purchases.push('frame-silver');
    // Another session spent the tokens, so the server reports a conflict.
    wallet={...wallet,token_balance:25};
    return route.fulfill({status:409,json:{detail:"you don't have enough tokens"}});
  });
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await showCatalogPlay(page);
  await openMatchMenu(page);
  const balance=page.getByTestId('store-token-balance');
  const bronze=page.getByTestId('store-item-frame-bronze');
  const silver=page.getByTestId('store-item-frame-silver');
  const pendingArt=new Set<string>();
  const queued=page.getByTestId('store-avatar-art').nth(3);
  await page.route('**/static/avatars/shop/**',async route=>{
    pendingArt.add(route.request().url());
    await artReady;
    await route.continue();
  });
  try {
    await page.getByTestId('header-store').click()
      .then(()=>expect(page.getByText('Loading…',{exact:true})).toBeVisible());
    await expect(balance).toHaveCount(0);
    await page.screenshot({path:info.outputPath('conflict-wallet-loading.png')});
    releaseWallet();
    // Three grid images can load concurrently. The fourth reserves its
    // final size without starting a request until a slot becomes available.
    await expect.poll(()=>pendingArt.size).toBe(3);
    await page.getByTestId('store-preview').locator('img').first().evaluate((image:HTMLImageElement)=>image.decode());
    await showFully(queued);
    await expect(queued.locator('img')).toHaveCount(0);
    await page.screenshot({path:info.outputPath('conflict-avatar-queued.png')});
  } finally {
    releaseWallet();
    releaseArt();
  }
  await expect(balance.getByText('100',{exact:true})).toBeVisible().then(()=>waitForStoreAvatars(page));
  await expect(queued).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('conflict-avatar-ready.png')});
  await showFully(page.getByTestId('page-title'));
  await expect(balance).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('conflict-wallet-ready.png')});
  await showStorePurchases(page);
  await bronze.getByRole('button',{name:/Buy/}).click();
  await expect(bronze.getByText('Owned',{exact:true})).toBeVisible();
  await centerStoreCheckpoint(bronze);
  await showFully(silver);
  await silver.getByRole('button',{name:/Buy/}).click();
  await expect(balance.getByText('25',{exact:true})).toBeVisible();
  await expect(silver.getByRole('button',{name:/Buy/})).toBeDisabled();
  await centerStoreCheckpoint(silver);
  await centerStoreCheckpoint(balance);
  await page.screenshot({path:info.outputPath('reconciled-wallet.png')});
  expect(purchases).toEqual(['frame-bronze','frame-silver']);
});

async function closeTopDialog(page:Page,label='Close dialog'){await page.getByRole('dialog').last().getByRole('button',{name:label,exact:true}).click();}
async function openMatchMenu(page:Page){const menu=page.getByTestId('match-menu-button');if(!await page.getByTestId('portal-drawer').isVisible())await menu.click();await expect(page.getByTestId('drawer-items')).toBeVisible();}

test('page headings match the drawer and share one toolbar',async({page,request},info)=>{
  await loginAs(page,await createUser(request,'Page headings'));
  await stubEmptyInbox(page);
  await page.route('**/users/me/attention',route=>route.fulfill({json:{matches:0,feedback:0,approvals:0}}));
  await page.route('**/me/feedback-approvals',route=>route.fulfill({json:{items:[]}}));
  const day='2026-12-18';
  await page.clock.setFixedTime(new Date(day+'T12:00:00Z'));
  // The server uses the actual UTC day even when the browser clock is fixed.
  await page.route('**/users/me/daily',async route=>{
    const response=await route.fetch({headers:{...route.request().headers(),'x-buildplay-version':'0'}});
    await route.fulfill({response,json:{...await response.json(),day}});
  });
  await page.route('**/users/me/analytics?*',route=>{
    const params=new URL(route.request().url()).searchParams;
    return route.fulfill({json:{start:Number(params.get('start')),end:Number(params.get('end')),step:60,series:[]}});
  });
  const entries=['ant','bat','bee','butterfly','canary','narwhal'].map((animal,i)=>({
    picture_url:'/static/avatars/shop/'+animal+'.png',
    user_id:'rank-'+i,display_name:'Player '+(i+1),wins:10-i,losses:i,draws:0,tokens_earned:50-i*5,
  }));
  // The disposable server serves one portal icon for every known avatar.
  // Replace only that exact placeholder with the portrait from df0eea396.
  // Preserve HTTP failures and the website audit's own archived artwork.
  const placeholder=readFileSync(path.resolve(__dirname,'../../../static/portal-icon-192.png'));
  for(const {picture_url} of entries){
    await page.route(picture_url,async route=>{
      const response=await route.fetch();
      if(response.ok()&&(await response.body()).equals(placeholder)){
        return route.fulfill({path:path.join(__dirname,'fixtures/leaderboard',path.basename(picture_url))});
      }
      return route.fulfill({response});
    });
  }
  await page.route('**/leaderboard?scope=global&*',route=>route.fulfill({json:{entries}}));
  let releaseFriends!:()=>void;
  const waitingForFriends=new Promise<void>(resolve=>{releaseFriends=resolve;});
  await page.route('**/leaderboard?scope=friends&*',async route=>{
    if(route.request().url().endsWith('metric=wins'))await waitingForFriends;
    await route.fulfill({json:{entries:entries.slice(1,2)}});
  });
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  let reference:{x:number;y:number;gap:number}|undefined;
  let current='games';
  for(const id of ['matches','chats','games','store','build','streak','leaderboard','record','approvals','analytics']){
    await openMatchMenu(page);
    await expect(page.getByTestId('header-'+current)).toHaveAttribute('aria-current','page');
    const item=page.getByTestId('header-'+id);
    const name=await item.getAttribute('aria-label');
    expect(name).toBeTruthy();
    await showFully(item);
    await item.click().then(async()=>{
      if(id==='build')await page.getByText('No conversations yet.',{exact:true}).waitFor();
      if(id==='store')await page.getByTestId('store-token-balance').waitFor();
      if(id==='record')await page.getByTestId('record-pass').waitFor();
      if(id==='games'){
        await waitForAccountCatalog(page);
        await page.getByTestId('daily-seed-card').locator('img').first().evaluate((img:HTMLImageElement)=>img.decode());
        await expect(page.getByTestId('daily-seed-play')).toBeInViewport({ratio:1});
      }
      if(id==='streak'){
        expect(name).toBe('Challenges');
        await page.getByText('Streak milestones',{exact:true}).waitFor();
        await expect(page.getByText('12h 0m left',{exact:true}).first()).toBeInViewport({ratio:1});
        await expect(page.getByTestId('daily-panel').getByRole('button',{name:/Global · Leaderboard|Weekly leaderboard/i})).toHaveCount(0);
      }
      if(id==='leaderboard'){
        const friend=page.getByTestId('leaderboard-entry-rank-1');
        const friendPortrait=friend.getByTestId('player-picture').locator('img');
        await friendPortrait.evaluate((image:HTMLImageElement)=>image.decode());
        await expect(page.getByRole('button',{name:'Challenges',exact:true})).toHaveCount(0);
        await expect(page.getByTestId('page-content').getByText('Leaderboard',{exact:true})).toHaveCount(1);
        const choice=(name:string)=>page.getByRole('button',{name:'Leaderboard: '+name,exact:true});
        for(const name of ['All time','Friends','Tokens'])await expect(choice(name)).toHaveAttribute('aria-pressed','true');
        await expect(page.getByRole('button',{name:'How the leaderboard works'})).toHaveCount(0);
        await expect(friend).toContainText('45 tokens');
        // The filter highlights alone can be too small for automatic layout sampling.
        await expect(friend).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath('friends-all-time-tokens.png')});
        await choice('Global').click();
        await choice('Weekly').click();
        const rows=page.getByTestId(/^leaderboard-entry-rank-/);
        await expect(rows).toHaveCount(entries.length);
        const portraitsShown=new Set<string>();
        for(const [i,entry] of entries.entries()){
          const row=rows.nth(i);
          await expect(row).toHaveAttribute('data-testid','leaderboard-entry-'+entry.user_id);
          await expect(row.getByText(entry.display_name,{exact:true})).toBeVisible();
          await expect(row).toContainText(entry.tokens_earned+' tokens');
          await expect(row).not.toContainText('wins');
          const picture=row.getByTestId('player-picture').locator('img');
          await expect(picture).toHaveAttribute('src',new URL(entry.picture_url,page.url()).href);
          portraitsShown.add(await picture.evaluate(async(image:HTMLImageElement)=>{
            await image.decode();
            const canvas=document.createElement('canvas');
            canvas.width=canvas.height=32;
            canvas.getContext('2d')!.drawImage(image,0,0,32,32);
            return canvas.toDataURL();
          }));
        }
        expect(portraitsShown.size).toBe(entries.length);
        const overview='weekly-standings.png';
        await info.attach(overview,{body:await page.screenshot({path:info.outputPath(overview)}),contentType:'image/png'});
        const portraits=page.locator('[data-testid^="leaderboard-entry-rank-"]').getByTestId('player-picture').locator('img');
        await choice('Wins').click().then(async()=>{
          await expect.poll(()=>portraits.count()).toBe(entries.length);
          await portraits.evaluateAll(nodes=>Promise.all(nodes.map(node=>(node as HTMLImageElement).decode())));
        });
        await expect(page.getByTestId('leaderboard-entry-rank-0')).toBeInViewport({ratio:1});
        await expect(rows.nth(1)).toContainText('9 wins · 0 ties · 1 loss');
        await expect(rows.nth(1)).not.toContainText('tokens');
        await expect(choice('Weekly')).toHaveAttribute('aria-pressed','true');
        await expect(page.getByTestId('page-title')).toHaveText('Leaderboard');
        await page.screenshot({path:info.outputPath('global-standings.png')});
        const friends=page.getByRole('button',{name:'Leaderboard: Friends',exact:true});
        try{
          await friends.click();
          await expect(friends).toHaveAttribute('aria-pressed','true');
          await expect(page.getByText('Loading…',{exact:true})).toBeVisible();
          await expect(page.locator('[data-testid^="leaderboard-entry-"]')).toHaveCount(0);
          await page.screenshot({path:info.outputPath('friends-standings-loading.png')});
        }finally{releaseFriends();}
        await expect(page.getByTestId('leaderboard-entry-rank-0')).toHaveCount(0);
        await expect(friend).toBeVisible();
        await expect(friend).toBeInViewport({ratio:1});
        await friendPortrait.evaluate((image:HTMLImageElement)=>image.decode());
        await page.screenshot({path:info.outputPath('friends-standings.png')});
        const monthly=page.waitForRequest('**/leaderboard?scope=friends&period=monthly&metric=wins');
        await choice('Monthly').click().then(async()=>{
          await monthly;
          await friendPortrait.evaluate((image:HTMLImageElement)=>image.decode());
        });
        await expect(choice('Monthly')).toHaveAttribute('aria-pressed','true');
        await expect(friend).toContainText('9 wins · 0 ties · 1 loss');
        await expect(friend).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath('friends-monthly-wins.png')});
      }
      if(id==='approvals'){
        await expect(page.getByText('No feedback awaiting approval.',{exact:true})).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath('header-empty-approvals.png')});
      }
      if(id==='analytics'){
        const plot=page.getByTestId('analytics-plot');
        await expect(plot.getByText('No data in this time range.',{exact:true})).toBeVisible();
        await expect(plot).toBeInViewport({ratio:1});
        // At desktop size the automatic sample can merge with a sparse leaderboard.
        await page.screenshot({path:info.outputPath('header-empty-analytics.png')});
      }
    });
    const heading=page.getByRole('heading',{name:name!,exact:true});
    await expect(heading).toBeInViewport();
    await expect(page.getByRole('button',{name:'Menu',exact:true})).toHaveCount(1);
    for(const control of ['toolbar-brand','bug-report-button','toolbar-notifications','toolbar-account']){
      await expect(page.getByTestId(control)).toBeInViewport();
    }
    const toolbar=(await page.getByTestId('toolbar-brand').boundingBox())!;
    const layout=await page.getByTestId('page-title').evaluate(node=>{
      const title=node.getBoundingClientRect();
      const body=node.nextElementSibling!.getBoundingClientRect();
      return {x:title.x,y:title.y,gap:body.top-title.bottom};
    });
    expect(layout.y).toBeGreaterThanOrEqual(toolbar.y+toolbar.height);
    expect(layout.gap).toBeGreaterThan(0);
    reference??=layout;
    expect(layout,id).toEqual(reference);
    if(id==='streak'){
      await showWeeklyChallenge(page);
      await page.screenshot({path:info.outputPath('header-weekly-challenge.png')});
    }
    current=id;
  }
});

test('header Back and Forward follow browser page history and skip dialogs',async({page,request},info)=>{
  await loginAs(page,await createUser(request,'Header history'));
  await stubEmptyInbox(page);
  await page.setViewportSize({width:320,height:720});
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));

  const back=page.getByTestId('toolbar-back');
  const forward=page.getByTestId('toolbar-forward');
  await expect(page.getByRole('heading',{name:'Games',exact:true})).toBeVisible();
  await expect(back).toBeDisabled();
  await expect(forward).toHaveCount(0);
  await expect(back).toHaveAccessibleName('Back');
  await expect(page.getByTestId('toolbar-brand')).toBeInViewport({ratio:1});
  await expect(page.getByTestId('toolbar-brand').getByText('BuildPlay',{exact:true})).toHaveCount(0);

  await openMatchMenu(page);
  await page.getByTestId('header-matches').click();
  await expect(page).toHaveURL(/#matches$/);
  await expect(back).toBeEnabled();
  await page.getByTestId('toolbar-account').click();
  const account=page.getByRole('dialog',{name:'Account menu',exact:true});
  const selector=account.getByTestId('login-language');
  await expect(selector).toHaveAttribute('aria-expanded','false');
  await selector.click();
  const languages=account.getByRole('button',{name:/^Language: /}).and(account.locator('[aria-pressed]'));
  await expect(languages).toHaveCount(8);
  for(const language of await languages.all()){
    await expect(language).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('matches-history-account-languages.png')});
  const profile=account.getByRole('heading',{name:'Header history',exact:true});
  await showFully(profile);
  await expect(profile).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('matches-history-account.png')});
  const deletion=account.getByRole('button',{name:'Request account deletion',exact:true});
  await showFully(deletion);
  await expect(deletion).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('matches-history-account-deletion.png')});
  await closeTopDialog(page);
  await expect(page).toHaveURL(/#matches$/);
  await expect(forward).toHaveCount(0);

  await openMatchMenu(page);
  await page.getByTestId('header-store').click().then(()=>expect(page.getByTestId('store-token-balance')).toBeVisible());
  await expect(page).toHaveURL(/#store$/);
  await expect(page.getByTestId('toolbar-account')).toBeInViewport({ratio:1});
  await expect(forward).toHaveCount(0);
  await back.click();
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(forward).toHaveAccessibleName('Next page');
  await expect(forward).toBeInViewport({ratio:1});
  await expect(page.getByTestId('toolbar-brand')).toBeInViewport({ratio:1});
  const backBox=await back.boundingBox(),forwardBox=await forward.boundingBox();
  expect(forwardBox!.x).toBeCloseTo(backBox!.x+backBox!.width,0);

  await back.click();
  await expect(page.getByRole('heading',{name:'Games',exact:true})).toBeVisible();
  await expect(back).toBeDisabled();
  await expect(forward).toBeVisible();
  await page.reload().then(()=>waitForAccountCatalog(page));
  await expect(forward).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('games-history-reloaded.png')});
  await forward.click();
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(forward).toBeVisible();
  await forward.click().then(()=>expect(page.getByTestId('store-token-balance')).toBeVisible());
  await expect(page.getByRole('heading',{name:'Store',exact:true})).toBeVisible();
  await expect(forward).toHaveCount(0);
  await page.screenshot({path:info.outputPath('store-history-forward.png')});

  await page.goBack();
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await page.goBack();
  await expect(page.getByRole('heading',{name:'Games',exact:true})).toBeVisible();
  await page.goForward();
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(forward).toBeVisible();

  await openMatchMenu(page);
  await page.getByTestId('header-chats').click();await page.getByTestId('chat-calls').click();
  await expect(page.getByRole('heading',{name:'Calls',exact:true})).toBeVisible();
  await expect(forward).toHaveCount(0);
  await back.click();
  await expect(page.getByRole('heading',{name:'Chats',exact:true})).toBeVisible();
  await forward.click();
  await expect(page.getByRole('heading',{name:'Calls',exact:true})).toBeVisible();
  await expect(forward).toHaveCount(0);
});

test('the drawer shows account attention counts and hides cleared badges',async({page,request},info)=>{
  await loginAs(page,await createUser(request,'Menu badge fixture'));
  await page.setViewportSize({width:390,height:844});
  let attention={matches:2,feedback:4,chats:3,calls:2,streak:1};
  await page.route('**/users/me/attention',route=>route.fulfill({json:attention}));
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:notificationPage(5)}));
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await showCatalogPlay(page);
  await expect(page.getByTestId('toolbar-notifications').getByText('5',{exact:true})).toBeVisible();
  const menu=page.getByTestId('match-menu-button');
  await expect(menu.getByText('17',{exact:true})).toBeVisible();
  await expect(menu).toHaveAccessibleName('Menu');
  await openMatchMenu(page);
  const drawer=page.getByTestId('portal-drawer');
  await expect(page.getByTestId('match-floating-controls')).toHaveCount(0);
  await expect(page.getByTestId('toolbar-brand')).toHaveCount(0);
  const box=(await drawer.boundingBox())!;
  expect(Math.abs(box.y)).toBeLessThan(1);
  expect(Math.abs(box.y+box.height-page.viewportSize()!.height)).toBeLessThan(1);
  const matches=page.getByTestId('header-matches'),build=page.getByTestId('header-build'),feedback=page.getByTestId('header-feedback');
  await expect(matches.getByText('2',{exact:true})).toBeVisible();
  await expect(build.getByText('4',{exact:true})).toBeVisible();
  await expect(feedback).toHaveCount(0);
  await expect(matches).toHaveAccessibleDescription('2 · Your turn');
  const chats=page.getByTestId('header-chats'),calls=page.getByTestId('header-calls'),streak=page.getByTestId('header-streak');
  await expect(chats.getByText('5',{exact:true})).toBeVisible();
  await expect(chats).toHaveAccessibleDescription('3 unread messages, 2 · Missed');
  await expect(calls).toHaveCount(0);
  await expect(streak.getByText('1',{exact:true})).toBeVisible();
  await expect(streak).toHaveAccessibleDescription('Complete any one mission to keep your streak.');
  await expect(page.getByTestId('header-notifications').getByText('5',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('drawer-attention.png')});
  await closeTopDialog(page);
  attention={...attention,chats:1};
  await openMatchMenu(page);
  await expect(chats).toHaveAccessibleDescription('1 unread message, 2 · Missed');
  await expect(chats.getByText('3',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('drawer-combined-chat-count.png')});
  await closeTopDialog(page);
  await expect(menu.getByText('15',{exact:true})).toBeVisible();
  attention={matches:0,feedback:0,chats:0,calls:0,streak:0};
  await openMatchMenu(page);
  for(const [row,previous] of [[matches,'2'],[build,'4'],[chats,'3'],[streak,'1']] as const){
    await expect(row.getByText(previous,{exact:true})).toHaveCount(0);
    await expect(row.getByText('0',{exact:true})).toHaveCount(0);
  }
  await page.screenshot({path:info.outputPath('drawer-attention-cleared.png')});
  await closeTopDialog(page);
  await expect(menu.getByText('5',{exact:true})).toBeVisible();
  await stubEmptyInbox(page);
  attention={...attention,streak:1,matches:2};
  await openMatchMenu(page);
  await page.getByTestId('header-chats').click();
  await expect(page.getByRole('button',{name:'Menu',exact:true}).getByText('8',{exact:true})).toBeVisible();
});

async function menuControlsFit(page:Page){
  await expect(page.getByRole('dialog')).toBeVisible();
  const controls=[page.getByTestId('header-games'),page.getByTestId('header-matches'),page.getByTestId('header-chats'),page.getByTestId('header-notifications'),page.getByTestId('header-store'),page.getByTestId('header-account')];
  const boxes=[];
  for(const control of controls){
    await expect(control).toBeVisible();const box=(await control.boundingBox())!;boxes.push(box);
    expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(page.viewportSize()!.width+1);
  }
  for(let first=0;first<boxes.length;first++)for(let second=first+1;second<boxes.length;second++){
    const a=boxes[first],b=boxes[second];expect(a.x+a.width<=b.x+.5||b.x+b.width<=a.x+.5||a.y+a.height<=b.y+.5||b.y+b.height<=a.y+.5).toBe(true);
  }
  await expect(page.getByTestId('bug-report-button')).toHaveCount(0);
  for(const control of [page.getByTestId('header-games'),page.getByTestId('header-matches')])expect(await control.evaluate(node=>{const text=node.lastElementChild as HTMLElement;return text.scrollWidth<=text.clientWidth+1;})).toBe(true);
  await expect(page.getByTestId('header-token-balance')).toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  return boxes;
}

for(const locale of ['en','ar'])test(`menu header keeps controls readable with long names and exact large balances in ${locale}`,async({page,request},info)=>{
  const user=await createUser(request,'Header fixture account with a deliberately long display name');
  user.picture_url='/header-avatar-unavailable';
  let balance=999;
  await page.addInitScript(account=>{if(window!==window.top)return;localStorage.setItem('game-platform.accounts.v1',JSON.stringify([account]));localStorage.setItem('game-platform.current-account.v1',account.id);},user);
  // Opening the last drawer refreshes the profile during teardown. Read the
  // fixture once so that no intercepted refresh waits on an upstream fetch.
  const initial=await request.get(`/users/${user.id}`,{headers:{'X-User-Id':user.id,'X-User-Password':user.password}});
  expect(initial.ok()).toBeTruthy();
  const account=await initial.json();
  await page.route(`**/users/${user.id}`,route=>route.fulfill({json:{...account,token_balance:balance,picture_url:'/header-avatar-unavailable'}}));
  await page.route('**/header-avatar-unavailable',route=>route.fulfill({status:404,body:''}));
  // Match notifications arrive already localized. Exercise the real turn
  // template and game title in the inbox, including its compact RTL layout.
  const catalog=await request.get(`/i18n/${locale}?prefix=notify.&fallback=false`);
  expect(catalog.ok()).toBeTruthy();
  const {messages}=await catalog.json();
  expect(messages['notify.opponent']).toBeTruthy();
  if(locale==='ar')expect(messages['notify.turn']).toMatch(/\p{Script=Arabic}/u);
  const title=locale==='ar'?'لقاء الأصدقاء':'Friends meetup';
  const body=messages['notify.turn'].replace('{name}',messages['notify.opponent']).replace('{game}',title);
  const inbox=notificationPage(150,{title,body});
  const timestamp=await page.evaluate(({stamp,locale})=>
    new Date(stamp).toLocaleDateString(locale,{month:'short',day:'numeric',year:'numeric'}),
    {stamp:inbox.items[0].created_at,locale});
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:inbox}));
  const pass=page.getByRole('button',{name:'Pass and play',exact:true});
  await page.goto('/portal#local').then(()=>pass.waitFor());
  await pass.click();
  await capturePassAndPlaySetup(page,info.outputPath(`header-pass-and-play-setup-${locale}.png`));
  await confirmPassAndPlay(page);
  await expect(page.getByTestId('match-menu-button').getByText('99+',{exact:true})).toBeVisible();
  await page.getByTestId('match-menu-button').click();
  const portrait=page.getByTestId('account-portrait-fallback').locator('svg');
  if(locale==='ar'){
    await page.getByTestId('header-account').click().then(()=>portrait.waitFor());
    await page.getByTestId('login-language').click();
    await page.getByRole('button',{name:/Language:.*العربية/}).click();
    await closeTopDialog(page,translated('Close dialog','ar'));await openMatchMenu(page);
    await expect.poll(()=>page.evaluate(()=>document.documentElement.dir)).toBe('rtl');
  }
  await expect(page.getByTestId('header-account')).toHaveAccessibleDescription(user.display_name);
  await expect(page.getByTestId('header-account').locator('img')).toHaveCount(0);
  await expect(page.getByTestId('header-account').locator('svg')).toHaveCount(1);
  await expect(page.getByTestId('header-notifications').getByText('99+',{exact:true})).toBeVisible();
  for(const nextBalance of [999,hugeBalance]){
    balance=nextBalance;
    const refreshed=page.waitForResponse(async response=>
      new URL(response.url()).pathname===`/users/${user.id}`&&response.ok()&&
      (await response.json()).token_balance===nextBalance);
    await page.getByTestId('header-notifications').click();
    await expect(page.getByRole('heading',{name:translated('Notifications',locale),exact:true})).toBeVisible();
    await refreshed;
    const action=translated('Open match',locale);
    const alerts=page.getByRole('button',{name:title+'. '+body+' '+timestamp+' '+action,exact:true});
    await expect(alerts.first().getByText(action,{exact:true})).toBeVisible();
    await expect(alerts.first()).toBeInViewport({ratio:1});
    await expect(alerts.nth(1)).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`header-inbox-${locale}-${nextBalance}.png`)});
    // The localized turn body wraps at compact widths. Keep the opening view
    // and show the next two cards in full, including the dates below the fold.
    // Align the pair as a unit. Scrolling the last card flush with the
    // bottom clipped a fractional row in both English and Arabic.
    await alerts.nth(3).waitFor();
    await alerts.evaluateAll(rows=>{
      const pane=rows[3].closest<HTMLElement>('[data-testid="portal-dialog-scroll"]')!;
      const view=pane.getBoundingClientRect();
      const top=rows[2].getBoundingClientRect().top,bottom=rows[3].getBoundingClientRect().bottom;
      pane.scrollBy({top:(top+bottom-view.top-view.bottom)/2,behavior:'instant'});
    });
    await expect(alerts.nth(2)).toBeInViewport({ratio:1});
    await expect(alerts.nth(3)).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`header-inbox-scrolled-${locale}-${nextBalance}.png`)});
    await closeTopDialog(page,translated('Close dialog',locale));await openMatchMenu(page);
    for(const width of [320,390,799,800,1024,1279,1280,1440]){
      await page.setViewportSize({width,height:844});
      await expect(page.getByTestId('drawer-items')).toBeVisible();
      const boxes=await menuControlsFit(page);
      expect(boxes[0].y).toBeLessThan(boxes[1].y);
      // Adjacent widths can look alike in the layout samples. Keep both
      // sides of each breakpoint after checking the drawer controls.
      if(balance===hugeBalance&&width===320){
        await page.screenshot({path:info.outputPath(`compact-header-${locale}.png`)});
      }else if(balance===hugeBalance&&[799,800,1279,1280].includes(width)){
        await page.screenshot({path:info.outputPath(`header-${locale}-${width}.png`)});
      }
    }
    await page.setViewportSize({width:320,height:844});
    await page.getByTestId('header-account').click().then(()=>portrait.waitFor());
    const profile=page.getByRole('dialog').getByTestId('profile-backdrop').first();
    const exactBalance=profile.getByText(new RegExp(`(?:^|\\D)${nextBalance}(?:\\D|$)`));
    await expect(exactBalance).toBeVisible();
    await profile.evaluate(element=>element.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'}));
    await expect(exactBalance).toBeInViewport({ratio:1});
    await expect(profile.getByRole('heading',{name:user.display_name,exact:true})).toBeInViewport({ratio:1});
    await expect(portrait).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`account-fallback-${locale}-${nextBalance}.png`)});
    const deletion=page.getByRole('dialog').getByRole('button',{name:translated('Request account deletion',locale),exact:true});
    await deletion.evaluate(element=>element.scrollIntoView({block:'center',behavior:'instant'}));
    await expect(deletion).toBeInViewport({ratio:1});
    await expect(exactBalance).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`account-actions-${locale}-${nextBalance}.png`)});
    if(nextBalance===hugeBalance){
      const name=translated('Show message previews',locale);
      const previews=page.getByRole('switch',{name,exact:true});
      await showFully(previews);
      await expect(page.getByText(name,{exact:true})).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(`account-message-previews-${locale}.png`)});
    }
    await closeTopDialog(page,translated('Close dialog',locale));
    // At 320px the replay controls leave three lines for the active name.
    // Keep the full identity available even when the visible text wraps past them.
    const turn=page.getByTestId('history-status');
    await expect(turn).toHaveText(user.display_name);
    await expect(turn).toHaveAttribute('title',new RegExp(user.display_name+'$'));
    await expect(turn).toHaveAttribute('aria-label',new RegExp(user.display_name+'$'));
    await expect(turn).toBeInViewport({ratio:1});
    await openMatchMenu(page);
  }
});

test('match menu opens inbox and account while the bug form opens from the header',async({page,request},info)=>{
  const user=await createUser(request,'Header avatar fixture account');
  user.picture_url=avatar;
  await page.setViewportSize({width:390,height:844});
  await page.addInitScript(account=>{if(window!==window.top)return;localStorage.setItem('game-platform.accounts.v1',JSON.stringify([account]));localStorage.setItem('game-platform.current-account.v1',account.id);},user);
  const response=await request.get(`/users/${user.id}`,{headers:{'X-User-Id':user.id,'X-User-Password':user.password}});
  expect(response.ok()).toBeTruthy();
  const profile=await response.json();
  let pictureUrl=avatar;
  await page.route(`**/users/${user.id}`,route=>route.fulfill({json:{...profile,token_balance:hugeBalance,picture_url:pictureUrl}}));
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:notificationPage(1)}));
  await page.route('**/me/avatar',route=>{
    if(route.request().method()==='POST'){
      pictureUrl=route.request().postDataJSON().picture_url;
      return route.fulfill({json:{...user,picture_url:pictureUrl}});
    }
    return route.fulfill({json:{
      picture_url:pictureUrl,
      catalog:[
        {picture_url:avatar,name:'Puppy with a bow tie',owned:true,selected:pictureUrl===avatar},
        {picture_url:avatar+'#locked',owned:false,selected:false},
        ...Array.from({length:98},(_,index)=>{
          const url=avatar+'#owned-'+index;
          return {picture_url:url,name:`Avatar ${index + 1}`,owned:true,selected:pictureUrl===url};
        }),
      ],
    }});
  });
  await stubAccountCatalog(page.context());
  const start=page.getByRole('button',{name:'Pass and play',exact:true});
  await page.goto('/portal#local').then(()=>expect(start).toBeInViewport({ratio:1}));
  await start.click();
  await capturePassAndPlaySetup(page,info.outputPath('header-match-menu-pass-setup.png'));
  await confirmPassAndPlay(page);
  const firstCell=page.getByRole('button',{name:'Cell 1',exact:true});
  await expect(firstCell).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('header-match-menu-opening-board.png')});
  const mark=page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true});
  // The cell disappears before the replacement mark finishes scaling in.
  await firstCell.click().then(async()=>{
    await expectPaintedMarks(page,1);
    await expect(mark).toHaveCSS('opacity','1');
    await mark.scrollIntoViewIfNeeded();
    await expect(firstCell).toHaveCount(0);
  });
  await expect(mark).toBeInViewport({ratio:1});
  await expect(page.getByTestId('history-previous')).toBeEnabled();
  await page.getByTestId('match-menu-button').click();
  await expect(page.getByRole('dialog',{name:'Match menu',exact:true})).toBeVisible();
  const account=page.getByRole('button',{name:'Account menu',exact:true});
  await expect(account.locator('img')).toHaveCount(1);
  await expect.poll(()=>account.locator('img').evaluate((node:HTMLImageElement)=>node.naturalWidth)).toBeGreaterThan(0);
  const notifications=page.getByRole('button',{name:'Notifications',exact:true});
  await expect(notifications).toHaveAccessibleDescription('Unread notifications: 1');
  await notifications.click();await expect(page.getByRole('heading',{name:'Notifications',exact:true})).toBeVisible();
  await closeTopDialog(page);await openMatchMenu(page);
  await account.focus();await page.keyboard.press('Enter');await expect(page.getByRole('heading',{name:'Account menu',exact:true})).toBeVisible();
  for(const id of ['history-start','history-previous','history-play','history-next','history-end'])await expect(page.getByTestId(id)).toHaveCount(0);
  await expect(page.getByRole('heading',{name:user.display_name,exact:true})).toBeVisible();
  await expect(page.getByText(new RegExp(`${hugeBalance} tokens`))).toBeVisible();
  const avatars = page.getByTestId('avatar-picker');
  const portrait = page.getByRole('button',{name:'Change profile picture',exact:true});
  await expect(portrait).toHaveAttribute('aria-expanded','false');
  await expect(avatars).toHaveCount(0);
  await portrait.focus();
  await page.keyboard.press('Enter');
  await expect(portrait).toHaveAttribute('aria-expanded','true');
  await expect(avatars.getByRole('heading',{name:'Change profile picture',exact:true})).toBeVisible();
  const choices = avatars.locator('[data-testid^="avatar-choice-"]');
  await expect(avatars.getByRole('button',{name:'Puppy with a bow tie',exact:true})).toHaveAttribute('aria-pressed','true');
  await expect(avatars.getByTestId('avatar-choice-'+avatar+'#locked')).toHaveCount(0);
  await expect(choices).toHaveCount(9);
  await expect(avatars.getByRole('button', {name: /^(Next|Previous) page$/})).toHaveCount(0);
  const choiceIds = () => choices.evaluateAll(nodes => nodes.map(node => node.getAttribute('data-testid')));
  const initialChoices = await choiceIds();
  expect(new Set(initialChoices).size).toBe(9);
  const labels = await choices.evaluateAll(nodes => nodes.map(node => node.getAttribute('aria-label')));
  expect(new Set(labels).size).toBe(9);
  expect(labels[1]).toMatch(/^Avatar \d+$/);
  await page.screenshot({path:info.outputPath('match-avatar-initial.png')});
  await choices.nth(1).click();
  await expect(choices.nth(1)).toHaveAccessibleName(labels[1]!);
  await expect(choices.nth(1)).toHaveAttribute('aria-pressed','true');
  expect(await choiceIds()).toEqual(initialChoices);
  await expect(portrait.locator('img')).toHaveAttribute('src',initialChoices[1]!.replace('avatar-choice-',''));
  await expect(choices.nth(1)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('match-avatar-selected.png')});
  await expect(page.getByTestId('bug-report-button')).toHaveCount(0);
  await closeTopDialog(page);
  await openMatchMenu(page);
  await account.click();
  await expect(portrait).toHaveAttribute('aria-expanded','false');
  await expect(avatars).toHaveCount(0);
  await closeTopDialog(page);
  const preview=page.getByRole('img',{name:'Screenshot captured before opening this report',exact:true});
  await page.getByTestId('bug-report-button').click().then(async()=>{
    await preview.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode(),undefined,{timeout:12000});
  });
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toBeVisible({timeout:12000});
  await expect(preview).toBeVisible({timeout:12000});
  await page.getByRole('dialog',{name:'Report a bug or feature request',exact:true}).getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(preview).toBeHidden();
  await expect(mark).toBeInViewport({ratio:1});
  await expect(page.getByTestId('history-previous')).toBeEnabled();
  await openMatchMenu(page);
  const closeMenu=page.getByTestId('portal-drawer').getByRole('button',{name:'Close dialog',exact:true});
  await closeMenu.focus();await page.keyboard.press('Space');
  const menu=page.getByTestId('match-menu-button');
  await expect(page.getByTestId('drawer-items')).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Report a bug or request a feature',exact:true})).toBeVisible();
  await menu.click();await expect(account).toBeVisible();
  await page.getByRole('button',{name:'Games',exact:true}).click().then(()=>waitForAccountCatalog(page));await expect(menu).toHaveAttribute('aria-expanded','false');
  // Returning from the match used to duplicate the puzzle above the challenge.
  // Count the whole catalog, including cards below the phone viewport.
  const puzzle=page.getByTestId('daily-puzzle-card');
  await expect(puzzle).toHaveCount(1);
  await expect(puzzle.getByTestId('play-puzzle')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('header-avatar-actions.png')});
  await showCatalogPlay(page);
});

test('game details and browsing share the left drawer without a full-screen button',async({page,request},info)=>{
  await stubEmptyInbox(page);
  const name=uniqueName('Navigation game'),id=await createGame(request,name);
  const player=await createUserWithFixedAvatar(request,'Navigation player 1234567890123-1234567890123');
  await loginAs(page,player);
  await stubAccountCatalog(page.context());
  for(const width of [320,390,1440]){
    const title=page.getByTestId('game-detail-scroll').getByRole('heading',{name,exact:true});
    await page.setViewportSize({width,height:844});await page.goto(`/portal#game=${id}`)
      .then(()=>expect(title).toBeVisible());
    const cover=page.getByRole('img',{name,exact:true});
    await cover.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode());
    await page.screenshot({path:info.outputPath(`drawer-game-details-${width}.png`)});
    const menu=page.getByTestId('match-menu-button'),focus=page.getByTestId('match-focus-button');
    await expect(page.getByTestId('header-games')).toHaveCount(0);
    await expect(focus).toHaveCount(0);
    await showFully(page.getByTestId('game-leaderboard'));
    await page.screenshot({path:info.outputPath(`drawer-game-leaderboard-${width}.png`)});
    if(width<1440){
      await showFully(page.getByTestId('play-online').getByRole('button',{name:'Invite your friends to play',exact:true}));
    }else{
      await showFully(title);
    }
    await menu.click();
    const games=page.getByTestId('header-games'),matches=page.getByTestId('header-matches');
    const box=(await games.boundingBox())!;expect(box.x).toBeLessThan(60);
    expect(box.y+box.height).toBeLessThanOrEqual((await matches.boundingBox())!.y);
    await expect(games).toBeInViewport({ratio:1});
    await expect(matches).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`drawer-over-game-details-${width}.png`)});
    await matches.click();await expect(page).toHaveURL(/#matches$/);
    await menu.click();await expect(matches).toHaveAttribute('aria-current','page');
    await page.getByTestId('header-chats').click();await page.getByTestId('chat-calls').click();await expect(page).toHaveURL(/#calls$/);
    await expect(page.getByRole('button',{name:'New call',exact:true})).toBeVisible();
    await page.getByTestId('toolbar-notifications').click();await closeTopDialog(page);
    await page.getByTestId('toolbar-account').click();
    if(width===320){
      const profile=page.getByRole('dialog').getByTestId('profile-backdrop').first();
      const heading=profile.getByRole('heading',{name:player.display_name,exact:true});
      const signOut=page.getByRole('dialog').getByRole('button',{name:'Log out',exact:true});
      await profile.evaluate(element=>element.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'}));
      await expect(heading).toBeInViewport({ratio:1});
      const profileBox=(await profile.boundingBox())!;
      const headingBox=(await heading.boundingBox())!;
      expect(headingBox.width).toBeGreaterThan(profileBox.width/2);
      await expect(signOut).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('drawer-account-profile-320.png')});
    }
    if(width<1440){
      await showFully(page.getByRole('dialog').getByRole('button',{name:'Request account deletion',exact:true}));
      await page.screenshot({path:info.outputPath(`drawer-account-deletion-${width}.png`)});
      const previews=page.getByRole('switch',{name:'Show message previews',exact:true});
      await showFully(previews);
      await expect(page.getByText('Show message previews',{exact:true})).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(`drawer-account-previews-${width}.png`)});
    }
    await closeTopDialog(page);
    await page.getByTestId('toolbar-brand').click().then(()=>waitForAccountCatalog(page));await expect(page.getByRole('combobox',{name:'Search games',exact:true})).toBeVisible();
    await expect(focus).toHaveCount(0);
    await showCatalogPlay(page);
    await page.screenshot({path:info.outputPath(`drawer-return-to-play-${width}.png`)});
    await showFully(page.getByTestId('page-title'));
  }
});

test('server order, hidden links and English wording apply to the left menu',async({page,request})=>{
  await stubEmptyInbox(page);
  const account=await createUser(request,uniqueName('Configured menu'));
  await loginAs(page,account);
  await page.route('**/messenger/people',route=>route.fulfill({json:[]}));
  await page.route('**/users/me/attention',route=>route.fulfill({json:{matches:0,feedback:0,calls:3}}));
  // This fixture enables pagination on the disposable non-query backend.
  await page.route('**/v2/matches?*',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{
    pagination:true,game_carousels:true,catalog_carousels:true,
    portal:{menu:['matches','chats','approvals'],hidden:['calls','store'],showProposal:false},
  }}));
  await page.route('**/i18n/bundle/en',route=>route.fulfill({json:{
    catalog:{messages:{},interface_copy:{
      Chats:'Messages','New chat':'Write a message',Inbox:'Back to messages',
      'Open New chat to find your saved contacts.':'Select Write a message to find your saved contacts.',
      'Your user code · {code}':'{code} · Your contact code',
    }},games:{},
  }}));
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await showCatalogPlay(page);
  await openMatchMenu(page);
  const actions=page.getByTestId('drawer-items').getByRole('button');
  await expect(actions.nth(0)).toHaveAttribute('data-testid','header-matches');
  await expect(actions.nth(1)).toHaveAccessibleName('Messages');
  await expect(actions.nth(0)).toBeInViewport({ratio:1});
  await expect(actions.nth(1)).toBeInViewport({ratio:1});
  for(const hidden of ['calls','store','approvals'])await expect(page.getByTestId('header-'+hidden)).toHaveCount(0);
  await closeTopDialog(page);
  await expect(page.getByTestId('match-menu-button')).toHaveText('');
  await selectDrawerItem(page,'chats');
  const compose=page.getByRole('button',{name:'Write a message',exact:true});
  await expect(page.getByText('Select Write a message to find your saved contacts.',{exact:true})).toBeInViewport({ratio:1});
  await expect(compose).toBeInViewport({ratio:1});
  await expect(page.getByText(account.user_code+' · Your contact code',{exact:true})).toBeInViewport({ratio:1});
  await compose.click();
  const inbox=page.getByRole('button',{name:'Back to messages',exact:true});
  await expect(inbox).toBeInViewport({ratio:1});
  await inbox.click();
  await expect(compose).toBeInViewport({ratio:1});
});
