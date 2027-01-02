// The Portal is only opened by ordinary links. No Portal bundles, fonts or game code here.
const $ = s => document.querySelector(s);
const app = $('#app'), modal = $('#dialog'), panel = $('#panel'), message = $('#message');
const storage = window.BuildPlayStorage;
const accountsKey = 'buildplay.clubs.accounts.v1', currentKey = 'buildplay.clubs.current-account.v1';
const transferKey = 'buildplay.clubs.transfer';
const transfer = () => !slug && location.hash==='#transfer' && window.sessionStorage.getItem(transferKey);
const slug = location.pathname.split('/')[2] || '';
const endpoint = '/api/clubs' + (slug ? '/' + encodeURIComponent(slug) : '');
const invite = new URLSearchParams(location.hash.slice(1)).get('invite') || '';
const esc = value => String(value ?? '').replace(/[&<>"']/g, ch => (
  {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const when = (time,style='activity') => BuildPlayTimestamps.formatActivityTimestamp(
  typeof time === 'number' ? time * 1000 : time, document.documentElement.lang, {style});
// Activity labels already show the clock today. For a scheduled start or
// cutoff on another day, players also need the local hour and minute.
function scheduledTime(time) {
  const label=when(time), clock=when(time,'time');
  return label===clock ? label : label+', '+clock;
}
function timeLabel(time,scheduled=false) {
  const label=scheduled ? scheduledTime(time) : when(time);
  if (!label) return '';
  const iso=new Date(typeof time==='number' ? time*1000 : time).toISOString();
  return `<time datetime="${iso}"${scheduled?' data-scheduled=""':''}>${esc(label)}</time>`;
}
// Quiet polls keep unchanged rows, drafts and expanded history in the DOM.
// Refresh their relative dates at local midnight without replacing controls.
let labelDay=BuildPlayTimestamps.calendarDay(new Date());
function refreshTimeLabels() {
  const today=BuildPlayTimestamps.calendarDay(new Date());
  if (today===labelDay) return;
  labelDay=today;
  for (const node of app.querySelectorAll('time[datetime]'))
    node.textContent=node.hasAttribute('data-scheduled') ? scheduledTime(node.dateTime) : when(node.dateTime);
}
const times = {60:'Live · 1 min per move',3600:'1 hour per move',86400:'1 day per move',259200:'3 days per move',0:'No clock'};
const formats = {round:'Round robin',knockout:'Knockout',league:'League'};
const privacy = {private:'Invite only',approval:'Approval required',public:'Open to anyone with the URL'};
const btn = (label, action, id='', cls='') => `<button type="button" class="${cls}" data-action="${action}" data-id="${esc(id)}">${esc(label)}</button>`;
const options = (items, selected='') => Object.entries(items).map(([id,name]) =>
  `<option value="${esc(id)}" ${String(selected) === id ? 'selected' : ''}>${esc(name)}</option>`).join('');
const select = (title, field, items, selected) => `<label>${title}<select name="${field}">${options(items, selected)}</select></label>`;
const input = (title, field, max, value='', attrs='') =>
  `<label>${title}<input name="${field}" maxlength="${max}" value="${esc(value)}" ${attrs}></label>`;
const area = (title, field, max, value='') =>
  `<label>${title}<textarea name="${field}" maxlength="${max}">${esc(value)}</textarea></label>`;
const form = (action, fields, label) => `<form data-form="${action}">${fields}${label ? `<button>${label}</button>` : ""}</form>`;
const card = (title, content, id='') => `<section class="card"${id ? ` id="${esc(id)}" tabindex="-1"` : ''}><h2>${esc(title)}</h2>${content}</section>`;
const line = (title, subtitle, actions='', id='', stamp='') =>
  `<div class="line row"${id ? ` id="${esc(id)}" tabindex="-1"` : ''}><div><b>${esc(title)}</b><p class="hint">${esc(subtitle)}${stamp}</p></div><span class="actions">${actions}</span></div>`;
const actions = buttons => `<div class="actions">${buttons}</div>`;
const hint = text => `<p class="hint">${esc(text)}</p>`;
const migrationHelp = () => transfer() ? '' :
  hint('Already belonged to a club with your BuildPlay login? Open BuildPlay.fun and choose “Move my clubs to a separate login” in the menu.');
const portal = '<a href="/portal" target="_blank" rel="noopener">BuildPlay.fun ↗</a>';
let account, club, tab = 'Home', admin, director, pending = false, sequence = 0, timer;
let history = [], gameFilter = 'all';

// The fragment is never sent with the document request. Remove it before
// rendering links, and don't consume it while a browser is prerendering.
const ownerKey = slug && new URLSearchParams(location.hash.slice(1)).get('claim');
if (ownerKey) window.history.replaceState(null,'',location.pathname);

async function savedAccounts() {
  const list=JSON.parse(await storage.getItem(accountsKey)||'[]');
  if (!Array.isArray(list)) throw Error('Check your saved Clubs accounts.');
  return list.filter(a=>a?.account_type==='club' && a.id && a.password);
}

async function saveLogin(auth) {
  if (auth.account_type!=='club') throw Error('A separate Clubs login is required.');
  const user={...auth,id:auth.user_id||auth.id,linked:auth.linked_accounts||[]};
  const others=(await savedAccounts()).filter(a=>a.id!==user.id);
  await storage.setItem(accountsKey,JSON.stringify([...others,user]));
  await storage.setItem(currentKey,user.id);
  await storage.setItem('buildplay.clubs.available','1');
}

async function acceptClub() {
  await savedAccounts();
  await saveLogin(await api(endpoint+'/claim',{key:ownerKey}));
  location.reload();
}

async function accountDialog() {
  const saved=await savedAccounts();
  const others=saved.filter(a=>a.id!==account?.id);
  dialog('Clubs account',hint('Your Clubs login is separate from BuildPlay.fun.')+
    (account ? '<strong>'+esc(account.display_name)+'</strong>'+
      (account.is_verified ? hint(account.email) : hint('This guest is saved only in this browser.')+btn('Add email','email'))+
      btn('Sign out of Clubs','logout','','quiet') : guest())+
    others.map(a=>btn('Use '+a.display_name,'switch',a.id,'quiet')).join('')+migrationHelp()+portal);
}

function emailDialog() {
  dialog(account?'Save your Clubs account':'Sign in to Clubs',
    form('email',input('Email','email',254,'','required type="email" autocomplete="email"')+
      hint('We’ll send a code for Clubs only. You can use the same email as BuildPlay.fun.'),'Send code'));
}

async function openClub() {
  if (!ownerKey) return refresh();
  const data=await api(endpoint+'/preview',{key:ownerKey});
  const p=data.profile;
  app.innerHTML=`<section class="hero compact ${esc(p.color)}"><div><small class="kicker">Private invitation · ${esc(slug)}</small>
    <h1>${esc(p.name)}</h1><p>${esc(p.description)}</p></div></section>
    <div class="grid">${card('Ready to play',data.games.map(g=>line(g.name+' · '+g.sizes.join(' / ')+' players',g.rules)).join(''))}
    ${card('Pinned note',hint(data.notice)+hint('As owner, you can edit the rules, games and welcome note.'))}
    ${card('Make this club yours',hint('Claiming signs you in as '+data.recipient+' and makes you the owner in Clubs. Your regular BuildPlay sign-in stays separate.')+
      actions(btn('Claim club','claim_club'))+
      hint('Keep this link private. After claiming, use Invite members to share a separate link.')+
      `<p class="hint">Invitation expires ${timeLabel(data.expires,true)}.</p>`)}</div>`;
}

async function login() {
  const [id,list]=await Promise.all([storage.getItem(currentKey),savedAccounts()]);
  return list.find(a=>a.id===id);
}

async function api(url, body, extra={}) {
  const headers = {Accept:'application/json', ...extra};
  if (account) {
    headers['X-User-Id'] = account.id;
    headers['X-User-Password'] = account.password;
  }
  if (body) headers['Content-Type'] = 'application/json';
  const response = await fetch(url, {headers, method:body ? 'POST' : 'GET',
    body:body ? JSON.stringify(body) : undefined, cache:'no-store', credentials:'omit', redirect:'error'});
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = url==='/api/clubs/auth/email/verify' && data?.code==='link_changed'
      ? 'This email and guest cannot be combined. Sign out of Clubs first to use an existing login.'
      : data?.detail || data?.error || data?.message;
    const error=Error(typeof message === 'string' ? message : message?.[0]?.msg || 'Unable to complete that request.');
    error.status=response.status;
    throw error;
  }
  return data;
}

const phoneLayout = () => window.matchMedia('(max-width:730px)').matches;
function notify(text, row) {
  if (modal.open) {
    $('#feedback').textContent = text;
    $('#feedback').scrollIntoView({block:'nearest'});
    return;
  }
  clearTimeout(timer);
  // Invitation notices can cover Settings even in the two-column layout.
  // Keep the status node even if a refresh replaces the dashboard.
  const invitationNotice = row?.id==='invitations' || row?.id==='club-sections';
  const inline = row && (phoneLayout() || invitationNotice);
  if (inline) row.after(message);
  else if (message.parentNode!==app.parentNode) app.before(message);
  message.hidden = false;
  message.textContent = text;
  timer = setTimeout(() => {
    message.hidden = true;
    if (message.parentNode!==app.parentNode) app.before(message);
  }, 4500);
  if (row) {
    row.focus({preventScroll:true});
    const bounds=row.getBoundingClientRect(), notice=message.getBoundingClientRect();
    if (bounds.top<0 || bounds.bottom>notice.top || notice.bottom>window.innerHeight) {
      // A list with other offers can be taller than the phone screen.
      row.scrollIntoView({block:'center'});
      if (inline && (row.id==='open-tables' || invitationNotice))
        message.scrollIntoView({block:'nearest'});
    }
  }
}
function dialog(title, body) {
  delete panel.dataset.private;
  panel.innerHTML = `<h2>${esc(title)}</h2><div class="stack">${body}</div><div class="error" role="alert" id="feedback"></div>`;
  modal.showModal();
}
$('#close').onclick = () => modal.close();
modal.addEventListener('close',()=>{if (!modal.open) panel.replaceChildren();});

function profile(p={}) {
  return input('Club name','name',70,p.name,'required minlength="2"') +
    (!slug ? input('Club address · /clubs/','slug',48,'','required minlength="3" pattern="[a-z0-9][a-z0-9\\-]{1,46}[a-z0-9]" placeholder="brooklyn-board-games"') : '') +
    select('Membership','privacy',privacy,p.privacy) +
    area('Welcome and club rules','description',600,p.description) +
    input('WhatsApp, Facebook or other group link · members only','group',500,p.group,'type="url" placeholder="https://"') +
    select('Club color','color',{pine:'Pine',blue:'Ocean',wine:'Burgundy',plum:'Plum'},p.color) +
    `<label class="check"><input type="checkbox" name="publish" ${p.publish?'checked':''}>Publish player names and standings for embedding</label>`;
}
function guest() {
  return form('guest',input('Display name','display_name',30,'','required autocomplete="nickname"') +
    hint('This Clubs guest stays on this browser. Add email later to play on other devices.'),'Continue as guest') +
    btn('Sign in with email','email','','quiet');
}
function landing(data) {
  const myClubs = data?.clubs.length ? `<section class="my-clubs"><h2>My clubs</h2>
    <div class="grid">${data.clubs.map(c =>
      `<a class="card" href="/clubs/${esc(c.id)}"><small class="kicker">${esc(c.role)}</small><h3>${esc(c.name)} →</h3></a>`).join('')}</div></section>` : '';
  const move=transfer() ? card('Move existing memberships',
    hint('Your memberships, roles and club games will move to the Clubs account you choose here. Your regular BuildPlay account stays separate.')+
    (account ? hint(account.is_verified ? 'Signed in to Clubs as '+account.email :
      'This guest is saved only in this browser. Add email in the Clubs account menu for access on other devices.')+
      btn('Move to '+account.display_name,'transfer_account') : guest())) : '';
  return move + myClubs + `<section class="hero"><div><small class="kicker">Free for every member</small>
    <h1>Keep playing between club nights.</h1>
    <p>Bring your group together for private games, friendly leagues and tournaments. Play live or take a turn when you have time.</p>
    ${btn('Create a club','create')}</div><img src="/static/clubs/board.svg" alt=""></section>
    <div class="grid">${card('Invite your group','<p>Pick your games and share one link or a QR code at your next meetup.</p>')}
    ${card('Find a table','<p>Challenge a friend or get paired with a clubmate. Only seated players can see the board.</p>')}
    ${card('Run a season','<p>Choose a schedule. BuildPlay handles pairings, results and standings. No entry fees.</p>')}</div>`;
}

const person = id => id ? club.members[id]?.name || 'Former member' : 'Bye';
const people = ids => ids.map(person).join(' · ');
const games = (duel=false) => Object.fromEntries(Object.values(club.games).filter(g => !duel || g.sizes.includes(2)).map(g => [g.id,g.name]));
const canManage = role => ['owner','admin'].includes(role);
function dashboard({updateHeader=false}={}) {
  const p = club.profile;
  admin = canManage(club.role);
  director = admin || club.role === 'director';
  const hero = `<section class="hero compact ${esc(p.color)}"><div><small class="kicker">${privacy[p.privacy]}</small>
    <h1>${esc(p.name)}</h1>${p.description ? `<p>${esc(p.description)}</p>` : ''}</div>
    ${club.member && (admin || p.privacy !== 'private') ? btn('Invite members','invite') : ''}</section>`;
  if (!club.member) {
    return hero + `<div class="grid">${club.role === 'pending' ? card('Request sent',hint('Your organizer needs to approve your membership.')+btn('Withdraw request','leave','','quiet')) :
      card('Join this club', account ? btn(p.privacy === 'approval' ? 'Request to join' : 'Join club','join') :
        '<div class="stack">'+guest()+'</div>')}</div>`;
  }
  const views = {Home:home, Play:play, Events:events, Standings:rankings, Members:members};
  if (admin) views.Manage = manage;
  if (!views[tab]) tab='Home';
  const nav = '<nav aria-label="Club sections" id="club-sections" tabindex="-1">' + Object.keys(views).map(name =>
    `<button data-action="tab" data-id="${name}" ${tab===name ? 'aria-current="page"' : ''}>${name}</button>`).join('') +
    '</nav>';
  if (updateHeader) {
    app.querySelector('.hero').outerHTML=hero;
    app.querySelector('nav').outerHTML=nav;
    return;
  }
  return hero + nav + views[tab]();
}
function boardLink(t) {
  return `<a class="btn ${t.turn?'':'quiet'}" target="_blank" rel="noopener" href="/portal?club=${encodeURIComponent(slug)}#match=${esc(t.id)}">Open game ↗</a>`;
}
function boards() {
  return [...club.tables].sort((a,b)=>Number(b.turn)-Number(a.turn)).map(t => {
    const event=club.events.find(e=>e.id===t.event);
    return line((event ? event.name+' · ' : '') + t.game.name + ' · ' + people(t.players.filter(i=>i!==club.member)),
      (t.turn ? 'Your turn' : 'Waiting') + ' · ' + (t.deadline ? 'Move due ' : 'No clock'),
      boardLink(t), 'board-'+t.id, t.deadline ? timeLabel(t.deadline,true) : '');
  }).join('') ||
    hint('No games underway. Open a table or join a competition.');
}
function offers() {
  return club.offers.map(t => line(t.game.name + ' · ' + people(t.players) + (t.target ? ' → '+person(t.target) : ''),
    times[t.clock]+' · '+t.players.length+'/'+t.size+' seats · closes ',
    t.host === club.member || t.target === club.member ?
      (t.host === club.member ? '' : btn('Accept','accept',t.id)) + btn(t.host === club.member ? 'Close' : 'Decline','cancel_table',t.id,'quiet') :
      t.players.includes(club.member) ? btn('Leave table','cancel_table',t.id,'quiet') : btn('Join table','accept',t.id), 'offer-'+t.id,timeLabel(t.expires,true))).join('') || hint('No open tables right now.');
}
function home() {
  const p = club.profile, w=club.week;
  const members = Object.values(club.members).filter(m=>m.role!=='pending').length;
  const turns = club.tables.filter(t=>t.turn).length;
  return `<div class="split"><div class="stack">
    ${club.notice ? '<div class="note">'+esc(club.notice)+'</div>' : ''}
    ${card('Your games',boards()+actions(btn('Find a game','tab','Play')+btn('Refresh','refresh','','quiet')),'your-games')}
    ${card('Open tables',offers(),'open-tables')}
    ${card('Competitions',club.events.map(e=>line(e.name,e.status==='open' ? 'Starts ' : 'In progress',
      btn('View','view_event',e.id,'quiet'),'',e.status==='open' ? timeLabel(e.start,true) : '')).join('') || hint('No scheduled competitions.'))}
    </div><div class="stack">
    ${card('Your last 7 days',`<div class="big">${w.played} played · ${w.wins} won</div><p>${w.draws} drawn · ${w.played-w.wins-w.draws} lost</p>`+hint(turns===1?'1 game needs your move.':turns+' games need your move.')+btn('View standings','tab','Standings','quiet'))}
    ${card('Club details',hint(members===1?'1 member':members+' members')+
      (p.group ? `<a class="btn quiet" href="${esc(p.group)}" target="_blank" rel="noopener noreferrer">Open group ↗</a>` : ''))}
    ${card('Quick notes',club.chat.map(m=>line(person(m.author),m.text)).join('') +
       form('chat',input('Last 10 notes only','text',200,'','required placeholder="Anyone up for a game?"'),'Post') +
       (admin && club.chat.length ? btn('Clear notes','clear','','quiet') : ''))}
    </div></div>`;
}
const findHint='Find pairs you with an open table, preferring similar ratings. If none fits, your table stays open.';
function clubGames() {
  return Object.values(club.games).map(g => line(g.name, g.original+' · version '+g.version+'\n'+g.rules)).join('') || hint('No games selected yet.');
}
function opponents(data) {
  return {'':'Any member', ...Object.fromEntries(Object.entries(data.members)
    .filter(([id,m])=>id!==data.member && m.role!=='pending').map(([id,m])=>[id,m.name]))};
}
function play() {
  const available = Object.values(club.games);
  return `<div class="split"><div class="stack">${card('Play a clubmate',available.length ?
    form('offer',select('Game','game',games())+select('Seats','size',Object.fromEntries(available[0].sizes.map(s=>[s,s])))+
      select('Pace','clock',times,86400)+select('Opponent','target',opponents(club))+
      hint(findHint)+
      '<div class="actions"><button name="find" value="1">Find opponent</button><button class="quiet">Open table</button></div>', '') :
    hint('An organizer can add games under Manage.'))}
    ${card('Open tables',`<div id="play-offers" aria-live="polite">${offers()}</div>`,'open-tables')}</div>
    <div class="stack">${card('Your games',`<div id="play-boards">${boards()}</div>`,'your-games')}${card('Club games',`<div id="play-games">${clubGames()}</div>`)}</div></div>`;
}
function refreshPlayGames() {
  const game=$('[data-form=offer] [name=game]'), size=$('[data-form=offer] [name=size]');
  if (!game || !Object.keys(club.games).length) {
    app.innerHTML=dashboard();
    return;
  }
  // A removed game or seat count must not silently switch a draft to another table.
  const selected=club.games[game.value];
  const valid=selected?.sizes.includes(Number(size.value));
  game.required=true;
  game.innerHTML=(valid?'':'<option value="" disabled selected>Choose a game</option>')+options(games(),valid?game.value:'');
  size.innerHTML=valid?options(Object.fromEntries(selected.sizes.map(s=>[s,s])),size.value):'';
  $('#play-games').innerHTML=clubGames();
}
function pairingStatus(pair, cancelled) {
  if (pair.tiebreak) return 'Two draws. '+person(pair.winner)+' advances as the higher seed.';
  if (pair.result==='bye') return person(pair.winner)+' has a bye.';
  if (pair.result==='forfeit') return person(pair.winner)+' won by forfeit.';
  if (pair.winner) return person(pair.winner)+(pair.replay?' won the replay after a draw.':' won.');
  if (pair.result) return pair.result;
  // Cancellation detaches open boards. Their results never reach the archive.
  if (cancelled) return pair.replay?'Draw · No replay result at cancellation':'No result at cancellation';
  if (pair.replay) return pair.match?'Draw · Replay in progress':'Draw · Preparing replay';
  return pair.match?'Playing':'Preparing board';
}
function pairings(pairs, cancelled=false) {
  return pairs.map(pair=>line(pair.players.map(person).join(' vs '),pairingStatus(pair,cancelled))).join('');
}
function trophy(group, format) {
  if (!group.champion) return '';
  const title='<h3>🏆 '+esc(person(group.champion))+'</h3>';
  if (format==='knockout') return title;
  const winner=group.scores[group.champion];
  const tied=Object.values(group.scores).filter(score=>score.points===winner.points);
  if (tied.length===1) return title;
  return title+hint(tied.some(score=>score!==winner && score.wins===winner.wins)
    ? 'Tied on points and wins. The higher starting seed (No. '+(winner.seed+1)+') won.'
    : 'Tied on points. More wins decided the title.');
}
function competition(e, archive=false) {
  const open=e.status==='open', entered=e.entrants.includes(club.member);
  const controls = [];
  const table=club.tables.find(t=>t.event===e.id);
  if (table) controls.push(boardLink(table));
  if (open) {
    if (entered || e.entrants.length<32) controls.push(btn(entered?'Withdraw':'Register',entered?'withdraw':'register',e.id));
    if (director && e.entrants.length>=2) controls.push(btn('Start now','start',e.id,'quiet'));
    if (director) controls.push(btn('Cancel event','cancel',e.id,'danger'));
  }
  if (!archive && director && !open) controls.push(btn('End event','cancel',e.id,'danger'));
  if (!archive && director && e.repeat!=='once') controls.push(btn('Stop repeating','stop_repeat',e.id,'quiet'));
  const divisions=open ? e.divisions : e.groups.length;
  const league=e.format==='league' && divisions>1 ? ' · '+(open?'Up to ':'')+divisions+' divisions' : '';
  const status=archive ? e.status : open ? (entered?'Registered':e.entrants.length===32?'Full':'Registration open') :
    table?.turn ? 'Your turn' : 'In progress';
  const date=open ? `<span class="event-start">Starts ${timeLabel(e.start,true)}</span> ` : archive ? 'Ended '+timeLabel(e.ended)+' · ' : '';
  const repeat=e.repeat==='once' || archive ? '' : 'Repeats '+e.repeat+' · ';
  const count=open ? `<span class="event-count">${e.entrants.length}/32 players</span>` :
    e.entrants.length+(e.entrants.length===1?' player':' players');
  return card(e.name, `<span class="badge">${esc(status)}</span>
    <p>${esc(e.game.name)} · v${e.game.version} · ${formats[e.format]}${league} · ${times[e.clock]}<br>${date}${esc(repeat)}${count}</p>` +
    actions(controls.join('')) + (open && e.entrants.length ? hint(people(e.entrants)) : '') +
    e.groups.map((g,index)=>`<details open id="division-${esc(e.id)}-${index}"><summary>${e.groups.length>1?'Division '+(index+1)+' · ':''}Round ${g.round}</summary>
      ${trophy(g,e.format)}
      ${pairings(g.pairs,e.status==='cancelled')}
      ${(g.history||[]).filter(r=>r.round<g.round).map(r=>
        `<details id="round-${esc(e.id)}-${index}-${esc(r.round)}"><summary>Round ${r.round}</summary>${pairings(r.pairs)}</details>`).join('')}
      ${e.format==='knockout'?'':Object.entries(g.scores).sort(([,a],[,b])=>b.points-a.points || b.wins-a.wins || a.seed-b.seed)
        .map(([id,r],i)=>hint((i+1)+'. '+person(id)+' · '+r.points+(r.points===1?' pt':' pts'))).join('')}</details>`).join(''), 'event-'+e.id);
}
function redrawDashboard(keepDetails) {
  // A poll can advance one division while someone reads another. Match by
  // event and division, so new rounds and unrelated events keep their defaults.
  const sections=keepDetails ? app.querySelectorAll('details[id]') : [];
  const focused=document.activeElement;
  const event=keepDetails && tab==='Events' && focused?.closest('section[id^="event-"]');
  app.innerHTML=dashboard();
  if (keepDetails && focused?.name==='filter') $('[name=filter]')?.focus({preventScroll:true});
  if (keepDetails && focused?.id?.startsWith('event-')) document.getElementById(focused.id)?.focus({preventScroll:true});
  if (keepDetails && ['history','latest'].includes(focused?.dataset?.action))
    $(`[data-action=${focused.dataset.action}]`)?.focus({preventScroll:true});
  for (const section of sections) {
    const current=document.getElementById(section.id);
    if (!current) continue;
    current.open=section.open;
    if (focused===section.firstElementChild) current.firstElementChild.focus({preventScroll:true});
  }
  if (event && document.activeElement===document.body) {
    // The last result can move the whole event to Standings. Return to
    // Events so Tab leads straight to Standings, not another event's controls.
    const current=document.getElementById(event.id);
    if (!current) return $('#club-sections [aria-current]')?.focus();
    // Never carry focus from an old board to a different match.
    const control=[...current.querySelectorAll('button,a')].find(el=>
      el.tagName===focused.tagName && (el.href ? el.href===focused.href : el.dataset.action===focused.dataset.action));
    (control || current).focus({preventScroll:true});
  }
}
function focusEvent(id) {
  const eventCard=document.getElementById('event-'+id);
  eventCard?.focus({preventScroll:true});
  eventCard?.scrollIntoView({block:'start'});
}
function events() {
  return `<div class="stack">${director?actions(btn('Schedule competition','schedule')):''}
    ${hint('Free entry. Two players per board. A new round starts when all games in the group finish. Completed events are under Standings.')}
    ${club.events.map(e=>competition(e)).join('') || card('Events',hint('No upcoming events yet.'))}
    ${card('Scoring',hint('Win 3 points, draw 1, loss 0. Ties use wins, then starting seed. Seeding follows club Elo, then sign-up order. A knockout draw is replayed with seats reversed. A second draw advances the higher seed. Leagues group players by rating.'))}
    </div>`;
}
function standingsTable() {
  const rows = club.rankings[gameFilter] || [];
  if (!rows.length) return hint('Complete a club match to appear here.');
  return '<table><thead><tr><th>#</th><th>Member</th><th>W</th><th>D</th><th>L</th><th>'+(gameFilter==='all'?'Pts':'Elo')+'</th></tr></thead><tbody>'+
    rows.map((r,i)=>`<tr><td>${i+1}</td><td>${esc(r.name)}</td><td>${r.wins}</td><td>${r.draws}</td><td>${r.losses}</td><td>${r.elo??r.points}</td></tr>`).join('')+'</tbody></table>';
}
function rankings() {
  if (gameFilter!=='all' && !Object.hasOwn(club.games,gameFilter)) gameFilter='all';
  const previous = history.length ? history[history.length-1].previous : club.latest;
  return `<div class="stack">${card('Club standings', select('Game','filter',{all:'All games',...games()},gameFilter) +
    '<div id="standings-table">'+standingsTable()+'</div>' +
    hint('All games use 3 points for a win and 1 for a draw. Elo changes only for two-player results.'))}
    <h2>Season history & trophies</h2>
    ${history.length && history[0].id!==club.latest ? btn('Show latest season','latest',club.latest,'quiet') : ''}
    ${history.map(e=>competition(e,true)).join('')}
    ${previous ? btn(history.length?'Earlier season':'Show latest season','history',previous,'quiet') : hint('No earlier seasons.')}</div>`;
}
function roster(data) {
  // Managers also receive last-played times, which only appear in Manage.
  return JSON.stringify(Object.entries(data?.members || {}).map(([id,m])=>[id,m.name,m.role,m.joined]));
}
function members() {
  return card('Members',Object.entries(club.members).map(([id,m])=>{
    const owner=club.role==='owner', pending=m.role==='pending', me=id===club.member;
    let buttons='';
    if (!me && m.role!=='owner' && admin) {
      if (pending) buttons+=btn('Approve','approve',id);
      else if (owner) buttons+=btn('Role','role',id,'quiet');
      if (owner || pending || m.role==='member') buttons+=btn(pending?'Decline':'Remove','remove',id,'danger');
    }
    return line(m.name+(me?' (you)':''),m.role+' · joined ',buttons,'',timeLabel(m.joined));
  }).join('') + (club.role!=='owner' ? btn('Leave club','leave','','danger') : ''));
}
function manage() {
  const p=club.profile,a=club.analytics;
  const embed=`<iframe title="Club standings" src="${location.origin}/clubs/${slug}/standings" width="100%" height="420"></iframe>`;
  return `<div class="split"><div class="stack">
    ${card('Club games', Object.values(club.games).map(g=>line(g.name,g.original+' · v'+g.version,btn('Update','edit_game',g.id,'quiet')+btn('Remove','drop',g.id,'danger'),'game-'+g.id)).join('') +
      actions(btn('Add game','add')+btn('Request variant','variant','','quiet')+btn('My variants','builds','','quiet')))}
    ${card('Pinned announcement',form('notice',area('Members only','text',500,club.notice),'Save notice'))}
    ${card('Settings',form('profile',profile(p),'Save changes'))}
    </div><div class="stack">
    ${card('Participation',line(a.last_week+' active players','Finished a game in the last 7 days')+line(a.completed+' completed games',a.active+' active tables')+
      hint('Recent play')+Object.values(club.members).filter(m=>m.role!=='pending').map(m=>`<p class="hint">${esc(m.name)} · ${m.played?timeLabel(m.played):'No completed games'}</p>`).join(''))}
    ${card('Invitations',p.privacy==='private'
      ? actions(btn('Invite','invite')+btn('Reset link','rotate','','quiet'))+hint('Resetting revokes the previous private link.')
      : actions(btn('Invite','invite')),'invitations')}
    ${card('Embed rankings',p.publish ? input('Copy this HTML to your website','embed',512,embed,'readonly')+btn('Copy HTML','copy_embed','','quiet') :
      hint('Enable public standings in Settings to create an embeddable table.'))}
    </div></div>`;
}

// Manage has two independent forms. Keep only local edits so untouched fields
// (especially membership and publishing) still reflect other organizers' saves.
const manageSaves=new WeakMap();
let postingManage=null;
function restoreManageDraft(form,saved,focused) {
  const action=form.dataset.form, current=app.querySelector(`form[data-form="${action}"]`);
  if (!current) return;
  const submitted=saved?.action===action ? (saved.profile || saved) : null;
  for (const field of form.elements) {
    if (!field.name) continue;
    const key=field.type==='checkbox' ? 'checked' : 'value';
    // The server may trim saved text. Only bring back newer typing in that form.
    let baseline;
    if (submitted) baseline=submitted[field.name];
    else if (field.options) baseline=[...field.options].find(o=>o.defaultSelected)?.value;
    else baseline=key==='checked' ? field.defaultChecked : field.defaultValue;
    if (field[key]===baseline && field!==focused) continue;
    const next=current.elements.namedItem(field.name);
    if (field[key]!==baseline) next[key]=field[key];
    if (field===focused) {
      next.focus({preventScroll:true});
      if (field.selectionStart!=null) next.setSelectionRange(field.selectionStart,field.selectionEnd);
    }
  }
}

async function refresh({quiet=false, keepPlayDraft=false, background=quiet}={}) {
  if (ownerKey) return;
  const current=++sequence, requestedTab=tab;
  const active=await login();
  const changed=account?.id!==active?.id;
  if (current!==sequence) return;
  if (changed) {club=null; postingManage=null; modal.close(); history=[]; tab='Home'; gameFilter='all'; app.innerHTML='';}
  account=active;
  $('#login').innerHTML=btn(account ? account.display_name+' ▾' : 'Club sign in','account')+portal;
  let data;
  try {
    data=slug || account ? await api(endpoint,null,invite && slug ? {'X-Club-Invite':invite} : {}) : null;
    // The connection can drop while reading the body after a successful status.
    if (slug && data===null) throw Error('Unable to read the club response.');
  } catch (error) {
    if (current!==sequence) return;
    if (background && club?.member && (!error.status || error.status===429 || error.status>=500)) {
      // A failed poll for a tab we left must not replace the new tab's form.
      if (tab!==requestedTab) return;
      if (['Play','Members','Standings'].includes(tab)) return notify('Could not refresh the club. Retrying automatically.');
      if (tab==='Manage') return notify('Could not refresh the club. Please try again.');
      if (tab==='Home' && $('[data-form=chat] input')?.value) return notify('Could not refresh the club. Your draft is still here.');
    }
    throw error;
  }
  if (current!==sequence) return;
  if (!slug) {app.innerHTML=landing(data); return;}
  const sameMember=!changed && data.member && data.member===club?.member;
  // Keep the submitted form attached until the POST establishes its baseline.
  if (quiet && postingManage && sameMember && canManage(data.role)) {
    // A transient read failure can advance sequence without replacing the
    // dashboard. Keep the latest successful read until the form is replaced.
    postingManage.deferred=data;
    return;
  }
  postingManage=null;
  renderClub(data,sameMember,{quiet,keepPlayDraft});
  return data;
}
function renderClub(data,sameMember,{quiet,keepPlayDraft}) {
  const previous=club;
  const focused=document.activeElement;
  const offerAction=sameMember && ['accept','cancel_table'].includes(focused?.dataset?.action);
  const board=sameMember && focused?.closest?.('.line[id^="board-"]');
  const before=(offerAction || board) && focused.getBoundingClientRect();
  if (!sameMember || !data.latest) history=[];
  club=data;
  if (club.member && invite) window.history.replaceState(null,'',location.pathname);
  const preserve=quiet || (keepPlayDraft && tab==='Play');
  // A storage read can supersede the refresh after a table action. Home
  // must still remove stale challenges while keeping the Quick note draft.
  const offersChanged=tab==='Home' && JSON.stringify(previous?.offers)!==JSON.stringify(data.offers);
  // Roles affect both the navigation and which members an admin can remove.
  // Leave keyboard focus alone when a background check finds the same roster.
  const rosterChanged=tab==='Members' && roster(previous)!==roster(data);
  // Filtering only replaces the scores. Refresh the controls here when a
  // storage update changes the game choices or the season history chain.
  const standingsChanged=tab==='Standings' && (previous?.latest!==data.latest ||
    JSON.stringify(previous?.games)!==JSON.stringify(data.games));
  const forms=sameMember && tab==='Manage' ? app.querySelectorAll('form[data-form]') : [];
  // A quiet read can be the first successful read after a save or an outage.
  const manageChanged=tab==='Manage' && (!canManage(data.role) || previous?.notice!==data.notice ||
    JSON.stringify(previous?.profile)!==JSON.stringify(data.profile) || [...forms].some(form=>manageSaves.has(form)));
  const accessChanged=previous?.role!==data.role || previous?.profile.privacy!==data.profile.privacy;
  if (!preserve || !sameMember || (accessChanged && tab!=='Play') || offersChanged || rosterChanged || standingsChanged || manageChanged || !app.querySelector('nav')) {
    // Refresh and Clear notes only affect published notes. Read the draft after
    // the request so typing while a previous note was posting survives too.
    const draft=sameMember ? $('[data-form=chat] input') : null;
    // A Home poll can replace the row before its phone confirmation expires.
    const confirmed=sameMember && app.contains(message) ? message.previousElementSibling : null;
    redrawDashboard(sameMember && (tab==='Events' || tab==='Standings'));
    if (sameMember && ['open-tables','your-games'].includes(focused?.id))
      document.getElementById(focused.id)?.focus({preventScroll:true});
    for (const form of forms) restoreManageDraft(form,manageSaves.get(form),focused);
    if (draft) {
      $('[data-form=chat] input')?.replaceWith(draft);
      if (focused===draft) draft.focus({preventScroll:true});
    }
    if (confirmed) {
      const row=document.getElementById(confirmed.id);
      row?.after(message);
      if (focused===confirmed) row?.focus({preventScroll:true});
    }
  } else if (tab==='Standings') {
    // A result can change scores before the season ends. Leave the filter
    // and the loaded rounds in place while updating only the visible scores.
    if (JSON.stringify(previous.rankings[gameFilter])!==JSON.stringify(club.rankings[gameFilter]))
      $('#standings-table').innerHTML=standingsTable();
  } else if (tab==='Play') {
    // The hero and Manage tab can change without invalidating a table draft.
    if (accessChanged) dashboard({updateHeader:true});
    // Update incoming challenges and turns without resetting the opponent,
    // pace or focus while someone is filling out the Play form.
    if (JSON.stringify(previous.games)!==JSON.stringify(club.games)) refreshPlayGames();
    const target=$('[data-form=offer] [name=target]'), choices=opponents(club);
    if (target && JSON.stringify(opponents(previous))!==JSON.stringify(choices)) {
      // Losing the selected member must never turn a private challenge into an open table.
      target.required=target.required || !Object.hasOwn(choices,target.value);
      target.innerHTML=target.required
        ? '<option value="" disabled selected>Choose another opponent</option>'+options(choices,null)
        : options(choices,target.value);
    }
    for (const [list,html] of [[$('#play-offers'),offers()],[$('#play-boards'),boards()]]) {
      if (list.innerHTML!==html) list.innerHTML=html;
    }
  }
  // A role or privacy change can replace just the Play header or the whole
  // dashboard. Keep the focused section, falling back if Manage disappeared.
  if (sameMember && focused?.dataset?.action==='tab' && focused.closest('nav') && document.activeElement===document.body) {
    const nav=$('#club-sections');
    (nav.querySelector(`[data-id="${focused.dataset.id}"]`) || nav.querySelector('[aria-current]')).focus({preventScroll:true});
  }
  // Home redraws the dashboard and Play replaces individual lists. Turns can
  // reorder boards, so follow the match ID or return to its section if it ended.
  if ((offerAction || board) && document.activeElement===document.body) {
    const row=document.getElementById(board ? board.id : 'offer-'+focused.dataset.id);
    const target=board
      ? (focused===board ? row : row?.querySelector('a')) || $('#your-games')
      : row?.querySelector(`[data-action=${focused.dataset.action}]`) || $('#open-tables');
    target?.focus({preventScroll:true});
    // A new notice can push the focused button past the viewport edge.
    // Leave the scroll position alone if the reader already moved away.
    if (target && before.bottom>0 && before.top<window.innerHeight) {
      const bounds=target.getBoundingClientRect();
      if (bounds.top<2 || bounds.bottom>window.innerHeight-2) {
        const item=row && row.offsetHeight<=window.innerHeight ? row : target;
        item.scrollIntoView({block:'nearest'});
      }
    }
  }
}
function fail(error) {
  postingManage=null;
  app.innerHTML=card('Unable to open this page',hint(error.message)+migrationHelp()+actions(btn('Try again','refresh')+'<a href="/clubs">My clubs</a>'));
}
async function run(fn, trigger) {
  if (pending) return;
  pending=true;
  const controls=[...document.querySelectorAll('button:enabled')];
  controls.forEach(b=>b.disabled=true);
  try { await fn(); } catch(error) {
    if (['invite','rotate'].includes(trigger?.dataset.action)) {
      // A demotion replaces Manage with Home. Use the new navigation when
      // the original card is gone, or when Invite members was used at the top.
      const card=trigger.closest('#invitations') && $('#invitations');
      if (card && trigger.dataset.action==='rotate' && [401,403,404].includes(error.status)) {
        // The reset or its follow-up read can be the first denial. Don't
        // refocus revoked controls or let an older admin read restore them.
        ++sequence;
        fail(error);
        $('[data-action=refresh]')?.focus();
        return;
      }
      return notify(error.message,card || $('#club-sections'));
    }
    // A storage read can still be removing the withdrawn offer. Anchor the
    // error to the focused card so it follows the redraw on phones.
    const tables = $('#open-tables:focus');
    notify(error.message, tables && (phoneLayout() || club?.offers?.length===0) ? tables : null);
  }
  finally {pending=false; controls.forEach(b=>b.disabled=false);}
}
function showTableResult(body, result) {
  const row=document.getElementById(result?.match_id ? 'board-'+result.match_id : 'offer-'+result?.offer_id);
  // Another player may have filled the last seat before the dashboard refreshed.
  if (!row) return notify('Table updated. Check Your games.');
  if (result.match_id) notify('Game started.',row);
  else if (body.action==='offer') notify(body.target ? 'Challenge sent.' : 'Table opened.',row);
  else notify('Waiting for more players.',row);
}
function tableExitMessage(id) {
  const offer=club.offers.find(t=>t.id===id);
  if (!offer) return 'Table updated.';
  if (offer.target) return offer.host===club.member ? 'Challenge withdrawn.' : 'Challenge declined.';
  return offer.host===club.member ? 'Table closed.' : 'Left table.';
}
function focusTables() {
  // The action button disappeared. Don't take focus from a draft started during the request.
  if (document.activeElement===document.body) $('#open-tables')?.focus();
}
async function update(body,submittedForm) {
  const active=await login();
  if (active?.id!==account?.id) {await refresh(); throw Error('Account changed. Please try again.');}
  const note=body.action==='chat' ? $('[data-form=chat] input') : null;
  const exitMessage=body.action==='cancel_table' ? tableExitMessage(body.target) : null;
  let result;
  const manageForm=submittedForm && ['profile','notice'].includes(body.action);
  if (manageForm) postingManage={};
  try { result=await api(endpoint,body); }
  catch (error) {
    // Another member can close or fill a table between polls. Reconcile once,
    // without retrying the action or submitting the player's separate draft.
    if ([404,409].includes(error.status) && ['accept','cancel_table'].includes(body.action)) {
      await refresh({keepPlayDraft:true});
      focusTables();
    }
    // The POST itself can be the first response to report lost access.
    if (postingManage && [401,403].includes(error.status)) {
      ++sequence; // Discard any admin read still in flight.
      fail(error);
    } else if (postingManage?.deferred) renderClub(postingManage.deferred,true,{quiet:true});
    throw error;
  } finally { postingManage=null; }
  // The post succeeded even if the next dashboard read fails or is superseded.
  if (note && note.value===body.text) note.value='';
  if (manageForm) manageSaves.set(submittedForm,body);
  modal.close();
  if (body.action==='leave') {location.assign('/clubs');return;}
  if (body.action==='join') window.history.replaceState(null,'',location.pathname);
  const returnHome = ['accept','offer','find'].includes(body.action);
  if (returnHome) tab='Home';
  // Declining or closing a table doesn't submit the separate challenge form.
  // Keep its choices, but still surface refresh failures instead of saying Saved.
  const refreshed=await refresh({keepPlayDraft:body.action==='cancel_table'});
  if (exitMessage) {
    focusTables();
    return notify(exitMessage);
  }
  // A submission near the bottom of Play can leave the new game above the viewport.
  if (returnHome) {
    app.querySelector('nav')?.scrollIntoView({block:'start'});
    return showTableResult(body,result);
  }
  if (body.action==='event') focusEvent(result.event_id);
  if (['start','register','withdraw','stop_repeat'].includes(body.action)) focusEvent(body.target);
  // Cancellation removes the focused card. Return to the organizer's event controls.
  if (body.action==='cancel') $('[data-action="schedule"]')?.focus();
  if (body.action==='rotate') return notify(refreshed?.profile.privacy==='private'
    ? 'Private link reset. The previous link no longer works.'
    : 'Private link reset. The club address is unchanged.',$('#invitations') || $('#club-sections'));
  if (body.action==='game') return notify('Club game saved.',document.getElementById('game-'+body.game));
  notify(({event:'Registration opened.',start:'Competition started.',
    register:'Registered.',stop_repeat:'This event won’t repeat.',cancel:'Event cancelled.'})[body.action] || 'Saved');
}

function schedule() {
  if (!Object.keys(games(true)).length) throw Error('Add a two-player game first.');
  const date=new Date(Date.now()+86400000);
  const local=new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16);
  dialog('Schedule competition',form('event',
    input('Event name','text',80,'','required')+select('Game','game',games(true))+
    select('Format','format',formats)+select('League divisions','divisions',{1:'1',2:'2',3:'3',4:'4'})+
    input('Starts in your local time','start',25,local,'required type="datetime-local"')+
    select('Repeat','repeat',{once:'Once',weekly:'Weekly',monthly:'Monthly'})+
    select('Pace','clock',times,86400)+
    hint('2–32 players. Registration closes at the start. Fewer than two cancels the event. Repeats open after the previous event ends.'),'Open registration'));
  $('[name=divisions]').parentElement.hidden=true;
}
async function invitation() {
  // Another organizer can reset the link or change access while this page
  // stays open. Never fall back to the cached invite after a superseded read.
  const member=club.member;
  const current=await refresh({quiet:true,background:false}).catch(error=>{
    // A removed member gets a 404 for a private club. Discard its dashboard
    // on access denial, but leave drafts intact on a transient read failure.
    if ([401,403,404].includes(error.status)) fail(error);
    throw error;
  });
  if (!current || !member || current.member!==member) throw Error('Club changed. Please try again.');
  const privateClub=current.profile.privacy==='private';
  if (privateClub && (!canManage(current.role) || !current.invite))
    throw Error('Only the owner and admins can invite people to this private club.');
  const link=location.origin+'/clubs/'+slug+(privateClub?'#invite='+current.invite:'');
  dialog('Invite to '+current.profile.name,input('Share link','link',500,link,'readonly')+
    actions(btn('Copy link','copy')+btn('Print QR','print','','quiet'))+
    '<div id="qr"></div>'+hint('Anyone with a private link can join. Share it only with your group.'));
  panel.dataset.private='true';
  const {default:QR}=await import('./qr.js?v=1');
  if ($('#qr')) QR.render({text:link,ecLevel:'M',radius:0,size:240,background:'#fff',fill:'#102e29'},$('#qr'));
}
function gameEditor(g) {
  dialog(g?'Update club game':'Add a game',form('game',
    (g ? `<input type="hidden" name="game" value="${esc(g.id)}"><strong>${esc(g.original)}</strong>` :
    input('Find a game','search',100,'','placeholder="Type a game name" autocomplete="off"')+
    '<label>Choose a game<select name="game" required><option value="">Search above</option></select></label>')+
    input('Club nickname (optional)','variant',70,g?.name)+area('House rules and notes','rules',500,g?.rules)+
    hint('Saving pins the current published version for new tables. Notes do not change the rules engine. Request a variant for different mechanics.'),'Save game'));
}
function buildKey() { return 'buildplay.clubs.builds.'+account.id+'.'+slug; }
function variant() {
  dialog('Request a playable variant',form('proposal',
    input('Variant name','game_name',70,'','required')+area('Base game and rule changes','description',3000)+
    input('Rules link (optional)','rules_url',500,'','type="url"')+
    hint('Your finished game can become public. Leave out private information. You can answer questions and attach files in Build.')+
    '<label class="check"><input type="checkbox" name="consent" required>Allow BuildPlay to share this Build request with OpenAI to make the game.</label>',
    'Allow and send'));
}
async function builds() {
  const list=JSON.parse(await storage.getItem(buildKey())||'[]');
  const rows=await Promise.all(list.map(async item=>{
    const id=encodeURIComponent(item.id);
    const thread=await api('/me/feedback/'+id).catch(()=>null);
    const open=`<a class="btn quiet" href="/portal?club=${encodeURIComponent(slug)}#feedback=${id}" target="_blank" rel="noopener">Conversation ↗</a>`;
    const add=thread?.game_id ? btn('Add to club','approve_game',thread.game_id) : '';
    const test=thread?.game_code ? `<a class="btn quiet" href="/game/${encodeURIComponent(thread.game_code)}" target="_blank" rel="noopener">Test ↗</a>` : '';
    return line(item.name,(thread?.build_stage||thread?.state||'Open Build for details').replaceAll('_',' '),open+test+add);
  }));
  dialog('My variants',hint('Recent requests for this club on this browser. Review the game before adding it. Only published versions can be added.')+
    rows.join('')+'<a target="_blank" rel="noopener" href="/portal?club='+encodeURIComponent(slug)+'#build">All Build conversations ↗</a>');
}
document.addEventListener('click',event=>{
  const b=event.target.closest('[data-action]');
  if (!b) return;
  const {action,id}=b.dataset;
  run(async()=>{
    if (action==='account') return accountDialog();
    if (action==='email') return emailDialog();
    if (action==='transfer_account') {
      if (!transfer() || !account || (await login())?.id!==account.id) throw Error('Start the transfer again from BuildPlay.');
      await api('/api/clubs/auth/transfer',JSON.parse(transfer()));
      window.sessionStorage.removeItem(transferKey);
      location.replace('/clubs');
      return;
    }
    if (action==='logout') {
      if (!account.is_verified && !confirm('This guest has no email. Signing out removes access to this guest on this browser. Continue?')) return;
      const others=(await savedAccounts()).filter(a=>a.id!==account.id);
      await storage.removeItem(currentKey);
      await storage.setItem(accountsKey,JSON.stringify(others));
      if (!others.length) await storage.removeItem('buildplay.clubs.available');
      location.reload();
      return;
    }
    if (action==='switch') {
      await storage.setItem(currentKey,id);
      location.reload();
      return;
    }
    if (action==='claim_club') {
      if (!event.isTrusted || window.self!==window.top) return;
      if (navigator.locks) return navigator.locks.request('buildplay-clubs-login',acceptClub);
      return acceptClub();
    }
    if (action==='tab') {
      const shortcut=!b.closest('nav');
      tab=id;
      app.innerHTML=dashboard();
      const nav=$('#club-sections');
      if (shortcut) {
        // Home shortcuts can be far below the top of the new section.
        // Start at its heading so Tab reaches the first control.
        const heading=app.querySelector('h2');
        heading.tabIndex=-1;
        heading.focus({preventScroll:true});
        nav.scrollIntoView({block:'start'});
      } else {
        nav.querySelector('[aria-current]').focus({preventScroll:true});
      }
      return;
    }
    if (action==='view_event') {
      tab='Events';
      app.innerHTML=dashboard();
      focusEvent(id);
      return;
    }
    if (action==='refresh') return openClub();
    if (action==='create') {
      dialog('Create a club',account ? form('create',profile(),'Create club') : guest());
      if (!account) panel.querySelector('form').dataset.creating='1';
      return;
    }
    if (action==='invite') return invitation();
    if (action==='schedule') return schedule();
    if (action==='add' || action==='edit_game') return gameEditor(club.games[id]);
    if (action==='variant') return variant();
    if (action==='builds') return builds();
    if (action==='approve_game') return update({action:'game',game:id});
    if (action==='role') return dialog(person(id),form('role',
      `<input type="hidden" name="target" value="${esc(id)}">`+
      select('Role','role',{member:'Member',director:'Tournament director',admin:'Administrator'},club.members[id].role),'Save role')+
      btn('Transfer ownership','transfer',id,'danger'));
    if (action==='copy' || action==='copy_embed') {
      const field=$(action==='copy'?'[name=link]':'[name=embed]');
      field.select();
      await navigator.clipboard.writeText(field.value);
      notify('Copied');return;
    }
    if (action==='print') return window.print();
    if (action==='history' || action==='latest') {
      const member=club.member;
      const season=await api(endpoint+'/season/'+id);
      if (club?.member!==member || tab!=='Standings') return;
      // A season can finish while someone is reading an older one. Keep
      // their rounds until they choose to jump over a gap in the chain.
      if (action==='history') history.push(season);
      else if (season.previous===history[0]?.id) history.unshift(season);
      else history=[season];
      redrawDashboard(true);
      focusEvent(id);
      return;
    }
    const prompts={remove:'Remove this member? Private invitation links will reset.',rotate:'Revoke the current private invite?',
      transfer:'Transfer ownership? You will become an admin.',cancel:'Cancel this competition and future repeats? Existing games will stay open as private club games.',
      leave:'Leave this club?',start:'Close registration and start now?',clear:'Remove all quick notes?',
      drop:'Remove this game and close its open tables?'};
    if (prompts[action] && !confirm(prompts[action])) return;
    await update({action,target:id,...(action==='join'?{invite}:{})});
  },b);
});
let searchTimer,searchVersion=0;
document.addEventListener('input',event=>{
  const el=event.target;
  if (el.name==='name' && !slug) {
    const slugField=panel.querySelector('[name=slug]');
    if (slugField && !slugField.dataset.edited) slugField.value=el.value.toLowerCase().replace(/[^a-z0-9]+/g,'-').slice(0,48).replace(/^-|-$/g,'');
  }
  if (el.name==='slug') el.dataset.edited='1';
  if (el.name!=='search') return;
  const version=++searchVersion, field=panel.querySelector('select[name=game]');
  field.innerHTML='<option value="">Searching…</option>';
  clearTimeout(searchTimer);
  searchTimer=setTimeout(async()=>{
    try {
      const data=await api('/games/suggestions?q='+encodeURIComponent(el.value.trim()));
      if (version!==searchVersion || !field.isConnected) return;
      const choices=data.filter(g=>g.allowed_player_counts.some(s=>s>=2 && s<=12)
        && (!g.supported_match_kinds || g.supported_match_kinds.includes('multiplayer')));
      field.innerHTML=choices.length ? options(Object.fromEntries(choices.map(g=>[g.id,g.name]))) : '<option value="">No matching multiplayer games</option>';
    } catch(error) {notify(error.message);}
  },200);
});
document.addEventListener('change',event=>{
  const el=event.target;
  if (el.name==='filter') {
    gameFilter=el.value;
    $('#standings-table').innerHTML=standingsTable();
  }
  if (el.name==='format') $('[name=divisions]').parentElement.hidden=el.value!=='league';
  if (el.closest('[data-form=offer]')) {
    const f=el.form, size=f.elements.namedItem('size');
    if (el.name==='game') size.innerHTML=options(Object.fromEntries(club.games[el.value].sizes.map(s=>[s,s])));
    const opponent=f.elements.namedItem('target');
    // A dropped game leaves Seats empty until a replacement is chosen.
    const groupTable=Number(size.value)>2;
    if (opponent.required && (el===opponent || groupTable)) {
      opponent.required=false;
      opponent.options[0].remove();
    }
    if (groupTable) opponent.value='';
    opponent.disabled=groupTable;
    f.querySelector('.hint').textContent=opponent.value?'Your opponent can accept or decline under Open tables.':findHint;
    f.querySelector('[name=find]').hidden=!!opponent.value;
    f.querySelector('button.quiet').textContent=opponent.value?'Challenge':'Open table';
  }
});
document.addEventListener('submit',event=>{
  event.preventDefault();
  const f=event.target, action=f.dataset.form;
  const data=Object.fromEntries(new FormData(f));
  run(async()=>{
    if (action==='email') {
      const challenge=await api('/api/clubs/auth/email/start',data);
      dialog('Check your email',form('verify',
        '<input type="hidden" name="verification_id" value="'+esc(challenge.verification_id)+'">'+
        input('Clubs code','code',12,'','required type="password" inputmode="numeric" autocomplete="one-time-code"')+
        (account?'':input('Display name for new players','display_name',30,'','autocomplete="nickname"')),'Sign in to Clubs'));
      return;
    }
    if (action==='verify') {
      if ((await login())?.id!==account?.id) throw Error('Account changed. Start again.');
      if (!data.display_name) delete data.display_name;
      await saveLogin(await api('/api/clubs/auth/email/verify',data));
      location.reload();
      return;
    }
    if (action==='guest') {
      const create=async()=>{
        if (await login()) throw Error('Already signed in. Reload to continue.');
        await saveLogin(await api('/api/clubs/auth/guest',data));
      };
      if (navigator.locks) await navigator.locks.request('buildplay-clubs-login',create);
      else await create();
      modal.close();
      await refresh();
      if (!slug && !transfer() && f.dataset.creating) dialog('Create a club',form('create',profile(),'Create club'));
      return;
    }
    if (action==='create' || action==='profile') {
      data.publish=data.publish==='on';
      if (action==='create') {
        const result=await api('/api/clubs',data);
        location.assign('/clubs/'+result.id);return;
      }
      return update({action,profile:data},f);
    }
    if (action==='proposal') {
      const text=['Please build a new, separate playable variant called '+data.game_name+
        '. Preserve the original game.',data.description,data.rules_url].filter(Boolean).join('\n');
      const key=buildKey();
      const saved=JSON.parse(await storage.getItem(key)||'[]');
      if (f.dataset.requestText!==text) {
        f.dataset.requestText=text;
        f.dataset.requestId=crypto.randomUUID();
      }
      const receipt=await api('/bug-reports',{build:true,text},{'Idempotency-Key':f.dataset.requestId});
      await storage.setItem(key,JSON.stringify([{name:data.game_name,id:receipt.id},...saved].slice(0,5)));
      return builds();
    }
    if (action==='game') delete data.search;
    for (const field of ['clock','size','divisions']) if (field in data) data[field]=Number(data[field]);
    if (action==='event') {
      data.start=Math.floor(new Date(data.start).valueOf()/1000);
      data.zone=Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    }
    await update({action:event.submitter?.name==='find'?'find':action,...data},f);
  });
});
window.addEventListener('storage',event=>{
  if (!event.key || [currentKey,accountsKey].includes(event.key)) refresh({quiet:true}).catch(fail);
});
window.addEventListener('focus',()=>{
  refreshTimeLabels();
  if (!pending && !modal.open && (tab==='Play' || !app.querySelector('form:focus-within')) && !$('[name=text]')?.value)
    refresh({quiet:!['Home','Events','Standings'].includes(tab),background:true}).catch(fail);
});
setInterval(()=>{
  if (document.hidden) return;
  refreshTimeLabels();
  if (!club?.member || pending || modal.open) return;
  if (tab==='Play') refresh({quiet:true}).catch(()=>{});
  else if (tab==='Members' || tab==='Standings') refresh({quiet:true}).catch(fail);
  // redrawDashboard preserves expanded rounds while a competition advances.
  else if (tab==='Events' || (tab==='Home' && !app.querySelector('form:focus-within') && !$('[name=text]')?.value))
    refresh().catch(()=>{});
},30000);
openClub().catch(fail);
