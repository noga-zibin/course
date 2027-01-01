import {copyText} from '../platform/i18n';
import {reducerHistory, type PresentationSnapshot} from './presentationHistory';
import type { Control, GameSpec, Piece, Point, Scene, StateMessage, Target, UIEvent } from './types';
import { pieceActions, position, targetBounds } from './validation';

export function canMove(message: StateMessage | null, sent = false): boolean {
  return !!message && message.status === 'ongoing' && Number.isInteger(message.acting_for_player_index)
    && (message.acting_for_player_index as number) >= 0 && (message.acting_for_player_index as number) < 10
    && !message.replay && !sent;
}

export function pieceName(piece: Piece): string {
  if (piece.face === 'back') {
    const covered = copyText('Covered piece');
    return piece.count === undefined ? covered : covered + ' · ' + piece.count;
  }
  return piece.aria_label || piece.text || String(piece.die_value ?? piece.count ?? piece.id);
}

export function pieceSize(spec: GameSpec, piece: Piece): { width: number; height: number } {
  const board = position(spec, piece).board, type = spec.piece_types[piece.type];
  const width = type.width ?? (board.kind === 'grid' ? board.width / board.columns! * .76 : 42);
  return {width, height: type.height ?? (board.kind === 'grid' ? board.height / board.rows! * .76 : width)};
}

// Axis-aligned bounds of a target's tap zone (for a line or polygon, its extent).
export function targetBox(spec: GameSpec, target: Target) { return targetBounds(spec, target); }

function segmentDistance(p: Point, a: Point, b: Point) {
  'worklet';
  const dx = b.x - a.x, dy = b.y - a.y, length = dx * dx + dy * dy;
  const along = length ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / length)) : 0;
  return Math.hypot(p.x - a.x - along * dx, p.y - a.y - along * dy);
}

function insidePolygon(p: Point, points: Point[]) {
  'worklet';
  let inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const a = points[i], b = points[j];
    if ((a.y > p.y) !== (b.y > p.y) && p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x) inside = !inside;
  }
  return inside;
}

// A target's line or polygon tap zone in scene coordinates, or undefined for the
// rectangular default.
export function targetShape(spec: GameSpec, target: Target) {
  const shape = target.hit_shape;
  if (!shape) return undefined;
  const at = position(spec, target), shift = (p: Point) => ({x: at.x + p.x, y: at.y + p.y});
  return shape.kind === 'line'
    ? {kind: 'line' as const, from: shift(shape.from), to: shift(shape.to), width: shape.width}
    : {kind: 'polygon' as const, points: shape.points.map(shift)};
}

// Distance from `at` to the target's tap zone: 0 inside it, so a margin of m
// means "within m units of the zone".
export function targetGap(spec: GameSpec, target: Target, at: Point) {
  return targetGeometryGap(targetGeometry(spec,target),at);
}

export function targetContains(spec: GameSpec, target: Target, at: Point, margin = 0) {
  return targetGeometryContains(targetGeometry(spec,target),at,margin);
}

// Smallest tappable thickness: a line's width, otherwise the shorter box side.
export function targetThickness(spec: GameSpec, target: Target) {
  if (target.hit_shape?.kind === 'line') return target.hit_shape.width;
  const box = targetBox(spec, target);
  return Math.min(box.width, box.height);
}

export function contains(box: Point & {width: number; height: number}, at: Point, margin = 0) {
  'worklet';
  return at.x >= box.x - margin && at.x <= box.x + box.width + margin
    && at.y >= box.y - margin && at.y <= box.y + box.height + margin;
}

export function pieceHitOrder(scene:Scene,paintOrder?:ReadonlyMap<string,number>) {
  const candidates=(scene.pieces||[]).filter(piece=>pieceActions(piece).length);
  const ranked=paintOrder&&candidates.every(piece=>paintOrder.has(piece.id))?paintOrder:undefined;
  return candidates.sort((a,b)=>ranked?ranked.get(b.id)!-ranked.get(a.id)!:
    (b.z||0)-(a.z||0)||scene.pieces!.indexOf(b)-scene.pieces!.indexOf(a));
}

