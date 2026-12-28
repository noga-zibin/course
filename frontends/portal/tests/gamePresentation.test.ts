import {test} from 'node:test';
import assert from 'node:assert/strict';
import type {Piece,StateMessage} from '../src/game/types';
import {fillsMatchLandscape,matchBoardFrame,matchBoardPresentation,pendingTurnLabel,readTurnFeedback,turnFeedbackText} from '../src/game/matchBoardLayout';

const frame = (fields: Partial<StateMessage> = {}): StateMessage =>
  ({type:'state_changed', status:'ongoing', ...fields});

test('pending turn label selects only the exact match package version',()=>{
  const versionTwo={id:'game',version:2,match_display:{pending_turn_label:{game_version:3,label_id:'turn'}}};
  const versionThree={...versionTwo,version:3};
  const match={game_id:'game',game_version:3};
  assert.equal(pendingTurnLabel(versionThree,match),'turn');
  assert.equal(pendingTurnLabel(versionTwo,{...match,game_version:2}),undefined);
  assert.equal(pendingTurnLabel(versionTwo,match),undefined);
  assert.equal(pendingTurnLabel({...versionThree,version:4},{...match,game_version:4}),undefined);
  assert.equal(pendingTurnLabel({...versionThree,id:'other'},match),undefined);
  assert.equal(pendingTurnLabel({...versionThree,match_display:{}},match),undefined);
  assert.equal(pendingTurnLabel({...versionThree,match_display:{
    pending_turn_label:{game_version:3,label_id:'invalid ID'},
  }},match),undefined);
  const extraField={game_version:3,label_id:'turn',extra:true};
  assert.equal(pendingTurnLabel({...versionThree,match_display:{pending_turn_label:extraField}},match),undefined);
});

test('games opt independently into frame sizing, control placement and own paths',()=>{
  const display={compact_landscape:true,landscape_max_aspect:3,controls_below_board:true,animate_own_paths:true};
  assert.equal(fillsMatchLandscape(display,844,390),true);
  assert.equal(fillsMatchLandscape(display,390,844),false);
  assert.equal(fillsMatchLandscape(display,1200,650),false);
  assert.equal(fillsMatchLandscape({},844,390),false);
  assert.deepEqual(matchBoardFrame(display,true,{width:900,height:250}),{width:750,height:250});
  const presentation=matchBoardPresentation(display,true);
  assert.equal(presentation?.controlsBelowBoard,true);
  assert.equal(presentation?.animateOwnPaths,true);
  assert.equal(matchBoardPresentation(undefined,false),undefined);
});

test('scene options respect active alternate pieces and view conditions',()=>{
  const presentation=matchBoardPresentation({
    alternate_tap_pieces:{tool:'token'},hidden_pieces:['duplicate'],piece_min_y:{instructions:-18},
    conditional_labels:{notice:[{path:['public','offer'],test:'present'}]},
    label_positions:{notice:{x:5,y:7}},hidden_control_strings:['leave'],
  },false)!;
  const piece=(id:string,actions:Piece['actions']):Piece=>
    ({id,type:'square',board:'main',position:{x:0,y:-40},actions});
  const tool=piece('tool',['tap']),token=piece('token',['tap']),instructions=piece('instructions',['tap']);
  const notice={id:'notice',text:'Prompt',x:10,y:10};
  const result=presentation.presentScene({pieces:[tool,token,instructions,piece('duplicate',[])],labels:[notice]},
    frame({view:{public:{offer:0}}}));
  assert.deepEqual(result.pieces,[token,{...instructions,position:{x:0,y:-18}}]);
  assert.deepEqual(result.labels,[{...notice,x:5,y:7}]);
  const inactive={...token,hidden:true};
  const neutral=presentation.presentScene({pieces:[tool,inactive],labels:[notice]},frame({view:{public:{offer:null}}}));
  assert.deepEqual(neutral.pieces,[tool,inactive]);
  assert.deepEqual(neutral.labels,[]);
});

test('grid position identities follow the previous piece on a consecutive live move',()=>{
  const presentation=matchBoardPresentation({grid_move_identity:{
    board:'grid',id_prefix:'slot_',origin:{x:5,y:5},step:{x:10,y:10},rows:3,columns:3,
    from_row:['move','from','0'],from_column:['move','from','1'],
    to_row:['move','to','0'],to_column:['move','to','1'],
  }},false)!;
  const from:Piece={id:'slot_0_0',type:'token',board:'grid',position:{x:5,y:5}};
  const to:Piece={...from,id:'slot_0_1',position:{x:15,y:5}};
  const before=frame({move_count:1});
  const after=frame({move_count:2,last_move_player_index:0,view:{move:{from:[0,0],to:[0,1]}}});
  assert.deepEqual(presentation.presentScene({pieces:[to]},after,{pieces:[from]},before).pieces,[{...to,id:from.id}]);
  assert.deepEqual(presentation.presentScene({pieces:[to]},{...after,replay:true},{pieces:[from]},before).pieces,[to]);
});

test('turn feedback matches authored receipts and formats only declared fields',()=>{
  const options={turn_feedback:[{string_key:'notice',when:{kind:'selected'},parameters:['item']}],
    feedback_strings:{en:{notice:'Selected {item}.'},es:{notice:'Selección: {item}.'}}};
  const feedback=readTurnFeedback(options,{kind:'selected',item:'Blue'});
  assert.equal(turnFeedbackText(options,feedback,'es'),'Selección: Blue.');
  assert.equal(turnFeedbackText(options,feedback,'xx'),'Selected Blue.');
  assert.equal(readTurnFeedback(options,{kind:'other',item:'Blue'}),null);
  assert.equal(readTurnFeedback(options,{kind:'selected',item:{hidden:'Blue'}}),null);
});
