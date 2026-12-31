import {selectionDestinations,selectionEventAt,selectionPickup,selectionSources} from '../src/game/dragSelection';
import {resolveScene} from '../src/game/composition';
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {boardHit,boardInputGeometry,projectCanvas,projectPiece,scenePoint,tapChoice} from '../src/game/boardInputGeometry';
import type {GameSpec,Scene} from '../src/game/types';

import {pieceGrabOffset} from '../src/game/dragPosition';
import {hitDragTarget,piecePickup,validEvent} from '../src/game/interactions';
import {validateSpec} from '../src/game/validation';

const spec:GameSpec={
  format:'buildplay-ui',version:1,viewport:{width:200,height:200},
  boards:[{id:'board',kind:'free',width:200,height:200}],
  piece_types:{token:{shape:'rect',width:40,height:20},group:{shape:'group',width:2,height:2}},
  ui_code:'fixture',
};

const scene:Scene={
  pieces:[
    {id:'source',type:'group',board:'board',position:{x:20,y:50},actions:[],move_targets:['line','destination']},
    {id:'member',parent:'source',type:'token',board:'board',position:{x:50,y:50},rotation:90,actions:[],move_targets:['line','destination']},
    {id:'occupied',type:'token',board:'board',position:{x:100,y:100}},
  ],
  targets:[
    {id:'line',board:'board',position:{x:0,y:0},hit_shape:{kind:'line',from:{x:4,y:20},to:{x:196,y:20},width:8}},
    {id:'destination',board:'board',position:{x:100,y:100},hit_area:{x:-10,y:-10,width:20,height:20}},
    {id:'other',board:'board',position:{x:100,y:100},hit_area:{x:-10,y:-10,width:20,height:20}},
  ],
};
const geometry=boardInputGeometry(spec,scene,new Map());

test('Android press feedback follows the rotated image without rebuilding the board artwork',()=>{
  const imageSpec:GameSpec={...spec,piece_types:{disc:{shape:'image',asset:'checker',width:40,height:20,action_outline:'ellipse'}}};
  const pieces:Scene={pieces:[{id:'checker',type:'disc',board:'board',position:{x:50,y:50},rotation:90,move_targets:['point']}]};
  assert.equal(boardInputGeometry(imageSpec,pieces,new Map(),true).pieces.checker.pressPath,
    'M 50 30 A 20 10 90 1 0 50 70 A 20 10 90 1 0 50 30 Z');
  assert.equal(boardInputGeometry(imageSpec,pieces,new Map()).pieces.checker.pressPath,undefined);
});

test('native hit geometry selects a rotated group member and prefers a selected legal target over an occupant',()=>{
  const member=boardHit(geometry,{x:50,y:67},null,true);
  assert.equal(member.piece?.id,'source');
  assert.equal(boardHit(geometry,{x:67,y:50},null,true).piece,undefined);

  const at={x:100,y:100};
  const selected=boardHit(geometry,at,'source',true);
  assert.equal(selected.piece?.id,'occupied');
  assert.equal(selected.target?.id,'destination');
  assert.deepEqual(tapChoice(selected,selected,'source'),{kind:'target',id:'destination'});
  const unselected=boardHit(geometry,at,null,true);
  assert.deepEqual(tapChoice(unselected,unselected,null),{kind:'piece',id:'occupied'});
  const direct=boardHit(geometry,at,null,false);
  assert.ok(direct.target);
  assert.deepEqual(tapChoice(direct,direct,null),{kind:'target',id:direct.target.id});
  const explicit={...direct,piece:direct.piece&&{...direct.piece,implicitTap:false}};
  assert.deepEqual(tapChoice(explicit,explicit,null),{kind:'piece',id:'occupied'});
  assert.equal(tapChoice(selected,boardHit(geometry,{x:180,y:180},'source',true),'source'),undefined);
});

