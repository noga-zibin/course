import {selectDrawerItem,checkDrawer,currentMatchId,ensureMatchMenuOpen,ensureMatchMenuClosed,createGame,createUser,loginAs,E2E_ADMIN_HEADERS,uniqueName} from './helpers';
import {test,expect,Page,APIRequestContext} from '@playwright/test';
import {readFileSync} from 'node:fs';
import path from 'node:path';
import sharedCopy from '../src/platform/ui-copy.json';

test.use({serviceWorkers:'allow'});

const fixture=JSON.parse(readFileSync(path.resolve(__dirname,'../../../games/declarative/tictactoe.json'),'utf8'));
test.beforeEach(async({baseURL,page,request},info)=>{if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Portal acceptance tests require a disposable loopback server.');if(/^(?:host controls|short screens|empty fitted|browser Back from a local|full localized|a delayed browser Back|bundled public-state|a genuinely finished)/.test(info.title))await restore(page,await account(request,'Player 1'));});
async function account(request:APIRequestContext,name:string){const response=await request.post('/users',{data:{display_name:name}});expect(response.ok()).toBeTruthy();return response.json();}
async function restore(page:Page,user:any){await page.addInitScript(user=>{localStorage.setItem('game-platform.accounts.v1',JSON.stringify([user]));localStorage.setItem('game-platform.current-account.v1',user.id);},user);}
async function game(request:APIRequestContext,name:string){const id=await createGame(request,name);const response=await request.get(`/games/${id}`);expect(response.ok(),await response.text()).toBeTruthy();return response.json();}

test('Chess uses the landscape board area without a duplicate title and remains playable',{tag:'@game-specific'},async({page,request})=>{
  const id='landscape-board-fixture';
  const chess=JSON.parse(readFileSync(path.resolve(__dirname,'../../../games/declarative/chess.json'),'utf8'));
  const game={...chess,id,version:1,renderer_type:'declarative',
    match_display:{compact_landscape:true,reveal_boards_in_landscape:true,active_outline_width:4,
      hidden_labels:['title'],hidden_control_strings:['text_20'],animate_own_paths:true,show_destinations:true},
    game_schemas:Object.fromEntries(['state','move','view'].map(key=>[key,chess.unit_tests[key+'_schema']]))};
  await loginAs(page,await createUser(request,uniqueName('Chess player')));
  await page.context().route(url=>url.pathname===`/games/${id}`||url.pathname===`/games/${id}/versions/1`,
    route=>route.fulfill({json:game}));
  await page.goto(`/portal#game=${id}`);
  await page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true}).click();
  const stage=page.getByTestId('game-stage'),canvas=stage.locator('svg').first();
  await expect(canvas).toBeVisible();
  await expect(stage.getByText('Chess (Declarative)',{exact:true})).toHaveCount(0);
  await page.setViewportSize({width:750,height:336});
  await expect(canvas).not.toHaveAttribute('preserveAspectRatio','none');
  await expect(canvas).toHaveAttribute('viewBox','20 96 560 560');
  expect((await canvas.boundingBox())!.width).toBe(750);
  expect((await canvas.boundingBox())!.height).toBeGreaterThan(260);
  await expect(stage.getByText('Resign',{exact:true})).toHaveCount(0);
  await stage.getByRole('button',{name:/^Select piece at row 7, column 5:/}).click();
  await stage.getByRole('button',{name:'Move to row 5, column 5',exact:true}).click();
  const blackPawn=stage.getByRole('button',{name:/^Select piece at row 2, column 5:/});
  await expect(blackPawn).toBeVisible();
  const from=await blackPawn.boundingBox();
  const to=await canvas.evaluate(svg=>{
    const position=new DOMPoint(335,341).matrixTransform((svg as unknown as SVGSVGElement).getScreenCTM()!);
    return {x:position.x,y:position.y};
  });
  await page.mouse.move(from!.x+from!.width/2,from!.y+from!.height/2);
  await page.mouse.down();
  await page.mouse.move(to.x,to.y,{steps:8});
  await page.mouse.up();
  await expect(stage.getByRole('button',{name:/^Select piece at row 8, column 6:/})).toBeVisible();
  await page.setViewportSize({width:390,height:750});
  await expect(canvas).not.toHaveAttribute('preserveAspectRatio','none');
});

test('host controls and the offline starter game retain all eight languages without changing saves',async({page,request})=>{
  test.setTimeout(120000);
  const copy=(source:string,locale:string)=>locale==='en'?source:(sharedCopy as Record<string,Record<string,string>>)[source][locale];
  const locales=(await (await request.get('/i18n/locales')).json()).locales;
  await page.goto('/portal#local');
  await page.getByRole('button',{name:'Pass and play',exact:true}).click();await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  await ensureMatchMenuOpen(page);await expect(page.getByText('Saved in the cloud',{exact:true})).toBeVisible();await ensureMatchMenuClosed(page);
  // Constructed roster fixtures exercise the API's valid 200-codepoint names;
  // they are local layout evidence, not a claim of multiplayer browser play.
  const names=['مرحباالعالم世界🙂Ω'.repeat(20), 'Alice العربية 中文 👩🏽‍🚀🦊'.repeat(20)].map(name=>Array.from(name).slice(0,200).join(''));
  await page.evaluate(names=>{for(const key of Object.keys(localStorage).filter(key=>key.startsWith('buildplay.shared.v1.'))){const data=JSON.parse(localStorage.getItem(key)!);for(const match of Object.values(data.local||{}) as any[])match.players.forEach((player:any,index:number)=>{player.name=names[index%names.length];});localStorage.setItem(key,JSON.stringify(data));}},names);
  await page.reload();await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  const saves=()=>page.evaluate(()=>Object.fromEntries(Object.keys(localStorage).filter(key=>key.startsWith('buildplay.shared.v1.')).map(key=>[key,JSON.parse(localStorage.getItem(key)!).local])));
  const original=await saves();let current='en';
  await ensureMatchMenuOpen(page);
  const board=await page.getByTestId('game-stage').locator('svg').first().elementHandle();
  for(const locale of ['es','fr','de','pt','zh','hi','ar','en']){
    await ensureMatchMenuOpen(page);
    await selectDrawerItem(page,'account');
    const entry=locales.find((item:any)=>item.code===locale),endonym=entry.native_name||entry.name||locale;
    const language=page.getByRole('button').filter({hasText:endonym});await language.last().click();
    await expect(page.locator('html')).toHaveAttribute('lang',locale);await expect(page.locator('html')).toHaveAttribute('dir',locale==='ar'?'rtl':'ltr');
    await page.getByRole('button',{name:copy('Close dialog',locale),exact:true}).click();
    await expect(page.getByRole('button',{name:copy('Play history',locale),exact:true})).toBeVisible();
    const cell=locale==='en'?'Cell {n}':fixture.translations[locale].client_strings.cell;
    await expect(page.getByRole('button',{name:cell.replace('{n}','1'),exact:true})).toBeVisible();
    expect(await board!.evaluate(node=>node===document.querySelector('[data-testid="game-stage"] svg'))).toBe(true);
    await ensureMatchMenuOpen(page);
    for(const size of [{width:320,height:480},{width:480,height:320},{width:820,height:1180},{width:1180,height:820}]){
      await page.setViewportSize(size);
      for(const name of names){const label=page.getByText(name,{exact:true});await expect(label).toHaveText(name);await expect.poll(async()=>{const box=(await label.boundingBox())!;return box.x>=-1&&box.x+box.width<=size.width+1;}).toBe(true);}
    }
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);current=locale;
  }
  expect(await saves()).toEqual(original);
});

