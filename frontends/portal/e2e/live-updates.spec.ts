import {expect,test} from '@playwright/test';
import {createGame,createUser,expectPaintedMarks,expectTurnName,loginAs,uniqueName} from './helpers';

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
