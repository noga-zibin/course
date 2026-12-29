import {expect,test} from '@playwright/test';
import {createGame,createUser,expectPaintedMarks,expectTurnName,loginAs,uniqueName} from './helpers';

test('the visitor Join button stays at its original position as a six-seat lobby fills',async({baseURL,page,request,hasTouch},info)=>{
  if (!baseURL || !['127.0.0.1','localhost'].includes(new URL(baseURL).hostname)) throw new Error('Disposable server required');
  await page.setViewportSize({width:390,height:844});
  // Keep the existing two-seat fixture examples valid while opening a six-seat lobby.
  const game_id=await createGame(request,uniqueName('Growing lobby'),{openSeat:[2,6],supportedMatchKinds:['multiplayer']});
  const host=await createUser(request,'Lobby host');
  const visitor=await createUser(request,'Lobby visitor');
  const headers=(user:typeof host)=>({'X-User-Id':user.id,'X-User-Password':user.password});
  const created=await request.post('/matches',{headers:headers(host),data:{
    game_id,match_kind:'multiplayer',target_player_count:6,bet_per_player:0,turn_seconds:60,
  }});
  expect(created.ok(),await created.text()).toBeTruthy();
  const match=await created.json();
  await loginAs(page,visitor);
  const details=page.getByTestId('match-details');
  const join=details.getByRole('button',{name:'Join match',exact:true});
  await page.goto('/portal#match='+match.id)
    .then(()=>expect(details.getByText('Lobby host',{exact:true})).toBeVisible())
    .then(()=>expect(join).toBeEnabled());
  await expect(details.getByText('Free match',{exact:true})).toBeInViewport({ratio:1});
  await expect(details.getByText('60 seconds per turn',{exact:true})).toBeInViewport({ratio:1});
  await expect(join).toHaveCount(1);
  await expect(join).toBeEnabled();
  await expect(join).toBeInViewport({ratio:1});
  const initial=(await join.boundingBox())!;
  expect(initial.height).toBeGreaterThanOrEqual(44);
  await page.screenshot({path:info.outputPath('join-before-roster-grows.png')});

  const joinPath=`/matches/${match.id}/join`;
  for (const name of ['Long named lobby guest one','Long named lobby guest two','Long named lobby guest three','Long named lobby guest four']) {
    const guest=await createUser(request,name);
    const joined=await request.post(joinPath,{headers:headers(guest),data:{}});
    expect(joined.ok(),await joined.text()).toBeTruthy();
    await expect(details.getByText(name,{exact:true})).toBeVisible({timeout:20_000});
    await expect(join).toHaveCount(1);
    await expect(join).toBeEnabled();
    await expect(join).toBeInViewport({ratio:1});
    const current=(await join.boundingBox())!;
    for(const edge of ['x','y','width','height'] as const)
      expect(Math.abs(current[edge]-initial[edge])).toBeLessThanOrEqual(1);
  }
  await page.screenshot({path:info.outputPath('join-after-roster-grows.png')});

  const isJoin=(candidate:{url():string;method():string})=>
    candidate.method()==='POST'&&new URL(candidate.url()).pathname===joinPath;
  let submitted=0;
  page.on('request',candidate=>{if(isJoin(candidate))submitted++;});
  const accepted=page.waitForResponse(response=>isJoin(response.request()));
  const x=initial.x+initial.width/2,y=initial.y+initial.height/2;
  if(hasTouch)await page.touchscreen.tap(x,y);
  else await page.mouse.click(x,y);
  const response=await accepted;
  expect(response.ok(),await response.text()).toBeTruthy();
  const updated=await response.json();
  expect(updated.players.filter((player:{user_id:string})=>player.user_id===(visitor.canonical_user_id||visitor.id))).toHaveLength(1);
  await expect(join).toHaveCount(0);
  expect(submitted).toBe(1);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('board-after-joining-grown-lobby.png')});
});

test('a live board receives the opponent move over the shared subscription',async({baseURL,page,request},info)=>{
  if (!baseURL || !['127.0.0.1','localhost'].includes(new URL(baseURL).hostname)) throw new Error('Disposable server required');
  const game_id=await createGame(request,uniqueName('Live match'));
  const host=await createUser(request,'Host'),other=await createUser(request,'Opponent');
  const headers=(user:typeof host)=>({'X-User-Id':user.id,'X-User-Password':user.password});
  const match=await (await request.post('/matches',{headers:headers(host),data:{game_id}})).json();
  const joined=await request.post(`/matches/${match.id}/join`,{headers:headers(other),data:{}});
  expect(joined.ok()).toBeTruthy();
  await loginAs(page,host);
  const frames:string[]=[];
  let watching=false;
  page.on('response',response=>{
    if(response.url().endsWith('/v2/live-ticket') && response.request().postDataJSON()?.match_id===match.id)watching=true;
  });
  page.on('websocket',socket=>{
    if(watching && socket.url().endsWith('/v2/live'))socket.on('framereceived',frame=>frames.push(String(frame.payload)));
  });
  const stage=page.getByTestId('game-stage');
  // The first render can still have the loading header and placeholder grid.
  await page.goto('/portal#match='+match.id)
    .then(()=>expect(stage).toBeVisible())
    .then(()=>expect.poll(()=>frames.includes('ready')).toBe(true))
    .then(()=>expectTurnName(page,other.display_name))
    .then(()=>expect(stage.locator('svg').first()).toBeInViewport({ratio:1}));
  await expectPaintedMarks(page,0);
  await page.screenshot({path:info.outputPath('live-waiting.png')});
  const moved=await request.post(`/matches/${match.id}/moves`,{
    headers:headers(other),data:{move:{cell:0},expected_move_count:0},
  });
  expect(moved.ok()).toBeTruthy();
  await expect.poll(()=>frames.some(frame=>frame.split(',').includes('board'))).toBe(true);
  await expect(stage.locator('g[aria-label="X"]').first()).toBeVisible()
    .then(()=>expectPaintedMarks(page,1))
    .then(()=>expectTurnName(page,host.display_name))
    .then(()=>expect(stage.getByRole('button',{name:'Cell 2',exact:true})).toBeEnabled());
  await page.screenshot({path:info.outputPath('live-host-turn.png')});
});
