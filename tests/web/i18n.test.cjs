const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');

const LOCALES=[{code:'en',name:'English',direction:'ltr'},{code:'es',name:'Español',direction:'ltr'},{code:'ar',name:'العربية',direction:'rtl'}];
const GAME_STRINGS={locale:'es',direction:'ltr',status:'translated',translatable:true,strings:{wins:'¡{name} gana!'}};
const GAMES_TEXT={quartz:{name:'Cristal',description:'Un clásico'}};
const CATALOGS={
  es:{version:'es1',messages:{'ui.action.save':'Guardar','ui.match.moves_count':'Movimientos: {count}'}},
  ar:{version:'ar1',messages:{'ui.action.save':'حفظ'}},
};

// A tiny fake browser: just what static/i18n.js touches.
function element(tag){
  return {tag,children:[],attrs:{},dataset:{},textContent:'',className:'',value:'',listeners:{},
    setAttribute(k,v){this.attrs[k]=String(v);},getAttribute(k){return k in this.attrs?this.attrs[k]:null;},
    addEventListener(type,fn){this.listeners[type]=fn;},append(...n){this.children.push(...n);},
    replaceChildren(...n){this.children=n;},insertBefore(n){this.children.push(n);}};
}

// Objects made inside the sandbox have another realm's prototypes; compare their JSON.
const plain=value=>JSON.parse(JSON.stringify(value));

function setup({stored={},languages=['en-US'],user=null,accountLocale='',catalogs=CATALOGS,stringsAnswer=GAME_STRINGS,stringsFail=false,games=GAMES_TEXT,bundle=null,storageFails=false,storageFailureKeys=[],apiAnswer=null}={}){
  const storage=new Map(Object.entries(stored).map(([k,v])=>[k,JSON.stringify(v)]));
  const requests=[],apiCalls=[],events=[],bundleRequests=[];
  const topbar=element('header');
  const translatable=[],withPlaceholder=[];
  const document={
    documentElement:{lang:'',dir:''},readyState:'complete',
    querySelector:selector=>selector==='.topbar'?topbar:null,
    getElementById:()=>null,
    createElement:element,
    querySelectorAll:selector=>selector==='[data-i18n]'?translatable:selector==='[data-i18n-placeholder]'?withPlaceholder:[],
    addEventListener(){},
    dispatchEvent(event){events.push(event);},
  };
  const nativeFetch=async(input,init={})=>{
    const url=typeof input==='string'?input:input.url;
    requests.push({url,headers:new Headers(init.headers??{})});
    if(url==='/i18n/locales')return {ok:true,json:async()=>({locales:LOCALES})};
    if(/^\/i18n\/bundle\/\w+$/.test(url)){
      bundleRequests.push({url,headers:new Headers(init.headers??{})});
      const answer=typeof bundle==='function'?await bundle(url):bundle;
      if(!answer)return {ok:false,status:404,json:async()=>({})};
      if(new Headers(init.headers??{}).get('if-none-match')===answer.etag)return {ok:false,status:304,json:async()=>({})};
      return {ok:true,status:200,headers:{get:name=>name==='ETag'?answer.etag:null},json:async()=>JSON.parse(JSON.stringify(answer.body))};
    }
    if(/^\/i18n\/games\/\w+$/.test(url))return {ok:true,json:async()=>({status:'translated',games})};
    const match=/^\/i18n\/(\w+)$/.exec(url);
    if(match&&catalogs[match[1]])return {ok:true,json:async()=>catalogs[match[1]]};
    return {ok:false,json:async()=>({})};
  };
  const sandbox={
    console,Map,Set,JSON,Promise,URL,Headers,Request:class{},
    CustomEvent:class{constructor(type,init){this.type=type;this.detail=init?.detail;}},
    document,navigator:{languages},location:{href:'http://localhost/portal',origin:'http://localhost'},
    localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>{if(storageFails||storageFailureKeys.includes(k))throw new Error('quota');storage.set(k,v);},removeItem:k=>storage.delete(k)},
    fetch:nativeFetch,
    Auth:{current:()=>user},
    apiRequest:async(method,url,options)=>{
      apiCalls.push({method,url,body:options?.body});
      if(apiAnswer)return apiAnswer(method,url,options);
      if(url.includes('/strings')){if(stringsFail)throw new Error('down');return stringsAnswer;}
      return method==='GET'?{locale:accountLocale}:{};
    },
  };
  sandbox.window=sandbox;
  sandbox.window.addEventListener=()=>{};
  vm.createContext(sandbox);
  vm.runInContext(require('./device-storage-fixture.cjs').source,sandbox);
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../../static/i18n.js'),'utf8'),sandbox);
  const run=code=>vm.runInContext(code,sandbox);
  const settle=async()=>{await run('I18n.ready');await new Promise(resolve=>setImmediate(resolve));};
  return {run,settle,document,storage,requests,bundleRequests,apiCalls,events,topbar,translatable,withPlaceholder,sandbox};
}

