import {currentMatchId,createUser,uniqueName} from './helpers';
import {test,expect,type Page} from '@playwright/test';
import {readFileSync} from 'node:fs';
import path from 'node:path';

const load=(name:string)=>JSON.parse(readFileSync(path.resolve(__dirname,'../../..',name),'utf8'));
const packageBody=load('games/declarative/backgammon.json');
const game={...packageBody,id:'5f5293c3-2a3a-4eec-b631-9debf59be0ca',version:13,
  name:'Backgammon',game_logic_rules:packageBody.rules,renderer_type:'declarative',
  game_schemas:Object.fromEntries(['state','move','view'].map(key=>[key,packageBody.unit_tests[key+'_schema']]))};

async function saved(page:Page,id:string){
  return page.evaluate(id=>{
    const key=Object.keys(localStorage).find(key=>key.startsWith('buildplay.shared.v1.')&&key.endsWith('.'+localStorage.getItem('game-platform.current-account.v1')));
    const data=key?JSON.parse(localStorage.getItem(key)!):null;
    return {match:data?.local[id],pinned:data?.responses['/games/5f5293c3-2a3a-4eec-b631-9debf59be0ca/versions/13']};
  },id);
}

test('saved Backgammon opening ties remain clear after computer rerolls and the human can continue',async({page,request,baseURL,isMobile},info)=>{
  test.setTimeout(90000);
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Backgammon checks require a disposable loopback server.');
  const owner=await createUser(request,uniqueName('Opening owner'));
  await page.addInitScript(owner=>{
    if(window!==window.top)return;
    localStorage.setItem('game-platform.accounts.v1',JSON.stringify([owner]));
    localStorage.setItem('game-platform.current-account.v1',owner.id);
    // Host-only randomness: seat1 and seed2147542396 give opening faces
    // 5,5,5,5,5,6. The isolated authoritative game RNG remains unchanged.
    Math.random=()=>2147542396/4294967296;
  },owner);
  await page.route(url=>new RegExp(`^/games/${game.id}(?:/versions/13)?$`).test(url.pathname),route=>route.fulfill({json:game}));
  // This immutable package fixture has no server catalog record. Model the
  // cloud acknowledgement explicitly; actual persistence is covered separately.
  const cloud=new Map<string,any>();
  await page.route('**/matches/single-player-sync',route=>{
    const body=route.request().postDataJSON();
    const result={...body.match,cloud_revision:body.expected_revision+1,single_player_state:body.match};
    cloud.set(result.id,result);return route.fulfill({json:result});
  });
  await page.route(url=>/^\/matches\/local-/.test(url.pathname),route=>{
    const id=new URL(route.request().url()).pathname.split('/')[2];
    return cloud.has(id)?route.fulfill({json:cloud.get(id)}):route.continue();
  });
  await page.goto(`/portal#game=${game.id}`);
  await page.getByRole('button',{name:'Play against the computer',exact:true}).click();
  await expect(page).toHaveURL(/#match=local-/);
  const id=await currentMatchId(page);
  const roll=page.getByRole('button',{name:'Roll one die: Select',exact:true});
  await expect(roll).toBeEnabled();
  await expect(page.getByText('Play to',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:/Start game|Double/})).toHaveCount(0);
  expect((await saved(page,id)).match.logicState).toMatchObject({opening:true,difficulty:1,goal:1,cube_enabled:false});
  await expect(page.getByText('Each player rolls one die.',{exact:true})).toBeVisible();
  await expect(page.getByTestId('game-stage').getByRole('button',{name:'Help: Select',exact:true})).toHaveCount(0);
  await page.getByTestId('match-menu-button').click();
  await page.getByRole('dialog',{name:'Match menu',exact:true}).getByRole('button',{name:'How to play',exact:true}).click();
  await expect(page.getByRole('dialog',{name:'How to play',exact:true})).toBeVisible();
  await page.getByRole('dialog',{name:'How to play',exact:true}).getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.getByRole('dialog',{name:'Match menu',exact:true}).getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Die 1: 5: Select',exact:true})).toHaveCount(0);
  await expect(page.getByRole('img',{name:'Die 1: 5',exact:true})).toBeVisible();
  for(const moveCount of [3,5]){
    await roll.click();
    await expect.poll(async()=>(await saved(page,id)).match?.move_count).toBe(moveCount);
    await expect(roll).toBeEnabled({timeout:15000});
    await expect(page.getByText('Tie 5–5: roll one die again.',{exact:true})).toBeVisible();
    const position=(await saved(page,id)).match;
    expect(position.logicState).toMatchObject({opening:true,opening_roll:[5,null],cur:1,needRoll:true});
  }
  await page.reload();
  await expect(roll).toBeEnabled();
  await expect(page.getByText('Tie 5–5: roll one die again.',{exact:true})).toBeVisible();
  const retained=await saved(page,id);
  expect(retained.match.game_version).toBe(13);
  expect(retained.pinned.declarative_ui).toEqual(packageBody.declarative_ui);
  expect(retained.pinned.server_code).toBe(packageBody.server_code);
  await page.screenshot({path:info.outputPath('opening-tie-after-reload.png'),fullPage:true});
  await roll.click();
  await expect.poll(async()=>(await saved(page,id)).match?.move_count).toBe(6);
  await expect(page.getByRole('img',{name:'Die 1: 5',exact:true})).toBeVisible();
  await expect(page.getByRole('img',{name:'Die 2: 6',exact:true})).toBeVisible();
  const ready=(await saved(page,id)).match;
  expect(ready.logicState).toMatchObject({opening:false,opening_roll:[5,6],cur:1,needRoll:false});
  const move=ready.state.legalMoves[0];
  const board=page.getByTestId('game-stage');
  await expect(board.locator('rect[fill="#075b05"]')).toHaveCount(0);
  await expect(board.getByText('Backgammon',{exact:true})).toHaveCount(0);
  await expect(board.getByText(/PIP:|S: 0\/1/)).toHaveCount(0);
  // Rotate an active match so the board fit and hit testing are checked together.
  await page.setViewportSize({width:844,height:390});
  const canvas=board.locator('svg').first();
  const dock=page.getByTestId('match-floating-controls');
  await expect(canvas).toHaveAttribute('preserveAspectRatio','none');
  await expect.poll(async()=>{
    const [frame,controls]=await Promise.all([canvas.boundingBox(),dock.boundingBox()]);
    if(!frame||!controls)return null;
    return {width:Math.round(frame.width),bottom:Math.round(frame.y+frame.height),
      belowControls:frame.y>=controls.y+controls.height-1};
  }).toEqual({width:844,bottom:390,belowControls:true});
  const wood=board.locator('svg > g > rect[width="700"][height="440"]');
  await expect.poll(async()=>{
    const [woodBox,canvasBox]=await Promise.all([wood.boundingBox(),board.locator('svg').first().boundingBox()]);
    return (woodBox?.height??0)/(canvasBox?.height??1);
  }).toBeGreaterThan(.90);
  const destinations=board.getByRole('button',{name:/^(Point \d+|Bear off)$/});
  await expect(destinations).toHaveCount(0);
  const checker=page.getByRole('button',{name:`Player 2: Point ${move.from+1}: Move`,exact:true}).last();
  await expect(checker).toBeEnabled();
  await expect(checker.locator('ellipse[stroke="#39ef58"][stroke-width="6"]')).toBeVisible();
  await checker.scrollIntoViewIfNeeded();
  // Target artwork can overlap a checker. Real board gestures resolve the
  // source geometrically, rather than requiring that SVG node to be on top.
  const sourceBox=(await checker.boundingBox())!;
  const tapChecker=()=>isMobile
    ? page.touchscreen.tap(sourceBox.x+sourceBox.width/2,sourceBox.y+sourceBox.height/2)
    : page.mouse.click(sourceBox.x+sourceBox.width/2,sourceBox.y+sourceBox.height/2);
  const boardHeight=(await canvas.boundingBox())!.height;
  await tapChecker();
  await expect(destinations.first()).toBeVisible();
  await expect(board.getByRole('button',{name:'Cancel selection',exact:true})).toHaveCount(0);
  await expect(board.getByText(/choose a highlighted destination/i)).toHaveCount(0);
  expect((await canvas.boundingBox())!.height).toBe(boardHeight);
  await tapChecker();
  await expect(destinations).toHaveCount(0);
  await tapChecker();
  const legalLabels=[...new Set<number>([...ready.state.legalMoves,...(ready.state.combinedMoves||[])].filter((option:{from:number})=>option.from===move.from)
    .map((option:{to:number})=>option.to))].map(point=>`Point ${point+1}`).sort();
  await expect.poll(async()=>(await destinations.evaluateAll(nodes=>nodes.map(node=>node.getAttribute('aria-label')))).sort())
    .toEqual(legalLabels);
  const destination=page.getByRole('button',{name:`Point ${move.to+1}`,exact:true});
  await destination.scrollIntoViewIfNeeded();const targetBox=(await destination.boundingBox())!;
  if(isMobile)await page.touchscreen.tap(targetBox.x+targetBox.width/2,targetBox.y+targetBox.height/2);
  else await page.mouse.click(targetBox.x+targetBox.width/2,targetBox.y+targetBox.height/2);
  await expect.poll(async()=>(await saved(page,id)).match?.move_count).toBeGreaterThan(6);
  expect((await saved(page,id)).match.logicState.cnt).not.toEqual(ready.logicState.cnt);
  await expect(page.getByRole('alert')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('opening-resolved-legal-checker-move.png'),fullPage:true});
});
