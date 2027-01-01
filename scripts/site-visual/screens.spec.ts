import {challengeGame,stubDailyChallenge} from './daily-challenge';
import {test,expect,type Page} from '@playwright/test';
import {createUser,createUserWithFixedAvatar,loginAs,uniqueName,stubEmptyInbox,selectDrawerItem,showFully,waitForCollectionArt,waitForStoreAvatars} from './helpers';

// Other shards create and withdraw games while this journey scrolls. Use
// fixed rows with enough cards to keep horizontal paging on large screens.
async function stubMemberCatalog(page:Page){
  const rows=[{id:'popular',title:'Popular Games'},{id:'new',title:'New Games'},
    {id:'board',title:'Classical Board Games'},{id:'miscellaneous',title:'Miscellaneous'}];
  const items=Array.from({length:6},(_,i)=>({
    id:'visual-board-'+i,version:1,name:`Tic-tac-toe practice board ${i+1}`,
    description:'Make a line of three marks before your opponent.',
    allowed_player_counts:[2],renderer_type:'declarative',
    cover_url:'/games/tictactoe/versions/1/cover',
  }));
  await page.route('**/v2/games/carousels',route=>route.fulfill({json:rows.map(row=>({...row,has_games:true}))}));
  await page.route('**/v2/games/carousels/*?*',route=>route.fulfill({json:{items,next_cursor:null}}));
  await page.route('**/games/ratings?ids=*',route=>route.fulfill({json:{ratings:{}}}));
}

async function waitForMemberCatalog(page:Page){
  const row=page.getByTestId('category-popular');
  const first=row.getByRole('img',{name:'Tic-tac-toe practice board 1',exact:true});
  await first.locator('xpath=self::img | .//img').first().evaluate((node:HTMLImageElement)=>node.decode());
  // The challenge above Popular Games can move the first cover below the fold.
  // Keep the overview as well as a complete first catalog action.
  await first.scrollIntoViewIfNeeded();
  await expect(first).toBeInViewport();
  const details=row.getByRole('button',{name:/^Game details: /});
  await showFully(details.first());
  // A partial next card can be too narrow to change the gallery thumbnail.
  // Phones intentionally show a preview of the next game.
  const width=page.viewportSize()!.width;
  const perPage=width===820?3:width>=1280?4:0;
  if(perPage){
    await expect(details.nth(perPage-1)).toBeInViewport({ratio:1});
    const nextCard=row.getByRole('link').nth(perPage);
    await expect(nextCard).toBeAttached();
    await expect(nextCard).not.toBeInViewport();
  }
  await page.getByTestId('page-title').scrollIntoViewIfNeeded();
  await expect(page.getByTestId('catalog-next-category-popular')).toBeEnabled();
}

async function expectDailyChallengeCover(page:Page){
  const cover=page.getByTestId('daily-seed-card').getByRole('img',{name:challengeGame.game_name,exact:true});
  // React Native Web may render the accessible role on a wrapper.
  const image=cover.locator('xpath=self::img | .//img').first();
  await expect(image).toBeAttached();
  await image.evaluate((node:HTMLImageElement)=>node.decode());
  await expect(cover).toBeInViewport({ratio:1});
  await expect(page.getByTestId('daily-seed-play')).toBeInViewport({ratio:1});
}

test.beforeEach(async({page})=>{
  // Intentional server errors may open the real diagnostic consent dialog.
  const decline=page.getByRole('button',{name:/Don.t send/,exact:true});
  await page.addLocatorHandler(decline,async()=>{
    const dialog=page.getByRole('dialog',{name:'Send automatic error reports?',exact:true});
    await expect(dialog.getByRole('button',{name:'Allow automatic reports',exact:true})).toBeInViewport({ratio:1});
    await expect(decline).toBeInViewport({ratio:1});
    await decline.click();
  });
  page.setDefaultTimeout(10000);
});

// These journeys need both the real permission prompt and the error it
// obscures. The general handler can otherwise dismiss it during an assertion.
async function manualDiagnostics(page:Page){
  const decline=page.getByRole('button',{name:/Don.t send/,exact:true});
  await page.removeLocatorHandler(decline);
  const dialog=page.getByRole('dialog',{name:'Send automatic error reports?',exact:true});
  return {dialog,decline};
}

async function declineDiagnostics(page:Page,consent:Awaited<ReturnType<typeof manualDiagnostics>>,afterSave?:()=>Promise<void>){
  const {dialog,decline}=consent;
  await expect(dialog.getByRole('button',{name:'Allow automatic reports',exact:true})).toBeInViewport({ratio:1});
  await expect(decline).toBeInViewport({ratio:1});
  const saved=page.waitForResponse(r=>r.request().method()==='PATCH'&&new URL(r.url()).pathname==='/me/consents');
  await decline.click().then(async()=>{
    expect((await saved).ok()).toBeTruthy();
    await dialog.waitFor({state:'hidden'});
    await afterSave?.();
  });
  await expect(dialog).toBeHidden();
}

