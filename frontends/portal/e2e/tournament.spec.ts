import {expect,test,type APIRequestContext,type Locator,type Page} from '@playwright/test';
import {loginAs,selectDrawerItem} from './helpers';

type Account = {id:string;display_name:string;password:string};
type Pair = {players:string[];bye:boolean;winner:string|null;games:{code:string;checked_in?:boolean}[]};
type Bracket = {id:string;start:string;status:string;can_enter:boolean;entrant_count:number;
  rounds:{pairs:Pair[]}[];winner_tokens:number;runner_up_tokens:number;champion:string;runner_up:string};
type Push = {recipient:string;tag:string;body:string};
type Match = {id:string;status:string;move_count:number;players:{user_id:string;player_index:number}[];
  outcome?:{kind:string;winner_indices:number[]}};

async function read<T>(request:APIRequestContext,path:string,account?:Account):Promise<T> {
  const response=await request.get(path,{headers:account?
    {'X-User-Id':account.id,'X-User-Password':account.password}:undefined});
  expect(response.ok(),await response.text()).toBeTruthy();
  return response.json();
}

test('five entrants play a three-day Tic-tac-toe tournament and receive prizes',async({browser,baseURL,request},testInfo)=>{
  const fixture=await read<{accounts:Account[];code:string;game_id:string;now:string}>(request,'/__tournament/fixture');
  let now=fixture.now;
  const {accounts,code}=fixture;
  let edition:string|undefined;
  const query=()=>edition?`tier=regular&edition=${edition}`:'tier=regular';
  const pages=new Map<string,Page>();
  const contexts=await Promise.all(accounts.map(async account=>{
    const context=await browser.newContext({
      baseURL,viewport:{width:620,height:900},timezoneId:'America/New_York',locale:'en-US',reducedMotion:'reduce',
      serviceWorkers:'block',
    });
    const page=await context.newPage();
    await page.clock.setFixedTime(new Date(now));
    await loginAs(page,account);
    pages.set(account.display_name,page);
    return context;
  }));
  const pageFor=(name:string)=>pages.get(name)!;
  const accountFor=(name:string)=>accounts.find(account=>account.display_name===name)!;
  const advance=async(iso:string)=>{
    const response=await request.post('/__tournament/clock',{data:{now:iso}});
    expect(response.ok(),await response.text()).toBeTruthy();
    now=iso;
    await Promise.all(Array.from(pages.values(),page=>page.clock.setFixedTime(new Date(now))));
  };
  const bracket=(name?:string)=>read<Bracket>(request,`/tournaments/${code}?${query()}`,name?accountFor(name):undefined);
  const spectatorContext=await browser.newContext({
    baseURL,viewport:{width:1280,height:720},timezoneId:'America/New_York',locale:'en-US',reducedMotion:'reduce',
  });
  const spectator=await spectatorContext.newPage();
  const capture=async(page:Page,checkpoint:string,anchor:Locator)=>{
    const original=page.viewportSize()!;
    const loading=page.getByText(/^(Loading|Loading games)…$/);
    const sizes=[
      {name:'phone',width:393,height:852},
      {name:'tablet',width:820,height:1180},
      {name:'laptop',width:1376,height:1032},
    ];
    try {
      for(const {name,width,height} of sizes){
        await page.setViewportSize({width,height});
        // A tournament control can be ready while Matches or the catalog still loads.
        await expect(loading).toHaveCount(0);
        await anchor.scrollIntoViewIfNeeded();
        await page.screenshot({
          path:testInfo.outputPath('screenshots',name,checkpoint+'.png'),
          animations:'disabled',
        });
      }
    } finally {
      await page.setViewportSize(original);
    }
  };
  const showBracket=async(name:string)=>{
    const page=pageFor(name);
    await page.goto(`/tournament/${code}?${query()}`);
    await expect(page.getByTestId('tournament-page')).toBeVisible();
    return page.getByTestId('tournament-page');
  };
  const enter=async(name:string,fromGame=false)=>{
    const page=pageFor(name);
    const card=page.getByTestId('tournament-page');
    const entry=card.getByRole('button',{name:'Enter for 300 tokens',exact:true});
    if(fromGame){
      const viewport=page.viewportSize()!;
      await page.setViewportSize({width:820,height:1024});
      await page.goto(`/game/${fixture.game_id}`);
      const community=page.getByTestId('play-community');
      const tournament=page.getByTestId('play-regular-tournament');
      const tournamentButton=tournament.getByRole('button',{name:'Tournament',exact:true});
      await expect(tournament.getByRole('heading',{name:'Tournament',exact:true})).toBeVisible();
      await tournamentButton.scrollIntoViewIfNeeded();
      await expect(tournament).toBeInViewport({ratio:1});
      await expect(community).toBeInViewport({ratio:1});
      await expect(tournamentButton).toBeInViewport({ratio:1});
      await expect(community.getByRole('button')).toBeInViewport({ratio:1});
      const widthDifference=await tournament.evaluate(card=>{
        const neighbor=card.previousElementSibling;
        if(neighbor?.getAttribute('data-testid')!=='play-community')return null;
        return card.getBoundingClientRect().width-neighbor.getBoundingClientRect().width;
      });
      expect(widthDifference).toBeCloseTo(0,0);
      await tournamentButton.click();
      await page.setViewportSize(viewport);
      await expect(entry).toBeVisible();
      await expect(card.getByRole('heading',{name:'Tournament',exact:true})).toBeVisible();
      await expect(page.getByTestId('page-title')).toHaveText('Tic-tac-toe');
      await expect(card.getByText('Tic-tac-toe',{exact:true})).toHaveCount(0);
    }else await showBracket(name);
    await entry.click();
    await card.getByRole('button',{name:'Confirm entry',exact:true}).click();
    await expect(card.getByText('You’re entered.',{exact:true})).toBeVisible();
  };
  const showNotification=async(name:string,body:RegExp)=>{
    const page=pageFor(name);
    await page.goto('/portal');
    await selectDrawerItem(page,'notifications');
    const notice=page.getByRole('button').filter({hasText:body}).first();
    await expect(notice).toBeVisible();
    return notice;
  };

  const atEleven=async(day:number,names:string[]|(()=>Promise<string[]>),tag:string,body:RegExp)=>{
    await advance(`2026-12-${day}T15:59:00Z`);
    const before=await read<Push[]>(request,'/__tournament/push');
    expect(before.filter(push=>push.tag.endsWith(tag))).toHaveLength(0);
    await advance(`2026-12-${day}T16:00:00Z`);
    const notified=typeof names==='function'?await names():names;
    const delivered=(await read<Push[]>(request,'/__tournament/push')).filter(push=>push.tag.endsWith(tag));
    expect(delivered.map(push=>push.recipient).sort()).toEqual(notified.map(name=>accountFor(name).id).sort());
    for(const name of notified){
      const notice=await showNotification(name,body);
      await notice.click();
      await expect(pageFor(name).getByTestId('tournament-page')).toBeVisible();
      await expect(pageFor(name).getByRole('button',{name:'I’m ready',exact:true})).toHaveCount(0);
    }
    // Pumping the same tick again must not send the reminder twice.
    await advance(`2026-12-${day}T16:00:00Z`);
    expect((await read<Push[]>(request,'/__tournament/push')).filter(push=>push.tag.endsWith(tag))).toHaveLength(notified.length);
  };

  const checkIn=async(pair:Pair,code=pair.games[0].code)=>{
    const [a,b]=pair.players;
    for(const name of [a,b]){
      await showBracket(name);
      const ready=pageFor(name).getByRole('button',{name:'I’m ready',exact:true});
      await expect(ready).toBeVisible();
    }
    const preview=await read<{match:Match}>(request,`/invites/${code}`);
    const matchPath=`/matches/${preview.match.id}`;
    expect(preview.match.status).toBe('waiting_for_players');

    await pageFor(a).getByRole('button',{name:'I’m ready',exact:true}).click();
    await expect(pageFor(a).getByRole('status').filter({hasText:'Ready to play'})).toBeVisible();
    await expect(pageFor(a)).toHaveURL(new RegExp(`/match/${code}$`));
    await advance(now);
    expect((await read<Match>(request,matchPath)).status).toBe('waiting_for_players');
    await expect(pageFor(a).getByText('Waiting for players',{exact:true})).toBeVisible();
    await pageFor(b).getByRole('button',{name:'I’m ready',exact:true}).click();
    await expect(pageFor(b)).toHaveURL(new RegExp(`/match/${code}$`));
    await advance(now);
    const running=await read<Match>(request,matchPath);
    expect(running.status).toBe('ongoing');

    const names=running.players.map(seat=>accounts.find(account=>account.id===seat.user_id)!.display_name);
    for(const name of names){
      await pageFor(name).reload();
      // Opening the board after check-in waits on the emulator's invite lookup.
      await expect(pageFor(name).getByTestId('game-stage')).toBeVisible({timeout:15000});
    }
    await expect(pageFor(names[0]).getByRole('button',{name:'Cell 1',exact:true})).toBeEnabled();
    return {matchPath,names};
  };

  const playMoves=async({matchPath,names}:Awaited<ReturnType<typeof checkIn>>,cells:number[])=>{
    for(const [index,cell] of cells.entries()){
      const mover=names[index%2];
      const page=pageFor(mover);
      const square=page.getByRole('button',{name:`Cell ${cell}`,exact:true});
      await expect(square).toBeEnabled({timeout:12000});
      // Several signed-in clients share one Firestore emulator in CI.
      const [move]=await Promise.all([
        page.waitForResponse(response=>response.request().method()==='POST'&&
          new URL(response.url()).pathname===matchPath+'/moves',{timeout:30000}),
        square.click(),
      ]);
      expect(move.ok(),await move.text()).toBeTruthy();
    }
  };
  const play=async(match:Awaited<ReturnType<typeof checkIn>>)=>{
    const {matchPath,names}=match;
    await playMoves(match,[1,4,2,5,3]);
    const result=await read<Match>(request,matchPath);
    expect(result.status).toBe('over');
    expect(result.move_count).toBe(5);
    expect(result.outcome).toEqual({kind:'win',winner_indices:[0]});
    for(const name of names){
      await expect(pageFor(name).getByTestId('finished-match')).toBeVisible();
    }
    return {winner:names[0],loser:names[1],moveCount:result.move_count};
  };

  try{
    const [ava,ben,cam,dee,eli]=accounts.map(account=>account.display_name);
    const balance=async(name:string)=>(await read<{token_balance:number}>(request,`/users/${accountFor(name).id}`,accountFor(name))).token_balance;
    const initialBalance=await balance(ava);
    await enter(ava,true);
    expect(await balance(ava)).toBe(initialBalance-300);
    const avaPage=pageFor(ava);
    const withdrawal=avaPage.getByRole('dialog',{name:'Leave this tournament?',exact:true});
    await avaPage.getByTestId('tournament-page').getByRole('button',{name:'Leave tournament',exact:true}).click();
    await expect(withdrawal).toContainText('will refund 300 tokens.');
    await withdrawal.getByRole('button',{name:'Stay in tournament',exact:true}).click();
    await expect(withdrawal).toHaveCount(0);
    expect(await balance(ava)).toBe(initialBalance-300);
    await selectDrawerItem(avaPage,'matches');
    const entries=avaPage.getByTestId('active-tournaments');
    await expect(entries.getByText('Tic-tac-toe · Tournament',{exact:true})).toBeVisible();
    await entries.getByRole('button',{name:'Leave tournament and refund 300 tokens',exact:true}).click();
    await expect(withdrawal).toBeVisible();
    expect(await balance(ava)).toBe(initialBalance-300);
    await withdrawal.getByRole('button',{name:'Leave tournament',exact:true}).click();
    await expect(entries).toHaveCount(0);
    expect(await balance(ava)).toBe(initialBalance);
    for(const name of [ava,ben,cam,dee])await enter(name);
    const scheduled=await bracket();
    expect(scheduled.entrant_count).toBe(4);
    edition=scheduled.id;
    expect(scheduled.can_enter).toBe(true);
    await expect((await showBracket(ava)).getByText('You’re entered.',{exact:true})).toBeVisible();
    const leaveDetails=pageFor(ava).getByRole('button',{name:'Leave tournament',exact:true});
    await expect(leaveDetails).toHaveCount(0);
    await selectDrawerItem(pageFor(ava),'matches');
    const scheduledEntry=entries.getByText('Start scheduled · 4 entered',{exact:true});
    await expect(scheduledEntry).toBeVisible();
    await expect(entries.getByText(/^First matches: Dec 15, 2026/)).toBeVisible();
    await expect(entries.getByText(/If more players join.*one hour before the tournament starts/)).toBeVisible();
    await expect(entries.getByTestId('tournament-countdown')).toHaveText(/^Starts in \d{2}:\d{2}:\d{2}$/);
    await capture(pageFor(ava),'scheduled-matches',scheduledEntry);
    const leaveMatches=entries.getByRole('button',{name:'Leave tournament and refund 300 tokens',exact:true});
    await expect(leaveMatches).toHaveCount(0);
    expect(new Date(scheduled.start).toISOString()).toBe('2026-12-15T17:00:00.000Z');
    await advance('2026-12-15T15:45:00Z');
    await enter(eli);
    expect((await bracket()).entrant_count).toBe(5);
    await expect(leaveMatches).toHaveCount(0);
    await showBracket(ava);
    await expect(leaveDetails).toHaveCount(0);
    expect((await bracket()).start).toBe(scheduled.start);
    expect(await balance(ava)).toBe(initialBalance-300);
    expect((await bracket()).entrant_count).toBe(5);
    await advance(now); // Deliver the late entry's confirmation from the push outbox.
    const confirmations=(await read<Push[]>(request,'/__tournament/push')).filter(push=>push.tag.endsWith('-confirmed'));
    expect(confirmations.map(push=>push.recipient).sort()).toEqual(accounts.map(account=>account.id).sort());
    expect(confirmations.every(push=>push.body.includes('2026-12-15 12:00 EST')&&push.body.includes('within 5 min'))).toBe(true);
    const confirmation=await showNotification(ava,/has reached its minimum/i);
    await expect(confirmation.getByTestId('tournament-countdown')).toHaveText('Starts in 01:15:00');

    await atEleven(15,accounts.map(account=>account.display_name),
      '-reminder',/Round 1: You (play|have a bye)/);
    const locked=await bracket();
    expect(locked.can_enter).toBe(false);
    const lockedOpening=locked.rounds[0].pairs;
    expect(lockedOpening.every(pair=>!pair.games.length)).toBe(true);
    const byes=lockedOpening.filter(pair=>pair.bye);
    expect(byes).toHaveLength(3);
    const openingNotices=(await read<Push[]>(request,'/__tournament/push')).filter(push=>push.tag.endsWith('-reminder'));
    for(const pair of lockedOpening){
      for(const name of pair.players){
        const body=openingNotices.find(push=>push.recipient===accountFor(name).id)?.body;
        if(pair.bye)expect(body).toContain('You have a bye and don’t need to check in. You advance to Round 2.');
        else expect(body).toContain(`You play ${pair.players.find(player=>player!==name)} at 2026-12-15 12:00 EST`);
      }
    }
    const starter=lockedOpening.find(pair=>!pair.bye)!.players[0];
    const byeCard=await showBracket(byes[0].players[0]);
    const byeAtLock=byeCard.getByTestId('tournament-summary');
    await expect(byeAtLock.getByText('You skip the first round and play your first match in Round 2.')).toBeVisible();
    await expect(byeAtLock.getByTestId('tournament-countdown')).toHaveCount(0);
    const starterPage=pageFor(starter);
    const firstRound=await showBracket(starter);
    await expect(firstRound.getByText('You’re playing in Round 1.')).toBeVisible();
    await starterPage.goto('/portal');
    const reminder=starterPage.getByTestId('tournament-reminder');
    await expect(reminder).toHaveCount(0);
    await advance('2026-12-15T16:58:00Z');
    await expect(reminder.getByText('Your tournament starts soon',{exact:true})).toBeVisible();
    const goToTournament=reminder.getByRole('button',{name:'Go to tournament',exact:true});
    await capture(starterPage,'starts-soon',goToTournament);
    await goToTournament.click();
    const tournamentPage=starterPage.getByTestId('tournament-page');
    await expect(tournamentPage).toBeVisible();
    await expect(reminder).toHaveCount(0);
    const countdown=tournamentPage.getByTestId('tournament-summary').getByTestId('tournament-countdown');
    await expect(countdown).toHaveText('Starts in 00:02:00');
    await starterPage.clock.setFixedTime(new Date('2026-12-15T16:59:50Z'));
    await expect(countdown).toHaveText('Starts in 00:00:10');
    await starterPage.clock.setFixedTime(new Date('2026-12-15T16:59:51Z'));
    await expect(countdown).toHaveText('Starts in 00:00:09');
    const finalReminders=async()=>(await read<Push[]>(request,'/__tournament/push')).filter(push=>push.tag.endsWith('-reminder-final'));
    await advance('2026-12-15T16:58:59Z');
    expect(await finalReminders()).toHaveLength(0);
    await advance('2026-12-15T16:59:00Z');
    const playing=lockedOpening.find(pair=>!pair.bye)!.players;
    expect((await finalReminders()).map(push=>push.recipient).sort()).toEqual(playing.map(name=>accountFor(name).id).sort());
    for(const name of playing){
      const notice=await showNotification(name,/Final reminder: .* Round 1 vs\./);
      await expect(notice.getByTestId('tournament-countdown')).toHaveText('Starts in 00:01:00');
    }
    await advance('2026-12-15T16:59:00Z');
    expect(await finalReminders()).toHaveLength(2);
    await advance('2026-12-15T17:00:00Z');
    await showBracket(starter);
    await expect(countdown).toHaveCount(0);
    const opening=(await bracket()).rounds[0].pairs;
    expect(opening.map(pair=>pair.players)).toEqual(lockedOpening.map(pair=>pair.players));
    const playIn=opening.filter(pair=>!pair.bye);
    expect(playIn).toHaveLength(1);
    const entrant=playIn[0].players[0];
    const entrantPage=pageFor(entrant);
    const originalViewport=entrantPage.viewportSize()!;
    await entrantPage.setViewportSize({width:820,height:1024});
    const entrantBracket=await showBracket(entrant);
    await expect(entrantBracket.getByText('First place wins the full entry pool. Second place gets a separate prize equal to 10% of the pool, rounded down.',{exact:true})).toBeVisible();
    await expect(entrantBracket.getByText('First place: 1500 tokens · Second place: 150 tokens',{exact:true})).toBeVisible();
    const ready=entrantBracket.getByRole('button',{name:'I’m ready',exact:true});
    const guidance=entrantBracket.getByText('Checking in opens the match. Play starts when both players are ready.',{exact:true});
    await expect(guidance).toBeInViewport({ratio:1});
    await expect(ready).toBeInViewport({ratio:1});
    await entrantPage.setViewportSize(originalViewport);
    await capture(entrantPage,'check-in',ready);
    for(const bye of byes){
      const name=bye.players[0];
      const card=await showBracket(name);
      const summary=card.getByTestId('tournament-summary');
      await expect(summary.getByText('You skipped Round 1 with a bye.')).toBeVisible();
      await expect(summary.getByText(/^First matches:/)).toHaveCount(0);
      await expect(summary.getByTestId('tournament-countdown')).toHaveCount(0);
      await expect(card.getByText('Advanced with a bye').first()).toBeVisible();
      await expect(card.getByRole('button',{name:'I’m ready',exact:true})).toHaveCount(0);
    }
    await spectator.clock.setFixedTime(new Date(now));
    const history=spectator.getByTestId('tournament-history');
    const firstHistory=spectator.waitForResponse(response=>new URL(response.url()).pathname===`/tournaments/${code}/history`);
    await spectator.goto(`/tournament/${code}?${query()}`);
    expect((await firstHistory).ok()).toBe(true);
    const tree=spectator.getByTestId('tournament-tree');
    const openingPair=tree.getByTestId('tournament-round-1').getByText(playIn[0].players.join(' vs. '),{exact:true});
    await expect(openingPair).toBeVisible();
    await expect(history).toHaveCount(0);
    await expect(tree.getByTestId('tournament-round-2').getByText(/Winner of pairing 4/)).toBeVisible();
    await expect(tree.getByTestId('tournament-round-3').getByText('Final',{exact:true})).toBeVisible();
    await expect(spectator.getByTestId('tournament-page').getByRole('button',{name:'I’m ready',exact:true})).toHaveCount(0);
    await expect(tree.getByRole('button',{name:'Watch match',exact:true})).toHaveCount(0);
    await capture(spectator,'opening-bracket',openingPair);
    const openingMatch=await checkIn(playIn[0]);
    const openingPlayer=pageFor(openingMatch.names[0]);
    await openingPlayer.getByTestId('match-details-button').click();
    const matchDetails=openingPlayer.getByRole('dialog',{name:'Match details',exact:true});
    const resign=matchDetails.getByRole('button',{name:'Resign',exact:true});
    await expect(resign).toBeEnabled();
    await resign.click();
    const resignDialog=openingPlayer.getByRole('dialog',{name:'Resign this match?',exact:true});
    await expect(resignDialog.getByRole('button',{name:'Preview leaving',exact:true})).toBeEnabled();
    await resignDialog.getByRole('button',{name:'Close dialog',exact:true}).click();
    await matchDetails.getByRole('button',{name:'Close dialog',exact:true}).click();
    await spectator.reload();
    await tree.getByRole('button',{name:'Watch match',exact:true}).click();
    await expect(spectator.getByTestId('game-stage')).toBeVisible();
    await expect(openingPlayer.getByTestId('tournament-reminder')).toHaveCount(0);
    const first=await play(openingMatch);
    await advance('2026-12-15T17:00:10Z');

    await spectator.clock.setFixedTime(new Date(now));
    await spectator.goto(`/tournament/${code}?${query()}`);
    await expect(tree.getByTestId('tournament-round-1').getByText('12:00 PM',{exact:true})).toBeVisible();
    await expect(tree.getByTestId('tournament-round-2').getByText(/^Dec 16, 2026(?:,| at) 12:00 PM EST$/)).toBeVisible();
    await expect(tree.getByTestId('tournament-round-2').getByTestId('tournament-countdown')).toHaveText('Starts in 23:59:50');

    const byePlayer=byes[2].players[0];
    const byePage=pageFor(byePlayer);
    const byeDetails=await showBracket(byePlayer);
    const byeSummary=byeDetails.getByTestId('tournament-summary');
    const byePair=(await bracket()).rounds[1].pairs.find(pair=>pair.players.includes(byePlayer))!;
    await expect(byeSummary.getByText('Your next match · Round 2',{exact:true})).toBeVisible();
    await expect(byeSummary.getByText(byePair.players.join(' vs. '),{exact:true})).toBeVisible();
    const roundTwoDate=/^Dec 16, 2026(?:,| at) 12:00 PM EST$/;
    await expect(byeSummary.getByText(roundTwoDate)).toBeVisible();
    await expect(byeSummary.getByTestId('tournament-countdown')).toHaveText('Starts in 23:59:50');
    await byeDetails.getByRole('button',{name:'Show full bracket',exact:true}).click();
    const byeTree=byeDetails.getByTestId('tournament-tree');
    const pairingLabels=/^Pairing \d+$/;
    await expect(byeTree.getByTestId('tournament-round-1').getByText(pairingLabels))
      .toHaveText(['Pairing 3','Pairing 4','Pairing 1','Pairing 2']);
    await expect(byeTree.getByTestId('tournament-round-2').getByText(pairingLabels))
      .toHaveText(['Pairing 2','Pairing 1']);
    await selectDrawerItem(byePage,'matches');
    const byeEntry=byePage.getByTestId(`my-tournament-${edition}`);
    await expect(byeEntry.getByText('Your next match · Round 2',{exact:true})).toBeVisible();
    await expect(byeEntry.getByText(byePair.players.join(' vs. '),{exact:true})).toBeVisible();
    await expect(byeEntry.getByText(roundTwoDate)).toBeVisible();
    await expect(byeEntry.getByTestId('tournament-countdown')).toHaveText('Starts in 23:59:50');

    const semifinalists=[first.winner,...byes.map(pair=>pair.players[0])];
    await atEleven(16,semifinalists,'-reminder-2',/Round 2: You play/);
    await advance('2026-12-16T16:59:00Z');
    const roundTwoFinal=(await read<Push[]>(request,'/__tournament/push')).filter(push=>push.tag.endsWith('-reminder-2-final'));
    expect(roundTwoFinal.map(push=>push.recipient).sort()).toEqual(semifinalists.map(name=>accountFor(name).id).sort());
    await advance('2026-12-16T17:00:00Z');
    const semifinals=(await bracket()).rounds[1].pairs;
    expect(semifinals).toHaveLength(2);
    const semifinalMatches=[];
    for(const pair of semifinals)semifinalMatches.push(await checkIn(pair));
    const finalists=[];
    for(const match of semifinalMatches)finalists.push((await play(match)).winner);
    await advance('2026-12-16T17:00:10Z');

    const eliminatedBye=byes.map(pair=>pair.players[0]).find(name=>!finalists.includes(name))!;
    const eliminatedPage=pageFor(eliminatedBye);
    await selectDrawerItem(eliminatedPage,'matches');
    const eliminatedCard=eliminatedPage.getByTestId('active-tournaments').getByTestId(`my-tournament-${edition}`);
    await expect(eliminatedCard.getByText('You skipped Round 1 with a bye.')).toBeVisible();
    await expect(eliminatedCard.getByText('You were eliminated in Round 2.')).toBeVisible();
    await expect(eliminatedCard.getByTestId('tournament-countdown')).toHaveCount(0);
    await eliminatedCard.getByRole('button',{name:'View bracket',exact:true}).click();
    const eliminatedSummary=eliminatedPage.getByTestId('tournament-summary');
    await expect(eliminatedSummary.getByText('You were eliminated in Round 2.')).toBeVisible();
    await expect(eliminatedSummary.getByText('You’re entered.')).toHaveCount(0);

    await atEleven(17,finalists,'-reminder-3',/Round 3: You play/);
    await advance('2026-12-17T17:00:00Z');
    const final=(await bracket()).rounds[2].pairs;
    expect(final).toHaveLength(1);
    const drawnFinal=await checkIn(final[0]);
    await playMoves(drawnFinal,[1,2,3,5,4,6,8,7,9]);
    expect((await read<Match>(request,drawnFinal.matchPath)).outcome?.kind).toBe('draw');
    await advance('2026-12-17T17:00:10Z');
    const rematchPair=(await bracket()).rounds[2].pairs[0];
    expect(rematchPair.games).toHaveLength(2);
    const finalist=finalists[0];
    const finalistPage=pageFor(finalist);
    const finalistViewport=finalistPage.viewportSize()!;
    await finalistPage.setViewportSize({width:820,height:1024});
    const rematchBracket=await showBracket(finalist);
    const summary=rematchBracket.getByTestId('tournament-summary');
    const rematchReady=summary.getByRole('button',{name:'I’m ready',exact:true});
    const deadline=summary.getByText(/^Check in by /);
    const replay=rematchBracket.getByRole('button',{name:'Watch replay',exact:true}).first();
    await expect(summary.getByText('Round 3 check-in is open',{exact:true})).toBeInViewport({ratio:1});
    await expect(summary.getByText(/^First matches:/)).toHaveCount(0);
    await expect(summary.getByText('You’re entered.',{exact:true})).toHaveCount(0);
    await expect(rematchReady).toBeInViewport({ratio:1});
    await expect(deadline).toBeInViewport({ratio:1});
    const replayLink=await replay.elementHandle();
    expect(await rematchReady.evaluate((button,previousGame)=>
      Boolean(button.compareDocumentPosition(previousGame)&Node.DOCUMENT_POSITION_FOLLOWING),replayLink)).toBe(true);
    await finalistPage.setViewportSize(finalistViewport);
    const {winner,loser,moveCount}=await play(await checkIn(rematchPair,rematchPair.games[1].code));
    const before=await Promise.all(accounts.map(account=>balance(account.display_name)));
    await advance('2026-12-17T17:00:20Z');
    const awarded=await bracket();
    expect(awarded).toMatchObject({status:'awarded',champion:winner,runner_up:loser,winner_tokens:1500,runner_up_tokens:150});
    const after=await Promise.all(accounts.map(account=>balance(account.display_name)));
    expect(after.map((total,index)=>total-before[index])).toEqual(accounts.map(account=>
      account.display_name===winner?1500:account.display_name===loser?150:0));
    await advance(now);
    expect(await Promise.all(accounts.map(account=>balance(account.display_name)))).toEqual(after);

    const prize=await showNotification(winner,/won .* tournament and received 1500 tokens/);
    await expect(prize.getByText('Go to tournament',{exact:true})).toBeVisible();
    await expect(prize).toHaveAccessibleName(/Go to tournament$/);
    await capture(pageFor(winner),'prize-notification',prize);
    await showNotification(loser,/placed second .* tournament and received 150 tokens/);
    const standings=await showBracket(winner);
    const winnerSummary=standings.getByTestId('tournament-summary');
    const winnerResult='You won the Tic-tac-toe tournament and received 1,500 tokens.';
    await expect(standings.getByText(/Tournament complete/)).toBeVisible();
    await expect(winnerSummary.getByText(winnerResult,{exact:true})).toBeVisible();
    await expect(winnerSummary.getByText('You entered.',{exact:true})).toHaveCount(0);

    const runnerUpStandings=await showBracket(loser);
    const runnerUpSummary=runnerUpStandings.getByTestId('tournament-summary');
    const runnerUpResult='You placed second in the Tic-tac-toe tournament and received 150 tokens.';
    await expect(runnerUpSummary.getByText(runnerUpResult,{exact:true})).toBeVisible();
    await expect(runnerUpSummary.getByText(winnerResult,{exact:true})).toHaveCount(0);
    await expect(runnerUpSummary.getByText(/^You were eliminated/)).toHaveCount(0);
    await expect(standings.getByText(runnerUpResult,{exact:true})).toHaveCount(0);
    const runnerUpPage=pageFor(loser);
    await selectDrawerItem(runnerUpPage,'matches');
    const runnerUpCard=runnerUpPage.getByTestId('past-tournaments').getByTestId(`my-tournament-${edition}`);
    await expect(runnerUpCard.getByText(runnerUpResult,{exact:true})).toBeVisible();
    await expect(runnerUpCard.getByText(/^You were eliminated/)).toHaveCount(0);

    await spectator.clock.setFixedTime(new Date(now));
    await selectDrawerItem(pageFor(winner),'matches');
    const past=pageFor(winner).getByTestId('past-tournaments');
    await expect(past.getByText('Tournament complete · 5 entered',{exact:true})).toBeVisible();
    await expect(past.getByTestId(`my-tournament-${edition}`).getByText(winnerResult,{exact:true})).toBeVisible();
    await expect(past.getByText('First matches: Tuesday',{exact:true})).toBeVisible();
    const finalResult=past.getByText(/Round 3 · 12:00 PM · Winner:/);
    await expect(finalResult).toBeVisible();
    await expect(past.getByRole('button',{name:'Watch match',exact:true}).first()).toBeVisible();
    await capture(pageFor(winner),'past-tournaments',finalResult);
    await expect(pageFor(winner).getByTestId('tournament-reminder')).toHaveCount(0);
    await spectator.goto(`/tournament/${code}?tier=regular`);
    await expect(spectator.getByText(/Registration open/)).toBeVisible();
    await history.getByRole('button',{name:'Show previous tournaments',exact:true}).click();
    const current=history.getByRole('button',{name:'Current tournament',exact:true});
    await expect(current).toHaveCount(0);
    await expect(history.getByText(`Winner: ${winner}`,{exact:true})).toBeVisible();
    await expect(history.getByText('Tuesday',{exact:true})).toBeVisible();
    const viewBracket=history.getByRole('button',{name:'View bracket',exact:true});
    await capture(spectator,'history',viewBracket);
    await viewBracket.click();
    await expect(spectator).toHaveURL(new RegExp(`[?&]edition=${edition}(?:&|$)`));
    await expect(current).toBeVisible();
    await expect(history.getByRole('button',{name:'Show previous tournaments',exact:true})).toHaveCount(0);
    await expect(tree.getByTestId('tournament-round-1').getByText('Tuesday',{exact:true})).toBeVisible();
    await expect(spectator.getByTestId('tournament-summary').getByText('First matches: Tuesday',{exact:true})).toBeVisible();
    await expect(spectator.getByTestId('tournament-summary').getByText(winnerResult,{exact:true})).toHaveCount(0);
    const archivedFinal=tree.getByTestId('tournament-round-3');
    await expect(archivedFinal.getByText('12:00 PM',{exact:true})).toBeVisible();
    await expect(archivedFinal.getByText(final[0].players.join(' vs. '),{exact:true})).toBeVisible();
    const watchFinal=archivedFinal.getByRole('button',{name:'Watch replay',exact:true}).last();
    await capture(spectator,'archived-final',watchFinal);
    await watchFinal.click();
    await expect(spectator.getByTestId('finished-match')).toBeVisible();
    await expect(spectator.getByTestId('finished-board-outcome')).toBeVisible();
    const finalBoard=spectator.getByTestId('game-stage')
      .and(spectator.locator(`[data-painted-move-count="${moveCount}"]`));
    await capture(spectator,'archived-final-board',finalBoard);
  }finally{
    await Promise.all([...contexts,spectatorContext].map(context=>context.close()));
  }
});
