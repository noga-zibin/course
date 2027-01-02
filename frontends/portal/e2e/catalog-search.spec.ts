import {test,expect,type Page,type TestInfo} from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import {createGame,createUser,createUserWithFixedAvatar,expectCompactPuzzle,loginAs,showFully,uniqueName} from './helpers';
import {stubAccountCatalog} from './account-catalog';
import {challengeGame,stubDailyChallenge} from './daily-challenge';

const packageFixture=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../src/core/bundled-tictactoe.json'),'utf8'));
const coverArt=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../../games/declarative/tictactoe.json'),'utf8')).images[0].svg;
async function expectDecodedCover(page:Page,row:string,name:string){
  const cover=page.getByTestId(row).getByRole('img',{name,exact:true});
  await cover.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode());
  await expect(cover).toBeInViewport();
}

const names=['Cobalt Alpha','Cobalt Bravo','Cobalt Charlie','Cobalt Delta','Cobalt Echo','Cobalt Foxtrot','Cobalt Golf','Cobalt Hotel','Quartz'];
const games=names.map((name,index)=>({...packageFixture,id:`search-fixture-${index}`,name,description:'A disposable search fixture.',cover_url:null,
  alternative_names:name==='Cobalt Foxtrot'?['Arctic Fox']:[]}));

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Catalog checks require a disposable loopback server.');
});

test('a direct game link shows cached play options before the rules download',async({page,request},info)=>{
  const name=uniqueName('Linked catalog game');
  const id=await createGame(request,name);
  await loginAs(page,await createUser(request,uniqueName('Catalog player')));
  await stubAccountCatalog(page.context(),{id,name});
  // Keep the challenge and artwork from arriving between the gallery's
  // control inventory and screenshot. Let the catalog rows load normally.
  const link=page.getByTestId('category-new').getByRole('link',{name,exact:true});
  let releasePreview!:()=>void;
  const previewGate=new Promise<void>(resolve=>{releasePreview=resolve;});
  await page.route(url=>url.pathname==='/daily-seed/today'||url.pathname.endsWith('/cover'),async route=>{
    await previewGate;
    await route.fallback();
  });
  try{
    await page.goto('/portal').then(()=>link.waitFor());
    await expect(link).toBeVisible();
    await expect(page.getByTestId('daily-seed-card')).toContainText('Loading today’s challenge…');
    await page.screenshot({path:info.outputPath('linked-catalog-pending.png')});
  }finally{releasePreview();}
  await waitForChallengeCover(page);
  await expectDecodedCover(page,'category-new',packageFixture.name);
  await page.screenshot({path:info.outputPath('linked-catalog-ready.png')});
  await showFully(link);
  await page.screenshot({path:info.outputPath('linked-catalog-card.png')});
  // The carousel paints before its cache write completes.
  await expect.poll(()=>page.evaluate(id=>Object.keys(localStorage).some(key=>
    key.startsWith('buildplay.shared.v1.') && JSON.parse(localStorage.getItem(key)!)
      .responses?.['/games/carousels/new']?.some((card:{id:string})=>card.id===id)),id)).toBe(true);

  let release!:()=>void;
  const downloading=new Promise<void>(resolve=>{release=resolve;});
  await page.route(url=>url.pathname==='/games/'+id||url.pathname.startsWith('/games/by-code/'),async route=>{
    await downloading;
    await route.continue();
  });
  try {
    // The cached summary, puzzle and cover paint independently of the rules.
    await page.goto('/game/'+id,{waitUntil:'domcontentloaded'})
      .then(()=>expectCompactPuzzle(page,'→','overview'))
      .then(()=>expectDecodedCover(page,'game-detail-scroll',name));
    await expect(page).not.toHaveURL('/game/'+id);
    await expect(page.getByRole('heading',{name,exact:true})).toBeVisible();
    await page.screenshot({path:info.outputPath('linked-game-cached.png')});
    for(const mode of ['play-pass','play-community']){
      const card=page.getByTestId(mode);
      const action=card.getByRole('button');
      await showFully(card);
      await expect(action).toBeEnabled();
      await expect(action).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(`linked-game-${mode}.png`)});
    }
    const detail=page.getByTestId('game-detail-scroll');
    await detail.evaluate(node=>node.scrollTo({top:0,behavior:'instant'}));
    const rules=page.getByTestId('game-detail-rules');
    await rules.click();
    await expect(rules).toHaveAttribute('aria-expanded','true');
    await expect(detail.getByText('Loading…',{exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('linked-rules-pending.png')});
    release();
    await expect(page.getByTestId('game-instructions')).toBeVisible();
    await expect(page.getByTestId('game-instructions')).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('linked-rules-ready.png')});
  } finally {release();}
});

async function captureCommunityAndLeaderboard(page:Page,info:TestInfo){
  const leaderboard=page.getByTestId('game-leaderboard');
  await expect(leaderboard.getByText('No ranked players yet.',{exact:true})).toBeVisible();
  await showFully(leaderboard);
  await expect(page.getByTestId('play-community')).toBeInViewport({ratio:1});
  await expect(page.getByTestId('play-community').getByRole('button')).toBeEnabled();
  await page.screenshot({path:info.outputPath('search-result-community-and-leaderboard.png')});
}

async function captureSearchResult(page:Page,info:TestInfo,name:string){
  await expect(page.getByRole('heading',{name,exact:true})).toBeInViewport({ratio:1});
  for(const mode of ['computer','online']){
    const action=page.getByTestId('play-'+mode).getByRole('button');
    await expect(action).toBeInViewport({ratio:1});
    await expect(action).toBeEnabled();
  }
  await page.screenshot({path:info.outputPath('search-result-detail.png')});
}

async function checkPlayChoices(page:Page,info:TestInfo){
  for(const mode of ['computer','online','pass','random']){
    const card=page.getByTestId('play-'+mode);
    await card.scrollIntoViewIfNeeded();
    await expect(card).toBeInViewport({ratio:1});
    await expect(card.getByRole('button')).toBeInViewport({ratio:1});
  }
  await captureCommunityAndLeaderboard(page,info);
}

// The challenge loads independently of Favorites, which may still be gated.
async function waitForChallengeCover(page:Page){
  await page.getByTestId('daily-seed-card').locator('img').first().evaluate((image:HTMLImageElement)=>image.decode());
}

async function waitForCatalogPreview(page:Page){
  await waitForChallengeCover(page);
  await page.getByRole('link',{name:'Cobalt Hotel',exact:true}).first().waitFor();
}