test('a tap-only selection leaves explicit piece taps ahead of independent background targets',()=>{
  const board:Scene={pieces:[
    {id:'selected',type:'token',board:'board',position:{x:30,y:30},actions:['tap']},
    {id:'other',type:'token',board:'board',position:{x:100,y:100},actions:['tap']},
  ],targets:[{id:'background',board:'board',position:{x:100,y:100}}]};
  const geometry=boardInputGeometry(spec,board,new Map());
  const tap=(y:number)=>{
    const hit=boardHit(geometry,{x:100,y},'selected',false);
    return tapChoice(hit,hit,'selected');
  };
  assert.deepEqual(tap(100),{kind:'piece',id:'other'});
  assert.deepEqual(tap(118),{kind:'target',id:'background'});
});

test('native drop projection fits the SVG view and snaps lifted artwork to an eligible shape',()=>{
  const canvas=projectCanvas(300,200,{x:0,y:0,width:200,height:200});
  assert.deepEqual(scenePoint(canvas,{x:50,y:0}),{x:0,y:0});
  const piece=geometry.pieces.source;
  const touch=projectPiece(canvas,{x:150,y:46},{x:0,y:0},piece,true);
  assert.equal(touch.target?.id,'line');
  assert.equal(touch.x,-20);
  assert.equal(touch.y,-50);
  assert.equal(projectPiece(canvas,{x:150,y:100},{x:0,y:0},piece,false).target?.id,'destination');
});

test('full-frame landscape maps touch and drop coordinates on both axes',()=>{
  const canvas=projectCanvas(800,400,{x:0,y:0,width:200,height:200},true);
  const offCenter={x:200,y:40};
  assert.deepEqual(scenePoint(canvas,offCenter),{x:50,y:20});
  assert.equal(projectPiece(canvas,offCenter,{x:0,y:0},geometry.pieces.source,false).target?.id,'line');
  const point=scenePoint(canvas,{x:400,y:200});
  assert.deepEqual(point,{x:100,y:100});
  assert.equal(boardHit(geometry,point,'source',true).target?.id,'destination');
  assert.equal(projectPiece(canvas,{x:400,y:200},{x:0,y:0},geometry.pieces.source,false).target?.id,'destination');
});