test('a saved choice beats the browser language',async()=>{
  const t=setup({stored:{'game-platform.locale.v1':'es'},languages:['ar']});await t.settle();
  assert.equal(t.run('I18n.locale()'),'es');assert.equal(t.document.documentElement.lang,'es');
});

test('without a choice the browser language is used, regional tags included, else English',async()=>{
  const spanish=setup({languages:['ja','es-MX','en']});await spanish.settle();
  assert.equal(spanish.run('I18n.locale()'),'es');
  const unsupported=setup({languages:['ja','ko']});await unsupported.settle();
  assert.equal(unsupported.run('I18n.locale()'),'en');
});

test('texts get their placeholders filled, then fall back to English, then to the key',async()=>{
  const t=setup({stored:{'game-platform.locale.v1':'es'}});await t.settle();
  assert.equal(t.run('I18n.t("ui.match.moves_count",{count:3})'),'Movimientos: 3');
  assert.equal(t.run('I18n.t("ui.missing",{},"English text")'),'English text');
  assert.equal(t.run('I18n.t("ui.missing")'),'ui.missing');
  assert.equal(t.run('I18n.t("ui.match.moves_count",{},"x")'),'Movimientos: {count}');
});

test('the page text is translated, and English restores what the HTML said',async()=>{
  const t=setup({stored:{'game-platform.locale.v1':'es'}});
  const save={dataset:{i18n:'ui.action.save'},textContent:'Save'};
  const search={attrs:{placeholder:'Search',  'data-i18n-placeholder':'ui.action.search'},
    getAttribute(k){return this.attrs[k]??null;},setAttribute(k,v){this.attrs[k]=v;}};
  t.translatable.push(save);t.withPlaceholder.push(search);
  await t.settle();
  assert.equal(save.textContent,'Guardar');
  assert.equal(search.attrs.placeholder,'Search'); // no Spanish text for this key: stays English
  await t.run('I18n.choose("en")');
  assert.equal(save.textContent,'Save');
});

test('choosing a language saves it, switches direction and tells the page',async()=>{
  const t=setup();await t.settle();
  await t.run('I18n.choose("ar")');
  assert.equal(JSON.parse(t.storage.get('game-platform.locale.v1')),'ar');
  assert.equal(t.document.documentElement.lang,'ar');assert.equal(t.document.documentElement.dir,'rtl');
  assert.ok(t.events.some(event=>event.type==='i18n-changed'&&event.detail.locale==='ar'));
  await t.run('I18n.choose("es")');
  assert.equal(t.document.documentElement.dir,'ltr');
  assert.equal(JSON.parse(t.storage.get('game-platform.i18n-catalog.v1:es')).version,'es1'); // kept for offline use
});

test('the picker lists every language by its own name',async()=>{
  const t=setup();await t.settle();
  const wrapper=t.topbar.children.find(node=>node.className==='language-picker');
  const select=wrapper.children.find(node=>node.tag==='select');
  assert.deepEqual(select.children.map(option=>option.textContent),['English','Español','العربية']);
  assert.equal(select.attrs['data-i18n-aria-label'],'ui.language');
});