async function catalog(page:Page,searchReply?:(query:string)=>Promise<void>){
  await stubDailyChallenge(page,'not_played');
  const queries:string[]=[],invalid:string[]=[],libraryWrites:string[]=[],opens:string[]=[];
  page.on('request',request=>{if(/\/saved-games\//.test(new URL(request.url()).pathname)&&request.method()!=='GET')libraryWrites.push(request.method());});
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{pagination:true,search:'word-prefix'}}));
  await page.route('**/v2/games?*',route=>route.fulfill({json:{items:[games[0]],next_cursor:'not-displayed'}}));
  await page.route('**/games/suggestions?*',async route=>{
    const query=new URL(route.request().url()).searchParams.get('q')||'';
    queries.push(query);
    if(!query||query.length>120){invalid.push(query);return route.fulfill({json:[]});}
    if(searchReply)await searchReply(query);
    const words=query.toLowerCase().split(/\W+/);
    const items=games.filter(game=>{
      if(game.id===games[5].id&&'former cove'.includes(query.toLowerCase()))return true;
      return [game.name,...game.alternative_names].some(name=>words.every(word=>name.toLowerCase().split(/\W+/).some(part=>part.startsWith(word))));
    });
    return route.fulfill({json:items.slice(0,6)});
  });
  await page.route('**/games/popular',route=>route.fulfill({json:[games[0],games[8]]}));
  await page.route('**/users/me/recent-games',route=>route.fulfill({json:[games[0]]}));
  await page.route('**/v2/users/me/saved-games?*',route=>route.fulfill({json:{items:[games[7]],next_cursor:null}}));
  await page.route('**/v2/matches?*',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.route(url=>/^\/games\/search-fixture-\d+(?:\/versions\/1)?$/.test(url.pathname),route=>{
    const pathname=new URL(route.request().url()).pathname,id=pathname.split('/')[2];if(!pathname.includes('/versions/'))opens.push(id);return route.fulfill({json:games.find(game=>game.id===id)});
  });
  await page.route(url=>/^\/games\/search-fixture-\d+\/(leaderboard|vote)$/.test(url.pathname),route=>{
    const [, ,game_id,resource]=new URL(route.request().url()).pathname.split('/');
    return route.fulfill({json:resource==='leaderboard'
      ?{game_id,entries:[],you:null,placement_matches:5}
      :{game_id,my_vote:null,my_comment:'',ratings:null,percent_up:null}});
  });
  return {queries,invalid,libraryWrites,opens};
}

test('search suggestions load independently of the public browse rows',async({page,request},info)=>{
  await page.setViewportSize({width:412,height:915});
  await loginAs(page,await createUser(request,uniqueName('Search before browsing')));
  let releaseBrowse!:()=>void,releaseSuggestions!:()=>void;
  const browseGate=new Promise<void>(resolve=>{releaseBrowse=resolve;});
  const suggestionsGate=new Promise<void>(resolve=>{releaseSuggestions=resolve;});
  const observed=await catalog(page,()=>suggestionsGate);
  await page.route('**/storage/capabilities',route=>route.fulfill({
    json:{pagination:true,game_carousels:true,catalog_carousels:true},
  }));
  await page.route('**/v2/games/carousels',async route=>{
    await browseGate;
    await route.fulfill({json:[{id:'board',title:'Classical Board Games',has_games:true}]});
  });
  await page.route('**/v2/games/carousels/board?*',route=>route.fulfill({json:{items:[games[0]],next_cursor:null}}));
  try{
    await page.goto('/portal#games').then(()=>waitForCatalogPreview(page));
    const searchArea=page.getByTestId('game-search');
    const search=searchArea.getByRole('combobox',{name:'Search games',exact:true});
    const browseLoading=page.getByTestId('catalog-loading');
    const searchLoading=searchArea.getByText('Loading…',{exact:true});
    const browseHeading=page.getByRole('heading',{name:'Classical Board Games',exact:true});
    await expect(browseLoading).toHaveText('Loading games…');
    await expect(searchArea.getByText('Loading games…',{exact:true})).toHaveCount(0);
    await expect(search).toBeEditable();
    await expect(searchLoading).toHaveCount(0);
    await search.fill('arctic fox');
    await expect.poll(()=>observed.queries).toEqual(['arctic fox']);
    await expect(searchLoading).toBeVisible();
    await expect(searchLoading).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('search-suggestions-pending.png')});
    releaseSuggestions();
    await expect(searchArea.getByRole('option',{name:'Cobalt Foxtrot (Arctic Fox)',exact:true})).toBeVisible();
    await expect(searchLoading).toHaveCount(0);
    await expect(browseLoading).toBeVisible();
    await expect(browseHeading).toHaveCount(0);
    await expect(searchArea.getByRole('option',{name:'Cobalt Foxtrot (Arctic Fox)',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('search-before-browse.png')});
    await showFully(browseLoading);
    await page.screenshot({path:info.outputPath('browse-rows-pending.png')});
    releaseBrowse();
    await expect(browseHeading).toBeVisible();
    await expect(browseLoading).toHaveCount(0);
    const card=page.getByTestId('category-board').getByRole('link',{name:'Cobalt Alpha',exact:true});
    await showFully(card);
    await expect(browseHeading).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('browse-rows-loaded.png')});
  }finally{releaseBrowse();releaseSuggestions();}
});