test('short screens refit the complete board after rotation and resizing without page scrolling',async({page},info)=>{
  await page.setViewportSize({width:390,height:844});await page.goto('/portal#local');
  await page.getByRole('button',{name:'Pass and play',exact:true}).click();
  const board=page.getByLabel('Game board. Use pieces and highlighted destinations.');
  const canvas=board.locator('svg').first();await expect(page.getByRole('button',{name:'Cell 9',exact:true})).toBeAttached();
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  const route=page.url(),id=await currentMatchId(page);
  const savedMoves=()=>page.evaluate(id=>{for(const key of Object.keys(localStorage).filter(key=>key.startsWith('buildplay.shared.v1.'))){const match=JSON.parse(localStorage.getItem(key)!).local?.[id];if(match)return match.move_count;}return null;},id);
  for(const [index,viewport] of [{width:320,height:480},{width:480,height:320},{width:844,height:390},{width:390,height:844},{width:1024,height:600},{width:600,height:1024}].entries()){
    const original=await canvas.elementHandle(),cell=page.getByRole('button',{name:`Cell ${9-index}`,exact:true});
    await expect(cell).toHaveAttribute('aria-disabled','false');
    await board.focus();await page.keyboard.press('+');await page.keyboard.press('ArrowRight');
    await expect(canvas).not.toHaveAttribute('viewBox','0 0 600 560');
    await page.setViewportSize(viewport);
    await expect(canvas).toHaveAttribute('viewBox','0 0 600 560');
    await expect.poll(async()=>{const box=(await board.boundingBox())!;return box.x>=-1&&box.y>=-1&&box.x+box.width<=viewport.width+1&&box.y+box.height<=viewport.height+1;}).toBe(true);
    const geometry=(await board.boundingBox())!;expect(geometry.width).toBeCloseTo(viewport.width,0);
    await expect.poll(()=>cell.evaluate(node=>{const r=node.getBoundingClientRect();return r.x>=0&&r.y>=0&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1&&node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));})).toBe(true);
    expect(await board.evaluate(node=>{for(let p:HTMLElement|null=node as HTMLElement;p;p=p.parentElement)if(p.scrollHeight>p.clientHeight+1||p.scrollWidth>p.clientWidth+1)return false;return true;})).toBe(true);
    expect(await original!.evaluate(node=>node.isConnected)).toBe(true);expect(page.url()).toBe(route);
    await page.screenshot({path:info.outputPath(`fitted-board-${viewport.width}x${viewport.height}.png`)});
    // The very first physical pointer gesture after resize and keyboard zoom
    // must play the intended square in this same saved match.
    await cell.click();await expect(cell).toHaveCount(0);await expect.poll(savedMoves).toBe(index+1);
    await expect(page.getByRole('button',{name:'I’m ready'})).toHaveCount(0);
  }
  // Force the modal to overflow independently of the fitted board.
  await page.setViewportSize({width:390,height:480});
  await ensureMatchMenuOpen(page);
  const port=await page.getByTestId('match-details').evaluateHandle(node=>{for(let p=node.parentElement;p;p=p.parentElement)if(/auto|scroll/.test(getComputedStyle(p).overflowY))return p;throw new Error('Missing details scroll view');});
  const modalCenter=await port.evaluate(node=>{const box=node.getBoundingClientRect();return {x:box.x+box.width/2,y:box.y+box.height/2};});
  await page.mouse.move(modalCenter.x,modalCenter.y);await page.mouse.wheel(0,1800);
  await expect.poll(()=>port.evaluate(node=>node.scrollTop)).toBeGreaterThan(0);
  await ensureMatchMenuClosed(page);
  await expect(page.getByTestId('match-details')).toHaveCount(0);
  await expect(canvas).toHaveAttribute('viewBox','0 0 600 560');
  await expect.poll(async()=>{const box=(await board.boundingBox())!;return box.y>=-1&&box.y+box.height<=481;}).toBe(true);
  await page.getByRole('button',{name:'Cell 2',exact:true}).click();
  await expect.poll(savedMoves).toBe(7);expect(page.url()).toBe(route);
});

test('empty fitted board space does not scroll or pan and retains real piece taps',async({page,isMobile})=>{
  test.skip(!isMobile,'Uses the mobile project’s native touch input');
  await page.setViewportSize({width:480,height:180});await page.goto('/portal#local');await page.getByRole('button',{name:'Pass and play',exact:true}).click();
  const board=page.getByLabel('Game board. Use pieces and highlighted destinations.');
  const cell=page.getByRole('button',{name:'Cell 9',exact:true});await expect(cell).toBeInViewport();
  const before=await board.evaluate(node=>{const values=[];for(let p:HTMLElement|null=node as HTMLElement;p;p=p.parentElement)values.push(p.scrollTop);return values;});
  const remote=page.getByTestId('match-floating-controls');
  await expect.poll(async()=>{
    const [boardBox,remoteBox]=await Promise.all([board.boundingBox(),remote.boundingBox()]);
    return Boolean(boardBox&&remoteBox&&remoteBox.y+remoteBox.height<=boardBox.y+1);
  }).toBe(true);
  const bounds=(await board.boundingBox())!;
  const startY=Math.floor(bounds.y+bounds.height-5);
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:5,y:startY,id:1}]});
  for(let step=1;step<=8;step++){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:5,y:startY-(startY-bounds.y-5)*step/8,id:1}]});await page.waitForTimeout(16);}
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  expect(await board.evaluate(node=>{const values=[];for(let p:HTMLElement|null=node as HTMLElement;p;p=p.parentElement)values.push(p.scrollTop);return values;})).toEqual(before);
  await expect(board.locator('svg').first()).toHaveAttribute('viewBox','0 0 600 560');await expect(cell).toBeVisible();
  await cell.tap();await expect(cell).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeAttached();await expect(page.getByRole('button',{name:'I’m ready'})).toHaveCount(0);
});

