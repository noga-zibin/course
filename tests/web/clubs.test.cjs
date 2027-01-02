const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {test} = require('node:test');
const vm = require('node:vm');

function loadClubs(context) {
  context.document.documentElement = {lang:'en-US'};
  vm.runInContext(readFileSync(require.resolve('../../static/shared/activity-timestamp.js'), 'utf8'), context);
  return vm.runInContext(readFileSync(require.resolve('../../static/clubs/clubs.js'), 'utf8'), context);
}

async function clubsContext() {
  const context = vm.createContext({
    location: {pathname:'/clubs', hash:''}, URLSearchParams, setInterval() {},
    window: {addEventListener() {}, BuildPlayStorage:{getItem:async () => null}},
    document: {addEventListener() {}, querySelector:() => ({addEventListener() {}})},
  });
  await loadClubs(context);
  return context;
}

test('club timestamps use compact local labels for Unix seconds and ISO dates', async () => {
  const context = await clubsContext();
  const when = vm.runInContext('when', context);
  const today = new Date();
  today.setHours(12, 34, 56, 0);
  assert.equal(when(today.getTime()/1000), '12:34 PM');
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate()-1);
  assert.equal(when(yesterday.toISOString()), 'Yesterday');
  assert.equal(when(new Date(2020, 0, 2, 12).getTime()/1000), 'Jan 2, 2020');
});

test('club schedules keep the local time on other days without repeating it today', async () => {
  const {scheduledTime} = await clubsContext();
  const today = new Date();
  today.setHours(12, 34, 0, 0);
  assert.equal(scheduledTime(today.toISOString()), '12:34 PM');
  const nextYear = new Date(today.getFullYear()+1, 0, 2, 17, 5);
  const expected = `Jan 2, ${nextYear.getFullYear()}, 5:05 PM`;
  assert.equal(scheduledTime(nextYear.getTime()/1000), expected);
  assert.equal(scheduledTime(nextYear.toISOString()), expected);
  assert.equal(scheduledTime(''), '');
});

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
  const app = {contains:() => false, querySelector:selector => selector==='nav' || selector==='form:focus-within'};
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
    location:{pathname:'/clubs/demo',hash:''}, URLSearchParams, setInterval(handler) { listeners.poll=handler; }, setTimeout() {}, clearTimeout() {},
    window:{matchMedia:() => ({matches:false}), addEventListener(name,handler) { listeners[name]=handler; },
      BuildPlayStorage:{getItem:async key => key.includes('accounts.')?'[{"id":"user","password":"test","account_type":"club"}]':'user'}},
    document:{addEventListener(name, handler) { listeners[name]=handler; },querySelector:selector => nodes[selector]},
    fetch:async (_url, init) => Response.json(init.method==='POST' ? {id:'demo'} : data),
  });
  await loadClubs(context);
  vm.runInContext("tab='Play'; app.innerHTML=dashboard()", context);
  assert.match(app.innerHTML, /Play a clubmate/);
  game.innerHTML = app.innerHTML.match(/<select name="game">([\s\S]*?)<\/select>/)[1];
  target.innerHTML = app.innerHTML.match(/<select name="target">([\s\S]*?)<\/select>/)[1];
  async function focus() {
    listeners.focus();
    await new Promise(resolve => setImmediate(resolve));
  }
  return {focus, data, context, game, size, target, app, message, listeners, nodes};
}

async function quickNotesPage() {
  const page = await playPage();
  const {context, app, nodes} = page;
  const field = '[data-form=chat] input';
  let html;
  Object.defineProperty(app, 'innerHTML', {
    get() { return html; },
    set(value) {
      html=value;
      context.document.activeElement=context.document.body;
      nodes['#open-tables']=html.includes('id="open-tables"') ? {
        id:'open-tables', focus() { context.document.activeElement=this; },
        after(node) { node.previousElementSibling=this; },
      } : null;
      nodes[field]=html.includes('data-form="chat"')
        ? {value:'', replaceWith(draft) { nodes[field]=draft; }} : null;
    },
  });
  vm.runInContext("tab='Home'; app.innerHTML=dashboard()", context);
  return {...page, input:() => nodes[field]};
}

test('a successful Quick note stays cleared when the dashboard read fails and is retried', async () => {
  const {context, input, app, data} = await quickNotesPage();
  input().value='After dinner?';
  const fetch = context.fetch;
  context.fetch = async () => Response.json({detail:'Please wait'}, {status:429});
  await assert.rejects(context.update({action:'chat', text:input().value}), /Please wait/);
  assert.equal(input().value, 'After dinner?');

  context.fetch = async (url, init) => {
    if (init.method==='GET') throw Error('Offline');
    data.chat.push({author:'me', text:JSON.parse(init.body).text});
    return fetch(url, init);
  };
  await assert.rejects(context.update({action:'chat', text:input().value}), /Offline/);
  assert.equal(input().value, '');
  context.fetch = fetch;
  await context.refresh();
  assert.match(app.innerHTML, /After dinner\?/);
  assert.equal(input().value, '');
});