test('catalog keeps recent/popular discovery and offers bounded name suggestions without library or refresh controls',async({page,request},info)=>{
  await page.setViewportSize({width:info.project.name==='mobile'?390:1440,height:844});
  const user=await createUser(request,uniqueName('Catalog player'));await loginAs(page,user);
  let releaseFirst!:()=>void;
  const firstReply=new Promise<void>(resolve=>{releaseFirst=resolve;});
  const observed=await catalog(page,async query=>{if(query==='c')await firstReply;});
  await page.goto('/portal#games').then(()=>waitForCatalogPreview(page));
  const search=page.getByRole('combobox',{name:'Search games',exact:true});await expect(search).toBeVisible();
  await expect(page.getByRole('heading',{name:'Recently played',exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:'POPULAR GAMES',exact:true})).toBeVisible();
  for(const name of ['All games','Saved games','Refresh','Load more games'])await expect(page.getByRole('button',{name,exact:true})).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'All games',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:/^(?:Save|Unsave) /})).toHaveCount(0);
  const loading=page.getByTestId('game-search').getByText('Loading…',{exact:true});
  // Hold the first reply so the local options and the complete list are
  // separate checkpoints even when the loopback response is immediate.
  try{
    await search.fill('c').then(()=>expect.poll(()=>observed.queries).toEqual(['c']));
    await expect(page.getByRole('option',{name:'Cobalt Alpha',exact:true})).toBeVisible();
    await expect(loading).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('single-letter-local-suggestions.png')});
  }finally{releaseFirst();}
  await expect(page.getByRole('option')).toHaveCount(6);
  await expect(loading).toHaveCount(0);
  await expect(page.getByRole('option').last()).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('single-letter-search-results.png')});
  await search.fill('?!');await expect(page.getByRole('listbox')).toHaveCount(0);expect(observed.queries).toEqual(['c']);
  await search.fill('co').then(()=>expect(page.getByRole('option')).toHaveCount(6));
  await expect.poll(()=>observed.queries.includes('co')).toBe(true);
  await expect(loading).toHaveCount(0);
  await search.press('ArrowDown');
  const selected=page.getByRole('option').first();await expect(selected).toHaveAttribute('aria-selected','true');
  await expect(search).toHaveAttribute('aria-activedescendant',(await selected.getAttribute('id'))!);
  await expect(selected).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('keyboard-highlighted-search-result.png')});
  await search.press('Escape');await expect(page.getByRole('listbox')).toHaveCount(0);
  await search.fill('x'.repeat(80)).then(async()=>{
    await expect.poll(()=>observed.queries.some(query=>query.length===80)).toBe(true);
    await expect(loading).toHaveCount(0);
    await expect(page.getByText('No games found. Try another search.',{exact:true})).toBeVisible();
  });
  await expect(page.getByRole('option')).toHaveCount(0);
  await expect(page.getByText('No games found. Try another search.',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('search-no-results.png')});
  const foxtrot=page.getByRole('option',{name:'Cobalt Foxtrot',exact:true});
  await search.fill('Cobalt fo').then(()=>expect(foxtrot).toBeVisible());
  await search.fill('ormer Co').then(()=>expect(foxtrot).toBeVisible());
  await expect(page.getByRole('option',{name:'Cobalt Foxtrot',exact:true})).toHaveText('Cobalt Foxtrot');
  await expect(page.getByRole('option',{name:/Former Cove/})).toHaveCount(0);
  const alternate=page.getByRole('option',{name:'Cobalt Foxtrot (Arctic Fox)',exact:true});
  await search.fill('arctic f').then(()=>expect(alternate).toBeVisible());
  await expect(alternate).toHaveText('Cobalt Foxtrot (Arctic Fox)');
  await expect(page.getByRole('option')).toHaveCount(1);
  await expect(loading).toHaveCount(0);
  await expect(alternate).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('search-matching-alias.png')});
  await search.press('ArrowDown');await search.press('Enter');
  await captureSearchResult(page,info,'Cobalt Foxtrot');
  await checkPlayChoices(page,info);
  expect(observed.opens).toEqual(['search-fixture-5']);
  expect(observed.invalid).toEqual([]);expect(observed.libraryWrites).toEqual([]);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
});

test('submitting before remote suggestions arrive opens the result once',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Quick search')));
  // Capturing the filled field can take longer than the search debounce.
  // Keep the remote-only result unavailable until Enter has been delivered.
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const observed=await catalog(page,()=>gate);
  const result=page.getByRole('heading',{name:'Cobalt Foxtrot',exact:true});
  try{
    await page.goto('/portal#games').then(()=>waitForCatalogPreview(page));
    const search=page.getByRole('combobox',{name:'Search games',exact:true});
    const loading=page.getByTestId('game-search').getByText('Loading…',{exact:true});
    await search.fill('arctic fox').then(()=>loading.waitFor());
    await expect(page.getByRole('option')).toHaveCount(0);
    await expect(loading).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('search-submit-pending-suggestions.png')});
    await search.press('Enter').then(async()=>{
      release();
      await expect(result).toBeVisible();
    });
  }finally{release();}
  expect(observed.opens).toEqual([games[5].id]);
  await captureSearchResult(page,info,'Cobalt Foxtrot');
  await captureCommunityAndLeaderboard(page,info);
});

test('a server rerank preserves the keyboard-highlighted game',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Keyboard search')));
  const observed=await catalog(page);
  let release!:()=>void;
  const waiting=new Promise<void>(resolve=>{release=resolve;});
  await page.route(url=>url.pathname==='/games/suggestions'&&url.searchParams.get('q')==='co',async route=>{
    await waiting;
    await route.fulfill({json:[games[1],games[0]]});
  });
  try{
    await page.goto('/portal#games').then(()=>waitForCatalogPreview(page));
    const search=page.getByRole('combobox',{name:'Search games',exact:true});
    const alpha=page.getByRole('option',{name:'Cobalt Alpha',exact:true});
    await search.fill('co');
    await expect(page.getByRole('option').first()).toHaveText('Cobalt Alpha');
    await search.press('ArrowDown');
    await expect(alpha).toHaveAttribute('aria-selected','true');
    await expect(alpha).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('search-highlight-before-rerank.png')});
    release();
    await expect(page.getByRole('option').first()).toHaveText('Cobalt Bravo');
    await expect(alpha).toHaveAttribute('aria-selected','true');
    await expect(alpha).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('search-highlight-after-rerank.png')});
    await search.press('Enter');
    await captureSearchResult(page,info,'Cobalt Alpha');
    expect(observed.opens).toEqual([games[0].id]);
  }finally{release();}
});

test('late suggestions cannot replace newer typing and a real suggestion tap opens the chosen game',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Search suggestions player')));
  await page.setViewportSize({width:info.project.name==='mobile'?390:1440,height:844});
  let release!:()=>void,entered!:()=>void;
  const gate=new Promise<void>(done=>{release=done;}),started=new Promise<void>(done=>{entered=done;});
  const observed=await catalog(page,async prefix=>{if(prefix==='co'){entered();await gate;}});
  try{
    await page.goto('/portal#games').then(()=>waitForCatalogPreview(page));const search=page.getByRole('combobox',{name:'Search games',exact:true});
    const first=page.waitForResponse(response=>new URL(response.url()).pathname==='/games/suggestions'&&new URL(response.url()).searchParams.get('q')==='co');
    await search.fill('co').then(()=>started);
    const loading=page.getByTestId('game-search').getByText('Loading…',{exact:true});
    await expect(loading).toBeInViewport({ratio:1});
    await expect(page.getByRole('option',{name:'Cobalt Alpha',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('search-first-query-pending.png')});
    const latest=page.waitForResponse(response=>new URL(response.url()).pathname==='/games/suggestions'&&new URL(response.url()).searchParams.get('q')==='quartz');
    await search.fill('quartz').then(async()=>{
      await (await latest).finished();
      await expect(loading).toHaveCount(0);
      await expect(page.getByRole('option',{name:'Quartz',exact:true})).toBeVisible();
    });
    await expect.poll(()=>observed.queries.includes('quartz')).toBe(true);
    release();await (await first).finished();
    await expect(page.getByRole('option')).toHaveCount(1);await expect(page.getByRole('option',{name:'Cobalt Alpha',exact:true})).toHaveCount(0);
    const quartz=page.getByRole('option',{name:'Quartz',exact:true});
    await expect(quartz).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('search-latest-query-wins.png')});
    if(info.project.name==='mobile')await quartz.tap();
    else await quartz.click();
    await captureSearchResult(page,info,'Quartz');
    await checkPlayChoices(page,info);
    expect(observed.invalid).toEqual([]);
  }finally{release();}
});