for(const member of [false,true]){
  test('all main destinations and scrollable panels as '+(member?'member':'visitor'),async({page,request,baseURL},info)=>{
    test.setTimeout(180000);
    if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
    if(member){
      // The fixed preview beside every store row includes both the guest's
      // portrait and wrapped name. Keep them stable as the catalog scrolls.
      const user=await createUser(request,'Visual visitor from the neighborhood club');
      const picture='/static/avatars/users/cat/cat-natural-party-hat-happy.png';
      const choice=await request.post('/me/avatar',{
        headers:{'X-User-Id':user.id,'X-User-Password':user.password},data:{picture_url:picture},
      });
      expect(choice.ok()).toBeTruthy();
      expect((await choice.json()).picture_url).toBe(picture);
      await loginAs(page,{...user,picture_url:picture});
    }
    await stubEmptyInbox(page);
    const rankings=Array.from({length:20},(_,index)=>({
      user_id:'rank-'+(index+1),display_name:'Player '+(index+1),wins:20-index,
      losses:index,draws:1,tokens_earned:(20-index)*4,
    }));
    await page.route('**/leaderboard?scope=global&*',route=>route.fulfill({json:{entries:rankings}}));
    if(member){
      await stubDailyChallenge(page,'not_played');
      await stubMemberCatalog(page);
    }
    for(const screen of ['games','matches','local','chats','calls','store','daily-seed','streak','leaderboard','record','build','feedback','approvals']){
      const login=page.getByRole('dialog',{name:'Log in',exact:true});
      await page.goto('/portal#'+screen).then(async()=>{
        if(!member)await login.getByRole('button',{name:'Play as guest',exact:true}).waitFor();
        if(member&&(screen==='games'||screen==='daily-seed')){
          await expectDailyChallengeCover(page);
          await waitForMemberCatalog(page);
        }
        if(member&&screen==='store'){
          await page.getByTestId('store-preview').locator('img').first().evaluate((image:HTMLImageElement)=>image.decode());
          await waitForStoreAvatars(page);
        }
        if(member&&screen==='record')await page.getByTestId('record-pass').waitFor();
        if(member&&screen==='calls')await page.getByText('No recent calls',{exact:true}).waitFor();
        if(member&&(screen==='build'||screen==='feedback'))await page.getByText('No conversations yet.',{exact:true}).waitFor();
        if(member&&screen==='approvals')await page.getByText('Trusted reporter access required',{exact:true}).waitFor();
        if(member&&screen==='streak'){
          await page.getByText('Streak milestones',{exact:true}).waitFor();
          await page.getByTestId('daily-seed-play').waitFor();
        }
        if(member&&screen==='leaderboard'){
          await page.getByRole('button',{name:'Leaderboard: Global'}).click();
          await expect(page.getByTestId('leaderboard-entry-rank-1')).toBeVisible();
        }
      });
      await page.waitForTimeout(750);
      await expect(page.locator('body')).toBeVisible();
      if(!member){
        // Signed-out deep links must stop at login, including the rankings route.
        await expect(login).toBeVisible();
        await expect(login.getByRole('button',{name:'Play as guest',exact:true})).toBeInViewport({ratio:1});
        await expect(page.getByTestId('leaderboard-entry-rank-1')).toHaveCount(0);
      }
      if(member&&screen==='leaderboard'){
        await expect(page.getByTestId('leaderboard-entry-rank-1')).toBeInViewport({ratio:1});
      }
      if(member&&screen==='approvals'){
        await expect(page.getByText('Trusted reporter access required',{exact:true})).toBeInViewport({ratio:1});
      }
      // These sparse pages can otherwise collapse into the same layout on
      // wide screens. The legacy feedback route opens the Build composer.
      if(member&&screen==='calls'){
        await expect(page.getByRole('button',{name:'New call',exact:true})).toBeInViewport({ratio:1});
      }
      if(member&&(screen==='build'||screen==='feedback')){
        await expect(page.getByRole('button',{name:'Start conversation',exact:true})).toBeInViewport({ratio:1});
      }
      if(member&&['calls','build','feedback','approvals'].includes(screen)){
        await page.screenshot({path:info.outputPath(`member-${screen}.png`)});
      }
      const panels=await page.evaluateHandle(()=>Array.from(document.querySelectorAll<HTMLElement>('#root *')).filter(el=>
        el.clientHeight>100&&el.scrollHeight>el.clientHeight+5&&/auto|scroll/.test(getComputedStyle(el).overflowY)));
      const count=await panels.evaluate(els=>els.length);
      const store=member&&screen==='store';
      const completeCards=new Set<string>();
      for(let i=0;i<count;i++){
        const offsets=await panels.evaluate((els,{i,store})=>{
          const panel=els[i],height=panel.clientHeight,limit=panel.scrollHeight;
          const positions:number[]=[];
          for(let y=height-60;y<limit;y+=height-60)positions.push(y);
          if(store){
            // Keep every regular scroll checkpoint. A portrait can straddle
            // two of them, so also align any uncovered row with the panel.
            positions.push(0);
            const origin=panel.getBoundingClientRect().top-panel.scrollTop;
            for(const card of panel.querySelectorAll('[data-testid^="store-item-avatar-"]')){
              const box=card.getBoundingClientRect();
              if(!positions.some(y=>{
                const top=origin+Math.min(y,limit-height);
                return box.top>=top+2&&box.bottom<=top+height-2;
              }))positions.push(Math.max(0,Math.floor(box.top-origin)-8));
            }
          }
          return positions.sort((a,b)=>a-b);
        },{i,store});
        for(const y of offsets){
          await panels.evaluate((els,{i,y})=>{els[i].scrollTop=y;},{i,y});
          await page.waitForTimeout(120);
          if(store){
            // Consecutive rows share the same geometry but contain different artwork.
            const artwork=page.getByTestId('store-avatar-art');
            await expect.poll(()=>artwork.evaluateAll(slots=>slots.every(slot=>{
              const box=slot.getBoundingClientRect();
              if(box.top>=innerHeight||box.bottom<=0)return true;
              const image=slot.querySelector('img');
              return !!image?.complete&&image.naturalWidth>0;
            }))).toBe(true);
            await artwork.locator('img').evaluateAll(images=>Promise.all(images.filter(image=>{
              const box=image.getBoundingClientRect();
              return box.top<innerHeight&&box.bottom>0;
            }).map(image=>(image as HTMLImageElement).decode())));
            const visible=await panels.evaluate((els,i)=>{
              const bounds=els[i].getBoundingClientRect();
              return Array.from(els[i].querySelectorAll<HTMLElement>('[data-testid^="store-item-avatar-"]'))
                .filter(card=>{
                  const box=card.getBoundingClientRect();
                  return box.width>0&&box.height>0&&box.top>=Math.max(0,bounds.top)&&box.bottom<=Math.min(innerHeight,bounds.bottom)
                    &&box.left>=Math.max(0,bounds.left)&&box.right<=Math.min(innerWidth,bounds.right);
                }).map(card=>card.getAttribute('data-testid')!);
            },i);
            await page.screenshot({path:info.outputPath(`store-panel-${i}-${y}.png`)});
            for(const id of visible)completeCards.add(id);
          }
          await expect(page.locator('body')).toBeVisible();
        }
      }
      await panels.dispose();
      if(store)expect(completeCards.size).toBe(105);
      if(member&&screen==='streak'){
        await showFully(page.getByTestId('daily-seed-card'));
        await expectDailyChallengeCover(page);
      }
      if(member&&screen==='games'){
        const footer=page.getByRole('link',{name:'Privacy',exact:true});
        await footer.scrollIntoViewIfNeeded();
        const last=page.getByTestId('category-miscellaneous').getByRole('img',{name:'Tic-tac-toe practice board 1',exact:true});
        await last.locator('xpath=self::img | .//img').first().evaluate((node:HTMLImageElement)=>node.decode());
        await expect(last).toBeInViewport();
        await expect(footer).toBeInViewport({ratio:1});
      }
      if(member&&screen==='leaderboard'){
        const last=page.getByTestId('leaderboard-entry-rank-20');
        await last.scrollIntoViewIfNeeded();
        await expect(last).toBeInViewport({ratio:1});
      }
    }
  });
}

