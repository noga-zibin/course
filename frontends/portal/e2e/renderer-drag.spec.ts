import {test,expect,type Page,type APIRequestContext} from '@playwright/test';

const state=(extra:Record<string,unknown>={})=>({type:'state_changed',status:'ongoing',move_count:0,
  my_player_index:0,acting_for_player_index:0,view:{},...extra});
const spec=(code:string)=>({format:'buildplay-ui',version:1,viewport:{width:400,height:400},
  boards:[{id:'board',kind:'grid',x:0,y:0,width:400,height:400,rows:4,columns:4}],
  piece_types:{token:{shape:'circle',width:50,height:50,color:'#ffcc11'},cover:{shape:'rect',width:80,height:80,color:'#253242'},
    score:{shape:'rect',width:96,height:32,font_size:16,color:'#ffcc11'}},
  motion:{move_ms:900},ui_code:code});

async function mount(page:Page,request:APIRequestContext,pkg:object=spec(`const gameUI={reduce(m){return {scene:{
  pieces:[{id:'token',type:'token',board:'board',position:{cell:'0'},actions:['move'],move_targets:['destination'],aria_label:'Source token'}],
  targets:[{id:'destination',board:'board',position:{cell:'12'},label:'Bottom destination'}]},
  ...(m.type==='ui_event'?{make_move:m.event}:{})}}};`),initial=state()){
  const response=await request.post('/games/declarative/client',{data:pkg});expect(response.ok(),await response.text()).toBeTruthy();
  const document=(await response.json()).client_code;
  await page.addInitScript(()=>{
    (window as any).__moves=[];(window as any).__ready=false;
    window.addEventListener('message',event=>{
      if(event.source!==window)return;
      if(event.data?.type==='game_ready')(window as any).__ready=true;
      if(event.data?.type==='make_move')(window as any).__moves.push(event.data.move);
    });
  });
  await page.route('**/drag-fixture',route=>route.fulfill({contentType:'text/html',body:document}));
  await page.goto('/drag-fixture');await page.waitForFunction(()=>(window as any).__ready);
  await page.evaluate(message=>window.postMessage(message,'*'),initial);
}

test('group artwork shares one keyboard action and reports authored selection',async({page,request},info)=>{
  await mount(page,request,spec(`const gameUI={reduce(m,previous){
    const selected=m.type==='ui_event'&&m.event.id==='root'?!previous?.selected:!!previous?.selected;
    return {local_state:{selected},scene:{pieces:[
      {id:'root',type:'cover',board:'board',position:{cell:'5'},actions:['tap'],aria_label:'Blue token',selected},
      {id:'badge',type:'token',board:'board',parent:'root',position:{x:0,y:0},actions:[],text:'5',z:2},
      {id:'marker',type:'token',board:'board',position:{cell:'6'},actions:[],aria_label:'Start'},
      {id:'score',type:'score',board:'board',parent:'marker',position:{x:0,y:48},actions:[],text:'12 points'}
    ]}};
  }};`));
  const root=page.getByRole('button',{name:/Blue token/});
  await expect(root).toHaveAttribute('aria-pressed','false');
  await expect(page.getByRole('img',{name:'Start'})).not.toHaveAttribute('tabindex','0');
  await expect(page.getByRole('img',{name:'12 points'})).toBeVisible();
  await expect(page.locator('svg g[role="button"][tabindex="0"]')).toHaveCount(1);
  await page.screenshot({path:info.outputPath('group-unselected.png')});
  await root.press('Enter');
  await expect(root).toHaveAttribute('aria-pressed','true');
  await expect(root).toBeFocused();
  await page.screenshot({path:info.outputPath('group-keyboard-selected.png')});
  const box=(await root.locator('rect').first().boundingBox())!;
  await page.mouse.click(box.x+box.width/2,box.y+box.height/2);
  await expect(root).toHaveAttribute('aria-pressed','false');
  await expect(root).toHaveAttribute('aria-selected','false');
  await page.screenshot({path:info.outputPath('group-pointer-cleared.png')});
});

