import {test,expect} from '@playwright/test';
import {createUser,loginAs,uniqueName,stubEmptyInbox} from './helpers';

for(const member of [false,true]){
  test('all main destinations and scrollable panels as '+(member?'member':'visitor'),async({page,request,baseURL})=>{
    test.setTimeout(180000);
    if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
    if(member)await loginAs(page,await createUser(request,uniqueName('Visual visitor')));
    await stubEmptyInbox(page);
    for(const screen of ['games','matches','local','chats','calls','store','daily-seed','streak','leaderboard','record','build','feedback','approvals']){
      await page.goto('/portal#'+screen);
      await page.waitForTimeout(750);
      await expect(page.locator('body')).toBeVisible();
      const panels=await page.evaluateHandle(()=>Array.from(document.querySelectorAll<HTMLElement>('#root *')).filter(el=>
        el.clientHeight>100&&el.scrollHeight>el.clientHeight+5&&/auto|scroll/.test(getComputedStyle(el).overflowY)));
      const count=await panels.evaluate(els=>els.length);
      for(let i=0;i<count;i++){
        const height=await panels.evaluate((els,i)=>els[i].clientHeight,i);
        const limit=await panels.evaluate((els,i)=>els[i].scrollHeight,i);
        for(let y=height-60;y<limit;y+=height-60){
          await panels.evaluate((els,{i,y})=>{els[i].scrollTop=y;},{i,y});
          await page.waitForTimeout(120);
          await expect(page.locator('body')).toBeVisible();
        }
      }
      await panels.dispose();
    }
  });
}

test('leaderboard details, failure, retry, rankings and friends',async({page,request})=>{
  await loginAs(page,await createUser(request,uniqueName('Ranked visitor')));
  let first=true;
  await page.route('**/leaderboard?scope=*',route=>{
    if(first){first=false;return route.fulfill({status:400,json:{detail:'Rankings unavailable'}});}
    const friends=route.request().url().endsWith('friends');
    return route.fulfill({json:{entries:friends?[]:[
      {user_id:'ada',display_name:'Ada',wins:4,losses:1,draws:1,tokens_earned:20},
      {user_id:'leo',display_name:'Leo',wins:3,losses:2,draws:0,tokens_earned:15},
    ]}});
  });
  await page.goto('/portal#leaderboard');
  await page.getByRole('button',{name:'Try again',exact:true}).click();
  await expect(page.getByTestId('leaderboard-entry-ada')).toBeVisible();
  await page.getByRole('button',{name:'How the leaderboard works'}).click();
  await expect(page.getByText(/Wins, losses and draws count/)).toBeVisible();
  await page.getByRole('button',{name:'Leaderboard: Friends',exact:true}).click();
  await expect(page.getByText(/No friends appear/)).toBeVisible();
});

for(const status of ['ranked','started','not_played','rejected']){
  test('daily challenge and daily rankings, '+status,async({page,request})=>{
    await loginAs(page,await createUser(request,uniqueName('Daily visitor')));
    const day={date:'2026-12-18',game_id:'tictactoe',game_name:'Tic-tac-toe',game_version:1};
    const result={kind:'win',margin:1,moves:5,rank:1,prize_tokens:30};
    await page.route('**/daily-seed/today',route=>route.fulfill({json:{
      ...day,seed:42,prize_pool_tokens:60,prizes:[30,20,10],status,attempt_match_id:null,
      streak:{current:3,best:5},result:status==='ranked'?result:null,
    }}));
    await page.route('**/daily-seed/leaderboard?day=*',route=>{
      const yesterday=route.request().url().endsWith('yesterday');
      return route.fulfill({json:{...day,finalized:yesterday,entries:yesterday?
        [{...result,user_id:'me',display_name:'Ada',is_caller:true}]:[]}});
    });
    await page.goto('/portal#daily-seed');
    await expect(page.getByTestId('daily-seed-play')).toBeVisible();
    if(status!=='ranked')return;
    await page.getByRole('button',{name:'Leaderboard',exact:true}).click();
    await expect(page.getByText('No ranked players yet.')).toBeVisible();
    await page.getByRole('button',{name:'Day: Yesterday',exact:true}).click();
    await expect(page.getByText(/Final — prizes paid/)).toBeVisible();
    await page.getByRole('button',{name:'Close dialog'}).click();
  });
}