export function implicitPieceTap(piece:Piece):boolean {
  return piece.actions===undefined&&!piece.move_targets?.length;
}

export function pieceGeometry(spec:GameSpec,piece:Piece) {
  const {x,y}=position(spec,piece),size=pieceSize(spec,piece);
  const angle=-(piece.rotation||0)*Math.PI/180;
  return {id:piece.id,root:piece.parent??piece.id,center:{x,y},size,scale:piece.scale||1,
    cos:Math.cos(angle),sin:Math.sin(angle),shape:spec.piece_types[piece.type].shape,implicitTap:implicitPieceTap(piece)};
}

export function pieceContains(piece:ReturnType<typeof pieceGeometry>,at:Point) {
  'worklet';
  const dx=(at.x-piece.center.x)/piece.scale,dy=(at.y-piece.center.y)/piece.scale;
  const x=dx*piece.cos-dy*piece.sin,y=dx*piece.sin+dy*piece.cos;
  if(piece.shape==='circle')return (x/(piece.size.width/2))**2+(y/(piece.size.height/2))**2<=1;
  if(piece.shape==='hex'){
    const nx=Math.abs(x)/(piece.size.width/2),ny=Math.abs(y)/(piece.size.height/2);
    return ny<=Math.sqrt(3)/2&&nx+ny/Math.sqrt(3)<=1;
  }
  return Math.abs(x)<=piece.size.width/2&&Math.abs(y)<=piece.size.height/2;
}

export function hitPiece(spec: GameSpec, scene: Scene, at: Point,paintOrder?:ReadonlyMap<string,number>): Piece | undefined {
  const hit=pieceHitOrder(scene,paintOrder).find(piece=>pieceContains(pieceGeometry(spec,piece),at));
  return hit?.parent ? scene.pieces?.find(piece=>piece.id===hit.parent) : hit;
}

export function secondaryPieceGeometry(spec:GameSpec,scene:Scene) {
  const pieces=scene.pieces??[];
  const sources=pieces.filter(piece=>piece.move_source_pieces?.length&&!piece.hidden&&piece.move_targets?.length);
  if(!sources.length)return [];
  const byId=new Map(pieces.map(piece=>[piece.id,piece]));
  return sources.flatMap(source=>(source.move_source_pieces??[]).flatMap(id=>{
    const member=byId.get(id);
    return member ? [{...pieceGeometry(spec,member),root:source.id}] : [];
  }));
}

export function hitSecondaryPiece(hits:ReturnType<typeof secondaryPieceGeometry>,at:Point) {
  'worklet';
  let source:string|undefined;
  for(const hit of hits){
    if(!pieceContains(hit,at))continue;
    if(source!==undefined&&source!==hit.root)return undefined;
    source=hit.root;
  }
  return source;
}

export function piecePickup(spec:GameSpec,scene:Scene,at:Point,paintOrder?:ReadonlyMap<string,number>) {
  const primary=hitPiece(spec,scene,at,paintOrder);
  if(primary)return {piece:primary,centered:false};
  const id=hitSecondaryPiece(secondaryPieceGeometry(spec,scene),at);
  const piece=id===undefined?undefined:scene.pieces?.find(candidate=>candidate.id===id);
  return piece ? {piece,centered:true} : undefined;
}

export function targetGeometry(spec:GameSpec,target:Target) {
  const {x,y}=position(spec,target);
  const gridCell='cell' in target.position&&spec.boards.some(board=>board.id===target.board&&board.kind==='grid');
  return {id:target.id,center:{x,y},box:targetBox(spec,target),shape:targetShape(spec,target),gridCell};
}