test('a new Quick note typed while posting survives only for the same membership', async () => {
  const {context, input, data} = await quickNotesPage();
  input().value='First';
  const fetch = context.fetch;
  context.fetch = async (url, init) => {
    if (init.method==='POST') input().value='Second';
    return fetch(url, init);
  };
  await context.update({action:'chat', text:'First'});
  assert.equal(input().value, 'Second');

  // Leaving and rejoining gives the same account a different club member ID.
  data.members.rejoined=data.members.me;
  delete data.members.me;
  data.member='rejoined';
  await context.refresh({quiet:true});
  await context.refresh();
  assert.equal(input().value, '');
});

test('an interrupted account storage refresh preserves Quick notes until access is denied', async () => {
  const {context, listeners, input, message} = await quickNotesPage();
  input().value='Draft';
  async function storageRefresh() {
    listeners.storage({key:'buildplay.clubs.accounts.v1'});
    await new Promise(resolve => setImmediate(resolve));
  }
  context.fetch = async () => { throw Error('Offline'); };
  await storageRefresh();
  assert.equal(input()?.value, 'Draft');
  assert.match(message.textContent, /Could not refresh/);
  context.fetch = async () => Response.json({detail:'Server busy. Please retry'}, {status:429});
  await storageRefresh();
  assert.equal(input()?.value, 'Draft');
  context.fetch = async () => Response.json({detail:'Access denied'}, {status:403});
  await storageRefresh();
  assert.equal(input(), null);
});

test('a failed Home focus refresh keeps a Quick note started during the read', async () => {
  const {context, app, focus, input, message} = await quickNotesPage();
  app.querySelector = selector => selector==='nav';
  context.fetch = async () => {
    input().value='New draft';
    throw Error('Offline');
  };
  await focus();
  assert.equal(input()?.value, 'New draft');
  assert.match(message.textContent, /Your draft is still here/);
});

test('midnight updates join times and scheduled clocks without redrawing preserved rows', async () => {
  for (const tab of ['Members','Home']) {
    const {context,app,data,listeners}=await playPage();
    const joined=new Date();
    joined.setHours(12,34,0,0);
    const tomorrow=new Date(joined);
    tomorrow.setDate(joined.getDate()+1);
    data.members.other.joined=joined.getTime()/1000;
    data.tables=[{id:'board',players:['me','other'],game:data.games.a,deadline:tomorrow.toISOString()}];
    vm.runInContext(`tab='${tab}'`,context);
    await context.refresh();
    const stamp=app.innerHTML.match(/(?:joined |Move due )(?:<time datetime="([^"]+)"([^>]*)>)?([^<]+)/);
    assert.ok(stamp);
    const [,dateTime,attributes='',textContent]=stamp;
    const node={dateTime,textContent,hasAttribute:name=>attributes.includes(name)};
    assert.equal(node.textContent,tab==='Members' ? '12:34 PM' : context.scheduledTime(tomorrow.toISOString()));
    app.querySelectorAll=selector=>selector==='time[datetime]' && dateTime ? [node] : [];
    // Home skips dashboard polling while the Quick note is focused.
    app.querySelector=selector=>selector==='nav' || (tab==='Home' && selector==='form:focus-within');
    const focused=context.document.activeElement={};
    Object.defineProperty(app,'innerHTML',{set() { context.document.activeElement=null; }});
    context.Date=class extends Date {
      constructor(...args) { super(...(args.length ? args : [tomorrow.getTime()])); }
    };
    listeners.poll();
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(node.textContent,tab==='Members' ? 'Yesterday' : '12:34 PM');
    assert.equal(context.document.activeElement,focused);
  }
});

test('Members polling keeps focus on activity changes but updates roles and controls', async () => {
  const {context, app, data, listeners} = await playPage();
  data.role=data.members.me.role='admin';
  Object.assign(data.members.other, {role:'member', joined:100, played:0});
  vm.runInContext("tab='Members'", context);
  await context.refresh();
  let html=app.innerHTML;
  assert.match(html, /data-action="remove" data-id="other"/);
  const remove=context.document.activeElement={};
  Object.defineProperty(app, 'innerHTML', {
    set(value) { html=value; context.document.activeElement=null; },
  });
  data.members.other.played=200;
  listeners.poll();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(context.document.activeElement, remove);
  data.members.other.role='director';
  listeners.poll();
  await new Promise(resolve => setImmediate(resolve));
  assert.match(html, /director · joined/);
  assert.doesNotMatch(html, /data-action="remove"/);
});