test('leaderboard metrics, failure, retry, rankings and friends',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Ranked visitor')));
  let first=true;
  await page.route('**/leaderboard?scope=*',route=>{
    const friends=route.request().url().includes('scope=friends');
    if(!friends&&first){first=false;return route.fulfill({status:400,json:{detail:'Rankings unavailable'}});}
    return route.fulfill({json:{entries:friends?[]:[
      {user_id:'ada',display_name:'Ada',wins:4,losses:1,draws:1,tokens_earned:20},
      {user_id:'leo',display_name:'Leo',wins:1,losses:2,draws:0,tokens_earned:15},
    ]}});
  });
  const consent=await manualDiagnostics(page);
  const emptyTokens=page.getByText('No tokens earned yet.',{exact:true});
  const choice=(name:string)=>page.getByRole('button',{name:'Leaderboard: '+name,exact:true});
  await page.goto('/portal#leaderboard').then(()=>emptyTokens.waitFor());
  for(const name of ['All time','Friends','Tokens'])await expect(choice(name)).toHaveAttribute('aria-pressed','true');
  await expect(emptyTokens).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('rankings-all-time-empty.png')});
  await choice('Weekly').click().then(()=>emptyTokens.waitFor());
  await expect(choice('Weekly')).toHaveAttribute('aria-pressed','true');
  await expect(emptyTokens).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('rankings-weekly-empty.png')});
  await choice('Global').click().then(()=>consent.dialog.waitFor());
  await declineDiagnostics(page,consent);
  const retry=page.getByRole('button',{name:'Try again',exact:true});
  await expect(retry).toBeInViewport({ratio:1});
  await expect(page.getByText('Rankings unavailable',{exact:true})).toHaveCount(1);
  await expect(page.getByText('Rankings unavailable',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('rankings-retry.png')});
  await expect(page.getByRole('button',{name:'Challenges',exact:true})).toHaveCount(0);
  const firstRow=page.getByTestId('leaderboard-entry-ada');
  await retry.click().then(()=>firstRow.waitFor());
  await expect(firstRow).toBeInViewport({ratio:1});
  await expect(firstRow).toContainText('20 tokens');
  const last=page.getByTestId('leaderboard-entry-leo');
  await expect(last).toContainText('15 tokens');
  await expect(last).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('rankings-recovered.png')});
  await choice('Wins').click();
  await expect(firstRow).toContainText('4 wins · 1 tie · 1 loss');
  await expect(last).toContainText('1 win · 0 ties · 2 losses');
  await expect(firstRow).not.toContainText('tokens');
  await showFully(last);
  await expect(firstRow).toBeInViewport({ratio:1});
  await expect(last).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('rankings-wins.png')});
  const noFriends=page.getByText('No players yet. Finish a multiplayer match to qualify.');
  await choice('Friends').click().then(()=>noFriends.waitFor());
  await expect(noFriends).toBeVisible();
  await showFully(noFriends);
  await expect(firstRow).toHaveCount(0);
  await expect(last).toHaveCount(0);
  await page.screenshot({path:info.outputPath('rankings-friends-empty.png')});
});

for(const status of ['ranked','started','not_played','rejected']){
  test('daily challenge and daily rankings, '+status,async({page,request},info)=>{
    await loginAs(page,await createUser(request,uniqueName('Daily visitor')));
    // Both challenge deep links now land on Games. Keep the catalog
    // behind the rankings independent of the other shards.
    await stubMemberCatalog(page);
    const result=await stubDailyChallenge(page,status);
    const previousDay=new Date(Date.parse(challengeGame.date)-86400000).toISOString().slice(0,10);
    await page.route('**/daily-seed/leaderboard?day=*',route=>{
      const yesterday=new URL(route.request().url()).searchParams.get('day')==='yesterday';
      const date=yesterday?previousDay:challengeGame.date;
      const entries=status==='ranked'?[{...result,user_id:'me',display_name:'Ada',is_caller:true,
        prize_tokens:yesterday?result.prize_tokens:0}]:[];
      return route.fulfill({json:{...challengeGame,date,finalized:yesterday,entries}});
    });
    // The result and the surrounding catalog load independently.
    await page.goto('/portal#daily-seed')
      .then(()=>expect(page.getByTestId('catalog-next-category-popular')).toBeEnabled())
      .then(()=>expectDailyChallengeCover(page));
    await waitForMemberCatalog(page);
    await expectDailyChallengeCover(page);
    if(status==='rejected'){
      const card=page.getByTestId('daily-seed-card');
      await expect(card.getByText('Your ranked result could not be verified.',{exact:true})).toBeInViewport({ratio:1});
      await expect(card.getByRole('button',{name:'Play again (practice)',exact:true})).toBeInViewport({ratio:1});
      await expect(card.getByRole('button',{name:'Leaderboard',exact:true})).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('daily-challenge-rejected.png')});
    }
    if(status!=='ranked'&&status!=='not_played')return;
    await page.getByRole('button',{name:'Leaderboard',exact:true}).click();
    const board=page.getByRole('dialog',{name:'Daily Challenge leaderboard'});
    await expect(board.getByText(challengeGame.game_name+' · '+challengeGame.date,{exact:true})).toBeInViewport({ratio:1});
    if(status==='not_played'){
      await expect(page.getByText('No ranked players yet.')).toBeVisible();
      await page.getByRole('button',{name:'Close dialog'}).click();
      return;
    }
    await expect(board.getByText('#1',{exact:true})).toBeInViewport({ratio:1});
    await page.getByRole('button',{name:'Day: Yesterday',exact:true}).click();
    await expect(page.getByText(/Final — prizes paid/)).toBeVisible();
    await expect(board.getByText(challengeGame.game_name+' · '+previousDay+' · Final — prizes paid',{exact:true})).toBeInViewport({ratio:1});
    await expect(board.getByText('+'+result.prize_tokens,{exact:true})).toBeInViewport({ratio:1});
    await page.getByRole('button',{name:'Close dialog'}).click();
  });
}

const daily={
  day:'2026-12-18',streak:0,best_streak:11,counted_today:false,freezes:1,max_freezes:2,
  freeze_price:10,lost_streak:8,revive_until:'2026-12-19',revive_price:30,
  missions:['moves','games','computer_finish','people_finish','challenge_finish'].map((id,i)=>({
    id,target:[5,2,1,1,1][i],reward:i===3?1:0,done:i<2,progress:i===0?5:i===1?2:0,
  })),weekly_social:{target:3,progress:2,reward:30,paid:false},token_balance:50,rewards_eligible:true,bonus:{reward:2,done:false,paid:false},
};

