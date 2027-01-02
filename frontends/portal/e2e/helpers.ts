import {randomInt} from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import {expect,test,type APIRequestContext,type Locator,type Page} from '@playwright/test';
import type {MatchDisplay} from '../src/game/matchBoardLayout';

// Pause before the credit arrives. The real JS animation can then reach
// the same point for the automatic gallery frame and the named screenshot.
export async function pauseForReward(page:Page) {
  await page.clock.pauseAt(new Date(await page.evaluate(()=>Date.now()+1000)));
}

export async function expectRewardBadge(page:Page,label:string) {
  const reward=page.getByTestId('token-reward');
  await expect(reward).toHaveText(label);
  // Past the pop at 420 ms, near the top of the confetti arc.
  await page.clock.runFor(640);
  await expect(reward).toBeInViewport({ratio:1});
  await expect.poll(()=>reward.evaluate(el=>{
    const style=getComputedStyle(el.parentElement!);
    return style.opacity==='1' && (style.transform==='none' || new DOMMatrixReadOnly(style.transform).isIdentity);
  })).toBe(true);
}

// Check the card itself as well as its board. A missing card has no image
// to check, and the text fallback can leave the rest of the layout intact.
export async function expectCompactPuzzle(page:Page,arrow:'→'|'←',position:'overview'|'scrolled') {
  const {fixedPuzzles,visualPuzzles}=test.info().config.metadata;
  if(!fixedPuzzles&&!visualPuzzles)return;
  const puzzle=page.getByTestId('game-detail-scroll').getByTestId('daily-puzzle-card');
  await expect(puzzle).toBeVisible({timeout:15000});
  await expect(puzzle).toContainText(arrow);
  if(position==='overview')await expect(puzzle).toBeInViewport({ratio:1});
  const board=puzzle.locator('img');
  await expect(board).toHaveJSProperty('naturalWidth',1200,{timeout:20000});
  await expect(board).toHaveJSProperty('naturalHeight',630);
}

export function chooseComputerDifficulty(page: Page, difficulty: 'Easy' | 'Medium' | 'Hard' = 'Easy') {
  return page.getByRole('dialog',{name:'Computer difficulty',exact:true})
    .getByRole('button',{name:difficulty,exact:true}).click();
}

export function confirmPassAndPlay(page: Page) {
  return page.getByRole('dialog',{name:'Pass and play',exact:true})
    .getByRole('button',{name:'Start match',exact:true}).click();
}

export async function capturePassAndPlaySetup(page: Page, path: string) {
  const setup=page.getByRole('dialog',{name:'Pass and play',exact:true});
  await expect(setup.getByRole('textbox',{name:'Player 2',exact:true})).toBeFocused();
  const start=setup.getByRole('button',{name:'Start match',exact:true});
  await showFully(start);
  await expect(start).toBeEnabled();
  await page.screenshot({path});
}

// A change to a page.route fixture never reaches the server's write path.
// Send its wakeup through the browser socket and let the app reread the route.
export async function mockLiveChange(page:Page, topic:'build'|'chat') {
  let publish:(()=>void)|undefined;
  await page.routeWebSocket('**/v2/live',socket=>{
    socket.onMessage(()=>{
      socket.send('ready');
      publish=()=>socket.send(topic);
    });
  });
  return async()=>{
    await expect.poll(()=>Boolean(publish)).toBe(true);
    publish!();
  };
}
// Privileged fixture calls use the standalone server directly on loopback.
export const E2E_ADMIN_HEADERS={Accept:'application/json',Authorization:'Bearer e2e-test-master'};

// Variable-length hex suffixes moved profile actions and lobby controls by
// a full line between runs. Keep the long names and use tabular digits.
export const uniqueName=(prefix:string)=>`${prefix} ${Date.now()}-${String(randomInt(10 ** 13)).padStart(13,'0')}`;

// The opening ten avatar slots load even below the fold. Do not let
// a successful first image hide a rejected request for a neighboring card.
export async function waitForStoreAvatars(page: Page) {
  const cards = page.locator('[data-testid^="store-item-avatar-"]');
  await Promise.all(Array.from({length: 10}, (_, i) =>
    cards.nth(i).locator('img').first().evaluate((image: HTMLImageElement) => image.decode())));
}

// Frame cards reserve their size before artwork is admitted. Check each
// individual image, including the rows below the first viewport.
export async function waitForStoreFrames(page: Page) {
  const cards = page.locator('[data-testid^="store-item-frame-"]');
  await expect(cards).toHaveCount(25);
  const images = cards.locator('[data-testid^="cosmetic-frame-art-"] img');
  await expect(images).toHaveCount(25);
  await images.evaluateAll(nodes => Promise.all(nodes.map(node => (node as HTMLImageElement).decode())));
}

// Collection portraits and borders load independently of the reward request.
export async function waitForCollectionArt(page: Page) {
  const artwork = page.getByTestId('store-collection-artwork');
  await artwork.first().waitFor();
  await Promise.all((await artwork.all()).flatMap(card => [
    card.getByTestId('cosmetic-avatar-circle').locator('img'),
    card.locator('[data-testid^="cosmetic-frame-art-"] img'),
  ]).map(image => image.evaluate((node: HTMLImageElement) => node.decode())));
}

