import {test} from 'node:test';
import assert from 'node:assert/strict';
import copy from '../src/platform/ui-copy.json';
import bundled from '../src/core/bundled-tictactoe.json';
import english from '../../../locales/en.json';
import spanish from '../../../locales/es.json';
import french from '../../../locales/fr.json';
import german from '../../../locales/de.json';
import portuguese from '../../../locales/pt.json';
import chinese from '../../../locales/zh.json';
import hindi from '../../../locales/hi.json';
import arabic from '../../../locales/ar.json';
import {configureI18n,copyText,gameTexts,getDirection,getLocale,getLocales,subscribeI18n,t,localizeGame,playerText} from '../src/platform/i18n';

const codes=['es','fr','de','pt','zh','hi','ar'];
const catalogs:Record<string,typeof english>={es:spanish,fr:french,de:german,pt:portuguese,zh:chinese,hi:hindi,ar:arabic};
test('shared interface dictionaries cover every locale with the same parameters',()=>{
  const parameters=(value:string)=>[...new Set([...value.matchAll(/\{(\w+)\}/g)].map(match=>match[1]))].sort();
  for(const [source,translations] of Object.entries(copy)){
    assert.deepEqual(Object.keys(translations).sort(),[...codes].sort(),source);
    for(const [locale,value] of Object.entries(translations)){
      assert.equal(typeof value,'string');assert.ok(value.trim(),`${source}:${locale}`);
      assert.deepEqual(parameters(value),parameters(source),`${source}:${locale}`);
    }
  }
  for(const identifier of ['buildplay.navigation.v2','https:','http:','buildplay:'])assert.ok(!Object.hasOwn(copy,identifier));
});
test('offline dictionaries include the account, sound, challenge, walkthrough and chat controls',()=>{
  // The per-locale checks above cannot detect a phrase absent from every dictionary.
  for(const phrase of [
    'Theme','Default','Game Night','Fun','Get chat messages, incoming calls, invitations, and match updates.',
    'Sound off','Sound on','Sound effects are quiet and only play for new moves.',
    'Play today’s challenge','Begin play','Replay walkthrough','Playback speed: {speed}×',
    'Skip to next explanation','New chat','Your user code · {code}','Conversation options','Emoji',
  ])assert.ok(Object.hasOwn(copy,phrase),phrase);
});
test('all seven translations work offline for missing catalog keys and the bundled game',async()=>{
  const values=new Map<string,string>();
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:(key:string)=>values.get(key)??null,setItem:(key:string,value:string)=>values.set(key,value)}});
  const original=globalThis.fetch;globalThis.fetch=(async()=>{throw new Error('Offline copy must not contact a server');}) as typeof fetch;
  try{
    for(const code of codes){
      await configureI18n('https://must-not-contact.test',code,true);
      assert.equal(copyText('Play history'),copy['Play history'][code as keyof typeof copy['Play history']]);
      for(const key of ['ui.match.you_won','ui.match.you_lost','ui.match.draw','ui.match.ended_early','ui.match.result_unavailable','ui.match.won','ui.match.player_n','ui.match.awaiting_sync'] as const){
        const params={name:'Alice {number}',number:2};
        const expected=catalogs[code][key].replace(/\{(\w+)\}/g,(_,name)=>String(params[name as keyof typeof params]));
        assert.equal(t(key,params,english[key]),expected,`offline match outcome: ${key}`);
      }
      assert.notEqual(t('ui.language.label',{},'Language'),'Language');
      assert.equal(getDirection(),code==='ar'?'rtl':'ltr');
      const texts=gameTexts(bundled);assert.ok(texts?.strings?.cell);assert.notEqual(texts.strings.cell,'Cell {n}');
      const name='Alice {v1}';assert.ok(copyText('Play {v0}',{v0:name}).includes(name));
    }
    await configureI18n('https://must-not-contact.test','en',true);assert.equal(copyText('Play history'),'Play history');
  }finally{globalThis.fetch=original;}
});