test('returning player checks progress, revives a streak, buys a freeze and checks weekly standings',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Returning visitor')));
  await page.clock.setFixedTime(new Date(daily.day+'T12:00:00Z'));
  await stubDailyChallenge(page,'not_played');
  // engagement.roll keeps the freeze if it cannot cover the entire gap.
  // Two missed days break the seven-day run. Today's missions start a new one.
  let status={...daily,streak:1,lost_streak:7,counted_today:true,
    activity:[10,11,12,13,14,15,18].map(day=>'2026-12-'+day)};
  await page.route('**/me/record',async route=>{
    const response=await route.fetch(),record=await response.json();
    const tiers=record.pass.tiers.map((tier:any)=>tier.id.includes('streak')&&tier.target<=status.best_streak
      ?{...tier,done:true,claimed:true}:tier);
    await route.fulfill({response,json:{...record,daily:status,pass:{...record.pass,tiers}}});
  });
  await page.route('**/users/me/daily',route=>route.fulfill({json:status}));
  await page.route('**/users/me/daily/revive',route=>{
    status={...status,streak:status.streak+status.lost_streak,lost_streak:0,
      token_balance:status.token_balance-status.revive_price};
    return route.fulfill({json:status});
  });
  await page.route('**/users/me/daily/freeze',route=>{
    status={...status,freezes:status.freezes+1,token_balance:status.token_balance-status.freeze_price};
    return route.fulfill({json:status});
  });
  await page.route('**/leaderboard?scope=*',route=>route.fulfill({json:{
    entries:['Ada','Sam','Leo','Bea'].map((display_name,i)=>({user_id:String(i),display_name,tokens_earned:8-i})),
  }}));
  await page.goto('/portal#streak').then(async()=>{
    await page.getByTestId('mission-moves').waitFor();
    await page.getByTestId('daily-seed-play').waitFor();
  });
  await expect(page.getByTestId('mission-moves')).toBeInViewport({ratio:1});
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByTestId('mission-games')).toContainText('Play 2 different games');
  await expect(page.getByTestId('mission-people_finish')).toContainText('Finish a multiplayer match');
  await page.screenshot({path:info.outputPath('returning-player-mission-progress.png')});
  await expect(page.getByTestId('weekly-social')).toContainText('2/3');
  const revive=page.getByTestId('daily-revive');
  await showFully(revive);
  await expect(revive).toContainText('reach 8 days');
  await expect(revive.getByRole('button')).toHaveText('Revive it · 30 tokens');
  await expect(revive.getByRole('button')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('returning-player-revive-offer.png')});
  await revive.getByRole('button').click();
  await expect(page.getByTestId('daily-streak')).toContainText('My Streak · 8');
  await showFully(page.getByTestId('daily-streak'));
  await page.screenshot({path:info.outputPath('returning-player-revived-streak.png')});
  const freeze=page.getByTestId('daily-buy-freeze');
  await showFully(freeze);
  await expect(freeze).toHaveText('Buy a freeze · 10 tokens');
  await expect(page.getByText(/Streak freezes: 1 of 2/)).toBeInViewport({ratio:1});
  await expect(freeze).toBeEnabled();
  await page.screenshot({path:info.outputPath('returning-player-freeze-offer.png')});
  await freeze.click();
  await expect(page.getByText(/Streak freezes: 2 of 2/)).toBeVisible();
  await expect(freeze).toBeDisabled();
  await expect(freeze).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('returning-player-freeze-limit.png')});
  await selectDrawerItem(page,'leaderboard');
  await page.getByRole('button',{name:'Leaderboard: Global'}).click();
  await page.getByRole('button',{name:'Leaderboard: Weekly'}).click();
  await expect(page.getByTestId('leaderboard-entry-1')).toContainText('Sam');
  await expect(page.getByText('7 tokens',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('returning-player-weekly-everyone.png')});
});

