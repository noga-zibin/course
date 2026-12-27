import {test} from 'node:test';
import assert from 'node:assert/strict';
import {PortalStore,type Game} from '../src/core';
import {AccountRepository} from '../src/core/repository';
import {gameSearchWords,gameSuggestionForSubmit,gameSuggestionMatches,gameSuggestions} from '../src/core/game-search';
import {diagnosticSnapshot} from '../src/core/diagnostics';

const game=(id:string,name:string):Game=>({id,name,version:1,description:'A shared game.',allowed_player_counts:[2]});

test('search words handle punctuation and caseless Unicode',()=>{
  assert.deepEqual(gameSearchWords('  Tic-tac-toe! '),['tic','tac','toe']);
  assert.deepEqual(gameSearchWords('STRAẞE Σςσ'),['strasse','σσσ']);
});

test('suggestions rank exact and starting names, match full typed words, deduplicate and cap results',()=>{
  const games=[game('other','Silver Cedar'),game('desc','Unrelated'),game('exact','Cedar'),game('prefix','Cedar Club'),game('exact','Cedar'),...Array.from({length:8},(_,i)=>game(`many${i}`,`Cedar Variant ${i}`))];
  games[1].description='Cedar is mentioned only in this description.';
  assert.deepEqual(gameSuggestions(games,'cedar').slice(0,2).map(game=>game.id),['exact','prefix']);
  assert.equal(gameSuggestions(games,'cedar').length,6);
  assert.deepEqual(gameSuggestions([game('connect','Connect Forks'),game('wrong','Connect Paths')],'connect fo').map(game=>game.id),['connect']);
  assert.deepEqual(gameSuggestions([game('punctuation','Tic-tac-toe')],'tic tac t').map(game=>game.id),['punctuation']);
  const localized={...game('localized','Éclat'),_sourceText:{name:'Cedar'}};
  assert.equal(gameSuggestions([localized],'é').length,1);assert.equal(gameSuggestions([localized],'cedar').length,1);
  assert.deepEqual(gameSuggestions(games,'unmatched'),[]);assert.deepEqual(gameSuggestions(games,'?!'),[]);
});

test('suggestions identify the best matching alternative name',()=>{
  const cedar={...game('cedar','Cedar'),alternative_names:['Cristal clásico','Cristal','Éclat','Cedar Board']};
  const connect={...game('connect','Connect Forks'),alternative_names:['4 Silver Paths','Sentier 4']};
  assert.deepEqual(gameSuggestions([cedar,connect],'cris'),[cedar]);
  assert.deepEqual(gameSuggestions([cedar,connect],'e\u0301clat'),[cedar]);
  assert.deepEqual(gameSuggestions([cedar,connect],'4 silver pa'),[connect]);
  assert.deepEqual(gameSuggestions([cedar,connect],'sentier paths'),[]);
  assert.equal(gameSuggestionMatches([cedar],'cristal')[0].alternativeName,'Cristal');
  assert.equal(gameSuggestionMatches([cedar],'e\u0301clat')[0].alternativeName,'Éclat');
  assert.equal(gameSuggestionMatches([cedar],'cedar')[0].alternativeName,undefined);
  const localized={...cedar,name:'Éclat',_sourceText:{name:'Cedar'}};
  assert.equal(gameSuggestionMatches([localized],'éclat')[0].alternativeName,undefined);
});

test('the keyboard selection follows a game when server ranking changes its position',()=>{
  const local=game('local','Cedar'),remote=game('remote','Connect Forks');
  const initial=gameSuggestionMatches([local],'cedar');
  const activeId=initial[0].game.id;
  const ranked=gameSuggestionMatches([local],'cedar',6,[remote]);
  assert.equal(ranked[0].game.id,'remote');
  assert.equal(gameSuggestionForSubmit(ranked,activeId)?.game.id,'local');
  assert.equal(gameSuggestionForSubmit(ranked,null)?.game.id,'remote');
  assert.equal(gameSuggestionForSubmit(ranked.slice(0,1),activeId),undefined);
});

