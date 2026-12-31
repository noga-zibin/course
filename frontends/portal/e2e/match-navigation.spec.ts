import {test,expect,type Locator,type Page} from '@playwright/test';
import {capturePassAndPlaySetup,confirmPassAndPlay,expectPaintedMarks,showFully,createGame,createUser,loginAs,uniqueName} from './helpers';

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Match navigation checks require a disposable loopback server.');
});

const viewports=[{width:390,height:844},{width:1440,height:900}];
const backToMatches=(page:Page)=>page.getByRole('button',{name:/^←\s+Matches$/});
const matchesNavigation=(page:Page)=>page.getByRole('button',{name:'Matches',exact:true});
async function activate(control:Locator,touch:boolean){if(touch)await control.tap();else await control.click();}

// The server can acknowledge a move before the board finishes animating.
async function expectOpeningMark(page:Page){
  const stage=page.getByTestId('game-stage');
  await expect(stage.locator('g[aria-label="X"]')).toHaveCSS('opacity','1');
  await expectPaintedMarks(page,1,stage);
}

test('fullscreen fits the board in both orientations and enables pinch zoom for a fixed board',async({page,request,isMobile},info)=>{
  const gameId=await createGame(request,uniqueName('Fullscreen board'));
  const host=await createUser(request,'Fullscreen host'),opponent=await createUser(request,'Fullscreen opponent');
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const created=await request.post('/matches',{headers,data:{game_id:gameId}});
  expect(created.ok()).toBeTruthy();
  const match=await created.json();
  const joined=await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password},data:{}});
  expect(joined.ok()).toBeTruthy();
  await page.route(url=>[`/matches/${match.id}/game`,`/games/${gameId}`,
    `/games/${gameId}/versions/${match.game_version}`].includes(url.pathname),async route=>{
    const response=await route.fetch();
    const game=await response.json();
    game.declarative_ui.viewport.camera_enabled=false;
    await route.fulfill({response,json:game});
  });
  await loginAs(page,opponent);
  await page.setViewportSize({width:390,height:667});
  await page.goto(`/portal#match=${match.id}`).then(()=>
    expect(page.getByRole('button',{name:'Cell 5',exact:true})).toBeVisible());
  const focus=page.getByTestId('match-focus-button');
  const svg=page.getByLabel('Game board. Use pieces and highlighted destinations.').locator('svg').first();
  const board=svg.locator('rect').first();
  await expect(svg).toHaveAttribute('viewBox','0 0 600 560');
  await activate(focus,isMobile);
  for(const {width,height} of [{width:390,height:667},{width:844,height:390}]){
    await page.setViewportSize({width,height});
    await expect(svg).toHaveAttribute('viewBox','24 100 400 400');
    await expect.poll(async()=>{
      const canvas=await svg.boundingBox(),art=await board.boundingBox();
      if(!canvas||!art)return Number.POSITIVE_INFINITY;
      return width<height?Math.abs(art.width-canvas.width):Math.abs(art.height-canvas.height);
    }).toBeLessThan(2);
    await page.screenshot({path:info.outputPath(`fullscreen-fit-${width}.png`)});
  }
  await page.setViewportSize({width:390,height:667});
  await expect.poll(async()=>Math.round((await svg.boundingBox())?.width??0)).toBe(390);
  const art=(await board.boundingBox())!,x=art.x+art.width/2,y=art.y+art.height/2;
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true});
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:x-30,y,id:1},{x:x+30,y,id:2}]});
  for(let step=1;step<=6;step++){
    const distance=30+step*9;
    await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:x-distance,y,id:1},{x:x+distance,y,id:2}]});
  }
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  await cdp.detach();
  await expect.poll(async()=>Number((await svg.getAttribute('viewBox'))?.split(' ')[2])).toBeLessThan(300);
  await page.screenshot({path:info.outputPath('fullscreen-pinch-390.png')});
  await activate(focus,isMobile);
  await expect(svg).toHaveAttribute('viewBox','0 0 600 560');
  const current=await request.get(`/matches/${match.id}`,{headers});
  expect(current.ok()).toBeTruthy();
  expect((await current.json()).move_count).toBe(0);
});