test('API requests say which language the page wants; static files are left alone',async()=>{
  const t=setup({stored:{'game-platform.locale.v1':'es'}});await t.settle();
  t.requests.length=0;
  await t.run('fetch("/games")');await t.run('fetch("/static/portal.js")');await t.run('fetch("https://elsewhere.example/x")');
  assert.deepEqual(t.requests.map(r=>[r.url,r.headers.get('accept-language')]),
    [['/games','es'],['/static/portal.js',null],['https://elsewhere.example/x',null]]);
});

test('a logged-in choice is saved on the account',async()=>{
  const t=setup({user:{id:'u1',password:'p'}});await t.settle();t.apiCalls.length=0;
  await t.run('I18n.choose("es")');
  assert.deepEqual(plain(t.apiCalls.filter(call=>call.method==='PATCH').map(call=>[call.url,call.body])),[['/users/u1',{locale:'es'}]]);
});

test('an initial account lookup cannot replace a newer picker choice',async()=>{
  let release;
  const t=setup({user:{id:'u1',password:'p'},apiAnswer:async(method)=>{
    if(method==='GET')return new Promise(resolve=>{release=resolve;});
    return {};
  }});
  await t.settle();assert.equal(typeof release,'function');
  await t.run('I18n.choose("es")');
  release({locale:'en'});await new Promise(resolve=>setImmediate(resolve));
  assert.equal(t.run('I18n.locale()'),'es');
  assert.equal(t.document.documentElement.lang,'es');
  assert.deepEqual(plain(t.apiCalls.filter(call=>call.method==='PATCH').map(call=>call.body)),[{locale:'es'}]);
});

test('account saves retain picker order while a previous PATCH is pending',async()=>{
  const t=setup({user:{id:'u1',password:'p'}});await t.settle();t.apiCalls.length=0;
  let release;
  t.sandbox.apiRequest=async(method,url,options)=>{
    t.apiCalls.push({method,url,body:options?.body});
    if(options?.body?.locale==='es')return new Promise(resolve=>{release=resolve;});
    return {};
  };
  const spanish=t.run('I18n.choose("es")');await new Promise(resolve=>setImmediate(resolve));
  const arabic=t.run('I18n.choose("ar")');await new Promise(resolve=>setImmediate(resolve));
  try {assert.deepEqual(plain(t.apiCalls.map(call=>call.body)),[{locale:'es'}]);}
  finally {release?.({});await Promise.all([spanish,arabic]);}
  assert.deepEqual(plain(t.apiCalls.map(call=>call.body)),[{locale:'es'},{locale:'ar'}]);
  assert.equal(t.document.documentElement.lang,'ar');assert.equal(t.document.documentElement.dir,'rtl');
});

test('a queued language save does not follow a changed account',async()=>{
  const t=setup({user:{id:'u1',password:'p'}});await t.settle();t.apiCalls.length=0;
  let release;
  t.sandbox.apiRequest=async(method,url,options)=>{
    t.apiCalls.push({method,url,body:options?.body});
    if(options?.body?.locale==='es')return new Promise(resolve=>{release=resolve;});
    return {};
  };
  const spanish=t.run('I18n.choose("es")');await new Promise(resolve=>setImmediate(resolve));
  const arabic=t.run('I18n.choose("ar")');await new Promise(resolve=>setImmediate(resolve));
  t.sandbox.Auth.current=()=>({id:'other',password:'different'});
  release?.({});await Promise.all([spanish,arabic]);
  assert.deepEqual(plain(t.apiCalls.map(call=>[call.url,call.body])),[['/users/u1',{locale:'es'}]]);
});

test('a delayed language bundle cannot restore old texts after switching to English',async()=>{
  const t=setup();await t.settle();let release;
  const fetch=t.sandbox.fetch;
  t.sandbox.fetch=(url,options)=>url==='/i18n/bundle/es'
    ?new Promise(resolve=>{release=resolve;}):fetch(url,options);
  const spanish=t.run('I18n.choose("es")');
  await new Promise(resolve=>setImmediate(resolve));
  await t.run('I18n.choose("en")');
  release({ok:true,status:200,headers:{get:()=>null},json:async()=>({catalog:CATALOGS.es,games:{quartz:{name:'Cristal',description:'Un clásico'}}})});
  await spanish;
  assert.equal(t.run('I18n.locale()'),'en');assert.equal(t.document.documentElement.lang,'en');
  assert.equal(t.run('I18n.t("ui.action.save",{},"Save")'),'Save');
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Quartz');
});