test('authored rules and tutorial translate literally and restore source fields on the same game object',async()=>{
  const values=new Map<string,string>();
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:(key:string)=>values.get(key)??null,setItem:(key:string,value:string)=>values.set(key,value)}});
  const original=globalThis.fetch;globalThis.fetch=(async()=>{throw new Error('Offline test');}) as typeof fetch;
  const game={id:'instruction-fixture',version:1,name:'Source name',description:'Source description',game_logic_rules:'Rule $1 [row].',game_ui_rules:'Move (disc).',tutorial_text:'Rule $1 [row].\n\nMove (disc).',translations:Object.fromEntries(codes.map(code=>[code,{display_name:`${code} name`,short_description:`${code} description`,game_logic_rules:`${code} full rules`,game_ui_rules:`${code} controls`,tutorial_strings:{'Rule $1 [row].':`${code} translated rule`,'Move (disc).':'Rule $1 [row].'}}]))};
  try{
    for(const code of codes){
      await configureI18n('https://must-not-contact.test',code,true);const translated=localizeGame(game);
      assert.equal(translated.name,`${code} name`);assert.equal(translated.description,`${code} description`);
      assert.equal(translated.game_logic_rules,`${code} full rules`);assert.equal(translated.game_ui_rules,`${code} controls`);
      assert.equal(translated.tutorial_text,`${code} translated rule\n\nRule $1 [row].`);
      await configureI18n('https://must-not-contact.test','en',true);const restored=localizeGame(translated);
      for(const field of ['name','description','game_logic_rules','game_ui_rules','tutorial_text'] as const)assert.equal(restored[field],game[field]);
    }
    await configureI18n('','ar',true);const sparse=localizeGame({...game,game_logic_rules:undefined,game_ui_rules:undefined,tutorial_text:undefined});
    assert.equal(sparse.game_logic_rules,'ar full rules');await configureI18n('','en',true);
    assert.equal(localizeGame(sparse).game_logic_rules,undefined);assert.equal(localizeGame(sparse).game_ui_rules,undefined);
  }finally{globalThis.fetch=original;await configureI18n('','en',true);}
});

test('player copy removes internal renderer names and markers without changing ordinary copy',()=>{
  for(const name of ['Quartz (Declarative)','Quartz [DECLARATIVE]','Quartz — declarative','Declarative: Quartz'])assert.equal(playerText(name),'Quartz');
  assert.equal(playerText('Unsupported declarative UI format'),'Unsupported UI format');
  assert.equal(playerText('A declarative game.\nUse highlighted destinations.'),'A game.\nUse highlighted destinations.');
  assert.equal(playerText('  {name} ·\n'), '  {name} ·\n');
});

test('cached catalogs and pinned game translations hide renderer terminology while source packages stay intact',async()=>{
  const values=new Map<string,string>();
  values.set('game-platform.i18n-bundle.v1:es',JSON.stringify({data:{messages:{'test.error':'Cannot open Declarative game {name}.'},games:{'internal-name':{version:2,name:'Cristal (Declarative)',description:'Juego declarative.'}}}}));
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:(key:string)=>values.get(key)??null,setItem:(key:string,value:string)=>values.set(key,value)}});
  const game={id:'internal-name',version:2,name:'Quartz (Declarative)',description:'A declarative game.',game_logic_rules:'Declarative: take turns.',game_ui_rules:'Use the declarative board.',tutorial_text:'Play declarative quartz.',server_code:'const engine="declarative";',renderer_type:'declarative',declarative_ui:{strings:{title:'Declarative Quartz'}},translations:{es:{display_name:'Cristal [Declarative]',short_description:'Juego declarative.',game_logic_rules:'Declarative: turnos.',game_ui_rules:'Tablero declarative.',tutorial_strings:{'Play declarative quartz.':'Juega declarative cristal.'}}}};
  const original=JSON.stringify(game);
  try{
    await configureI18n('','es',true);
    const localized=localizeGame(game);
    assert.equal(localized.name,'Cristal');assert.equal(localized.description,'Juego.');
    assert.equal(t('test.error',{name:'Quartz (Declarative)'},'Unavailable'),'Cannot open game Quartz.');
    assert.equal(copyText('Play {v0}',{v0:'Quartz (Declarative)'}),'Jugar a Quartz');
    for(const key of ['name','description','game_logic_rules','game_ui_rules','tutorial_text'] as const)assert.doesNotMatch(localized[key],/declarative/i);
    const pinned=localizeGame({...game,version:1});assert.equal(pinned.name,'Cristal');
    await configureI18n('','en',true);
    const restored=localizeGame(localized);assert.equal(restored.name,'Quartz');assert.equal(restored.description,'A game.');
    assert.equal(Reflect.get(restored,'_sourceText').name,game.name);assert.equal(restored.server_code,game.server_code);assert.equal(restored.renderer_type,'declarative');assert.deepEqual(restored.declarative_ui,game.declarative_ui);
    assert.equal(JSON.stringify(game),original);
  }finally{await configureI18n('','en',true);}
});


test('Portal shares JSON locale choices with the classic site and migrates bare values', async () => {
  const key = 'game-platform.locale.v1';
  const values = new Map<string, string>();
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  const originalFetch = globalThis.fetch;
  const urls: string[] = [];
  Object.defineProperty(globalThis, 'localStorage', {configurable: true, value: {
    getItem: (name: string) => values.get(name) ?? null,
    setItem: (name: string, value: string) => values.set(name, value),
  }});
  globalThis.fetch = (async input => {
    const path = new URL(String(input)).pathname;
    urls.push(path);
    return new Response(JSON.stringify(path === '/i18n/locales'
      ? {locales: [{code: 'en', direction: 'ltr'}, {code: 'fr', direction: 'ltr'}]}
      : {catalog: {messages: {'fixture.message': 'Bonjour'}}}));
  }) as typeof fetch;
  try {
    for (const saved of [JSON.stringify('fr'), 'fr']) {
      values.set(key, saved);
      urls.length = 0;
      await configureI18n('https://locale.test');
      assert.equal(getLocale(), 'fr');
      assert.equal(t('fixture.message'), 'Bonjour');
      assert.deepEqual(urls.filter(path => path.startsWith('/i18n/bundle/')), ['/i18n/bundle/fr']);
      assert.equal(values.get(key), JSON.stringify('fr'));
    }
  } finally {
    await configureI18n('', 'en', true);
    globalThis.fetch = originalFetch;
    if (previous) Object.defineProperty(globalThis, 'localStorage', previous);
    else Reflect.deleteProperty(globalThis, 'localStorage');
  }
});

