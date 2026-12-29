import fs from 'node:fs';
import {test,expect,errors,devices,type Page,type CDPSession,type BrowserContext} from '@playwright/test';
import {confirmPassAndPlay,createUser,loginAs,uniqueName} from '../frontends/portal/e2e/helpers';

type Game = {id:string; name:string; version:number; renderer_type:string; allowed_player_counts:number[]; supported_match_kinds?:string[]};
type OnlineMatch = {id:string; invite_code:string; game_version:number; status:string; move_count:number; turn_of_player_indices:number[]|null; players:{player_index:number;user_id:string}[]};
type Point = {x:number; y:number};
type Control = Point & {label:string; selected:boolean};
type Action = {kind:string; from?:Point; to?:Point; label?:string};
type Issue = {kind:string; step:number; detail:string};
type PointerStep = Point & {seat:0|1;label:string;outcome:'select'|'move';move?:Record<string,unknown>};
type PointerScenario = {steps:PointerStep[]};
type PointerResult = {step:number;point?:[number,number];hit?:boolean;passed:boolean};

const catalogPath=process.env.E2E_GAME_CATALOG;
if(!catalogPath)throw new Error('E2E_GAME_CATALOG must point to a versioned catalog snapshot');
const games=(JSON.parse(fs.readFileSync(catalogPath,'utf8')) as Game[])
  .filter(game=>!process.env.CHAOS_GAME||game.id===process.env.CHAOS_GAME)
  .map(({id,name,version,renderer_type,allowed_player_counts,supported_match_kinds})=>({id,name,version,renderer_type,allowed_player_counts,supported_match_kinds}));
if(!games.length)throw new Error('No games matched the requested catalog selection');
const seed=Number(process.env.CHAOS_SEED??271828);
if(!Number.isInteger(seed)||seed<0||seed>0xffffffff)throw new Error('CHAOS_SEED must be an unsigned 32-bit integer');

// Independent streams keep game startup randomness out of the action generator.
function randomStream(value:number){
  return ()=>{
    value=(Math.imul(value,1664525)+1013904223)>>>0;
    return value/0x100000000;
  };
}

async function boardPoints(page:Page){
  return page.evaluate(()=>{
    // Local play can finish while the final snapshot is still waiting to sync.
    if(document.querySelector('[data-testid="finished-match"]'))return 'finished' as const;
    const stage=document.querySelector('[data-testid="game-stage"]');
    if(!stage)return null;
    const board=stage.querySelector('[aria-label="Game board. Use pieces and highlighted destinations."]')??stage;
    const rect=board.getBoundingClientRect();
    const bounds={left:Math.max(0,rect.left),top:Math.max(0,rect.top),
      right:Math.min(innerWidth,rect.right),bottom:Math.min(innerHeight,rect.bottom)};
    const controls=[...stage.querySelectorAll('button,[role="button"]')].flatMap(node=>{
      if(node.closest('[aria-hidden="true"],[aria-disabled="true"],:disabled'))return [];
      const box=node.getBoundingClientRect();
      const left=Math.max(0,box.left),right=Math.min(innerWidth,box.right);
      const top=Math.max(0,box.top),bottom=Math.min(innerHeight,box.bottom);
      if(right<=left||bottom<=top)return [];
      const label=(node.getAttribute('aria-label')||node.textContent||'').trim();
      for(const [dx,dy] of [[.5,.5],[.25,.5],[.75,.5],[.5,.25],[.5,.75]]){
        const x=Math.round(left+(right-left)*dx),y=Math.round(top+(bottom-top)*dy);
        if(node.contains(document.elementFromPoint(x,y)))return [{x,y,label,selected:node.getAttribute('aria-selected')==='true'}];
      }
      return [];
    });
    return {bounds,controls,width:innerWidth,height:innerHeight};
  });
}

async function drag(page:Page,touch:CDPSession|null,from:Point,to:Point){
  if(!touch){
    await page.mouse.move(from.x,from.y);
    await page.mouse.down();
    await page.mouse.move(to.x,to.y,{steps:5});
    await page.mouse.up();
    return;
  }
  await touch.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:from.x,y:from.y,id:1}]});
  for(let step=1;step<=5;step++){
    const x=from.x+(to.x-from.x)*step/5,y=from.y+(to.y-from.y)*step/5;
    await touch.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x,y,id:1}]});
  }
  await touch.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
}

