import {test, expect,type Page} from '@playwright/test';
import {createUser, createUserWithFixedAvatar, loginAs, showFully, waitForStoreAvatars, waitForStoreFrames} from './helpers';
async function openFilters(page:Page){await page.getByRole('button',{name:'Filters',exact:true}).click();}
async function showItems(page:Page){await page.getByRole('button',{name:'Show items',exact:true}).click();}
async function openMore(page:Page,name:string,ready?:()=>Promise<void>){
  await page.getByRole('button',{name:'More',exact:true}).click();
  await page.getByTestId('store-more-menu').getByRole('button',{name,exact:true}).click().then(ready);
}

// Initial store checkpoints can otherwise retain an empty avatar halo.
async function waitForStoreArt(page:Page) {
  const preview=page.getByTestId('store-preview');
  await preview.locator('img').first().evaluate((image:HTMLImageElement)=>image.decode());
  await waitForStoreAvatars(page);
}

async function checkPreview(page: Page, expectedCost?: number) {
  if (page.viewportSize()!.width >= 1000) {
    if (expectedCost === undefined) return;
    const open = page.getByRole('button', {name: 'Review look', exact: true});
    await showFully(open);
    await open.click();
  }
  const review = page.getByRole('dialog', {name: 'Review your look'});
  await expect(review.getByText('Preview only · not equipped', {exact: true})).toBeInViewport();
  const apply = review.getByTestId('store-apply-look');
  await showFully(apply);
  if (expectedCost !== undefined) {
    await expect(apply).toBeDisabled();
    await expect(apply).toHaveText(`Buy & wear · ${expectedCost} tokens`);
    await expect(review.getByText(`Total: ${expectedCost} tokens`, {exact: true})).toBeInViewport({ratio: 1});
    await expect(review.getByText(`${expectedCost} more tokens`, {exact: true})).toBeInViewport({ratio: 1});
  }
  await review.getByRole('button', {name: 'Close dialog', exact: true}).click();
}