test('the address bar shares a multiplayer lobby and keeps the same link after play starts',async({page,request,browser,baseURL})=>{
  const user=await account(request,'Reload player'),created=await game(request,uniqueName('Reload game'));
  await restore(page,user);await page.goto(`/portal#game=${created.id}`);
  await expect(page.getByText('Computer opponents',{exact:true})).toHaveCount(0);
  await expect(page.getByText('Who can join?',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Find an open match',exact:true})).toHaveCount(0);
  await expect(page.getByTestId('play-computer').getByRole('button',{name:'Play against the computer',exact:true})).toBeVisible();
  const creation=page.waitForRequest(request=>request.method()==='POST'&&new URL(request.url()).pathname==='/matches');
  await page.getByTestId('play-online').getByRole('button',{name:'Invite your friends to play',exact:true}).click();
  await page.getByRole('dialog',{name:'Multiplayer',exact:true}).getByRole('button',{name:'Invite your friends to play',exact:true}).click();
  const submitted=await creation,body=submitted.postDataJSON();
  expect(body).toEqual({game_id:created.id,bet_per_player:0,turn_seconds:null,match_kind:'multiplayer',target_player_count:2,num_computer_opponents:0,client_match_id:expect.any(String)});
  expect(body.client_match_id).toBeTruthy();expect(submitted.headers()['idempotency-key']).toBe(body.client_match_id);
  await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeVisible();
  await expect(page.getByText(/^(?:Public match|Invite only)$/)).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Add a computer',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Remove a computer',exact:true})).toHaveCount(0);
  const selected=body.client_match_id;
  const state=await (await request.get(`/matches/${selected}`)).json();
  expect(state.id).toBe(body.client_match_id);expect(state.match_kind).toBe('multiplayer');
  expect(state.players).toHaveLength(1);expect(state.players[0].kind).toBe('human');
  expect(state).not.toHaveProperty('private');
  expect(state.invite_code).toMatch(/^[a-z]{4}$/);
  await expect(page).toHaveURL(new RegExp(`/match/${state.invite_code}$`));
  const resumed=page.waitForResponse(response=>new URL(response.url()).pathname===`/invites/${state.invite_code}`);
  await page.reload();
  await resumed;
  await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeVisible();
  const inviteUrl=page.url();
  await expect(page).toHaveURL(new RegExp(`/match/${state.invite_code}$`));
  expect(await page.evaluate(id=>Object.keys(localStorage).filter(key=>key.startsWith('buildplay.shared.v1.')).some(key=>{const data=JSON.parse(localStorage.getItem(key)!);return data.selectedId===id&&data.responses?.[`/matches/${id}`]?.id===id;}),body.client_match_id)).toBe(true);
  const opened:string[]=[];page.on('request',request=>opened.push(new URL(request.url()).pathname));
  await page.goto('/portal#matches');
  await expect(page.getByText('Open matches you can join',{exact:true})).toHaveCount(0);
  expect(opened).not.toContain('/matches/open');expect(opened).not.toContain('/v2/matches/open');
  const guest=await account(request,'Copied link guest');
  const guestContext=await browser.newContext({baseURL});
  try {
    const joined=await guestContext.newPage();
    await restore(joined,guest);
    await joined.goto(inviteUrl);
    await expect(joined.getByTestId('game-stage')).toBeVisible();
    await expect(joined).toHaveURL(inviteUrl);
    await joined.reload();
    await expect(joined.getByTestId('game-stage')).toBeVisible();
    await expect(joined).toHaveURL(inviteUrl);
  } finally { await guestContext.close(); }
});

test('spectators can watch existing matches after the game leaves the catalog',async({page,request})=>{
  await restore(page,await account(request,'Archived match spectator'));
  const host=await account(request,'Archived match host'),opponent=await account(request,'Archived match opponent'),created=await game(request,uniqueName('Archived public match'));
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const response=await request.post('/matches',{headers,data:{game_id:created.id}});expect(response.ok()).toBeTruthy();const match=await response.json();
  const joined=await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password}});expect(joined.ok()).toBeTruthy();
  const moved=await request.post(`/matches/${match.id}/moves`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password},data:{move:{cell:0},expected_move_count:0}});expect(moved.ok()).toBeTruthy();
  const withdrawal=await request.post(`/games/${created.id}/unpublish`,{headers:E2E_ADMIN_HEADERS});expect(withdrawal.ok(),await withdrawal.text()).toBeTruthy();
  expect((await request.get(`/games/${created.id}/versions/${created.version}`)).status()).toBe(404);
  const packageResponse=page.waitForResponse(response=>new URL(response.url()).pathname===`/matches/${match.id}/game`);
  await page.goto(`/portal#match=${match.id}`);expect((await packageResponse).ok()).toBeTruthy();await ensureMatchMenuOpen(page);
  await expect(page.getByRole('heading',{name:created.name,exact:true})).toBeVisible();
  await expect(page.getByTestId('game-stage')).toBeVisible();
  await expect(page.getByText('Game in progress',{exact:true})).toBeVisible();
  await expect(page.getByText(/^(?:Public match|Invite only)$/)).toHaveCount(0);
  await page.reload();await ensureMatchMenuOpen(page);await expect(page.getByRole('heading',{name:created.name,exact:true})).toBeVisible();
  await expect(page.getByTestId('game-stage')).toBeVisible();
  await expect(page.getByText('Game in progress',{exact:true})).toBeVisible();
});

test('a failed direct game load offers a return to the catalog',async({page,request})=>{
  await restore(page,await account(request,'Direct game visitor'));
  const id='00000000-0000-4000-8000-00000000b710';
  await page.context().route('**/games/'+id,route=>route.fulfill({status:503,json:{detail:'Fixture temporarily unavailable'}}));
  await page.goto('/portal#game='+id);
  const back=page.getByRole('button',{name:'Back to games',exact:true});
  await expect(back).toBeVisible();
  await expect(page.getByText('Loading game…',{exact:true})).toHaveCount(0);
  await back.click();
  await expect(page.getByRole('combobox',{name:'Search games',exact:true})).toBeVisible();
});

