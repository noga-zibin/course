import {test,expect} from '@playwright/test';
import bundled from '../src/core/bundled-tictactoe.json';
import {showFully,ensureMatchDetailsClosed,ensureMatchDetailsOpen,createUser,loginAs,uniqueName} from './helpers';

test.use({serviceWorkers:'allow'});

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Saved-copy removal checks require a disposable loopback server.');
});

for(const source of ['list','board'])test(`an old unsynced copy can be removed from its ${source} without keeping the removed board`,async({page,request,context,baseURL},info)=>{
  const owner=await createUser(request,uniqueName('Saved-copy owner'));
  const target='local-old-recovery',keep='local-keep-pending',other='retained-other-account';
  await loginAs(page,owner);
  await page.addInitScript(({owner,target,keep,other,game,baseURL})=>{
    if(localStorage.getItem('test.saved-match-removal.seeded'))return;
    const state={board:Array(9).fill(-1),turn:0,scores:[0,0],selected:[],matched:[],roll:0,total:0,winner:-1,turns:0,over:false};
    const view={...state,legal:Array.from({length:9},(_,cell)=>({cell}))};
    const match=(id:string)=>({id,game_id:'tictactoe',game_version:1,owner_user_id:owner.id,match_kind:'pass_and_play',localMode:'pass',
      players:[{id:'player-0',player_index:0,kind:'human',user_id:owner.id,name:'Owner'},{id:'player-1',player_index:1,kind:'human',user_id:null,name:'Player 2'}],
      state:view,logicState:state,initialState:view,initialTurn:[0],practiceSeed:3,turn_of_player_indices:[0],status:'ongoing',move_count:0,moves:[],
      created_at:'2026-11-19T00:00:00Z',local_revision:1,cloud_pending:true});
    const data={version:1,responses:{'/games/tictactoe/versions/1':{...game,id:'tictactoe',version:1}},queues:{},conflicts:{
      [target]:{message:'Cloud saving needs attention: save exceeds the storage limit. Your saved turns are preserved.'},
      [keep]:{message:'A different pending save is preserved.'}},local:{[target]:match(target),[keep]:match(keep)},archives:[],archivedMatches:[],selectedId:null};
    const key=`buildplay.shared.v1.${encodeURIComponent(baseURL!)}.${owner.id}`;
    localStorage.setItem(key,JSON.stringify(data));localStorage.setItem(`${key}.${other}`,JSON.stringify({private:'another account record'}));
    localStorage.setItem('test.saved-match-removal.seeded','1');
  },{owner,target,keep,other,game:bundled,baseURL});
  const matchWrites:string[]=[];
  await page.context().route(url=>/^\/matches(?:\/|$)/.test(url.pathname),route=>{
    if(['GET','HEAD'].includes(route.request().method()))return route.continue();
    matchWrites.push(route.request().method()+' '+new URL(route.request().url()).pathname);return route.abort('blockedbyclient');
  });
  // Local cards can appear while the multiplayer section still says Loading.
  const waitForList=async()=>{
    await page.getByTestId('pass-local-matches').waitFor();
    await page.getByText('Loading…',{exact:true}).waitFor({state:'hidden'});
  };
  if(source==='list')await page.goto('/portal#matches').then(waitForList);
  else await page.goto(`/portal#match=${target}`);
  if(source==='board')await ensureMatchDetailsOpen(page);
  const read=()=>page.evaluate(({owner,baseURL,other})=>{
    const key=`buildplay.shared.v1.${encodeURIComponent(baseURL!)}.${owner.id}`;
    return {data:JSON.parse(localStorage.getItem(key)!),other:localStorage.getItem(`${key}.${other}`)};
  },{owner,baseURL,other});
  await expect(page.getByRole('button',{name:'Remove saved copy…',exact:true}).first()).toBeVisible();
  if(source==='board'){
    await ensureMatchDetailsClosed(page);
    await expect(page.getByTestId('game-stage')).toBeVisible();
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
    await page.evaluate(async()=>{await navigator.serviceWorker.ready;});
    await expect.poll(()=>page.evaluate(()=>!!navigator.serviceWorker.controller)).toBe(true);
    await context.setOffline(true);await ensureMatchDetailsOpen(page);
  }
  const before=await read();
  const remove=()=>source==='list'?page.getByTestId(`match-card-${target}`).getByRole('button',{name:'Remove saved copy…',exact:true}):page.getByRole('button',{name:'Remove saved copy…',exact:true});
  await showFully(remove());
  await expect(remove()).toBeInViewport({ratio:1});
  await remove().click();await expect(page.getByRole('heading',{name:'Remove this saved copy?',exact:true})).toBeVisible();
  await expect(page.getByText(/Any cloud match stays unchanged\./)).toBeVisible();
  const confirmRemoval=page.getByRole('button',{name:'Remove saved copy',exact:true});
  await expect(confirmRemoval).toBeInViewport({ratio:1});
  await page.getByRole('dialog',{name:'Remove this saved copy?',exact:true}).getByRole('button',{name:'Close dialog',exact:true}).click();
  expect((await read()).data.local[target]).toEqual(before.data.local[target]);
  await expect(confirmRemoval).toHaveCount(0);
  await remove().click();
  await expect(confirmRemoval).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath(`reopened-${source}-confirmation.png`)});
  await confirmRemoval.click();
  await expect(page).toHaveURL(/#matches$/);
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  const retainedCard=page.getByTestId(`match-card-${keep}`);
  await expect(page.getByTestId(`match-card-${target}`)).toHaveCount(0);
  await showFully(retainedCard);
  const pending=page.getByText(/pending saves: 1\./);
  await pending.scrollIntoViewIfNeeded();
  await expect(pending).toBeInViewport({ratio:1});
  await expect(page.getByRole('heading',{name:'Preserved previous app data',exact:true})).toHaveCount(0);
  const after=await read();
  expect(after.data.local[target]).toBeUndefined();expect(after.data.conflicts[target]).toBeUndefined();
  expect(after.data.archives).toHaveLength(1);expect(after.data.archives[0]).toEqual({id:target,kind:'removed-single-player-save'});
  expect(after.data.local[keep]).toEqual(before.data.local[keep]);expect(after.other).toEqual(before.other);
  expect(matchWrites).toEqual([]);
  await page.screenshot({path:info.outputPath(`removed-${source}-recovery.png`),fullPage:true});
  await page.reload().then(waitForList);
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(page.getByTestId(`match-card-${target}`)).toHaveCount(0);await expect(page.getByTestId(`match-card-${keep}`)).toBeVisible();
  await showFully(retainedCard);
  if(source==='board')await expect(page.getByText('Could not load games. Try again.',{exact:true})).toHaveCount(0);
  expect((await read()).data.archives).toEqual(after.data.archives);
  await page.screenshot({path:info.outputPath(`retained-${source}-after-reload.png`)});
  await context.setOffline(false);
  expect(matchWrites).toEqual([]);

  // The cloud copy can still exist after a slow upload. An old browser entry
  // must not reopen it as a board without an active device save.
  const snapshot=before.data.local[target],cloud={...Object.fromEntries(['id','game_id','game_version','owner_user_id','match_kind','players','status','state','turn_of_player_indices','move_count','created_at'].map(key=>[key,snapshot[key]])),
    cloud_revision:1,single_player_state:snapshot};
  let oldLinkReads=0;
  await page.context().route(url=>url.pathname===`/matches/${target}`,route=>{
    if(route.request().method()!=='GET')return route.fallback();
    oldLinkReads++;return route.fulfill({json:cloud});
  });
  const removedNotice=page.getByText('This saved copy was removed from this device.',{exact:true});
  const waitForRemoval=async()=>{
    await removedNotice.waitFor();
    await waitForList();
  };
  await (source==='board'?page.goBack():page.goto(`/portal#match=${target}`)).then(waitForRemoval);
  await expect(page).toHaveURL(new RegExp(`#match=${target}$`));
  await expect(removedNotice).toBeVisible();await expect(page.getByTestId('game-stage')).toHaveCount(0);
  await showFully(retainedCard);
  await page.screenshot({path:info.outputPath(`retained-${source}-old-link.png`)});
  await page.reload().then(waitForRemoval);await expect(removedNotice).toBeVisible();await expect(page.getByTestId('game-stage')).toHaveCount(0);
  await expect(removedNotice).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath(`removed-${source}-notice-after-reload.png`)});
  await showFully(retainedCard);
  await page.screenshot({path:info.outputPath(`retained-${source}-old-link-after-reload.png`)});
  expect(oldLinkReads).toBe(0);expect((await read()).data.archives).toEqual(after.data.archives);expect(matchWrites).toEqual([]);
});