export function practiceTargetMarker(spec: GameSpec, target: Target) {
  const {box, shape} = targetGeometry(spec, target);
  const center = {x: box.x + box.width / 2, y: box.y + box.height / 2, size: Math.min(box.width, box.height)};
  if (shape?.kind !== 'polygon' || insidePolygon(center, shape.points)) return center;

  // A concave target can wrap around another tap zone. On the horizontal
  // midline, successive pairs of edge crossings bound the playable spans.
  const {points} = shape;
  const {y} = center;
  const crossings: number[] = [];
  for (let i = 0; i < points.length; i++) {
    const a = points[i], b = points[(i + 1) % points.length];
    if ((a.y > y) !== (b.y > y)) crossings.push(a.x + (y - a.y) * (b.x - a.x) / (b.y - a.y));
  }
  crossings.sort((a, b) => a - b);
  let marker = {...points[0], size: 0};
  for (let i = 1; i < crossings.length; i += 2) {
    const width = crossings[i] - crossings[i - 1];
    if (width > marker.size) marker = {x: crossings[i - 1] + width / 2, y, size: width};
  }
  return {...marker, size: Math.min(marker.size, box.height)};
}

function targetGeometryGap(target:ReturnType<typeof targetGeometry>,at:Point) {
  'worklet';
  const {shape,box}=target;
  if(!shape)return Math.hypot(Math.max(box.x-at.x,0,at.x-box.x-box.width),Math.max(box.y-at.y,0,at.y-box.y-box.height));
  if(shape.kind==='line')return Math.max(0,segmentDistance(at,shape.from,shape.to)-shape.width/2);
  if(insidePolygon(at,shape.points))return 0;
  let gap=Infinity;
  for(let i=0;i<shape.points.length;i++){
    gap=Math.min(gap,segmentDistance(at,shape.points[i],shape.points[(i+1)%shape.points.length]));
  }
  return gap;
}

function targetGeometryContains(target:ReturnType<typeof targetGeometry>,at:Point,margin:number) {
  'worklet';
  return target.shape?targetGeometryGap(target,at)<=margin:contains(target.box,at,margin);
}

// Keep authored scene order when multiple targets have the same score.
export function closestTarget<T extends ReturnType<typeof targetGeometry>>(targets:T[],at:Point,margin=0):T|undefined {
  'worklet';
  let best:T|undefined,bestScore=Infinity;
  for(const target of targets){
    if(!targetGeometryContains(target,at,margin))continue;
    const {shape,center}=target;
    const score=shape?.kind==='line'?segmentDistance(at,shape.from,shape.to):
      shape?targetGeometryGap(target,at)*1000+Math.hypot(at.x-shape.points[0].x,at.y-shape.points[0].y):
      Math.hypot(at.x-center.x,at.y-center.y);
    if(score<bestScore){best=target;bestScore=score;}
  }
  return best;
}

export function directTouchGridTarget<T extends ReturnType<typeof targetGeometry>>(targets:T[],at:Point):T|undefined {
  'worklet';
  const hits=targets.filter(target=>target.gridCell&&targetGeometryContains(target,at,0));
  return hits.length===1?hits[0]:undefined;
}

export function dragTarget<T extends ReturnType<typeof targetGeometry>>(
  targets:T[], lifted:Point, margin:number, finger:Point|undefined, directFirst:boolean, released:boolean
):T|undefined {
  'worklet';
  if(directFirst&&finger){
    const hits=targets.filter(target=>targetGeometryContains(target,finger,0));
    if(hits.length===1&&hits[0].gridCell)return hits[0];
  }
  return closestTarget(targets,lifted,margin)??(released&&finger?directTouchGridTarget(targets,finger):undefined);
}

export function hitDragTarget(spec:GameSpec,scene:Scene,piece:Piece,lifted:Point,margin:number,
  finger:Point|undefined,directFirst:boolean,released=false):Target|undefined {
  const targets=(scene.targets||[]).filter(target=>piece.move_targets?.includes(target.id));
  const geometry=targets.map(target=>targetGeometry(spec,target));
  if(!pieceActions(piece).includes('move')){
    // Keep the legacy preview path for a piece that became inactive mid-drag.
    const fallback=released&&finger?directTouchGridTarget(geometry,finger):undefined;
    return hitTarget(spec,scene,lifted,piece,margin)??targets.find(target=>target.id===fallback?.id);
  }
  const hit=dragTarget(geometry,lifted,margin,finger,directFirst,released);
  return targets.find(target=>target.id===hit?.id);
}

