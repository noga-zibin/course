import {test} from 'node:test';
import assert from 'node:assert/strict';
import {advance, opening, puzzleMessage, type Puzzle} from '../src/game/puzzle';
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
