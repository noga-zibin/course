import {expect,test} from '@playwright/test';
import {createGame,createUser,loginAs,uniqueName} from './helpers';

test('a live board receives the opponent move over the shared subscription',async({baseURL,page,request})=>{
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
  await page.goto('/portal#match='+match.id);
  await expect(page.getByTestId('game-stage')).toBeVisible();
  await expect.poll(()=>frames.includes('ready')).toBe(true);
  const moved=await request.post(`/matches/${match.id}/moves`,{
    headers:headers(other),data:{move:{cell:0},expected_move_count:0},
  });
  expect(moved.ok()).toBeTruthy();
  await expect.poll(()=>frames.some(frame=>frame.split(',').includes('board'))).toBe(true);
  await expect(page.getByTestId('game-stage').locator('g[aria-label="X"]').first()).toBeVisible();
});