test('My record recovers from a failed read, shows past games and claims an earned pass tier',async({page,request},info)=>{
  const user=await createUser(request,uniqueName('Record owner'));
  await loginAs(page,user);
  const game={game_id:'bundled-tictactoe',wins:2,losses:1,draws:1,matches:4};
  const match={id:'a'.repeat(32),game_id:game.game_id,game_version:1,
    end_reason:'finished',outcome:{kind:'win',winner_indices:[0]},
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
  const consent=await manualDiagnostics(page);
  await page.goto('/portal#record').then(()=>consent.dialog.waitFor());
  await declineDiagnostics(page,consent);
  const retry=page.getByRole('button',{name:'Try again',exact:true});
  await expect(retry).toBeInViewport({ratio:1});
  const failure=page.getByText('Record unavailable',{exact:true});
  await expect(failure).toHaveCount(1);
  await expect(failure).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('record-retry.png')});
  await retry.click();
  await expect(page.getByTestId('record-revive')).toHaveCount(0);
  await page.getByTestId('record-pass').scrollIntoViewIfNeeded();
  await expect(page.getByText('2 of 3 badges earned')).toBeVisible();
  const tier=page.getByTestId('pass-tier-wins-2');
  await showFully(tier);
  await expect(tier.getByText(/Claim/)).toBeInViewport({ratio:1});
  await expect(page.getByTestId('pass-tier-wins-5')).toContainText('2/5');
  await tier.click();
  const claim=page.getByRole('dialog').getByRole('button',{name:'Claim',exact:true});
  await claim.scrollIntoViewIfNeeded();
  await expect(claim).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('record-claim.png')});
  await claim.click();
  await expect(page.getByRole('dialog').getByText(/Claimed/)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('record-claimed.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(tier.getByText(/Earned/)).toBeInViewport({ratio:1});
  await expect(tier.getByText(/Claim/)).toHaveCount(0);
  await page.screenshot({path:info.outputPath('record-earned.png')});
  await page.getByText('Finished matches',{exact:true}).scrollIntoViewIfNeeded();
  await expect(page.getByText('Finished matches',{exact:true})).toBeInViewport();
  const finished=page.getByTestId('record-match-'+match.id);
  await finished.scrollIntoViewIfNeeded();
  await expect(finished.getByText('Tic-tac-toe against Ada',{exact:true})).toBeInViewport({ratio:1});
  await expect(finished.getByTestId('match-outcome')).toHaveText('You won');
  await expect(finished.getByRole('button',{name:'Open match',exact:true})).toBeInViewport({ratio:1});
  await expect(finished.getByRole('button',{name:'Play again',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText(game.game_id,{exact:true})).toHaveCount(0);
});

test('select matches in each state and check the batch confirmation before cancelling',async({page,request},info)=>{
  const user=await createUser(request,uniqueName('Match owner'));
  await loginAs(page,user);
  const seats=[{player_index:0,user_id:user.id,name:'Sam',active:true},
    {player_index:1,user_id:'peer',name:'Ada',active:true}];
  const matches=['ongoing','over','waiting_for_players'].map((status,i)=>({
    id:'def'[i].repeat(32),game_id:'bundled-tictactoe',game_version:1,
    ...(status==='over'?{end_reason:'finished',outcome:{kind:'win',winner_indices:[0]}}:{}),
    owner_user_id:user.id,match_kind:'multiplayer',status,move_count:i===2?0:5,
    created_at:'2026-12-17T12:00:00Z',updated_at:'2026-12-18T12:00:00Z',
    players:i===2?seats.slice(0,1):seats,target_player_count:2,
    turn_of_player_indices:i===0?[0]:null,bet_per_player:0,token_pot:0,
  }));
  await page.route(url=>['/matches','/v2/matches'].includes(url.pathname),route=>
    route.fulfill({json:route.request().url().includes('/v2/')?{items:matches,next_cursor:null}:matches}));
  await page.goto('/portal#matches').then(()=>Promise.all(matches.map(match=>
    page.getByTestId('match-card-'+match.id).waitFor({state:'visible'}))));
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  await button('Select').click();
  await expect(page.getByText('Game name unavailable',{exact:true})).toHaveCount(0);
  await expect(page.getByText('Result unavailable',{exact:true})).toHaveCount(0);
  const boxes=page.getByRole('checkbox',{name:'Select match'});
  await expect(boxes).toHaveCount(3);
  // Only the three populated sections have category selection.
  await expect(button('Select all')).toHaveCount(3);
  async function selectLoadedMatches(capture:boolean){
    for(const match of matches){
      const row=page.getByTestId('match-card-'+match.id);
      await row.scrollIntoViewIfNeeded();
      await expect(row).toBeInViewport({ratio:1});
      const box=row.getByRole('checkbox',{name:'Select match'});
      await box.click();
      await expect(box).toBeChecked();
      if(capture){
        await page.screenshot({path:info.outputPath(`selected-${match.status}.png`)});
      }
    }
  }
  await selectLoadedMatches(true);
  await button('Clear').click();
  await expect(button('Delete selected (0)')).toBeDisabled();
  await expect(button('Delete selected (0)')).toBeInViewport({ratio:1});
  await expect(page.getByRole('checkbox',{name:'Select match',checked:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('match-selection-cleared.png')});
  await selectLoadedMatches(false);
  await button('Delete selected (3)').click();
  await expect(page.getByText('Only the matches loaded on this screen are included.')).toBeInViewport();
  await page.getByRole('dialog').getByRole('button',{name:'Close dialog'}).click();
  await expect(button('Delete selected (3)')).toBeEnabled();
  await expect(page.getByRole('checkbox',{name:'Select match',checked:true})).toHaveCount(3);
  await button('Cancel').click();
  await expect(button('Delete all')).toHaveCount(0);
  await button('Select').click();
  await selectLoadedMatches(false);
  await button('Delete selected (3)').click();
  await expect(button('Delete 3 matches')).toBeEnabled();
  await expect(button('Delete 3 matches')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('delete-three-confirmation.png')});
  await page.getByRole('dialog').getByRole('button',{name:'Close dialog'}).click();
  await expect(button('Delete 3 matches')).toHaveCount(0);
  await button('Cancel').click();
  await expect(page.getByTestId(/^match-card-/)).toHaveCount(3);
  await expect(button('Select')).toBeInViewport({ratio:1});
  await expect(page.getByRole('checkbox',{name:'Select match'})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('match-selection-cancelled.png')});
});

test('Build history, game link, delete confirmation, detailed response and attachment',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Build history')));
  // Keep the history card and the thread on the same relative weekday.
  await page.clock.setFixedTime(new Date('2026-12-21T12:00:00Z'));
  const id='f'.repeat(32),title='Board feedback',at='2026-12-18T15:00:00Z';
  const item={id,title,state:'closed',game_id:'tictactoe',game_name:'Tic-tac-toe',created_at:at,updated_at:at};
  let releaseHistory=()=>{};
  const historyReady=new Promise<void>(resolve=>{releaseHistory=resolve;});
  await page.route('**/me/feedback?limit=8',async route=>{
    await historyReady;
    await route.fulfill({json:{items:[item],next_cursor:null}});
  });
  await page.route('**/me/feedback/'+id,route=>route.fulfill({json:{...item,text:'Show the last move',
    attachments:[{name:'notes.txt',mime:'text/plain'}]}}));
  await page.route('**/me/feedback/'+id+'/events?*',route=>route.fulfill({json:{
    total:1,state:'closed',items:[{id:'turn1',at,state:'closed',role:'agent',text:'Updated the board.',
      reproduced:true,analysis:'The last move now has a highlight.',links:[{id:'tictactoe',name:'Tic-tac-toe'}]}],
  }}));
  try{
    await page.goto('/portal#build').then(()=>page.getByRole('button',{name:'Start conversation',exact:true}).waitFor());
    const loading=page.getByText('Loading…',{exact:true});
    await showFully(loading);
    await expect(loading).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('build-history-loading.png')});
  }finally{
    releaseHistory();
  }
  await page.getByRole('button',{name:'Delete conversation: '+title}).click();
  await expect(page.getByText('Delete conversation?',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Cancel',exact:true})).toBeInViewport({ratio:1});
  await page.getByRole('button',{name:'Cancel',exact:true}).click();
  // The small history card can otherwise be grouped with the empty loader.
  await expect(page.getByText('Delete conversation?',{exact:true})).toBeHidden();
  await expect(page.getByText('Closed · Friday',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByRole('link',{name:'Play Tic-tac-toe',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Delete conversation: '+title})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('build-history-restored.png')});
  await page.getByText(title,{exact:true}).click();
  await expect(page.getByText('The last move now has a highlight.')).toBeVisible();
  const history=page.getByTestId('conversation-history');
  await showFully(history.getByText('Show the last move',{exact:true}));
  const attachment=history.getByRole('button',{name:'notes.txt',exact:true});
  await showFully(attachment);
  await expect(page.getByText('notes.txt',{exact:true})).toBeInViewport({ratio:1});
  await expect(attachment).toBeInViewport({ratio:1});
  const gameLink=page.getByTestId('conversation-history').getByRole('link',{name:'Tic-tac-toe',exact:true});
  await gameLink.scrollIntoViewIfNeeded();
  await expect(gameLink).toBeInViewport({ratio:1});
});

test('avatar picker loads distinct artwork, saves a choice and shows it after reload',async({page,request},info)=>{
  await loginAs(page,await createUserWithFixedAvatar(request,'Sam'));
  await stubDailyChallenge(page,'not_played');
  await page.route('**/v2/games/carousels',route=>route.fulfill({json:[]}));
  const images=['cat','fox','bear','bunny','frog'].map(name=>`/static/avatars/users/${name}/${name}-natural-party-hat-happy.png`);
  const consent=await manualDiagnostics(page);
  let attempt=0;
  let avatarLoad=Promise.resolve();
  await page.route('**/me/avatar',async route=>{
    // Persist the choice on the disposable server. The portrait refresh and
    // the reopened picker must read the same account after the page reloads.
    if(route.request().method()==='POST')return route.continue();
    await avatarLoad;
    if(!attempt++)return route.fulfill({status:400,json:{detail:'Cannot load pictures'}});
    const response=await route.fetch();
    const panel=await response.json();
    const catalog=panel.catalog.filter((entry:{picture_url:string})=>images.includes(entry.picture_url));
    return route.fulfill({response,json:{...panel,catalog}});
  });
  const picker=page.getByTestId('avatar-picker');
  // The portrait can mount before the Account menu exposes its dialog role.
  // Wait for both before recording the collapsed picker, including on reload.
  const account=page.getByRole('dialog',{name:'Account menu',exact:true});
  const portrait=account.getByRole('button',{name:'Change profile picture',exact:true});
  const expectPortrait=async(url:string)=>{
    const picture=portrait.locator('img');
    await expect(picture).toHaveAttribute('src',new URL(url,page.url()).href);
    await picture.evaluate((image:HTMLImageElement)=>image.decode());
  };
  const choice=(i:number)=>picker.getByTestId('avatar-choice-'+images[i]);
  await page.goto('/portal').then(()=>expectDailyChallengeCover(page));
  for(let i=0;i<3;i++){
    let releaseLoad=()=>{};
    avatarLoad=new Promise<void>(resolve=>{releaseLoad=resolve;});
    try{
      if(i>0)await page.reload().then(()=>expectDailyChallengeCover(page));
      if(i===1){
        // A single rejected image must leave the rest of the grid usable.
        await page.route('**'+images[1],route=>route.fulfill({status:429}),{times:1});
      }
      await selectDrawerItem(page,'account');
      await expect(portrait).toHaveAttribute('aria-expanded','false');
      await expectPortrait(images[i===2?1:0]);
      await expect(picker).toHaveCount(0);
      await portrait.click();
      await expect(portrait).toHaveAttribute('aria-expanded','true');
      await picker.scrollIntoViewIfNeeded();
      await expect(picker.getByText('Loading…')).toBeInViewport({ratio:1});
    }finally{
      releaseLoad();
    }
    if(i===0){
      // The consent response restores an account section below the picker.
      const permissions=page.getByRole('button',{name:'Permissions',exact:true});
      await declineDiagnostics(page,consent,()=>permissions.waitFor({state:'visible'}));
      await expect(permissions).toHaveAttribute('aria-expanded','false');
      const failure=picker.getByText('Cannot load pictures');
      await showFully(failure);
      await expect(failure).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('avatar-load-error.png')});
    }else{
      if(i===1){
        await expect(choice(1)).toHaveAccessibleName('Fox natural party hat happy');
        await expect(choice(1)).toBeEnabled();
        await expect(choice(1).locator('img')).toHaveCount(0);
        await expect(picker.locator('img')).toHaveCount(images.length-1);
        await picker.locator('img').evaluateAll(nodes=>Promise.all(nodes.map(node=>(node as HTMLImageElement).decode())));
        await showFully(picker);
        await expect(choice(1)).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath('avatar-image-retry.png')});
        const reloaded=page.waitForResponse(response=>new URL(response.url()).pathname===images[1]&&response.ok());
        await choice(1).click().then(()=>reloaded);
        await expect(choice(0)).toHaveAttribute('aria-pressed','true');
      }
      await expect(picker.locator('img')).toHaveCount(images.length);
      const decoded=await picker.locator('img').evaluateAll(async nodes=>{
        const images=nodes as HTMLImageElement[];
        await Promise.all(images.map(image=>image.decode()));
        return images.map(image=>image.currentSrc);
      });
      expect(new Set(decoded).size).toBe(images.length);
      await expect(choice(i===1?0:1)).toHaveAttribute('aria-pressed','true');
      await showFully(picker);
      await expect(picker).toBeInViewport({ratio:1});
      if(i===1){
        await page.screenshot({path:info.outputPath('avatar-before-selection.png')});
        await choice(1).click().then(()=>expectPortrait(images[1]));
      }
      await expect(choice(1)).toHaveAttribute('aria-pressed','true');
      await expectPortrait(images[1]);
      // Guard against duplicated account sections after the grid updates.
      await showFully(picker);
      await expect(picker).toBeInViewport({ratio:1});
      await expect(portrait).toBeInViewport({ratio:1});
      await expect(page.getByRole('button',{name:'Permissions',exact:true})).toHaveCount(1);
      await expect(page.getByRole('heading',{name:'Account push notifications',exact:true})).toHaveCount(1);
      await expect(choice(1)).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(i===1?'avatar-selected.png':'avatar-restored.png')});
      if(i===2){
        const rules=page.getByRole('button',{name:'Community rules',exact:true});
        // The picker now opens beside the profile at the top. On phones
        // the links at the bottom of Account need their own viewport.
        await showFully(rules);
        await expect(rules).toBeInViewport({ratio:1});
        await expect(choice(1)).toHaveAttribute('aria-pressed','true');
        await page.screenshot({path:info.outputPath('account-links-after-restore.png')});
        await portrait.click();
        await expect(portrait).toHaveAttribute('aria-expanded','false');
        await expect(picker).toHaveCount(0);
      }
    }
  }
});

