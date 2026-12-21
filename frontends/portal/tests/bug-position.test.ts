import {test} from 'node:test';
import assert from 'node:assert/strict';
import {MATCH_CONTROLS_HEIGHT,MATCH_CONTROLS_WIDTH,MATCH_DOCK_HEIGHT,bugControlOrigin,clampOffset,fullscreenTravel,matchControlsSize,matchDockButtonWidth,matchDockSize} from '../src/ui/bugPosition';

test('the toolbar follows the safe top-left corner of the visible viewport',()=>{
  const size={width:MATCH_CONTROLS_WIDTH,height:MATCH_CONTROLS_HEIGHT};
  const insets={top:24,right:16,bottom:21,left:16};
  for(const [width,height] of [[390,844],[844,390],[320,250]]){
    assert.deepEqual(bugControlOrigin(width,height,insets,size,{x:35,y:60}),{x:56,y:86});
  }
  assert.deepEqual(bugControlOrigin(36,32,insets,size),{x:0,y:0});
});

test('the dock leaves room for status and the compact controls fit inside the safe area',()=>{
  const insets={top:24,right:16,bottom:21,left:16};
  assert.deepEqual(matchDockSize(390,insets),{width:348,height:MATCH_DOCK_HEIGHT});
  assert.deepEqual(matchDockSize(320,insets),{width:278,height:MATCH_DOCK_HEIGHT});
  assert.deepEqual(matchControlsSize(320,insets),{width:MATCH_CONTROLS_WIDTH,height:MATCH_CONTROLS_HEIGHT});
  for(const [width,height] of [[390,844],[844,390],[320,250],[280,220]]){
    const dock=matchDockSize(width,insets);
    assert.ok(dock.width-8*matchDockButtonWidth(dock.width,8)>=90);
    const size=matchControlsSize(width,insets);
    const point=bugControlOrigin(width,height,insets,size,{x:35,y:60});
    assert.ok(point.x>=35+insets.left&&point.y>=60+insets.top);
    assert.ok(point.x+size.width<=35+width-insets.right);
    assert.ok(point.y+size.height<=60+height-insets.bottom);
  }
});

test('the full-screen pair stops at each safe edge, including after rotation',()=>{
  const insets={top:24,right:16,bottom:21,left:16};
  const portrait=fullscreenTravel(390,844,insets);
  assert.deepEqual(clampOffset({x:-15,y:-5},portrait),{x:0,y:0});
  assert.deepEqual(clampOffset({x:90,y:150},portrait),{x:90,y:150});
  const corner=clampOffset({x:390,y:844},portrait);
  assert.deepEqual(corner,{x:268,y:751});
  assert.deepEqual(clampOffset(corner,fullscreenTravel(844,390,insets)),{x:268,y:297});
  assert.deepEqual(fullscreenTravel(36,32,insets),{x:0,y:0});
});