test('touch release uses the finger only inside one eligible grid cell after a lifted miss',()=>{
  const grid:GameSpec={
    ...spec,viewport:{width:576,height:669},
    boards:[{id:'board',kind:'grid',x:16,y:80,width:544,height:544,rows:8,columns:8}],
    piece_types:{token:{shape:'circle',width:44,height:44}},
  };
  const token:NonNullable<Scene['pieces']>[number]={
    id:'source',type:'token',board:'board',position:{cell:'26'},actions:['move'],move_targets:['destination'],
  };
  const gridScene:Scene={pieces:[token],targets:[
    {id:'destination',board:'board',position:{cell:'35'}},
    {id:'upper',board:'board',position:{cell:'27'}},
    {id:'unbound',board:'board',position:{cell:'37'}},
  ]};
  const resolved=boardInputGeometry(grid,gridScene,new Map());
  const canvas=projectCanvas(390,844,{x:0,y:0,width:576,height:669});
  const physical=(p:{x:number;y:number})=>({x:(p.x-canvas.x)*canvas.scaleX,y:(p.y-canvas.y)*canvas.scaleY});
  const grab={x:0,y:0},piece=resolved.pieces.source;
  const destination=resolved.targets.find(t=>t.id==='destination')!;
  const inside=physical(destination.center);
  const outside=physical({x:destination.box.x+destination.box.width+1,y:destination.center.y});
  const unbound=physical(resolved.targets.find(t=>t.id==='unbound')!.center);
  assert.equal(projectPiece(canvas,inside,grab,piece,true).target,undefined);
  assert.equal(projectPiece(canvas,inside,grab,piece,true,true).target?.id,'destination');
  assert.equal(projectPiece(canvas,outside,grab,piece,true,true).target,undefined);
  assert.equal(projectPiece(canvas,unbound,grab,piece,true,true).target,undefined);

  const expanded=boardInputGeometry(grid,{...gridScene,pieces:[{...token,move_targets:['destination','upper']}]},
    new Map()).pieces.source;
  assert.equal(projectPiece(canvas,inside,grab,expanded,true).target?.id,'upper');
  assert.equal(projectPiece(canvas,inside,grab,expanded,true,true).target?.id,'upper');
  const opted:GameSpec={...grid,piece_types:{token:{...grid.piece_types.token,touch_grid_drop_direct:true}}};
  assert.equal(validateSpec(opted).piece_types.token.touch_grid_drop_direct,true);
  const malformed={...opted,piece_types:{token:{...opted.piece_types.token,touch_grid_drop_direct:'true'}}};
  assert.throws(()=>validateSpec(malformed));
  const moving={...token,move_targets:['destination','upper']};
  const optedScene={...gridScene,pieces:[moving]};
  const optedGeometry=boardInputGeometry(opted,optedScene,new Map());
  const direct=optedGeometry.pieces.source;
  assert.equal(projectPiece(canvas,inside,grab,direct,true).target?.id,'destination');
  assert.equal(projectPiece(canvas,inside,grab,direct,true,true).target?.id,'destination');
  assert.deepEqual(projectPiece(canvas,inside,grab,direct,false,true),
    projectPiece(canvas,inside,grab,expanded,false,true));
  assert.equal(boardHit(optedGeometry,destination.center,'source',true).target?.id,'destination');
  const drop={type:'drop' as const,id:'source',piece_id:'source',target_id:'destination'};
  assert.equal(validEvent(optedScene,drop),true);
  assert.equal(validEvent(optedScene,{...drop,target_id:'unbound'}),false);

  const upper=resolved.targets.find(target=>target.id==='upper')!.center;
  // The web responder uses the same precedence over already projected points.
  assert.equal(hitDragTarget(opted,optedScene,moving,upper,0,destination.center,true)?.id,'destination');
  assert.equal(hitDragTarget(grid,optedScene,moving,upper,0,destination.center,false)?.id,'upper');
  assert.equal(hitDragTarget(opted,optedScene,moving,upper,0,scenePoint(canvas,outside),true)?.id,'upper');
  assert.equal(hitDragTarget(opted,optedScene,moving,upper,0,scenePoint(canvas,unbound),true)?.id,'upper');

  const overlapping={...optedScene,targets:[...gridScene.targets!,
    {id:'overlap',board:'board',position:{cell:'35'}}]};
  const overlapSource={...moving,move_targets:[...moving.move_targets,'overlap']};
  assert.equal(hitDragTarget(opted,overlapping,overlapSource,upper,0,destination.center,true)?.id,'upper');

  const free:GameSpec={...opted,boards:[...opted.boards,{id:'free',kind:'free',width:576,height:669}]};
  const freeTarget={...optedScene,targets:[...gridScene.targets!,
    {id:'free-target',board:'free',position:{x:destination.center.x,y:destination.center.y}}]};
  const freeSource={...moving,move_targets:['upper','free-target']};
  assert.equal(hitDragTarget(free,freeTarget,freeSource,upper,0,destination.center,true)?.id,'upper');

  // An eligible non-grid target also makes the direct hit ambiguous.
  const mixed={...freeSource,move_targets:['destination','upper','free-target']};
  const mixedScene={...freeTarget,pieces:[mixed]};
  const mixedNative=boardInputGeometry(free,mixedScene,new Map()).pieces.source;
  const missed={...mixed,move_targets:['destination','free-target']};
  const missedScene={...freeTarget,pieces:[missed]};
  const missedNative=boardInputGeometry(free,missedScene,new Map()).pieces.source;
  const miss={x:-100,y:-100};
  for(const released of [false,true]){
    assert.equal(hitDragTarget(free,mixedScene,mixed,upper,0,destination.center,true,released)?.id,'upper');
    assert.equal(projectPiece(canvas,inside,grab,mixedNative,true,released).target?.id,'upper');
    // The existing release fallback still checks only grid targets.
    const fallback=released?'destination':undefined;
    assert.equal(hitDragTarget(free,missedScene,missed,miss,0,destination.center,true,released)?.id,fallback);
    assert.equal(projectPiece(canvas,inside,grab,missedNative,true,released).target?.id,fallback);
  }

  const inactive={...token,hidden:true};
  const inactiveScene={...gridScene,pieces:[inactive]};
  const inactiveNative=boardInputGeometry(opted,inactiveScene,new Map()).pieces.source;
  const stockInactive=boardInputGeometry(grid,inactiveScene,new Map()).pieces.source;
  assert.equal(inactiveNative.directTouchGrid,false);
  assert.equal(validEvent(inactiveScene,drop),false);
  for(const released of [false,true]){
    assert.equal(hitDragTarget(opted,inactiveScene,inactive,miss,0,destination.center,true,released)?.id,
      released?'destination':undefined);
    assert.deepEqual(projectPiece(canvas,inside,grab,inactiveNative,true,released),
      projectPiece(canvas,inside,grab,stockInactive,true,released));
  }
});