test('store details, favorites and the pass fallback for an equipped reward',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Pass owner')));
  const id='avatar-animal-bat';
  const tier={id:'three-wins',name:'Win three games',target:3,progress:3,done:true,claimed:false,
    reward_tokens:0,reward_item_id:id,reward_name:'Bat'};
  await page.route('**/me/record',route=>route.fulfill({json:{pass:{tiers:[tier],claimed:0,total:1}}}));
  await page.route('**/users/me/store',route=>route.fulfill({json:{
    token_balance:120,equipped_cosmetic_ids:[id],owned_cosmetic_ids:[id],
  }}));
  const card=page.getByTestId('store-item-'+id);
  await page.goto('/portal#store').then(async()=>{
    await card.getByRole('button',{name:'Take off',exact:true}).waitFor();
    await waitForStoreAvatars(page);
    await card.locator('img').first().evaluate((image:HTMLImageElement)=>image.decode());
  });
  const takeOff=card.getByRole('button',{name:'Take off',exact:true});
  await takeOff.scrollIntoViewIfNeeded();
  await expect(takeOff).toBeInViewport({ratio:1});
  await card.getByRole('button',{name:'View details: Bat'}).click();
  const dialog=page.getByRole('dialog');
  const save=dialog.getByRole('button',{name:'Save favorite',exact:true});
  const earn=dialog.getByRole('button',{name:'Milestone rewards',exact:true});
  if(page.viewportSize()!.width<600){
    // Check the initial fit with a wrapped name before scrolling can hide clipping.
    await expect(dialog.getByRole('button',{name:'Try in my look',exact:true})).toBeInViewport({ratio:1});
    await expect(save).toBeInViewport({ratio:1});
    await expect(earn).toBeInViewport({ratio:1});
  }
  await earn.scrollIntoViewIfNeeded();
  await expect(save).toBeInViewport({ratio:1});
  // The two favorite labels can otherwise collapse into one gallery layout.
  await page.screenshot({path:info.outputPath('store-favorite-ready.png')});
  await save.click();
  await expect(dialog.getByRole('button',{name:'Remove favorite',exact:true})).toBeInViewport({ratio:1});
  await expect(earn).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('store-favorite-saved.png')});
  await earn.click();
  const pass=page.getByTestId('store-pass-three-wins');
  await pass.scrollIntoViewIfNeeded();
  const reward=pass.getByRole('button',{name:'Claim reward',exact:true});
  await expect(reward).toBeEnabled();
  await expect(reward).toBeInViewport({ratio:1});
  await expect(pass.getByText(/Already owned. Collect its token value/)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('store-owned-reward-fallback.png')});
});

