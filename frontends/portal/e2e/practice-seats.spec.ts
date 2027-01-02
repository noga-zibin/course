import {capturePassAndPlaySetup,confirmPassAndPlay,showFully,selectDrawerItem,checkDrawer,ensureMatchMenuOpen,ensureMatchMenuClosed,ensureMatchDetailsOpen,ensureMatchDetailsClosed,createUser,loginAs,uniqueName,chooseComputerDifficulty} from './helpers';
import {test,expect,type Frame,type Page,type Request} from '@playwright/test';

const cloudByPage=new WeakMap<Page,Map<string,any>>();

test.beforeEach(async({baseURL,page,request})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Practice checks require a disposable loopback server.');
  const owner=await createUser(request,uniqueName('Practice owner'));
  await loginAs(page,owner);
  // These renderer/seat fixtures deliberately have no catalog records. Keep the
  // cloud transport explicit; real persistence is covered by cloud-single-player.
  // The practice packages aren't in the server catalog. Details read both
  // votes and rankings, and the end-of-match rating prompt reads votes again.
  await page.route(url=>/^\/games\/practice-(seat-fixture|batch|fixed|mixed|solo)\/(vote|leaderboard)$/.test(url.pathname),route=>{
    const [, ,game_id,resource]=new URL(route.request().url()).pathname.split('/');
    return route.fulfill({json:resource==='vote'
      ?{game_id,my_vote:null,my_comment:'',ratings:null,percent_up:null}
      :{game_id,placement_matches:5,entries:[],you:null}});
  });
  const cloud=new Map<string,any>();
  cloudByPage.set(page,cloud);
  await page.route('**/matches/single-player-sync',async route=>{
    const body=route.request().postDataJSON(),snapshot=body.match;
    const fields=['id','game_id','game_version','owner_user_id','match_kind','players','status','state','turn_of_player_indices','move_count','created_at','end_reason','outcome','last_move_player_index'];
    const saved={...Object.fromEntries(fields.filter(key=>key in snapshot).map(key=>[key,snapshot[key]])),
      updated_at:snapshot.created_at,cloud_revision:body.expected_revision+1,single_player_state:snapshot,
      invite_code:null,bet_per_player:0,max_loss:0,token_pot:0,token_payouts:null,rematch_match_id:null};
    cloud.set(snapshot.id,saved);await route.fulfill({json:saved});
  });
  await page.route(url=>/^\/matches\/local-[\w-]+$/.test(url.pathname),async route=>{
    const saved=cloud.get(new URL(route.request().url()).pathname.split('/').at(-1)!);
    if(saved&&route.request().method()==='GET')await route.fulfill({json:saved});else await route.continue();
  });
  await page.route(url=>['/matches','/v2/matches'].includes(url.pathname),async route=>{
    // Creation returns one acknowledged lobby, never the GET collection.
    if(route.request().method()==='POST'){
      const body=route.request().postDataJSON();
      const id=body.client_match_id,user=owner.canonical_user_id||owner.id,now=new Date().toISOString();
      const match={id,game_id:body.game_id,game_version:1,match_kind:body.match_kind,
        target_player_count:body.target_player_count,owner_user_id:user,invite_code:'abcd',
        players:[{id:user,user_id:user,name:owner.display_name,player_index:0,kind:'human',active:true}],
        created_at:now,updated_at:now,status:'waiting_for_players',state:null,turn_of_player_indices:null,
        move_count:0,bet_per_player:body.bet_per_player,token_pot:0,turn_seconds:body.turn_seconds};
      cloud.set(id,match);
      await page.route('**/matches/'+id,read=>read.fulfill({json:match}));
      await page.route('**/matches/'+id+'/previous-opponents',read=>read.fulfill({json:[]}));
      return route.fulfill({status:201,json:match});
    }
    if(route.request().method()!=='GET')return route.fallback();
    const url=new URL(route.request().url()),status=url.searchParams.get('status');
    const items=[...cloud.values()].filter(match=>!status||match.status===status)
      .map(({state,single_player_state,last_move_player_index,...summary})=>summary);
    return route.fulfill({json:url.pathname==='/matches'?items:{items,next_cursor:null}});
  });
});

// A private host fixture: one round in seat order, with a private viewer marker.
// This exercises the ordinary local controls, never a production game or audit.
const fixture={id:'practice-seat-fixture',version:1,name:'Practice seat fixture',description:'Local player-count and seat regression fixture.',allowed_player_counts:[2,4],renderer_type:'declarative',all_state_public:false,
  server_code:`const game={
    newMatch(ctx){return {state:{turn:0,winner:-1,done:false},turn:[ctx.players[0].id]};},
    applyMove(s,id,m,ctx){if(id!==ctx.players[s.turn].id||m.go!==true)throw new InvalidMove('Wrong player');s.turn++;s.done=s.turn===ctx.players.length;if(s.done)s.winner=ctx.players.length-1;return {state:s,turn:s.done?null:[ctx.players[s.turn].id]};},
    viewFor(s,id,ctx){return {...s,private_for:id,handoff_notice:s.turn?{key:'handoff_move',values:{turn:s.turn}}:null};},computerMove(){return {go:true};}
  };`,
  declarative_ui:{format:'buildplay-ui',version:1,viewport:{width:400,height:300},boards:[{id:'board',kind:'zone',x:0,y:0,width:400,height:300}],piece_types:{token:{shape:'circle',width:64,height:64}},strings:{handoff_move:'Finished turn {turn}.'},
    ui_code:`const gameUI={reduce(message){const m=message.type==='ui_event'?message.state_changed:message;const active=m.status==='ongoing'&&!m.replay&&m.acting_for_player_index!==null;return {scene:{labels:[{id:'viewer',x:20,y:30,text:'Your seat '+(m.my_player_index+1),font_size:20},{id:'step',x:20,y:98,text:'Painted move '+m.state.turn,font_size:16},{id:'private',x:20,y:65,text:'Hand belongs to '+m.state.private_for,font_size:m.state.private_for?.length>20?12:16}],controls:active?[{id:'advance',kind:'button',label:'Advance'}]:[]},...(message.type==='ui_event'&&active?{make_move:{go:true}}:{})};}};`}};

async function savedMatch(page:Page,id:string){
  return page.evaluate(matchId=>{
    const key=Object.keys(localStorage).find(key=>key.startsWith('buildplay.shared.v1.')&&key.endsWith('.'+localStorage.getItem('game-platform.current-account.v1')));
    return key?JSON.parse(localStorage.getItem(key)!).local[matchId]:null;
  },id);
}

async function reloadMatch(page:Page,id:string,move:number|'handoff'){
  // The outgoing page can still poll while reload is in flight. Only count
  // bootstrap and refresh reads started after the new document commits.
  const reads=new Set<Request>();
  let committed=false,completed=0;
  const onNavigation=(frame:Frame)=>{if(frame===page.mainFrame())committed=true;};
  const onRequest=(request:Request)=>{
    if(committed&&request.method()==='GET'&&new URL(request.url()).pathname===`/matches/${id}`)reads.add(request);
  };
  const restored=move==='handoff'?page.getByRole('button',{name:'I’m ready',exact:true})
    :page.getByText(`Painted move ${move}`,{exact:true});
  page.on('framenavigated',onNavigation);
  page.on('request',onRequest);
  try{
    await Promise.all([
      page.waitForEvent('requestfinished',async request=>{
        if(!reads.has(request)||!(await request.response())?.ok())return false;
        return ++completed===2;
      }),
      page.reload(),
    ]).then(async()=>{
      await expect(restored).toBeInViewport({ratio:1});
    });
  }finally{
    page.off('request',onRequest);
    page.off('framenavigated',onNavigation);
  }
  await ensureMatchMenuOpen(page);
  await checkDrawer(page,()=>expect(page.getByTestId('header-matches')).toHaveAttribute('aria-current','page'));
  await ensureMatchMenuClosed(page);
}

async function randomSeat(page:Page,value:number){
  // Only host selection is deterministic; sandboxed game randomness is intact.
  await page.addInitScript(value=>{if(window===window.top)Math.random=()=>value;},value);
}