test('pointer taps activate an explicit target over a legacy tappable piece',async({page,request},info)=>{
  await mount(page,request,spec(`const gameUI={reduce(m){return {scene:{
    pieces:[{id:'token',type:'token',board:'board',position:{cell:'0'},aria_label:'Existing token'}],
    targets:[{id:'action',board:'board',position:{cell:'0'},aria_label:'Mark cell'}]},
    ...(m.type==='ui_event'&&m.event.id==='action'?{make_move:m.event}:{})}}};`));
  const target=page.getByRole('button',{name:'Mark cell',exact:true});
  await expect(target).toBeEnabled();
  await target.focus();
  await expect(target).toBeFocused();
  await expect(target).toHaveCSS('outline-offset','-3px');
  await page.screenshot({path:info.outputPath('explicit-board-target-focused.png')});
  const cell=await target.locator('rect').first().boundingBox();
  expect(cell).not.toBeNull();
  await page.mouse.click(cell!.x+cell!.width/2,cell!.y+cell!.height/2);
  await expect.poll(()=>page.evaluate(()=>(window as any).__moves)).toEqual([{type:'tap',id:'action'}]);
  await expect(page.getByText('Sending move…',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('explicit-board-target-submitted.png')});
});

test('real touch drag keeps its origin mounted, hovers above the finger and survives identical deliveries',async({page,request,browserName})=>{
  test.skip(browserName!=='chromium','Real multi-event touch input uses Chromium CDP.');
  await mount(page,request);
  const source=page.getByRole('button',{name:/Source token/});await expect(source).toBeVisible();
  const origin=await source.elementHandle();
  const box=(await source.locator('ellipse').first().boundingBox())!;
  const canvas=(await page.getByLabel('Game board. Use pieces and highlighted destinations.').boundingBox())!;
  const target=page.getByRole('button',{name:'Bottom destination',exact:true});
  const cell=(await target.locator('rect').boundingBox())!;
  const lines=target.locator('text');
  await expect(lines).toHaveCount(2);
  for(const line of await lines.all()){
    const bounds=(await line.boundingBox())!;
    expect(bounds.x).toBeGreaterThanOrEqual(cell.x);
    expect(bounds.x+bounds.width).toBeLessThanOrEqual(cell.x+cell.width);
  }
  const start={x:box.x+box.width/2,y:box.y+box.height/2};
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true});
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{...start,id:1}]});
  const middle={x:canvas.x+canvas.width/2,y:canvas.y+canvas.height/2};
  for(let step=1;step<=8;step++)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{
    x:start.x+(middle.x-start.x)*step/8,y:start.y+(middle.y-start.y)*step/8,id:1}]});
  const held=page.getByTestId('dragged-piece');await expect(held).toHaveCount(1);
  expect(await origin!.evaluate(node=>node.isConnected)).toBe(true);
  await expect(page.getByTestId('held-piece-origin')).toHaveAttribute('opacity','0');
  const hovering=(await held.locator('ellipse').first().boundingBox())!;
  expect(hovering.y+hovering.height/2).toBeLessThan(middle.y-8);
  await page.evaluate(message=>window.postMessage(message,'*'),state());
  await expect(held).toHaveCount(1);
  const destination=(await page.getByRole('button',{name:'Bottom destination',exact:true}).locator('rect').boundingBox())!;
  const end={x:destination.x+destination.width/2,y:Math.min(canvas.y+canvas.height-1,destination.y+destination.height/2+54)};
  for(let step=1;step<=8;step++)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{
    x:middle.x+(end.x-middle.x)*step/8,y:middle.y+(end.y-middle.y)*step/8,id:1}]});
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  await expect.poll(()=>page.evaluate(()=>(window as any).__moves)).toEqual([{type:'drop',id:'token',piece_id:'token',target_id:'destination'}]);
  await expect(held).toHaveCount(0);
  expect(await origin!.evaluate(node=>node.isConnected)).toBe(true);
});