test('analytics recovers from service failure and shows empty and warming states',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Analytics recovery')));
  await page.clock.setFixedTime(new Date('2026-12-19T12:00:00Z'));
  await page.route('**/users/me/attention',route=>route.fulfill({json:{matches:0,feedback:0,approvals:0}}));
  let retry=false,warming=true;
  await page.route('**/users/me/analytics?*',route=>{
    if(!retry)return route.fulfill({status:400,json:{detail:'Sample window unavailable'}});
    const params=new URL(route.request().url()).searchParams;
    const start=Number(params.get('start')),end=Number(params.get('end'));
    return route.fulfill({json:{start,end,step:60,samples:0,series:[],warming}});
  });
  const consent=await manualDiagnostics(page);
  await page.goto('/portal#analytics').then(()=>consent.dialog.waitFor());
  await declineDiagnostics(page,consent);
  await expect(page.getByText('Could not load analytics.')).toBeInViewport({ratio:1});
  const retryButton=page.getByRole('button',{name:'Try again',exact:true});
  await expect(retryButton).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('analytics-retry.png')});
  retry=true;
  const plot=page.getByTestId('analytics-plot');
  const earlier=plot.getByText('Loading earlier samples…');
  await retryButton.click().then(()=>earlier.waitFor());
  await expect(earlier).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('analytics-warming.png')});
  warming=false;
  const empty=plot.getByText('No data in this time range.');
  await page.getByRole('button',{name:'6 hours',exact:true}).click().then(()=>empty.waitFor({timeout:8000}));
  await expect(empty).toBeInViewport({ratio:1,timeout:8000});
  await expect(earlier).toHaveCount(0);
  await page.screenshot({path:info.outputPath('analytics-empty.png')});
});

test('public profile badge limit, removal and replacement',async({page,request,baseURL},info)=>{
  if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
  const account=await createUser(request,'Sam');
  await loginAs(page,account);
  await stubEmptyInbox(page);
  const badges=['first-match','first-win','five-wins','ten-matches'].map((id,i)=>({
    id,name:id,category:id.endsWith('match')||id.endsWith('matches')?'matches':'wins',
    done:true,claimed:true,progress:[1,1,5,10][i],target:[1,1,5,10][i],earned_on:'2026-12-17',
  }));
  const data={user_id:account.id,display_name:'Sam',tokens_earned:14,matches_played:10,wins:5,losses:4,
    draws:1,win_rate:.5,played_games:[],badges,showcased_badges:badges.slice(0,3).map(b=>b.id)};
  await page.route('**/me/record',route=>route.fulfill({json:data}));
  const updates:string[][]=[];
  await page.route('**/me/achievements/showcase',route=>{
    data.showcased_badges=route.request().postDataJSON().badges;
    updates.push(data.showcased_badges);
    return route.fulfill({json:data});
  });
  await page.goto('/portal#record').then(()=>page.getByTestId('record-pass').waitFor());
  const panel=page.getByTestId('record-pass');
  const dialog=page.getByRole('dialog');
  const button=(name:string)=>dialog.getByRole('button',{name,exact:true});
  const add=button('Show on profile'),remove=button('Remove from profile');
  const open=async(id:string)=>{
    const badge=panel.getByTestId('pass-tier-'+id);
    await showFully(badge);
    await badge.click();
  };
  await open('ten-matches');
  await expect(dialog.getByText('Public profile · 3/3')).toBeVisible();
  await expect(add).toBeDisabled();
  await page.screenshot({path:info.outputPath('badge-full.png')});
  await button('Close dialog').click();
  await open('first-win');
  await expect(remove).toBeEnabled();
  await page.screenshot({path:info.outputPath('badge-remove.png')});
  await remove.click();
  await expect(dialog.getByText('Public profile · 2/3')).toBeVisible();
  await expect(add).toBeEnabled();
  await page.screenshot({path:info.outputPath('badge-free-slot.png')});
  await button('Close dialog').click();
  await open('ten-matches');
  await add.click();
  await expect(remove).toBeEnabled();
  await expect(dialog.getByText('Public profile · 3/3')).toBeVisible();
  await page.screenshot({path:info.outputPath('badge-replaced.png')});
  await button('Close dialog').click();
  expect(updates).toEqual([['first-match','five-wins'],['first-match','five-wins','ten-matches']]);
  const pinned=panel.getByText(/🎮 First match/);
  await showFully(pinned);
  await expect(panel.getByText(/🏆 First victory/)).toHaveCount(0);
  await expect(panel.getByText(/🕹️ Regular/)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('badge-showcase.png')});
});