test('a visible catalog row recovers from a gateway timeout without reopening the catalog',async({page,request})=>{
  await restore(page,await account(request,'Catalog recovery viewer'));
  const rules=await game(request,uniqueName('Catalog row recovery'));
  const card={id:rules.id,version:rules.version,name:rules.name,description:rules.description,
    allowed_player_counts:rules.allowed_player_counts,renderer_type:rules.renderer_type};
  await page.setViewportSize({width:1100,height:1000});
  await page.context().route('**/v2/games/carousels',route=>route.fulfill({json:[{id:'miscellaneous',title:'Miscellaneous'}]}));
  let reads=0;
  await page.context().route('**/v2/games/carousels/miscellaneous?*',route=>{
    if (++reads===1) return route.fulfill({status:504,json:{detail:'Gateway timeout'}});
    return route.fulfill({json:{items:[card],next_cursor:null}});
  });
  await page.goto('/portal');
  await expect(page.getByTestId('category-miscellaneous').getByRole('link',{name:'Play '+card.name,exact:true})).toBeVisible();
  expect(reads).toBe(2);
});

test('the first play-mode tap works while an uncached game is downloading',async({page,request})=>{
  const rules=await game(request,uniqueName('First match'));
  const card={id:rules.id,version:rules.version,name:rules.name,description:rules.description,
    allowed_player_counts:rules.allowed_player_counts,renderer_type:rules.renderer_type};
  await restore(page,await account(request,'First game guest'));
  await page.context().route('**/v2/games/carousels',route=>route.fulfill({json:[{id:'miscellaneous',title:'Miscellaneous'}]}));
  await page.context().route('**/v2/games/carousels/miscellaneous?*',route=>route.fulfill({json:{items:[card],next_cursor:null}}));
  let release!:()=>void,downloads=0;
  const downloading=new Promise<void>(resolve=>{release=resolve;});
  await page.context().route(url=>url.pathname==='/games/'+rules.id,async route=>{
    downloads++;await downloading;await route.continue();
  });
  try {
    await page.goto('/portal');
    await page.getByRole('link',{name:'Play '+card.name,exact:true}).first().click();
    await page.getByRole('button',{name:'Pass and play',exact:true}).click();
    await expect.poll(()=>downloads).toBe(1);
    release();
    await expect(page).toHaveURL(/\/match\/[a-z]+$/);
    await expect(page.getByTestId('game-stage')).toBeVisible();
    expect(downloads).toBe(1);
  } finally {release();}
});

test('How to play opens from a catalog summary while the game package is downloading',async({page,request})=>{
  await restore(page,await account(request,'Instructions viewer'));
  const created=await game(request,uniqueName('Downloading instructions'));
  const card={id:created.id,version:created.version,name:created.name,description:created.description,
    allowed_player_counts:created.allowed_player_counts,renderer_type:created.renderer_type};
  await page.setViewportSize({width:390,height:844});
  await page.context().route('**/v2/games/carousels',route=>route.fulfill({json:[{id:'miscellaneous',title:'Miscellaneous'}]}));
  await page.context().route('**/v2/games/carousels/miscellaneous?*',route=>route.fulfill({json:{items:[card],next_cursor:null}}));
  let release!:()=>void;
  const downloading=new Promise<void>(resolve=>{release=resolve;});
  await page.context().route(url=>url.pathname==='/games/'+created.id,async route=>{
    await downloading;await route.continue();
  });
  try {
    await page.goto('/portal');
    await page.getByRole('link',{name:'Play '+card.name,exact:true}).first().click();
    const detailRules=page.getByRole('button',{name:'How to play',exact:true});
    await expect(detailRules).toHaveAttribute('aria-expanded','false');
    await detailRules.click();
    await expect(detailRules).toHaveAttribute('aria-expanded','true');
    await expect(page.getByText('Loading…',{exact:true})).toBeVisible();
    release();
    await expect(page.getByTestId('game-instructions')).toContainText(created.game_logic_rules);
    await expect(detailRules).toHaveAttribute('aria-expanded','true');
  } finally {release();}
});

test('browser Back from a local match restores its game detail screen and play controls',async({page,request})=>{
  const created=await game(request,uniqueName('History game'));await page.goto(`/game/${created.id}`);
  await page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true}).click();await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);const matchUrl=page.url();await page.goBack();
  await expect(page).toHaveURL(new RegExp(`/game/${created.id}$`));await expect(page.getByRole('heading',{name:created.name,exact:true})).toBeVisible();
  await expect(page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true})).toBeVisible();
  await page.goto('/portal');
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
  await page.goto(matchUrl);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  await page.goBack();
  await expect(page).toHaveURL(/\/portal$/);
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
});

test('walkthrough remote autoplays silent moves and waits before the winning move',async({page,request})=>{
  await restore(page,await account(request,'Walkthrough viewer'));
  await page.setViewportSize({width:390,height:667});
  const created=await game(request,uniqueName('Walkthrough playback'));
  // Three silent replies separate the opening from the winning move.
  const moves=[4,0,2,6,3,7,5];
  const captions=['Take the center.','Claim a corner.','Threaten the diagonal.',null,null,null,'Complete the middle row to win.'];
  created.walkthrough={steps:[{text:'Make a line of three.'},...moves.map((cell,index)=>({move:{cell},text:captions[index]}))]};
  await page.route(url=>url.pathname===`/games/${created.id}`||url.pathname===`/games/${created.id}/versions/${created.version}`,route=>route.fulfill({json:created}));
  await page.goto(`/portal#game=${created.id}`);
  await page.getByTestId('game-detail-walkthrough').click();
  const next=page.getByTestId('walkthrough-next'),caption=page.getByTestId('walkthrough-text');
  const body=page.getByTestId('walkthrough-body-scroll'),footer=page.getByTestId('walkthrough-navigation');
  await expect(next).toBeInViewport();
  await expect(body).toBeVisible();
  const bodyBounds=await body.boundingBox(),footerBounds=await footer.boundingBox();
  expect(bodyBounds!.y+bodyBounds!.height).toBeLessThanOrEqual(footerBounds!.y);
  expect(footerBounds!.y+footerBounds!.height).toBeGreaterThan(627);

  for(const text of captions.slice(0,3)){
    await next.click();await expect(caption).toHaveText(text!);
    await expect.poll(()=>body.evaluate(node=>node.scrollHeight-node.clientHeight)).toBeLessThanOrEqual(1);
  }
  await next.click();
  const remotePlay=page.getByTestId('history-play');
  await expect(remotePlay).toHaveAccessibleName('Pause history');
  await remotePlay.click();await expect(remotePlay).toHaveAccessibleName('Play history');
  await page.getByTestId('history-next').click();
  await remotePlay.click();
  await expect(caption).toHaveText(captions[6]!,{timeout:20000});
  await next.click();await expect(caption).toHaveText('Match finished');
  await page.getByTestId('walkthrough-back').click();await expect(caption).toHaveText(captions[6]!);
  await page.getByTestId('walkthrough-back').click();
  await page.getByTestId('history-start').click();await expect(caption).toHaveText(captions[2]!);
  await next.click();await page.getByTestId('history-end').click();await expect(caption).toHaveText(captions[6]!);
  await page.setViewportSize({width:900,height:600});
  await expect(body).toHaveCount(0);
});