test('secondary pickup uses the actual passive footprint and leaves normal grabs and drops alone',()=>{
  const shared={
    type:'token',board:'board',actions:[] as [],
  };
  const stack:Scene={pieces:[
    {...shared,id:'top',position:{x:40,y:30},move_targets:['destination'],move_source_pieces:['lower']},
    {...shared,id:'lower',position:{x:40,y:70}},
    {...shared,id:'nearby',position:{x:66,y:70},move_targets:['destination']},
    {...shared,id:'unrelated',position:{x:40,y:110}},
  ],targets:[{id:'destination',board:'board',position:{x:150,y:145}}]};
  const resolved=boardInputGeometry(spec,stack,new Map());
  const top={x:38,y:35},deep={x:40,y:70};
  for(const [point,id,centered] of [[top,'top',false],[deep,'top',true],
    [{x:52,y:70},'nearby',false],[{x:40,y:110},undefined,false]] as const){
    const web=piecePickup(spec,stack,point);
    const native=boardHit(resolved,point,null,true);
    assert.equal(web?.piece.id,id);
    assert.equal(native.piece?.id,id);
    assert.equal(web?.centered??false,centered);
    assert.equal(native.centered,centered);
  }

  const first=boardHit(resolved,deep,null,true);
  const topPiece=first.piece!;
  assert.deepEqual(tapChoice(first,first,topPiece.id),{kind:'piece',id:'top'});
  assert.deepEqual(pieceGrabOffset(topPiece.center,top,1,1),{x:2,y:-5});
  const grab=pieceGrabOffset(topPiece.center,deep,1,1,first.centered);
  assert.deepEqual(grab,{x:0,y:0});
  // Keep the release away from the edge taper so the two grab offsets stay distinct.
  const canvas=projectCanvas(200,400,{x:0,y:0,width:200,height:400});
  const release={x:150,y:179};
  assert.equal(projectPiece(canvas,release,grab,topPiece,true,true).target?.id,'destination');
  assert.equal(projectPiece(canvas,release,pieceGrabOffset(topPiece.center,deep,1,1),topPiece,true,true).target,undefined);

  const secondaryOverlap:Scene={...stack,pieces:[...stack.pieces!,
    {...shared,id:'another-top',position:{x:90,y:40},move_targets:['destination'],move_source_pieces:['another-lower']},
    {...shared,id:'another-lower',position:{x:40,y:70}},
  ]};
  assert.equal(piecePickup(spec,secondaryOverlap,deep),undefined);
  assert.equal(boardHit(boardInputGeometry(spec,secondaryOverlap,new Map()),deep,null,true).piece,undefined);
});

test('selection drags use the selected scene and preserve ordinary move targets',()=>{
  const config={sources:['pick','token'],artwork:['tile'],destinations:['land']};
  const scene:Scene={pieces:[
    {id:'tile',type:'token',board:'board',position:{x:20,y:30},actions:[]},
    {id:'token',type:'token',board:'board',position:{x:90,y:30},actions:['tap']},
  ],targets:[{id:'pick',board:'board',position:{x:20,y:30}}]};
  assert.equal(selectionSources(spec,scene),undefined);
  const sources=selectionSources(spec,scene,config);
  assert.deepEqual(selectionPickup(sources,undefined,'pick'),{tap:'pick',artwork:'tile'});
  const source=selectionPickup(sources,'token')!;
  assert.deepEqual(source,{tap:'token',artwork:'token'});
  assert.deepEqual(selectionDestinations(spec,scene,config,source),[]);
  scene.targets!.push({id:'land',board:'board',position:{x:100,y:100}});
  const after=boardInputGeometry(spec,scene,new Map());
  assert.equal(boardHit(after,{x:100,y:100},'token',false).target?.id,'land');
  const events=()=>selectionDestinations(spec,scene,config,source).map(target=>target.event);
  assert.deepEqual(events(),[{type:'tap',id:'land'}]);
  scene.pieces![1].move_targets=['land'];
  assert.equal(selectionPickup(selectionSources(spec,scene,config),'token'),undefined);
  assert.deepEqual(events(),[{type:'drop',id:'token',piece_id:'token',target_id:'land'}]);
});

