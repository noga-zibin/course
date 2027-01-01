const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {test} = require('node:test');
const vm = require('node:vm');

test('cancelled knockout history preserves draws without promising a replay', async () => {
  const context = vm.createContext({
    location: {pathname:'/clubs', hash:''}, URLSearchParams, setInterval() {},
    window: {addEventListener() {}, BuildPlayStorage:{getItem:async () => null}},
    document: {addEventListener() {}, querySelector:() => ({addEventListener() {}})},
  });
  await vm.runInContext(readFileSync(require.resolve('../../static/clubs/clubs.js'), 'utf8'), context);
  const competition = vm.runInContext(`
    club = {member:'a', members:{a:{name:'Ava'}, b:{name:'Ben'}}, tables:[]};
    competition
  `, context);
  const render = (status, pair) => competition({
    id:'cup', name:'Cup', format:'knockout', game:{name:'Fixture', version:1},
    status, entrants:['a','b'], repeat:'once', clock:0, ended:100,
    groups:[{round:1, pairs:[{players:['b','a'], replay:true, ...pair}]}],
  }, status === 'cancelled');

  assert.match(render('playing', {}), /Draw · Preparing replay/);
  assert.match(render('playing', {match:'board'}), /Draw · Replay in progress/);
  for (const pair of [{}, {match:'board'}]) {
    const archived = render('cancelled', pair);
    assert.match(archived, /Draw · No replay result at cancellation/);
    assert.doesNotMatch(archived, /Preparing replay|Replay in progress/);
    assert.match(render('cancelled', {...pair, replay:false}), /No result at cancellation/);
  }
  assert.match(render('cancelled', {winner:'b', result:'win'}), /Ben won the replay after a draw/);
});