test('shop collection filters, safe previews and mobile layout', async ({page,request,baseURL},info) => {
  if (!baseURL || !['127.0.0.1','localhost'].includes(new URL(baseURL).hostname)) throw Error('Shop checks require a disposable local server.');
  const user = await createUser(request, 'Shop review fixture');
  await loginAs(page, user);
  const purchases: string[] = [];
  page.on('request', request => {if (['POST','PUT','DELETE'].includes(request.method()) && /\/users\/me\/(?:cosmetics|equipped)\//.test(request.url())) purchases.push(request.url());});
  await page.goto('/portal#store').then(()=>waitForStoreArt(page));
  await expect(page.locator('[data-testid^="store-item-avatar-"]')).toHaveCount(105);
  await expect(page.getByRole('heading',{name:'Profile pictures',exact:true})).toHaveCount(0);
  // Retain the overview as well as the complete first product row. At
  // laptop height the Buy buttons straddle the bottom of the viewport.
  const showFirstProduct = async (rarity?:string) => {
    const first = page.locator('[data-testid^="store-item-"]').first();
    await first.locator('img').evaluateAll(images=>Promise.all(images.map(img=>(img as HTMLImageElement).decode())));
    await showFully(first);
    await expect(first.getByRole('button',{name:/^Preview: /})).toBeInViewport({ratio:1});
    const buy = first.getByRole('button',{name:'Buy',exact:true});
    await expect(buy).toBeDisabled();
    await expect(buy).toBeInViewport({ratio:1});
    if(rarity){
      await page.screenshot({path:info.outputPath(`products-${rarity}.png`)});
    }
    await showFully(page.getByRole('heading',{name:'Store',exact:true}));
  };
  const fivePerRow = async () => {
    if (page.viewportSize()!.width < 1000) return;
    const cards = page.locator('[data-testid^="store-item-"]');
    const first = (await cards.nth(0).boundingBox())!;
    const fifth = (await cards.nth(4).boundingBox())!;
    const sixth = (await cards.nth(5).boundingBox())!;
    expect(Math.abs(first.y-fifth.y)).toBeLessThan(2);
    expect(sixth.y).toBeGreaterThan(first.y+first.height-2);
    const preview = (await page.getByTestId('store-preview').boundingBox())!;
    expect(Math.abs(preview.width-first.width)).toBeLessThan(2);
  };
  await fivePerRow();
  await expect(page.getByTestId('store-primary-tabs').getByRole('button')).toHaveCount(5);
  await expect(page.getByRole('button',{name:'Affordable',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Collections',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Legendary (10)',exact:true})).toBeVisible();
  const filterSizes = await page.getByTestId('store-rarity-bar').getByRole('button').evaluateAll(nodes=>nodes.map(n=>({width:n.getBoundingClientRect().width,height:n.getBoundingClientRect().height})));
  expect(new Set(filterSizes.map(s=>Math.round(s.width))).size).toBe(1);
  expect(new Set(filterSizes.map(s=>Math.round(s.height))).size).toBe(1);
  const firstCardHeight=(await page.locator('[data-testid^="store-item-avatar-"]').first().boundingBox())!.height;
  await expect(page.getByRole('button',{name:'Super Rare (20)',exact:true})).toBeAttached();
  expect(filterSizes[0].height).toBe(36);
  await showFirstProduct();
  await page.getByRole('button',{name:'Legendary (10)',exact:true}).click();
  await expect(page.locator('[data-testid^="store-item-avatar-"]')).toHaveCount(10);
  await showFirstProduct('legendary');
  await page.getByRole('button',{name:'Rare (20)',exact:true}).click();
  await expect(page.locator('[data-testid^="store-item-avatar-"]')).toHaveCount(20);
  await showFirstProduct('rare');
  expect(Math.abs((await page.locator('[data-testid^="store-item-avatar-"]').first().boundingBox())!.height-firstCardHeight)).toBeLessThan(2);
  await page.getByRole('textbox',{name:'Search the shop'}).fill('narwhal');
  const narwhal = page.getByTestId('store-item-avatar-animal-narwhal');
  await expect(page.locator('[data-testid^="store-item-avatar-"]')).toHaveCount(1);
  await expect(page.getByText(/^Total · 1(?: · Rare)?$/)).toBeVisible();
  await openFilters(page);
  await expect(page.getByRole('button',{name:'Show items',exact:true})).toHaveText('Show items (1)');
  await showItems(page);
  await showFully(narwhal);
  await narwhal.getByRole('button',{name:'Preview: Narwhal',exact:true}).click();
  await checkPreview(page);
  await expect(page.getByTestId('store-preview').getByRole('img')).toHaveAttribute('src', /shop\/narwhal\.png/);
  await showFully(narwhal);
  await expect(narwhal.getByRole('button',{name:'Buy',exact:true})).toBeDisabled();
  await expect(narwhal.getByText('100 more tokens',{exact:true})).toBeInViewport({ratio:1});
  await page.getByRole('button',{name:'Frames',exact:true}).click().then(()=>waitForStoreFrames(page));
  await expect(page.locator('[data-testid^="store-item-frame-"]')).toHaveCount(25);
  await fivePerRow();
  await showFirstProduct();
  for(const tier of ['Common','Uncommon','Rare','Super Rare','Legendary']) await expect(page.getByRole('button',{name:`${tier} (5)`,exact:true})).toBeAttached();
  await page.getByTestId('store-item-frame-platinum').getByRole('button',{name:'Preview: Platinum frame',exact:true}).click();
  await checkPreview(page);
  await expect(page.getByTestId('store-preview').getByTestId('cosmetic-frame-frame-platinum')).toBeVisible();
  const flame=page.getByTestId('store-item-frame-flame');
  await expect(flame.getByText('Legendary',{exact:true})).toBeVisible();
  const frameCards=page.locator('[data-testid^="store-item-frame-"]');
  for(let index=0;index<25;index++) {
    const card=frameCards.nth(index);
    const circle=card.getByTestId('cosmetic-avatar-circle');
    const bounds=await circle.boundingBox();
    expect(Math.abs(bounds!.width-bounds!.height)).toBeLessThan(.1);
    const frame=card.locator('[data-testid^="cosmetic-frame-frame-"]');
    const box=(await frame.boundingBox())!;
    expect(Math.abs(bounds!.x+bounds!.width/2-box.x-box.width/2)).toBeLessThan(.2);
    expect(Math.abs(bounds!.y+bounds!.height/2-box.y-box.height/2)).toBeLessThan(.2);
    const art=card.locator('[data-testid^="cosmetic-frame-art-"]');
    await expect(art).toBeAttached();
    const image=art.locator('img');
    await expect.poll(()=>image.evaluate((node:any)=>node.complete&&node.naturalWidth>0)).toBe(true);
    const tier=await card.getByText(/^(Common|Uncommon|Rare|Super Rare|Legendary)$/).first().textContent();
    expect(tier).toBe(['Common','Uncommon','Rare','Super Rare','Legendary'][Math.floor(index/5)]);
  }
  await page.emulateMedia({reducedMotion:'reduce'});
  await expect(page.getByTestId('cosmetic-frame-motion')).toHaveCount(0);
  await page.getByRole('button',{name:'Names',exact:true}).click();
  await expect(page.locator('[data-testid^="store-item-"]')).toHaveCount(25);
  await showFirstProduct();
  for(const tier of ['Common','Uncommon','Rare','Super Rare','Legendary']) await expect(page.getByRole('button',{name:`${tier} (5)`,exact:true})).toBeAttached();
  await page.getByRole('button',{name:'Super Rare (5)',exact:true}).click();
  await expect(page.locator('[data-testid^="store-item-"]')).toHaveCount(5);
  const superRareNames=[['moonstone','Moonstone'],['opal','Opal ink'],['rose-quartz','Rose quartz'],['jade','Jade engraving'],['frosted','Frosted glass']];
  const finishes=[];
  for(const [id,label] of superRareNames){
    const card=page.getByTestId(`store-item-effect-${id}`);
    await showFully(card);
    await card.getByRole('button',{name:`Preview: ${label}`,exact:true}).click();
    await checkPreview(page);
    await expect(page.getByTestId('store-preview-name')).not.toHaveCSS('background-image','none');
    finishes.push(await page.getByTestId('store-preview-name').evaluate(node=>getComputedStyle(node).backgroundImage));
  }
  expect(new Set(finishes).size).toBe(5);
  await page.getByRole('button',{name:'All (25)',exact:true}).click();
  await expect(page.getByTestId('store-item-effect-glow')).toBeVisible();
  await fivePerRow();
  await page.getByTestId('store-item-effect-glow').getByRole('button',{name:'Preview: Soft glow',exact:true}).click();
  await checkPreview(page);
  await expect(page.getByTestId('store-preview-name')).not.toHaveCSS('text-shadow','none');
  await page.getByTestId('store-item-effect-pulse').getByRole('button',{name:'Preview: Prismatic foil',exact:true}).click();
  await checkPreview(page,400);
  const name=page.getByTestId('store-preview-name');
  await expect(name).toHaveCSS('animation-name','none');
  await expect(name).not.toHaveCSS('background-image','none');
  await page.emulateMedia({reducedMotion:'no-preference'});
  await expect(name).toHaveCSS('animation-name','bp-shimmer');
  expect(purchases).toEqual([]);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  expect(overflow).toBe(false);
  await page.reload().then(()=>waitForStoreArt(page));
  await expect(page.getByRole('button',{name:'All (105)',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Reset preview',exact:true})).toHaveCount(0);
  // A successful reset restores the initial catalog, including the original portrait.
  await page.screenshot({path:info.outputPath('store-preview-reset.png')});
});

test('shop favorites persist, details preview safely, and collections are reviewed before purchase',async({page,request,baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw Error('Local shop fixtures only');
  const user=await createUserWithFixedAvatar(request,'Shop expanded flow');await loginAs(page,user);
  let wallet={token_balance:500,owned_cosmetic_ids:[] as string[],equipped_cosmetic_ids:[] as string[]};
  let applied:string[]=[];
  let releaseWallet!:()=>void;
  const walletReady=new Promise<void>(resolve=>{releaseWallet=resolve;});
  await page.route('**/users/me/store',async route=>{
    await walletReady;
    await route.fulfill({json:wallet});
  });
  await page.route('**/users/me/store/look',async route=>{
    const body=route.request().postDataJSON();applied=body.cosmetic_ids;
    expect(body.buy_missing).toBe(true);
    wallet={token_balance:145,owned_cosmetic_ids:applied,equipped_cosmetic_ids:applied};
    await route.fulfill({json:wallet});
  });
  const manage=page.getByRole('button',{name:'Manage equipped items',exact:true});
  try {
    await page.goto('/portal#store',{waitUntil:'domcontentloaded'}).then(()=>manage.waitFor());
    await expect(manage).toBeDisabled();
    await expect(manage).toContainText('—/5');
  } finally {
    releaseWallet();
  }
  await waitForStoreArt(page);
  await expect(manage).toContainText('0/5');
  await manage.click();
  await expect(page.getByTestId('store-equipped')).toContainText('Your default look is active.');
  await expect(page.getByTestId('store-equipped').getByText('None',{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Hide equipped items',exact:true}).click();
  await page.getByTestId('store-favorite-avatar-animal-bat').click();
  await expect(page.locator('[data-testid^="store-item-avatar-"]').first()).toHaveAttribute('data-testid','store-item-avatar-animal-bat');
  await expect(page.getByRole('button',{name:'Remove favorite: Bat',exact:true})).toBeAttached();
  await page.reload().then(()=>waitForStoreArt(page));
  await expect(page.locator('[data-testid^="store-item-avatar-"]').first()).toHaveAttribute('data-testid','store-item-avatar-animal-bat');
  await expect(page.getByRole('button',{name:'Remove favorite: Bat',exact:true})).toBeAttached();
  await openFilters(page);
  await page.getByRole('button',{name:'Favorites',exact:true}).click();
  await showItems(page);
  await expect(page.locator('[data-testid^="store-item-avatar-"]')).toHaveCount(1);
  await page.getByRole('button',{name:'View details: Bat',exact:true}).click();
  await expect(page.getByTestId('store-item-details')).toBeVisible();
  await expect(page.getByTestId('store-item-details').getByText('Profile size',{exact:true})).toBeVisible();
  expect(applied).toEqual([]);
  const details=page.getByTestId('store-item-details');
  const favorite=details.getByRole('button',{name:'Remove favorite',exact:true});
  const tryOn=details.getByRole('button',{name:'Try in my look',exact:true});
  if(page.viewportSize()!.width<600){
    await expect(tryOn).toBeInViewport({ratio:1});
    await expect(favorite).toBeInViewport({ratio:1});
  }
  await showFully(favorite);
  await tryOn.click();
  await checkPreview(page);
  await openMore(page,'Collections');
  await expect(page.getByRole('heading',{name:'Collections',exact:true})).toBeVisible();
  const collectionArt=await page.getByTestId('store-collection-ocean').getByTestId('cosmetic-frame-frame-tide').boundingBox();
  expect(collectionArt!.width).toBeGreaterThanOrEqual(150);
  await expect(page.getByTestId('store-collections')).not.toContainText('tokens to complete');
  await expect(page.getByTestId('store-collection-ocean')).toContainText('Leafy Seadragon');
  await page.getByTestId('store-collection-ocean').getByRole('button',{name:'Try complete look',exact:true}).click();
  const ocean=page.getByTestId('store-apply-look');
  await expect(ocean).toBeDisabled();
  await showFully(ocean);
  await expect(ocean).toHaveText('Buy & wear · 680 tokens');
  await expect(page.getByTestId('store-look-review').getByText('180 more tokens',{exact:true})).toBeInViewport({ratio:1});
  expect(applied).toEqual([]);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.getByTestId('store-collection-blossom').getByRole('button',{name:'Try complete look',exact:true}).click();
  await expect(page.getByTestId('store-look-review')).toBeVisible();
  await expect(page.getByTestId('store-apply-look')).toHaveText('Buy & wear · 355 tokens');
  await showFully(page.getByTestId('store-apply-look'));
  expect(applied).toEqual([]);
  await page.getByTestId('store-apply-look').click();
  await expect(page.getByTestId('store-look-review')).toHaveCount(0);
  expect(applied).toEqual(['avatar-animal-red-panda','frame-blossom','name-ember','effect-signature']);
  await expect(page.getByTestId('store-preview').locator('img').first()).toHaveAttribute('src',/red-panda\.png/);
  await expect(page.getByTestId('store-token-balance').getByText('145',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Manage equipped items',exact:true}).click();
  await expect(page.getByTestId('store-equipped').getByRole('button',{name:'Remove: Peach blossom',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Frames',exact:true}).click();
  await openFilters(page);
  await page.getByRole('button',{name:'Favorites',exact:true}).click();
  await page.getByRole('button',{name:'Affordable',exact:true}).click();
  await page.getByRole('button',{name:'Not owned',exact:true}).click();
  const ascending=page.getByRole('button',{name:'Price ↑',exact:true});
  await ascending.click();
  await expect(ascending).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('shop-filter-price-ascending.png')});
  await showItems(page);
  await expect(page.getByTestId('store-item-frame-dragon')).toHaveCount(0);
  await expect(page.getByTestId('store-item-frame-blossom')).toHaveCount(0);
  await expect(page.locator('[data-testid^="store-item-frame-"]').first()).toHaveAttribute('data-testid','store-item-frame-bronze');
  await showFully(page.getByTestId('store-item-frame-bronze'));
  await page.screenshot({path:test.info().outputPath('shop-first-affordable-unowned-frame.png')});
  await openMore(page, 'Owned');
  await showFully(page.getByTestId('store-item-frame-blossom'));
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
});

test('shop claims existing pass goals and refreshes ownership',async({page,request},info)=>{
  const user=await createUserWithFixedAvatar(request,'Shop pass flow');await loginAs(page,user);
  let claimed=false;
  const coinTier={id:'first-match',name:'Play your first match',target:1,progress:0,done:false,claimed:false,reward_tokens:5,reward_item_id:'',reward_name:'+5 tokens'};
  const tier=()=>({id:'ten-wins',name:'Win 10 games',target:10,progress:10,done:true,claimed,reward_tokens:0,reward_item_id:'frame-bronze',reward_name:'Bronze frame'});
  await page.route('**/me/record',route=>route.fulfill({json:{pass:{tiers:[coinTier,tier()],claimed:claimed?1:0,total:2}}}));
  await page.route('**/me/pass/claim',route=>{expect(route.request().postDataJSON()).toEqual({tier_id:'ten-wins'});claimed=true;return route.fulfill({json:{pass:{tiers:[tier()],claimed:1,total:1}}});});
  await page.route('**/users/me/store',route=>route.fulfill({json:{token_balance:0,owned_cosmetic_ids:claimed?['frame-bronze']:[],equipped_cosmetic_ids:[]}}));
  await page.goto('/portal#store').then(()=>waitForStoreArt(page));
  await page.getByRole('button',{name:'Frames',exact:true}).click().then(()=>waitForStoreFrames(page));
  const bronze=page.getByTestId('store-item-frame-bronze');
  const offer=bronze.getByRole('button',{name:'Also available as a reward',exact:true});
  await expect(offer).toBeVisible();
  await showFully(bronze);
  await expect(offer).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('bronze-frame-reward-offer.png')});
  await openMore(page,'Milestone rewards');
  await expect(page.getByTestId('store-pass-first-match')).toHaveCount(0);
  await expect(page.getByTestId('store-pass-ten-wins')).toContainText('Bronze frame');
  const reward=page.getByTestId('store-pass-ten-wins');
  await showFully(reward);
  await reward.getByRole('button',{name:'Claim reward',exact:true}).click();
  await expect(page.getByTestId('store-pass-ten-wins').getByText('Claimed',{exact:true})).toBeVisible();
  await openMore(page,'Owned');
  await expect(bronze).toBeVisible();
  await showFully(bronze);
  await expect(offer).toHaveCount(0);
  await bronze.getByRole('button',{name:'View details: Bronze frame',exact:true}).click();
  const details=page.getByTestId('store-item-details');
  const milestones=details.getByRole('button',{name:'Milestone rewards',exact:true});
  // On short desktop windows the large artwork fills the first view.
  // Phones should fit all three actions without scrolling.
  if(page.viewportSize()!.width>=600)await showFully(milestones);
  for(const name of ['Try in my look','Save favorite','Milestone rewards']){
    await expect(details.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('bronze-frame-owned-actions.png')});
  await milestones.click();
  const claimedLabel=reward.getByText('Claimed',{exact:true});
  await expect(claimedLabel).toBeVisible();
  await showFully(reward);
  await expect(claimedLabel).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('bronze-frame-claimed-after-return.png')});
});

test('shop backgrounds preview safely and saved looks survive reload before explicit application',async({page,request,baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw Error('Local shop fixtures only');
  await page.route('**/storage/capabilities',async route=>{
    const response=await route.fetch();
    const settings=await response.json();
    await route.fulfill({response,json:{...settings,portal:{...settings.portal,newStoreItems:['background-woodland']}}});
  });
  // Keep the same free avatar in the initial preview and the restored look.
  // A random guest portrait fills much of the phone review dialog.
  const picture='/static/avatars/users/cat/cat-natural-party-hat-happy.png';
  const user=await createUser(request,'Background review');
  await loginAs(page,{...user,picture_url:picture});
  let wallet={token_balance:500,owned_cosmetic_ids:[] as string[],equipped_cosmetic_ids:[] as string[]};
  let applied=0;
  const profile=(await (await request.get(`/users/${user.id}`)).json());
  await page.route(`**/users/${user.id}`,route=>route.fulfill({json:{...profile,picture_url:picture,original_picture_url:picture,token_balance:wallet.token_balance,background:applied?'/static/backgrounds/woodland.png':''}}));
  await page.route('**/users/me/store',route=>route.fulfill({json:wallet}));
  await page.route('**/users/me/store/look',route=>{
    expect(route.request().postDataJSON()).toEqual({cosmetic_ids:['background-woodland'],buy_missing:true,replace_equipped:true});
    applied++;wallet={token_balance:425,owned_cosmetic_ids:['background-woodland'],equipped_cosmetic_ids:['background-woodland']};return route.fulfill({json:wallet});
  });
  await page.goto('/portal#store').then(()=>waitForStoreArt(page));
  // Finish decoding the first row before the click checkpoint, even on
  // a cold cache. The cards can be laid out while their artwork is blank.
  await page.getByRole('button',{name:'Backgrounds',exact:true}).click().then(async()=>{
    const cards=page.locator('[data-testid^="store-item-background-"]');
    // Keep the count assertion and decoding in one instrumented step.
    await expect(cards).toHaveCount(25).then(()=>Promise.all(Array.from({length:5},(_,i)=>
      cards.nth(i).locator('img').first().evaluate((image:HTMLImageElement)=>image.decode()))));
  });
  await expect(page.getByRole('heading',{name:'Profile backgrounds',exact:true})).toHaveCount(0);
  await expect(page.locator('[data-testid^="store-item-background-"]')).toHaveCount(25);
  for(const tier of ['Common','Uncommon','Rare','Super Rare','Legendary'])await expect(page.getByRole('button',{name:`${tier} (5)`,exact:true})).toBeVisible();
  const woodland=page.getByTestId('store-item-background-woodland');
  await woodland.scrollIntoViewIfNeeded();
  await expect(woodland.getByText('New',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByTestId('store-item-background-sunny-meadow').getByText('New',{exact:true})).toHaveCount(0);
  const previewButton=woodland.getByRole('button',{name:'Preview: Woodland clearing',exact:true});
  await expect(previewButton).toBeInViewport({ratio:1});
  await previewButton.click();
  await checkPreview(page);
  await expect(page.getByTestId('store-preview').getByTestId('profile-backdrop-image').locator('img')).toHaveAttribute('src',/woodland\.png/);
  await expect(page.getByTestId('store-preview-halo')).toHaveCount(0);
  expect(applied).toBe(0);
  await openMore(page,'Saved looks');await page.getByRole('textbox',{name:'Look name',exact:true}).fill('Forest');
  await page.getByRole('button',{name:'Save current look',exact:true}).click();
  const savedLook=page.getByTestId('store-saved-looks').getByText('Forest',{exact:true});
  const loadLook=page.getByRole('button',{name:'Load look',exact:true});
  await showFully(loadLook);
  await expect(savedLook).toBeInViewport({ratio:1});
  await page.reload().then(()=>waitForStoreArt(page));
  await openMore(page,'Saved looks');
  await showFully(loadLook);
  await expect(savedLook).toBeInViewport({ratio:1});
  const review=page.getByTestId('store-look-review');
  const background=review.getByTestId('profile-backdrop-image').locator('img');
  await loadLook.click().then(()=>background.evaluate((image:HTMLImageElement)=>image.decode()));
  const portrait=review.locator('img[src$="'+picture+'"]');
  await expect(portrait).toHaveCount(1);
  await portrait.evaluate((image:HTMLImageElement)=>image.decode());
  await expect(review).toContainText('75 tokens');
  await expect(background).toHaveAttribute('src',/woodland\.png/);
  const applyLook=page.getByTestId('store-apply-look');
  await showFully(applyLook);
  expect(applied).toBe(0);
  await applyLook.click();await expect(page.getByTestId('store-look-review')).toHaveCount(0);
  const balance=page.getByTestId('store-token-balance');
  await balance.scrollIntoViewIfNeeded();
  await expect(balance).toContainText('425');
  await expect(balance).toBeInViewport({ratio:1});
  await expect(page.getByTestId('store-preview').getByTestId('profile-backdrop-image').locator('img')).toHaveAttribute('src',/woodland\.png/);
  expect(applied).toBe(1);
  const accountDialog=page.getByRole('dialog',{name:'Account menu',exact:true});
  const accountBalance=accountDialog.getByRole('button',{name:/^Guest account · 425 tokens ·/});
  await page.getByRole('button',{name:'Account menu',exact:true}).click().then(()=>expect(accountBalance).toBeVisible());
  await expect(accountBalance).toBeInViewport({ratio:1});
  await expect(accountDialog.getByTestId('profile-backdrop-image').locator('img')).toHaveAttribute('src',/woodland\.png/);
  await accountDialog.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.getByRole('button',{name:'Delete saved look',exact:true}).click();
  const emptyLooks=page.getByText('Your saved looks will appear here.',{exact:true});
  await showFully(emptyLooks);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
});

test('shop cosmetic pass groups wins first and orders targets within each group',async({page,request},info)=>{
  const user=await createUser(request,'Pass ordering');await loginAs(page,user);
  const make=(id:string,name:string,target:number,reward_item_id:string,reward_name:string)=>({id,name,target,progress:0,done:false,claimed:false,reward_tokens:0,reward_item_id,reward_name});
  const tiers=[make('fifty-wins','Win 50 games',50,'frame-platinum','Platinum frame'),{...make('seven-day-streak','Reach a 7-day streak',7,'','+40 tokens'),reward_tokens:40},make('ten-games','Play 10 different games',10,'avatar-animal-capybara','Capybara'),make('twenty-five-wins','Win 25 games',25,'frame-gold','Gold frame'),make('ten-wins','Win 10 games',10,'frame-bronze','Bronze frame')];
  await page.route('**/me/record',route=>route.fulfill({json:{pass:{tiers,claimed:0,total:5}}}));
  await page.goto('/portal#store').then(()=>waitForStoreArt(page));await openMore(page,'Milestone rewards');
  await expect(page.getByTestId('store-pass-group-wins')).toBeVisible();
  await expect(page.getByTestId('store-rewards')).not.toContainText('streak milestones');
  await expect(page.getByTestId('store-pass-seven-day-streak')).toHaveCount(0);
  const groupIds=await page.locator('[data-testid^="store-pass-group-"]').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('data-testid')));
  expect(groupIds).toEqual(['store-pass-group-wins','store-pass-group-games']);
  const winIds=await page.getByTestId('store-pass-group-wins').locator('[data-testid^="store-pass-"]').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('data-testid')));
  expect(winIds).toEqual(['store-pass-ten-wins','store-pass-twenty-five-wins','store-pass-fifty-wins']);
  await expect(page.getByTestId('store-pass-ten-games').getByRole('img',{name:'Capybara',exact:true})).toBeVisible();
  for(const id of [...winIds,'store-pass-ten-games']){
    const card=page.getByTestId(id!);
    await showFully(card);
    await expect(card.getByRole('button',{name:'Keep playing',exact:true})).toBeDisabled();
    await page.screenshot({path:info.outputPath(`${id}.png`)});
  }
});

test('shop collection reward is explicit, refreshes the wallet and remains claimed after reload',async({page,request})=>{
  const user=await createUser(request,'Collection reward');await loginAs(page,user);
  const owned=['avatar-animal-red-panda','frame-blossom','name-ember','effect-signature'];
  let claimed=false,claims=0;
  const status=()=>({verification_required:false,token_balance:claimed?525:500,collections:[{id:'blossom',claimed,reward_tokens:25,complete:true,owned_count:4,total:4}]});
  await page.route('**/users/me/store',route=>route.fulfill({json:{token_balance:claimed?525:500,owned_cosmetic_ids:owned,equipped_cosmetic_ids:[]}}));
  await page.route('**/users/me/store/collections',route=>route.fulfill({json:status()}));
  await page.route('**/users/me/store/collections/blossom/claim',route=>{claims++;claimed=true;return route.fulfill({json:status()});});
  // Each collection mounts a portrait and a frame after the menu closes.
  const waitForCollectionArt=async()=>{
    const artwork=page.getByTestId('store-collection-artwork');
    await artwork.first().waitFor();
    await Promise.all((await artwork.all()).flatMap(card=>[
      card.getByTestId('cosmetic-avatar-circle').locator('img'),
      card.locator('[data-testid^="cosmetic-frame-art-"] img'),
    ]).map(image=>image.evaluate((node:HTMLImageElement)=>node.decode())));
  };
  await page.goto('/portal#store').then(()=>waitForStoreArt(page));
  await openMore(page,'Collections',waitForCollectionArt);
  const blossom=page.getByTestId('store-collection-blossom');
  await expect(blossom).toContainText('4 of 4 owned');
  const claim=blossom.getByRole('button',{name:'Claim 25 tokens',exact:true});
  const receipt=blossom.getByText('Reward claimed',{exact:true});
  await expect(claim).toBeEnabled();
  await showFully(claim);
  expect(claims).toBe(0);
  await claim.click();
  await showFully(receipt);
  const balance=page.getByTestId('store-token-balance');
  await expect(balance).toContainText('525');
  await showFully(balance);
  await page.reload().then(()=>waitForStoreArt(page));
  await openMore(page,'Collections',waitForCollectionArt);
  await showFully(blossom);
  await expect(receipt).toBeInViewport({ratio:1});
  await expect(balance).toContainText('525');
  await expect(claim).toHaveCount(0);
  expect(claims).toBe(1);
});

test('partial catalogs retain the required collection size and show an initial for missing artwork',async({page,request})=>{
  await loginAs(page,await createUser(request,'Shop fallback'));
  await page.route('**/store/cosmetics',route=>route.fulfill({json:[]}));
  await page.route('**/users/me/store/collections',route=>route.fulfill({json:{collections:[],verification_required:false}}));
  const emptyCatalog=page.getByText('No items found.',{exact:true});
  await page.goto('/portal#store').then(()=>expect(emptyCatalog).toBeInViewport({ratio:1}));
  await openMore(page,'Collections');
  const card=page.getByTestId('store-collection-snow-day');
  await card.scrollIntoViewIfNeeded();
  const initial=card.getByTestId('store-avatar-initial');
  await expect(initial).toHaveText('S');
  await expect(initial).toBeInViewport({ratio:1});
  await expect(card.getByText('0 of 4 owned',{exact:true})).toBeInViewport({ratio:1});
  const tryLook=card.getByRole('button',{name:'Try complete look'});
  await expect(tryLook).toBeDisabled();
  await expect(tryLook).toBeInViewport({ratio:1});
  await expect(card).not.toContainText('Loading reward…');
});
