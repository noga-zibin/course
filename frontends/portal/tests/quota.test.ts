import {test} from 'node:test';
import assert from 'node:assert/strict';
import {AccountRepository,emptyAccountData,utf8Size,type StorageAdapter} from '../src/core/repository';
import {I18N_RECENCY_KEY,isQuotaError,touchTranslationCache} from '../src/platform/recoverable-cache';
import {diagnosticSnapshot,setDiagnosticScope} from '../src/core/diagnostics';

class QuotaStorage implements StorageAdapter {
  values=new Map<string,string>(); limit=Infinity; writes=0; removals:string[]=[]; failure:Error|null=null; failAfter=Infinity;
  async getItem(key:string){return this.values.get(key)??null;}
  async keys(){return [...this.values.keys()];}
  async removeItem(key:string){this.removals.push(key);this.values.delete(key);}
  async setItem(key:string,value:string){
    this.writes++;
    if(this.failure&&this.writes>=this.failAfter)throw this.failure;
    const size=[...this.values].filter(([item])=>item!==key).reduce((n,[item,text])=>n+utf8Size(item)+utf8Size(text),0)+utf8Size(key)+utf8Size(value);
    if(size>this.limit)throw new DOMException('The quota has been exceeded.','QuotaExceededError');
    this.values.set(key,value);
  }
  private active=false;
  async exclusive<T>(_name:string,run:()=>Promise<T>){assert.equal(this.active,false,'quota cleanup must never nest native/global locks');this.active=true;try{return await run();}finally{this.active=false;}}
  size(){return [...this.values].reduce((n,[key,value])=>n+utf8Size(key)+utf8Size(value),0);}
}
function pendingOnlyData(){
  const data=emptyAccountData();
  const match={id:'pending',game_id:'old-game',game_version:7,status:'ongoing',cloud_pending:true,local_revision:1,
    logicState:{private:'keep pending state'},moves:[{move_number:1,new_state:{exact:true}}]};
  data.local.pending=match as any;data.responses['/matches/pending']=match;
  data.responses['/games/old-game/versions/7']={id:'old-game',version:7,server_code:'exact pinned rules'+'x'.repeat(100000)};
  data.responses['/matches/pending/history']={moves:[{move_number:1,new_state:{exact:true}}]};
  data.queues.pending=[{requestId:'keep-retry-key',body:{move:{cell:2},expected_move_count:1},baseState:{exact:true},baseTurn:[0]}];
  data.conflicts.pending={message:'keep this review branch'};
  data.archives=[{id:'recovery',kind:'removed-single-player-save',match:{...match,id:'recovery'},moves:[{requestId:'keep-recovery-key'}]}];
  return data;
}
test('cached reads and writes advance monotonic recency and trim the least recently used response',async()=>{
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage),now=Date.now;Date.now=()=>100;
  try{
    await repo.cache('alice','/first','a'.repeat(300000));await repo.cache('alice','/second','b'.repeat(300000));
    const before=(await repo.read('alice')).responseRecency!['/first'];await repo.touch('alice','/first');
    assert.ok((await repo.read('alice')).responseRecency!['/first']>before);
    await repo.cache('alice','/newest','c'.repeat(500000));const saved=await repo.read('alice');
    assert.ok(saved.responses['/first']);assert.ok(saved.responses['/newest']);assert.equal(saved.responses['/second'],undefined);
    assert.ok(saved.responseRecency!['/newest']>saved.responseRecency!['/first']);
  }finally{Date.now=now;}
});
test('quota eviction retries with the oldest response and keeps a recently read download',async()=>{
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage);
  await repo.cache('alice','/read-recently','a'.repeat(100000));await repo.cache('alice','/oldest','b'.repeat(100000));
  await repo.touch('alice','/read-recently');storage.limit=storage.size()+200;
  const writes=storage.writes;await repo.cache('alice','/new','c'.repeat(80000));const saved=await repo.read('alice');
  assert.ok(storage.writes>=writes+2);assert.ok(saved.responses['/new']);assert.ok(saved.responses['/read-recently']);assert.equal(saved.responses['/oldest'],undefined);
});
test('cache budget counts UTF-8 bytes rather than UTF-16 string length',async()=>{
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage);
  await repo.cache('alice','/old','漢'.repeat(180000));await repo.cache('alice','/new','漢'.repeat(180000));
  const saved=await repo.read('alice');assert.equal(saved.responses['/old'],undefined);assert.ok(saved.responses['/new']);assert.equal(utf8Size('A漢🙂'),8);
});
test('quota cleanup preserves local/archived packages, queue bases, selection and pinned history',async()=>{
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage),data=emptyAccountData();
  const match=(id:string,version:number)=>({id,game_id:'game',game_version:version,state:{id},move_count:4});
  data.local.local={...match('local',1),practiceSeed:123,moves:[{new_state:{exact:true}}],initialState:{seeded:true}} as any;
  data.queues.pending=[{requestId:'exact-key',body:{move:{cell:2},expected_move_count:4},baseState:{exact:true},baseTurn:[1]}];
  data.responses['/matches/pending']=match('pending',2);data.responses['/matches/conflicted']=match('conflicted',3);
  data.conflicts.conflicted={message:'preserve',remote:match('remote',3) as any};data.selectedId='selected';data.responses['/matches/selected']=match('selected',4);
  data.archivedMatches=[{id:'archived',match:match('archived',5),moves:[{requestId:'archived-key'}]}];data.archives=[{id:'recovery',moves:[{requestId:'archived-recovery'}],conflict:{message:'original'}}];data.responses['/matches/recovery']=match('recovery',6);
  for(const version of [1,2,3,4,5,6])data.responses[`/games/game/versions/${version}`]={server_code:`exact-${version}`};
  for(const id of ['pending','conflicted','selected','archived','recovery'])for(const path of [`/matches/${id}/history`,`/matches/${id}/moves`,`/v2/matches/${id}/history?start=3&limit=1`])data.responses[path]={moves:[{new_state:{id}}]};
  data.responses['/old-download']='x'.repeat(150000);await repo.write('alice',data);
  const original=JSON.parse(JSON.stringify(data));storage.limit=storage.size()+100;
  await repo.cache('alice','/new-download','y'.repeat(80000));const saved=await repo.read('alice');
  assert.equal(saved.responses['/old-download'],undefined);
  for(const key of ['queues','conflicts','local','archives','archivedMatches','selectedId'] as const)assert.deepEqual(saved[key],original[key]);
  for(const [path,value]of Object.entries(original.responses))if(path!=='/old-download')assert.deepEqual(saved.responses[path],value,path);
});
test('an active game detail package is protected while old optional responses are freed',async()=>{
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage);
  await repo.cache('alice','/games/current/versions/8',{bytes:'x'.repeat(100000)});await repo.cache('alice','/old','a'.repeat(100000));
  repo.protectGame('alice','current',8);storage.limit=storage.size()+100;
  await repo.cache('alice','/new','b'.repeat(80000));const saved=await repo.read('alice');assert.ok(saved.responses['/games/current/versions/8']);assert.equal(saved.responses['/old'],undefined);
});
test('optional oversized downloads remain usable without pretending a durable write succeeded',async()=>{
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage);await repo.write('alice',emptyAccountData());storage.limit=storage.size()+100;
  const value='x'.repeat(2000000);assert.equal(await repo.cache('alice','/oversized',value),value);assert.equal((await repo.read('alice')).responses['/oversized'],undefined);
  const original=storage.values.get(repo.key('alice'));storage.limit=1;
  await assert.rejects(repo.mutate('alice',data=>{data.local.local={practiceSeed:42,moves:[{exact:true}]} as any;data.queues.pending=[{requestId:'keep-request-id'} as any];}),isQuotaError);
  assert.equal(storage.values.get(repo.key('alice')),original);
});
test('optional downloads survive non-quota write failures without pruning or exposing payloads in logs',async()=>{
  setDiagnosticScope('quota-repository-unavailable');
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage);await repo.cache('alice','/old-one','a'.repeat(100));await repo.cache('alice','/old-two','b'.repeat(100));
  const original=storage.values.get(repo.key('alice'));storage.failure=new Error('storage permission denied: error-secret-never-log');storage.failAfter=storage.writes+1;
  const value={download:'response-payload-never-log'};
  assert.deepEqual(await repo.cache('alice','/new',value),value);assert.equal(storage.values.get(repo.key('alice')),original);assert.deepEqual(storage.removals,[]);
  storage.limit=storage.size()+1;storage.failAfter=storage.writes+2;const attempts=storage.writes;
  assert.equal(await repo.cache('alice','/new','x'.repeat(200)),'x'.repeat(200));assert.equal(storage.writes-attempts,2);assert.equal(storage.values.get(repo.key('alice')),original);
  const logs=JSON.stringify(diagnosticSnapshot().logs);assert.match(logs,/Device cache could not be saved/);assert.match(logs,/unavailable/);
  assert.doesNotMatch(logs,/error-secret-never-log|response-payload-never-log|storage permission denied/);
});
test('a cache write at exact storage capacity cannot sacrifice a pending package for optional metadata',async()=>{
  setDiagnosticScope('quota-repository-pinned-cache');
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage);await repo.write('alice',pendingOnlyData());
  const original=storage.values.get(repo.key('alice'));storage.limit=storage.size();
  assert.deepEqual(await repo.cache('alice','/optional-new',{small:true}),{small:true});
  assert.equal(storage.values.get(repo.key('alice')),original,'failed optional persistence keeps every original pending dependency byte');
  const saved=await repo.read('alice');assert.ok(saved.responses['/games/old-game/versions/7']);assert.equal(saved.queues.pending[0].requestId,'keep-retry-key');
  assert.match(JSON.stringify(diagnosticSnapshot().logs),/quota/);
});
test('a cache hit at exact storage capacity keeps pinned rules and recovery data instead of persisting recency',async()=>{
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage);await repo.write('alice',pendingOnlyData());
  const original=storage.values.get(repo.key('alice'));storage.limit=storage.size();
  await repo.touch('alice','/games/old-game/versions/7');
  assert.equal(storage.values.get(repo.key('alice')),original,'an optional recency write must not evict the cache hit or pending history');
});
test('translation recency is monotonic on reads/writes and metadata failures are optional',async()=>{
  const storage=new QuotaStorage(),key='game-platform.i18n-bundle.v1:en',now=Date.now;Date.now=()=>20;
  try{await touchTranslationCache(storage,key);const first=JSON.parse(storage.values.get(I18N_RECENCY_KEY)!).clock;await touchTranslationCache(storage,key);assert.ok(JSON.parse(storage.values.get(I18N_RECENCY_KEY)!).clock>first);storage.failure=new Error('denied');storage.failAfter=0;await touchTranslationCache(storage,key);}
  finally{Date.now=now;}
});
test('quota recovery sheds archived copies and acknowledged local matches so a pending queue still persists',async()=>{
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage),data=emptyAccountData();
  const queueEntry=(n:number)=>({requestId:`request-${n}`,body:{move:{cell:n},expected_move_count:n},baseState:{exact:n},baseTurn:[1]});
  data.queues.pending=[queueEntry(1)];
  data.local['done-local']={id:'done-local',game_id:'game',game_version:1,status:'over',cloud_revision:3,local_revision:2,synced_local_revision:2,created_at:'2026-01-01T00:00:00.000Z',moves:[{new_state:{blob:'x'.repeat(600000)}}]} as any;
  data.responses['/games/game/versions/1']={id:'game',version:1,server_code:'z'.repeat(400000)};
  data.archivedMatches=[{id:'archived-old',savedAt:'2026-01-02T00:00:00.000Z',match:{id:'archived-old',blob:'y'.repeat(600000)}}];
  await repo.write('alice',data);storage.limit=storage.size();
  await repo.mutate('alice',current=>{current.queues.pending.push(queueEntry(2));});
  let saved=await repo.read('alice');
  assert.equal(saved.queues.pending.length,2);assert.deepEqual(saved.archivedMatches,[{id:'archived-old'}]);
  assert.ok(saved.local['done-local']);assert.ok(saved.responses['/games/game/versions/1']);
  storage.limit=storage.size();
  await repo.mutate('alice',current=>{current.queues.pending.push(queueEntry(3));});
  saved=await repo.read('alice');
  assert.equal(saved.queues.pending.length,3);assert.equal(saved.local['done-local'],undefined);
  assert.ok(saved.responses['/games/game/versions/1']);
});
test('unresolved durable dependencies conservatively retain packages and history',async()=>{
  for(const dependency of ['queue','conflict','selected','local','archive']){
    const storage=new QuotaStorage(),repo=new AccountRepository('',storage),data=emptyAccountData();
    data.responses['/games/unknown/versions/9']={server_code:'only exact copy',padding:'x'.repeat(1100000)};data.responses['/matches/unresolved/history']={moves:[{exact:true}]};
    if(dependency==='queue')data.queues.unresolved=[{requestId:'keep'} as any];
    if(dependency==='conflict')data.conflicts.unresolved={message:'review'};
    if(dependency==='selected')data.selectedId='unresolved';
    if(dependency==='local')data.local.unresolved={id:'unresolved',game_id:'unknown',game_version:null,moves:[{exact:true}]} as any;
    if(dependency==='archive')data.archives=[{id:'unresolved',moves:[{requestId:'archive-key'}]}];
    await repo.write('alice',data);const saved=await repo.read('alice');assert.equal(saved.responses['/games/unknown/versions/9'].server_code,'only exact copy',dependency);assert.ok(saved.responses['/matches/unresolved/history']);
  }
});