test('dragging a tap zone uses its temporary selection only on a legal release',async({page,request},info)=>{
  const gameId=await createGame(request,uniqueName('Drag selection'),{
    matchDisplay:{fit_board:true,drag_selection:{sources:['pick'],artwork:['token'],destinations:['cell_']}},
  });
  const host=await createUser(request,'Host'),guest=await createUser(request,'Guest');
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const match=await (await request.post('/matches',{headers,data:{game_id:gameId}})).json();
  const joined=await (await request.post(`/matches/${match.id}/join`,{
    headers:{'X-User-Id':guest.id,'X-User-Password':guest.password},data:{},
  })).json();
  const actor=joined.players.find(player=>player.player_index===joined.turn_of_player_indices[0]);
  await page.route(url=>[`/matches/${match.id}/game`,`/games/${gameId}`,
    `/games/${gameId}/versions/${match.game_version}`].includes(url.pathname),async route=>{
    const response=await route.fetch(),game=await response.json();
    game.declarative_ui.piece_types.disc={shape:'circle',width:80,height:80};
    game.declarative_ui.ui_code+=`
      {
        const original=gameUI.reduce;
        gameUI.reduce=function(input,local){
          const result=original.call(this,input,local);
          if(result.scene.targets.length!==9)return result;
          const pick={id:'pick',board:'main',position:{cell:'0'},aria_label:'Pick up'};
          result.scene.pieces.push({id:'token',type:'disc',board:'main',position:{cell:'0'},actions:[]});
          if(!local?.selected)delete result.make_move;
          result.local_state={selected:input.event?.id==='pick'};
          result.scene.targets=result.local_state.selected?[pick,result.scene.targets[4]]:[pick];
          return result;
        };
      }`;
    await route.fulfill({response,json:game});
  });
  await loginAs(page,actor.user_id===host.id?host:guest);
  const source=page.getByRole('button',{name:'Pick up',exact:true});
  const dragged=page.getByTestId('dragged-piece');
  const hint=page.locator('circle[stroke="#cbff80"]');
  await page.goto(`/portal#match=${match.id}`).then(()=>expect(source).toBeEnabled());
  await page.screenshot({path:info.outputPath('drag-selection-ready.png')});
  const square=(await source.locator('rect').first().boundingBox())!;
  const x=square.x+square.width/2,y=square.y+square.height/2;
  for(const legal of [false,true]){
    await page.mouse.move(x,y);
    await page.mouse.down();
    await page.mouse.move(x+square.width,y+(legal?square.height:0),{steps:6})
      .then(()=>expect(dragged).toBeVisible());
    await expect(hint).toHaveCount(1);
    await page.screenshot({path:info.outputPath(legal?'drag-over-destination.png':'drag-outside-destination.png')});
    // The drag overlay disappears before the server move finishes painting.
    await page.mouse.up().then(()=>expect(dragged).toHaveCount(0));
    if(!legal){
      await expect(hint).toHaveCount(0);
      await expect(page.getByRole('button',{name:'Cell 5',exact:true})).toHaveCount(0);
      await expect(source).toBeEnabled();
      await page.screenshot({path:info.outputPath('drag-selection-cancelled.png')});
    }
  }
  await expectOpeningMark(page);
  await expect(hint).toHaveCount(0);
  await page.screenshot({path:info.outputPath('drag-selection-played.png')});
  const saved=await (await request.get(`/matches/${match.id}`,{headers})).json();
  expect(saved.move_count).toBe(1);
});

