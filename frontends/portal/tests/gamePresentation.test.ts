import {test} from 'node:test';
import assert from 'node:assert/strict';
import {backgammonMatchPresentation} from '../src/game/backgammonMatchPresentation';
import type {Piece,StateMessage} from '../src/game/types';
import {chessMatchPresentation,connectFourMatchPresentation,matchBoardPresentation,MEHEN_GAME_ID,MONOPOLY_CITY_GAME_ID,POKER_GAME_ID} from '../src/game/matchBoardLayout';

test('Chess, Connect Four and Monopoly City opt into their own move paths',()=>{
  assert.equal(chessMatchPresentation(false).animateOwnPaths,true);
  assert.equal(chessMatchPresentation(true).animateOwnPaths,true);
  assert.equal(connectFourMatchPresentation.animateOwnPaths,true);
  assert.equal(matchBoardPresentation(MONOPOLY_CITY_GAME_ID,false)?.animateOwnPaths,true);
  assert.equal(matchBoardPresentation(MEHEN_GAME_ID,false),undefined);
  assert.equal(matchBoardPresentation('other-game',false),undefined);
  // The presentation layer exposes no selection-footer behaviour for any
  // game, listed or not (Uno below has no registry entry of its own).
  for(const id of [MONOPOLY_CITY_GAME_ID,POKER_GAME_ID,'b167b753-0bde-4ce8-960b-063b658bcce4'])
    assert.equal('showSelectionFooter' in (matchBoardPresentation(id,false)??{}),false);
  assert.equal(backgammonMatchPresentation?.animateOwnPaths,undefined);
});

test('Poker keeps its betting controls below the board',()=>{
  assert.equal(matchBoardPresentation(POKER_GAME_ID,false)?.controlsBelowBoard,true);
  assert.equal(connectFourMatchPresentation.controlsBelowBoard,undefined);
});

test('the Backgammon match has one doubling control when the cube is tappable',()=>{
  const button:Piece={id:'double',type:'tool_button',board:'main',position:{x:0,y:0},actions:['tap']};
  const cube:Piece={id:'cube',type:'cube',board:'off',position:{x:0,y:0},actions:['tap']};
  const message={view:{}} as StateMessage;
  const show=backgammonMatchPresentation!.presentScene;
  assert.deepEqual(show({pieces:[button,cube]},message).pieces,[cube]);
  for(const inactive of [{...cube,actions:[]},{...cube,hidden:true}]){
    assert.deepEqual(show({pieces:[button,inactive]},message).pieces,[button,inactive]);
  }
});

test('Backgammon keeps checker, die, and cube actions without redundant badges or tools',()=>{
  const presentation=backgammonMatchPresentation!;
  const checker:Piece={id:'checker_0_1',type:'checker',board:'main',
    position:{x:30,y:30},actions:['move'],move_targets:['point_5']};
  const tools:Piece[]=['help','hint','undo'].map(id=>({id,type:'tool_button',
    board:'main',position:{x:30,y:-80},actions:['tap']}));
  const die:Piece={id:'die_0',type:'die',board:'main',position:{x:30,y:60},actions:['tap']};
  const cube:Piece={id:'cube',type:'cube',board:'off',position:{x:30,y:90},actions:['tap']};
  const scene=presentation.presentScene({pieces:[checker,die,cube,...tools],
    labels:[{id:'hint_move',text:'Try a move',x:30,y:30}]},{view:{}} as StateMessage);
  assert.deepEqual(scene.pieces,[checker,die,cube,{...tools[0],position:{x:30,y:-18}}]);
  assert.deepEqual(scene.labels,[]);
  assert.equal('showSelectionFooter' in presentation,false);
});