// A dialog can intersect the viewport while its wrapper is still fading in.
// Check the action and all its ancestors before taking a screenshot.
export async function expectDialogActionReady(action:Locator) {
  await expect(action).toBeEnabled();
  await expect(action).toBeInViewport({ratio:1});
  await expect.poll(()=>action.evaluate(node=>{
    for(let el:Element|null=node;el;el=el.parentElement){
      if(getComputedStyle(el).opacity!=='1')return false;
    }
    const box=node.getBoundingClientRect();
    return node.contains(document.elementFromPoint(box.x+box.width/2,box.y+box.height/2));
  }),{message:`${action} should be fully opaque and receive taps`}).toBe(true);
}

// Scrolling to the nearest edge can leave a fractional row clipped at
// mobile device scales. Center the control and still require every pixel.
export async function showFully(control: Locator) {
  await expect(control).toBeVisible();
  // Restored rows and status notices can change the scroll extent on mount.
  // Keep the full-visibility requirement even if the viewport shifts.
  await expect(async () => {
    await control.evaluate(node => node.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'}));
    await expect(control).toBeInViewport({ratio: 1, timeout: 500});
  }).toPass({timeout: 5000});
}

// The individual Play buttons can push the weekly challenge and freeze
// controls below the first screen, even on wide displays.
export async function showWeeklyChallenge(page: Page) {
  await showFully(page.getByTestId('weekly-social'));
  await expect(page.getByTestId('daily-buy-freeze')).toBeInViewport({ratio: 1});
}

export async function expectChatBubbles(question:Locator,reply:Locator) {
  const bubble=(text:Locator)=>text.locator('..').evaluate(node=>{
    const box=node.getBoundingClientRect(),row=node.parentElement!.getBoundingClientRect();
    return {left:box.left-row.left,right:row.right-box.right,color:getComputedStyle(node).backgroundColor};
  });
  const mine=await bubble(question),theirs=await bubble(reply);
  expect(mine.right).toBeLessThan(1);
  expect(mine.left).toBeGreaterThan(10);
  expect(theirs.left).toBeLessThan(1);
  expect(theirs.right).toBeGreaterThan(10);
  expect(mine.color).not.toBe(theirs.color);
}

// A clamped turn label can be fully inside the viewport while hiding the name.
export async function expectTurnName(page: Page, name: string) {
  const turn = page.getByTestId('history-status');
  await expect(turn).toContainText(name);
  await expect(turn).toBeInViewport({ratio: 1});
  await expect.poll(() => turn.evaluate(node =>
    node.scrollHeight <= node.clientHeight + 1 && node.scrollWidth <= node.clientWidth + 1)).toBe(true);
}

// Exiting marks are hidden from accessibility before the SVG stops painting
// them. Inspect the board itself, including while input is inert during a send.
export async function expectPaintedMarks(page:Page,count:number,stage=page.getByTestId('game-stage')){
  // Observe both conditions in one render. An exiting piece loses its
  // label before its ghost disappears, even when the new count is zero.
  // Sample around the end of the pulse. The default backoff jumps from
  // 850 to 1850 ms and can leave every settled move idle for most of a second.
  await expect.poll(()=>stage.evaluate(node=>({
    marks:Array.from(node.querySelectorAll('g[aria-label="X"],g[aria-label="O"]'),piece=>{
      // A pulse can keep growing after the mark has reached full opacity.
      const style=getComputedStyle(piece);
      const transform=new DOMMatrixReadOnly(style.transform==='none'?undefined:style.transform);
      return [style.opacity,transform.a,transform.d];
    }),
    ghosts:node.querySelectorAll('[data-testid="history-ghost"]').length,
  })),{intervals:[100,250,300,200,200,200,300,500,1000]})
    .toEqual({marks:Array.from({length:count},()=>['1',1,1]),ghosts:0});
  await expect(stage.getByTestId('history-ghost')).toHaveCount(0);
}

export async function expectReplyAboveKeyboard(page:Page,input:Locator,send:Locator) {
  const visibleHeight=320;
  const setViewport=async (top:number,event:'resize'|'scroll')=>{
    // The keyboard changes the visual viewport while the layout viewport stays full-height.
    await page.evaluate(({height,top,event})=>{
      const viewport=window.visualViewport!;
      Object.defineProperties(viewport,{
        height:{value:height,configurable:true},
        offsetTop:{value:top,configurable:true},
      });
      viewport.dispatchEvent(new Event(event));
    },{height:visibleHeight,top,event});
    await expect(input).toBeFocused();
    await expect.poll(async()=>{
      const [field,button]=await Promise.all([input.boundingBox(),send.boundingBox()]);
      return [field,button].every(rect=>rect&&rect.y>=top&&rect.y+rect.height<=top+visibleHeight);
    }).toBe(true);
  };
  await setViewport(0,'resize');
  await setViewport(200,'scroll');
}

export async function createUser(request:APIRequestContext,name:string){const response=await request.post('/users',{data:{display_name:name}});expect(response.ok()).toBeTruthy();return response.json();}

// Keep the initial portrait and subsequent profile refreshes identical.
export async function createUserWithFixedAvatar(request:APIRequestContext,name:string){
  const user=await createUser(request,name);
  const picture_url='/static/avatars/users/cat/cat-natural-party-hat-happy.png';
  const response=await request.post('/me/avatar',{
    headers:{'X-User-Id':user.id,'X-User-Password':user.password},
    data:{picture_url},
  });
  expect(response.ok()).toBeTruthy();
  expect((await response.json()).picture_url).toBe(picture_url);
  return {...user,picture_url};
}

export async function createGame(request:APIRequestContext,name:string,options:{
  openSeat?:boolean|number[];
  supportedMatchKinds?:('computer'|'pass_and_play'|'multiplayer')[];
  matchDisplay?:MatchDisplay;
}={}){
  const payload=JSON.parse(fs.readFileSync(path.resolve(__dirname,`../../../games/declarative/tictactoe.json`),'utf8'));
  if(options.openSeat)payload.allowed_player_counts=Array.isArray(options.openSeat)?options.openSeat:[2,3];
  if(options.supportedMatchKinds)payload.supported_match_kinds=options.supportedMatchKinds;
  if(options.matchDisplay)payload.match_display=options.matchDisplay;
  payload.name=name;
  return submitGameFixture(request,payload);
}

export async function submitGameFixture(request:APIRequestContext,payload:object):Promise<string>{
  const data={category:'miscellaneous',popularity_score:50,...payload};
  let response=await request.post('/games/declarative',{data});
  let remainingWait=15000;
  // A busy admission response guarantees the import handler has yet to run.
  while([429,503].includes(response.status())&&response.headers()['x-buildplay-busy']==='1'){
    const retryAfter=response.headers()['retry-after']??'';
    if(!/^\d+$/.test(retryAfter))break;
    const delay=Math.max(1,Number(retryAfter))*1000;
    if(delay>remainingWait)break;
    remainingWait-=delay;
    await response.dispose();
    await new Promise(resolve=>setTimeout(resolve,delay));
    response=await request.post('/games/declarative',{data});
  }
  expect(response.status(),await response.text()).toBe(201);
  return (await response.json()).id;
}
export async function loginAs(page:Page,user:any){
  await page.addInitScript(account=>{
    // Playwright runs this in child frames too. Only Portal owns the account
    // store. The sandboxed game document has no access to localStorage.
    if(window!==window.top)return;
    localStorage.setItem('game-platform.accounts.v1',JSON.stringify([account]));
    localStorage.setItem('game-platform.current-account.v1',account.id);
  },user);
}

export async function ensureMatchMenuOpen(page:Page){
  const menu=page.getByTestId('match-menu-button');
  if(!await page.getByTestId('portal-drawer').isVisible())await menu.click();
  await expect(page.getByTestId('portal-drawer')).toBeVisible();
}

export async function ensureMatchMenuClosed(page:Page){
  const menu=page.getByTestId('match-menu-button');
  const drawer=page.getByTestId('portal-drawer');
  if(await drawer.isVisible())await drawer.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(menu).toHaveAttribute('aria-expanded','false');
}

export const matchDetailsDialog=(page:Page)=>page.getByRole('dialog').filter({has:page.getByTestId('match-details')});

export async function ensureMatchDetailsOpen(page:Page){
  const dialog=matchDetailsDialog(page);
  if(!await dialog.isVisible())await page.getByTestId('match-details-button').click();
  await expect(dialog).toBeVisible();
}

export async function ensureMatchDetailsClosed(page:Page){
  const dialog=matchDetailsDialog(page);
  if(await dialog.isVisible())await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(dialog).toHaveCount(0);
}

export async function selectDrawerItem(page:Page,id:string){
  await ensureMatchMenuOpen(page);
  await page.getByTestId('header-'+id).click();
}

export async function checkDrawer(page:Page,check:()=>Promise<void>){
  await ensureMatchMenuOpen(page);
  await check();
  await ensureMatchMenuClosed(page);
}

export async function currentMatchId(page:Page):Promise<string>{
  const url=new URL(page.url());
  const pending=new URLSearchParams(url.hash.slice(1)).get('match');
  if(pending)return pending;
  expect(url.pathname).toMatch(/^\/match\/[a-z]+$/);
  const preview=await page.request.get('/invites/'+url.pathname.split('/')[2],{headers:{'X-Link-Open':'0'}});
  expect(preview.ok()).toBeTruthy();
  return (await preview.json()).match.id;
}

// The loopback server uses memory storage. Its query-only messenger inbox
// otherwise returns 503 when a fixture opens the chats panel.
export async function stubEmptyInbox(page:Page){
  await page.route('**/messenger/inbox*',route=>route.fulfill({json:{items:[],older:null}}));
}