test('match display fits a fixed board and shows only the held piece’s destinations',async({page,request,browserName},info)=>{
  const gameId=await createGame(request,uniqueName('Fit board'),{
    matchDisplay:{fit_board:true,camera_enabled:true,show_destinations:true,hide_labels:true},
  });
  const host=await createUser(request,'Board host'),opponent=await createUser(request,'Board opponent');
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const created=await request.post('/matches',{headers,data:{game_id:gameId}});
  expect(created.ok()).toBeTruthy();
  const match=await created.json();
  const joined=await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password},data:{}});
  expect(joined.ok()).toBeTruthy();
  const started=await joined.json();
  const activePlayer=started.players.find(player=>player.player_index===started.turn_of_player_indices[0]);
  await page.route(url=>[`/matches/${match.id}/game`,`/games/${gameId}`,
    `/games/${gameId}/versions/${match.game_version}`].includes(url.pathname),async route=>{
    const response=await route.fetch();
    const game=await response.json();
    game.declarative_ui.viewport.camera_enabled=false;
    // The starter pieces are text-only. Give the draggable fixtures visible
    // faces even when their action outlines disappear during a drag.
    Object.assign(game.declarative_ui.piece_types,{
      sourceDisc:{shape:'circle',width:84,height:84,color:'#70d5ff'},
      otherDisc:{shape:'circle',width:84,height:84,color:'#ff9dca'},
    });
    game.declarative_ui.ui_code+=`
      {
        const reduce=gameUI.reduce;
        gameUI.reduce=function(input,local){
          const result=reduce.call(this,input,local);
          const targets=result.scene.targets;
          if(targets.length===9)result.scene.pieces.push(
            {id:'source',type:'sourceDisc',board:'main',position:{cell:'0'},actions:['move'],move_targets:[targets[4].id],aria_label:'Source token'},
            {id:'other',type:'otherDisc',board:'main',position:{cell:'8'},actions:['move'],move_targets:[targets[6].id],aria_label:'Other token'},
          );
          return result;
        };
      }`;
    await route.fulfill({response,json:game});
  });
  await loginAs(page,activePlayer.user_id===host.id?host:opponent);
  await page.setViewportSize({width:390,height:667});
  await page.goto(`/portal#match=${match.id}`).then(()=>
    expect(page.getByRole('button',{name:/Source token/})).toBeEnabled());
  await expect(page.getByTestId('match-focus-button')).toHaveAccessibleName('Full screen');
  const canvas=page.getByLabel('Game board. Use pieces and highlighted destinations.');
  const svg=canvas.locator('svg').first();
  const board=svg.locator('g').first().locator('rect').first();
  const source=page.getByRole('button',{name:/Source token/});
  const other=page.getByRole('button',{name:/Other token/});
  await expect(source).toBeEnabled();
  await expect(source.locator('ellipse')).toBeVisible();
  await expect(other.locator('ellipse')).toBeVisible();
  await expect(svg).toHaveAttribute('viewBox','24 100 400 400');
  await expect.poll(async()=>Math.round((await svg.boundingBox())?.width??0)).toBe(390);
  await expect.poll(async()=>Math.abs(((await board.boundingBox())?.width??0)-390)).toBeLessThan(2);

  const art=(await board.boundingBox())!,x=art.x+art.width/2,y=art.y+art.height/2;
  if(browserName==='chromium'){
    const cdp=await page.context().newCDPSession(page);
    await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true});
    for(const [type,distance] of [['touchStart',30],['touchMove',70],['touchMove',85]] as const)
      await cdp.send('Input.dispatchTouchEvent',{type,touchPoints:[{x:x-distance,y,id:1},{x:x+distance,y,id:2}]});
    await expect.poll(async()=>Number((await svg.getAttribute('viewBox'))?.split(' ')[2])).toBeLessThan(250);
    await page.screenshot({path:info.outputPath('docked-board-pinch.png')});
    await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:x-30,y,id:1},{x:x+30,y,id:2}]});
    await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:false});
    await cdp.detach();
  }else{
    // The Linux WebKit runner exposes neither multi-touch injection nor
    // the Touch constructor. Supply the contacts to the canvas listener.
    const pinch=async(type:string,distance:number)=>canvas.evaluate((node,{type,distance,x,y})=>{
      const contacts=[-1,1].map((direction,index)=>{
        const clientX=x+direction*distance;
        return {identifier:index+1,target:node,clientX,clientY:y,pageX:clientX,pageY:y};
      });
      const touches=type==='touchend'?[]:contacts;
      const event=new Event(type,{bubbles:true,cancelable:true});
      Object.defineProperties(event,{
        touches:{value:touches},changedTouches:{value:contacts},targetTouches:{value:touches},
      });
      node.dispatchEvent(event);
    },{type,distance,x,y});
    await pinch('touchstart',30);
    await pinch('touchmove',85);
    await expect.poll(async()=>Number((await svg.getAttribute('viewBox'))?.split(' ')[2])).toBeLessThan(250);
    await page.screenshot({path:info.outputPath('docked-board-pinch.png')});
    await pinch('touchmove',30);
    await pinch('touchend',30);
  }
  await expect(svg).toHaveAttribute('viewBox','24 100 400 400');
  expect((await (await request.get(`/matches/${match.id}`,{headers})).json()).move_count).toBe(0);

  const cell=await source.boundingBox();
  expect(cell).toBeTruthy();
  await expect(other.locator('[stroke="#39ef58"]')).toHaveCount(1);
  await page.mouse.move(cell!.x+cell!.width/2,cell!.y+cell!.height/2);
  await page.mouse.down();
  // Show the destination before covering its label with the moving piece.
  await page.mouse.move(x-art.width/4,y-art.height/4,{steps:3});
  await expect(page.getByTestId('dragged-piece')).toBeVisible();
  await expect(page.getByTestId('dragged-piece').locator('ellipse')).toBeVisible();
  await expect(other.locator('[stroke="#39ef58"]')).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Cell 5',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Cell 7',exact:true})).toHaveCount(0);
  await page.mouse.move(x,y,{steps:5});
  await expect(page.getByTestId('dragged-piece')).toBeVisible();
  await expect(page.getByRole('button',{name:'Cell 5',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Cell 7',exact:true})).toHaveCount(0);
  await page.mouse.up();
  await expect.poll(async()=>(await (await request.get(`/matches/${match.id}`,{headers})).json()).move_count).toBe(1);
  await expectOpeningMark(page);
  await expect(source).toHaveCount(0);
  await expect(other).toHaveCount(0);
});

test('online matches use the shared navigation and retain their public game through the match menu and browser Back',async({page,request,isMobile},info)=>{
  test.setTimeout(60000);
  const name=uniqueName('Online navigation game'),gameId=await createGame(request,name);
  const host=await createUser(request,'Online navigation host'),opponent=await createUser(request,'Online navigation opponent');
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const created=await request.post('/matches',{headers,data:{game_id:gameId}});
  expect(created.ok(),await created.text()).toBeTruthy();const match=await created.json();
  const joined=await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password},data:{}});
  expect(joined.ok(),await joined.text()).toBeTruthy();

  const moved=await request.post(`/matches/${match.id}/moves`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password},data:{move:{cell:0},expected_move_count:0}});
  expect(moved.ok(),await moved.text()).toBeTruthy();
  const viewerHeaders=headers;
  const initialResponse=await request.get(`/matches/${match.id}`,{headers:viewerHeaders});expect(initialResponse.ok()).toBeTruthy();
  const initial=await initialResponse.json();expect(initial.status).toBe('ongoing');expect(initial.move_count).toBe(1);expect(initial.state).toBeDefined();expect(initial).not.toHaveProperty('private');
  await loginAs(page,host);
  const mutations:string[]=[];
  page.on('request',request=>{const path=new URL(request.url()).pathname;if(/^\/matches(?:\/|$)/.test(path)&&!['GET','HEAD'].includes(request.method()))mutations.push(`${request.method()} ${path}`);});
  await page.goto(`/portal#match=${match.id}`).then(()=>expectOpeningMark(page));

  for(const viewport of viewports){
    await page.setViewportSize(viewport);
    await expect(page.getByTestId('game-stage')).toBeVisible();
    await expect(page.getByText(/^(?:Public match|Invite only)$/)).toHaveCount(0);
    await expect(page.getByRole('heading',{name,exact:true})).toHaveCount(0);
    await expect(matchesNavigation(page)).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
    await expect(backToMatches(page)).toHaveCount(0);
    await activate(page.getByTestId('match-details-button'),isMobile);
    const details=page.getByRole('dialog',{name:'Match details',exact:true});
    await showFully(details.getByRole('heading',{name,exact:true}));
    await expect(page.getByText(/^(?:Public match|Invite only)$/)).toHaveCount(0);
    await page.screenshot({path:info.outputPath(`online-details-${viewport.width}.png`)});
    await activate(details.getByRole('button',{name:'Close dialog',exact:true}),isMobile);
    await activate(page.getByTestId('match-menu-button'),isMobile);
    await expect(page.getByRole('dialog',{name:'Match menu',exact:true})).toBeVisible();
    await expect(matchesNavigation(page)).toBeVisible();
    await page.screenshot({path:info.outputPath(`online-navigation-${viewport.width}.png`)});

    await activate(matchesNavigation(page),isMobile);
    await expect(page.getByRole('dialog',{name:'Match menu',exact:true})).toHaveCount(0);
    await expect(page).toHaveURL(/#matches$/);
    await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
    await expect(page.getByTestId(`match-card-${match.id}`).getByRole('heading',{name:`${name} against ${opponent.display_name}`,exact:true})).toBeVisible();
    const reopen=page.getByRole('button',{name:'Open match',exact:true});
    await expect(reopen).toHaveCount(1);await activate(reopen,isMobile);
    await expectOpeningMark(page);
    await expect(page).toHaveURL(new RegExp(`/match/${match.invite_code}$`));
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
    await expect(backToMatches(page)).toHaveCount(0);
    await page.goBack();
    await expect(page).toHaveURL(/#matches$/);
    await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
    await activate(reopen,isMobile);
    await expectOpeningMark(page);
    await expect(page).toHaveURL(new RegExp(`/match/${match.invite_code}$`));
    await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeEnabled();
  }
  expect(mutations).toEqual([]);
  const response=await request.get(`/matches/${match.id}`,{headers:viewerHeaders});expect(response.ok()).toBeTruthy();
  const current=await response.json();
  expect(current).toMatchObject({id:match.id,game_id:gameId,game_version:initial.game_version,status:'ongoing',move_count:initial.move_count});
  expect(current.players).toEqual(initial.players);
  expect(current.state).toEqual(initial.state);
  expect(current.turn_of_player_indices).toEqual(initial.turn_of_player_indices);
  expect(current).not.toHaveProperty('private');
  await expect(page.getByRole('button',{name:'Don’t send',exact:true})).toHaveCount(0);
});