test('a malformed catalog search keeps local suggestions available and can be retried',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Search retry player')));
  await catalog(page);
  let attempts=0;
  const release:Array<()=>void>=[];
  const gates=[0,1].map(()=>new Promise<void>(resolve=>release.push(resolve)));
  await page.route(url=>url.pathname==='/games/suggestions'&&url.searchParams.get('q')==='cobalt',async route=>{
    const index=attempts++;
    await gates[index];
    await route.fulfill({json:index===0?[null]:[games[5]]});
  });
  const checkLocalMatches=async()=>{
    for(const name of ['Cobalt Alpha','Cobalt Hotel']){
      await expect(page.getByRole('option',{name,exact:true})).toBeVisible();
    }
  };
  const loading=page.getByTestId('game-search').getByText('Loading…',{exact:true});
  try{
    await page.goto('/portal#games').then(()=>waitForCatalogPreview(page));
    for(const name of ['Cobalt Alpha','Cobalt Hotel']){
      await expect(page.getByRole('link',{name,exact:true}).first()).toBeVisible();
    }
    await page.getByRole('combobox',{name:'Search games',exact:true}).fill('cobalt');
    await expect(loading).toBeVisible();
    await checkLocalMatches();
    await page.screenshot({path:info.outputPath('local-suggestions-pending.png')});
    release[0]();
    await expect(page.getByText('Search is unavailable. Try again.',{exact:true})).toBeVisible();
    await expect(page.getByText('Invalid list response',{exact:true})).toHaveCount(0);
    await checkLocalMatches();
    await expect(page.getByRole('button',{name:'Try again',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('local-suggestions-retry.png')});
    await page.getByRole('button',{name:'Try again',exact:true}).click();
    await expect(loading).toBeVisible();
    await checkLocalMatches();
    await page.screenshot({path:info.outputPath('local-suggestions-retrying.png')});
    release[1]();
    await expect(page.getByRole('option',{name:'Cobalt Foxtrot',exact:true})).toBeVisible();
    await expect(page.getByText('Search is unavailable. Try again.',{exact:true})).toHaveCount(0);
    await page.screenshot({path:info.outputPath('local-suggestions-recovered.png')});
    expect(attempts).toBe(2);
  }finally{for(const done of release)done();}
});

test('both game carousels load additional pages at the horizontal edge',async({page,request},info)=>{
  const user=await createUser(request,uniqueName('Carousel player'));await loginAs(page,user);
  await catalog(page);
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{pagination:true,game_carousels:true}}));
  const requests={recentGames:[] as string[],popularGames:[] as string[]};
  for(const [kind,path] of [['recentGames','/v2/users/me/recent-games'],['popularGames','/v2/games/popular']] as const){
    await page.route(url=>url.pathname===path,route=>{
      const cursor=new URL(route.request().url()).searchParams.get('cursor')||'first';
      requests[kind].push(cursor);
      const items=(cursor==='first'?games.slice(0,8):cursor==='empty'?[]:games.slice(8))
        .map(game=>({...game,name:`${kind} ${game.name}`}));
      return route.fulfill({json:{items,next_cursor:cursor==='first'?'empty':cursor==='empty'?'last':null}});
    });
  }
  await page.goto('/portal#games').then(()=>waitForCatalogPreview(page));
  await expect(page.getByRole('link',{name:'Cobalt Hotel',exact:true}).first()).toBeVisible();
  for(const kind of ['recentGames','popularGames'] as const){
    const row=page.getByTestId(kind);
    await expect(row.getByRole('link',{name:`${kind} Cobalt Alpha`,exact:true})).toBeVisible();
    await row.scrollIntoViewIfNeeded();
    // Recent and popular cards share a layout, but page independently.
    await expect(row.getByRole('link',{name:`${kind} Cobalt Alpha`,exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`first-page-${kind}.png`)});
    const requestedPages=()=>requests[kind].filter(cursor=>cursor!=='first');

    await expect(async()=>{
      await row.evaluate(async element=>{
        element.scrollLeft=0;
        await new Promise(requestAnimationFrame);
        element.scrollLeft=element.scrollWidth;
      });
      await expect.poll(requestedPages,{timeout:1000}).toEqual(['empty','last']);
    }).toPass({timeout:10000});
    const last=row.getByRole('link',{name:`${kind} Quartz`,exact:true});
    await expect(last).toBeVisible();
    await row.evaluate(element=>{element.scrollLeft=element.scrollWidth;});
    await expect(last).toBeInViewport({ratio:1});
    await expect(row.getByRole('button',{name:/^Game details: /}).last()).toBeInViewport({ratio:1});
    await expect(page.getByTestId('catalog-next-'+kind)).toBeDisabled();
    await page.screenshot({path:info.outputPath(`last-page-${kind}.png`)});
  }
});