test('full localized instructions remain available between public turns, at game end and read-only replay',async({page,request})=>{
  const created=await game(request,uniqueName('Instruction game'));await page.goto(`/portal#game=${created.id}`);
  const detailRules=page.getByTestId('game-detail-rules');
  await expect(detailRules).toHaveAttribute('aria-expanded','false');
  await expect(page.getByTestId('game-instructions')).toHaveCount(0);
  await detailRules.click();
  await expect(detailRules).toHaveAttribute('aria-expanded','true');
  await detailRules.click();
  await expect(page.getByTestId('game-instructions')).toHaveCount(0);
  await detailRules.click();
  await selectDrawerItem(page,'account');await page.getByRole('button').filter({hasText:'العربية'}).last().click();
  await expect(page.locator('html')).toHaveAttribute('lang','ar');await page.getByRole('button',{name:sharedCopy['Close dialog'].ar,exact:true}).click();
  await expect(page.getByTestId('game-instructions')).toContainText(created.translations.ar.game_logic_rules);
  await expect(page.getByTestId('game-instructions')).toContainText(created.translations.ar.game_ui_rules);
  await page.getByTestId('game-detail-walkthrough').click();
  const caption=page.getByTestId('walkthrough-text');
  const steps=created.walkthrough.steps;
  await expect(caption).toHaveText(created.translations.ar.tutorial_strings[steps[0].text]);
  await page.getByTestId('walkthrough-next').click();
  await expect(caption).toHaveText(created.translations.ar.tutorial_strings[steps[1].text]);
  await expect(page.getByTestId('walkthrough-stage')).toBeVisible();
  await page.getByTestId('walkthrough-exit').click();
  await selectDrawerItem(page,'account');await page.getByRole('button').filter({hasText:'English'}).last().click();
  await expect(page.locator('html')).toHaveAttribute('lang','en');await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByTestId('game-instructions')).toContainText(created.game_logic_rules);
  await expect(page.getByTestId('game-instructions')).not.toContainText(created.translations.ar.game_logic_rules);
  await page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true}).click();
  await expect(page.getByTestId('game-stage')).toBeVisible();
  const boardBounds=await page.getByTestId('game-stage').boundingBox();await ensureMatchMenuOpen(page);
  await expect(page.getByText('Saved in the cloud',{exact:true})).toBeVisible();
  const helpButton=page.getByRole('button',{name:'How to play',exact:true});
  await expect(helpButton).toBeVisible();await expect(page.getByRole('dialog',{name:'Match menu',exact:true})).toBeVisible();
  expect(await page.getByTestId('game-stage').boundingBox()).toEqual(boardBounds);
  for(const [index,cell] of [1,4,2,5,3].entries()){
    if(index){
      await expect(page.getByTestId('game-stage')).toBeVisible();await expect(page.getByRole('button',{name:'I’m ready'})).toHaveCount(0);
      await ensureMatchMenuOpen(page);
      await page.getByRole('button',{name:'How to play',exact:true}).click();await expect(page.getByTestId('game-instructions')).toContainText(created.game_logic_rules);
      await page.getByRole('button',{name:'Close dialog',exact:true}).click();
    }
    await ensureMatchMenuClosed(page);
    const target=page.getByRole('button',{name:`Cell ${cell}`,exact:true});await target.click();await expect(target).toHaveCount(0);
  }
  await ensureMatchMenuOpen(page);
  await expect(page.getByTestId('match-outcome')).toHaveText('Player 1 won');
  const svg=await page.getByTestId('game-stage').locator('svg').first().elementHandle();
  await page.getByRole('button',{name:'How to play',exact:true}).click();await expect(page.getByTestId('game-instructions')).toContainText(created.game_ui_rules);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();expect(await svg!.evaluate(node=>node===document.querySelector('[data-testid="game-stage"] svg'))).toBe(true);
  await ensureMatchMenuClosed(page);await page.getByRole('button',{name:'Previous move',exact:true}).click();await expect(page.getByTestId('history-status')).toHaveText('Move 4 of 5');
  await ensureMatchMenuOpen(page);
  await page.getByRole('button',{name:'How to play',exact:true}).click();await expect(page.getByTestId('game-instructions')).toContainText(created.game_logic_rules);
  await expect(page.getByTestId('game-stage').locator('[role="button"][aria-disabled="false"]')).toHaveCount(0);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();await expect(page.getByTestId('match-outcome')).toHaveText('Player 1 won');
});

test('a delayed browser Back response cannot replace newer Matches navigation',async({page,request})=>{
  const created=await game(request,uniqueName('Delayed history game'));await page.goto(`/portal#game=${created.id}`);
  await page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true}).click();await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  let release!:()=>void,started!:()=>void;
  const held=new Promise<void>(resolve=>{release=resolve;}),requested=new Promise<void>(resolve=>{started=resolve;});
  await page.context().route(`**/games/${created.id}`,async route=>{started();await held;await route.continue();});
  await page.goBack();await requested;
  await selectDrawerItem(page,'matches');await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  const response=page.waitForResponse(response=>new URL(response.url()).pathname===`/games/${created.id}`);
  release();await (await response).finished();
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  await expect(page).toHaveURL(/#matches$/);await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
});

