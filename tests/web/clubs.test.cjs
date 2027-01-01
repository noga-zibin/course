const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {test} = require('node:test');
const vm = require('node:vm');

async function clubsContext() {
  const context = vm.createContext({
    location: {pathname:'/clubs', hash:''}, URLSearchParams, setInterval() {},
    window: {addEventListener() {}, BuildPlayStorage:{getItem:async () => null}},
    document: {addEventListener() {}, querySelector:() => ({addEventListener() {}})},
  });
  await vm.runInContext(readFileSync(require.resolve('../../static/clubs/clubs.js'), 'utf8'), context);
  return context;
}

test('My clubs appears above the creation card only when there are clubs', async () => {
  const {landing} = await clubsContext();
  for (const data of [null, {clubs:[]}]) {
    const html = landing(data);
    assert.doesNotMatch(html, /My clubs|my-clubs/);
    assert.match(html, /Create a club/);
  }
  const html = landing({clubs:[{id:'river', name:'River Club', role:'owner'}]});
  assert.match(html, /My clubs.*href="\/clubs\/river".*River Club.*<section class="hero">.*Create a club/s);
});

test('cancelled knockout history preserves draws without promising a replay', async () => {
  const context = await clubsContext();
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

test('trophies explain the deciding tiebreak only for tied points leaders', async () => {
  const context = await clubsContext();
  const trophy = vm.runInContext(`
    club = {members:{a:{name:'Ava'}, b:{name:'Ben'}, c:{name:'Cam'}}};
    trophy
  `, context);
  const scores = {
    a:{points:6, wins:2, seed:1},
    b:{points:6, wins:1, seed:0},
    c:{points:5, wins:1, seed:2},
  };
  const group = {champion:'a', scores};
  assert.equal(trophy({...group, champion:''}, 'round'), '');
  assert.match(trophy(group, 'league'), /🏆 Ava.*More wins decided the title/);
  scores.c = {points:6, wins:2, seed:2};
  assert.match(trophy(group, 'round'), /🏆 Ava.*higher starting seed \(No\. 2\) won/);
  assert.doesNotMatch(trophy(group, 'knockout'), /Tied/);
  scores.a.points = 7;
  assert.doesNotMatch(trophy(group, 'league'), /Tied/);
});

async function playPage() {
  const game = {value:'a'}, size = {value:'2'}, target = {name:'target', value:'', required:false};
  const app = {querySelector:selector => selector==='nav' || selector==='form:focus-within'};
  const message = {}, listeners = {};
  const nodes = {
    '#app':app, '#message':message, '#dialog':{close() {}, addEventListener() {}},
    '#login':{}, '#panel':{}, '#close':{}, '#play-offers':{}, '#play-boards':{}, '#play-games':{},
    '[data-form=offer] [name=game]':game, '[data-form=offer] [name=size]':size,
    '[data-form=offer] [name=target]':target,
  };
  const data = {
    member:'me', members:{me:{name:'Me'},other:{name:'Other'}}, profile:{}, week:{},
    tables:[], offers:[], chat:[], events:[],
    games:{a:{id:'a',name:'First',sizes:[2,4]}, b:{id:'b',name:'Second',sizes:[2]}},
  };
  const context = vm.createContext({
    location:{pathname:'/clubs/demo',hash:''}, URLSearchParams, setInterval() {}, setTimeout() {}, clearTimeout() {},
    window:{matchMedia:() => ({matches:false}), addEventListener(name,handler) { listeners[name]=handler; },
      BuildPlayStorage:{getItem:async key => key.includes('accounts.')?'[{"id":"user"}]':'user'}},
    document:{addEventListener(name, handler) { listeners[name]=handler; },querySelector:selector => nodes[selector]},
    fetch:async (_url, init) => Response.json(init.method==='POST' ? {id:'demo'} : data),
  });
  await vm.runInContext(readFileSync(require.resolve('../../static/clubs/clubs.js'), 'utf8'), context);
  vm.runInContext("tab='Play'; app.innerHTML=dashboard()", context);
  assert.match(app.innerHTML, /Play a clubmate/);
  game.innerHTML = app.innerHTML.match(/<select name="game">([\s\S]*?)<\/select>/)[1];
  target.innerHTML = app.innerHTML.match(/<select name="target">([\s\S]*?)<\/select>/)[1];
  async function focus() {
    listeners.focus();
    await new Promise(resolve => setImmediate(resolve));
  }
  return {focus, data, context, game, size, target, app, message, listeners};
}

test('declining a table refreshes opponents without redirecting a private draft', async () => {
  const {context, data, app, target, size, focus, listeners} = await playPage();
  const draft = app.innerHTML;
  target.value = 'other';
  data.members.new = {name:'New player'};
  data.members.pending = {name:'Pending', role:'pending'};
  await context.update({action:'cancel_table', target:'incoming'});
  assert.equal(app.innerHTML, draft);
  assert.match(target.innerHTML, /value="new"[^>]*>New player/);
  assert.match(target.innerHTML, /value="other" selected>Other/);
  assert.doesNotMatch(target.innerHTML, /Pending|>Me</);

  delete data.members.other;
  await context.update({action:'cancel_table', target:'second'});
  assert.equal(target.required, true);
  assert.doesNotMatch(target.innerHTML, /value="other"/);
  target.value = '';
  data.members.new.name = 'Renamed';
  await focus();
  assert.match(target.innerHTML, /disabled selected>Choose another opponent/);
  assert.doesNotMatch(target.innerHTML, /selected>Any member/);
  assert.equal(target.required, true);

  const submit = {};
  target.closest = () => true;
  target.options = [{remove() {}}];
  target.form = {elements:{namedItem:name => name==='size' ? size : target},
    querySelector:selector => selector==='button.quiet' ? submit : {}};
  target.value = 'new';
  listeners.change({target});
  assert.equal(target.required, false);
  assert.equal(submit.textContent, 'Challenge');
});

test('Play refresh removes dropped games and keeps supported draft choices', async () => {
  const {focus, data, game, size, app} = await playPage();
  const draft = app.innerHTML;
  assert.match(game.innerHTML, /Second/);
  delete data.games.b;
  data.games.c = {id:'c', name:'Third', sizes:[2]};
  await focus();
  assert.doesNotMatch(game.innerHTML, /Second/);
  assert.match(game.innerHTML, /value="a" selected>First/);
  assert.match(game.innerHTML, /Third/);
  assert.match(size.innerHTML, /value="2" selected/);
  assert.equal(app.innerHTML, draft);

  delete data.games.a;
  await focus();
  assert.doesNotMatch(game.innerHTML, /First/);
  assert.match(game.innerHTML, /value="" disabled selected/);
  assert.equal(game.required, true);
  assert.equal(size.innerHTML, '');
});

test('a truncated successful response keeps the Play draft until a complete refresh', async () => {
  const {context, focus, app, message, game, data} = await playPage();
  const draft = app.innerHTML;
  const fetch = context.fetch;
  context.fetch = async () => new Response('{"member":', {status:200});
  await focus();
  assert.equal(app.innerHTML, draft);
  assert.match(message.textContent, /Could not refresh/);

  context.fetch = fetch;
  data.games.a.name = 'Updated';
  await focus();
  assert.match(game.innerHTML, /value="a" selected>Updated/);
  assert.equal(app.innerHTML, draft);
});

test('focused Play draft survives a failed refresh but access denial still clears it', async () => {
  const {context, focus, app, message} = await playPage();
  const draft = app.innerHTML;
  context.fetch = async () => { throw new TypeError('Offline'); };
  await focus();
  assert.equal(app.innerHTML, draft);
  assert.match(message.textContent, /Could not refresh/);
  context.fetch = async () => Response.json({detail:'Access denied'}, {status:403});
  await focus();
  assert.match(app.innerHTML, /Access denied/);
  assert.doesNotMatch(app.innerHTML, /Play a clubmate/);
});

test('Find brings the returned table above a floating notice on a busy dashboard', async () => {
  const {context, message} = await playPage();
  const actions = [];
  message.getBoundingClientRect = () => ({top:520});
  context.document.getElementById = id => id==='offer-new' ? {
    focus() { actions.push('focus'); },
    getBoundingClientRect:() => ({top:492,bottom:602}),
    scrollIntoView({block}) { actions.push(block); },
  } : null;
  context.showTableResult({action:'find'}, {offer_id:'new'});
  assert.equal(message.textContent, 'Waiting for more players.');
  assert.deepEqual(actions, ['focus','center']);

  // A player can fill the last seat between the POST and the dashboard read.
  context.showTableResult({action:'find'}, {offer_id:'gone'});
  assert.equal(message.textContent, 'Table updated. Check Your games.');
  assert.equal(actions.length, 2);
});

test('Phone matchmaking keeps the notice with the row and restores it after a refresh', async () => {
  const {context, app, message} = await playPage();
  const card = {}, root = {};
  app.parentNode = root;
  app.before = node => { node.parentNode = root; };
  context.window.matchMedia = () => ({matches:true});
  context.window.innerHeight = 600;
  let centered = false;
  context.document.getElementById = id => id==='offer-new' ? {
    after(node) { node.parentNode = card; },
    focus() {},
    getBoundingClientRect:() => ({top:472,bottom:580}),
    scrollIntoView({block}) { centered = block==='center'; },
  } : null;
  message.getBoundingClientRect = () => ({top:580,bottom:620});
  context.showTableResult({action:'find'}, {offer_id:'new'});
  assert.equal(message.parentNode, card);
  assert.equal(message.textContent, 'Waiting for more players.');
  assert.equal(centered, true);
  message.parentNode = null;
  context.showTableResult({action:'find'}, {offer_id:'gone'});
  assert.equal(message.parentNode, root);
  assert.equal(message.textContent, 'Table updated. Check Your games.');
});