test('an authored live match action fits in the menu without resizing the board',async({page},info)=>{
  await page.setViewportSize({width:320,height:600});
  const game={...fixture,allowed_player_counts:[2],match_display:{menu_action:'advance'},
    declarative_ui:{...fixture.declarative_ui,ui_code:fixture.declarative_ui.ui_code.replace(
      "controls:active?[{id:'advance',kind:'button',label:'Advance'}]:[]",
      "controls:[{id:'advance',kind:'button',label:'Advance'}]",
    )}};
  await page.route(url=>/^\/games\/practice-seat-fixture(?:\/versions\/1)?$/.test(url.pathname),route=>route.fulfill({json:game}));
  const heading=page.getByRole('heading',{name:game.name,exact:true});
  await page.goto('/portal#game=practice-seat-fixture').then(()=>expect(heading).toBeInViewport({ratio:1}));
  const start=page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true});
  await expect(start).toBeEnabled();
  await page.screenshot({path:info.outputPath('live-match-action-details.png')});
  await showFully(start);
  await start.click();
  await capturePassAndPlaySetup(page,info.outputPath('live-match-action-setup.png'));
  await confirmPassAndPlay(page);
  const ready=page.getByRole('button',{name:'I’m ready',exact:true});
  const action=page.getByTestId('match-game-action');
  const stage=page.getByTestId('game-stage');
  const boardAction=stage.getByRole('button',{name:'Advance',exact:true});
  await expect(ready).toBeVisible();
  await ensureMatchMenuOpen(page);
  await expect(action).toHaveCount(0);
  await page.screenshot({path:info.outputPath('handoff-match-menu.png')});
  await ensureMatchMenuClosed(page);
  await ready.click();
  await expect(stage.getByText('Painted move 0',{exact:true})).toBeVisible();
  await expect(boardAction).toHaveCount(0);
  const bounds=await stage.locator('svg').first().boundingBox();
  await ensureMatchMenuOpen(page);
  await expect(action).toHaveAccessibleName('Advance');
  await expect(action).toBeInViewport({ratio:1});
  expect((await action.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  expect(await stage.locator('svg').first().boundingBox()).toEqual(bounds);
  await page.screenshot({path:info.outputPath('live-match-menu-action.png')});
  await ensureMatchMenuClosed(page);

  const focus=page.getByTestId('match-focus-button');
  await focus.click();
  await expect(boardAction).toBeEnabled();
  await expect(boardAction).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('focused-match-action.png')});
  await focus.click();
  await expect(boardAction).toHaveCount(0);
  await ensureMatchMenuOpen(page);
  // The menu closes before the private turn finishes. Capture the actual handoff.
  await action.click().then(()=>expect(ready).toBeInViewport({ratio:1}));
  await expect(page.getByText('Player 2 should hold the device',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('live-match-action-handoff.png')});
  await ensureMatchMenuOpen(page);
  await expect(action).toHaveCount(0);
  await ensureMatchMenuClosed(page);
  await ready.click();
  await expect(stage.getByText('Painted move 1',{exact:true})).toBeVisible();
  await expect(stage.getByText('Your seat 2',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('live-match-second-seat.png')});
  await page.getByRole('button',{name:'Previous move',exact:true}).click();
  await expect(page.getByTestId('history-status')).toHaveText('Move 0 of 1');
  await expect(stage.getByText('Painted move 0',{exact:true})).toBeVisible();
  await expect(stage.getByText('Your seat 1',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('replay-match-first-seat.png')});
  await ensureMatchMenuOpen(page);
  await expect(action).toHaveCount(0);
  await expect(boardAction).toHaveCount(0);
  await page.screenshot({path:info.outputPath('replay-match-menu.png')});
});