test('Standings keeps the focused filter in sync with refreshed seasons and game choices', async () => {
  const {context, app, data, nodes, listeners} = await playPage();
  const row={name:'Me',wins:1,draws:0,losses:0,points:3};
  data.rankings={all:[row],a:[{...row,elo:1212}],b:[]};
  data.latest='first';
  app.querySelectorAll=()=>[];
  let html;
  Object.defineProperty(app,'innerHTML',{
    get() { return html; },
    set(value) {
      html=value;
      context.document.activeElement=null;
      nodes['[name=filter]']={name:'filter',closest:()=>null,focus() { context.document.activeElement=this; }};
      nodes['#standings-table']={};
    },
  });
  vm.runInContext("tab='Standings'",context);
  await context.refresh();
  assert.match(app.innerHTML,/data-action="history" data-id="first"/);
  nodes['[name=filter]'].focus();
  data.latest='second';
  listeners.storage({key:'buildplay.clubs.accounts.v1'});
  await new Promise(resolve=>setImmediate(resolve));
  const filter=nodes['[name=filter]'];
  assert.equal(context.document.activeElement,filter);
  filter.value='a';
  listeners.change({target:filter});
  assert.match(nodes['#standings-table'].innerHTML,/<td>1212<\/td>/);
  assert.match(app.innerHTML,/data-action="history" data-id="second"/);

  data.rankings.a[0].elo=1224;
  listeners.poll();
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(nodes['#standings-table'].innerHTML,/<td>1224<\/td>/);
  assert.equal(context.document.activeElement,filter);

  data.latest='third';
  listeners.poll();
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(app.innerHTML,/data-action="history" data-id="third"/);
  assert.equal(context.document.activeElement,nodes['[name=filter]']);

  delete data.games.a;
  delete data.rankings.a;
  await context.refresh({quiet:true});
  assert.doesNotMatch(app.innerHTML,/<option value="a"/);
  assert.match(app.innerHTML,/<option value="all" selected>All games<\/option>/);
  assert.match(app.innerHTML,/<th>Pts<\/th>.*<td>3<\/td>/);
  assert.equal(context.document.activeElement,nodes['[name=filter]']);
});

test('Standings polling keeps focus on Show latest season when Earlier season is also available', async () => {
  const {context, app, data, nodes, listeners} = await playPage();
  data.rankings={all:[]};
  data.latest='cup';
  const doc=context.document;
  doc.querySelectorAll=app.querySelectorAll=()=>[];
  doc.getElementById=()=>null;
  Object.defineProperty(app,'innerHTML',{set(html) {
    doc.activeElement=null;
    for (const action of ['history','latest']) {
      const id=html.match(new RegExp(`data-action="${action}" data-id="([^"]+)"`))?.[1];
      nodes[`[data-action=${action}]`]=id && {dataset:{action,id},focus() { doc.activeElement=this; }};
    }
  }});
  vm.runInContext("tab='Standings'",context);
  await context.refresh();
  const fetch=context.fetch;
  context.fetch=async (url,init)=>url.endsWith('/season/cup') ? Response.json({
    id:'cup',previous:'first',name:'Cup',game:data.games.a,status:'completed',ended:100,
    format:'knockout',clock:0,entrants:['me','other'],groups:[],
  }) : fetch(url,init);
  listeners.click({target:{closest:()=>nodes['[data-action=history]']}});
  await new Promise(resolve=>setImmediate(resolve));
  for (const id of ['second','third']) {
    data.latest=id;
    listeners.poll();
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(nodes['[data-action=history]'].dataset.id,'first');
    assert.equal(nodes['[data-action=latest]'].dataset.id,id);
    if (id==='second') nodes['[data-action=latest]'].focus();
  }
  assert.equal(doc.activeElement,nodes['[data-action=latest]']);
});

test('a late Members poll failure leaves a newly opened Manage form intact', async () => {
  const {context, app, data, listeners} = await playPage();
  data.role=data.members.me.role='admin';
  data.analytics={};
  vm.runInContext("tab='Members'", context);
  await context.refresh();
  context.fetch = async () => {
    vm.runInContext("tab='Manage'; app.innerHTML=dashboard()", context);
    throw Error('Offline');
  };
  listeners.poll();
  await new Promise(resolve => setImmediate(resolve));
  assert.match(app.innerHTML, /data-form="profile"/);
});

async function managePage() {
  const page=await playPage();
  const {context, data, app}=page;
  data.role='admin';
  data.analytics={};
  app.querySelectorAll=()=>[];
  vm.runInContext("tab='Manage'", context);
  await context.refresh();
  assert.match(app.innerHTML, /data-form="profile"/);
  return page;
}

test('checking an invitation keeps Manage on a temporary failure but clears it on private club removal', async () => {
  const {context, app, data, message}=await managePage();
  data.profile.privacy='private';
  await context.refresh();
  const dashboard=app.innerHTML;
  assert.match(dashboard,/data-action="invite"/);
  context.document.querySelectorAll=()=>[];
  context.fetch=async ()=>Response.json({detail:'Try later.'},{status:503});
  await context.run(context.invitation);
  assert.equal(message.textContent,'Try later.');
  assert.equal(app.innerHTML,dashboard);

  context.fetch=async ()=>Response.json({detail:'Ask the organizer for an invite.'},{status:404});
  await context.run(context.invitation);
  assert.match(app.innerHTML,/Ask the organizer for an invite/);
  assert.doesNotMatch(app.innerHTML,/data-action="invite"|data-form="profile"/);
});

