import {test,expect} from '@playwright/test';
import {createUser,loginAs,uniqueName,stubEmptyInbox} from './helpers';

test.beforeEach(async({page})=>{
  // Intentional server errors may open the real diagnostic consent dialog.
  const decline=page.getByRole('button',{name:/Don.t send/,exact:true});
  await page.addLocatorHandler(decline,async()=>{await decline.click();});
  page.setDefaultTimeout(10000);
});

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

const daily={
  day:'2026-12-18',streak:0,best_streak:11,counted_today:false,freezes:1,max_freezes:3,
  freeze_price:5,lost_streak:8,revive_until:'2026-12-19',revive_price:10,
  missions:['moves','computer_win','friend_move','people_moves','people_win'].map((id,i)=>({
    id,target:1,reward:i+1,done:i<2,progress:i<2?1:0,
  })),token_balance:50,rewards_eligible:true,bonus:{reward:10,done:false,paid:false},
};

test('returning player checks progress, revives a streak, buys a freeze and checks weekly standings',async({page,request})=>{
  await loginAs(page,await createUser(request,uniqueName('Returning visitor')));
  let status=daily;
  await page.route('**/users/me/daily',route=>route.fulfill({json:status}));
  await page.route('**/users/me/daily/*',route=>{
    status=route.request().url().endsWith('revive')?
      {...status,streak:8,lost_streak:0,token_balance:40}:
      {...status,freezes:2,token_balance:35};
    return route.fulfill({json:status});
  });
  await page.route('**/leaderboards/weekly',route=>route.fulfill({json:{
    everyone:['Ada','Sam','Leo','Bea'].map((display_name,i)=>({rank:i+1,display_name,points:8-i,you:i===1})),
    friends:[],you:{rank:2,points:7},
  }}));
  await page.goto('/portal#streak');
  await expect(page.getByTestId('welcome-back-revive')).toBeVisible();
  await page.getByTestId('welcome-back-dismiss').click();
  await page.getByTestId('daily-badge').click();
  await expect(page.getByTestId('mission-moves')).toBeInViewport();
  await page.getByTestId('daily-revive').getByRole('button').click();
  await expect(page.getByTestId('daily-streak')).toContainText('8-day streak');
  await page.getByTestId('daily-buy-freeze').click();
  await expect(page.getByText(/Streak freezes: 2 of 3/)).toBeVisible();
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.getByTestId('weekly-badge').click();
  await expect(page.getByText('Your points this week: 7')).toBeVisible();
  await page.getByRole('button',{name:'Show: Friends',exact:true}).click();
  await expect(page.getByText('No points yet this week.')).toBeVisible();
});

test('My record recovers from a failed read, shows past games and claims an earned pass tier',async({page,request})=>{
  const user=await createUser(request,uniqueName('Record owner'));
  await loginAs(page,user);
  const game={game_id:'tictactoe',game_name:'Tic-tac-toe',wins:2,losses:1,draws:1,matches:4};
  const match={id:'a'.repeat(32),game_id:game.game_id,game_name:game.game_name,game_version:1,
    match_kind:'multiplayer',status:'over',move_count:5,created_at:'2026-12-17T12:00:00Z',
    players:[{player_index:0,user_id:user.id,name:'Sam'},{player_index:1,user_id:'other',name:'Ada'}],
    target_player_count:2,turn_of_player_indices:null,bet_per_player:0,token_pot:0};
  await page.route(url=>['/matches','/v2/matches'].includes(url.pathname),route=>
    route.fulfill({json:route.request().url().includes('/v2/')?{items:[match],next_cursor:null}:[match]}));
  const tiers=[1,2,5].map(n=>({id:'wins-'+n,name:'Win '+n,target:n,progress:Math.min(2,n),done:n<=2,
    claimed:n===1,reward_tokens:2,reward_item_id:'',reward_name:'2 tokens'}));
  const data={...game,display_name:'Sam',user_id:user.id,win_rate:.5,matches_played:4,tokens_earned:18,
    played_games:[game],daily,pass:{claimed:1,total:3,tiers}};
  let failed=false;
  await page.route('**/me/record',route=>{
    if(!failed){failed=true;return route.fulfill({status:400,json:{detail:'Record unavailable'}});}
    return route.fulfill({json:data});
  });
  await page.route('**/me/pass/claim',route=>{
    expect(route.request().postDataJSON().tier_id).toBe('wins-2');
    tiers[1].claimed=true;data.pass.claimed=2;
    return route.fulfill({json:data});
  });
  await page.goto('/portal#record');
  await page.getByRole('button',{name:'Try again',exact:true}).click();
  await expect(page.getByTestId('record-revive')).toBeVisible();
  await page.getByTestId('record-pass').scrollIntoViewIfNeeded();
  await expect(page.getByText('You have 1 reward to claim!')).toBeVisible();
  await page.getByTestId('pass-tier-wins-2').getByRole('button').click();
  await expect(page.getByText('2 of 3 claimed')).toBeVisible();
  await page.getByText('Finished matches',{exact:true}).scrollIntoViewIfNeeded();
  await expect(page.getByText('Finished matches',{exact:true})).toBeInViewport();
});