test('a fixed focus board keeps its exact fit when a match menu action becomes available',async({page},info)=>{
  await page.setViewportSize({width:844,height:390});
  const game={...fixture,allowed_player_counts:[2],all_state_public:true,
    match_display:{fixed_frame:true,compact_landscape:true,landscape_max_aspect:3,menu_action:'advance'},
    declarative_ui:{...fixture.declarative_ui,ui_code:fixture.declarative_ui.ui_code
      // This fixed frame fills the screen underneath the floating focus controls.
      .replace("id:'viewer',x:20","id:'viewer',x:50")
      .replace('scene:{labels:',"scene:{pieces:[{id:'opening_token',type:'token',board:'board',position:{x:200,y:150},aria_label:'Opening token',actions:m.state.turn===0?['tap']:[]}],labels:")
      .replace("controls:active?[{id:'advance',kind:'button',label:'Advance'}]:[]",
        "controls:active&&m.state.turn===1?[{id:'advance',kind:'button',label:'Advance'}]:[]")}};
  await page.route(url=>/^\/games\/practice-seat-fixture(?:\/versions\/1)?$/.test(url.pathname),route=>route.fulfill({json:game}));
  const heading=page.getByRole('heading',{name:game.name,exact:true});
  await page.goto('/portal#game=practice-seat-fixture').then(()=>expect(heading).toBeInViewport({ratio:1}));
  const start=page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true});
  await expect(start).toBeEnabled();
  await page.screenshot({path:info.outputPath('landscape-game-details.png')});
  await showFully(start);
  await start.click();
  const setup=page.getByRole('dialog',{name:'Pass and play',exact:true});
  await expect(setup.getByRole('textbox',{name:'Player 1',exact:true})).toBeInViewport({ratio:1});
  await expect(setup.getByRole('textbox',{name:'Player 2',exact:true})).toBeFocused();
  await expect(setup.getByRole('button',{name:'Start match',exact:true})).toBeInViewport({ratio:1});
  await expect(setup.getByRole('button',{name:'Cancel',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('landscape-pass-and-play-players.png')});
  await capturePassAndPlaySetup(page,info.outputPath('landscape-pass-and-play-setup.png'));
  await confirmPassAndPlay(page);
  const stage=page.getByTestId('game-stage');
  const token=stage.getByRole('button',{name:'Opening token: Select',exact:true});
  await expect(token).toBeEnabled();
  const focus=page.getByTestId('match-focus-button');
  await focus.click();
  await expect(focus).toHaveAccessibleName('Exit full screen');
  await expect(token).toBeInViewport({ratio:1});
  const canvas=stage.locator('svg').first();
  const bounds=await canvas.boundingBox();
  const viewBox=await canvas.getAttribute('viewBox');
  const controls=page.locator('[data-match-controls="focused"]');
  const expectSeatClear=async(seat:number)=>{
    const label=stage.getByText(`Your seat ${seat}`,{exact:true});
    await expect(label).toBeInViewport({ratio:1});
    const bar=await controls.boundingBox();
    expect((await label.boundingBox())!.x).toBeGreaterThan(bar!.x+bar!.width);
  };
  await expectSeatClear(1);
  await page.screenshot({path:info.outputPath('fixed-board-opening.png')});
  await token.click().then(()=>expect(stage.getByText('Painted move 1',{exact:true})).toBeVisible());
  await expect(stage.getByRole('button',{name:'Advance',exact:true})).toHaveCount(0);
  expect(await canvas.boundingBox()).toEqual(bounds);
  expect(await canvas.getAttribute('viewBox')).toBe(viewBox);
  await expectSeatClear(2);
  await page.screenshot({path:info.outputPath('fixed-board-after-move.png')});

  await focus.click();
  await ensureMatchMenuOpen(page);
  const action=page.getByTestId('match-game-action');
  await expect(action).toHaveAccessibleName('Advance');
  await expect(action).toBeInViewport({ratio:1});
  await expect(stage.getByText('Painted move 1',{exact:true})).toBeAttached();
  await page.screenshot({path:info.outputPath('fixed-board-menu-action.png')});
  // The vote row reduces the available height after the last move. Wait for
  // the landscape aspect limit to be applied before the first finish capture.
  await action.click().then(async()=>{
    await page.getByTestId('game-vote-card').waitFor();
    await expect.poll(async()=>{
      const frame=await stage.boundingBox(),svg=await canvas.boundingBox();
      if(!frame||!svg||frame.height<=0)return false;
      const width=Math.min(frame.width,frame.height*game.match_display.landscape_max_aspect);
      return Math.abs(svg.width-width)<1&&Math.abs(svg.height-frame.height)<1;
    }).toBe(true);
  });
  await expect(page.getByTestId('finished-match')).toBeVisible();
  await expect(stage.getByText('Painted move 2',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByTestId('finished-board-outcome')).toHaveText('Winner: Player 2');
  await expect(page.getByRole('button',{name:'Play again',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('fixed-board-menu-action-finish.png')});
});

test('a rejected local move shows feedback without filing a game report',async({page},info)=>{
  let reports=0;
  await page.route('**/bug-reports',route=>{
    if(route.request().method()==='POST')reports++;
    return route.fulfill({status:201,json:{id:'practice-error-fixture'}});
  });
  await page.route(url=>/^\/games\/practice-seat-fixture(?:\/versions\/1)?$/.test(url.pathname),route=>
    route.fulfill({json:{...fixture,declarative_ui:{...fixture.declarative_ui,
      ui_code:fixture.declarative_ui.ui_code.replace('make_move:{go:true}','make_move:{go:false}'),
    }}}));
  await randomSeat(page,0);
  await page.goto('/portal#game=practice-seat-fixture').then(()=>page.getByTestId('play-computer').waitFor());
  await page.getByTestId('play-computer').getByRole('button',{name:'Play against the computer',exact:true}).click();
  await chooseComputerDifficulty(page);
  const stage=page.getByTestId('game-stage');
  const advance=stage.getByRole('button',{name:'Advance',exact:true});
  await expect(advance).toBeEnabled();
  await expect(advance).toBeInViewport({ratio:1});
  await expect(stage.getByText('Painted move 0',{exact:true})).toBeInViewport({ratio:1});
  await expect(stage.getByText('Wrong player',{exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('before-rejected-local-move.png')});
  await advance.click();
  await expect(stage.getByText('Wrong player',{exact:true})).toBeVisible();
  await expect(page.getByText('Wrong player',{exact:true})).toHaveCount(1);
  await expect(advance).toBeEnabled();
  await expect(stage.getByText('Painted move 0',{exact:true})).toBeInViewport({ratio:1});
  await expect(stage.getByText('Wrong player',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('rejected-local-move.png')});
  await expect.poll(()=>reports).toBe(0);
});

test('game details show a shared player count and align play actions',async({page,request:api},info)=>{
  await page.setViewportSize({width:1440,height:900});
  await page.route(url=>/^\/games\/practice-seat-fixture(?:\/versions\/1)?$/.test(url.pathname),route=>route.fulfill({json:{...fixture,allowed_player_counts:[4,2]}}));
  await page.goto('/portal#game=practice-seat-fixture').then(()=>page.getByTestId('play-computer').waitFor());
  const cards=page.locator('[data-testid="play-computer"], [data-testid="play-online"], [data-testid="play-pass"]');
  const fourPlayers=page.getByRole('button',{name:'Players: 4',exact:true});
  const twoPlayers=page.getByRole('button',{name:'Players: 2',exact:true});
  await expect(twoPlayers).toHaveAttribute('aria-pressed','true');
  await expect(page.getByRole('button',{name:/^Players: /})).toHaveText(['2','4']);
  await expect(cards).toHaveCount(3);
  expect(await fourPlayers.evaluate(button=>Boolean(button.compareDocumentPosition(document.querySelector('[data-testid="play-computer"]')!)&Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
  // Only the selected chip changes before opening the multiplayer dialog.
  await expect(fourPlayers).toHaveAttribute('aria-pressed','false');
  await expect(twoPlayers).toBeInViewport({ratio:1});
  await expect(fourPlayers).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('shared-count-two.png')});
  await fourPlayers.click();
  await expect(fourPlayers).toHaveAttribute('aria-pressed','true');
  await expect(twoPlayers).toHaveAttribute('aria-pressed','false');
  await page.screenshot({path:info.outputPath('shared-count-four.png')});
  expect(await cards.evaluateAll(nodes=>nodes.map(node=>node.getAttribute('data-testid')))).toEqual(['play-computer','play-online','play-pass']);
  for(const [id,title] of [['play-computer','Play against the computer'],['play-online','Play with friends'],['play-pass','Pass and play']]){
    await expect(page.getByTestId(id).getByRole('heading',{name:title,exact:true})).toBeVisible();
    await expect(page.getByTestId(id).getByRole('button',{name:id==='play-online'?'Invite your friends to play':title,exact:true})).toBeVisible();
  }
  await expect.poll(async()=>{
    const bottoms=await cards.getByRole('button').evaluateAll(buttons=>buttons.map(button=>button.getBoundingClientRect().bottom));
    return Math.max(...bottoms)-Math.min(...bottoms);
  }).toBeLessThanOrEqual(1);
  await showFully(page.getByTestId('game-leaderboard'));
  await page.screenshot({path:info.outputPath('shared-count-game-leaderboard.png')});
  await page.getByTestId('play-online').getByRole('button',{name:'Invite your friends to play',exact:true}).click();
  const multiplayer=page.getByRole('dialog',{name:'Multiplayer',exact:true});
  await expect(multiplayer.getByRole('button',{name:/^Players: /})).toHaveCount(0);
  await expect(multiplayer.getByRole('button',{name:/^Time per move: /})).toHaveCount(0);
  await expect(multiplayer.getByRole('button',{name:'Create invite',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('shared-count-multiplayer-summary.png')});
  await multiplayer.getByRole('button',{name:'Match options',exact:true}).click();
  await expect(multiplayer.getByRole('button',{name:/^(?:Entry per player|Tokens per person): /}).first()).toBeVisible();
  await expect(multiplayer.getByRole('button',{name:/^Time per move: /}).first()).toBeVisible();
  const invite=multiplayer.getByRole('button',{name:'Create invite',exact:true});
  await expect(invite).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('shared-count-multiplayer-options.png')});
  const request=page.waitForRequest(request=>request.method()==='POST'&&new URL(request.url()).pathname==='/matches');
  await invite.click()
    .then(()=>expect(page.getByTestId('match-code')).toHaveText('abcd'));
  expect((await request).postDataJSON()).toMatchObject({game_id:fixture.id,match_kind:'multiplayer',target_player_count:4});
  await expect(page.getByTestId('match-details')).toContainText('0 moves · 1 player · Multiplayer');
  await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeInViewport({ratio:1});
  const seats=page.getByText(/^1 of 4 seats filled/);
  await expect(page.getByText('This game needs 2, 4 players.',{exact:true})).toBeVisible();
  await seats.scrollIntoViewIfNeeded();
  await expect(seats).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('shared-count-four-seat-lobby.png')});
  await page.setViewportSize({width:390,height:844});
  await expect(seats).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('shared-count-four-seat-phone-lobby.png')});

  // Swap the numbered names across seats. Player 3 opens from seat one
  // while the host, Player 1, waits in seat three.
  const id=(await request).postDataJSON().client_match_id;
  const table=cloudByPage.get(page)!.get(id);
  const host={...table.players[0],name:'Player 1',player_index:2};
  const players=[];
  for(let index=0;index<4;index++){
    if(index===2){players.push(host);continue;}
    const name=index===0?'Player 3':`Player ${index+1}`;
    const user=await createUser(api,name);
    players.push({id:user.id,user_id:user.id,name,player_index:index,kind:'human',active:true});
  }
  Object.assign(table,{status:'ongoing',players,turn_of_player_indices:[0],
    state:{turn:0,winner:-1,done:false,private_for:host.id}});
  await page.goto(`/portal#match=${id}`).then(()=>expect(page.getByText('Your seat 3',{exact:true})).toBeVisible());
  await expect(page.getByText(`Hand belongs to ${host.id}`,{exact:true})).toBeInViewport({ratio:1});
  const status=page.getByTestId('history-status');
  await expect(status).toHaveText('Waiting for Player 3 (Seat 1) · You (Seat 3)');
  await expect(status).toBeInViewport({ratio:1});
  await expect.poll(()=>status.evaluate(node=>node.scrollHeight<=node.clientHeight+1&&node.scrollWidth<=node.clientWidth+1)).toBe(true);
  const waiting='shared-count-waiting-seat.png';
  await info.attach(waiting,{body:await page.screenshot({path:info.outputPath(waiting)}),contentType:'image/png'});
  await ensureMatchDetailsOpen(page);
  const details=page.getByTestId('match-details');
  await expect(details.getByText('Seat 1',{exact:true})).toBeVisible();
  await expect(details.getByText('Seat 3',{exact:true})).toBeVisible();
  await expect(details.getByText('Seat 2',{exact:true})).toHaveCount(0);
  await info.attach('shared-count-roster.png',{body:await page.screenshot(),contentType:'image/png'});
  await ensureMatchDetailsClosed(page);

  const initial=table.state;
  await page.route(url=>url.pathname===`/v2/matches/${id}/history`||url.pathname===`/matches/${id}/moves`,route=>{
    const items=[{move_number:1,player_index:0,new_state:table.state,next_turn_player_indices:null}];
    return route.fulfill({json:route.request().url().includes('/v2/')?
      {items,total:1,initial_state:initial,initial_turn_player_indices:[0]}:items});
  });
  Object.assign(table,{status:'over',end_reason:'finished',outcome:{kind:'win',winner_indices:[0]},
    turn_of_player_indices:null,move_count:1,last_move_player_index:0,
    state:{turn:1,winner:0,done:true,private_for:host.id}});
  // Opening by ID replaces the URL with the public invite route. This
  // finished table is readable by its host but no longer accepts new seats.
  await page.route(url=>url.pathname===`/invites/${table.invite_code}`,route=>
    route.fulfill({json:{token:table.invite_code,match:table,usable:false}}));
  // The result banner can mount while the reloaded board is still a spinner.
  await page.reload().then(()=>expect(page.getByText('Painted move 1',{exact:true})).toBeInViewport({ratio:1}))
    .then(()=>expect(page.getByTestId('finished-board-actions').getByRole('button',{name:'Share match',exact:true})).toBeInViewport({ratio:1}));
  await expect(page.getByTestId('finished-board-outcome')).toHaveText('You lost · Player 3 (Seat 1) won');
  await expect(page.getByText(`Hand belongs to ${host.id}`,{exact:true})).toBeInViewport({ratio:1});
  await info.attach('shared-count-outcome.png',{body:await page.screenshot(),contentType:'image/png'});
});

