import type {Scene} from '../game/types';

type Identity = {name:string; hidden_alternative_names?:readonly string[]};
export type GameCopy = (text:string)=>string;
const unchanged:GameCopy=text=>text;
const escapePattern=(text:string)=>text.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');

// Scope former names to their own game. Never scan chat, account names,
// identifiers, event payloads or source code with this formatter.
export function gameCopy(game:Identity):GameCopy {
  const title=game.name;
  if(!title)return unchanged;
  const names=new Set<string>();
  for(const alias of game.hidden_alternative_names??[]){
    if(typeof alias!=='string')continue;
    const clean=alias.replace(/\s*\(declarative\)$/i,'').trim();
    const series=clean.split(': ')[0];
    for(const text of [clean,...(series.length>=4?[series]:[])]){
      if(text && !title.toLowerCase().includes(text.toLowerCase()))names.add(text);
    }
  }
  if(!names.size)return unchanged;
  const words=[...names].sort((a,b)=>b.length-a.length).map(escapePattern);
  // Capture the boundary instead of using lookbehind on older devices.
  const pattern=new RegExp('(^|[^\\p{L}\\p{N}_])('+words.join('|')+')(?![\\p{L}\\p{N}_])','giu');
  return text=>text.replace(pattern,(all,prefix,match,offset)=>{
    // A capitalized alias can also be a common noun after a determiner.
    // Keep standalone labels, exact aliases and multi-word titles masked.
    if(match===match.toLowerCase() && !names.has(match) && /^\p{Ll}+$/u.test(match)
      && /(?:^|[^\p{L}])(?:a|an|the|its|your|this|each|one|two|three|four|five|six|\d+|el|la|un|una|le|les|o|um|uma)\s+$/iu
        .test(text.slice(Math.max(0,offset-16),offset+prefix.length)))return all;
    // Short, lower-case words in ordinary sentences are often unrelated.
    if(match.length<=4 && match===match.toLowerCase() && text!==match && !names.has(match))return all;
    return prefix+title;
  });
}

// Change only displayed copy after reduction. Values submitted by controls
// and the original scene used for replay and action validation stay intact.
export function sceneCopy(scene:Scene,copy:GameCopy):Scene {
  if(copy===unchanged)return scene;
  function label<T extends object>(item:T):T{
    let result=item;
    for(const key of ['text','label','aria_label','placeholder'] as const){
      const value=Reflect.get(item,key);
      if(typeof value!=='string')continue;
      const next=copy(value);
      if(next!==value)result={...result,[key]:next};
    }
    return result;
  }
  return {...scene,labels:scene.labels?.map(label),pieces:scene.pieces?.map(label),
    targets:scene.targets?.map(target=>{
      const next=label(target);
      return target.preview ? {...next,preview:target.preview.map(label)} : next;
    }),controls:scene.controls?.map(control=>{
      const next=label(control);
      return control.options ? {...next,options:control.options.map(label)} : next;
    })};
}