test('manual cleanup measures account data and keeps all unsent work across accounts',async()=>{
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage);
  const data=pendingOnlyData();
  data.responses['/users/alice']={id:'alice',display_name:'漢🙂'};
  data.chatDrafts=[{id:'draft',text:'unsent',stamp:1,room:'chat',attachment:'pending'}];
  data.archivedMatches=[{id:'offline',match:{...data.local.pending,id:'offline'},reason:'needs review'}];
  data.creations={pending:{requestId:'new-match',body:{}}};
  const expected=JSON.parse(JSON.stringify(data));
  data.responses['/download']='x'.repeat(3000);
  data.local.synced={id:'synced',status:'ongoing',game_id:'saved',game_version:1,
    local_revision:2,synced_local_revision:2,cloud_revision:1} as any;
  data.responses['/games/saved/versions/1']={version:1};
  await repo.write('alice',data);
  const other=emptyAccountData();
  other.responses['/download']='cached';
  other.responses['/users/bob']={id:'bob'};
  await repo.write('bob',other);
  const credentials='game-platform.accounts.v1';
  storage.values.set(credentials,'saved-login');
  storage.values.set('game-platform.i18n-bundle.v1:en','download');
  storage.values.set(repo.key('broken'),'{');
  const before=await repo.deviceStorageBytes();
  assert.equal(before,storage.size());
  storage.values.set('other-app','unrelated');
  await repo.clearDownloads(()=>{});
  assert.deepEqual(await repo.read('alice'),expected);
  assert.deepEqual((await repo.read('bob')).responses,{'/users/bob':{id:'bob'}});
  assert.equal(storage.values.get(credentials),'saved-login');
  assert.equal(storage.values.get(repo.key('broken')),'{');
  assert.equal(storage.values.get('other-app'),'unrelated');
  assert.equal(storage.values.has('game-platform.i18n-bundle.v1:en'),false);
  assert.ok(await repo.deviceStorageBytes()<before-3000);
  assert.equal(await repo.deviceStorageBytes(),storage.size()-'other-appunrelated'.length);
});

test('an incoming durable write overflows intact when only pending dependencies and login remain',async()=>{
  const storage=new QuotaStorage(),repo=new AccountRepository('',storage);
  const data=pendingOnlyData();
  data.responses['/users/alice']={id:'alice',display_name:'Keep me'};
  await repo.write('alice',data);
  storage.limit=storage.size();
  let overflow='';
  (storage as StorageAdapter).writeAccountOverflow=async(_key,value)=>{overflow=value;};
  await repo.mutate('alice',next=>{next.chatDrafts=[{id:'new',stamp:1,room:'chat',text:'pending'}];});
  assert.deepEqual(JSON.parse(overflow),{...data,chatDrafts:[{id:'new',stamp:1,room:'chat',text:'pending'}]});
});