test('phone game details keep the rules and all play modes reachable',async({page},info)=>{
  await page.setViewportSize({width:390,height:844});
  await page.route(url=>/^\/games\/practice-seat-fixture(?:\/versions\/1)?$/.test(url.pathname),route=>route.fulfill({json:{...fixture,game_logic_rules:'Advance once on your turn.'}}));
  await page.goto('/portal#game=practice-seat-fixture').then(()=>page.getByTestId('play-computer').waitFor());
  const rules=page.getByTestId('game-detail-rules');
  const computer=page.getByTestId('play-computer');
  const multiplayer=page.getByTestId('play-online');
  await expect(rules).toBeInViewport();
  await rules.click();
  const instructions=page.getByTestId('game-instructions');
  await expect(instructions).toHaveText('Advance once on your turn.');
  await expect(instructions).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('phone-game-rules.png')});
  await rules.click();
  const computerBounds=await computer.boundingBox();
  const onlineBounds=await multiplayer.boundingBox();
  expect(computerBounds!.height).toBeLessThan(300);
  expect(onlineBounds!.y).toBeGreaterThanOrEqual(computerBounds!.y+computerBounds!.height);
  await page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true}).scrollIntoViewIfNeeded();
  await expect(page.getByTestId('play-pass')).toBeInViewport();
  const computerAction=computer.getByRole('button');
  const inviteAction=multiplayer.getByRole('button');
  await showFully(inviteAction);
  await expect(computerAction).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('phone-game-computer-and-multiplayer.png')});
  for(const mode of ['computer','online','pass','random','community']){
    const action=page.getByTestId('play-'+mode).getByRole('button');
    await action.scrollIntoViewIfNeeded();
    await expect(action).toBeInViewport({ratio:1});
  }
  const leaderboard=page.getByTestId('game-leaderboard');
  await showFully(leaderboard);
  await expect(page.getByTestId('play-community').getByRole('button')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('phone-game-community-and-leaderboard.png')});
});

test('clicking a scene action submits edits made in browser text fields',async({page},info)=>{
  const game={
    ...fixture,
    server_code:fixture.server_code.replace('m.go!==true','m.first!=="alpha"||m.second!=="beta"'),
    declarative_ui:{...fixture.declarative_ui,ui_code:`const gameUI={reduce(message,localState){
      const active=message.type==='ui_event';
      const event=active?message.event:null;
      const answers=localState||{};
      if(event?.type==='change')answers[event.id]=event.value;
      return {
        scene:{controls:[
          {id:'first',kind:'text',label:'First answer',value:answers.first||''},
          {id:'second',kind:'text',label:'Second answer',value:answers.second||''},
          {id:'submit',kind:'button',label:'Send answers'}
        ]},
        local_state:answers,
        ...(event?.id==='submit'?{make_move:{...answers}}:{})
      };
    }};`},
  };
  await page.route(url=>/^\/games\/practice-seat-fixture(?:\/versions\/1)?$/.test(url.pathname),route=>route.fulfill({json:game}));
  await page.goto('/portal#game=practice-seat-fixture').then(()=>page.getByTestId('play-pass').waitFor());
  const pass=page.getByTestId('play-pass').getByRole('button');
  await showFully(page.getByTestId('game-leaderboard'));
  await page.screenshot({path:info.outputPath('scene-input-game-leaderboard.png')});
  await showFully(pass);
  await pass.click();
  await capturePassAndPlaySetup(page,info.outputPath('scene-input-pass-setup.png'));
  await confirmPassAndPlay(page);
  await expect(page).toHaveURL(/#match=local-/);
  const id=new URLSearchParams(new URL(page.url()).hash.slice(1)).get('match')!;
  const ready=page.getByRole('button',{name:'I’m ready',exact:true});
  await expect(ready).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('scene-input-opening-handoff.png')});
  await ready.click();
  for(const [name,value] of [['First answer','alpha'],['Second answer','beta']] as const){
    const input=page.getByRole('textbox',{name});
    await input.fill(value);
    await expect(input).toBeFocused();
    await expect(input).toBeInViewport({ratio:1});
    await expect.poll(()=>input.evaluate(node=>{
      const box=node.getBoundingClientRect(),style=getComputedStyle(node);
      const ring=Math.max(2,parseFloat(style.outlineWidth)+parseFloat(style.outlineOffset));
      return box.left>=ring&&box.right+ring<=innerWidth;
    })).toBe(true);
  }
  const send=page.getByRole('button',{name:'Send answers'});
  await expect(send).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('scene-input-filled.png')});
  const handoff=page.getByRole('heading',{name:'Player 2 should hold the device',exact:true});
  await send.click()
    .then(()=>expect.poll(async()=> (await savedMatch(page,id))?.move_count).toBe(1))
    .then(()=>expect(handoff).toBeInViewport({ratio:1}));
  await expect(ready).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('scene-input-next-player-handoff.png')});
  await selectDrawerItem(page,'matches');
  await expect(page).toHaveURL(/#matches$/);
  const card=page.getByTestId(`match-card-${id}`);
  await card.scrollIntoViewIfNeeded();
  await expect(card).toBeInViewport({ratio:1});
  await expect(card.getByRole('button',{name:'Open match',exact:true})).toBeInViewport({ratio:1});
  await expect(card.getByText('Saved in the cloud',{exact:true})).toBeInViewport({ratio:1});
  expect((await savedMatch(page,id))?.move_count).toBe(1);
});

test('fixed-count and solo games skip the selector and mixed games default above one',async({page},info)=>{
  const invite=page.getByTestId('play-online').getByRole('button',{name:'Invite your friends to play',exact:true});
  const countsByGame:Record<string,number[]>={'practice-fixed':[2],'practice-mixed':[1,4,3],'practice-solo':[1]};
  await page.route(url=>/^\/games\/practice-(?:fixed|mixed|solo)(?:\/versions\/1)?$/.test(url.pathname),route=>{
    const id=new URL(route.request().url()).pathname.split('/')[2];
    return route.fulfill({json:{...fixture,id,allowed_player_counts:countsByGame[id]}});
  });
  await page.goto('/portal#game=practice-fixed').then(()=>page.getByTestId('play-computer').waitFor());
  await expect(page.getByTestId('play-computer')).toBeVisible();await expect(page.getByTestId('play-pass')).toBeVisible();
  await expect(page.getByRole('button',{name:/^Players: /})).toHaveCount(0);
  const leaderboard=page.getByTestId('game-leaderboard');
  await showFully(leaderboard);
  await page.screenshot({path:info.outputPath('fixed-count-game-leaderboard.png')});
  await page.goto('/portal#game=practice-mixed').then(()=>page.getByRole('button',{name:'Players: 3',exact:true}).waitFor());
  await expect(page.getByRole('button',{name:/^Players: /})).toHaveText(['1','3','4']);
  await expect(page.getByRole('button',{name:'Players: 3',exact:true})).toHaveAttribute('aria-pressed','true');
  await page.getByRole('button',{name:'Players: 1',exact:true}).click();
  await expect(page.getByRole('button',{name:'Start game',exact:true})).toBeVisible();
  await expect(page.getByTestId('play-computer')).toHaveCount(0);
  await expect(invite).toBeDisabled();
  await page.getByRole('button',{name:'Players: 4',exact:true}).click();
  await expect(page.getByTestId('play-computer')).toBeVisible();
  await expect(invite).toBeEnabled();
  await page.goto('/portal#game=practice-solo').then(()=>page.getByRole('button',{name:'Start game',exact:true}).waitFor());
  await expect(page.getByTestId('play-computer')).toHaveCount(0);
  await expect(invite).toBeDisabled();
  await expect(page.getByRole('button',{name:/^Players: /})).toHaveCount(0);
  const local=page.getByTestId('play-pass');
  await expect(local.getByRole('heading',{name:'Single player',exact:true})).toBeVisible();
  await showFully(leaderboard);
  await page.screenshot({path:info.outputPath('solo-game-leaderboard.png')});
  const advance=page.getByRole('button',{name:'Advance',exact:true});
  await local.getByRole('button',{name:'Start game',exact:true}).click()
    .then(()=>expect(advance).toBeEnabled())
    .then(()=>expect(page.getByText('Your seat 1',{exact:true})).toBeVisible());
  await expect(advance).toBeInViewport({ratio:1});
  await expect(page.getByText('Your seat 1',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('solo-game-ready-board.png')});
});