test('the catalog warms one continuation and fetches deeper pages when browsing',async({page,request},info)=>{
  await page.setViewportSize({width:390,height:844});
  const user=await createUser(request,uniqueName('Category player'));await loginAs(page,user);
  await catalog(page);
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{pagination:true,game_carousels:true,catalog_carousels:true}}));
  await page.route('**/v2/games/carousels',route=>route.fulfill({json:[
    {id:'board',title:'Classical Board Games'},
    ...Array.from({length:5},(_,i)=>({id:`group-${i}`,title:`Group ${i}`})),
    {id:'miscellaneous',title:'Miscellaneous'},
  ]}));
  const lowerRows:string[]=[];
  await page.route(/\/v2\/games\/carousels\/(group-\d|miscellaneous)\?/,route=>{
    lowerRows.push(new URL(route.request().url()).pathname.split('/').at(-1)!);
    return route.fulfill({json:{items:[games[0]],next_cursor:null}});
  });
  const paths=[
    ['category-board','/v2/games/carousels/board','Classical Board Games'],
    ['recentGames','/v2/users/me/recent-games','Recently played'],
  ] as const;
  const cards=Array.from({length:25},(_,index)=>({...games[0],id:'prefetch-'+index,name:'Card '+(index+1)}));
  const requests=new Map<string,number[]>();
  for(const [kind,pathname] of paths){
    const starts:number[]=[];
    requests.set(kind,starts);
    await page.route(url=>url.pathname===pathname,route=>{
      const params=new URL(route.request().url()).searchParams;
      expect(params.get('limit')).toBe('10');
      const start=Number(params.get('cursor')||'0'),end=Math.min(start+10,cards.length);
      starts.push(start);
      return route.fulfill({json:{items:cards.slice(start,end),next_cursor:end<cards.length?String(end):null}});
    });
  }
  await page.goto('/portal#games').then(()=>waitForCatalogPreview(page));
  const lastHeading=page.getByRole('heading',{name:'Miscellaneous',exact:true});
  await expect(lastHeading).toBeVisible();
  await expect.poll(()=>lowerRows.includes('miscellaneous')).toBe(true);
  await expect(page.getByRole('heading',{name:/popular games/i})).toHaveCount(0);
  for(const [kind,,title] of paths){
    // An independent account refresh may reread the first page.
    const nextPages=()=>requests.get(kind)?.filter(start=>start!==0);
    await expect.poll(nextPages).toEqual([10]);
    // Rows can warm their next page before their virtualized cards mount.
    await page.getByRole('heading',{name:title,exact:true}).scrollIntoViewIfNeeded();
    const row=page.getByTestId(kind);
    await expect(row.getByRole('link',{name:'Card 1',exact:true})).toBeVisible();
    await row.scrollIntoViewIfNeeded();
    const previous = page.getByTestId(`catalog-previous-${kind}`);
    const next = page.getByTestId(`catalog-next-${kind}`);
    await expect(previous).toBeDisabled();
    const step=await row.evaluate(element=>{
      const [first,second]=element.querySelectorAll('[role="link"]');
      return second.getBoundingClientRect().left-first.getBoundingClientRect().left;
    });
    await next.focus();
    // At 390px Next advances one card. Do not capture the smooth scroll
    // while parts of three cards are visible or interrupt it with scroll(15).
    await next.press('Enter').then(async()=>{
      await expect.poll(()=>row.evaluate(element=>element.scrollLeft)).toBeGreaterThan(0);
      await expect.poll(()=>row.evaluate(element=>element.scrollLeft)).toBe(Math.round(step));
    });
    await expect(previous).toBeEnabled();
    await expect(row.getByRole('link',{name:'Card 2',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`second-card-${kind}.png`)});
    const scroll=async(index:number)=>row.evaluate((element,left)=>{element.scrollLeft=left;},index*step);
    await expect(async()=>{
      await scroll(15);
      await expect.poll(nextPages,{timeout:1000}).toEqual([10,20]);
    }).toPass({timeout:10000});
    await expect(async()=>{
      await scroll(24);
      await expect(row.getByRole('link',{name:'Card 25',exact:true})).toBeInViewport({timeout:1000});
    }).toPass({timeout:10000});
    // Both rows end on the same card. Keep each heading and its complete
    // last action in the gallery even when their layout samples are similar.
    await expect(next).toBeDisabled();
    await expect(page.getByRole('heading',{name:title,exact:true})).toBeInViewport({ratio:1});
    await expect(row.getByRole('link',{name:'Card 25',exact:true})).toBeInViewport({ratio:1});
    await expect(row.getByRole('button',{name:/^Game details: /}).last()).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`last-card-${kind}.png`)});
  }

  await lastHeading.scrollIntoViewIfNeeded();
  const lastRow=page.getByTestId('category-miscellaneous');
  const lastCard=lastRow.getByRole('link');
  await lastCard.scrollIntoViewIfNeeded();
  await expect(lastCard).toBeInViewport({ratio:1});
  // The details button is a sibling of the cover and description link.
  await lastRow.scrollIntoViewIfNeeded();
  await expect(lastRow.getByRole('button',{name:/^Game details: /})).toBeInViewport({ratio:1});
  await expect(lastCard).toBeInViewport({ratio:1});
  expect(lowerRows.filter(row=>row==='miscellaneous')).toHaveLength(1);
  await page.screenshot({path:info.outputPath('last-category-loaded.png')});
});

