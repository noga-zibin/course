import {pieceActions, position} from './validation';
import {pieceGeometry, targetContains, targetGeometry, validEvent} from './interactions';
import type {GameSpec, Piece, Scene, UIEvent} from './types';

/** Match display opt-in. Prefixes refer to authored IDs, never to move fields. */
export type DragSelection = {sources:string[]; artwork?:string[]; destinations?:string[]};
export type SelectionSource = {tap:string; artwork:string};
const matches=(id:string,prefixes?:string[])=>prefixes?.some(prefix=>id.startsWith(prefix));

/** Preserve the ordinary hit test. A source may be a tap zone on top of a
 * passive piece, or a piece with its own tap action. Never replace a drag. */
export function selectionSources(spec:GameSpec,scene:Scene,config?:DragSelection) {
  if(!config)return;
  const pieces=(scene.pieces??[]).filter(p=>!p.hidden&&!p.parent&&!p.move_targets?.length&&p.opacity!==0);
  const sources:SelectionSource[]=[];
  for(const p of pieces){
    if(matches(p.id,config.sources)&&pieceActions(p).includes('tap'))
      sources.push({tap:p.id,artwork:p.id});
  }
  const artwork=pieces.filter(p=>matches(p.id,config.artwork));
  if(artwork.length)for(const target of scene.targets??[]){
    if(!matches(target.id,config.sources))continue;
    const center=position(spec,target);
    let best:Piece|undefined,distance=Infinity;
    for(const piece of artwork){
      if(piece.board!==target.board)continue;
      const point=position(spec,piece);
      const gap=Math.hypot(point.x-center.x,point.y-center.y);
      if(gap<distance&&targetContains(spec,target,point)){best=piece;distance=gap;}
    }
    if(best)sources.push({tap:target.id,artwork:best.id});
  }
  return sources;
}

export function selectionPickup(sources:SelectionSource[]|undefined,piece?:string,target?:string){
  'worklet';
  return sources?.find(s=>s.tap===target)??sources?.find(s=>s.tap===piece);
}

/** Read only the selected scene's actions. A selection that enables a real
 * drop uses its own target list, even if other tap zones are also present. */
export function selectionDestinations(spec:GameSpec,scene:Scene,config:DragSelection,source:SelectionSource){
  const moving=scene.pieces?.find(p=>p.id===source.artwork&&p.move_targets?.length);
  const targets=(scene.targets??[]).flatMap(target=>{
    const event:UIEvent=moving
      ? {type:'drop',id:moving.id,piece_id:moving.id,target_id:target.id}
      : {type:'tap',id:target.id};
    if(moving?!moving.move_targets!.includes(target.id):!matches(target.id,config.destinations))return [];
    if(!validEvent(scene,event))return [];
    return [{...targetGeometry(spec,target),event}];
  });
  if(!moving)for(const piece of scene.pieces??[]){
    if(piece.parent||piece.id===source.tap||!matches(piece.id,config.destinations)||!pieceActions(piece).includes('tap'))continue;
    const {center,size,scale}=pieceGeometry(spec,piece);
    const width=size.width*scale,height=size.height*scale;
    targets.push({id:piece.id,center,box:{x:center.x-width/2,y:center.y-height/2,width,height},
      shape:undefined,gridCell:false,event:{type:'tap',id:piece.id}});
  }
  return targets;
}