test('computer batch playback keeps the full host queue outside the twelve-entry reducer history',async({page,isMobile},info)=>{
  const batch={...fixture,id:'practice-batch',match_display:{pending_turn_label:{game_version:fixture.version,label_id:'turn'}},server_code:`const game={
    newMatch(ctx){return {state:{n:0,seat:0,left:0},turn:[ctx.players[0].id]};},
    applyMove(s,id,m,ctx){if(id!==ctx.players[s.seat].id||m.go!==true)throw new InvalidMove('Wrong player');s.n++;s.left--;if(s.seat===0||s.left===0){s.seat=(s.seat+1)%ctx.players.length;s.left=4;}return {state:s,turn:[ctx.players[s.seat].id]};},
    viewFor(s,id){return {...s,private_for:id};},computerMove(){return {go:true};}
  };`,declarative_ui:{...fixture.declarative_ui,motion:{move_ms:120},ui_code:`const gameUI={reduce(message){const m=message.type==='ui_event'?message.state_changed:message;
    if(m.status==='ongoing'&&(m.turn_of_player_index!==m.view.seat||m.turn_of_player_indices.length!==1||m.turn_of_player_indices[0]!==m.view.seat))throw new Error('Wrong turn for the painted board');
    if(m.presentation_history.some(frame=>'turn_of_player_indices' in frame||'opening' in frame))throw new Error('Host queue metadata entered reducer history');
    return {scene:{pieces:[{id:'token',type:'token',board:'board',position:{x:40+(m.view.n%8)*40,y:180},aria_label:'Batch token',actions:[]}],labels:[{id:'step',x:10,y:30,text:'Accepted step '+m.view.n},{id:'history',x:10,y:65,text:'Reducer history '+m.presentation_history.length},{id:'turn',x:10,y:100,text:'Turn prompt'}],controls:m.acting_for_player_index===0?[{id:'advance',kind:'button',label:'Advance'}]:[]},...(message.type==='ui_event'?{make_move:{go:true}}:{})};}};`}};
  await page.emulateMedia({reducedMotion:'no-preference'});
  if(isMobile)await page.setViewportSize({width:390,height:844});
  await randomSeat(page,0);
  await page.route(url=>/^\/games\/practice-batch(?:\/versions\/1)?$/.test(url.pathname),route=>route.fulfill({json:batch}));
  await page.clock.install();
  await page.goto('/portal#game=practice-batch').then(()=>page.getByTestId('play-computer').waitFor());
  await page.getByRole('button',{name:'Players: 4',exact:true}).click();
  await page.getByTestId('play-computer').getByRole('button',{name:'Play against the computer',exact:true}).click();
  const difficulty=page.getByRole('dialog',{name:'Computer difficulty',exact:true});
  for(const name of ['Easy','Medium','Hard']){
    await expect(difficulty.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('batch-computer-difficulty.png')});
  await chooseComputerDifficulty(page);
  await expect(page.getByText('Accepted step 0',{exact:true})).toBeInViewport({ratio:1});
  const advance=page.getByRole('button',{name:'Advance',exact:true});
  await expect(advance).toBeEnabled();
  await expect(advance).toBeInViewport({ratio:1});
  const turnPrompt=page.getByText('Turn prompt',{exact:true});
  await expect(turnPrompt).toBeVisible();
  const token=page.getByRole('img',{name:'Batch token',exact:true});
  await expect(token).toBeInViewport({ratio:1});
  const promptBox=(await turnPrompt.boundingBox())!;
  expect((await token.boundingBox())!.y).toBeGreaterThan(promptBox.y+promptBox.height);
  await page.screenshot({path:info.outputPath('batch-opening-board.png')});
  await page.clock.pauseAt(new Date(Date.now()+1000));
  await page.evaluate(()=>{
    (window as any).__batchPaint=[];
    new MutationObserver(()=>{const labels=[...document.querySelectorAll('[data-testid="game-stage"] svg text')];const n=Number(labels.find(node=>node.textContent?.startsWith('Accepted step '))?.textContent?.slice(14)),history=Number(labels.find(node=>node.textContent?.startsWith('Reducer history '))?.textContent?.slice(16)),seen=(window as any).__batchPaint;if(Number.isInteger(n)&&n!==seen.at(-1)?.n)seen.push({n,history});}).observe(document.body,{subtree:true,childList:true,characterData:true});
  });
  await advance.click();
  // A computer turn spans four accepted boards. Hold the first computer
  // board for inspection even when capturing the preceding click is slow.
  const firstComputer=page.getByText('Accepted step 2',{exact:true});
  await expect.poll(async()=>{
    await page.clock.runFor(16);
    return firstComputer.isVisible();
  },{intervals:[10]}).toBe(true);
  await page.clock.runFor(48);
  await expect(firstComputer).toBeInViewport({ratio:1});
  await expect(page.getByTestId('history-status')).toHaveText(/Current turn · Computer 2/);
  await expect(page.getByTestId('history-hint')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('batch-first-computer.png')});
  // The computer's last move is visible before the human can act again.
  const finalBoard=page.getByText('Accepted step 13',{exact:true});
  await expect.poll(async()=>{
    await page.clock.runFor(16);
    return finalBoard.isVisible();
  },{intervals:[10],timeout:20000}).toBe(true);
  await expect(advance).toBeDisabled();
  const pending=page.getByTestId('board-input-pending');
  await expect(page.getByTestId('history-status')).toHaveCount(0);
  await expect(pending).toHaveAccessibleName('Preparing turn…');
  await expect(pending).toHaveText('Preparing turn…');
  await expect(pending).toBeInViewport({ratio:1});
  await expect(finalBoard).toBeInViewport({ratio:1});
  await expect(turnPrompt).toHaveCount(0);
  const position=await advance.boundingBox();
  if(!position)throw new Error('Expected the pending action to retain its touch target');
  await page.mouse.click(position.x+position.width/2,position.y+position.height/2);
  await expect(finalBoard).toBeVisible();
  // Direct screenshot attachments keep each turn in both the hosted report
  // and the website gallery, which identifies checkpoints by source line.
  await info.attach('Docked turn pending',{
    body:await page.screenshot({path:info.outputPath('batch-human-board-pending.png')}),contentType:'image/png',
  });
  const focus=page.getByTestId('match-focus-button');
  await focus.focus();
  await page.keyboard.press('Enter');
  const fullscreen=page.locator('[data-match-controls="focused"]');
  const fullscreenPending=fullscreen.getByTestId('board-input-pending');
  await expect(fullscreenPending).toHaveAccessibleName('Preparing turn…');
  await expect(page.getByRole('progressbar',{name:'Preparing turn…'})).toHaveCount(1);
  await expect(fullscreenPending).toHaveText('Preparing turn…');
  await expect(fullscreenPending).toBeInViewport({ratio:1});
  await expect(fullscreenPending).toHaveCSS('pointer-events','none');
  await expect(turnPrompt).toHaveCount(0);
  await expect(finalBoard).toBeVisible();
  await expect(advance).toBeDisabled();
  const fullscreenButtons=await fullscreen.boundingBox();
  const fullscreenAction=await advance.boundingBox();
  const statusBox=(await fullscreenPending.boundingBox())!;
  expect(fullscreenAction).not.toBeNull();
  expect(statusBox.x+statusBox.width<=fullscreenAction!.x ||
    statusBox.x>=fullscreenAction!.x+fullscreenAction!.width ||
    statusBox.y+statusBox.height<=fullscreenAction!.y ||
    statusBox.y>=fullscreenAction!.y+fullscreenAction!.height).toBe(true);
  await info.attach('Focused turn pending',{
    body:await page.screenshot({path:info.outputPath('batch-fullscreen-board-pending.png')}),contentType:'image/png',
  });
  await page.clock.resume();
  // Every accepted frame includes the package's settle/turn pause, so the
  // complete ordered batch can outlast the usual five-second UI assertion.
  await expect(advance).toBeEnabled({timeout:20000});
  await expect(pending).toHaveCount(0);
  await expect(turnPrompt).toBeVisible();
  expect(await fullscreen.boundingBox()).toEqual(fullscreenButtons);
  expect(await advance.boundingBox()).toEqual(fullscreenAction);
  await expect(finalBoard).toBeInViewport({ratio:1});
  await info.attach('Focused turn ready',{
    body:await page.screenshot({path:info.outputPath('batch-fullscreen-queue-complete.png')}),contentType:'image/png',
  });
  await focus.click();
  await expect(page.getByTestId('history-status')).toHaveText(/Current turn ·/);
  await expect(page.getByText('Reducer history 12',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByTestId('history-hint')).toBeEnabled();
  // At phone size the final board can look like step zero in a layout sample.
  await expect(page.getByText('Accepted step 13',{exact:true})).toBeInViewport({ratio:1});
  await expect(advance).toBeInViewport({ratio:1});
  await info.attach('Docked turn ready',{
    body:await page.screenshot({path:info.outputPath('batch-queue-complete.png')}),contentType:'image/png',
  });
  const frames=await page.evaluate(()=>(window as any).__batchPaint as {n:number;history:number}[]);
  expect(frames.filter(frame=>frame.n>=2).map(frame=>frame.n)).toEqual(Array.from({length:12},(_,i)=>i+2));
  expect(frames.every(frame=>frame.history<=12)).toBe(true);
  const id=new URLSearchParams(new URL(page.url()).hash.slice(1)).get('match')!;
  expect((await savedMatch(page,id)).moves).toHaveLength(13);
  await ensureMatchDetailsOpen(page);
  const resign=page.getByRole('button',{name:'Resign',exact:true});
  await expect(page.getByRole('button',{name:'Delete',exact:true})).toHaveCount(0);
  const lastComputer=page.getByTestId('match-details').getByText(/Computer 4$/);
  await showFully(lastComputer);
  await showFully(resign);
  const confirm=page.getByRole('dialog',{name:'Resign this match?'}).getByRole('button',{name:'Resign',exact:true});
  await resign.click().then(()=>expect(confirm).toBeInViewport({ratio:1}));
  await page.screenshot({path:info.outputPath('batch-resign-confirmation.png')});
  await confirm.click();
  await expect.poll(()=>savedMatch(page,id)).toMatchObject({status:'over',outcome:{kind:'loss'},turn_of_player_indices:null,move_count:13});
  const outcome=page.getByTestId('match-outcome');
  await outcome.scrollIntoViewIfNeeded();
  await expect(outcome).toHaveText('You lost');
  await expect(outcome).toBeInViewport({ratio:1});
  await showFully(lastComputer);
  // The final roster can look like the in-progress roster at layout scale.
  await expect(outcome).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('batch-resigned-roster.png')});
});