test('a refused invitation refreshes access controls without losing Home or Play drafts', async () => {
  for (const home of [true,false]) {
    const {context, app, data, input, target}=home ? await quickNotesPage() : await playPage();
    // A public club becomes private on Home. On Play the admin is demoted.
    data.role=home ? 'member' : 'admin';
    data.profile.privacy=home ? 'public' : 'private';
    await context.refresh();
    assert.match(app.innerHTML,/Invite members/);
    if (!home) assert.match(app.innerHTML,/data-id="Manage"/);
    const hero={}, nav={};
    if (home) input().value='Draft';
    else {
      target.value='other';
      app.querySelector=selector=>selector==='.hero' ? hero : selector==='nav' ? nav : null;
      Object.defineProperty(app,'innerHTML',{set() { assert.fail('Replaced the Play form'); }});
    }
    data.role='member';
    data.profile.privacy='private';
    await assert.rejects(context.invitation(),/Only the owner and admins/);
    const html=home ? app.innerHTML : hero.outerHTML+nav.outerHTML;
    assert.match(html,/Invite only/);
    assert.doesNotMatch(html,/Invite members|data-id="Manage"/);
    assert.equal(home ? input().value : target.value,home ? 'Draft' : 'other');
  }
});

test('a Play access refresh keeps keyboard focus on the same section or the current one if removed', async () => {
  for (const section of ['Events','Manage']) {
    const {context,app,data,nodes}=await playPage();
    data.role='admin';
    data.profile.privacy='private';
    await context.refresh();
    assert.match(app.innerHTML,/data-id="Manage"/);
    const doc=context.document;
    doc.body={};
    const nav={set outerHTML(html) {
      assert.doesNotMatch(html,/data-id="Manage"/);
      doc.activeElement=doc.body;
      nodes['#club-sections']={querySelector(selector) {
        const id=selector==='[aria-current]' ? html.match(/data-id="(\w+)" aria-current/)?.[1]
          : selector.match(/data-id="(\w+)"/)?.[1];
        return html.includes(`data-id="${id}"`) ? {focus() { doc.activeElement=this; },id} : null;
      }};
    }};
    app.querySelector=selector=>selector==='nav' ? nav : {};
    doc.activeElement={dataset:{action:'tab',id:section},closest:selector=>selector==='nav' && nav};
    data.role='member';
    await context.refresh({quiet:true});
    assert.equal(doc.activeElement.id,section==='Manage' ? 'Play' : section);
  }
});

test('a denied reset or follow-up read clears stale Manage controls and focuses retry', async () => {
  for (const status of [403,404,503]) {
    const {context,app,data,nodes,message}=await managePage();
    data.profile.privacy='private';
    await context.refresh();
    assert.match(app.innerHTML,/Reset link/);
    const doc=context.document;
    doc.querySelectorAll=()=>[];
    const retry=nodes['[data-action=refresh]']={focus() { doc.activeElement=this; }};
    const card=nodes['#invitations']={id:'invitations',after() {},focus() { doc.activeElement=this; },
      getBoundingClientRect:()=>({top:10,bottom:100})};
    message.getBoundingClientRect=()=>({top:110,bottom:150});
    const trigger={dataset:{action:'rotate'},closest:selector=>selector==='#invitations' && card};
    let release,earlier;
    if (status===403) {
      context.fetch=()=>new Promise(resolve=>{release=resolve;});
      earlier=context.refresh({quiet:true});
      await new Promise(resolve=>setImmediate(resolve));
    }
    context.fetch=async (_url,init)=>status===404 && init.method==='POST'
      ? Response.json({id:'demo'}) : Response.json({detail:'Reset unavailable.'},{status});
    await context.run(()=>context.update({action:'rotate'}),trigger);
    if (earlier) {
      release(Response.json({...data,notice:'Earlier admin read'}));
      await earlier;
    }
    if (status===503) {
      assert.match(app.innerHTML,/Reset link/);
      assert.equal(doc.activeElement,card);
      assert.equal(message.textContent,'Reset unavailable.');
    } else {
      assert.match(app.innerHTML,/Reset unavailable\..*Try again/s);
      assert.doesNotMatch(app.innerHTML,/Reset link|data-form="profile"|Earlier admin read/);
      assert.equal(doc.activeElement,retry);
    }
  }
});

test('Reset link only revokes private invitations, even if privacy changes during the reset', async () => {
  const {context, app, data, message}=await managePage();
  for (const privacy of ['public','approval']) {
    data.profile.privacy=privacy;
    await context.refresh();
    assert.doesNotMatch(app.innerHTML,/Reset link/);
    assert.match(app.innerHTML,/data-action="invite"/);
  }
  data.profile.privacy='private';
  await context.refresh();
  assert.match(app.innerHTML,/Reset link/);
  data.profile.privacy='public';
  await context.update({action:'rotate'});
  assert.match(message.textContent,/club address is unchanged/);
  assert.doesNotMatch(app.innerHTML,/Reset link/);
});

