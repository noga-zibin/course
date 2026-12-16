import {test, expect, type Page, type APIRequestContext} from '@playwright/test';
import {readFileSync,writeFileSync} from 'node:fs';
import path from 'node:path';

const load=(kind:string)=>JSON.parse(readFileSync(path.resolve(__dirname,`../../../games/declarative/${kind}.json`),'utf8'));
const state=(extra:Record<string,unknown>={})=>({type:'state_changed',status:'ongoing',move_count:0,
  my_player_index:0,acting_for_player_index:null,last_move_player_index:null,view:{},...extra});

async function mount(page:Page,request:APIRequestContext,pkg:any,initial:Record<string,unknown>){
  const response=await request.post('/games/declarative/client',{data:pkg});
  expect(response.ok(),await response.text()).toBeTruthy();
  const document=(await response.json()).client_code;
  await page.addInitScript(()=>{
    (window as any).__moves=[];(window as any).__ready=false;(window as any).__painted=-1;
    window.addEventListener('message',event=>{
      if(event.source!==window)return;
      if(event.data?.type==='make_move')(window as any).__moves.push(event.data.move);
      if(event.data?.type==='game_ready')(window as any).__ready=true;
      if(event.data?.type==='game_scene')(window as any).__painted=event.data.message.move_count;
    });
  });
  await page.route('**/move-animation-fixture',route=>route.fulfill({contentType:'text/html; charset=utf-8',body:document}));
  await page.goto('/move-animation-fixture');
  await page.waitForFunction(()=>(window as any).__ready);
  await send(page,initial);
  await painted(page,initial.move_count as number);
  await expect(page.getByRole('alert')).toHaveCount(0);
}
async function send(page:Page,message:Record<string,unknown>){await page.evaluate(value=>window.postMessage(value,'*'),message);}
async function painted(page:Page,count:number){await page.waitForFunction(count=>(window as any).__painted===count,count);}
async function point(page:Page,name:string):Promise<number[]>{
  return page.getByLabel(name,{exact:true}).evaluate(node=>{
    const match=/translate\(([-\d.e]+)[, ]+([-\d.e]+)\)/.exec(node.getAttribute('transform')||'');
    return match?[Number(match[1]),Number(match[2])]:[];
  });
}
async function scale(page:Page,name:string):Promise<number>{
  return page.getByLabel(name,{exact:true}).evaluate(node=>{
    const matches=[...(node.getAttribute('transform')||'').matchAll(/scale\(([-\d.e]+)/g)];
    return matches.length?Number(matches[matches.length-1][1]):NaN;
  });
}
async function holdPieceAt(page:Page,at:number[]):Promise<string|null>{
  return page.locator('g[aria-label]').evaluateAll((nodes,point)=>{
    const node=nodes.find(item=>{
      const match=/translate\(([-\d.e]+)[, ]+([-\d.e]+)\)/.exec(item.getAttribute('transform')||'');
      return !!match&&Math.abs(Number(match[1])-point[0])<.001&&Math.abs(Number(match[2])-point[1])<.001;
    });
    (window as any).__heldPiece=node||null;
    return node?.getAttribute('aria-label')||null;
  },at);
}
async function heldPiece(page:Page){
  return page.evaluate(()=>{
    const node=(window as any).__heldPiece;
    const match=/translate\(([-\d.e]+)[, ]+([-\d.e]+)\)/.exec(node?.getAttribute('transform')||'');
    return {connected:!!node?.isConnected,position:match?[Number(match[1]),Number(match[2])]:[]};
  });
}
async function settled(page:Page,name:string,at:number[]){
  // Equivalent scene coordinates can differ by floating point rounding.
  await expect.poll(async()=>{
    const actual=await point(page,name);
    return actual.length===at.length?Math.max(...at.map((value,index)=>Math.abs(actual[index]-value))):Infinity;
  },{timeout:10000}).toBeLessThan(1e-6);
}
type Frame={t:number;positions:Record<string,number[]>;nodes:Record<string,number>};
async function watch(page:Page,names:string[],selectors:Record<string,{label:string;index?:number}>={}){
  await page.evaluate(({names,selectors})=>{
    const global=window as any;global.__animationObserver?.disconnect();global.__animationFrames=[];
    const tracked=new Map<string,Element>(),identities=new Map<Element,number>();
    let previous='';
    const record=()=>{
      const positions:Record<string,number[]>={},nodes:Record<string,number>={};
      for(const name of names){
        const {label=name,index=0}=selectors[name]||{};
        // Animation layers reorder existing SVG nodes. Two captured checkers
        // can share a label, so their current DOM indices are not identities.
        let node=tracked.get(name);
        if(!node){
          node=[...document.querySelectorAll('g[aria-label]')].filter(node=>node.getAttribute('aria-label')===label)[index];
          if(node){tracked.set(name,node);if(!identities.has(node))identities.set(node,identities.size);}
        }
        const match=node?.isConnected?/translate\(([-\d.e]+)[, ]+([-\d.e]+)\)/.exec(node.getAttribute('transform')||''):null;
        if(match){positions[name]=[Number(match[1]),Number(match[2])];nodes[name]=identities.get(node)!;}
      }
      const encoded=JSON.stringify(positions);
      if(encoded!==previous){global.__animationFrames.push({t:performance.now(),positions,nodes});previous=encoded;}
    };
    record();global.__animationObserver=new MutationObserver(record);
    global.__animationObserver.observe(document.body,{subtree:true,childList:true,attributes:true,characterData:true});
  },{names,selectors});
}
async function frames(page:Page):Promise<Frame[]>{return page.evaluate(()=>(window as any).__animationFrames);}
async function noMoves(page:Page){expect(await page.evaluate(()=>(window as any).__moves)).toEqual([]);}

const sequenceSpec=(hook=true)=>({format:'buildplay-ui',version:1,viewport:{width:600,height:300},
  motion:{move_ms:350},boards:[{id:'main',kind:'zone',x:0,y:0,width:260,height:300},{id:'tray',kind:'zone',x:300,y:0,width:260,height:300}],
  piece_types:{token:{shape:'circle',width:40,height:40,color:'#b8eea2'}},
  ui_code:`const gameUI={
    ${hook?`getLastMoveAnimations(view,scene){return view.step?[{piece_id:'first',duration_ms:500,path:[
      {board:'main',position:{x:50,y:60}},{board:'main',position:{x:220,y:60}}]},
      {piece_id:'second',duration_ms:1000,path:[{board:'main',position:{x:50,y:180}},
        {board:'main',position:{x:220,y:180}},{board:'tray',position:{x:40,y:220}}]}]:[];},`:''}
    reduce(message){const m=message.type==='ui_event'?message.state_changed:message,step=m.view.step;return {scene:{pieces:[
      {id:'first',type:'token',board:'main',position:{x:step?220:50,y:60},aria_label:'First checker',actions:[]},
      {id:'second',type:'token',board:step?'tray':'main',position:step?{x:40,y:220}:{x:50,y:180},aria_label:'Second checker',actions:[]}]
    }};}
  };`});

test('authored sequences hold later pieces at their start then traverse every waypoint across boards',async({page,request},info)=>{
  await mount(page,request,sequenceSpec(),state({view:{step:0}}));
  await watch(page,['First checker','Second checker']);
  await send(page,state({view:{step:1},move_count:1,last_move_player_index:1}));
  await settled(page,'Second checker',[340,220]);
  await settled(page,'First checker',[220,60]);
  const seen=await frames(page);
  const firstMoving=seen.filter(frame=>{const p=frame.positions['First checker'];return p&&p[0]>60&&p[0]<205;});
  expect(firstMoving.length).toBeGreaterThan(2);
  for(const frame of firstMoving)expect(frame.positions['Second checker']).toEqual([50,180]);
  const secondMoving=seen.filter(frame=>{const p=frame.positions['Second checker'];return p&&p[0]>55;});
  expect(secondMoving.length).toBeGreaterThan(8);
  for(const frame of secondMoving)expect(frame.positions['First checker']).toEqual([220,60]);
  expect(secondMoving.some(frame=>{const [x,y]=frame.positions['Second checker'];return x>80&&x<210&&Math.abs(y-180)<.01;})).toBe(true);
  expect(secondMoving.some(frame=>{const [x,y]=frame.positions['Second checker'];return x>230&&x<330&&y>180&&y<220;})).toBe(true);
  await expect(page.getByRole('alert')).toHaveCount(0);await noMoves(page);
  await page.screenshot({path:info.outputPath('authored-sequential-paths-final.png'),fullPage:true});
});

test('games without the hook retain default opponent interpolation',async({page,request})=>{
  await mount(page,request,sequenceSpec(false),state({view:{step:0}}));
  await watch(page,['First checker']);
  await send(page,state({view:{step:1},move_count:1,last_move_player_index:1}));
  await settled(page,'First checker',[220,60]);
  const samples=(await frames(page)).map(frame=>frame.positions['First checker']).filter(Boolean);
  expect(samples.some(([x])=>x>55&&x<215)).toBe(true);
  await expect(page.getByRole('alert')).toHaveCount(0);await noMoves(page);
});


test('a piece with an authored move path keeps its size when the destination supplies its identity',async({page,request})=>{
  const pkg={
    format:'buildplay-ui',version:1,viewport:{width:400,height:400},
    boards:[{id:'board',kind:'grid',x:0,y:0,width:400,height:400,rows:2,columns:2}],
    piece_types:{token:{shape:'circle',width:40,height:40}},
    ui_code:`const gameUI={
      reduce(m){const cell=m.view.moved?'1':'0';return {scene:{pieces:[{
        id:'token_'+cell,type:'token',board:'board',position:{cell},aria_label:'Moving token'
      }]}};},
      getLastMoveAnimations(view){return view.moved?[{piece_id:'token_1',duration_ms:350,
        path:[{board:'board',position:{cell:'0'}},{board:'board',position:{cell:'1'}}]}]:[];}
    };`,
  };
  await mount(page,request,pkg,state());
  await page.evaluate(()=>{
    const widths:number[]=[];
    (window as any).__pieceScales=widths;
    const observer=new MutationObserver(()=>{
      const token=document.querySelector('g[aria-label="Moving token"]');
      const scale=/scale\(([^ ,)]+)/.exec(token?.getAttribute('transform')||'');
      if(scale)widths.push(Number(scale[1]));
    });
    observer.observe(document.body,{subtree:true,childList:true,attributes:true});
  });
  await send(page,state({view:{moved:true},move_count:1,last_move_player_index:1}));
  await painted(page,1);
  await settled(page,'Moving token',[300,100]);
  const scales=await page.evaluate(()=>(window as any).__pieceScales as number[]);
  expect(scales.length).toBeGreaterThan(0);
  expect(Math.min(...scales)).toBeGreaterThanOrEqual(.999);
});

test('the next turn becomes playable when a stationary placement finishes pulsing',async({page,request})=>{
  const game=load('tictactoe'),pkg=game.declarative_ui;
  const example=game.unit_tests.cases[0],players=example.ctx.players;
  await mount(page,request,pkg,state({view:example.state,players,my_player_index:1}));
  await page.evaluate(()=>{
    const w=window as any;
    const observer=new MutationObserver(()=>{
      if([...document.querySelectorAll('svg text')].some(node=>node.textContent==='X')){
        w.__markAppeared??=performance.now();
        const cell=document.querySelector('[role="button"][aria-label="Cell 2"]');
        if(cell&&cell.getAttribute('aria-disabled')!=='true'&&!cell.hasAttribute('disabled')){
          w.__placementWait=performance.now()-w.__markAppeared;
          observer.disconnect();
        }
      }
    });
    observer.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true});
  });
  await send(page,state({view:example.expected_state,players,move_count:1,
    my_player_index:1,acting_for_player_index:1,last_move_player_index:0}));
  await page.waitForFunction(()=>Number.isFinite((window as any).__placementWait));
  // The inferred placement pulse lasts 400 ms. Allow time for the next
  // rendered frame, while catching an unrelated 1,440 ms travel timer.
  expect(await page.evaluate(()=>(window as any).__placementWait)).toBeLessThan(1000);
});