test('pass-and-play replay keeps each private hand attributed to its frame viewer after reload',async({page,isMobile},info)=>{
  await page.route(url=>/^\/games\/practice-seat-fixture(?:\/versions\/1)?$/.test(url.pathname),route=>route.fulfill({json:fixture}));
  await page.goto('/portal#game=practice-seat-fixture').then(()=>page.getByTestId('play-computer').waitFor());
  await page.getByRole('button',{name:'Players: 4',exact:true}).click();
  const pass=page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true});
  await showFully(page.getByTestId('game-leaderboard'));
  await page.screenshot({path:info.outputPath('private-replay-leaderboard.png')});
  await showFully(pass);
  await pass.click();
  const names=page.getByRole('dialog',{name:'Pass and play',exact:true}).getByRole('textbox');
  await expect(names).toHaveCount(4);
  await expect(names.nth(1)).toBeFocused();
  await page.keyboard.press('Tab');
  const third=names.nth(2);
  await expect(third).toBeFocused();
  await expect.poll(()=>third.evaluate((input:HTMLInputElement)=>
    input.value.slice(input.selectionStart??0,input.selectionEnd??0))).toBe('Player 3');
  await names.first().fill('Alex Rivera');
  const start=page.getByRole('dialog',{name:'Pass and play',exact:true}).getByRole('button',{name:'Start match',exact:true});
  await showFully(start);
  await expect(start).toBeEnabled();
  await page.screenshot({path:info.outputPath('private-replay-player-setup.png')});
  await confirmPassAndPlay(page).then(()=>expect(page.getByRole('button',{name:'I’m ready',exact:true})).toBeVisible());
  await expect(page.getByRole('dialog',{name:'Pass and play',exact:true})).toHaveCount(0);
  await expect(page).toHaveURL(/#match=local-/);
  const id=new URLSearchParams(new URL(page.url()).hash.slice(1)).get('match')!;
  const ready=page.getByRole('button',{name:'I’m ready',exact:true});
  const openingPlayer=page.getByRole('heading',{name:'Alex Rivera should hold the device',exact:true});
  await expect(openingPlayer).toBeVisible();
  await expect(page.getByText('Everyone else should look away.',{exact:true})).toBeVisible();
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
  await page.reload().then(()=>expect(ready).toBeVisible());
  await expect(openingPlayer).toBeVisible();
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
  await expect(ready).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('private-handoff-1.png')});
  await ready.click();
  await ensureMatchDetailsOpen(page);
  await showFully(page.getByText('Saved in the cloud',{exact:true}));
  await showFully(page.getByTestId('match-details').getByText('Player 4',{exact:true}));
  await ensureMatchDetailsClosed(page);
  let pendingObserved=false;
  for(let seat=0;seat<4;seat++){
    if(seat){
      await expect(page.getByTestId('history-status')).toHaveText(`Current turn · Player ${seat+1}`);
      const handoffPlayer=page.getByRole('heading',{name:`Player ${seat+1} should hold the device`,exact:true});
      await expect(handoffPlayer).toBeVisible();
      if(seat===1)await reloadMatch(page,id,'handoff');
      await expect(handoffPlayer).toBeVisible();
      await expect(page.getByText('Everyone else should look away.',{exact:true})).toBeVisible();
      await expect(page.getByTestId('game-stage')).toHaveCount(0);
      await expect(page.getByText(`Finished turn ${seat}.`,{exact:true})).toBeVisible();
      await expect(page.getByText(/^Hand belongs to/)).toHaveCount(0);
      await expect(ready).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(`private-handoff-${seat+1}.png`)});
      await ready.click();
    }
    await expect(page.getByText(`Your seat ${seat+1}`,{exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByText(`Hand belongs to local-player-${seat}`,{exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByText(`Painted move ${seat}`,{exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`private-seat-${seat+1}.png`)});
    // The recipient prompt alone cannot tell us what was visible while
    // the submitted move was being resolved. Observe those DOM commits too.
    const inspectPending=await page.evaluateHandle(()=>{
      const samples:boolean[]=[];
      const observer=new MutationObserver(()=>{
        const stage=document.querySelector('[data-testid="game-stage"]');
        if(stage?.querySelector('[data-testid="private-turn-pending"]')){
          samples.push(!stage.querySelector('svg text,button,[role="button"],input,textarea')
            && !stage.textContent?.includes('Hand belongs to'));
        }
      });
      observer.observe(document.body,{subtree:true,childList:true,attributes:true});
      return ()=>{observer.disconnect();return samples;};
    });
    // The vote prompt follows the final paint and cloud acknowledgement.
    // On reload the match is already over and the prompt should stay closed.
    await page.getByRole('button',{name:'Advance',exact:true}).click().then(()=>seat===3
      ? expect(page.getByTestId('game-vote-card')).toBeInViewport({ratio:1})
      : expect(ready).toBeInViewport({ratio:1}));
    const samples=await inspectPending.evaluate(finish=>finish());
    await inspectPending.dispose();
    pendingObserved ||= seat<3 && samples.length>0;
    expect(samples).not.toContain(false);
  }
  expect(pendingObserved).toBe(true);
  await expect(page.getByTestId('finished-board-outcome')).toHaveText('Winner: Player 4');
  await expect(page.getByText('Your seat 4',{exact:true})).toBeVisible();
  await expect(page.getByText('Hand belongs to local-player-3',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('private-finish.png')});
  await ensureMatchDetailsOpen(page);
  await expect(page.getByTestId('match-outcome')).toHaveText('Player 4 won');await reloadMatch(page,id,4);
  await expect(page.getByTestId('game-vote-card')).toHaveCount(0);
  for(let frame=3;frame>=0;frame--){
    const previous=page.getByRole('button',{name:'Previous move',exact:true});
    if(isMobile)await previous.tap();else await previous.click();
    await expect(page.getByText(`Move ${frame} of 4`,{exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByText(`Your seat ${frame+1}`,{exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByText(`Hand belongs to local-player-${frame}`,{exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByText(`Painted move ${frame}`,{exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByRole('button',{name:'Advance',exact:true})).toHaveCount(0);
    await page.screenshot({path:info.outputPath(`private-replay-${frame}.png`)});
  }
  expect((await savedMatch(page,id)).move_count).toBe(4);
  await page.getByRole('button',{name:'Go to end',exact:true}).click();
  await expect(page.getByText('Your seat 4',{exact:true})).toBeVisible();
  await expect(page.getByText('Hand belongs to local-player-3',{exact:true})).toBeVisible();
  await ensureMatchDetailsOpen(page);
  const outcome=page.getByTestId('match-outcome');
  await expect(outcome).toHaveText('Player 4 won');
  await outcome.scrollIntoViewIfNeeded();
  await expect(outcome).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('pass-replay-private-view.png'),fullPage:true});
  const again=page.getByRole('dialog',{name:'Match details',exact:true}).getByRole('button',{name:'Play again',exact:true});
  await showFully(again);
  await again.click().then(()=>expect(ready).toBeVisible());
  await expect(page).not.toHaveURL(new RegExp(`#match=${id}$`));
  await expect(openingPlayer).toBeVisible();
  await expect(ready).toBeInViewport({ratio:1});
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('private-replay-rematch-handoff.png')});
  await ready.click();
  await expect(page.getByRole('button',{name:'Advance',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Hand belongs to local-player-0',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('private-replay-rematch-opening.png')});
  const nextId=new URLSearchParams(new URL(page.url()).hash.slice(1)).get('match')!;
  expect(await savedMatch(page,nextId)).toMatchObject({match_kind:'pass_and_play',move_count:0});
  expect((await savedMatch(page,nextId)).players).toHaveLength(4);
});

for(const count of [2,4])for(const humanSeat of [0,count-1])test(`computer practice retains randomly chosen seat ${humanSeat+1} of ${count} through replay and chooses again for a rematch`,async({page},info)=>{
  await randomSeat(page,humanSeat===0?0:0.999999);
  await page.route(url=>/^\/games\/practice-seat-fixture(?:\/versions\/1)?$/.test(url.pathname),route=>route.fulfill({json:fixture}));
  await page.goto('/portal#game=practice-seat-fixture').then(()=>page.getByTestId('play-computer').waitFor());
  await expect(page.getByRole('heading',{name:fixture.name,exact:true})).toBeVisible();
  await page.getByRole('button',{name:`Players: ${count}`,exact:true}).click();
  await expect(page.getByRole('button',{name:/^Your seat against computers:/})).toHaveCount(0);
  const advance=page.getByRole('button',{name:'Advance',exact:true});
  await page.getByTestId('play-computer').getByRole('button',{name:'Play against the computer',exact:true}).click()
    .then(()=>chooseComputerDifficulty(page))
    .then(()=>expect(advance).toBeEnabled());
  await expect(page.getByText(`Painted move ${humanSeat}`,{exact:true})).toBeInViewport({ratio:1});
  await expect(page).toHaveURL(/#match=local-/);const id=new URLSearchParams(new URL(page.url()).hash.slice(1)).get('match')!;
  await expect(page.getByText(`Your seat ${humanSeat+1}`,{exact:true})).toBeVisible();
  const opened=await savedMatch(page,id);expect(opened.players).toHaveLength(count);expect(opened.players[humanSeat]).toMatchObject({kind:'human',user_id:opened.owner_user_id});
  expect(opened.move_count).toBe(humanSeat);expect(opened.state.private_for).toBe(`local-player-${humanSeat}`);
  const resultTiming=count===4&&humanSeat===0?await page.evaluateHandle(async()=>{
    const observed={early:false};
    function inspect(){
      const text=document.querySelector('[data-testid="game-stage"]')?.textContent||'';
      const result=document.querySelector('[data-testid="finished-board-outcome"]');
      if(result&&/Painted move [0-3]/.test(text))observed.early=true;
      if(!text.includes('Painted move 4'))requestAnimationFrame(inspect);
    }
    inspect();return observed;
  }):null;
  await advance.click().then(()=>expect(page.getByText(`Painted move ${count}`,{exact:true})).toBeVisible());
  if(resultTiming){
    await expect(page.getByText('Painted move 4',{exact:true})).toBeVisible();
    await expect(page.getByRole('button',{name:'Play again',exact:true})).toBeVisible();
    expect(await resultTiming.jsonValue()).toEqual({early:false});
    await resultTiming.dispose();
  }
  await expect(page.getByTestId('finished-board-outcome')).toHaveText(humanSeat===count-1?'You won':'You lost');
  await ensureMatchDetailsOpen(page);
  const outcome=page.getByTestId('match-outcome');
  await expect(outcome).toHaveText(humanSeat===count-1?'You won':'You lost');
  await outcome.scrollIntoViewIfNeeded();
  await expect(outcome).toBeInViewport({ratio:1});
  // The outcome can fit while the last seat is still below the drawer.
  const details=page.getByTestId('match-details');
  await showFully(details.getByText(/^Practice owner /));
  if(count===4&&humanSeat===0){await showFully(details.getByText(/Computer 4$/));}
  expect((await savedMatch(page,id)).move_count).toBe(count);
  await reloadMatch(page,id,count);await ensureMatchDetailsOpen(page);await expect(page.getByTestId('match-outcome')).toHaveText(humanSeat===count-1?'You won':'You lost');
  expect((await savedMatch(page,id)).players[humanSeat].kind).toBe('human');
  await ensureMatchDetailsClosed(page);
  await page.getByRole('button',{name:'Previous move',exact:true}).click()
    .then(()=>expect(page.getByText(`Painted move ${count-1}`,{exact:true})).toBeInViewport({ratio:1}));
  for(const text of [`Move ${count-1} of ${count}`,`Your seat ${humanSeat+1}`,`Hand belongs to local-player-${humanSeat}`]){
    const label=page.getByText(text,{exact:true});
    await expect(label).toBeVisible();
    await expect(label).toBeInViewport({ratio:1});
  }
  await expect(page.getByRole('button',{name:'Advance',exact:true})).toHaveCount(0);expect((await savedMatch(page,id)).move_count).toBe(count);
  // The same seat and hand can look like the live board at gallery scale.
  for(const name of ['Play history','Next move','Go to end']){
    await expect(page.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('computer-practice-replay.png')});
  await page.getByRole('button',{name:'Go to end',exact:true}).click()
    .then(()=>expect(page.getByText(`Painted move ${count}`,{exact:true})).toBeVisible());
  const rematchSeat=humanSeat===0?count-1:0;
  await page.evaluate(value=>{Math.random=()=>value;},rematchSeat===0?0:0.999999);
  await ensureMatchDetailsOpen(page);
  const again=page.getByRole('dialog',{name:'Match details',exact:true}).getByRole('button',{name:'Play again',exact:true});
  await showFully(again);
  await again.click().then(()=>chooseComputerDifficulty(page)).then(()=>expect(advance).toBeEnabled());
  await expect(page).not.toHaveURL(new RegExp(`#match=${id}$`));
  await expect(advance).toBeInViewport({ratio:1});
  const nextId=new URLSearchParams(new URL(page.url()).hash.slice(1)).get('match')!,next=await savedMatch(page,nextId);
  expect(next.players).toHaveLength(count);expect(next.players.filter((player:any)=>player.kind==='human')).toHaveLength(1);
  expect(next.players[rematchSeat]).toMatchObject({kind:'human',user_id:next.owner_user_id});expect(next.move_count).toBe(rematchSeat);
  await expect(page.getByText(`Your seat ${rematchSeat+1}`,{exact:true})).toBeVisible();
  await expect(page.getByText(`Hand belongs to local-player-${rematchSeat}`,{exact:true})).toBeVisible();
  await expect(page.getByText(`Painted move ${rematchSeat}`,{exact:true})).toBeInViewport({ratio:1});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.screenshot({path:info.outputPath('computer-practice-seat.png'),fullPage:true});
});

for(const portable of [false,true])test(`Play again from a finished cloud computer match starts playable computer seats (${portable?'portable save':'legacy detail'})`,async({page},info)=>{
  await randomSeat(page,0.999999);
  const originalId='finished-cloud-computer',created='2026-01-01T00:00:00Z';
  let original:any;const rematchRequests:string[]=[];
  const longName='المتنافسة صاحبة المركز الأول · 世界選手権 '.repeat(4).trim();
  await page.route(url=>/^\/games\/practice-seat-fixture(?:\/versions\/1)?$/.test(url.pathname),route=>route.fulfill({json:fixture}));
  const originalFor=(owner:string)=>{
    const players=[{id:owner,user_id:owner,player_index:0,kind:'human',active:true,name:'Original owner'},
      {id:'original-computer',user_id:null,player_index:1,kind:'computer',active:true,name:portable?longName:'Computer 2'}];
    const state={turn:2,winner:1,done:true,private_for:owner};
    const snapshot={id:originalId,game_id:fixture.id,game_version:1,owner_user_id:owner,match_kind:'computer',localMode:'computer',
      players,status:'over',...(portable?{outcome:{kind:'win',winner_indices:[1]}}:{}),state,logicState:state,practiceSeed:1,moves:[],initialState:state,initialTurn:[0],
      turn_of_player_indices:null,move_count:0,created_at:created,awaitingHandoff:false};
    return {...snapshot,localMode:undefined,cloud_revision:portable?1:0,single_player_state:portable?snapshot:null};
  };
  await page.route(url=>url.pathname===`/matches/${originalId}`,async route=>{
    original=originalFor(route.request().headers()['x-user-id']);
    await route.fulfill({json:original});
  });
  await page.route(url=>url.pathname==='/v2/matches'||url.pathname==='/matches',async route=>{
    const owner=route.request().headers()['x-user-id'];
    if(owner)cloudByPage.get(page)!.set(originalId,originalFor(owner));
    return route.fallback();
  });
  page.on('request',request=>{if(request.method()==='POST'&&new URL(request.url()).pathname.endsWith('/rematch'))rematchRequests.push(request.url());});
  await page.goto(`/portal#match=${originalId}`).then(()=>
    expect(page.getByText('Painted move 2',{exact:true})).toBeVisible());
  await expect(page.getByTestId('game-stage')).toBeVisible();
  // Cloud owner IDs are wider than the local seat markers. Keep the full
  // private marker inside the board on both portable and legacy restores.
  await expect.poll(()=>original?.owner_user_id).toBeTruthy();
  const ownerLabel=page.getByText(`Hand belongs to ${original.owner_user_id}`,{exact:true});
  await expect(ownerLabel).toBeInViewport({ratio:1});
  expect(await ownerLabel.evaluate(node=>{
    const text=node.getBoundingClientRect(),board=node.closest('svg')!.getBoundingClientRect();
    return text.left>=board.left && text.right<=board.right;
  })).toBe(true);
  const localResult=page.getByTestId('finished-board-outcome');
  await expect(localResult).toHaveText(portable?'You lost · '+longName+' won':'You lost');
  if(portable){
    const viewport=page.viewportSize()!;
    for(const size of [{width:320,height:640},{width:390,height:844},{width:844,height:390}]){
      await page.setViewportSize(size);
      const actions=page.getByTestId('finished-board-actions');
      await expect(actions.getByRole('button',{name:'Play again',exact:true})).toBeInViewport({ratio:1});
      await expect(actions.getByRole('button',{name:'Share match',exact:true})).toBeInViewport({ratio:1});
      await expect(localResult).toBeInViewport({ratio:1});
      const bounds=await actions.boundingBox();
      expect(bounds?.height).toBeLessThanOrEqual(54);
      const board=page.getByTestId('game-stage').locator('svg').first();
      const fitted=await board.boundingBox();
      expect(fitted?.width).toBeGreaterThan(0);
      const display=await localResult.evaluate(async node=>{
        const previous=node.style.display;
        node.style.display='none';
        await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
        return previous;
      });
      expect(await board.boundingBox()).toEqual(fitted);
      await localResult.evaluate((node,display)=>{node.style.display=display;},display);
      await expect(localResult).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(`cloud-computer-finished-${size.width}x${size.height}.png`)});
    }
    await page.setViewportSize(viewport);
  }
  await expect(page.getByRole('button',{name:'Play again',exact:true})).toBeVisible();
  const opener=page.getByRole('status').filter({hasText:'Computer 1 opens the rematch.'});
  await page.getByRole('button',{name:'Play again',exact:true}).click()
    .then(()=>chooseComputerDifficulty(page))
    .then(()=>expect(opener).toBeInViewport({ratio:1}))
    .then(()=>expect(page.getByText('Painted move 1',{exact:true})).toBeInViewport({ratio:1}));
  await expect(opener).toBeInViewport({ratio:1});
  await expect(page).toHaveURL(/#match=local-/);
  await expect(page.getByRole('button',{name:'Advance',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Your seat 2',{exact:true})).toBeVisible();
  await expect(page.getByText('Waiting for players',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Share link',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('cloud-computer-rematch-opening.png')});
  const nextId=new URLSearchParams(new URL(page.url()).hash.slice(1)).get('match')!;
  const next=await savedMatch(page,nextId);
  expect(next).toMatchObject({match_kind:'computer',status:'ongoing',move_count:1,turn_of_player_indices:[1]});
  expect(next.players.filter((player:any)=>player.kind==='human')).toHaveLength(1);
  expect(next.players[1]).toMatchObject({kind:'human',user_id:original.owner_user_id});
  expect(next.players[0].kind).toBe('computer');expect(nextId).not.toBe(originalId);
  await ensureMatchDetailsOpen(page);
  const saved=page.getByText('Saved in the cloud',{exact:true});
  await saved.scrollIntoViewIfNeeded();
  await expect(saved).toBeInViewport({ratio:1});
  await showFully(page.getByTestId('match-details').getByText(/^Practice owner /));
  await reloadMatch(page,nextId,1);await expect(page.getByRole('button',{name:'Advance',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Advance',exact:true}).click()
    .then(()=>expect(page.getByText('Painted move 2',{exact:true})).toBeVisible());
  await ensureMatchDetailsOpen(page);
  const outcome=page.getByTestId('match-outcome');
  await expect(outcome).toHaveText('You won');
  await outcome.scrollIntoViewIfNeeded();
  await expect(outcome).toBeInViewport({ratio:1});
  expect((await savedMatch(page,nextId)).move_count).toBe(2);
  await expect(page.getByText('game not found',{exact:true})).toHaveCount(0);
  expect(rematchRequests).toEqual([]);
  const retained=await page.evaluate(id=>{
    const key=Object.keys(localStorage).find(key=>key.startsWith('buildplay.shared.v1.')&&key.endsWith('.'+localStorage.getItem('game-platform.current-account.v1')));
    const data=JSON.parse(localStorage.getItem(key!)!);return data.local[id]||data.responses[`/matches/${id}`];
  },originalId);
  expect(retained).toMatchObject({id:originalId,status:'over',players:original.players});
  await page.screenshot({path:info.outputPath('cloud-computer-play-again.png'),fullPage:true});
});

test('shared-device handoffs distinguish equal names without changing the saved players',async({page},info)=>{
  await page.setViewportSize({width:390,height:844});
  await page.route(url=>/^\/games\/practice-seat-fixture(?:\/versions\/1)?$/.test(url.pathname),route=>route.fulfill({json:fixture}));
  await page.goto('/portal#game=practice-seat-fixture').then(()=>page.getByTestId('play-pass').waitFor());
  await page.getByTestId('play-pass').getByRole('button').click();
  const names=page.getByRole('dialog',{name:'Pass and play',exact:true}).getByRole('textbox');
  await expect(names).toHaveCount(2);
  await expect(names.last()).toBeFocused();
  await names.first().fill('Sam');
  await names.last().fill('Sam');
  await expect(names.first()).toHaveValue('Sam');
  await expect(names.last()).toHaveValue('Sam');
  await page.screenshot({path:info.outputPath('same-name-setup.png')});
  await confirmPassAndPlay(page);
  await expect(page).toHaveURL(/#match=local-/);
  const id=new URLSearchParams(new URL(page.url()).hash.slice(1)).get('match')!;
  const ready=page.getByRole('button',{name:'I’m ready',exact:true});
  for(const number of [1,2]){
    const title=page.getByRole('heading',{name:`Player ${number} (Sam) should hold the device`,exact:true});
    await expect(title).toBeVisible();
    if(number===2)await reloadMatch(page,id,'handoff');
    await expect(title).toBeInViewport({ratio:1});
    await expect(page.getByTestId('game-stage')).toHaveCount(0);
    await expect(page.getByText(/^Hand belongs to/)).toHaveCount(0);
    await expect(ready).toBeInViewport({ratio:1});
    const shot=`same-name-handoff-${number}.png`;
    await info.attach(shot,{body:await page.screenshot({path:info.outputPath(shot)}),contentType:'image/png'});
    await ready.click().then(()=>expect(page.getByText(`Your seat ${number}`,{exact:true})).toBeVisible());
    await expect(page.getByTestId('history-status')).toHaveText(`Current turn · Sam (Seat ${number})`);
    await expect(page.getByText(`Hand belongs to local-player-${number-1}`,{exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByText(`Painted move ${number-1}`,{exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`same-name-seat-${number}.png`)});
    // Wait for the next curtain or the acknowledged result before capturing the move.
    await page.getByRole('button',{name:'Advance',exact:true}).click().then(()=>number===2
      ? expect(page.getByTestId('game-vote-card')).toBeInViewport({ratio:1})
      : expect(ready).toBeInViewport({ratio:1}));
  }
  await expect(page.getByTestId('finished-board-outcome')).toHaveText('Winner: Sam (Seat 2)');
  await expect(page.getByText('Painted move 2',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('same-name-outcome.png')});
  await expect.poll(()=>savedMatch(page,id)).toMatchObject({players:[{name:'Sam'},{name:'Sam'}]});
});