const onlineTaps=process.env.CHAOS_ONLINE_TAPS==='1';
const scenarios:PointerScenario[]=process.env.CHAOS_POINTER_FILE
  ?JSON.parse(fs.readFileSync(process.env.CHAOS_POINTER_FILE,'utf8')):[];
const cases:{game:Game;players:number;scenario?:number}[]=games.flatMap(game=>[
  ...(scenarios.length?[]:process.env.CHAOS_ALL_ROSTERS?game.allowed_player_counts:[Math.min(...game.allowed_player_counts)]).map(players=>({game,players})),
  ...scenarios.map((_,scenario)=>({game,players:2,scenario})),
]);

for(const {game,players,scenario} of cases)test(`${game.name} [${game.id}@${game.version}] · ${players} players${scenario===undefined?'':` · pointer ${scenario+1}`}`,async({page:hostPage,context,request,baseURL,isMobile},info)=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname)){
    throw new Error('Game chaos requires a disposable loopback server');
  }
  const origin=new URL(baseURL).origin;
  await context.route(url=>url.protocol.startsWith('http')&&url.origin!==origin,route=>route.abort());
  if(onlineTaps)test.setTimeout(1800_000);
  const mode=onlineTaps||scenario!==undefined?'online':(!game.supported_match_kinds||game.supported_match_kinds.includes('pass_and_play'))
    ?'pass':game.supported_match_kinds.includes('multiplayer')?'online':'computer';
  let page=hostPage, onlineMatch:OnlineMatch|undefined;
  const onlinePages=new Map<string,Page>();
  const onlineContexts:BrowserContext[]=[];
  const headers=(user:{id:string;password:string})=>({'X-User-Id':user.id,'X-User-Password':user.password});
  const pointerPoints:PointerResult[]=[];
  const pointerRequests:{page:Page;move:unknown}[]=[];
  const random=randomStream(seed);
  const pick=<T,>(items:T[])=>items[Math.floor(random()*items.length)];
  const actions:Action[]=[];
  const issues:Issue[]=[];
  const pending:Promise<void>[]=[];
  const startupFailures=new Set<string>();
  let offeredMoveCount=0,savedMoveCount=0,practiceSeed:number|undefined,matchStatus:string|undefined;
  let initialBoard=false;
  function issue(kind:string,detail:string){
    if(!issues.some(entry=>entry.kind===kind&&entry.detail===detail)){
      issues.push({kind,detail,step:actions.length});
    }
  }
  const observe=(page:Page)=>{
    page.on('pageerror',error=>{
      // Chromium can emit this sandbox warning during normal board startup.
      if(!/^Failed to read the '[^']+' property from 'Window': The document is sandboxed and lacks the 'allow-same-origin' flag\.$/.test(error.message)){
        issue('pageerror',error.stack||error.message);
      }
    });
    page.on('crash',()=>issue('crash','Chromium page crashed'));
    page.on('request',req=>{
      const path=new URL(req.url()).pathname;
      if(req.method()!=='POST')return;
      if(scenario!==undefined&&onlineMatch&&path===`/matches/${onlineMatch.id}/moves`){
        pointerRequests.push({page,move:req.postDataJSON().move});
      }
      if(path==='/client-errors'){
        const {kind,message}=req.postDataJSON();
        if(['game_error','render_error','script_error','unhandled_rejection','unexpected_error'].includes(kind))issue(kind,message);
      }
      if(path==='/matches/single-player-sync'){
        const {match}=req.postDataJSON();
        offeredMoveCount=Math.max(offeredMoveCount,match.move_count);
        practiceSeed=match.practiceSeed;
      }
    });
    page.on('response',response=>{
      const url=new URL(response.url());
      const path=url.pathname;
      if(!initialBoard&&url.origin===origin&&response.status()>=500){
        startupFailures.add(response.request().method()+' /'+path.split('/')[1]+' returned HTTP '+response.status());
      }
      if(onlineMatch&&path===`/matches/${onlineMatch.id}/moves`&&response.request().method()==='POST'){
        if(response.ok()){
          pending.push(response.json().then((match:OnlineMatch)=>{
            if(match.move_count>=(onlineMatch?.move_count??0))onlineMatch=match;
            savedMoveCount=Math.max(savedMoveCount,match.move_count);
            matchStatus=onlineMatch?.status;
          }));
        }else{
          pending.push(response.text().then(body=>issue('online-move',`HTTP ${response.status()} ${body.slice(0,600)}`)));
        }
        return;
      }
      if(response.request().method()!=='POST'||path!=='/matches/single-player-sync')return;
      if(response.ok()){
        const {match}=response.request().postDataJSON();
        savedMoveCount=Math.max(savedMoveCount,match.move_count);
        matchStatus=match.status;
      }else{
        pending.push(response.text().then(body=>issue('cloud-save',`HTTP ${response.status()} ${body.slice(0,600)}`),
          ()=>issue('cloud-save',`HTTP ${response.status()}`)));
      }
    });
  };
  observe(hostPage);
  try{
    expect(game.renderer_type,'Published board must use a supported renderer').toBe('declarative');
    // The portal draws its practice seed from the host RNG. Keep this isolated
    // from the game frames, and retain the actual seed from the sync request.
    await page.addInitScript(value=>{
      if(window!==window.top)return;
      Math.random=()=>value/0x100000000;
    },seed);
    const owner=await createUser(request,onlineTaps?'Host':uniqueName('Chaos player'));
    await loginAs(page,owner);
    await page.goto(`/portal#game=${encodeURIComponent(game.id)}`);
    if(game.allowed_player_counts.length>1&&process.env.CHAOS_ALL_ROSTERS){
      const count=page.getByRole('button',{name:`Players: ${players}`,exact:true});
      await count.click({timeout:15_000});
      await expect(count).toHaveAttribute('aria-pressed','true');
    }
    if(mode==='online'){
      if(!onlineTaps&&scenario===undefined)await expect(page.getByTestId('play-pass')).toHaveCount(0);
      await expect(page.getByTestId('play-online')).toBeVisible();
      const created=await request.post('/matches',{headers:headers(owner),data:{game_id:game.id,target_player_count:players}});
      expect(created.ok(),await created.text()).toBeTruthy();
      onlineMatch=await created.json();
      onlinePages.set(owner.id,hostPage);
      const code=onlineMatch!.invite_code;
      for(let seat=1;seat<players;seat++){
        const user=await createUser(request,onlineTaps?'Guest '+(seat+1):uniqueName('Chaos opponent'));
        const joined=await request.post(`/matches/${onlineMatch!.id}/join`,{headers:headers(user),data:{}});
        expect(joined.ok(),await joined.text()).toBeTruthy();
        onlineMatch=await joined.json();
        const peerContext=await context.browser()!.newContext({
          ...devices[isMobile?'Pixel 7':'Desktop Chrome'],baseURL,serviceWorkers:'block',
        });
        onlineContexts.push(peerContext);
        await peerContext.route(url=>url.protocol.startsWith('http')&&url.origin!==origin,route=>route.abort());
        const peer=await peerContext.newPage();
        observe(peer);
        await loginAs(peer,user);
        onlinePages.set(user.id,peer);
      }
      if(onlineTaps)await Promise.all([...onlinePages.values()].map(peer=>peer.emulateMedia({reducedMotion:'reduce'})));
      await Promise.all([...onlinePages.values()].map(peer=>peer.goto(`/match/${code}`)));
      matchStatus=onlineMatch!.status;
    }else if(mode==='computer'){
      await page.getByTestId('play-computer').getByRole('button').click({timeout:15_000});
    }else{
      const pass=page.getByTestId('play-pass').getByRole('button',{name:/^(Pass and play|Start game)$/});
      const needsNames=await pass.textContent()==='Pass and play';
      await pass.click({timeout:15_000});
      if(needsNames)await confirmPassAndPlay(page);
    }
    const activePage=()=>{
      if(!onlineMatch?.turn_of_player_indices?.length)return page;
      const seat=onlineMatch.players.find(player=>onlineMatch?.turn_of_player_indices?.includes(player.player_index));
      return (seat&&onlinePages.get(seat.user_id))||page;
    };
    page=activePage();
    const stage=page.getByTestId('game-stage');
    const ready=page.getByRole('button',{name:'I’m ready',exact:true});
    // Private hands use the same handoff screen before the first turn.
    await expect(stage.or(ready)).toBeVisible({timeout:12_000});
    if(await ready.isVisible()){
      actions.push({kind:'handoff',label:'I’m ready'});
      await ready.click();
    }
    await expect(stage).toBeVisible({timeout:12_000});
    await expect(stage.getByLabel('Loading game board')).toBeHidden({timeout:12_000});
    initialBoard=true;
    if(process.env.CHAOS_CAPTURE_BOARD){
      await info.attach('initial-board.png',{body:await stage.screenshot(),contentType:'image/png'});
    }
    if(scenario!==undefined){
      const match=onlineMatch!;
      const clientFor=(seat:number)=>onlinePages.get(match.players.find(player=>player.player_index===seat)!.user_id)!;
      const readMatch=async()=>{
        const response=await request.get(`/matches/${match.id}`,{headers:headers(owner),timeout:4000});
        expect(response.ok(),'Read authoritative match').toBe(true);
        return await response.json() as OnlineMatch;
      };
      const painted=async(count:number)=>{
        // The Portal pauses live updates and polling for background pages.
        for(const client of onlinePages.values()){
          await client.bringToFront();
          await expect(client.getByTestId('game-stage')).toHaveAttribute('data-painted-move-count',String(count),{timeout:8000});
        }
      };
      expect(match.game_version,'Match must pin the candidate version').toBe(game.version);
      expect(match.move_count,'Start in a fresh two-player match').toBe(0);
      await painted(0);
      let count=0;
      for(const [index,step] of scenarios[scenario].steps.entries()){
        const result:PointerResult={step:index,passed:false};
        pointerPoints.push(result);
        page=clientFor(step.seat);
        await page.bringToFront();
        const current=await readMatch();
        expect(current.move_count,'No unexpected move before input').toBe(count);
        expect(current.turn_of_player_indices,'Requested seat must be on turn').toContain(step.seat);
        const control=page.getByTestId('game-stage').getByRole('button',{name:step.label,exact:true});
        await expect(control).toBeVisible({timeout:5000});
        await expect(control).toBeEnabled({timeout:5000});
        await control.scrollIntoViewIfNeeded({timeout:5000});
        const hit=await control.evaluate((node,{x,y})=>{
          const box=node.getBoundingClientRect();
          const left=Math.max(0,box.left),right=Math.min(innerWidth,box.right);
          const top=Math.max(0,box.top),bottom=Math.min(innerHeight,box.bottom);
          if(right<=left||bottom<=top)throw new Error('Control has no viewport intersection');
          const pixel=(start:number,end:number,fraction:number)=>{
            const inset=Math.min(0.01,(end-start)/2);
            return Math.min(end-inset,Math.max(start+inset,start+(end-start)*fraction));
          };
          const point:[number,number]=[pixel(left,right,x),pixel(top,bottom,y)];
          return {point,over:node.contains(document.elementFromPoint(...point))};
        },{x:step.x,y:step.y});
        result.point=hit.point;
        result.hit=hit.over;
        expect(hit.over,`Point for ${step.label} is occluded`).toBe(true);
        if(step.outcome==='select')await expect(control).not.toHaveAttribute('aria-selected','true');
        const before=pointerRequests.length;
        if(isMobile)await page.touchscreen.tap(...hit.point);
        else await page.mouse.click(...hit.point);
        if(step.outcome==='select'){
          await expect(control).toHaveAttribute('aria-selected','true',{timeout:5000});
          await page.waitForTimeout(500);
          expect(pointerRequests.length,'Selection must not submit a move').toBe(before);
          expect((await readMatch()).move_count).toBe(count);
        }else{
          count+=1;
          await expect.poll(async()=>(await readMatch()).move_count,{timeout:8000}).toBe(count);
          await painted(count);
          expect(pointerRequests.length,'Exactly one move must be submitted per commit').toBe(before+1);
          expect(pointerRequests[before].page===page,'The acting client must submit the move').toBe(true);
          expect(pointerRequests[before].move,'Submitted move must match the scenario').toEqual(step.move);
        }
        result.passed=true;
      }
    }
    if(onlineTaps){
      const match=onlineMatch!;
      expect(match.game_version).toBe(game.version);
      const clients=match.players.map(({player_index,user_id})=>({seat:player_index,client:onlinePages.get(user_id)!}));
      const seen=new Set<string>();
      const turns=Array(players).fill(0);
      const capture=async(label:string,client=page)=>{
        await info.attach(label+'.png',{body:await client.screenshot(),contentType:'image/png'});
      };
      let current=match;
      while(current.status!=='over'){
        const count=current.move_count;
        expect(count).toBeLessThan(1000);
        const plan=await request.get('/e2e/online-taps/'+match.id);
        expect(plan.ok(),await plan.text()).toBe(true);
        const {seat,move,taps,count:plannedCount}=await plan.json();
        expect(plannedCount).toBe(count);
        expect(current.turn_of_player_indices).toContain(seat);
        page=clients.find(c=>c.seat===seat)!.client;
        await page.bringToFront();
        const board=page.getByTestId('game-stage');
        await expect(board).toHaveAttribute('data-painted-move-count',String(count),{timeout:15000});
        // Let any pending paint settle before choosing between duplicate names.
        await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
        const kind=String(move?.action??move?.kind??move?.type??'move');
        const sample=!seen.has(kind)||count%100===0;
        if(sample){
          await capture('turn-'+count);
          seen.add(kind);
        }
        if(count===0)await capture('waiting',clients.find(c=>c.seat!==seat)!.client);
        for(const [i,{label,index}] of taps.entries()){
          const escaped=label.trim().replace(/\s+/g,' ').replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
          const control=board.getByRole('button',{name:new RegExp('^'+escaped+'(?:: |$)')}).nth(index);
          await expect(control).toBeVisible({timeout:8000});
          if(sample&&i===taps.length-1&&i>0)await capture('selected-'+count);
          const response=i===taps.length-1?page.waitForResponse(r=>r.request().method()==='POST'&&
            new URL(r.url()).pathname==='/matches/'+match.id+'/moves',{timeout:12000}):null;
          actions.push({kind:'tap',label});
          const [saved]=await Promise.all([response,isMobile?control.tap({timeout:8000}):control.click({timeout:8000})]);
          if(saved){
            expect(saved.request().postDataJSON().move).toEqual(move);
            expect(saved.ok(),await saved.text()).toBe(true);
            current=await saved.json();
            expect(current.move_count).toBe(count+1);
            turns[seat]++;
            if(count%25===0)console.log(game.name,count+1,turns,kind);
          }else await page.waitForTimeout(150);
        }
      }
      console.log(game.name,'finished',current.move_count,turns,[...seen]);
      for(const {seat,client} of clients){
        await client.bringToFront();
        await expect(client.getByTestId('finished-match')).toBeVisible({timeout:15000});
        await capture('result-'+seat,client);
      }
    }
    const touches=new Map<Page,CDPSession>();
    for(let i=0;!onlineTaps&&scenario===undefined&&i<72;i++){
      if(matchStatus==='over')break;
      const nextPage=activePage();
      if(nextPage!==page){
        page=nextPage;
        await expect(page.getByText('Your turn',{exact:true})).toBeVisible({timeout:12_000});
      }
      if(isMobile&&!touches.has(page))touches.set(page,await page.context().newCDPSession(page));
      const passDevice=page.getByRole('button',{name:'Pass the device',exact:true});
      const ready=page.getByRole('button',{name:'I’m ready',exact:true});
      const stage=page.getByTestId('game-stage');
      const alerts=page.getByRole('alert');
      if(await passDevice.isVisible()){
        actions.push({kind:'handoff',label:'Pass the device'});
        await passDevice.click();
        await expect(ready).toBeVisible({timeout:6000});
        continue;
      }
      if(await ready.isVisible()){
        // A preceding coordinate tap can already be revealing the next hand.
        // The pending button then disappears while Playwright waits to click it.
        try{
          await ready.click({timeout:6000});
          actions.push({kind:'handoff',label:'I’m ready'});
        }catch(error){
          if(!(error instanceof errors.TimeoutError)||await ready.isVisible()||!await stage.isVisible()){
            throw error;
          }
          info.annotations.push({type:'handoff',description:'Board input already revealed the next hand'});
        }
        await expect(stage).toBeVisible({timeout:6000});
        continue;
      }
      for(const detail of await alerts.allTextContents())if(detail.trim())issue('alert',detail.trim());
      if(issues.some(entry=>entry.kind!=='cloud-save'))break;
      // A completed move can swap out the stage between browser calls.
      // Read its existence and geometry together, then wait for the next UI.
      const board=await boardPoints(page);
      if(board==='finished'){
        await expect.poll(()=>matchStatus,{timeout:12_000,message:'Expected the finished match to sync'}).toBe('over');
        break;
      }
      if(!board){
        await expect.poll(async()=>await passDevice.isVisible()||await ready.isVisible()||matchStatus==='over'||await stage.isVisible(),
          {timeout:6000,message:'Expected the board, a seat handoff, or a finished match'}).toBe(true);
        continue;
      }
      const {bounds,controls,width,height}=board;
      const anywhere=():Point=>({
        x:Math.max(0,Math.min(width-1,Math.floor(bounds.left+random()*(bounds.right-bounds.left)))),
        y:Math.max(0,Math.min(height-1,Math.floor(bounds.top+random()*(bounds.bottom-bounds.top)))),
      });
      const roll=random();
      if(roll<.30){
        const movable=controls.filter(control=>/:.*\bMove\b/i.test(control.label));
        const from=(movable.length&&random()<.8?pick(movable):pick(controls))??anywhere();
        const to=random()<.55&&controls.length?pick(controls):anywhere();
        actions.push({kind:isMobile?'touch-drag':'mouse-drag',from,to});
        await drag(page,touches.get(page)??null,from,to);
      }else{
        const selected=controls.some(control=>control.selected);
        const candidates=selected?controls.filter(control=>!control.selected):controls;
        const to=roll<.88&&candidates.length?pick(candidates):anywhere();
        actions.push({kind:isMobile?'tap':'click',to,label:'label' in to?to.label:undefined});
        const press=()=>isMobile?page.touchscreen.tap(to.x,to.y):page.mouse.click(to.x,to.y);
        await press();
        if(roll>.94){
          actions.push({kind:isMobile?'tap':'click',to});
          await press();
        }
      }
      // Mix rapid input with gaps for asynchronous rules and animations.
      if(i%4===3)await page.waitForTimeout(180);
    }
    if(!issues.length){
      await page.waitForTimeout(400);
      if(mode!=='online'){
        await expect.poll(()=>offeredMoveCount-savedMoveCount,{
          timeout:12_000,message:'Expected all offered moves to be acknowledged',
        }).toBe(0);
      }
    }
  }catch(error){
    if(onlineTaps)await info.attach('stalled.png',{body:await page.screenshot(),contentType:'image/png'});
    issue(initialBoard?'interaction':'startup',String(error));
    if(!initialBoard)for(const failure of startupFailures)issue('startup-request',failure);
  }finally{
    for(const detail of await page.getByRole('alert').allTextContents().catch(()=>[])){
      if(detail.trim())issue('alert',detail.trim());
    }
    await Promise.all(pending);
    await Promise.all(onlineContexts.map(context=>context.close()));
    if(scenario!==undefined){
      await info.attach('pointer-replay.json',{body:JSON.stringify({project:info.project.name,scenario,points:pointerPoints,
        error:issues.length?issues[0].detail.slice(0,800):null}),contentType:'application/json'});
    }
    const result={game,project:info.project.name,players,seed,practiceSeed,viewport:page.viewportSize(),
      initialBoard,actions,offeredMoveCount,savedMoveCount,matchStatus,issues};
    await info.attach('chaos-replay.json',{body:JSON.stringify(result,null,2),contentType:'application/json'});
    console.log(`CHAOS ${JSON.stringify({...result,actions:actions.length})}`);
  }
  expect(issues,`Seed ${seed}. See chaos-replay.json for the input sequence.`).toEqual([]);
});