export function hitTarget(spec: GameSpec, scene: Scene, at: Point, piece?: Piece, margin = 0): Target | undefined {
  // Payment cards and other tap selections do not constrain independent tap
  // targets. Only movable pieces restrict hits to their declared destinations.
  const moving=piece && pieceActions(piece).includes('move');
  const targets=(scene.targets||[]).filter(target=>!moving||piece?.move_targets?.includes(target.id));
  const hit=closestTarget(targets.map(target=>targetGeometry(spec,target)),at,margin);
  return targets.find(target=>target.id===hit?.id);
}

export function validNumber(control: {min?:number; max?:number; step?:number}, value:unknown):boolean {
  if (typeof value !== 'number' || !Number.isFinite(value)) return false;
  if (control.min !== undefined && value < control.min || control.max !== undefined && value > control.max) return false;
  if (!control.step) return true;
  const base = control.min ?? 0;
  const steps = (value - base) / control.step;
  if (!Number.isFinite(steps)) return false;
  const offset = Math.round(steps) * control.step;
  const roundingError = 4 * Number.EPSILON * Math.max(Math.abs(value), Math.abs(base), Math.abs(offset));
  return Math.abs(value - (base + offset)) <= roundingError;
}

export function validEvent(scene: Scene, event: UIEvent): boolean {
  const piece = scene.pieces?.find(item => item.id === event.id);
  if (piece) {
    const actions = pieceActions(piece);
    if (event.type === 'drop') return actions.includes('move') && event.piece_id === piece.id
      && !!piece.move_targets?.includes(event.target_id!) && !!scene.targets?.some(target=>target.id===event.target_id);
    if (event.type === 'rotate') return actions.includes('rotate') && Number.isFinite(event.delta) && event.delta !== 0 && Math.abs(event.delta!) <= 360;
    if (event.type === 'scale') return actions.includes('scale') && Number.isFinite(event.factor) && event.factor! > 0 && event.factor! <= 100;
    return actions.includes(event.type as 'tap' | 'flip');
  }
  if (event.type === 'tap' && scene.targets?.some(item=>item.id===event.id)) return true;
  const control = scene.controls?.find(item => item.id === event.id && !item.disabled);
  if (!control) return false;
  if (control.kind === 'button') return event.type === 'tap';
  if (event.type !== 'change') return false;
  if (control.kind === 'choice') return !!control.options?.some(option=>Object.is(option.value,event.value));
  if (control.kind === 'number') return validNumber(control, event.value);
  return typeof event.value === 'string' && Array.from(event.value).length <= 4000;
}

/** The presentation-only control an event addresses, when the event is one
 * the rendered scene actually offers. Scene IDs are unique across element
 * kinds, so a piece or target can never borrow a control's local rights. */
export function localOnlyControl(scene: Scene, event: UIEvent): Control | undefined {
  const control = scene.controls?.find(item => item.id === event.id && item.local_only === true);
  return control && validEvent(scene, event) ? control : undefined;
}

/** Whether the host may dispatch an event at all. Ordinary pieces, targets
 * and controls keep the exact `canMove` gate they always had; a declared
 * `local_only` control also works off-turn, while spectating, in replay or a
 * walkthrough, and after the game ends. The caller still owns the renderer
 * conditions (alive, current revision, not busy or motion-busy) and must
 * reject `make_move` in a local-only response. */
export function eventAllowed(scene: Scene, event: UIEvent, message: StateMessage | null, sent = false): boolean {
  // A move in flight is busy for every control, local ones included.
  if (sent || !validEvent(scene, event)) return false;
  return canMove(message, sent) || !!scene.controls?.some(item => item.id === event.id && item.local_only === true);
}

/** Whether one rendered control is enabled: `active` is the move gate,
 * `localActive` the weaker rendered-and-idle gate local-only controls use. */