test('a delayed game-name response body cannot undo a newer language choice',async()=>{
  const t=setup();await t.settle();let release;
  const fetch=t.sandbox.fetch;
  t.sandbox.fetch=async(url,options)=>url==='/i18n/games/es'
    ?{ok:true,json:()=>new Promise(resolve=>{release=resolve;})}:fetch(url,options);
  await t.run('I18n.choose("es")');
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(typeof release,'function');
  await t.run('I18n.choose("en")');
  release({status:'translated',games:GAMES_TEXT});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(t.run('I18n.locale()'),'en');
  assert.equal(t.document.documentElement.lang,'en');
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Quartz');
  assert.equal(t.run('I18n.gameDescription("quartz","A classic")'),'A classic');
});

test('logging in applies the account language over this browser\'s',async()=>{
  const t=setup({user:{id:'u1',password:'p'},accountLocale:'ar',stored:{'game-platform.locale.v1':'es'}});
  await t.settle();
  assert.equal(t.run('I18n.locale()'),'ar');
  assert.equal(JSON.parse(t.storage.get('game-platform.locale.v1')),'ar');
});

test('an account without a language gets this browser\'s explicit choice, but not a guess',async()=>{
  const chosen=setup({user:{id:'u1',password:'p'},accountLocale:'',stored:{'game-platform.locale.v1':'es'}});
  await chosen.settle();
  assert.deepEqual(plain(chosen.apiCalls.filter(call=>call.method==='PATCH').map(call=>call.body)),[{locale:'es'}]);
  const guessed=setup({user:{id:'u1',password:'p'},accountLocale:'',languages:['es']});
  await guessed.settle();
  assert.equal(guessed.apiCalls.filter(call=>call.method==='PATCH').length,0);
});

test('offline, the saved catalog still translates the page',async()=>{
  const online=setup({stored:{'game-platform.locale.v1':'es'}});await online.settle();
  const saved=online.storage.get('game-platform.i18n-catalog.v1:es');
  const offline=setup({stored:{'game-platform.locale.v1':'es','game-platform.i18n-catalog.v1:es':JSON.parse(saved)},catalogs:{}});
  await offline.settle();
  assert.equal(offline.run('I18n.t("ui.action.save")'),'Guardar');
});

// The games' own texts

test('in English a game gets only the language, with no request',async()=>{
  const t=setup();await t.settle();t.apiCalls.length=0;
  assert.deepEqual(plain(await t.run('I18n.gameText("quartz", 3)')),{locale:'en',direction:'ltr'});
  assert.equal(t.apiCalls.length,0);
});

test('in another language a game gets its translated strings, asked for once',async()=>{
  const t=setup({stored:{'game-platform.locale.v1':'es'}});await t.settle();t.apiCalls.length=0;
  const first=plain(await t.run('I18n.gameText("quartz", 3)'));
  assert.deepEqual(first,{locale:'es',direction:'ltr',strings:{wins:'¡{name} gana!'}});
  await t.run('I18n.gameText("quartz", 3)');
  await t.run('I18n.gameText("quartz", 4)'); // another version
  assert.deepEqual(t.apiCalls.map(call=>call.url),['/games/quartz/versions/3/strings?lang=es','/games/quartz/versions/4/strings?lang=es']);
});

test('a game without a string table gets the language but no strings',async()=>{
  const t=setup({stored:{'game-platform.locale.v1':'ar'},stringsAnswer:{locale:'ar',direction:'rtl',status:'translated',translatable:false,strings:{}}});
  await t.settle();
  assert.deepEqual(plain(await t.run('I18n.gameText("quartz", 1)')),{locale:'ar',direction:'rtl'});
});