test('selection releases hit the same rotated, round and grouped artwork as taps',()=>{
  const game:GameSpec={...spec,piece_types:{...spec.piece_types,disc:{shape:'circle',width:40,height:40}}};
  const config={sources:['pick'],destinations:['land']};
  const initial:Scene={pieces:[{id:'pick',type:'token',board:'board',position:{x:30,y:30},actions:['tap']}]};
  const source=selectionPickup(selectionSources(game,initial,config),'pick');
  assert.ok(source);
  const selected=resolveScene(game,{pieces:[
    {id:'land-card',type:'token',board:'board',position:{x:60,y:100},rotation:90,actions:['tap']},
    {id:'land-disc',type:'disc',board:'board',position:{x:140,y:100},actions:['tap']},
    {id:'land-group',type:'group',board:'board',position:{x:50,y:160},actions:['tap']},
    {id:'child',parent:'land-group',type:'token',board:'board',position:{x:50,y:0}},
  ],targets:[{id:'land-zone',board:'board',position:{x:140,y:40}}]});
  const targets=selectionDestinations(game,selected,config,source,initial);
  const release=(x:number,y:number)=>selectionEventAt(game,selected,targets,{x,y});
  assert.deepEqual(release(60,117),{type:'tap',id:'land-card'});
  assert.equal(release(77,100),undefined);
  assert.equal(release(157,117),undefined);
  assert.deepEqual(release(140,117),{type:'tap',id:'land-disc'});
  assert.deepEqual(release(100,160),{type:'tap',id:'land-group'});
  assert.deepEqual(release(140,40),{type:'tap',id:'land-zone'});
});

test('overlapping pickup zones lift the top piece of the stack hit by the tap',()=>{
  const disc=(id:string,y:number,z:number)=>({id:'disc-'+id,type:'token',board:'board',position:{x:60,y},z,actions:[]});
  const scene:Scene={
    pieces:[disc('top',40,1),disc('bottom',45,0),disc('neighbor',65,2)],
    targets:[45,65].map(y=>({id:'pick-'+y,board:'board',position:{x:60,y}})),
  };
  const geometry=boardInputGeometry(spec,scene,new Map());
  const sources=selectionSources(spec,scene,{sources:['pick-'],artwork:['disc-']});
  const pickup=(y:number)=>{
    const hit=boardHit(geometry,{x:60,y},null,false);
    return selectionPickup(sources,hit.piece?.id,hit.target?.id);
  };
  assert.deepEqual(pickup(45),{tap:'pick-45',artwork:'disc-top'});
  assert.deepEqual(pickup(65),{tap:'pick-65',artwork:'disc-neighbor'});
});

test('shared square IDs distinguish captures from other origins and lift the top of a stack',()=>{
  const config={sources:['sq-'],artwork:['disc-'],destinations:['sq-']};
  const square=(id:string,x:number,aria_label:string)=>({id,board:'board',position:{x,y:45},aria_label});
  const scene:Scene={pieces:[45,35].map((y,index)=>({
    id:'disc-'+index,type:'token',board:'board',position:{x:30,y},actions:[],
  })),targets:[square('sq-a',30,'Pick'),square('sq-b',90,'Pick'),square('sq-c',150,'Inspect')]};
  const source=selectionPickup(selectionSources(spec,scene,config),undefined,'sq-a')!;
  assert.deepEqual(source,{tap:'sq-a',artwork:'disc-1'});
  const selected={targets:[...scene.targets!.slice(0,2),square('sq-c',150,'Capture')]};
  assert.deepEqual(selectionDestinations(spec,selected,config,source,scene).map(t=>t.id),['sq-c']);
});