test('a physical touch on passive stack artwork picks up and moves its single active source',async({page,request,browserName},info)=>{
  test.skip(browserName!=='chromium','Real multi-event touch input uses Chromium CDP.');
  await page.setViewportSize({width:390,height:844});
  const pkg={
    ...spec(`const gameUI={reduce(m){return {scene:{
      pieces:[{id:'top',type:'token',board:'board',position:{x:80,y:60},actions:['move'],
        move_targets:['destination'],move_source_pieces:['lower'],aria_label:'Top token'},
        {id:'lower',type:'token',board:'board',position:{x:80,y:146},actions:[],aria_label:'Lower token'}],
      targets:[{id:'destination',board:'board',position:{x:276,y:222},
        hit_area:{x:-18,y:-18,width:36,height:36},aria_label:'Destination'}]},
      ...(m.type==='ui_event'?{make_move:m.event}:{})}}};`),
    boards:[{id:'board',kind:'graph',x:0,y:0,width:400,height:400,cells:[{id:'graph',x:24,y:24}]}],
  };
  await mount(page,request,pkg);
  const top=page.getByRole('button',{name:/Top token/});
  const lower=page.getByLabel('Lower token',{exact:true});
  const target=page.getByRole('button',{name:'Destination',exact:true});
  await expect(top).toBeVisible();
  const lowerBox=(await lower.locator('ellipse').first().boundingBox())!;
  const targetBox=(await target.locator('rect').first().boundingBox())!;
  const start={x:lowerBox.x+lowerBox.width/2,y:lowerBox.y+lowerBox.height/2};
  const end={x:targetBox.x+targetBox.width/2,y:targetBox.y+targetBox.height/2+50};
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true});
  const down=()=>cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{...start,id:1}]});
  const up=()=>cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});

  await down();
  await up();
  await expect(top).toHaveAttribute('aria-selected','true');
  expect(await page.evaluate(()=>(window as any).__moves)).toEqual([]);
  await page.screenshot({path:info.outputPath('passive-stack-selected.png')});

  await down();
  for(let step=1;step<=8;step++)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{
    x:start.x+(end.x-start.x)*step/8,y:start.y+(end.y-start.y)*step/8,id:1}]});
  await expect(page.getByTestId('dragged-piece')).toHaveCount(1);
  await expect(lower).toHaveAttribute('opacity','1');
  await page.screenshot({path:info.outputPath('passive-stack-dragging.png')});
  await up();
  await expect.poll(()=>page.evaluate(()=>(window as any).__moves)).toEqual([
    {type:'drop',id:'top',piece_id:'top',target_id:'destination'},
  ]);
  await expect(page.getByTestId('dragged-piece')).toHaveCount(0);
  await expect(page.getByText('Sending move…',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('passive-stack-drop-submitted.png')});
});

test('real touch releases on a legal grid cell submit the same drop as taps',async({page,request,browserName},info)=>{
  test.skip(browserName!=='chromium','Real multi-event touch input uses Chromium CDP.');
  await page.setViewportSize({width:390,height:844});
  const pkg={
    ...spec(`const gameUI={reduce(m){const s=m.type==='ui_event'?m.state_changed:m;return {scene:{
      pieces:[{id:'token',type:'token',board:'board',position:{cell:'26'},actions:['move'],move_targets:['destination'],aria_label:'Source token'}],
      targets:[{id:'destination',board:'board',position:{cell:'35'},aria_label:'Legal cell'},
        {id:'unbound',board:'board',position:{cell:'37'},aria_label:'Other cell'}],
      labels:[{id:'revision',x:16,y:16,text:'Revision '+s.move_count}]},
      ...(m.type==='ui_event'?{make_move:m.event}:{})}}};`),
    viewport:{width:576,height:669},
    boards:[{id:'board',kind:'grid',x:16,y:80,width:544,height:544,rows:8,columns:8}],
    piece_types:{token:{shape:'circle',width:44,height:44,color:'#ffcc11'}},
  };
  await mount(page,request,pkg);
  const source=page.getByRole('button',{name:/Source token/});
  const legal=page.getByRole('button',{name:'Legal cell',exact:true});
  const unbound=page.getByRole('button',{name:'Other cell',exact:true});
  await expect(source).toBeEnabled();
  const center=async (locator:ReturnType<Page['locator']>)=>{
    const box=(await locator.boundingBox())!;
    return {x:box.x+box.width/2,y:box.y+box.height/2};
  };
  const start=await center(source.locator('ellipse').first());
  const end=await center(legal.locator('rect'));
  const wrong=await center(unbound.locator('rect'));
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true});
  const touchStart=(point:{x:number;y:number})=>cdp.send('Input.dispatchTouchEvent',
    {type:'touchStart',touchPoints:[{...point,id:1}]});
  const touchEnd=()=>cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  const drag=async (to:{x:number;y:number})=>{
    await touchStart(start);
    for(let step=1;step<=8;step++)await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{
      x:start.x+(to.x-start.x)*step/8,y:start.y+(to.y-start.y)*step/8,id:1}]});
    await touchEnd();
    await expect(page.getByTestId('dragged-piece')).toHaveCount(0);
  };
  const drop={type:'drop',id:'token',piece_id:'token',target_id:'destination'};
  const moves=()=>page.evaluate(()=>(window as any).__moves);
  await drag(wrong);
  expect(await moves()).toEqual([]);
  await expect(source).toBeEnabled();
  await expect(page.getByText('Revision 0',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('grid-touch-drop-rejected.png')});

  await drag(end);
  await expect.poll(moves).toEqual([drop]);
  await page.screenshot({path:info.outputPath('grid-touch-drop-submitted.png')});

  await page.evaluate(message=>window.postMessage(message,'*'),state({move_count:1}));
  await expect(page.getByText('Revision 1',{exact:true})).toBeVisible();
  await expect(source).toBeEnabled();
  await page.screenshot({path:info.outputPath('grid-touch-drop-accepted.png')});
  await touchStart(start);
  await touchEnd();
  await touchStart(end);
  await touchEnd();
  await expect.poll(moves).toEqual([drop,drop]);
});

