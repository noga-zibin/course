import {test} from 'node:test';
import assert from 'node:assert/strict';
import {boardHit,boardInputGeometry,projectCanvas,projectPiece,scenePoint,tapChoice} from '../src/game/boardInputGeometry';
import type {GameSpec,Scene} from '../src/game/types';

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
});