test('saving a pinned notice keeps edited settings and refreshes untouched fields', async () => {
  const {context, app} = await managePage();
  const description={name:'description', defaultValue:'Old rules', value:'New rules'};
  const profile={dataset:{form:'profile'}, elements:[
    description,
    {name:'color', options:[{value:'pine',defaultSelected:true}], value:'blue'},
    {name:'privacy', options:[{value:'public',defaultSelected:true}], value:'public'},
    {name:'publish', type:'checkbox', defaultChecked:true, checked:false},
  ]};
  const notice={dataset:{form:'notice'}, elements:[{name:'text', defaultValue:'', value:'  Tonight  '}]};
  const fields={description:{}, color:{}, privacy:{value:'private'}, publish:{checked:true}, text:{value:'Tonight'}};
  app.querySelectorAll=()=>[profile,notice];
  app.querySelector=selector=>selector.startsWith('form[') ? {elements:{namedItem:name=>fields[name]}} : true;
  await context.update({action:'notice', text:'  Tonight  '},notice);
  assert.equal(fields.description.value,'New rules');
  assert.equal(fields.color.value,'blue');
  assert.equal(fields.privacy.value,'private');
  assert.equal(fields.publish.checked,false);
  assert.equal(fields.text.value,'Tonight');
});

test('a settings save survives an interrupted read and a later announcement save', async () => {
  const {context, data, app} = await managePage();
  const description={name:'description', defaultValue:'Old rules', value:'New rules'};
  const publish={name:'publish', type:'checkbox', defaultChecked:false, checked:true};
  const profile={dataset:{form:'profile'}, elements:[description,publish]};
  const fetch=context.fetch;
  context.fetch=async (url,init)=>{
    if (init.method==='GET') throw Error('Offline');
    data.profile=JSON.parse(init.body).profile;
    return fetch(url,init);
  };
  await assert.rejects(context.update({action:'profile',profile:{
    name:'Club', description:description.value, publish:publish.checked,
  }},profile), /Offline/);
  assert.equal(data.profile.publish,true);

  // The organizer undoes the rules edit while another admin disables publishing.
  description.value='Old rules';
  data.profile.publish=false;
  const fields={description:{value:data.profile.description}, publish:{checked:data.profile.publish}};
  app.querySelectorAll=()=>[profile];
  app.querySelector=()=>({elements:{namedItem:name=>fields[name]}});
  context.fetch=fetch;
  await context.update({action:'notice',text:'Tonight'});
  assert.equal(fields.description.value,'Old rules');
  assert.equal(fields.publish.checked,false);
});

test('a transient account refresh keeps Manage forms but access denial removes them', async () => {
  const {context, app, listeners, message} = await managePage();
  const form=app.innerHTML;
  async function storageRefresh(status) {
    context.fetch=async () => Response.json({detail:'Refresh failed'}, {status});
    listeners.storage({key:'buildplay.clubs.accounts.v1'});
    await new Promise(resolve => setImmediate(resolve));
  }
  await storageRefresh(429);
  assert.equal(app.innerHTML,form);
  assert.match(message.textContent,/Could not refresh/);
  await storageRefresh(403);
  assert.doesNotMatch(app.innerHTML, /data-form="profile"/);
  assert.match(app.innerHTML,/Refresh failed/);
});

test('Manage recovers from a failed storage read with current publishing and access', async () => {
  const {context, app, data, listeners} = await managePage();
  data.profile={name:'Club', description:'Rules', publish:true};
  await context.refresh();
  const profile={dataset:{form:'profile'}, elements:[
    {name:'description', defaultValue:'Rules', value:'Draft'},
    {name:'publish', type:'checkbox', defaultChecked:true, checked:true},
  ]};
  const fields={description:{value:'Rules'}, publish:{checked:false,focus() { context.document.activeElement=this; }}};
  context.document.activeElement=profile.elements[1];
  app.querySelectorAll=()=>[profile];
  app.querySelector=selector=>selector==='nav' || (data.role==='admin' && {elements:{namedItem:name=>fields[name]}});
  async function storageRefresh() {
    listeners.storage({key:'buildplay.clubs.accounts.v1'});
    await new Promise(resolve => setImmediate(resolve));
  }
  const fetch=context.fetch;
  context.fetch=async () => { throw Error('Offline'); };
  await storageRefresh();
  assert.match(app.innerHTML,/Copy HTML/);

  context.fetch=fetch;
  data.profile.publish=false;
  await storageRefresh();
  assert.doesNotMatch(app.innerHTML,/Copy HTML/);
  assert.equal(fields.publish.checked,false);
  assert.equal(context.document.activeElement,fields.publish);
  assert.equal(fields.description.value,'Draft');

  // A demoted admin still receives a successful dashboard with the same member ID.
  data.role=data.members.me.role='member';
  data.analytics=null;
  await storageRefresh();
  assert.doesNotMatch(app.innerHTML,/data-form="profile"|data-id="Manage"/);
  assert.match(app.innerHTML,/data-form="chat"/);
});

