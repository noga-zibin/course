import {pieceActions, position} from './validation';
import {closestTarget, hitPiece, implicitPieceTap, pieceGeometry, targetGeometry, validEvent} from './interactions';
import type {GameSpec, Point, Scene, UIEvent} from './types';

/** Match display opt-in. Prefixes refer to authored IDs, never to move fields. */
export type DragSelection = {sources:string[]; artwork?:string[]; destinations?:string[]};
export type SelectionSource = {tap:string; artwork:string};
type Destination = ReturnType<typeof targetGeometry> & {event:UIEvent; piece?:boolean};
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
  // Overlapping zones must agree with a tap at each piece's center.
  // Within each zone the last painted piece is the top of its stack.
  const artwork=pieces.filter(p=>matches(p.id,config.artwork))
    .sort((a,b)=>(a.z??0)-(b.z??0));
  if(!artwork.length)return sources;
  const zones=(scene.targets??[]).filter(target=>matches(target.id,config.sources))
    .map(target=>({...targetGeometry(spec,target),board:target.board}));
  const top=new Map<string,string>();
  for(const piece of artwork){
    const zone=closestTarget(zones.filter(target=>target.board===piece.board),position(spec,piece));
    if(zone)top.set(zone.id,piece.id);
  }
  for(const zone of zones){
    const id=top.get(zone.id);
    if(id)sources.push({tap:zone.id,artwork:id});
  }
  return sources;
}

export function selectionPickup(sources:SelectionSource[]|undefined,piece?:string,target?:string){
  'worklet';
  return sources?.find(s=>s.tap===target)??sources?.find(s=>s.tap===piece);
}

/** Read only the selected scene's actions. A selection that enables a real
 * drop uses its own target list, even if other tap zones are also present. */
export function selectionDestinations(spec:GameSpec,scene:Scene,config:DragSelection,source:SelectionSource,unselected?:Scene){
  const moving=scene.pieces?.find(p=>p.id===source.artwork&&p.move_targets?.length);
  const targets:Destination[]=(scene.targets??[]).flatMap(target=>{
    const event:UIEvent=moving
      ? {type:'drop',id:moving.id,piece_id:moving.id,target_id:target.id}
      : {type:'tap',id:target.id};
    if(!moving){
      if(target.id===source.tap||!matches(target.id,config.destinations))return [];
      // Some boards reuse one tap zone per square for both actions. Other
      // unchanged origins aren't landings. A capture changes the action on
      // an occupied square, which keeps its ID but gets a new label.
      if(matches(target.id,config.sources)){
        const old=unselected?.targets?.find(item=>item.id===target.id);
        if(!unselected||old&&old.aria_label===target.aria_label&&old.label===target.label)return [];
      }
    }
    if(!validEvent(scene,event))return [];
    return [{...targetGeometry(spec,target),event}];
  });
  if(!moving)for(const piece of scene.pieces??[]){
    if(piece.parent||piece.id===source.tap||!matches(piece.id,config.destinations)||!pieceActions(piece).includes('tap'))continue;
    const {center,size,scale}=pieceGeometry(spec,piece);
    const width=size.width*scale,height=size.height*scale;
    targets.push({id:piece.id,center,box:{x:center.x-width/2,y:center.y-height/2,width,height},
      shape:undefined,gridCell:false,piece:true,event:{type:'tap',id:piece.id}});
  }
  return targets;
}

export function selectionEventAt(spec:GameSpec,scene:Scene,targets:Destination[],at:Point){
  if(!targets.some(target=>target.piece))return closestTarget(targets,at)?.event;
  // Piece boxes size the hints. Use the normal tap footprint for release,
  // including rotation, nonrectangular shapes and grouped artwork.
  const hit=hitPiece(spec,scene,at);
  const piece=hit&&targets.find(target=>target.piece&&target.id===hit.id);
  if(hit&&piece&&!implicitPieceTap(hit))return piece.event;
  return closestTarget(targets.filter(target=>!target.piece),at)?.event??piece?.event;
}