test('if the translations cannot be fetched the game still gets its language and shows its own text',async()=>{
  const t=setup({stored:{'game-platform.locale.v1':'es'},stringsFail:true});await t.settle();
  assert.deepEqual(plain(await t.run('I18n.gameText("quartz", 3)')),{locale:'es',direction:'ltr'});
});

test('game names and descriptions are translated once they arrive, and fall back to the original',async()=>{
  const t=setup({stored:{'game-platform.locale.v1':'es'}});await t.settle();
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Cristal');
  assert.equal(t.run('I18n.gameDescription("quartz","A classic")'),'Un clásico');
  assert.equal(t.run('I18n.gameName("other","Other")'),'Other'); // not translated yet
  const before=t.run('I18n.revision()');
  await t.run('I18n.choose("en")');
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Quartz'); // English shows the original
  assert.ok(t.run('I18n.revision()')>before); // so a script that skips unchanged redraws redraws
});

// The bundle: everything for a language in one request

const BUNDLE_KEY='game-platform.i18n-bundle.v1:es';
const game=(overrides={})=>({version:3,name:'Cristal',description:'Un clásico',status:'translated',translatable:true,strings:{wins:'¡{name} gana!'},...overrides});
const bundleOf=(games={quartz:game()},status='translated')=>({
  etag:'"b1"',body:{locale:'es',direction:'ltr',status,catalog:{locale:'es',direction:'ltr',version:'es1',messages:CATALOGS.es.messages},games}});
const spanish={'game-platform.locale.v1':'es'};

test('a language is one request: texts, game names and game strings together',async()=>{
  const t=setup({stored:spanish,bundle:bundleOf()});await t.settle();t.apiCalls.length=0;
  assert.deepEqual(t.requests.map(r=>r.url).filter(url=>url.startsWith('/i18n/')&&url!=='/i18n/locales'),['/i18n/bundle/es']);
  assert.equal(t.run('I18n.t("ui.action.save")'),'Guardar');
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Cristal');
  assert.equal(t.run('I18n.gameDescription("quartz","A classic")'),'Un clásico');
  assert.deepEqual(plain(await t.run('I18n.gameText("quartz", 3)')),{locale:'es',direction:'ltr',strings:{wins:'¡{name} gana!'}});
  assert.equal(t.apiCalls.length,0); // no request per game version
});

test('the bundle is saved with its ETag instead of the older separate copies',async()=>{
  const t=setup({stored:{...spanish,'game-platform.i18n-catalog.v1:es':{version:'old',messages:{}},'game-platform.i18n-games.v1:es':{}},bundle:bundleOf()});
  await t.settle();
  const saved=JSON.parse(t.storage.get(BUNDLE_KEY));
  assert.equal(saved.etag,'"b1"');assert.equal(saved.data.games.quartz.strings.wins,'¡{name} gana!');
  assert.equal(t.storage.has('game-platform.i18n-catalog.v1:es'),false);
  assert.equal(t.storage.has('game-platform.i18n-games.v1:es'),false);
});

test('on the next visit the saved bundle is used at once and revalidated with its ETag',async()=>{
  const first=setup({stored:spanish,bundle:bundleOf()});await first.settle();
  let respond;
  const revalidation=new Promise(resolve=>{respond=resolve;});
  const t=setup({stored:{...spanish,[BUNDLE_KEY]:JSON.parse(first.storage.get(BUNDLE_KEY))},bundle:()=>revalidation});
  await t.run('I18n.ready');
  assert.equal(t.run('I18n.t("ui.action.save")'),'Guardar'); // durable data before the HTTP response
  respond(bundleOf());
  await t.settle();
  assert.equal(t.bundleRequests.length,1);
  assert.equal(t.bundleRequests[0].headers.get('if-none-match'),'"b1"');
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Cristal'); // the 304 changed nothing
  assert.deepEqual(plain(await t.run('I18n.gameText("quartz", 3)')).strings,{wins:'¡{name} gana!'});
});

