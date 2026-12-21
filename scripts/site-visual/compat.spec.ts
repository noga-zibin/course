import {test,expect} from '@playwright/test';

test.beforeEach(async({page,baseURL})=>{
  if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
  await page.route('**/visual-host',route=>route.fulfill({contentType:'text/html',body:
    '<!doctype html><meta name="viewport" content="width=device-width"><style>body{margin:0;background:#10141f;color:white}main,iframe{width:100%;height:100vh;border:0}</style><main></main>'}));
  // The host has no content until each case mounts its own UI.
  const response=await page.goto('/visual-host');
  expect(response?.ok()).toBe(true);
});

test('sandboxed tutorial localizes its heading and input label',async({page})=>{
  await page.addScriptTag({url:'/static/tutorial-frame.js'});
  await page.evaluate(()=>{
    const frame=document.createElement('iframe');
    frame.title='Tutorial';
    frame.setAttribute('sandbox','allow-scripts');
    frame.srcdoc=(window as any).TutorialFrame.documentSource(
      '<style>body{background:#10141f;color:white;font:18px sans-serif;padding:20px}input{padding:12px}</style>'+
      '<h1>Practice</h1><label>Move<input aria-label="Move" placeholder="Move"></label>',
      {Practice:'Práctica',Move:'Movimiento'},'es','ltr');
    document.querySelector('main')!.append(frame);
  });
  const player=page.frameLocator('iframe');
  await expect(player.getByRole('heading',{name:'Práctica'})).toBeVisible();
  const field=player.getByRole('textbox',{name:'Movimiento'});
  await field.fill('A1',{timeout:5000});
  await expect(field).toHaveValue('A1');
});

test('embedded renderer displays platform board, receives state and unmounts',async({page})=>{
  page.on('pageerror',error=>console.warn('Board error',error.message));
  page.on('requestfailed',request=>console.warn('Board asset',request.url(),request.failure()?.errorText));
  // Use the same opaque-frame static asset transport as the historical
  // document regression in renderer.spec.ts. The sandbox cannot request
  // loopback assets from the address space of the browser test harness.
  await page.route('**/static/app/**',async route=>{
    const response=await route.fetch();
    expect(response.ok()).toBeTruthy();
    await route.fulfill({response});
  });
  await page.addScriptTag({url:'/static/declarative-ui.js'});
  await page.evaluate(async()=>{
    const w=window as any;
    const spec={format:'buildplay-ui',version:1,viewport:{width:320,height:240},
      boards:[{id:'board',kind:'grid',x:0,y:0,width:320,height:240,rows:3,columns:4}],
      piece_types:{marker:{shape:'circle',width:40,height:40,color:'#55aa99'}},
      ui_code:'const gameUI={reduce(m){return {scene:{pieces:[{id:"dot",type:"marker",board:"board",position:{cell:"2"},actions:[],aria_label:"Marker"}],controls:[{id:"continue",kind:"button",label:"Ready"}]}}}};'};
    w.host=w.DeclarativeUI.mount(document.querySelector('main'),spec,{onReady:()=>{w.ready=true;},onScene:()=>{w.sawScene=true;}});
  });
  await expect.poll(()=>page.evaluate(()=>(window as any).ready)).toBeTruthy();
  await page.evaluate(async()=>{
    const w=window as any;
    await w.host.send({type:'state_changed',status:'ongoing',move_count:0,my_player_index:0,acting_for_player_index:0,view:{}});
    await w.host.whenIdle();
  });
  await expect.poll(()=>page.evaluate(()=>(window as any).sawScene)).toBeTruthy();
  const frame=page.frameLocator('iframe');
  await expect(frame.getByRole('button',{name:'Ready',exact:true})).toBeVisible();
  await page.evaluate(()=>(window as any).host.destroy());
  await expect(page.locator('iframe')).toHaveCount(0);
});

test('standalone language selector, persisted Arabic and return to English',async({page},info)=>{
  const mount=async()=>{
    await page.evaluate(()=>{
      document.querySelector('main')!.innerHTML=
        '<header class="topbar"></header><h1 data-i18n="ui.language">Language</h1><button data-i18n="ui.action.save">Save</button>';
    });
    await page.addScriptTag({url:'/static/shared/device-storage.js'});
    await page.addScriptTag({url:'/static/i18n.js'});
    await page.evaluate('I18n.ready');
  };
  await mount();
  const picker=page.locator('#language-picker');
  await expect(picker).toBeVisible();
  for(const code of ['es','ar']){
    await picker.selectOption(code,{timeout:5000})
      .then(()=>expect(page.locator('html')).toHaveAttribute('lang',code));
    await expect(page.getByRole('heading')).toBeVisible();
  }
  await expect.poll(()=>page.evaluate(()=>(window as any).BuildPlayStorage.getItem('game-platform.locale.v1'))).toContain('ar');
  await page.reload().then(mount);
  await expect(page.locator('html')).toHaveAttribute('dir','rtl');
  await expect(picker).toHaveValue('ar');
  // These views look identical to the earlier Arabic and initial English
  // frames. Keep independent evidence of persistence and the return trip.
  await page.screenshot({path:info.outputPath('restored-arabic.png')});
  await picker.selectOption('en',{timeout:5000})
    .then(()=>expect(page.locator('html')).toHaveAttribute('dir','ltr'));
  await expect(picker).toHaveValue('en');
  await expect(page.getByRole('button',{name:'Save',exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('returned-english.png')});
});