test('a genuine authoritative change cancels a held touch without submitting a stale move',async({page,request})=>{
  await mount(page,request);
  const source=page.getByRole('button',{name:/Source token/});await expect(source).toBeVisible();
  const box=(await source.locator('ellipse').first().boundingBox())!,start={x:box.x+box.width/2,y:box.y+box.height/2};
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true});
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{...start,id:1}]});
  await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:start.x+20,y:start.y+20,id:1}]});
  await expect(page.getByTestId('dragged-piece')).toHaveCount(1);
  await page.evaluate(message=>window.postMessage(message,'*'),state({move_count:1,acting_for_player_index:null,view:{changed:true}}));
  await expect(page.getByTestId('dragged-piece')).toHaveCount(0);
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  expect(await page.evaluate(()=>(window as any).__moves)).toEqual([]);
});

test('late history, player profiles and translated copy preserve board input',async({page,request,isMobile},info)=>{
  const pkg={
    ...spec(`const gameUI={reduce(m){const s=m.type==='ui_event'?m.state_changed:m;return {scene:{
    pieces:[{id:'token',type:'token',board:'board',position:{cell:'0'},actions:['move'],move_targets:['destination'],aria_label:'Source token'}],
    targets:[{id:'destination',board:'board',position:{cell:'12'},label:'Bottom destination'}],
    labels:[{id:'history',x:220,y:20,text:'History entries '+(s.presentation_history||[]).length},
      {id:'player',x:220,y:40,text:s.players[0].name},
      {id:'turn',x:220,y:60,text:s.strings?.turn||'Your turn'}]},
    ...(m.type==='ui_event'?{make_move:m.event}:{})}}};`),
    // Keep the bottom-row target's SVG stroke inside the viewport.
    viewport:{width:408,height:408},
    boards:[{id:'board',kind:'grid',x:4,y:4,width:400,height:400,rows:4,columns:4}],
  };
  const player={player_index:0,player_id:'p0',kind:'human',name:'Player 1',picture_url:''};
  await mount(page,request,pkg,state({players:[player]}));
  const source=page.getByRole('button',{name:'Source token: Move',exact:true});await expect(source).toBeEnabled();
  await page.evaluate(()=>{
    (window as any).__historyDisabled=false;
    new MutationObserver(()=>{
      const source=document.querySelector('[aria-label^="Source token"]');
      if(source?.getAttribute('aria-disabled')==='true')(window as any).__historyDisabled=true;
    }).observe(document.body,{subtree:true,attributes:true,attributeFilter:['aria-disabled']});
  });
  const history=[{move_count:0,view:{},last_move_player_index:null}];
  await page.evaluate(message=>window.postMessage(message,'*'),state({presentation_history:history,players:[player]}));
  await expect(page.getByText('History entries 1',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('drag-late-history.png')});
  expect(await page.evaluate(()=>(window as any).__historyDisabled)).toBe(false);
  const box=(await source.locator('ellipse').first().boundingBox())!;
  const start={x:box.x+box.width/2,y:box.y+box.height/2};
  const cdp=isMobile?await page.context().newCDPSession(page):null;
  if(cdp){
    await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{...start,id:1}]});
    await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:start.x+30,y:start.y+30,id:1}]});
  }else{
    await page.mouse.move(start.x,start.y);await page.mouse.down();
    await page.mouse.move(start.x+30,start.y+30,{steps:3});
  }
  const held=page.getByTestId('dragged-piece');await expect(held).toHaveCount(1);
  await page.evaluate(message=>window.postMessage(message,'*'),state({
    presentation_history:history,players:[{...player,name:'Alice',picture_url:'/alice.png'}],
  }));
  await expect(page.getByText('Alice',{exact:true})).toBeVisible();
  await expect(held).toHaveCount(1);
  await page.screenshot({path:info.outputPath('drag-held-through-profile-update.png')});
  await page.evaluate(message=>window.postMessage(message,'*'),state({
    presentation_history:history,players:[{...player,name:'Alice',picture_url:'/alice.png'}],
    strings:{turn:'Make a move'},
  }));
  await expect(page.getByText('Make a move',{exact:true})).toBeVisible();
  await expect(held).toHaveCount(1);
  const target=page.getByRole('button',{name:'Bottom destination',exact:true});
  await expect(target).toBeEnabled();
  await expect(target).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('drag-held-through-copy-update.png')});
  const destination=(await target.locator('rect').boundingBox())!;
  if(cdp){
    const canvas=(await page.getByLabel('Game board. Use pieces and highlighted destinations.').boundingBox())!;
    await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:destination.x+destination.width/2,y:Math.min(canvas.y+canvas.height-1,destination.y+destination.height/2+54),id:1}]});
    await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  }else{
    await page.mouse.move(destination.x+destination.width/2,destination.y+destination.height/2,{steps:8});await page.mouse.up();
  }
  await expect.poll(()=>page.evaluate(()=>(window as any).__moves)).toEqual([{type:'drop',id:'token',piece_id:'token',target_id:'destination'}]);
  await expect(held).toHaveCount(0);
  await expect(page.getByText('Sending move…',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('drag-drop-submitted.png')});
});