test('a rejected report keeps its draft and can be resent without the image',async({page,baseURL},info)=>{
  if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
  const submissions:{text:string;image:boolean}[]=[];
  const error='Screenshot too large. Remove it and send the report again.';
  await page.route('**/bug-reports',route=>{
    const {text,screenshot,automatic}=route.request().postDataJSON();
    if(automatic)return route.fulfill({status:201,json:{id:'automatic',status:'open'}});
    submissions.push({text,image:!!screenshot});
    return screenshot?route.fulfill({status:413,json:{detail:error}}):
      route.fulfill({status:201,json:{id:'BP-42',status:'open'}});
  });
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  await page.goto('/portal').then(()=>expect(login.getByRole('button',{name:'Play as guest',exact:true})).toBeInViewport({ratio:1}));
  await page.screenshot({path:info.outputPath('report-login-ready.png')});
  await login.getByTestId('bug-report-button').click();
  const report=page.getByRole('dialog',{name:'Report a bug or feature request',exact:true});
  const description=report.getByRole('textbox',{name:'Bug or feature request'});
  const button=(name:string)=>report.getByRole('button',{name,exact:true});
  const send=async()=>{
    await button('Send report').click();
    const confirm=button('Allow and send');
    await expect(confirm).toBeInViewport({ratio:1});
    await expect(button('Cancel')).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`report-consent-${submissions.length}.png`)});
    await confirm.click();
  };
  const text='The sign-in button stopped responding.';
  await description.fill(text);
  await send();
  await expect(report.getByText(error,{exact:true})).toBeInViewport({ratio:1});
  await expect(description).toHaveValue(text);
  await expect(button('Send report')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('report-rejected-with-draft.png')});
  await button('Remove screenshot').click();
  await expect(button('Restore screenshot')).toBeVisible();
  await expect(report.getByText(error,{exact:true})).toHaveCount(0);
  await expect(description).toHaveValue(text);
  await page.screenshot({path:info.outputPath('report-without-screenshot.png')});
  await send();
  await expect(report.getByText('Thanks! Your report was sent.')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('report-resent.png')});
  expect(submissions).toEqual([{text,image:true},{text,image:false}]);
  await button('Close').click();
  await expect(login).toBeVisible();
});

test('Store retries milestone and collection rewards independently',async({page,request},info)=>{
  await loginAs(page,await createUserWithFixedAvatar(request,'Reward recovery'));
  const tier={id:'three-wins',name:'Win three games',target:3,progress:3,done:true,claimed:false,
    reward_tokens:0,reward_item_id:'avatar-animal-bat',reward_name:'Bat'};
  let milestones=false,collections=false;
  let finishRetry!:()=>void;
  const retryPending=new Promise<void>(resolve=>{finishRetry=resolve;});
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  await page.route('**/me/record',async route=>{
    if(!milestones)return route.fulfill({status:400,json:{detail:'Milestones unavailable'}});
    await retryPending;
    return route.fulfill({json:{pass:{tiers:[tier],claimed:0,total:1}}});
  });
  await page.route('**/users/me/store/collections',async route=>{
    await pending;
    return collections?route.fulfill({json:{collections:[],verification_required:false}})
      :route.fulfill({status:400,json:{detail:'Collections unavailable'}});
  });
  const more=async(name:string)=>{
    await page.getByTestId('store-primary-tabs').getByRole('button',{name:'More',exact:true}).click();
    await page.getByTestId('store-more-menu').getByRole('button',{name,exact:true}).click().then(async()=>{
      if(name==='Collections')await waitForCollectionArt(page);
    });
  };
  // This journey checks the consent layer itself. Otherwise the shared
  // handler can dismiss it while Playwright is locating the avatar.
  const decline=page.getByRole('button',{name:/Don.t send/,exact:true});
  await page.removeLocatorHandler(decline);
  const consent=page.getByRole('dialog',{name:'Send automatic error reports?',exact:true});
  await page.goto('/portal#store').then(async()=>{
    await page.locator('[data-testid^="store-item-avatar-"] img').first().evaluate((img:HTMLImageElement)=>img.decode());
    await consent.waitFor();
  });
  await expect(consent.getByRole('button',{name:'Allow automatic reports',exact:true})).toBeInViewport({ratio:1});
  await expect(decline).toBeInViewport({ratio:1});
  await decline.click();
  await expect(consent).toBeHidden();
  await more('Milestone rewards');
  const retry=page.getByRole('button',{name:'Try again',exact:true});
  const error=page.getByText('Could not load rewards.',{exact:true});
  await showFully(retry);
  await expect(error).toBeInViewport({ratio:1});
  await expect(page.getByText('Milestones unavailable',{exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('milestone-error.png')});
  milestones=true;
  try{
    await retry.click();
    await showFully(page.getByTestId('store-rewards').getByText('Loading…',{exact:true}));
    await expect(error).toHaveCount(0);
    await page.screenshot({path:info.outputPath('milestone-loading.png')});
  }finally{finishRetry();}
  const claim=page.getByTestId('store-pass-three-wins').getByRole('button',{name:'Claim reward',exact:true});
  await showFully(claim);
  await expect(claim).toBeEnabled();
  await expect(error).toHaveCount(0);
  await page.screenshot({path:info.outputPath('milestone-claim.png')});
  const loading=page.getByTestId('store-collections').getByText('Loading reward…',{exact:true});
  try{
    await more('Collections');
    await showFully(page.getByTestId('store-collection-artwork').first());
    await page.screenshot({path:info.outputPath('collection-artwork.png')});
    await showFully(loading.first());
    await expect(loading.first()).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('collection-loading.png')});
  }finally{release();}
  const failed=page.getByText('Could not load collection rewards.',{exact:true});
  await showFully(retry);
  await expect(failed).toBeInViewport({ratio:1});
  await expect(page.getByText('Collections unavailable',{exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('collection-error.png')});
  collections=true;
  const response=page.waitForResponse(r=>r.url().endsWith('/users/me/store/collections')&&r.ok());
  await retry.click();
  await response;
  await expect(loading).toHaveCount(0);
  await expect(failed).toHaveCount(0);
  await showFully(page.getByTestId('store-collections').getByRole('button',{name:'Complete to unlock'}).first());
  await page.screenshot({path:info.outputPath('collection-recovered.png')});
  await more('Milestone rewards');
  await showFully(claim);
  await expect(claim).toBeEnabled();
});
