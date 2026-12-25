import assert from 'node:assert/strict';
import {test} from 'node:test';
import {drawerItems, menuBadgeCount, playModeVisible, presentation} from '../src/core/presentation';

test('menu total includes visible rows and pinned approvals once',()=>{
  const state={
    account:{id:'player',password:'fixture',display_name:'Player'},
    attentionCounts:{chats:3,calls:2,streak:1,matches:4,feedback:6,approvals:7,build:99},
    unreadNotifications:5,
  };
  assert.equal(menuBadgeCount(state),28);
  const layout=presentation({menu:['matches','matches','approvals'],hidden:['calls','notifications','build']});
  assert.equal(menuBadgeCount({...state,presentation:layout}),15);
  assert.equal(menuBadgeCount({...state,attentionCounts:null}),5);
  assert.equal(menuBadgeCount({...state,account:null}),0);
  assert.equal(menuBadgeCount({...state,unreadNotifications:0,attentionCounts:{matches:0,feedback:0}}),0);
});

test('remote order supports partial lists and ignores unknown, hidden and repeated actions',()=>{
  const result=presentation({menu:['matches','store','future','matches','chats'],hidden:['chats','calls'],
    showRecent:false,carouselPageSize:16,newStoreItems:["avatar-test",42]});
  assert.deepEqual(result.menu.slice(0,3),['matches','store','games']);
  assert.equal(result.menu.length,drawerItems.length-2);
  assert.deepEqual(result.newStoreItems,['avatar-test']);
  assert.equal(result.showRecent,false);
  assert.equal(result.showSearch,true);
  assert.equal(result.carouselPageSize,16);
  assert.deepEqual(presentation({menu:'unknown',hidden:drawerItems,carouselPageSize:9999}),presentation(null));
});
test('play mode visibility inherits global values and overrides only the named game and mode',()=>{
  const config=presentation({
    playModes:{randomOpponent:false,communityMatch:true,tournament:false},
    gamePlayModes:{
      'tic-tac-toe':{randomOpponent:true,communityMatch:false,tournament:'ignored'},
      'another-game':{tournament:true},
    },
  });
  assert.equal(playModeVisible(config,'tic-tac-toe','randomOpponent'),true);
  assert.equal(playModeVisible(config,'tic-tac-toe','communityMatch'),false);
  assert.equal(playModeVisible(config,'tic-tac-toe','tournament'),false);
  assert.equal(playModeVisible(config,'another-game','tournament'),true);
  assert.equal(playModeVisible(config,'another-game','randomOpponent'),false);
  assert.equal(playModeVisible(config,undefined,'communityMatch'),true);
  assert.equal(playModeVisible(presentation(null),'tic-tac-toe','tournament'),true);
});