export function controlEnabled(control: Control, active: boolean, localActive: boolean): boolean {
  return !control.disabled && (control.local_only === true ? localActive : active);
}

/** The only response that may carry `make_move`: a current player's
 * ordinary interaction. A state delivery, a local-only control and an
 * auto-advance step (which is always a local-only control) are all refused,
 * whatever the turn, so presentation can never move the match. */
export function maySubmitMove(stateChange: boolean, localOnly: boolean, message: StateMessage | null, sent = false): boolean {
  return !stateChange && !localOnly && canMove(message, sent);
}

export function animateUpdate(previous: StateMessage | null, next: StateMessage): boolean {
  if (!previous || previous.move_count === undefined || next.move_count === undefined) return false;
  if ((previous.my_player_index??null)!==(next.my_player_index??null))return false;
  if (next.replay) return Math.abs(previous.move_count-next.move_count)===1;
  if (previous.replay)return false;
  if (next.move_count <= previous.move_count) return false;
  const before=(previous.view||previous.state) as Record<string,unknown> | null;
  const after=(next.view||next.state) as Record<string,unknown> | null;
  if(before?.round_winner!=null&&after?.round_winner===null)return false;
  const actor = next.last_move_player_index;
  return Number.isInteger(actor) && (next.my_player_index === null || actor !== next.my_player_index);
}

export function historyChanges(previous: Scene, next: Scene) {
  const before=new Map((previous.pieces||[]).filter(piece=>!piece.hidden).map(piece=>[piece.id,piece]));
  const visible=new Set((next.pieces||[]).filter(piece=>!piece.hidden).map(piece=>piece.id));
  const effects=new Map<string,'enter'|'change'>();
  for(const piece of next.pieces||[]){
    if(piece.hidden)continue;
    const old=before.get(piece.id);
    if(!old)effects.set(piece.id,'enter');
    else if(['type','asset','text','face','opacity'].some(key=>old[key as keyof Piece]!==piece[key as keyof Piece]))effects.set(piece.id,'change');
  }
  return {effects,removed:[...before.values()].filter(piece=>!visible.has(piece.id))};
}

export function presentationSteps(previous: StateMessage | null, next: StateMessage, hostHistory?: PresentationSnapshot[]): StateMessage[] {
  const history=hostHistory??next.presentation_history;
  if (previous?.replay || next.replay || !Number.isSafeInteger(next.move_count)
    || previous && !Number.isSafeInteger(previous.move_count) || !Array.isArray(history)) return [];
  const observations = history as PresentationSnapshot[];
  // An opening frame is supplied explicitly by the store for a new rematch.
  if (!previous && !observations.some(item => item?.move_count === 0 && item.opening === true)) return [];
  const start = previous ? previous.move_count! + 1 : 0;
  if (next.move_count! <= start) return [];
  const ordered = observations.filter(item => item && Number.isSafeInteger(item.move_count)
    && item.move_count >= start && item.move_count < next.move_count!)
    // A local turn can contain the human action plus up to 200 computer moves.
    .sort((a,b)=>a.move_count-b.move_count).slice(-200);
  if (ordered.length !== next.move_count!-start || ordered.some((item,index)=>{
    if(item.move_count!==start+index)return true;
    // Embedded clients can send history without turn metadata. Portal has
    // a separate queue and must never borrow the final turn for a gap.
    const turns=item.turn_of_player_indices;
    if(turns===undefined && !hostHistory)return false;
    return !Array.isArray(turns) || !turns.length || turns.some(i=>!Number.isInteger(i)||i<0||i>9);
  }))return [];
  return ordered.map(item=>({...next,view:item.view,state:item.view,
    move_count:item.move_count,last_move_player_index:item.last_move_player_index,acting_for_player_index:null,status:'ongoing',
    turn_of_player_indices:item.turn_of_player_indices??next.turn_of_player_indices,
    turn_of_player_index:item.turn_of_player_indices?.[0]??next.turn_of_player_index,
    presentation_history:reducerHistory(observations.filter(observation=>observation.move_count<=item.move_count))}));
}
