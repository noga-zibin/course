import {expect,test,type Page} from '@playwright/test';
import {loginAs,selectDrawerItem} from './helpers';

type Identity={id:string;display_name:string;email:string};
type Auth={user_id:string;display_name:string;password:string;is_verified:boolean;linked_accounts:{kind:string}[]};
type Pair={players:string[];bye:boolean;winner:string|null;
  games:{code:string;ready_by?:string;checked_in?:boolean;result?:string}[]};
type Bracket={id:string;start:string;status:string;entrant_count:number;entry_tokens:number;
  timing:{ready_seconds:number;turn_seconds:number;bank_seconds:number};
  rounds:{start:string;pairs:Pair[]}[];champion:string;runner_up:string;winner_tokens:number;runner_up_tokens:number};
type Match={id:string;status:string;move_count:number;end_reason:string;
  players:{user_id:string;player_index:number}[];turn_of_player_indices:number[]|null;
  outcome?:{kind:string;winner_indices:number[]}};
type Movement={id:string;user_id:string;amount:number;reason:string;source:string};
type Push={recipient:string;tag:string;body:string};

const finalViewports=[
  {size:'phone',width:393,height:852},
  {size:'tablet',width:820,height:1180},
  {size:'laptop',width:1376,height:1032},
];

test('ten signed-in players complete a four-day tournament',async({browser,baseURL,request},info)=>{
  const disc=process.env.TOURNAMENT_REVIEW==='disc';
  async function read<T>(path:string,headers?:Record<string,string>):Promise<T> {
    const response=await request.get(path,{headers});
    expect(response.ok(),path).toBeTruthy();
    return response.json();
  }
  const fixture=await read<{accounts:Identity[];code:string;game_id:string;now:string}>('/__tournament/fixture');
  const {accounts,code}=fixture;
  expect(new Set(accounts.map(account=>account.id)).size).toBe(10);
  const pages=new Map<string,Page>();
  const sessions=new Map<string,Record<string,string>>();
  let now=fixture.now;
  let edition='';
  const url=()=>`/tournament/${code}?tier=regular${edition?'&edition='+edition:''}`;
  const bracket=()=>read<Bracket>(url().replace('/tournament/','/tournaments/'));
  const wallet=(name:string)=>{
    const headers=sessions.get(name)!;
    return read<{token_balance:number}>('/users/'+headers['X-User-Id'],headers).then(user=>user.token_balance);
  };
  const at=async(iso:string)=>{
    const response=await request.post('/__tournament/clock',{data:{now:iso}});
    expect(response.ok(),await response.text()).toBeTruthy();
    now=iso;
    await Promise.all([...pages.values()].map(page=>page.clock.setFixedTime(new Date(now))));
  };
  const plus=(iso:string,seconds:number)=>new Date(Date.parse(iso)+seconds*1000).toISOString();
  const pageFor=(name:string)=>pages.get(name)!;
  const open=async(name:string)=>{
    const page=pageFor(name);
    await page.goto(url());
    const card=page.getByTestId('tournament-page');
    await expect(card).toBeVisible();
    return card;
  };
  const capture=(page:Page,label:string)=>page.screenshot({
    path:info.outputPath('screenshots',label+'.png'),animations:'disabled',fullPage:true,
  });
  const enter=async(name:string)=>{
    const card=await open(name);
    await card.getByRole('button',{name:/^Enter for 300 tokens$/}).click();
    await card.getByRole('button',{name:'Confirm entry',exact:true}).click();
    await expect(card.getByText('You’re entered.',{exact:true})).toBeVisible();
  };

  for(const [index,identity] of accounts.entries()){
    const start=await request.post('/auth/email/start',{data:{email:identity.email}});
    expect(start.ok(),`Send login email for player ${index+1}`).toBeTruthy();
    const {verification_id}=await start.json();
    const {code:otp}=await read<{code:string}>('/__tournament/email/'+identity.email);
    const finish=await request.post('/auth/email/verify',{
      data:{verification_id,code:otp,...(index%2===0?{display_name:'Player'}:{})},
    });
    expect(finish.ok(),`Verify login email for player ${index+1}`).toBeTruthy();
    const auth:Auth=await finish.json();
    expect(auth.user_id).toBe(identity.id);
    expect(auth.display_name).toBe(identity.display_name);
    expect(auth.is_verified).toBe(true);
    expect(auth.linked_accounts.map(account=>account.kind)).toContain('email');
    sessions.set(identity.display_name,{'X-User-Id':auth.user_id,'X-User-Password':auth.password});
    const {width,height}=finalViewports[index%finalViewports.length];
    const page=await browser.newPage({baseURL,viewport:{width,height},timezoneId:'America/New_York',
      locale:'en-US',reducedMotion:'reduce',serviceWorkers:'block'});
    await page.clock.setFixedTime(new Date(now));
    await loginAs(page,{id:auth.user_id,display_name:identity.display_name,password:auth.password});
    pages.set(identity.display_name,page);
  }
  const originals=new Map<string,number>();
  try{
    const names=accounts.map(account=>account.display_name);
    const first=names[0];
    for(const name of names) originals.set(name,await wallet(name));
    const baseline=new Set((await read<Movement[]>('/__tournament/ledger')).map(entry=>entry.id));
    await test.step('Enter, leave for a refund, and fill the four-round field',async()=>{
      await enter(first);
      expect(await wallet(first)).toBe(originals.get(first)!-300);
      await pageFor(first).getByRole('button',{name:'Leave tournament',exact:true}).click();
      await expect.poll(()=>wallet(first)).toBe(originals.get(first));
      for(const name of names) await enter(name);
      const scheduled=await bracket();
      expect(scheduled).toMatchObject({status:'scheduled',entrant_count:10,entry_tokens:300,
        timing:{ready_seconds:300,turn_seconds:60,bank_seconds:600}});
      edition=scheduled.id;
      expect(scheduled.start).toBeDefined();
      for(const name of names) expect(await wallet(name)).toBe(originals.get(name)!-300);
      const card=await open(first);
      await expect(card.getByText('Start scheduled · 10 entered',{exact:true})).toBeVisible();
      await capture(pageFor(first),'registration');
    });

    let start=(await bracket()).start;
    let played=0;
    for(const [day,pairCount] of [2,4,2,1].entries()){
      await test.step(`Day ${day+1} — reminders, check-in, play, and advancement`,async()=>{
        const tag=day===0?'-reminder':`-reminder-${day+1}`;
        const reminders=async()=>(await read<Push[]>('/__tournament/push')).filter(item=>item.tag.endsWith(tag));
        await at(plus(start,-3601));
        expect(await reminders()).toHaveLength(0);
        await at(plus(start,-3600));
        const openingPairs=(await bracket()).rounds[day].pairs;
        const notified=openingPairs.flatMap(pair=>pair.players);
        expect((await reminders()).map(item=>item.recipient).sort()).toEqual(
          notified.map(name=>sessions.get(name)!['X-User-Id']).sort());
        if(day===0){
          const page=pageFor(openingPairs.find(pair=>!pair.bye)!.players[0]);
          await page.goto('/portal');
          await selectDrawerItem(page,'notifications');
          const notice=page.getByRole('button').filter({hasText:/Round 1: You play/}).first();
          await expect(notice).toBeVisible();
          await notice.click();
          await expect(page.getByTestId('tournament-page')).toBeVisible();
          await expect(page.getByRole('button',{name:'I’m ready',exact:true})).toHaveCount(0);
        }
        await at(start);
        const opening=(await bracket()).rounds[day].pairs;
        expect(opening.filter(pair=>pair.bye)).toHaveLength(day===0?6:0);
        const pairs=opening.filter(pair=>!pair.bye);
        expect(pairs).toHaveLength(pairCount);
        if(day===0){
          const player=opening.find(pair=>pair.bye)!.players[0];
          const card=await open(player);
          await expect(card.getByText('Advanced with a bye',{exact:true}).first()).toBeVisible();
          await expect(card.getByRole('button',{name:'I’m ready',exact:true})).toHaveCount(0);
          await capture(pageFor(player),'first-round-bye');
        }
        for(const pair of pairs){
          const game=pair.games[0];
          expect(new Date(game.ready_by!).toISOString()).toBe(plus(start,300));
          const matchId=(await read<{match:Match}>('/invites/'+game.code)).match.id;
          const path='/matches/'+matchId;
          // Put the clock-expiration case last so no other play-in misses check-in.
          const timeout=day===0&&played===1;
          for(const [index,name] of pair.players.entries()){
            const page=pageFor(name);
            const firstCheckIn=played===0&&index===0;
            if(firstCheckIn){
              await page.setViewportSize({width:393,height:852});
              await page.goto('/portal');
              const reminder=page.getByTestId('tournament-reminder');
              const checkIn=reminder.getByRole('button',{name:'I’m ready',exact:true});
              await expect(checkIn).toBeInViewport({ratio:1});
              await capture(page,'check-in');
              const [response]=await Promise.all([
                page.waitForResponse(response=>response.request().method()==='POST'&&
                  new URL(response.url()).pathname===`/tournaments/${code}/ready`),
                checkIn.click(),
              ]);
              expect(response.ok()).toBeTruthy();
              await expect(reminder.getByText('Waiting for your opponent',{exact:true})).toBeVisible();
              await expect(page.getByTestId('tournament-page')).toHaveCount(0);
              const personal=await read<Bracket>(url().replace('/tournament/','/tournaments/'),sessions.get(name));
              expect(personal.rounds[day].pairs.flatMap(pair=>pair.games).find(match=>match.code===game.code)?.checked_in).toBe(true);
              await reminder.getByRole('button',{name:'Open match',exact:true}).click();
            }else{
              const card=await open(name);
              await card.getByRole('button',{name:'I’m ready',exact:true}).click();
            }
            await expect(page).toHaveURL(new RegExp('/match/'+game.code+'$'));
            await at(now);
            expect((await read<Match>(path)).status).toBe(index===0?'waiting_for_players':'ongoing');
          }
          const players=(await read<Match>(path)).players.slice().sort((a,b)=>a.player_index-b.player_index);
          const participants=players.map(player=>accounts.find(account=>account.id===player.user_id)!.display_name);
          for(const name of participants){
            await pageFor(name).reload();
            await expect(pageFor(name).getByTestId('game-stage')).toBeVisible({timeout:15000});
          }
          const secondWins=played%2===1;
          const columns=secondWins?[3,4,3,4,2,4,2,4]:[4,3,4,3,4,2,4];
          const cells=secondWins?[1,4,2,5,9,6]:[1,4,2,5,3];
          const mirror=played%3===2;
          const actions=disc?columns.map(column=>mirror?8-column:column):cells.map(cell=>mirror?10-cell:cell);
          for(const [move,position] of (timeout?actions.slice(0,2):actions).entries()){
            await at(plus(now,2+(move+played)%5));
            const page=pageFor(participants[move%2]);
            const label=disc?new RegExp(`^Drop .* in column ${position}$`):`Cell ${position}`;
            const control=page.getByTestId('game-stage').getByRole('button',{name:label,exact:true});
            const [result]=await Promise.all([
              page.waitForResponse(response=>response.request().method()==='POST'&&
                new URL(response.url()).pathname===path+'/moves',{timeout:30000}),
              control.click(),
            ]);
            expect(result.ok(),await result.text()).toBeTruthy();
          }
          if(timeout){
            await at(plus(now,59));
            expect((await read<Match>(path)).status).toBe('ongoing');
            await at(plus(now,2));
          }
          const result=await read<Match>(path);
          const winningSeat=timeout?1:Number(secondWins);
          expect(result).toMatchObject({status:'over',move_count:timeout?2:actions.length,
            end_reason:timeout?'timed_out':'finished',outcome:{kind:'win',winner_indices:[winningSeat]}});
          if(timeout){
            await at(plus(now,10));
            const card=await open(participants[winningSeat]);
            await expect(card.getByText('Time expired',{exact:true})).toBeVisible();
            await capture(pageFor(participants[winningSeat]),'time-expired');
          }
          if(day===3){
            const winner=pageFor(participants[winningSeat]);
            const originalViewport=winner.viewportSize()!;
            // The match can finish on the server while the final move is still animating.
            const finalBoard=winner.getByTestId('game-stage')
              .and(winner.locator(`[data-painted-move-count="${result.move_count}"]`));
            const outcome=winner.getByTestId('finished-board-outcome');
            for(const {size,width,height} of finalViewports){
              await winner.setViewportSize({width,height});
              await expect(winner.getByTestId('finished-match')).toBeVisible();
              await expect(finalBoard).toBeVisible();
              await expect(outcome).toBeVisible();
              await expect(outcome).toHaveText(/You won/);
              await capture(winner,`final-board-${size}`);
            }
            await winner.setViewportSize(originalViewport);
          }
          played++;
        }
        await at(plus(now,10));
        const updated=await bracket();
        for(const pair of updated.rounds[day].pairs) expect(pair.winner).toBeTruthy();
        if(day<3){
          expect(new Date(updated.rounds[day+1].start).toISOString()).toBe(plus(start,86400));
          start=updated.rounds[day+1].start;
        }
      });
    }

    await test.step('Reconcile all wallets, movements, and completion notices',async()=>{
      expect(played).toBe(9);
      const completed=await bracket();
      expect(completed).toMatchObject({status:'awarded',winner_tokens:3000,runner_up_tokens:300});
      expect(completed.champion).not.toBe(completed.runner_up);
      const prizes=new Map([[completed.champion,3000],[completed.runner_up,300]]);
      const ledger=await read<Movement[]>('/__tournament/ledger');
      const changes=ledger.filter(entry=>!baseline.has(entry.id));
      const tournament=changes.filter(entry=>entry.reason.startsWith('tournament_'));
      expect(new Set(ledger.map(entry=>entry.id)).size).toBe(ledger.length);
      expect(tournament).toHaveLength(14);
      expect(tournament.every(entry=>entry.source.startsWith(edition+'/'))).toBeTruthy();
      for(const name of names){
        const uid=sessions.get(name)!['X-User-Id'];
        const entries=tournament.filter(entry=>entry.user_id===uid);
        expect(entries.filter(entry=>entry.reason==='tournament_entry').map(entry=>entry.amount))
          .toEqual(name===first?[-300,-300]:[-300]);
        expect(entries.filter(entry=>entry.reason==='tournament_refund').map(entry=>entry.amount))
          .toEqual(name===first?[300]:[]);
        expect(entries.filter(entry=>entry.reason==='tournament_prize').map(entry=>entry.amount))
          .toEqual(prizes.has(name)?[prizes.get(name)]:[]);
        const net=changes.filter(entry=>entry.user_id===uid).reduce((sum,entry)=>sum+entry.amount,0);
        expect(await wallet(name),name).toBe(originals.get(name)!+net);
      }
      await at(plus(now,10));
      expect(await read<Movement[]>('/__tournament/ledger')).toEqual(ledger);
      const winner=pageFor(completed.champion);
      await winner.goto('/portal');
      await selectDrawerItem(winner,'notifications');
      await expect(winner.getByRole('button').filter({hasText:/won .* tournament and received 3000 tokens/i}).first()).toBeVisible();
      const card=await open(completed.champion);
      await expect(card.getByText('Tournament complete · 10 entered',{exact:true})).toBeVisible();
      await capture(winner,'completed-bracket');
      await info.attach('tournament-summary',{contentType:'application/json',body:JSON.stringify({
        game:disc?'Four in a Row: Disc Drop':'Tic-tac-toe',entrants:10,rounds:4,matches:played,
        refunds:1,prizes:[3000,300],status:completed.status,
      },null,2)});
    });
  }finally{
    await Promise.all([...pages.values()].map(page=>page.context().close()));
  }
});
