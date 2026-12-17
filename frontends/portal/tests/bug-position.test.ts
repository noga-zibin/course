import {test} from 'node:test';
import assert from 'node:assert/strict';
import {MATCH_CONTROLS_HEIGHT,MATCH_CONTROLS_WIDTH,MATCH_DOCK_HEIGHT,bugBounds,clampBugPoint,isBugDrag,matchControlsSize,matchDockButtonWidth,matchDockSize,normalizedBugPoint,resolveBugPoint} from '../src/ui/bugPosition';

test('the full-screen pair starts inside the safe top-left corner and clamps every edge',()=>{
  const bounds=bugBounds(390,797,{top:44,right:0,bottom:34,left:0});
  assert.deepEqual(resolveBugPoint(null,bounds),{x:5,y:46});
  assert.deepEqual(clampBugPoint({x:-200,y:-100},bounds),{x:5,y:46});
  const edge=clampBugPoint({x:900,y:1200},bounds);
  assert.equal(edge.x+MATCH_CONTROLS_WIDTH,385);
  assert.equal(edge.y+MATCH_CONTROLS_HEIGHT,761);
});

test('a moved control stays in view across orientation, keyboard and visual viewport changes',()=>{
  const portrait=bugBounds(390,797,{top:44,right:0,bottom:34,left:0});
  const saved=normalizedBugPoint({x:1000,y:1000},portrait);
  assert.deepEqual(saved,{x:1,y:1});
  for(const [width,height] of [[844,390],[320,250]]){
    const bounds=bugBounds(width,height,{top:24,right:16,bottom:21,left:16});
    const point=resolveBugPoint(saved,bounds);
    assert.ok(point.x>=16&&point.y>=24);
    assert.ok(point.x+MATCH_CONTROLS_WIDTH<=width-16&&point.y+MATCH_CONTROLS_HEIGHT<=height-21);
  }
  const visual=bugBounds(320,250,{top:0,right:0,bottom:0,left:0},{x:35,y:60});
  assert.deepEqual(resolveBugPoint(null,visual),{x:40,y:62});
});

test('minor tap movement does not become a drag and collapsed bounds do not produce NaN',()=>{
  assert.equal(isBugDrag(2,3),false);
  assert.equal(isBugDrag(4,4),true);
  const bounds=bugBounds(36,32,{top:44,right:20,bottom:34,left:20});
  assert.deepEqual(normalizedBugPoint({x:200,y:400},bounds),{x:0,y:0});
  assert.deepEqual(resolveBugPoint({x:1,y:1},bounds),{x:0,y:0});
});

test('the entire paired match control stays within safe edges and a resized visual viewport',()=>{
  const size={width:MATCH_CONTROLS_WIDTH,height:MATCH_CONTROLS_HEIGHT};
  for(const [width,height] of [[390,844],[844,390],[320,250]]){
    const bounds=bugBounds(width,height,{top:24,right:16,bottom:21,left:16},{x:35,y:60},size);
    const point=resolveBugPoint({x:1,y:1},bounds);
    assert.equal(point.x+size.width,35+width-16-5);
    assert.equal(point.y+size.height,60+height-21-2);
    assert.ok(point.x>=35+16&&point.y>=60+24);
    assert.deepEqual(normalizedBugPoint(point,bounds),{x:1,y:1});
  }
});

test('the dock leaves room for status and the compact controls fit inside the safe area',()=>{
  const insets={top:24,right:16,bottom:21,left:16};
  assert.deepEqual(matchDockSize(390,insets),{width:348,height:MATCH_DOCK_HEIGHT});
  assert.deepEqual(matchDockSize(320,insets),{width:278,height:MATCH_DOCK_HEIGHT});
  assert.deepEqual(matchControlsSize(320,insets),{width:MATCH_CONTROLS_WIDTH,height:MATCH_CONTROLS_HEIGHT});
  const saved={x:1,y:1};
  for(const [width,height] of [[390,844],[844,390],[320,250],[280,220]]){
    const dock=matchDockSize(width,insets);
    assert.ok(dock.width-8*matchDockButtonWidth(dock.width,8)>=90);
    const size=matchControlsSize(width,insets);
    const bounds=bugBounds(width,height,insets,{x:35,y:60},size);
    const point=resolveBugPoint(saved,bounds);
    assert.ok(point.x>=35+insets.left&&point.y>=60+insets.top);
    assert.ok(point.x+size.width<=35+width-insets.right);
    assert.ok(point.y+size.height<=60+height-insets.bottom);
    assert.deepEqual(clampBugPoint({x:1e6,y:1e6},bounds),point);
  }
});
