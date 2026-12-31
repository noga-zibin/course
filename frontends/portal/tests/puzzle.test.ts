import {test} from 'node:test';
import assert from 'node:assert/strict';
import {advance, decisionFrame, opening, puzzleMessage, recordFrame, type Puzzle} from '../src/game/puzzle';
import {playerLink} from '../src/core/links';

const path = '/puzzle/fixture/7/2026-12-31/0';
const puzzle: Puzzle = {
  game_id:'fixture', game_name:'Example', date:'2026-12-31', version:7, limit:2, path, reset_at:'',
  players:['a','b'].map(id => ({id, display_name:id, active:true, kind:'human'})),
  state:{n:4}, view:{n:4}, turn:['b'], seat:1, index:4, seed:100, vary:true, project:false,
  bot:'randomMove', replies:{5:{actor:'a',move:{step:1}}},
};

test('links preserve the date, version and line, including in a shared chat', () => {
  const base='https://buildplay.fun';
  assert.deepEqual(playerLink(base+path,base),{kind:'puzzle',id:path});
  assert.equal(playerLink('https://invalid.example'+path,base),null);
  assert.equal(playerLink(base+path+'/preview.jpg',base),null);
});

test('replies use the fixed rolls and a different winning move is accepted', async () => {
  const calls: number[] = [];
  const call = async (name:string, args:unknown[], ctx:unknown, seed:number) => {
    assert.equal(name,'applyMove');
    calls.push(seed);
    return {state:{n:seed}, turn: seed === 107 ? null : [seed === 105 ? 'a' : 'b'],
      outcome:{kind:'win', winner_ids:['b']}};
  };
  const start = opening(puzzle);
  assert.equal(puzzleMessage(puzzle,start).acting_for_player_index,1);
  const first=await advance(puzzle,start,call,{step:1});
  assert.equal(puzzleMessage(puzzle,first).acting_for_player_index,null);
  const reply=await advance(puzzle,first,call);
  assert.equal(reply.moves,1);
  const end=await advance(puzzle,reply,call,{step:2},async()=>true);
  assert.equal(end.result,'won');
  assert.equal(end.moves,2);
  assert.deepEqual(calls,[105,106,107]);
  assert.deepEqual(opening(puzzle),start);
});

test('bonus moves count and running out of moves locks the board',async()=>{
  const call=async()=>({state:{},turn:['b']});
  const first=await advance(puzzle,opening(puzzle),call,{});
  const end=await advance(puzzle,first,call,{});
  assert.equal(end.result,'missed');
  assert.equal(puzzleMessage(puzzle,end).acting_for_player_index,null);
  assert.equal(await advance(puzzle,end,call,{}),end);
});

test('archived links preserve the edition and hint requests skip opponent replies',async()=>{
  const link='/puzzle/fixture/7/2026-12-29/132';
  assert.deepEqual(playerLink('https://buildplay.fun'+link,'https://buildplay.fun'),{kind:'puzzle',id:link});
  const call=async (_name:string,_args:unknown[],_ctx:unknown,seed:number)=>({state:{n:seed},turn:[seed===105?'a':'b']});
  const start=opening(puzzle);
  const first=await advance(puzzle,start,call,{step:1});
  const reply=await advance(puzzle,first,call);
  assert.deepEqual(reply.played,[{step:1}]);
  assert.deepEqual(opening(puzzle).played,[]);
});

test('a cooperative win cannot mark an alternative solution solved', async () => {
  const call=async (_name:string,_args:unknown[],_ctx:unknown,seed:number)=>({
    state:{},turn:seed===107?null:[seed===105?'a':'b'],outcome:{kind:'win',winner_ids:['b']},
  });
  const first=await advance(puzzle,opening(puzzle),call,{step:2});
  const reply=await advance(puzzle,first,call);
  const end=await advance(puzzle,reply,call,{step:3},async transcript=>{
    assert.deepEqual(transcript,[{step:2},{step:1},{step:3}]);
    return false;
  });
  assert.equal(end.result,'unproven');
});


test('the last unsuccessful decision fails before waiting for an opponent', async () => {
  let calls=0;
  const call=async()=>{ calls++; return {state:{},turn:[calls===2?'b':'a']}; };
  const first=await advance(puzzle,opening(puzzle),call,{step:1});
  const reply=await advance(puzzle,first,call);
  const end=await advance(puzzle,reply,call,{step:2});
  assert.equal(end.moves,2);
  assert.equal(end.result,'missed');
  assert.equal(await advance(puzzle,end,call),end);
  assert.equal(calls,3);
});