test('narrow catalog prioritizes visible covers, limits prefetch and retries a rate-limited cover',async({page,request},info)=>{
  await page.setViewportSize({width:390,height:1440});
  const user=await createUser(request,uniqueName('Cover reader'));
  await loginAs(page,user);
  await catalog(page);
  const cards=games.map((game,i)=>({...game,cover_url:`/cover-priority/${i}.svg`}));
  for (const path of ['/users/me/recent-games','/games/popular']) {
    await page.route(url=>url.pathname===path,route=>route.fulfill({json:cards}));
  }
  const started:number[]=[];
  const rateLimitedIndex=5;
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  await page.route('**/cover-priority/*.svg',async route=>{
    const index=Number(new URL(route.request().url()).pathname.split('/').pop()!.split('.')[0]);
    started.push(index);
    if(index<2) await gate;
    if(index===rateLimitedIndex&&started.filter(value=>value===index).length===1) {
      return route.fulfill({status:429,headers:{'Retry-After':'1','X-BuildPlay-Busy':'1'}});
    }
    await route.fulfill({contentType:'image/svg+xml',body:coverArt});
  });
  try {
    await page.goto('/portal#games').then(()=>waitForCatalogPreview(page));
    await expect.poll(()=>[...started].sort()).toEqual([0,1]);
    await expect(page.getByTestId('recentGames')).toBeVisible();
    expect(started).toHaveLength(2);
  } finally { release(); }
  await expect.poll(()=>[...started].sort()).toEqual([0,1,2]);
  await expectDecodedCover(page,'recentGames',cards[0].name);
  await expectDecodedCover(page,'recentGames',cards[1].name);
  // Keep the priority measurement above at the original scroll position.
  // The second requested cover is only a sliver until its card is centered.
  for(const card of cards.slice(0,2)){
    const row=page.getByTestId('recentGames');
    await showFully(row.getByRole('link',{name:card.name,exact:true}));
    await expect(row.getByRole('img',{name:card.name,exact:true})).toBeInViewport({ratio:1});
  }
  const card=cards[rateLimitedIndex];
  const row=page.getByTestId('recentGames');
  await showFully(row.getByRole('link',{name:card.name,exact:true}));
  await expectDecodedCover(page,'recentGames',card.name);
  expect(started.filter(index=>index===rateLimitedIndex)).toHaveLength(2);
  await expect(row.getByRole('img',{name:card.name,exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('recovered-rate-limited-cover.png')});
  // With the challenge below Recently played, the popular actions are
  // below the fold. Scroll only after measuring prefetch and retry counts.
  const popular=page.getByTestId('popularGames');
  for(const [index,{name}] of cards.slice(0,2).entries()){
    await showFully(popular.getByRole('link',{name,exact:true}));
    await expectDecodedCover(page,'popularGames',name);
    await expect(popular.getByRole('button',{name:`Game details: ${name}`,exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`popular-cover-and-action-${index}.png`)});
  }
});

test('Favorites covers render while startup reads recover from a transport failure',async({page,request})=>{
  await page.setViewportSize({width:390,height:797});
  await loginAs(page,await createUser(request,uniqueName('Catalog startup')));
  await catalog(page);
  await page.addInitScript(()=>{
    const notices:string[]=[];
    const denied = {translations:0, downloads:0};
    Object.assign(window,{catalogStartupNotices:notices, catalogDeniedWrites:denied});
    const write = Storage.prototype.setItem;
    Storage.prototype.setItem = function(key, value) {
      if (this === localStorage && (key.startsWith('game-platform.i18n-') || key.startsWith('buildplay.shared.v1.'))) {
        if (key.startsWith('game-platform.i18n-')) denied.translations++;
        else denied.downloads++;
        throw new DOMException('The quota has been exceeded.', 'QuotaExceededError');
      }
      write.call(this,key,value);
    };
    new MutationObserver(()=>{
      for(const node of document.querySelectorAll('[role="alert"]')) notices.push(node.textContent||'');
    }).observe(document,{subtree:true,childList:true,characterData:true});
  });
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{pagination:true,game_carousels:true,catalog_carousels:true}}));
  await page.route('**/users/me/notifications?*',route=>route.abort('failed'));
  await page.route(url=>/^\/users\/[^/]+$/.test(url.pathname),route=>route.abort('failed'));
  let matchReads=0;
  await page.route('**/v2/matches?*',route=>{
    matchReads++;
    return route.fulfill({json:{items:[],next_cursor:null}});
  });
  let favoritesReads=0;
  let releaseFavorites!:()=>void;
  const favoritesReady=new Promise<void>(resolve=>{releaseFavorites=resolve;});
  await page.route('**/v2/users/me/saved-games?*',async route=>{
    if(++favoritesReads===1)return route.abort('failed');
    await favoritesReady;
    return route.fulfill({json:{items:[{...games[7],cover_url:'/catalog-startup-cover.svg'}],next_cursor:null}});
  });
  let coverReads=0;
  await page.route('**/catalog-startup-cover.svg',route=>{
    if(++coverReads===1)return route.abort('failed');
    return route.fulfill({contentType:'image/svg+xml',body:coverArt});
  });
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  let manifestReads=0;
  await page.route('**/v2/games/carousels',async route=>{
    if(++manifestReads===1)return route.abort('failed');
    await gate;
    await route.fulfill({json:[{id:'board',title:'Classical Board Games'}]});
  });
  await page.route('**/v2/games/carousels/board?*',route=>route.fulfill({json:{items:[games[0]],next_cursor:null}}));
  try{
    // Keep the challenge-only view observable before Favorites recovers.
    // The independent carousel request stays blocked through cover decode.
    try{
      await page.goto('/portal#games').then(()=>waitForChallengeCover(page));
      await expect(page.getByTestId('daily-seed-play')).toBeInViewport({ratio:1});
      await expect.poll(()=>favoritesReads).toBe(2);
    }finally{releaseFavorites();}
    await expect(page.getByTestId('savedGames').getByRole('img',{name:'Cobalt Hotel'})).toBeVisible();
    await expectDecodedCover(page,'savedGames',games[7].name);
    const saved=page.getByTestId('savedGames');
    await showFully(saved.getByRole('link',{name:'Cobalt Hotel',exact:true}));
    await expect(saved.getByRole('img',{name:'Cobalt Hotel',exact:true})).toBeInViewport({ratio:1});
    await expect(saved.getByRole('button',{name:/^Game details: /})).toBeInViewport({ratio:1});
    expect(coverReads).toBe(2);
    await expect.poll(()=>manifestReads).toBe(2);
    expect(favoritesReads).toBe(2);
    expect(matchReads).toBe(0);
  }finally{release();}
  await expect(page.getByRole('heading',{name:'Classical Board Games'})).toBeVisible();
  await expect.poll(()=>matchReads).toBeGreaterThan(0);
  const recovered=page.getByTestId('category-board').getByRole('link',{name:'Cobalt Alpha',exact:true});
  await page.getByTestId('category-board').scrollIntoViewIfNeeded();
  await expect(page.getByTestId('category-board').getByRole('button',{name:/^Game details: /})).toBeInViewport({ratio:1});
  await expect(recovered).toBeInViewport({ratio:1});
  // Include the first catalog poll after bootstrap, with profile reads still failing.
  await expect.poll(()=>favoritesReads,{timeout:10000}).toBeGreaterThan(2);
  await expect.poll(()=>page.evaluate(()=>Object.values(Reflect.get(window,'catalogDeniedWrites') as Record<string,number>)
    .every(count=>count>0))).toBe(true);
  expect(coverReads).toBe(2);
  const notices=await page.evaluate(()=>Reflect.get(window,'catalogStartupNotices') as string[]);
  expect(notices.filter(text=>/failed to fetch|load failed|could not load games|quota|pending saves/i.test(text))).toEqual([]);
});

test('phone catalog keeps recent game details in view below the agent prompt',async({page,request},info)=>{
  await page.setViewportSize({width:390,height:844});
  await loginAs(page,await createUserWithFixedAvatar(request,uniqueName('Recently played phone')));
  await catalog(page);
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{pagination:true,personal_agent:true}}));
  await page.route('**/v2/users/me/saved-games?*',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  const recent=[{...games[0],description:'Get three of your marks in a row on a 3×3 grid.'},
    {...games[1],name:'A longer title on two lines',description:'A longer description that wraps across three lines with space for the rating below.'},games[2]];
  await page.route('**/users/me/recent-games',route=>route.fulfill({json:recent}));
  await page.route('**/games/ratings?*',route=>route.fulfill({json:{ratings:{[recent[1].id]:{ratings:5,percent_up:80}}}}));
  const row=page.getByTestId('recentGames');
  const rating=row.getByTestId('game-card-rating');
  await page.goto('/portal#games').then(()=>rating.waitFor());
  await expect(page.getByTestId('agent-teaser')).toBeInViewport({ratio:1});
  const details=row.getByRole('button',{name:/^Game details: /});
  const previous=page.getByTestId('catalog-previous-recentGames');
  await expect(previous).toBeDisabled();
  await expect(details.first()).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('phone-recent-details.png')});
  // The rating and button enter the viewport before smooth scrolling ends.
  // Finish each click at the card boundary before the gallery takes its snapshot.
  const step=await details.evaluateAll(([first,second])=>
    Math.round(second.getBoundingClientRect().left-first.getBoundingClientRect().left));
  const atOffset=(left:number)=>expect.poll(()=>row.evaluate(element=>element.scrollLeft)).toBe(left);
  await page.getByTestId('catalog-next-recentGames').click().then(()=>atOffset(step));
  await expect(previous).toBeEnabled();
  await expect(row.getByRole('link',{name:recent[1].name,exact:true})).toBeInViewport({ratio:1});
  await expect(rating).toBeInViewport({ratio:1});
  await expect(details.nth(1)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('phone-recent-rated.png')});
  await previous.click().then(()=>atOffset(0));
  await expect(previous).toBeDisabled();
  await expect(details.first()).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('phone-recent-return.png')});
});