test('a hidden former name follows the catalog on board headings without rewriting game actions',async()=>{
  const values=new Map<string,string>();
  values.set('game-platform.i18n-bundle.v1:es',JSON.stringify({data:{games:{
    renamed:{version:3,name:'Former Title',strings:{title:'Former Title',move:'Move'}},
    downloaded:{version:3,name:'New Title',strings:{title:'Former Title'}}
  }}}));
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:(key:string)=>values.get(key)??null,setItem:(key:string,value:string)=>values.set(key,value)}});
  const source={title:'Former Title (Declarative)',move:'Former Title',text_2:'Former Title',loc_7:'Play Former Title'};
  const game={id:'renamed',version:3,name:'New Title',description:'',hidden_alternative_names:['Former Title'],
    declarative_ui:{strings:source},translations:{es:{display_name:'Nuevo título',client_strings:{...source,title:'Anterior'}}}};
  const before=JSON.stringify(game);
  try{
    await configureI18n('','es',true);
    assert.equal(localizeGame(game).name,'Nuevo título');
    assert.deepEqual(gameTexts(game).strings,{...source,title:'Nuevo título',text_2:'Nuevo título'});
    assert.equal(gameTexts({...game,version:2,hidden_alternative_names:[]}).strings.title,'Anterior');
    assert.equal(gameTexts({...game,id:'downloaded',name:'Former Title',hidden_alternative_names:[]}).strings.title,'New Title');
    assert.equal(JSON.stringify(game),before);
  }finally{await configureI18n('','en',true);}
});

test('locale list keeps cached choices after persistent 504 and refreshes listeners on recovery',async()=>{
  const original=globalThis.fetch;
  const previous=Object.getOwnPropertyDescriptor(globalThis,'localStorage');
  const saved=new Map([['game-platform.i18n-locales.v1',JSON.stringify({locales:[{code:'fr',name:'Cached'}]})]]);
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{
    getItem:(key:string)=>saved.get(key)??null,setItem:(key:string,value:string)=>saved.set(key,value),
  }});
  const observed:string[]=[];
  const stop=subscribeI18n(()=>observed.push(getLocales()[0].name));
  let fail=true;
  globalThis.fetch=async input=>{
    if(!String(input).endsWith('/locales'))return new Response(JSON.stringify({messages:{}}));
    await new Promise(resolve=>setImmediate(resolve));
    return fail ? new Response(null,{status:504}) : new Response(JSON.stringify({locales:[{code:'fr',name:'Recovered'}]}));
  };
  try {
    await configureI18n('https://locale.test','fr');
    assert.equal(getLocales()[0].name,'Cached');
    fail=false;
    await configureI18n('https://locale.test','fr');
    assert.equal(getLocales()[0].name,'Recovered');
    assert.ok(observed.includes('Recovered'));
  }finally{
    stop();
    globalThis.fetch=original;
    if(previous)Object.defineProperty(globalThis,'localStorage',previous);
    else Reflect.deleteProperty(globalThis,'localStorage');
    await configureI18n('','en',true);
  }
});


test('restoring a validated locale bundle applies cached copy exactly once',async()=>{
  const original=globalThis.fetch;
  const previous=Object.getOwnPropertyDescriptor(globalThis,'localStorage');
  const saved=new Map<string,string>();
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{
    getItem:(key:string)=>saved.get(key)??null,setItem:(key:string,value:string)=>saved.set(key,value),
  }});
  let validated=false, notifications=0;
  const stop=subscribeI18n(()=>{notifications++;});
  globalThis.fetch=async(input,options)=>{
    if(String(input).endsWith('/locales'))return new Response(null,{status:503});
    if(new Headers(options?.headers).get('If-None-Match')==='"fixture"'){
      validated=true;
      return new Response(null,{status:304});
    }
    return new Response(JSON.stringify({catalog:{messages:{'test.cached':'Cached copy'}}}),{
      headers:{ETag:'"fixture"'},
    });
  };
  try{
    await configureI18n('https://locale.test','en');
    notifications=0;
    await configureI18n('https://locale.test','en');
    assert.equal(validated,true);
    assert.equal(t('test.cached'),'Cached copy');
    assert.equal(notifications,1);
  }finally{
    stop();
    globalThis.fetch=original;
    if(previous)Object.defineProperty(globalThis,'localStorage',previous);
    else Reflect.deleteProperty(globalThis,'localStorage');
    await configureI18n('','en',true);
  }
});