function fixture(){
  const storageDescriptor=Object.getOwnPropertyDescriptor(globalThis,'localStorage'),previousFetch=globalThis.fetch;
  const saved:Record<string,string>={};
  Object.defineProperties(saved,{getItem:{value:(key:string)=>saved[key]??null},setItem:{value:(key:string,value:string)=>{saved[key]=String(value);}},removeItem:{value:(key:string)=>{delete saved[key];}}});
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:saved});
  const catalog=[game('cached','Cobalt Nine')],popular=[game('popular','Cedar Club')],queries:string[]=[];
  let reply:(url:URL)=>Promise<any>|any=()=>[game('found','Connect Forks')];
  globalThis.fetch=(async(input:string|URL|Request)=>{
    const url=new URL(String(input));let value:any=[];
    if(url.pathname==='/storage/capabilities')value={pagination:true};
    else if(url.pathname==='/i18n/locales')value={locales:[{code:'en',direction:'ltr'}]};
    else if(url.pathname.startsWith('/i18n/bundle/'))value={catalog:{messages:{},direction:'ltr'},games:{}};
    else if(url.pathname==='/auth/config')value={};
    else if(/^\/users\/[^/]+$/.test(url.pathname))value={id:url.pathname.split('/').at(-1),token_balance:0,is_verified:false};
    else if(url.pathname==='/v2/matches'||url.pathname==='/v2/users/me/saved-games')value={items:[],next_cursor:null};
    else if(url.pathname==='/games/popular')value=popular;
    else if(url.pathname==='/v2/games')value={items:catalog,next_cursor:'catalog-page-two'};
    else if(url.pathname==='/games/suggestions'){
      queries.push(url.searchParams.get('q')!);value=await reply(url);
    }
    return value instanceof Response?value:new Response(JSON.stringify(value),{status:200});
  }) as typeof fetch;
  return {saved,queries,reply:(fn:typeof reply)=>{reply=fn;},restore(){globalThis.fetch=previousFetch;if(storageDescriptor)Object.defineProperty(globalThis,'localStorage',storageDescriptor);else delete(globalThis as any).localStorage;}};
}

test('autocomplete uses valid requests without replacing catalog aliases, saved data or list cursors',async()=>{
  const f=fixture(),base='https://catalog-search.test';
  try{
    const store=new PortalStore();await store.bootstrap(base);
    const repository=new AccountRepository(base);
    await repository.mutate('visitor',data=>{data.responses['/users/me/saved-games']=[game('saved','Old saved game')];data.selectedId='local-kept';data.queues['local-kept']=[];});
    const before=await repository.read('visitor'),snapshot=store.getSnapshot();
    await store.actions.suggestGames('?!');assert.deepEqual(f.queries,[]);
    assert.equal((await store.actions.suggestGames('connect fo'))[0].id,'found');
    await store.actions.suggestGames('A'.repeat(80));
    assert.deepEqual(f.queries,['connect fo','A'.repeat(80)]);
    assert.deepEqual(store.getSnapshot().games,snapshot.games);assert.deepEqual(store.getSnapshot().cursors,snapshot.cursors);assert.equal(store.getSnapshot().query,'');
    const after=await repository.read('visitor');
    for(const key of ['/games','/users/me/saved-games'])assert.deepEqual(after.responses[key],before.responses[key]);
    assert.deepEqual(after.queues,before.queues);assert.equal(after.selectedId,before.selectedId);assert.equal(store.getSnapshot().error,null);
  }finally{f.restore();}
});