test('a changed bundle replaces the saved one and the page redraws',async()=>{
  const old=bundleOf();
  const fresh={etag:'"b2"',body:{...bundleOf({quartz:game({name:'Cristal 2'})}).body}};
  const t=setup({stored:{...spanish,[BUNDLE_KEY]:{etag:old.etag,data:old.body}},bundle:fresh});
  await t.settle();
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Cristal 2');
  assert.equal(JSON.parse(t.storage.get(BUNDLE_KEY)).etag,'"b2"');
  assert.ok(t.events.some(event=>event.type==='i18n-changed'));
});

test('without a bundle the old requests are used, and still work',async()=>{
  const t=setup({stored:spanish,bundle:null});await t.settle();t.apiCalls.length=0;
  const urls=t.requests.map(r=>r.url);
  assert.ok(urls.includes('/i18n/es')&&urls.includes('/i18n/games/es'));
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Cristal');
  await t.run('I18n.gameText("quartz", 3)');
  assert.deepEqual(t.apiCalls.map(call=>call.url),['/games/quartz/versions/3/strings?lang=es']);
  assert.equal(t.storage.has(BUNDLE_KEY),false);
});

test('a game version or a partly translated game that the bundle cannot answer is asked for on its own',async()=>{
  const t=setup({stored:spanish,bundle:bundleOf({quartz:game(),amber:game({status:'partial',version:1})})});await t.settle();t.apiCalls.length=0;
  await t.run('I18n.gameText("quartz", 2)'); // an older version than the bundle has
  await t.run('I18n.gameText("amber", 1)'); // the bundle's texts are not all translated yet
  await t.run('I18n.gameText("pearl", 1)'); // not in the bundle (say, an unpublished game)
  assert.deepEqual(t.apiCalls.map(call=>call.url),[
    '/games/quartz/versions/2/strings?lang=es','/games/amber/versions/1/strings?lang=es','/games/pearl/versions/1/strings?lang=es']);
});

test('a game without a string table gets no strings from the bundle',async()=>{
  const t=setup({stored:spanish,bundle:bundleOf({quartz:game({translatable:false,strings:{}})})});await t.settle();
  assert.deepEqual(plain(await t.run('I18n.gameText("quartz", 3)')),{locale:'es',direction:'ltr'});
});

test('a big bundle is saved without the string tables, and a full disk is survived',async()=>{
  const big={};for(let i=0;i<300;i++)big['g'+i]=game({strings:{wins:'x'.repeat(1000)}});
  const t=setup({stored:spanish,bundle:bundleOf(big)});await t.settle();
  const saved=JSON.parse(t.storage.get(BUNDLE_KEY));
  assert.ok(t.storage.get(BUNDLE_KEY).length<200000);
  assert.equal(saved.data.games.g0.name,'Cristal');assert.equal('strings' in saved.data.games.g0,false);
  assert.equal(t.run('I18n.gameName("g5","")'),'Cristal'); // still used in this visit
  assert.equal((await t.run('I18n.gameText("g5", 3)')).strings.wins.length,1000);
  const full=setup({stored:spanish,bundle:bundleOf(),storageFails:true});await full.settle();
  assert.equal(full.run('I18n.t("ui.action.save")'),'Guardar');
});

test('when nothing could be translated, the games\' texts saved earlier are kept',async()=>{
  const old=bundleOf();
  const down={etag:'"b9"',body:bundleOf({quartz:game({name:'Quartz',description:'A classic',status:'unavailable',strings:{wins:'{name} wins!'}})},'unavailable').body};
  const t=setup({stored:{...spanish,[BUNDLE_KEY]:{etag:old.etag,data:old.body}},bundle:down});await t.settle();
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Cristal');
});

test('English asks for no bundle',async()=>{
  const t=setup({bundle:bundleOf()});await t.settle();
  assert.equal(t.bundleRequests.length,0);
});

test('switching language loads that language\'s bundle',async()=>{
  const t=setup({bundle:url=>url.endsWith('/es')?bundleOf():null});await t.settle();
  await t.run('I18n.choose("es")');
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Cristal');
  await t.run('I18n.choose("en")');
  assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Quartz');
});

const CACHE_RECENCY_KEY='game-platform.i18n-recency.v1';