test('a lone recent game leaves the next discovery section in view on a laptop',async({page,request},info)=>{
  await page.setViewportSize({width:1366,height:900});
  await loginAs(page,await createUserWithFixedAvatar(request,uniqueName('Recently played laptop')));
  await catalog(page);
  await page.route('**/storage/capabilities',route=>route.fulfill({json:{pagination:true,personal_agent:true}}));
  await page.route('**/v2/users/me/saved-games?*',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.route('**/daily-puzzles/today',route=>route.fulfill({json:null}));
  await page.route('**/games/ratings?*',route=>route.fulfill({json:{ratings:{[games[0].id]:{ratings:5,percent_up:80}}}}));
  await page.goto('/portal#games').then(()=>waitForChallengeCover(page));
  const row=page.getByTestId('recentGames');
  const details=row.getByRole('button',{name:'Game details: '+games[0].name,exact:true});
  await expect(page.getByTestId('agent-teaser')).toBeInViewport({ratio:1});
  await expect(row.getByRole('link',{name:games[0].name,exact:true})).toBeInViewport({ratio:1});
  await expect(row.getByTestId('game-card-rating')).toBeInViewport({ratio:1});
  await expect(details).toBeInViewport({ratio:1});
  await expect(page.getByTestId('daily-seed-card')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('laptop-recent-discovery.png')});
  await page.setViewportSize({width:390,height:844});
  await expect(details).toBeInViewport({ratio:1});
  await expect.poll(()=>row.evaluate(el=>el.scrollWidth-el.clientWidth)).toBe(0);
});