test('campaign arrival persists before login and attributes the guest signup',async({page,request})=>{
  const name=uniqueName('Arrival campaign');
  const key=uniqueName('arrival-campaign').toLowerCase().replace(/[^a-z0-9]+/g,'-').slice(0,50);
  const created=await request.post('/admin/experiments/campaign-links',{headers:E2E_ADMIN_HEADERS,data:{name,key}});
  expect(created.status()).toBe(201);
  const campaign=await created.json();
  try{
    await page.goto(`/c/${key}`);
    await expect(page).toHaveURL(new RegExp(`/portal\\?campaign=${key}$`));
    await expect.poll(()=>page.evaluate(()=>localStorage.getItem('game-platform.experiment-campaign.v1'))).toBe(key);
    // Drop the query before logging in: attribution must survive navigation.
    await page.goto('/portal');
    await page.getByRole('button',{name:'Continue with: Guest',exact:true}).click();
    const guestName=uniqueName('Campaign guest');
    await page.getByRole('textbox',{name:/Your name|Display name/}).fill(guestName);
    const signupRequest=page.waitForRequest(request=>request.method()==='POST'&&new URL(request.url()).pathname==='/users');
    await page.getByRole('button',{name:'Continue as guest',exact:true}).click();
    const signup=await signupRequest;
    expect(signup.headers()['x-campaign-code']).toBe(key);
    expect(signup.headers()['authorization']).toBeUndefined();
    await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu'})).toHaveAccessibleDescription(guestName));
    await page.reload();
    await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu'})).toHaveAccessibleDescription(guestName));
    expect(await page.evaluate(()=>localStorage.getItem('game-platform.experiment-campaign.v1'))).toBe(key);
    const stats=await request.get('/admin/experiments',{headers:E2E_ADMIN_HEADERS});
    expect(stats.ok()).toBeTruthy();
    const variant=(await stats.json()).campaign_experiment.variants.find((item:{key:string})=>item.key===key);
    expect(variant).toMatchObject({clicks:1,signups:1});
  }finally{
    await request.delete(`/admin/experiments/ad-campaigns/variants/${campaign.variant_id}`,{headers:E2E_ADMIN_HEADERS});
  }
});

