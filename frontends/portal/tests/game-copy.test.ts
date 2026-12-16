import {test} from 'node:test';
import assert from 'node:assert/strict';
import {gameCopy,sceneCopy} from '../src/core/game-copy';
import {localizeGame} from '../src/platform/i18n';
import type {Scene} from '../src/game/types';

const game={id:'example',version:1,name:'New Title',hidden_alternative_names:['Old Name','Prior (A)','Sample Series: One'],
  game_logic_rules:'Old Name rules',game_ui_rules:'Tap Prior (A).',tutorial_text:'Learn Sample Series.',description:'Play OLD NAME!'};

test('only display fields use the public name and replacement does not cascade',()=>{
  const localized=localizeGame(game);
  assert.equal(localized.description,'Play New Title!');
  assert.equal(localized.game_logic_rules,'New Title rules');
  assert.equal(localized.game_ui_rules,'Tap New Title.');
  assert.equal(localized.tutorial_text,'Learn New Title.');
  assert.deepEqual(localized.hidden_alternative_names,game.hidden_alternative_names);
  assert.equal(gameCopy(game)('Old Names'),'Old Names');
  assert.equal(gameCopy({name:'Current',hidden_alternative_names:['Current']})('Current'),'Current');
});

test('board, accessibility and choice labels hide search aliases without changing event values',()=>{
  const scene:Scene={controls:[{kind:'choice',id:'Old Name',label:'Old Name',value:'Old Name',
    options:[{label:'Old Name',value:'Old Name'}]}],labels:[{id:'Old Name',text:'Old Name',x:10,y:20}],
    pieces:[{id:'Old Name',type:'token',board:'main',aria_label:'Try Old Name',actions:[],position:{cell:'1'}}]};
  const displayed=sceneCopy(scene,gameCopy(game));
  assert.equal(displayed.pieces![0].aria_label,'Try New Title');
  assert.equal(displayed.labels![0].text,'New Title');
  assert.deepEqual(displayed.controls![0],{...scene.controls![0],label:'New Title',options:[{label:'New Title',value:'Old Name'}]});
  assert.equal(scene.labels![0].text,'Old Name');
});

test('a stale translation cannot restore an alias as the title',()=>{
  const result=localizeGame({...game,translations:{en:{display_name:'Old Name',short_description:'Play Old Name.'}}});
  assert.equal(result.name,'New Title');
  assert.equal(result.description,'Play New Title.');
});

test('ordinary nouns in instructions survive while titles stay masked',()=>{
  const copy=gameCopy({name:'New Title',hidden_alternative_names:['Station','Old Name','example']});
  assert.equal(copy('Build a station near the station.'),'Build a station near the station.');
  assert.equal(copy('La station est ouverte.'),'La station est ouverte.');
  assert.equal(copy('station'),'New Title');
  assert.equal(copy('Play station.'),'Play New Title.');
  assert.equal(copy('The Station, the old name, the example.'),'The New Title, the New Title, the New Title.');
});