test('tablet catalog pages show three complete recently played cards',async({page,request},info)=>{
  await page.setViewportSize({width:820,height:1024});
  await loginAs(page,await createUserWithFixedAvatar(request,uniqueName('Tablet carousel')));
  await catalog(page);
  const recent=games.slice(0,6).map(game=>({...game,
    description:'Plan your route across the board and collect the most points to win.'}));
  await page.route('**/users/me/recent-games',route=>route.fulfill({json:recent}));
  await page.route('**/v2/users/me/saved-games?*',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  const row=page.getByTestId('recentGames');
  const previous=page.getByTestId('catalog-previous-recentGames');
  const next=page.getByTestId('catalog-next-recentGames');
  const expectPage=async(start:number)=>{
    for(const game of recent.slice(start,start+3)){
      const link=row.getByRole('link',{name:game.name,exact:true});
      await expect(link.getByText(game.description,{exact:true})).toBeInViewport({ratio:1});
      await expect(row.getByRole('button',{name:'Game details: '+game.name,exact:true})).toBeInViewport({ratio:1});
    }
  };
  // The challenge can replace Popular games below the carousel between
  // the first card's control inventory and its screenshot.
  await page.goto('/portal#games').then(()=>waitForChallengeCover(page)).then(()=>expectPage(0));
  await expect(page.getByTestId('daily-seed-play')).toBeInViewport({ratio:1});
  await expect(previous).toBeDisabled();
  await expect(next).toBeEnabled();
  await page.screenshot({path:info.outputPath('tablet-recent-first-page.png')});
  await next.click().then(()=>expect.poll(()=>row.evaluate(el=>el.scrollWidth-el.clientWidth-el.scrollLeft)).toBe(0));
  await expectPage(3);
  await expect(next).toBeDisabled();
  await expect(previous).toBeEnabled();
  await page.screenshot({path:info.outputPath('tablet-recent-second-page.png')});
  await previous.click().then(()=>expect.poll(()=>row.evaluate(el=>el.scrollLeft)).toBe(0));
  await expectPage(0);
  await expect(previous).toBeDisabled();
});

test('Daily Challenge loading keeps recently played actions in place on a tablet',async({page,request},info)=>{
  await page.setViewportSize({width:820,height:1024});
  await loginAs(page,await createUser(request,uniqueName('Recently played tablet')));
  await catalog(page);
  await page.route('**/users/me/recent-games',route=>route.fulfill({json:games.slice(0,2)}));
  await page.route('**/v2/users/me/saved-games?*',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  let releaseChallenge!:()=>void;
  const pendingChallenge=new Promise<void>(resolve=>{releaseChallenge=resolve;});
  await page.route('**/daily-seed/today',async route=>{
    await pendingChallenge;
    await route.fulfill({json:{...challengeGame,seed:42,status:'not_played',has_cover:false,streak:{current:0,best:0}}});
  });
  const details=page.getByTestId('recentGames').getByRole('button',{name:/^Game details: /});
  const positions=()=>details.evaluateAll(buttons=>buttons.map(button=>button.getBoundingClientRect().top));
  const expectBothInView=async()=>{
    await expect(details).toHaveCount(2);
    await expect(details.nth(0)).toBeInViewport({ratio:1});
    await expect(details.nth(1)).toBeInViewport({ratio:1});
  };
  try{
    await page.goto('/portal#games').then(expectBothInView);
    await expect(page.getByTestId('daily-seed-card')).toContainText('Loading today’s challenge…');
    const before=await positions();
    await page.screenshot({path:info.outputPath('tablet-recent-challenge-loading.png')});
    releaseChallenge();
    await expect(page.getByTestId('daily-seed-play')).toBeVisible();
    await expectBothInView();
    expect(await positions()).toEqual(before);
    await page.screenshot({path:info.outputPath('tablet-recent-challenge-ready.png')});
  }finally{releaseChallenge();}
});

test('catalog keeps the first popular card in place when personal lists resolve empty',async({page,request},info)=>{
  await page.setViewportSize({width:390,height:844});
  await loginAs(page,await createUser(request,uniqueName('Empty personal catalog')));
  await catalog(page);
  const personalLists=/\/users\/me\/(?:saved-games|recent-games)$/;
  const requested=new Set<string>();
  let release!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const isPersonalList=(url:URL)=>personalLists.test(url.pathname);
  await page.route(isPersonalList,async route=>{
    const pathname=new URL(route.request().url()).pathname;
    requested.add(pathname);
    await gate;
    await route.fulfill({json:pathname.startsWith('/v2/')?{items:[],next_cursor:null}:[]});
  });
  try{
    await page.goto('/portal#games').then(()=>waitForChallengeCover(page));
    const first=page.getByTestId('popularGames').getByRole('link',{name:'Cobalt Alpha',exact:true});
    await first.scrollIntoViewIfNeeded();
    await expect(first).toBeInViewport();
    await expect.poll(()=>requested.size).toBe(2);
    const personal=page.getByRole('heading',{name:/^(Favorites|Recently played)$/});
    const top=()=>first.evaluate(element=>element.getBoundingClientRect().top);
    const before=await top();
    const pendingHeadings=await personal.count();
    await page.screenshot({path:info.outputPath('popular-before-empty-lists.png')});
    const replies=Array.from(requested,pathname=>page.waitForResponse(response=>new URL(response.url()).pathname===pathname));
    release();
    await Promise.all(replies.map(async reply=>(await reply).finished()));
    await first.evaluate(()=>new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
    await expect(personal).toHaveCount(0);
    expect(await top()).toBeCloseTo(before,0);
    expect(pendingHeadings).toBe(0);
    await page.screenshot({path:info.outputPath('popular-after-empty-lists.png')});
  }finally{release();}
});

test('catalog shows categories before personal rows and reserves carousel height before cards arrive',async({page,request},info)=>{
  await page.setViewportSize({width:390,height:844});
  await loginAs(page,await createUser(request,uniqueName('Stable catalog')));
  await catalog(page);
  await page.route('**/storage/capabilities',route=>route.fulfill({
    json:{pagination:true,game_carousels:true,catalog_carousels:true},
  }));
  await page.route('**/v2/games/carousels',route=>route.fulfill({json:[
    {id:'new',title:'New Games',has_games:false},
    {id:'board',title:'Classical Board Games',has_games:true},
    {id:'cards',title:'Card Games',has_games:true},
    {id:'empty',title:'Empty Games',has_games:true},
  ]}));
  let showFavorites!:()=>void,showRecent!:()=>void,showCards!:()=>void;
  const favoritesGate=new Promise<void>(resolve=>{showFavorites=resolve;});
  const recentGate=new Promise<void>(resolve=>{showRecent=resolve;});
  const cardsGate=new Promise<void>(resolve=>{showCards=resolve;});
  await page.route('**/v2/users/me/saved-games?*',async route=>{
    await favoritesGate;
    await route.fulfill({json:{items:[games[7]],next_cursor:null}});
  });
  await page.route('**/v2/users/me/recent-games?*',async route=>{
    await recentGate;
    await route.fulfill({json:{items:[games[1]],next_cursor:null}});
  });
  await page.route('**/v2/games/carousels/board?*',async route=>{
    await cardsGate;
    await route.fulfill({json:{items:games.slice(0,4),next_cursor:null}});
  });
  await page.route('**/v2/games/carousels/cards?*',route=>route.fulfill({json:{items:[games[0]],next_cursor:null}}));
  await page.route('**/v2/games/carousels/empty?*',async route=>{
    await cardsGate;
    await route.fulfill({json:{items:[],next_cursor:null}});
  });
  try {
    const manifest=page.waitForResponse(response=>new URL(response.url()).pathname==='/v2/games/carousels');
    await page.goto('/portal#games').then(()=>waitForChallengeCover(page));
    await (await manifest).finished();
    await expect(page.getByTestId('daily-seed-play')).toBeInViewport({ratio:1});
    const search=page.getByRole('combobox',{name:'Search games',exact:true});
    const loading=page.getByTestId('catalog-loading');
    await expect(search).toBeEditable();
    await expect(loading).toHaveCount(0);
    const favoritesHeading=page.getByRole('heading',{name:'Favorites',exact:true});
    const recentHeading=page.getByRole('heading',{name:'Recently played',exact:true});
    await expect(favoritesHeading).toHaveCount(0);
    await expect(recentHeading).toHaveCount(0);
    const lowerHeading=page.getByRole('heading',{name:'Card Games',exact:true});
    await expect(lowerHeading).toBeVisible();
    await expect(page.getByRole('heading',{name:'New Games',exact:true})).toHaveCount(0);
    const boardHeading=page.getByRole('heading',{name:'Classical Board Games',exact:true});
    await expect(boardHeading).toBeInViewport({ratio:1});
    const rowLoading=page.getByTestId('catalog-loading-category-board');
    await expect(rowLoading).toHaveText('Loading games…');
    await showFully(rowLoading);
    const emptyHeading=page.getByRole('heading',{name:'Empty Games',exact:true});
    await expect(emptyHeading).toBeVisible();
    await page.screenshot({path:info.outputPath('public-categories-before-personal-rows.png')});
    const offset=(element:Element)=>element.getBoundingClientRect().top-
      document.querySelector('[data-testid="page-content"]')!.getBoundingClientRect().top;
    // Show the space reserved for the delayed board row before it fills.
    await expect(page.getByTestId('daily-seed-play')).toBeVisible();
    await lowerHeading.scrollIntoViewIfNeeded();
    await expect(lowerHeading).toBeInViewport({ratio:1});
    await expect(page.getByTestId('category-board').getByRole('link',{name:'Cobalt Alpha',exact:true})).toHaveCount(0);
    await page.screenshot({path:info.outputPath('public-catalog-with-reserved-category-space.png')});
    const top=await lowerHeading.evaluate(offset);
    showCards();
    await boardHeading.scrollIntoViewIfNeeded();
    await expect(page.getByTestId('catalog-next-category-board')).toBeVisible();
    await expect(rowLoading).toHaveCount(0);
    await expect(emptyHeading).toHaveCount(0);
    const finalTop=await lowerHeading.evaluate(offset);
    expect(finalTop).toBeCloseTo(top,0);
    // Preserve the offset comparison before scrolling to inspect both rows.
    for(const id of ['category-board','category-cards']){
      if(id==='category-cards')await lowerHeading.scrollIntoViewIfNeeded();
      const row=page.getByTestId(id);
      const first=row.getByRole('link',{name:'Cobalt Alpha',exact:true});
      await row.scrollIntoViewIfNeeded();
      await expect(row.getByRole('button',{name:/^Game details: /}).first()).toBeInViewport({ratio:1});
      await expect(first).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(`${id}-before-personal-rows.png`)});
    }
    const card=await page.getByTestId('category-board').getByRole('link',{name:'Cobalt Alpha',exact:true}).elementHandle();
    showRecent();
    await expect(page.getByTestId('recentGames')).toBeVisible();
    await expect(recentHeading).toBeVisible();
    await expect(favoritesHeading).toHaveCount(0);
    const recent=page.getByTestId('recentGames').getByRole('link',{name:games[1].name,exact:true});
    await showFully(recent);
    await expect(recent).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('recently-played-before-favorites.png')});
    showFavorites();
    await expect(page.getByTestId('savedGames')).toBeVisible();
    await expect(favoritesHeading).toBeVisible();
    expect(await card!.evaluate(element=>element.isConnected)).toBe(true);
    const favorite=page.getByTestId('savedGames').getByRole('link',{name:games[7].name,exact:true});
    await showFully(favorite);
    await expect(favorite).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('favorites-settled-after-public-catalog.png')});
  } finally {
    showFavorites();
    showRecent();
    showCards();
  }
});