for(const savedLayout of ['hamburger','left'])test(`navigation stays directly accessible with the saved ${savedLayout} layout`,async({page,request})=>{
  await restore(page,await account(request,'Navigation layout viewer'));
  await page.addInitScript(layout=>localStorage.setItem('buildplay.navigation.v2',layout),savedLayout);
  await page.goto('/portal');
  await expect(page.getByRole('button',{name:'Navigation menu',exact:true})).toHaveCount(0);
  await expect(page.getByText('☰',{exact:true})).toHaveCount(0);
  await checkDrawer(page,async()=>{for(const name of ['Games','Matches'])await expect(page.getByRole('button',{name,exact:true})).toHaveCount(1);});
  await expect(page.getByRole('button',{name:'On this device',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Invites',exact:true})).toHaveCount(0);
  await selectDrawerItem(page,'matches');
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await selectDrawerItem(page,'account');
  await expect(page.getByRole('button',{name:'Close dialog',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByRole('button',{name:'Preferences',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Privacy',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Navigation layout: Menu',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Navigation layout: Top navigation',exact:true})).toHaveCount(0);
  for(const width of [1200,900,390]){
    await page.setViewportSize({width,height:850});
    await selectDrawerItem(page,'matches');
    await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
    await selectDrawerItem(page,'matches');
    await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
    await expect(page.getByRole('button',{name:'Navigation menu',exact:true})).toHaveCount(0);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  }
});

test('a full legacy browser cache is evicted automatically while durable saves and new offline play survive',async({page,request,context})=>{
  const created=await game(request,uniqueName('Quota recovery game'));
  await page.addInitScript(()=>{
    const write=Storage.prototype.setItem;
    const pending={requestId:'preserved-legacy-request',body:{move:{cell:2},expected_move_count:4},baseState:{original:true},baseTurn:[1]};
    if(!sessionStorage.getItem('quota-test-seeded')){
      const legacy={responses:{'/old-unused-download':'x'.repeat(350000),'/matches/pending':{id:'pending',game_id:'preserved',game_version:7},'/games/preserved/versions/7':{server_code:'exact saved rules'}},cacheAccess:{'/old-unused-download':1},queues:{pending:[pending]},conflicts:{},local:{},archives:[{source:'original recovery'}],archivedMatches:[],selectedId:null,unknownRecovery:{keep:true}};
      write.call(localStorage,'game-platform.portal.v1.visitor',JSON.stringify(legacy));
      write.call(localStorage,'game-platform.i18n-bundle.v1:unused',JSON.stringify({data:'y'.repeat(100000)}));
      write.call(localStorage,'game-platform.i18n-recency.v1',JSON.stringify({clock:Date.now(),entries:[{key:'game-platform.i18n-bundle.v1:unused',at:Date.now()}]}));
      write.call(localStorage,'game-platform.accounts.v1','[]');
      write.call(localStorage,'game-platform.current-account.v1','visitor');
      write.call(localStorage,'buildplay.shared.v1.other-account','protected other account bytes');
      sessionStorage.setItem('quota-test-seeded','1');
    }
    const size=()=>Object.keys(localStorage).reduce((n,key)=>n+new TextEncoder().encode(key+localStorage.getItem(key)).length,0);
    const limit=Number(sessionStorage.getItem('quota-test-limit'))||size()+1024;sessionStorage.setItem('quota-test-limit',String(limit));
    Storage.prototype.setItem=function(key:string,value:string){
      const replaced=new TextEncoder().encode(key+(this.getItem(key)||'')).length;
      if(this===localStorage&&size()-replaced+new TextEncoder().encode(key+value).length>limit)throw new DOMException('The quota has been exceeded.','QuotaExceededError');
      write.call(this,key,value);
    };
  });
  await page.goto(`/portal#game=${created.id}`);
  await expect(page.getByRole('dialog',{name:'Log in',exact:true})).toBeVisible();
  await expect(page.getByText(/Could not save downloaded data|Saved data needs attention/)).toHaveCount(0);
  await expect.poll(()=>page.evaluate(()=>{
    const legacy=localStorage.getItem('game-platform.portal.v1.visitor');
    return legacy!==null&&!Object.hasOwn(JSON.parse(legacy).responses,'/old-unused-download');
  })).toBe(true);
  const preserved=await page.evaluate(()=>{
    const legacy=JSON.parse(localStorage.getItem('game-platform.portal.v1.visitor')!);
    const current=Object.keys(localStorage).find(key=>key.startsWith('buildplay.shared.v1.')&&key.endsWith('.visitor'))!;
    return {legacy,saved:JSON.parse(localStorage.getItem(current)!),credentials:localStorage.getItem('game-platform.accounts.v1'),selection:localStorage.getItem('game-platform.current-account.v1'),other:localStorage.getItem('buildplay.shared.v1.other-account')};
  });
  expect(preserved.legacy.responses['/old-unused-download']).toBeUndefined();
  expect(preserved.saved.responses['/old-unused-download']).toBeUndefined();
  expect(preserved.legacy.queues.pending[0].requestId).toBe('preserved-legacy-request');
  expect(preserved.saved.queues).toEqual({});
  expect(preserved.saved.archives).toEqual([]);
  expect(preserved.legacy.unknownRecovery).toEqual({keep:true});
  expect(preserved.saved.responses['/games/preserved/versions/7']).toBeUndefined();
  expect(preserved.credentials).toBe('[]');expect(preserved.selection).toBe('visitor');expect(preserved.other).toBe('protected other account bytes');
  const owner=await createUser(request,'Player 1');await loginAs(page,owner);await page.reload();await checkDrawer(page,()=>expect(page.getByTestId('header-account')).toHaveAccessibleName('Account menu'));await expect(page.getByRole('heading',{name:created.name,exact:true})).toBeVisible();
  await page.evaluate(async()=>{if('serviceWorker'in navigator)await navigator.serviceWorker.ready;});await context.setOffline(true);
  await page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true}).click();
  await page.getByRole('button',{name:'Cell 1',exact:true}).click();
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
  await page.reload();await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);await expect(page.getByRole('button',{name:'I’m ready',exact:true})).toHaveCount(0);
  await expect(page.getByText(/Could not save downloaded data|Saved data needs attention/)).toHaveCount(0);
});

test('guest identity survives reload, shared navigation stays responsive, and bug reporting works',async({page})=>{
  const errors:string[]=[];page.on('pageerror',error=>errors.push(error.message));
  await page.goto('/portal');
  await page.getByRole('button',{name:'Continue with: Guest',exact:true}).click();
  await page.getByRole('textbox',{name:/Your name|Display name/}).fill('Shared guest');
  await page.getByRole('button',{name:/Continue as guest/}).click();
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu'})).toHaveAccessibleDescription('Shared guest'));
  await page.reload();await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu'})).toHaveAccessibleDescription('Shared guest'));
  await page.getByRole('button',{name:'Report a bug or request a feature',exact:true}).click();
  await page.getByRole('textbox',{name:'Bug or feature request'}).fill('The shared portal feedback acceptance check.');
  await page.getByRole('button',{name:'Send report',exact:true}).click();await expect(page.getByText('Thanks! Your report was sent.')).toBeVisible();
  await page.getByRole('button',{name:'Close',exact:true}).click();
  await selectDrawerItem(page,'matches');
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await selectDrawerItem(page,'account');
  await expect(page.getByRole('button',{name:'Privacy',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBeTruthy();
  expect(errors).toEqual([]);
});

test('bundled public-state game is playable offline without handoffs, persists, and replays',async({page,context})=>{
  await page.goto('/portal#local');
  await page.getByRole('button',{name:'Pass and play',exact:true}).click();
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  // Account preferences stay reachable through the match menu.
  await ensureMatchMenuOpen(page);
  await selectDrawerItem(page,'account');await expect(page.getByRole('button',{name:/Language:.*English/})).toBeVisible();await page.getByRole('button',{name:'Close dialog'}).click();await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  // Install/cache the universal shell before taking the device offline.
  await page.evaluate(async()=>{if('serviceWorker'in navigator)await navigator.serviceWorker.ready;});
  await context.setOffline(true);
  await page.getByRole('button',{name:'Cell 1',exact:true}).click();await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();await expect(page.getByRole('button',{name:'I’m ready'})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Play history',exact:true})).toBeEnabled();
  await expect(page.getByRole('button',{name:'Previous move',exact:true})).toBeEnabled();
  await page.reload();await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);await expect(page.getByRole('button',{name:'I’m ready'})).toHaveCount(0);
  for(const cell of [4,2,5,3]){await page.getByRole('button',{name:`Cell ${cell}`,exact:true}).click();await expect(page.getByRole('button',{name:'Cell '+cell,exact:true})).toHaveCount(0);}
  await ensureMatchMenuOpen(page);
  await expect(page.getByTestId('match-outcome')).toHaveText('Player 1 won');
  await ensureMatchMenuClosed(page);await page.getByRole('button',{name:'Previous move',exact:true}).click();await expect(page.getByTestId('history-status')).toHaveText('Move 4 of 5');
  await page.getByRole('button',{name:'Play history',exact:true}).click();await expect(page.getByTestId('history-status')).toHaveCount(0);await ensureMatchMenuOpen(page);await expect(page.getByTestId('match-outcome')).toHaveText('Player 1 won');await ensureMatchMenuClosed(page);await expect(page.getByRole('button',{name:'Play history',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Go to end',exact:true})).toBeDisabled();
  await context.setOffline(false);
  await page.goto('/portal#local');
  await expect(page.getByTestId('match-outcome')).toHaveText('Player 1 won');
});

test('a genuinely finished local draw stays translated offline in detail and match list',async({page,context})=>{
  await page.goto('/portal#local');await page.getByRole('button',{name:'Pass and play',exact:true}).click();
  for(const cell of [1,2,3,5,4,6,8,7,9]){
    const target=page.getByRole('button',{name:`Cell ${cell}`,exact:true});await target.click();await expect(target).toHaveCount(0);
  }
  await ensureMatchMenuOpen(page);
  await expect(page.getByTestId('match-outcome')).toHaveText('Draw');
  // Spanish has never been downloaded in this fresh browser context.
  await context.setOffline(true);
  await selectDrawerItem(page,'account');
  await page.getByRole('button',{name:/Language:.*Español/}).click();
  await expect(page.locator('html')).toHaveAttribute('lang','es');
  await page.getByRole('button',{name:'Cerrar diálogo',exact:true}).click();
  await ensureMatchMenuOpen(page);
  await expect(page.getByTestId('match-outcome')).toHaveText('Empate');
  await page.goto('/portal#local');await expect(page.getByTestId('match-outcome')).toHaveText('Empate');
});

test('short invitation starts the match after guest sign-in and lets the guest move first',async({page,request})=>{
  test.setTimeout(120000);
  const owner=await account(request,'Invite host'),created=await game(request,`Shared invite ${Date.now()}`),headers={'X-User-Id':owner.id,'X-User-Password':owner.password};
  const response=await request.post('/matches',{headers,data:{game_id:created.id}});expect(response.ok()).toBeTruthy();const match=await response.json();
  expect(match.invite_code).toMatch(/^[a-z]{4}$/);
  let joinCodeReads = 0;
  page.on('request', request => {
    if (request.method() === 'GET' && new URL(request.url()).pathname === `/matches/${match.id}/join-code`) joinCodeReads++;
  });
  await page.goto(`/match/${match.invite_code}`);await expect(page.getByRole('dialog',{name:'Log in',exact:true})).toBeVisible();
  await expect(page.getByTestId('join-code-share')).toHaveCount(0);
  await expect(page.getByRole('textbox',{name:/Invite link|Player code or ID|Open a match or invite link/})).toHaveCount(0);
  await page.getByRole('button',{name:'Continue with: Guest',exact:true}).click();
  await page.getByRole('textbox',{name:/Your name|Display name/}).fill('Invited guest');await page.getByRole('button',{name:'Continue as guest',exact:true}).click();
  await expect(page.getByRole('button',{name:'Close dialog'})).toHaveCount(0);
  await expect(page).toHaveURL(new RegExp(`/match/${match.invite_code}$`));
  await expect(page.getByRole('button',{name:'Join match',exact:true})).toHaveCount(0);
  await expect(page.getByLabel('Match invite QR code')).toHaveCount(0);
  await page.getByRole('button',{name:'Cell 1',exact:true}).click();
  await expect.poll(async()=>(await(await request.get(`/matches/${match.id}`,{headers})).json()).move_count).toBe(1);
  const detail=await(await request.get(`/matches/${match.id}`,{headers})).json();
  expect(detail.players.map((player:any)=>player.user_id)).toEqual([expect.any(String),owner.id]);
  expect(detail.last_move_player_index).toBe(0);
  expect(joinCodeReads).toBe(0);
  await page.reload();await expect(page.getByTestId('game-stage')).toBeVisible();
});

test('a signed-in player opening a started match watches without taking a seat',async({page,request})=>{
  const host=await account(request,'Full invite host'),opponent=await account(request,'Full invite opponent'),viewer=await account(request,'Full invite spectator'),created=await game(request,uniqueName('Full invite'));
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const response=await request.post('/matches',{headers,data:{game_id:created.id}});expect(response.ok()).toBeTruthy();const match=await response.json();
  expect((await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password}})).ok()).toBeTruthy();
  expect((await request.get(`/invites/${match.invite_code}`)).ok()).toBeTruthy();
  await restore(page,viewer);await page.goto(`/match/${match.invite_code}`);
  await expect(page).toHaveURL(new RegExp(`/match/${match.invite_code}$`));await expect(page.getByTestId('game-stage')).toBeVisible();
  await expect(page.getByRole('button',{name:'Join match',exact:true})).toHaveCount(0);
  const detail=await(await request.get(`/matches/${match.id}`,{headers})).json();expect(detail.players).toHaveLength(2);expect(detail.players.some((player:any)=>player.user_id===viewer.id)).toBe(false);
});

test('two browser players share turns, a lost reply cannot duplicate a move, and offline actions sync',async({page,browser,request,baseURL})=>{
  test.setTimeout(120000);
  const a=await account(request,'Shared Alice'),b=await account(request,'Shared Bob');
  const created=await game(request,`Shared cross-device ${Date.now()}`),headers={'X-User-Id':b.id,'X-User-Password':b.password};
  const response=await request.post('/matches',{headers,data:{game_id:created.id}});expect(response.ok()).toBeTruthy();const match=await response.json();
  await restore(page,a);await page.goto(`/portal#match=${match.id}`);
  const partner=await browser.newContext({baseURL,timezoneId:'UTC'});const bob=await partner.newPage();await restore(bob,b);await bob.goto(`/portal#match=${match.id}`);
  const joinCodeCard=bob.getByTestId('join-code-share');
  const codeCreated=bob.waitForResponse(response=>response.request().method()==='POST'&&new URL(response.url()).pathname===`/matches/${match.id}/join-code`);
  await joinCodeCard.getByRole('button',{name:'Create code',exact:true}).click();
  const codeResponse=await codeCreated;
  expect(codeResponse.status()).toBe(201);
  const expiry=await bob.evaluate(value=>{
    const date=new Date(value);
    return date.toLocaleDateString('en',{month:'short',day:'numeric',year:date.getFullYear()===new Date().getFullYear()?undefined:'numeric'});
  },(await codeResponse.json()).expires_at);
  await expect(joinCodeCard.getByText(`Expires ${expiry}`,{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Join match',exact:true,disabled:false}).click();
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  let lost=false;
  await page.context().route(`**/matches/${match.id}/moves`,async route=>{if(route.request().method()==='POST'&&!lost){lost=true;await route.fetch();await route.abort('failed');}else await route.continue();});
  await page.getByRole('button',{name:'Cell 1',exact:true}).click();
  await expect(bob.getByRole('button',{name:'Cell 4',exact:true})).toBeVisible();await bob.getByRole('button',{name:'Cell 4',exact:true}).click();
  await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible({timeout:20000});
  const state=await request.get(`/matches/${match.id}`,{headers});expect((await state.json()).move_count).toBe(2);
  await page.context().setOffline(true);await page.getByRole('button',{name:'Cell 2',exact:true}).click();
  await ensureMatchMenuOpen(page);
  await expect(page.getByText(/Your move is saved and waiting/)).toBeVisible();
  await ensureMatchMenuClosed(page);
  await page.context().setOffline(false);await expect(bob.getByRole('button',{name:'Cell 5',exact:true})).toBeVisible({timeout:20000});
  await bob.getByRole('button',{name:'Cell 5',exact:true}).click();await expect(page.getByRole('button',{name:'Cell 3',exact:true})).toBeVisible();await page.getByRole('button',{name:'Cell 3',exact:true}).click();
  await expect(page.getByTestId('finished-board-outcome')).toHaveText('You won');
  await expect(bob.getByTestId('finished-board-outcome')).toHaveText('You lost · Shared Alice won');
  await ensureMatchMenuOpen(page);await ensureMatchMenuOpen(bob);
  await expect(page.getByTestId('match-outcome')).toHaveText('You won');
  await expect(bob.getByTestId('match-outcome')).toHaveText('You lost · Shared Alice won');
  const final=await(await request.get(`/matches/${match.id}`,{headers})).json();
  expect(final.move_count).toBe(5);
  expect(final.outcome).toEqual({kind:'win',winner_indices:[0]});
  await partner.close();
});