test('a mandatory final scoring reply resolves in the last decision', async () => {
  const round={...puzzle,replies:{...puzzle.replies,7:{actor:'a',move:{step:4}}}};
  const call=async (_name:string,_args:unknown[],_ctx:unknown,seed:number)=>({
    state:{},turn:seed===108?null:[seed===106?'b':'a'],outcome:{kind:'win',winner_ids:['b']},
  });
  const reply=await advance(round,await advance(round,opening(round),call,{step:1}),call);
  const end=await advance(round,reply,call,{step:3},async moves=>moves.length===4);
  assert.equal(end.moves,2);
  assert.equal(end.result,'won');
});

test('a bonus turn can move the final scoring reply earlier on an alternate line', async () => {
  const round={...puzzle,replies:{5:{actor:'a',move:1},7:{actor:'a',move:4}}};
  // The published line alternates b, a, b, a. This opening gives b both
  // decisions in a row, so the scoring turn now falls at index 6.
  const call=async (name:string,args:unknown[],_ctx:unknown,seed:number)=>{
    if(name==='randomMove'){
      assert.equal(args[1],'a');
      return 4;
    }
    return {state:{},turn:seed===107?null:[seed===105?'b':'a'],outcome:{kind:'win',winner_ids:['b']}};
  };
  const bonus=await advance(round,opening(round),call,2);
  const end=await advance(round,bonus,call,3,async moves=>{
    assert.deepEqual(moves,[2,3,4]);
    return true;
  });
  assert.equal(end.moves,2);
  assert.equal(end.result,'won');
});

test('step across replies, redo, or replace just the continuation from an earlier decision', async () => {
  const call=async (_name:string,_args:unknown[],_ctx:unknown,seed:number)=>({
    state:{n:seed},turn:[seed===106?'b':'a'],
  });
  const start=opening(puzzle);
  const first=await advance(puzzle,start,call,{step:1});
  const reply=await advance(puzzle,first,call);
  const last=await advance(puzzle,reply,call,{step:2});
  const frames=[start,first,reply,last];
  const back={frames,cursor:decisionFrame(puzzle,{frames,cursor:3},-1)};
  assert.equal(back.cursor,2);
  assert.equal(decisionFrame(puzzle,back,-1),0);
  assert.equal(decisionFrame(puzzle,{frames,cursor:0},1),2);
  assert.equal(decisionFrame(puzzle,back,1),3);
  assert.equal(recordFrame(puzzle,back,reply),back);
  assert.equal(recordFrame(puzzle,back,last).frames,frames);
  const next=await advance(puzzle,reply,call,{step:3});
  const branch=recordFrame(puzzle,back,next);
  assert.deepEqual(branch.frames,[start,first,reply,next]);
  assert.deepEqual(next.played,[{step:1},{step:3}]);
  const other=await advance(puzzle,start,call,{step:4});
  assert.deepEqual(recordFrame(puzzle,{frames,cursor:0},other),{frames:[start,other],cursor:1});
});

test('custom goals can end a live position and never wait beyond the move limit', async () => {
  const task = {...puzzle, goal:{text:{en:'Reach seven'}, data:{target:7}}};
  const call = async (name:string, args:unknown[], ctx:unknown) => {
    const n = (ctx as {move_count:number}).move_count;
    if (name === 'puzzleGoal') {
      assert.deepEqual(args, [{n}, 'b', {target:7}]);
      return n === 7;
    }
    return {state:{n:n+1}, turn:[n===5?'b':'a']};
  };
  const first = await advance(task, opening(task), call, {});
  const reply = await advance(task, first, call);
  assert.equal(reply.moves, 1);
  const end = await advance(task, reply, call, {}, async moves=>moves.length===3);
  assert.equal(end.result, 'won');
  assert.deepEqual(end.turn, ['a']);
  assert.equal((await advance(task, reply, call, {}, async()=>false)).result, 'unproven');
  const missed = await advance(task, reply, async (name,args,ctx)=>
    name==='puzzleGoal' ? false : call(name,args,ctx), {});
  assert.equal(missed.result, 'missed');
  assert.equal(missed.index, 7);
});
