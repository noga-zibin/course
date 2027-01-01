import { PRACTICE_PRELUDE } from './practicePrelude';
import type { LocalFeedbackInput } from './localProjectionFeedback';
import type { Json, PresentationResult } from './types';

export const MAX_SOURCE = 1_500_000;
export const MAX_RESULT = 900_000;

function json(value: unknown): string {
  const encoded = JSON.stringify(value);
  if (encoded === undefined || encoded.length > MAX_SOURCE) throw new Error('Game input exceeds its size limit');
  return encoded;
}

// This source is executed only inside the isolated native QuickJS VM or the
// opaque browser worker, never in the application's JavaScript runtime.
export function presentationSource(code: string, message: unknown, localState: Json): string {
  if (code.length > 200_000) throw new Error('Presentation source exceeds its size limit');
  return `Math.random=()=>{throw new Error('Presentation cannot use randomness')};Date=undefined;\n${code}\n;(()=>{const message=${json(message)};const result=gameUI.reduce(message,${json(localState)});if(message.type==='state_changed'&&typeof gameUI.getLastMoveAnimations==='function')result.last_move_animations=gameUI.getLastMoveAnimations(message.view||message.state,result.scene);return JSON.stringify(result);})()`;
}

// A separate one-shot call with selected outgoing-player view fields only.
export function localFeedbackSource(code: string, input: LocalFeedbackInput): string {
  if (code.length > 200_000) throw new Error('Presentation source exceeds its size limit');
  // Parse JSON inside the VM so selected field names keep their JSON semantics.
  const encodedInput = json(json(input));
  return `Math.random=()=>{throw new Error('Presentation cannot use randomness')};Date=undefined;
${code}
;(()=>{
  if (typeof gameUI.localTurnFeedback !== 'function') return 'null';
  const result = gameUI.localTurnFeedback(JSON.parse(${encodedInput}));
  if (!result || typeof result !== 'object' || Array.isArray(result)) return 'null';
  const entries = Object.entries(result);
  if (entries.length > 8) return 'null';
  const scalar = value => typeof value === 'boolean' || typeof value === 'number' && Number.isFinite(value) ||
    typeof value === 'string' && value.length <= 80;
  if (entries.some(([key, value]) => !key || key.length > 80 || !scalar(value))) return 'null';
  return JSON.stringify(Object.fromEntries(entries));
})()`;
}

export function rulesSource(game: {server_code: string; game_schemas?: unknown}, name: string,
  args: unknown[], ctx: unknown, seed: number | string, now: number): string {
  if (game.server_code.length > 700_000) throw new Error('Rules source exceeds its size limit');
  const input = JSON.stringify({args, ctx});
  // Online randomness belongs to the server. A sample roll cannot preview the real move.
  const preview = name === 'previewMove';
  const invoke = `__invoke(${json(preview ? 'applyMove' : name)},${json(input)},${json(seed)},${json(now)})`;
  const expression = preview
    ? `(()=>{const reply=JSON.parse(${invoke});if(reply.used_random)reply.result=null;return JSON.stringify(reply);})()`
    : invoke;
  return `const __gameSchemas=${json(game.game_schemas || {})};\n${PRACTICE_PRELUDE}\n${game.server_code}\n;${expression}`;
}

export function decodeResult(result: string): PresentationResult {
  'worklet';
  if (typeof result !== 'string' || result.length > 256_000) throw new Error('Presentation response exceeds its size limit');
  return JSON.parse(result);
}

// Find the player's own labels for a move without rendering a future draw or
// another seat's hand. Keep the bounded search inside one isolated VM,
// away from the live reducer.
export function hintLabelSource(code: string, message: unknown, suggested: Json,
  practice?: Pick<PresentationResult, 'scene' | 'local_state'>): string {
  if (code.length > 200_000) throw new Error('Presentation source exceeds its size limit');
  return `Math.random=()=>{throw new Error('Presentation cannot use randomness')};Date=undefined;
${code}
;(()=>{
  const {state, suggested, practice}=JSON.parse(${json(json({state:message,suggested,practice}))});
  const key=value=>JSON.stringify(value,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)
    ?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
  const goal=key(suggested);
  // A practice selection can use a different field name from the submitted
  // list. Its order only guides the search; only make_move proves a match.
  const lists=practice && suggested && typeof suggested==='object'
    ?Object.values(suggested).filter(v=>Array.isArray(v)&&v.length):[];
  const prefixLength=local=>{
    if(!lists.length||!local||typeof local!=='object')return 0;
    let best=0;
    for(const selection of Object.values(local)){
      if(!Array.isArray(selection)||selection.length<=best)continue;
      if(lists.some(list=>selection.length<=list.length&&selection.every((v,i)=>key(v)===key(list[i]))))
        best=selection.length;
    }
    return best;
  };
  const queue=[{frame:practice||gameUI.reduce(state,null),steps:[]}], seen=new Map();
  let budget=64;
  function search({frame,steps}){
    const current=key(frame.local_state);
    // Prefix priority can reach a selection by a longer route first. A
    // shorter route may still have enough steps left to confirm the move.
    if(seen.has(current) && seen.get(current)<=steps.length)return;
    seen.set(current,steps.length);
    const prefix=prefixLength(frame.local_state);
    const {targets=[],pieces=[],controls=[]}=frame.scene;
    const actions=[], preferred=[];
    const tap=(item,label)=>actions.push([{type:'tap',id:item.id},label||item.id]);
    for(const c of controls)if(!c.local_only&&!c.disabled&&(!c.kind||c.kind==='button'))tap(c,c.label);
    for(const p of pieces){
      // The renderer routes interactions on grouped artwork to its root.
      if(p.hidden || (practice && p.parent))continue;
      const name=p.face==='back'?p.id:p.aria_label||p.text||p.id;
      if(!p.actions||p.actions.includes('tap'))tap(p,name);
      for(const id of p.move_targets||[]){
        const t=targets.find(t=>t.id===id);
        if(t)actions.push([{type:'drop',id:p.id,piece_id:p.id,target_id:id},name+' → '+(t.aria_label||t.label||id)]);
      }
    }
    for(const t of targets)tap(t,t.aria_label||t.label);
    for(const [event,label] of actions){
      if(!budget)break;
      budget--;
      const next=gameUI.reduce({type:'ui_event',event,state_changed:state},JSON.parse(current||'null'));
      const path=[...steps,practice?event:label];
      if(next.make_move!=null){
        if(goal===key(next.make_move))return JSON.stringify(practice?path[0]:path.join(' → '));
      }else if(path.length<5 && budget){
        const branch={frame:next,steps:path};
        if(lists.length && prefixLength(next.local_state)>prefix){
          // Check every direct gesture in scene order before following a prefix.
          if(path.length===1){
            preferred.push(branch);
            continue;
          }
          const result=search(branch);
          if(result)return result;
        }else queue.push(branch);
      }
    }
    if(preferred.length)queue.unshift(...preferred);
  }
  while(queue.length && budget>0){
    const result=search(queue.shift());
    if(result)return result;
  }
  return 'null';
})()`;
}