test('single-player matches use the shared navigation and resume the played board without a duplicate return row',async({page,request,isMobile},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Single-player navigation owner')));
  await page.setViewportSize(viewports[0]);
  const pass=page.getByRole('button',{name:'Pass and play',exact:true});
  await page.goto('/portal#local').then(()=>expect(pass).toBeInViewport({ratio:1}));
  await page.screenshot({path:info.outputPath('local-navigation-start.png')});
  await activate(pass,isMobile);
  await capturePassAndPlaySetup(page,info.outputPath('local-navigation-setup.png'));
  await confirmPassAndPlay(page);
  const firstCell=page.getByRole('button',{name:'Cell 1',exact:true});
  await expect(firstCell).toBeEnabled();
  await activate(firstCell,isMobile);
  await expectOpeningMark(page);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);const matchUrl=page.url();

  for(const viewport of viewports){
    await page.setViewportSize(viewport);
    await expect(backToMatches(page)).toHaveCount(0);
    await expect(page.getByText(/^(?:On this device|Saved on this device)$/)).toHaveCount(0);
    await expect(matchesNavigation(page)).toHaveCount(0);
    await activate(page.getByTestId('match-details-button'),isMobile);
    const cloudStatus=page.getByRole('dialog',{name:'Match details',exact:true}).getByText('Saved in the cloud',{exact:true});
    await cloudStatus.scrollIntoViewIfNeeded();
    await expect(cloudStatus).toBeInViewport({ratio:1});
    await activate(page.getByRole('dialog',{name:'Match details',exact:true}).getByRole('button',{name:'Close dialog',exact:true}),isMobile);
    await activate(page.getByTestId('match-menu-button'),isMobile);
    await expect(matchesNavigation(page)).toHaveCount(1);
    await activate(matchesNavigation(page),isMobile);
    await expect(page.getByRole('dialog',{name:'Match menu',exact:true})).toHaveCount(0);
    await expect(page).toHaveURL(/#matches$/);
    await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
    const reopen=page.getByRole('button',{name:'Open match',exact:true});
    await expect(reopen).toHaveCount(1);await activate(reopen,isMobile);
    await expectOpeningMark(page);
    await expect(page).toHaveURL(matchUrl);
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
    await expect(matchesNavigation(page)).toHaveCount(0);
    await activate(page.getByTestId('match-details-button'),isMobile);
    const moveCount=page.getByText('1 move · 2 players · Pass and play',{exact:true});
    await moveCount.scrollIntoViewIfNeeded();
    await expect(moveCount).toBeInViewport({ratio:1});
    const details=page.getByRole('dialog',{name:'Match details',exact:true});
    await showFully(details.getByRole('button',{name:'Share match',exact:true}));
    await expect(page.getByTestId('match-code')).toHaveCount(0);
    await page.screenshot({path:info.outputPath(`resumed-share-${viewport.width}.png`)});
    await activate(details.getByRole('button',{name:'Close dialog',exact:true}),isMobile);
    await expect(matchesNavigation(page)).toHaveCount(0);
    await expect(backToMatches(page)).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Report a bug or request a feature',exact:true})).toBeVisible();
    await activate(page.getByTestId('match-menu-button'),isMobile);
    await expect(matchesNavigation(page)).toBeVisible();
    await page.screenshot({path:info.outputPath(`local-resumed-${viewport.width}.png`)});
    await page.goBack();
    await expect(page).toHaveURL(/#matches$/);
    await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
    await activate(reopen,isMobile);
    await expectOpeningMark(page);
    await expect(page).toHaveURL(matchUrl);
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
  }
});