test('a rejected settings save keeps the draft and applies publishing changes read during the POST', async () => {
  const {context, app, data} = await managePage();
  data.profile={name:'Club', group:'', publish:true};
  await context.refresh();
  const group={name:'group', defaultValue:'', value:'http://example.org'};
  const profile={dataset:{form:'profile'}, elements:[
    group, {name:'publish', type:'checkbox', defaultChecked:true, checked:true},
  ]};
  const fields={group:{value:'', focus() { context.document.activeElement=this; }}, publish:{}};
  app.querySelectorAll=()=>[profile];
  app.querySelector=selector=>{
    if (selector==='nav') return true;
    fields.publish.checked=/name="publish" checked/.test(app.innerHTML);
    return {elements:{namedItem:name=>fields[name]}};
  };
  const fetch=context.fetch;
  context.fetch=async (url,init)=>{
    if (init.method==='GET') return fetch(url,init);
    data.profile.publish=false;
    await context.refresh({quiet:true});
    assert.match(app.innerHTML,/Copy HTML/);
    context.document.activeElement=group;
    group.value='https://example.org';
    return Response.json({detail:'Use a full https group link.'},{status:422});
  };
  const body={action:'profile',profile:{...data.profile,group:group.value}};
  await assert.rejects(context.update(body,profile), /https group link/);
  assert.doesNotMatch(app.innerHTML,/Copy HTML/);
  assert.equal(fields.publish.checked,false);
  assert.equal(fields.group.value,'https://example.org');
  assert.equal(context.document.activeElement,fields.group);
});

test('a rejected Manage save keeps the last successful settings read through throttling but not access denial', async () => {
  for (const status of [429,403]) {
    const {context,app,data,listeners,message}=await managePage();
    data.profile={name:'Club',publish:true};
    await context.refresh();
    const body={action:'profile',profile:{...data.profile,group:'http://example.org'}};
    const fetch=context.fetch;
    context.fetch=async (url,init)=>{
      if (init.method==='GET') return fetch(url,init);
      data.profile.publish=false;
      await context.refresh({quiet:true});
      assert.match(app.innerHTML,/name="publish" checked/);
      context.fetch=async ()=>Response.json({detail:'Refresh failed'},{status});
      listeners.storage({key:'buildplay.clubs.accounts.v1'});
      await new Promise(resolve=>setImmediate(resolve));
      return Response.json({detail:'Use a full https group link.'},{status:422});
    };
    await assert.rejects(context.update(body,{dataset:{form:'profile'}}),/https group link/);
    if (status===429) {
      assert.match(message.textContent,/Could not refresh/);
      assert.match(app.innerHTML,/name="publish"/);
      assert.doesNotMatch(app.innerHTML,/name="publish" checked|Copy HTML/);
    } else {
      assert.match(app.innerHTML,/Refresh failed/);
      assert.doesNotMatch(app.innerHTML,/data-form="profile"/);
    }
  }
});

test('access denied by the Manage save overrides deferred and in-flight admin dashboards', async () => {
  for (const [status,inFlight] of [[403,false],[401,true]]) {
    const {context,app,data}=await managePage();
    const fetch=context.fetch;
    let pendingRead,release;
    context.fetch=async (url,init)=>{
      if (init.method==='GET') return fetch(url,init);
      data.notice='Another organizer';
      await context.refresh({quiet:true});
      assert.doesNotMatch(app.innerHTML,/Another organizer/);
      if (inFlight) {
        context.fetch=()=>new Promise(resolve=>{release=resolve;});
        pendingRead=context.refresh({quiet:true});
        await new Promise(resolve=>setImmediate(resolve));
      }
      return Response.json({detail:'Access denied'},{status});
    };
    await assert.rejects(context.update({action:'notice',text:'Draft'},{dataset:{form:'notice'}}),/Access denied/);
    assert.match(app.innerHTML,/Access denied/);
    if (inFlight) {
      release(Response.json(data));
      await pendingRead;
      assert.match(app.innerHTML,/Access denied/);
    }
    assert.doesNotMatch(app.innerHTML,/Another organizer|data-id="Manage"|data-form="profile"/);
  }
});

test('a failed Manage save cannot restore an earlier admin read after demotion', async () => {
  const {context, app, data} = await managePage();
  const fetch=context.fetch;
  context.fetch=async (url,init)=>{
    if (init.method==='GET') return fetch(url,init);
    data.notice='Another organizer';
    await context.refresh({quiet:true});
    data.role=data.members.me.role='member';
    data.analytics=null;
    await context.refresh({quiet:true});
    assert.doesNotMatch(app.innerHTML,/data-id="Manage"/);
    return Response.json({detail:'Admin required.'},{status:403});
  };
  await assert.rejects(context.update({action:'notice',text:'Draft'},{dataset:{form:'notice'}}), /Admin required/);
  assert.doesNotMatch(app.innerHTML,/data-id="Manage"/);
  assert.match(app.innerHTML,/data-form="chat"/);
});

test('a quiet recovery uses the submitted notice even when the server returns to its old value', async () => {
  const {context, app, data} = await managePage();
  data.notice='Today';
  await context.refresh();
  const text={name:'text', defaultValue:'Today', value:'Tomorrow'};
  const notice={dataset:{form:'notice'}, elements:[text]};
  let visible=text;
  Object.defineProperty(app,'innerHTML',{set(html) {
    visible={value:html.match(/<textarea name="text"[^>]*>([^<]*)<\/textarea>/)[1]};
  }});
  app.querySelectorAll=()=>[notice];
  app.querySelector=selector=>selector==='nav' || {elements:{namedItem:()=>visible}};
  const fetch=context.fetch;
  context.fetch=async (url,init)=>{
    data.notice=JSON.parse(init.body).text;
    context.fetch=fetch;
    await context.refresh({quiet:true});
    assert.equal(visible,text);
    context.fetch=async () => { throw Error('Offline'); };
    return fetch(url,init);
  };
  await assert.rejects(context.update({action:'notice',text:text.value},notice), /Offline/);
  assert.equal(visible.value,'Tomorrow');
  data.notice='Today';
  context.fetch=fetch;
  await context.refresh({quiet:true});
  assert.equal(visible.value,'Today');
});