test('server-confirmed private matches keep their public name and public suggestions work offline',async()=>{
  const f=fixture();
  try{
    const store=new PortalStore();await store.bootstrap('https://catalog-aliases.test');
    f.reply(()=>[game('found','Connect Forks')]);
    const [found]=await store.actions.suggestGames('ormer Cou');
    assert.equal(found.id,'found');
    const publicMatches=Array.from({length:6},(_,i)=>game(`local-${i}`,`Ormer County ${i}`));
    assert.deepEqual(gameSuggestionMatches(publicMatches,'ormer Cou',6,[found])[0],
      {game:found,score:3,alternativeName:undefined});
    f.reply(()=>{throw new TypeError('Offline');});
    assert.equal((await store.actions.suggestGames('cedar'))[0].id,'popular');assert.equal(store.getSnapshot().network,false);assert.equal(store.getSnapshot().error,null);
  }finally{f.restore();}
});

test('a catalog search gateway timeout preserves local suggestions and allows the next search',async()=>{
  const f=fixture();
  try{
    const store=new PortalStore();await store.bootstrap('https://catalog-recovery.test');
    f.reply(()=>new Response(JSON.stringify({detail:'Gateway timeout'}),{status:504}));
    assert.equal((await store.actions.suggestGames('cedar'))[0].id,'popular');
    assert.equal(store.getSnapshot().network,true);
    assert.equal(store.getSnapshot().error,null);
    f.reply(()=>[game('found','Connect Forks')]);
    assert.equal((await store.actions.suggestGames('connect'))[0].id,'found');
    assert.deepEqual(f.queries,['cedar','connect']);
  }finally{f.restore();}
});

test('search results are not persisted and malformed responses retain the loaded catalog',async()=>{
  const f=fixture(),base='https://malformed-catalog.test';
  try{
    const store=new PortalStore();await store.bootstrap(base);
    const repository=new AccountRepository(base);
    const path='/games/suggestions?q=connect';
    const [found]=await store.actions.suggestGames('connect');
    assert.equal(found.id,'found');
    assert.equal((await repository.read('visitor')).responses[path],undefined);
    f.reply(()=>[null]);
    await assert.rejects(store.actions.suggestGames('connect'),/Could not load this list/);
    assert.equal(store.getSnapshot().network,true);
    assert.equal((await repository.read('visitor')).responses[path],undefined);
    const events=diagnosticSnapshot().events as {name:string;metadata?:unknown}[];
    assert.deepEqual(events.find(event=>event.name==='invalid_list_response')?.metadata,{method:'GET',path:'/games/suggestions',format:'array'});
  }finally{f.restore();}
});

test('an old-account suggestion response cannot enter the new account cache or UI',async()=>{
  const f=fixture(),base='https://search-account.test';let release!:()=>void,entered!:()=>void;
  const gate=new Promise<void>(done=>{release=done;}),started=new Promise<void>(done=>{entered=done;});
  f.saved['game-platform.accounts.v1']=JSON.stringify(['alice','bob'].map(id=>({id,password:`${id}-synthetic`,display_name:id})));
  f.saved['game-platform.current-account.v1']='alice';
  try{
    const store=new PortalStore();await store.bootstrap(base);
    f.reply(async()=>{entered();await gate;return[game('old-private-query','Connect Forks')];});
    const old=assert.rejects(store.actions.suggestGames('connect'),/Account changed/);await started;
    await store.actions.switchAccount('bob');release();await old;
    const current=await new AccountRepository(base).read('bob');
    assert.equal(store.getSnapshot().account?.id,'bob');assert.equal(store.getSnapshot().error,null);
    assert.ok(!Object.values(current.responses).some(value=>JSON.stringify(value).includes('old-private-query')));
  }finally{release();f.restore();}
});

test('a visible alias overlapping a hidden title cannot leak it in suggestions',()=>{
  const entry={...game('example','Current Name'),alternative_names:['Former Name Deluxe'],hidden_alternative_names:['Former Name']};
  const matches=gameSuggestionMatches([entry],'former name deluxe');
  assert.equal(matches[0].game.name,'Current Name');
  assert.equal(matches[0].alternativeName,undefined);
});