test('a stationary touch selects the piece without revealing host selection controls',async({page,request})=>{
  await mount(page,request);
  const source=page.getByRole('button',{name:/Source token/});await expect(source).toBeVisible();
  const box=(await source.locator('ellipse').first().boundingBox())!;
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true});
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:box.x+box.width/2,y:box.y+box.height/2,id:1}]});
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  await expect(page.getByRole('button',{name:'Cancel selection',exact:true})).toHaveCount(0);
  await expect(source).toHaveAttribute('aria-selected','true');
  expect(await page.evaluate(()=>(window as any).__moves)).toEqual([]);
});

for(const z of [undefined,0,1000000])test(`animation layer ${z??'legacy default'} is temporary and ordered against pieces and decorations`,async({page,request})=>{
  const pkg=spec(`const gameUI={reduce(m){const s=m.type==='ui_event'?m.state_changed:m;
    const x=s.view.moved?250:50;return {scene:{pieces:[
      {id:'token',type:'token',board:'board',position:{x,y:180},aria_label:'Moving token',actions:[],z:1},
      {id:'cover',type:'cover',board:'board',position:{x:200,y:180},aria_label:'Stationary cover',actions:[],z:90000}],
      labels:[{id:'label',x:170,y:180,text:'Scene decoration'}]},
      ${z===undefined?'':`last_move_animations:s.view.moved?[{piece_id:'token',path:[{board:'board',position:{x:50,y:180}},{board:'board',position:{x:250,y:180}}],duration_ms:900,z:${z}}]:[],`}
    };}};`);
  await mount(page,request,pkg);
  const token=page.getByRole('img',{name:'Moving token'}),cover=page.getByRole('img',{name:'Stationary cover'});
  await expect(token).toBeVisible();
  await page.evaluate(message=>window.postMessage(message,'*'),state({move_count:1,last_move_player_index:1,view:{moved:true}}));
  await expect(page.getByText('Waiting for a move',{exact:true})).toBeVisible();
  const follows=()=>token.evaluate(node=>{
    const svg=(node as SVGElement).ownerSVGElement!;const children=[...svg.children];
    return children.indexOf(node)>children.indexOf([...svg.children].find(child=>child.textContent==='Scene decoration')!);
  });
  await expect.poll(follows).toBe(z!==0);
  await expect.poll(follows,{timeout:3000}).toBe(false);
  expect(await cover.count()).toBe(1);
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.evaluate(message=>window.postMessage(message,'*'),state({move_count:2,last_move_player_index:1,view:{moved:true}}));
  expect(await follows()).toBe(false);
});