test('Manage preserves a draft notice during a settings save and typing during its own save', async () => {
  const {context, app} = await playPage();
  const field={name:'text', defaultValue:'Today', value:'Tomorrow'};
  const form={dataset:{form:'notice'}, elements:[field]};
  const next={value:'Today', focus() { context.document.activeElement=this; }};
  app.querySelector=()=>({elements:{namedItem:()=>next}});
  context.restoreManageDraft(form,{action:'profile',profile:{}},field);
  assert.equal(next.value,'Tomorrow');
  assert.equal(context.document.activeElement,next);
  field.value='';
  context.restoreManageDraft(form,{action:'notice',text:'Tomorrow'});
  assert.equal(next.value,'');
});

test('a withdrawn challenge disappears after a rejected action without losing either draft', async () => {
  for (const home of [false, true]) {
    const {context, app, data, nodes, target, input} = home ? await quickNotesPage() : await playPage();
    data.offers.push({id:'incoming', game:data.games.a, players:['other'], host:'other',
      target:'me', clock:3600, size:2, expires:100});
    await context.refresh({keepPlayDraft:true});
    const tables=() => home ? app.innerHTML : nodes['#play-offers'].innerHTML;
    assert.match(tables(), /data-action="accept"/);
    assert.match(tables(), /data-action="cancel_table"/);
    const form=app.innerHTML;
    if (home) input().value='Unsent note';
    else target.value='other';
    const doc=context.document;
    doc.activeElement=doc.body={};
    nodes['#open-tables']={focus() { doc.activeElement=this; }};
    const requests=[];
    context.fetch=async (_url, init) => {
      requests.push(init.method);
      if (init.method==='POST') return Response.json({detail:'Table unavailable.'}, {status:404});
      return Response.json({...data, offers:[]});
    };
    await assert.rejects(context.update({action:home?'accept':'cancel_table', target:'incoming'}), /Table unavailable/);
    assert.deepEqual(requests, ['POST','GET']);
    assert.match(tables(), /No open tables/);
    assert.doesNotMatch(tables(), /data-action="(accept|cancel_table)"/);
    assert.equal(doc.activeElement, nodes['#open-tables']);
    if (home) assert.equal(input().value, 'Unsent note');
    else {
      assert.equal(app.innerHTML, form);
      assert.equal(target.value, 'other');
    }
  }
});

test('a quiet Home refresh keeps the same challenge action until that offer disappears', async () => {
  const {context, app, data, listeners, nodes} = await quickNotesPage();
  const offer={id:'one',game:data.games.a,players:['other'],host:'other',target:'me',clock:3600,size:2,expires:100};
  data.offers=[offer];
  await context.refresh();
  const doc=context.document;
  context.window.innerHeight=720;
  const scrolls=[];
  const decline={dataset:{action:'cancel_table',id:'one'},focus() { doc.activeElement=this; },
    getBoundingClientRect:()=>({top:730,bottom:774})};
  doc.activeElement={dataset:decline.dataset,getBoundingClientRect:()=>({top:656,bottom:700})};
  doc.getElementById=id=>id==='offer-one' && app.innerHTML.includes('id="offer-one"') ? {
    offsetHeight:132,scrollIntoView:({block})=>scrolls.push(block),
    querySelector:selector=>selector==='[data-action=cancel_table]' ? decline : null,
  } : null;
  data.offers.unshift({...offer,id:'two',clock:86400});
  listeners.storage({key:'buildplay.clubs.accounts.v1'});
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(app.innerHTML,/id="offer-two".*id="offer-one"/s);
  assert.equal(doc.activeElement,decline);
  assert.deepEqual(scrolls,['nearest']);

  data.offers.pop();
  await context.refresh({quiet:true});
  assert.doesNotMatch(app.innerHTML,/id="offer-one"/);
  assert.equal(doc.activeElement,nodes['#open-tables']);
  assert.deepEqual(scrolls,['nearest']);
});