test('successful translation cache reads and writes update shared recency without tracking choices',async()=>{
 const t=setup({stored:{...spanish,
  'game-platform.i18n-catalog.v1:es':CATALOGS.es,
  'game-platform.i18n-games.v1:es':GAMES_TEXT,
  'game-platform.i18n-locales.v1':LOCALES,
  'game-platform.auth.v1':{id:'owner',password:'private'},
 }});
 await t.settle();
 const first=JSON.parse(t.storage.get(CACHE_RECENCY_KEY));
 const keys=first.entries.map(entry=>entry.key);
 assert.ok(keys.includes('game-platform.i18n-catalog.v1:es'));
 assert.ok(keys.includes('game-platform.i18n-games.v1:es'));
 assert.ok(keys.includes('game-platform.i18n-locales.v1'));
 assert.ok(!keys.includes('game-platform.locale.v1'));
 assert.ok(!keys.includes('game-platform.auth.v1'));
 t.run('Date.now=()=>1'); // a clock adjustment must not reverse LRU order
 await t.run('I18n.choose("ar")');
 const after=JSON.parse(t.storage.get(CACHE_RECENCY_KEY));
 assert.ok(after.clock>first.clock);
 assert.equal(new Set(after.entries.map(entry=>entry.key)).size,after.entries.length);
 assert.equal(JSON.parse(t.storage.get('game-platform.locale.v1')),'ar');
 assert.equal(JSON.parse(t.storage.get('game-platform.auth.v1')).password,'private');
});

test('reading a cached bundle records use even when the server returns 304',async()=>{
 const old=bundleOf();
 const t=setup({stored:{...spanish,[BUNDLE_KEY]:{etag:old.etag,data:old.body},
  [CACHE_RECENCY_KEY]:{clock:10,entries:[{key:BUNDLE_KEY,at:10}]},
 },bundle:old});
 await t.settle();
 const log=JSON.parse(t.storage.get(CACHE_RECENCY_KEY));
 assert.ok(log.entries.find(entry=>entry.key===BUNDLE_KEY).at>10);
 assert.equal(t.bundleRequests[0].headers.get('if-none-match'),old.etag);
});

test('translation recency stays bounded and excludes non-cache keys from an older log',async()=>{
 const entries=Array.from({length:80},(_,i)=>({key:'game-platform.i18n-catalog.v1:old'+i,at:i+1}));
 entries.push({key:'game-platform.locale.v1',at:100},{key:'game-platform.auth.v1',at:101});
 const t=setup({stored:{[CACHE_RECENCY_KEY]:{clock:101,entries}}});
 await t.settle();
 const log=JSON.parse(t.storage.get(CACHE_RECENCY_KEY));
 assert.equal(log.entries.length,64);
 assert.ok(log.entries.every(entry=>entry.key==='game-platform.i18n-locales.v1'||entry.key.startsWith('game-platform.i18n-catalog.v1:')));
 assert.ok(!log.entries.some(entry=>entry.key==='game-platform.i18n-catalog.v1:old0'));
 assert.equal(log.entries.at(-1).key,'game-platform.i18n-locales.v1');
});

test('a failed recency write preserves the successful full bundle write',async()=>{
 const t=setup({stored:spanish,bundle:bundleOf(),storageFailureKeys:[CACHE_RECENCY_KEY]});
 await t.settle();
 const saved=JSON.parse(t.storage.get(BUNDLE_KEY));
 assert.deepEqual(saved.data.games.quartz.strings,{wins:'¡{name} gana!'});
 assert.equal(t.run('I18n.t("ui.action.save")'),'Guardar');
 assert.equal(t.storage.has(CACHE_RECENCY_KEY),false);
});

test('a failed cache write does not mark that cache as recently used',async()=>{
 const t=setup({stored:spanish,bundle:bundleOf(),storageFailureKeys:[BUNDLE_KEY]});
 await t.settle();
 assert.equal(t.storage.has(BUNDLE_KEY),false);
 const log=JSON.parse(t.storage.get(CACHE_RECENCY_KEY));
 assert.ok(!log.entries.some(entry=>entry.key===BUNDLE_KEY));
 assert.equal(t.run('I18n.gameName("quartz","Quartz")'),'Cristal');
});