test('a storage read superseding Home conflict recovery keeps the phone error beside the focused tables', async () => {
  const {context, app, data, nodes, input, listeners, message} = await quickNotesPage();
  data.offers=[{id:'incoming', game:data.games.a, players:['other'], host:'other',
    target:'me', clock:3600, size:2, expires:100}];
  await context.refresh();
  assert.match(app.innerHTML, /data-action="accept"/);
  input().value='Unsent note';
  const doc=context.document;
  doc.activeElement=doc.body={};
  const tables=nodes['#open-tables'];
  doc.querySelectorAll=()=>[];
  doc.getElementById=id=>nodes['#'+id];
  Object.defineProperty(nodes,'#open-tables:focus',{get:()=>doc.activeElement===tables ? tables : null});
  app.contains=node=>node.previousElementSibling===nodes['#open-tables'];
  context.window.matchMedia=()=>({matches:true});
  context.window.innerHeight=320;
  let scrolled;
  tables.getBoundingClientRect=()=>({top:15,bottom:310});
  tables.scrollIntoView=()=>{scrolled=tables;};
  message.getBoundingClientRect=()=>({top:328,bottom:370});
  message.scrollIntoView=()=>{scrolled=message;};
  let release;
  const storageRead=new Promise(resolve=>{release=resolve;});
  const requests=[];
  context.fetch=async (_url, init) => {
    requests.push(init.method);
    if (init.method==='POST') return Response.json({detail:'Table unavailable.'}, {status:409});
    if (requests.length===2) {
      listeners.storage({key:'buildplay.clubs.accounts.v1'});
      return Response.json({...data, offers:[]});
    }
    return storageRead;
  };
  await context.run(()=>context.update({action:'accept', target:'incoming'}));
  assert.equal(message.textContent,'Table unavailable.');
  assert.equal(message.previousElementSibling,tables);
  assert.equal(scrolled,message);
  assert.equal(doc.activeElement,tables);
  release(Response.json({...data, offers:[]}));
  await new Promise(resolve=>setImmediate(resolve));
  assert.deepEqual(requests,['POST','GET','GET']);
  assert.match(app.innerHTML, /No open tables/);
  assert.doesNotMatch(app.innerHTML, /data-action="accept"/);
  assert.equal(input().value,'Unsent note');
  assert.equal(doc.activeElement,nodes['#open-tables']);
  assert.notEqual(nodes['#open-tables'],tables);
  assert.equal(message.previousElementSibling,nodes['#open-tables']);
  assert.equal(message.hidden,false);
});

test('table exit confirmations distinguish the host, recipient and seated player', async () => {
  const {context, data, message} = await playPage();
  for (const [host, target, expected] of [
    ['me','other','Challenge withdrawn.'], ['other','me','Challenge declined.'],
    ['me','','Table closed.'], ['other','','Left table.'],
  ]) {
    data.offers=[{id:'table', game:data.games.a, players:target?[host]:['me','other'],
      host, target, clock:3600, size:target?2:4, expires:100}];
    await context.refresh({keepPlayDraft:true});
    data.offers=[];
    await context.update({action:'cancel_table', target:'table'});
    assert.equal(message.textContent, expected);
  }
});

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

test('changing pace while replacing a dropped game still requires a new opponent', async () => {
  const {data, target, game, size, focus, listeners} = await playPage();
  target.value='other';
  delete data.members.other;
  delete data.games.a;
  await focus();
  assert.match(target.innerHTML, /Choose another opponent/);
  assert.equal(size.innerHTML, '');
  // The removed game leaves an empty seat selector and a required opponent placeholder.
  size.value=target.value='';
  target.options=[{remove() {}}];
  const form = {elements:{namedItem:name => name==='size' ? size : target}, querySelector:() => ({})};
  listeners.change({target:{name:'clock', form, closest:() => true}});
  size.value='2';
  listeners.change({target:{...game, name:'game', value:'b', form, closest:() => true}});
  assert.equal(target.disabled, false);
  assert.equal(target.required, true);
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
  const {context, app, message, data} = await playPage();
  data.offers.push({id:'new', game:data.games.a, players:['me'], host:'me', clock:60, size:2, expires:100});
  vm.runInContext("tab='Home'; app.innerHTML=dashboard()", context);
  const card = {}, root = {};
  app.parentNode = root;
  app.before = node => { node.parentNode = root; };
  app.contains = node => node.parentNode===card;
  context.window.matchMedia = () => ({matches:true});
  context.window.innerHeight = 600;
  let centered = false;
  let row = {
    id:'offer-new',
    after(node) { node.parentNode=card; node.previousElementSibling=this; },
    focus() { context.document.activeElement=this; },
    getBoundingClientRect:() => ({top:472,bottom:580}),
    scrollIntoView({block}) { centered = block==='center'; },
  };
  context.document.getElementById = id => id===row.id ? row : null;
  message.getBoundingClientRect = () => ({top:580,bottom:620});
  context.showTableResult({action:'find'}, {offer_id:'new'});
  assert.equal(message.parentNode, card);
  assert.equal(message.textContent, 'Waiting for more players.');
  assert.equal(centered, true);
  Object.defineProperty(app, 'innerHTML', {set(html) {
    assert.match(html, /id="offer-new"/);
    row={...row};
    message.parentNode=null;
    context.document.activeElement=null;
  }});
  await context.refresh();
  assert.equal(message.parentNode, card);
  assert.equal(message.previousElementSibling, row);
  assert.equal(context.document.activeElement, row);
  assert.equal(message.textContent, 'Waiting for more players.');

  context.showTableResult({action:'find'}, {offer_id:'gone'});
  assert.equal(message.parentNode, root);
  assert.equal(message.textContent, 'Table updated. Check Your games.');
});
