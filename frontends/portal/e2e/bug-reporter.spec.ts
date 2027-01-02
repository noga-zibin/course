import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {capturePassAndPlaySetup,confirmPassAndPlay,showFully,selectDrawerItem,checkDrawer,createGame,createUser,E2E_ADMIN_HEADERS,loginAs,uniqueName} from './helpers';
import {test,expect,type Page} from '@playwright/test';
import {verifiedSignInFixtures,logoutAndSignIn} from './auth-fixtures';

test.beforeEach(async({baseURL})=>{if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Bug reporter tests require a disposable loopback server.');});
const label='Report a bug or request a feature';

async function openReportConsent(page:Page){
  const dialog=page.getByRole('dialog',{name:'Report a bug or feature request',exact:true});
  const allow=dialog.getByRole('button',{name:'Allow and send',exact:true});
  // The gallery records the click as soon as it resolves. Wait for the
  // account preference lookup to replace the busy draft with the prompt.
  await dialog.getByRole('button',{name:'Send report',exact:true}).click()
    .then(()=>expect(allow).toBeInViewport({ratio:1}));
  await expect(dialog.getByRole('button',{name:'Cancel',exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText('This applies across devices. You can change it in Account.',{exact:true})).toBeInViewport({ratio:1});
  return allow;
}

const gameFailures = {
  presentation_evaluation: 'throw new Error("https://example.test/private-error-message");',
  scene_preparation: 'return {scene:{pieces:"private-game-state"}};',
  move_handling: 'return {...reduce.call(this,input,local),make_move:{fixture:"private-move"}};',
};

for (const [stage, failure] of Object.entries(gameFailures)) {
  test(`automatic game reports identify ${stage} without private diagnostics`,async({page,request},info)=>{
    const gameId=await createGame(request,uniqueName('Automatic game report'));
    const host=await createUser(request,uniqueName('Report host'));
    const guest=await createUser(request,uniqueName('Report guest'));
    const created=await request.post('/matches',{headers:{'X-User-Id':host.id,'X-User-Password':host.password},data:{game_id:gameId}});
    expect(created.ok()).toBeTruthy();
    const match=await created.json();
    const joined=await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':guest.id,'X-User-Password':guest.password},data:{}});
    expect(joined.ok()).toBeTruthy();
    await page.route(url=>[`/matches/${match.id}/game`,`/games/${gameId}`,`/games/${gameId}/versions/${match.game_version}`].includes(url.pathname),async route=>{
      const response=await route.fetch();
      const game=await response.json();
      game.declarative_ui.ui_code+=`\n{const reduce=gameUI.reduce;gameUI.reduce=function(input,local){${failure}};}`;
      await route.fulfill({response,json:game});
    });
    const sent:any[]=[];
    await page.route('**/bug-reports',route=>{
      sent.push(route.request().postDataJSON());
      return route.fulfill({status:201,json:{id:'automatic-game-fixture',status:'open'}});
    });
    await loginAs(page,host);
    const consent=page.getByRole('dialog',{name:'Send automatic error reports?',exact:true});
    const allow=consent.getByRole('button',{name:'Allow automatic reports',exact:true});
    await page.goto(`/portal#match=${match.id}`).then(()=>expect(allow).toBeInViewport({ratio:1}));
    await expect(consent.getByRole('button',{name:'Don’t send',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`${stage}-report-consent.png`)});
    await allow.click();
    const gameReport=()=>sent.find(body=>body.diagnostics.automatic_error.kind==='game_error');
    await expect.poll(()=>gameReport()?.diagnostics.automatic_error.gameFailureStage).toBe(stage);
    const report=gameReport();
    expect(report.diagnostics.context.portalBundle).toMatch(/^[0-9a-f]{32}$/);
    expect(report.diagnostics.automatic_error.stack.split('\n').filter(Boolean).every((offset:string)=>/^\d+:\d+$/.test(offset))).toBe(true);
    const body=JSON.stringify(report);
    for (const privateValue of ['private-error-message','private-game-state','private-move','https://example.test',match.id,host.id,guest.id]) {
      expect(body).not.toContain(privateValue);
    }
    const board=page.getByTestId('game-stage');
    await expect(board.getByRole('alert')).toBeInViewport({ratio:1});
    await expect(board.getByLabel('Loading game board',{exact:true})).toHaveCount(0);
    await expect(consent).toHaveCount(0);
    await page.screenshot({path:info.outputPath(`${stage}-board-error.png`)});
  });
}

test('the report composer and send button stay visible below the preview on a short screen',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Report player')));
  await page.setViewportSize({width:390,height:420});
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(async()=>{
    // At this height the catalog defers mounting the row beneath the challenge.
    const newGames=page.getByRole('heading',{name:/^new games$/i});
    await newGames.evaluate(node=>node.scrollIntoView({block:'center',behavior:'instant'}));
    await waitForAccountCatalog(page);
    await page.getByTestId('page-title').scrollIntoViewIfNeeded();
  });
  const dialog=page.getByRole('dialog',{name:'Report a bug or feature request',exact:true});
  const preview=dialog.getByTestId('bug-report-scroll');
  const atEnd=()=>expect.poll(()=>preview.evaluate(node=>node.scrollTop>0&&node.scrollHeight-node.clientHeight-node.scrollTop<=2)).toBe(true);
  // The loaded carousel remains mounted below this short viewport. Check
  // the work done during capture without relying on CI machine speed.
  const carousel=page.getByTestId('category-new');
  await expect(carousel).not.toBeInViewport();
  await carousel.evaluate(node=>{
    const clone=node.cloneNode.bind(node);
    node.cloneNode=deep=>{node.dataset.cloned='true';return clone(deep);};
  });
  await page.getByRole('button',{name:label,exact:true}).first().click().then(atEnd);
  const image=dialog.getByRole('img',{name:'Screenshot captured before opening this report'});
  await expect(image).toBeInViewport({ratio:1});
  await expect(carousel).not.toHaveAttribute('data-cloned','true');
  await expect(dialog.getByRole('button',{name:'Remove screenshot'})).toBeInViewport({ratio:1});
  const input=dialog.getByRole('textbox',{name:'Bug or feature request'});
  const send=dialog.getByRole('button',{name:'Send report',exact:true});
  await expect(input).toBeInViewport({ratio:1});
  await expect(send).toBeInViewport({ratio:1});
  await input.fill('The report controls are visible on a short screen.');
  await expect(send).toBeEnabled();
  await expect(dialog.getByTestId('bug-report-button')).toHaveCount(0);
  await expect(input).toBeFocused();
  await expect(input).toHaveValue('The report controls are visible on a short screen.');
  await page.screenshot({path:info.outputPath('short-report-draft-with-preview.png')});
  const restore=dialog.getByRole('button',{name:'Restore screenshot'});
  const inputBox=await input.boundingBox();
  await dialog.getByRole('button',{name:'Remove screenshot'}).click().then(atEnd);
  await expect(image).toHaveCount(0);
  await expect(restore).toBeInViewport({ratio:1});
  await expect.poll(()=>restore.evaluate(button=>{
    const viewport=button.closest('[data-testid="bug-report-scroll"]')!.getBoundingClientRect();
    const bounds=button.getBoundingClientRect();
    const style=getComputedStyle(button);
    const ring=Math.max(2,parseFloat(style.outlineWidth)+parseFloat(style.outlineOffset));
    return bounds.left-ring>=viewport.left && bounds.right+ring<=viewport.right;
  })).toBe(true);
  expect(await input.boundingBox()).toEqual(inputBox);
  await page.screenshot({path:info.outputPath('short-report-preview-removed.png')});
  await restore.click().then(atEnd);
  await expect(image).toBeInViewport({ratio:1});
  await expect(dialog.getByRole('button',{name:'Remove screenshot'})).toBeInViewport({ratio:1});
  await expect(send).toBeInViewport({ratio:1});
  await expect(input).toHaveValue('The report controls are visible on a short screen.');
  await page.screenshot({path:info.outputPath('short-report-preview-restored.png')});
  const help=dialog.getByText('Describe what happened, what you expected, or the feature you would like.',{exact:true});
  await help.scrollIntoViewIfNeeded();
  await expect(help).toBeInViewport({ratio:1});
  await expect(input).toBeInViewport({ratio:1});
  await expect(send).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('short-report-instructions-and-send.png')});
});

test.describe('HTTP error reporting with an active service worker',()=>{
  test.use({serviceWorkers:'allow'});
  test('the active service worker skips 404s and reports other script HTTP errors',async({page,context},info)=>{
    const sent:any[]=[];
    await page.route('**/bug-reports',route=>{
      sent.push(route.request().postDataJSON());
      return route.fulfill({status:201,json:{id:'automatic-http-fixture',status:'open'}});
    });
    const guest=page.getByRole('button',{name:'Play as guest',exact:true});
    await page.goto('/portal').then(()=>expect(guest).toBeInViewport({ratio:1}));
    await page.screenshot({path:info.outputPath('worker-report-before-consent.png')});
    await expect(page.locator('#site-bug-button')).toHaveCount(0);
    // Let the worker finish precaching before checking that it controls this tab.
    await page.evaluate(async()=>{await navigator.serviceWorker.ready;});
    await expect.poll(()=>page.evaluate(()=>!!navigator.serviceWorker.controller)).toBe(true);
    const missing='/missing-automatic-http-fixture';
    const workerResponse=page.waitForResponse(response=>new URL(response.url()).pathname===missing&&response.fromServiceWorker());
    const result=await page.evaluate(async path=>{
      const response=await fetch(path+'?private=fixture-query-value');
      const xhrStatus=await new Promise<number>((resolve,reject)=>{
        const xhr=new XMLHttpRequest();
        xhr.open('POST',path);
        xhr.onload=()=>resolve(xhr.status);
        xhr.onerror=()=>reject(new Error('Fixture XHR did not return an HTTP response'));
        xhr.send();
      });
      return [response.status,xhrStatus];
    },missing);
    expect(result).toEqual([404,404]);
    expect((await workerResponse).status()).toBe(404);
    expect(await page.evaluate(()=>fetch('/health?private=fixture-query-value',{method:'POST'}).then(response=>response.status))).toBe(405);
    const prompt=page.getByRole('dialog',{name:'Send automatic error reports?',exact:true});
    const allow=prompt.getByRole('button',{name:'Allow automatic reports',exact:true});
    await expect(allow).toBeInViewport({ratio:1});
    await expect(prompt.getByRole('button',{name:'Don’t send',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('worker-report-consent.png')});
    await allow.click();
    await expect.poll(()=>sent.filter(body=>body.diagnostics.automatic_error.kind==='http_error').map(body=>body.text).sort()).toEqual([
      'Automatic client error (http_error): HTTP 405 POST /health',
    ]);
    expect(sent.find(body=>body.diagnostics.automatic_error.kind==='http_error').diagnostics.automatic_error).toMatchObject({
      method:'POST',status:405,operation:'service_health',
    });
    expect(JSON.stringify(sent)).not.toContain('fixture-query-value');
    await expect(page.getByRole('button',{name:'Turn off automatic reports',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('worker-report-consent-recorded.png')});

    await context.setOffline(true);
    expect(await page.evaluate(()=>fetch('/offline-automatic-http-fixture').then(()=>false,()=>true))).toBe(true);
    await context.setOffline(false);
    // Capture the static stars supported by the error page, not two phases of its infinite twinkle.
    await page.emulateMedia({reducedMotion:'reduce'});
    expect((await page.goto('/navigation-automatic-http-fixture'))?.status()).toBe(404);
    await expect(page.getByRole('link',{name:/^Back to games/})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('worker-report-not-found.png')});
    expect(sent.some(body=>/offline-automatic-http-fixture|navigation-automatic-http-fixture/.test(body.text))).toBe(false);
  });
});

test('Portal waits for consent, remembers it and removes queued reports on withdrawal',async({page,request},info)=>{
  const user=await createUser(request,'Automatic report account with a long display name');
  await loginAs(page,user);
  const sent:any[]=[];
  await page.route('**/bug-reports',route=>{
    sent.push({body:route.request().postDataJSON(),headers:route.request().headers()});
    return route.fulfill({status:503,json:{detail:'Intentional unavailable-report fixture'}});
  });
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(user.display_name));
  await expect(page.getByTestId('bug-report-button')).toHaveCount(1);
  await expect(page.locator('#site-bug-button')).toHaveCount(0);
  await page.evaluate(()=>{
    window.dispatchEvent(new ErrorEvent('error',{message:'Script error.',lineno:0,colno:0}));
    window.dispatchEvent(new PromiseRejectionEvent('unhandledrejection',{
      promise:Promise.resolve(),reason:new TypeError('Failed to fetch'),
    }));
    // Even a large console history must not be included in automatic reports.
    for(let index=0;index<100;index++)console.warn('界'.repeat(1000)+index);
    const message='Portal automatic marker password=private-automatic-value';
    for(let index=0;index<2;index++)window.dispatchEvent(new ErrorEvent('error',{message,error:new Error(message)}));
    void Promise.reject(new Error('Portal rejected-promise automatic marker'));
  });
  const allow=page.getByRole('button',{name:'Allow automatic reports',exact:true});
  await expect(allow).toBeVisible();
  expect(sent).toHaveLength(0);
  await allow.click();
  await expect.poll(()=>sent.length).toBe(2);
  expect(JSON.stringify(sent)).not.toContain('界');
  expect(sent.every(row=>row.body.automatic===true&&row.body.screenshot===null)).toBe(true);
  expect(sent.every(row=>row.headers['x-user-id']===user.id)).toBe(true);
  expect(sent.map(row=>row.body.diagnostics.automatic_error.kind).sort()).toEqual(['script_error','unhandled_rejection']);
  expect(JSON.stringify(sent.map(row=>row.body))).not.toContain('private-automatic-value');
  await page.evaluate(()=>window.dispatchEvent(new ErrorEvent('error',{message:'Script error.',lineno:12,colno:9})));
  await expect.poll(()=>sent.length).toBe(3);
  expect(sent[2].body.diagnostics.automatic_error.stack).toBe('12:9');
  expect(sent[2].body.diagnostics.context.portalBundle).toMatch(/^[0-9a-f]{32}$/);
  for(const purpose of ['build','agent','report']){
    const saved=await request.patch('/me/consents',{
      headers:{'X-User-Id':user.id,'X-User-Password':user.password},data:{purpose,allow:true},
    });
    expect(saved.ok()).toBeTruthy();
  }
  const permissions=page.getByRole('button',{name:'Permissions',exact:true});
  const resets=page.getByRole('button',{name:'Ask again next time',exact:true});
  const withdraw=page.getByRole('button',{name:'Turn off automatic reports',exact:true});
  await selectDrawerItem(page,'account');
  await expect(permissions).toHaveAttribute('aria-expanded','false');
  await expect(resets).toHaveCount(0);
  await expect(withdraw).toHaveCount(0);
  await expect(page.getByRole('switch',{name:'Account push notifications',exact:true})).toBeVisible();
  await permissions.click();
  await expect(permissions).toHaveAttribute('aria-expanded','true');
  await expect(resets).toHaveCount(3);
  await showFully(withdraw);
  await expect(page.getByText('Automatic error reports',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('automatic-reports-enabled.png')});
  await withdraw.click().then(()=>showFully(allow));
  await expect(withdraw).toHaveCount(0);
  await page.screenshot({path:info.outputPath('automatic-reports-withdrawn.png')});
  await expect(allow).toBeVisible();
  await permissions.click();
  await expect(resets).toHaveCount(0);
  await expect(allow).toHaveCount(0);
  await permissions.click();
  await expect(allow).toBeVisible();
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await selectDrawerItem(page,'account');
  await expect(permissions).toHaveAttribute('aria-expanded','false');
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.evaluate(()=>window.dispatchEvent(new ErrorEvent('error',{message:'After withdrawal',lineno:1,colno:10})));
  await expect(allow).toHaveCount(0);
  expect(sent.length).toBe(3);
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await expect(page.locator('#page-error')).toHaveCount(0);
  await expect(page.getByRole('button',{name:label,exact:true})).toBeVisible();
});

test('switching accounts keeps an earlier private report and diagnostics out of the new report',async({page,request},info)=>{
  const alice=await createUser(request,uniqueName('Private Alice'));
  const bob=await createUser(request,uniqueName('Private Bob'));
  await verifiedSignInFixtures(page,[alice,bob]);
  await page.addInitScript(accounts=>{
    localStorage.setItem('game-platform.accounts.v1',JSON.stringify(accounts));
    localStorage.setItem('game-platform.current-account.v1',accounts[0].id);
  },[alice,bob]);
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(alice.display_name));
  await page.evaluate(()=>console.error('private-account-alice-diagnostic-marker'));
  const bug=page.getByRole('button',{name:label,exact:true});
  const input=page.getByRole('textbox',{name:'Bug or feature request'});
  // Distinct scroll positions make stale screenshots observable even with identical avatars.
  const popular=page.getByTestId('category-popular').getByRole('img');
  await page.getByRole('heading',{name:/^Popular Games$/i}).evaluate(node=>node.scrollIntoView({block:'center'}));
  await popular.evaluate(node=>node.scrollIntoView({block:'center'}));
  await expect(popular).toBeInViewport({ratio:1});
  // Wait for the report to replace the catalog before the gallery records its controls.
  await bug.click().then(()=>expect(input).toBeVisible());
  await input.fill('Alice private match report must stay with Alice.');
  const earlierScreenshot=await page.getByRole('img',{name:'Screenshot captured before opening this report'}).getAttribute('src');
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await logoutAndSignIn(page,bob);
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(bob.display_name));
  await page.getByRole('combobox',{name:'Search games'}).evaluate(node=>node.scrollIntoView({block:'center'}));
  await waitForAccountCatalog(page);
  await expect(bug).toBeInViewport({ratio:1});
  await bug.click().then(()=>expect(input).toHaveValue(''));
  expect(await page.getByRole('img',{name:'Screenshot captured before opening this report'}).getAttribute('src')).not.toBe(earlierScreenshot);
  await input.fill('Bob has a different report for his own session.');
  const sent=page.waitForRequest(request=>request.method()==='POST'&&new URL(request.url()).pathname==='/bug-reports');
  const allow=await openReportConsent(page);
  await page.screenshot({path:info.outputPath('switched-account-report-consent.png')});
  await allow.click()
    .then(()=>expect(page.getByText('Thanks! Your report was sent.')).toBeVisible());
  const submitted=await sent,body=submitted.postDataJSON();
  expect(submitted.headers()['x-user-id']).toBe(bob.id);
  expect(body.diagnostics.context.user.id).toBe(bob.id);
  expect(JSON.stringify(body.diagnostics)).not.toContain('private-account-alice-diagnostic-marker');
  expect(JSON.stringify(body)).not.toContain('Alice private match report');
  await page.getByRole('button',{name:'Close',exact:true}).click();
  await logoutAndSignIn(page,alice);
  await waitForAccountCatalog(page);
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(alice.display_name));
  await bug.click().then(()=>expect(input).toHaveValue('Alice private match report must stay with Alice.'));
});

test('an account change cancels a screenshot captured for the previous account',async({page,request})=>{
  const alice=await createUser(request,uniqueName('Capture Alice'));
  const bob=await createUser(request,uniqueName('Capture Bob'));
  await verifiedSignInFixtures(page,[alice,bob]);
  await page.addInitScript(accounts=>{
    localStorage.setItem('game-platform.accounts.v1',JSON.stringify(accounts));
    localStorage.setItem('game-platform.current-account.v1',accounts[0].id);
  },[alice,bob]);
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(alice.display_name));
  await page.evaluate(()=>{
    const decode=HTMLImageElement.prototype.decode;
    HTMLImageElement.prototype.decode=function(){
      if(this.src.startsWith('data:image/svg+xml')&&this.src.includes('%3CforeignObject'))return new Promise<void>((resolve,reject)=>{
        (window as any).__releasePrivateCapture=()=>{
          HTMLImageElement.prototype.decode=decode;
          return decode.call(this).then(resolve,reject);
        };
      });
      return decode.call(this);
    };
  });
  await page.getByRole('button',{name:label,exact:true}).click();
  await expect.poll(()=>page.evaluate(()=>typeof(window as any).__releasePrivateCapture)).toBe('function');
  await logoutAndSignIn(page,bob);
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(bob.display_name));
  await page.evaluate(()=>(window as any).__releasePrivateCapture());
  await waitForAccountCatalog(page);
  const input=page.getByRole('textbox',{name:'Bug or feature request'});
  await expect(input).toHaveCount(0);
  // Releasing the previous capture must also leave the next account free to report.
  await page.getByRole('button',{name:label,exact:true}).click().then(()=>expect(input).toHaveValue(''));
  await expect(page.getByRole('img',{name:'Screenshot captured before opening this report'})).toBeVisible();
});

test('a rejected capture from a previous account cannot enter the next report diagnostics',async({page,request},info)=>{
  const alice=await createUser(request,uniqueName('Rejected capture Alice'));
  const bob=await createUser(request,uniqueName('Rejected capture Bob'));
  await verifiedSignInFixtures(page,[alice,bob]);
  await page.addInitScript(accounts=>{
    localStorage.setItem('game-platform.accounts.v1',JSON.stringify(accounts));
    localStorage.setItem('game-platform.current-account.v1',accounts[0].id);
  },[alice,bob]);
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(alice.display_name));
  await page.evaluate(()=>{
    const decode=HTMLImageElement.prototype.decode;let hold=true;
    HTMLImageElement.prototype.decode=function(){
      // Only the screenshot wraps the document in an SVG foreignObject.
      // Other SVG images may decode while the page is being captured.
      if(hold&&this.src.startsWith('data:image/svg+xml')&&this.src.includes('%3CforeignObject')){
        hold=false;return new Promise<void>((_resolve,reject)=>{
          (window as any).__rejectPrivateCapture=()=>reject(new Error('alice-private-capture-failure-marker'));
        });
      }
      return decode.call(this);
    };
  });
  const bug=page.getByRole('button',{name:label,exact:true});await bug.click();
  await expect.poll(()=>page.evaluate(()=>typeof(window as any).__rejectPrivateCapture)).toBe('function');
  await logoutAndSignIn(page,bob);
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(bob.display_name));
  await page.evaluate(()=>(window as any).__rejectPrivateCapture());
  await waitForAccountCatalog(page);
  await expect(bug).toBeInViewport({ratio:1});
  await bug.click().then(()=>expect(page.getByRole('button',{name:'Remove screenshot',exact:true})).toBeVisible());
  await page.getByRole('textbox',{name:'Bug or feature request'}).fill('Bob report must exclude the old capture failure.');
  const sent=page.waitForRequest(request=>request.method()==='POST'&&new URL(request.url()).pathname==='/bug-reports');
  const allow=await openReportConsent(page);
  const openReport=page.locator('dialog[data-bug-report-dialog][open]');
  const viewConversation=openReport.getByRole('button',{name:'View conversation',exact:true});
  // The click can return while the disabled draft is still on screen.
  await allow.click()
    .then(()=>expect(viewConversation).toBeInViewport({ratio:1}));
  const submitted=await sent;expect(submitted.headers()['x-user-id']).toBe(bob.id);
  expect(JSON.stringify(submitted.postDataJSON().diagnostics)).not.toContain('alice-private-capture-failure-marker');
  const receipt=await (await submitted.response())!.json();
  await expect(openReport.getByText('Thanks! Your report was sent.',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('second-account-report-sent.png')});
  await page.evaluate(()=>{
    const pushState=history.pushState;
    history.pushState=function(data,unused,url){
      if(url&&new URL(url,location.href).hash.startsWith('#feedback')&&document.body.dataset.reportOpenAtFeedbackNavigation===undefined){
        document.body.dataset.reportOpenAtFeedbackNavigation=String(!!document.querySelector('dialog[data-bug-report-dialog][open]'));
      }
      return pushState.call(this,data,unused,url);
    };
  });
  const thread=page.getByTestId('conversation-history');
  const preview=thread.getByRole('img',{name:'Submitted screenshot',exact:true});
  // The feedback route opens before the report loads. Record the click with its decoded preview.
  await viewConversation.click().then(()=>
    preview.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode()));
  await expect(page).toHaveURL(url=>url.hash==='#feedback='+receipt.id);
  await expect(page.locator('body')).toHaveAttribute('data-report-open-at-feedback-navigation','false');
  await expect(openReport).toHaveCount(0);
  await expect(thread.getByText(submitted.postDataJSON().text,{exact:true}).first()).toBeVisible();
  await showFully(preview);
  await page.screenshot({path:info.outputPath('second-account-conversation.png')});
  // Centering a tall screenshot can scroll the thread footer out of view.
  await showFully(page.getByRole('button',{name:'Delete conversation',exact:true}));
  await page.screenshot({path:info.outputPath('second-account-conversation-actions.png')});
});

test('a late report success preserves a newer reopened draft',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Report player')));
  let respond:(()=>Promise<void>)|undefined;
  await page.route('**/bug-reports',route=>{respond=()=>route.fulfill({status:201,json:{id:'delayed-report',status:'open'}});});
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const bug=page.getByRole('button',{name:label,exact:true});
  const input=page.getByRole('textbox',{name:'Bug or feature request'});
  await bug.click().then(()=>expect(input).toBeVisible());
  await input.fill('The first report is still being sent.');
  const finished=page.waitForResponse(response=>response.request().method()==='POST'&&new URL(response.url()).pathname==='/bug-reports');
  const allow=await openReportConsent(page);
  await allow.click();
  await expect.poll(()=>Boolean(respond)).toBe(true);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await bug.click().then(()=>expect(input).toBeVisible());
  const nextDraft='Keep this newer unsent draft after the earlier report finishes.';
  await input.fill(nextDraft);await respond!();await (await finished).finished();
  await expect(input).toHaveValue(nextDraft);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await bug.click().then(()=>expect(input).toHaveValue(nextDraft));
  await page.screenshot({path:info.outputPath('reopened-newer-draft.png')});
  // A successful send still clears its own unchanged draft.
  respond=undefined;await page.getByRole('button',{name:'Send report',exact:true}).click();
  await expect.poll(()=>Boolean(respond)).toBe(true);await respond!();
  await expect(page.getByText('Thanks! Your report was sent.')).toBeVisible();
  await page.getByRole('button',{name:'Close',exact:true}).click();
  await bug.click().then(()=>expect(input).toHaveValue(''));
  await page.screenshot({path:info.outputPath('cleared-sent-draft.png')});
});

test('fast draft edits survive an account visit and reopening from the header without sending',async({page,request},info)=>{
  await loginAs(page,await createUser(request,'Report player with a long display name'));
  let sent=0;page.on('request',request=>{if(request.method()==='POST'&&new URL(request.url()).pathname==='/bug-reports')sent++;});
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const input=page.getByRole('textbox',{name:'Bug or feature request'}),draft='Local smoke draft with quick edits and no lost characters.';
  await page.getByRole('button',{name:label,exact:true}).click().then(()=>expect(input).toBeVisible());
  await input.click();
  await input.evaluate(node=>{(window as any).__draftInput=node;});
  await input.pressSequentially(draft,{delay:0});await expect(input).toHaveValue(draft);await expect(input).toBeFocused();
  // A surrounding app render must reconcile this same field, not replace it.
  const viewport=page.viewportSize()!;await page.setViewportSize({...viewport,height:viewport.height-40});
  expect(await input.evaluate(node=>(window as any).__draftInput===node)).toBe(true);await expect(input).toHaveValue(draft);
  const help=page.getByText('Describe what happened, what you expected, or the feature you would like.',{exact:true});
  await expect(help).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Remove screenshot',exact:true})).toBeInViewport({ratio:1});
  await page.getByRole('dialog',{name:'Report a bug or feature request',exact:true}).getByRole('button',{name:'Close dialog',exact:true}).click();await expect(input).toHaveCount(0);
  await selectDrawerItem(page,'account');
  await expect(page.getByTestId('bug-report-button')).toHaveCount(0);
  const deletion=page.getByRole('button',{name:'Request account deletion',exact:true});
  await deletion.scrollIntoViewIfNeeded();
  await expect(deletion).toBeInViewport({ratio:1});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.getByRole('button',{name:label,exact:true}).click().then(()=>expect(input).toHaveValue(draft));
  await input.click();await input.press('ControlOrMeta+End');await input.pressSequentially(' Still here.',{delay:0});
  await expect(input).toHaveValue(draft+' Still here.');await expect(input).toBeFocused();expect(sent).toBe(0);
  await expect(input).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('report-reopened-and-edited.png')});
});

test('captures the match and header before opening and sends real screenshot with recent diagnostics',async({page,request},info)=>{
  const account=await createUser(request,'Report owner');await loginAs(page,account);
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));await selectDrawerItem(page,'account');
  const bug=page.getByRole('button',{name:label,exact:true});
  await expect(page.getByTestId('bug-report-button')).toHaveCount(0);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.goto('/portal#local');
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(account.display_name));
  await page.getByRole('button',{name:'Pass and play',exact:true}).click();
  await capturePassAndPlaySetup(page,info.outputPath('report-pass-and-play-setup.png'));
  await confirmPassAndPlay(page);
  await expect(page.getByTestId('game-stage')).toBeVisible();await expect(page.getByTestId('drawer-items')).toHaveCount(0);await expect(bug).toBeVisible();
  const menu=page.getByTestId('match-menu-button');
  await menu.click();
  await page.getByRole('dialog',{name:'Match menu',exact:true}).getByRole('button',{name:'Close dialog',exact:true}).click();
  const details=page.getByTestId('match-details-button');await details.click();await expect(page.getByText('Saved in the cloud',{exact:true})).toBeVisible();await page.getByRole('dialog',{name:'Match details',exact:true}).getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.evaluate(()=>{const pane=document.createElement('div');pane.id='scroll-screenshot-proof';pane.style.cssText='position:fixed;left:60px;top:100px;width:100px;height:80px;overflow:auto;z-index:2147483646';pane.innerHTML='<div style="height:1000px;background:black"></div><div style="height:80px;background:rgb(255,0,255)"></div>';document.body.appendChild(pane);pane.scrollTop=1000;});
  const menuSample=await menu.evaluate(node=>{
    node.style.backgroundColor='#00f7fb';
    const box=node.getBoundingClientRect();
    return {x:box.left+8,y:box.top+8};
  });
  await page.evaluate(()=>console.error('Visible diagnostic marker password=do-not-copy'));
  const capture=page.waitForRequest(request=>request.method()==='POST'&&new URL(request.url()).pathname==='/bug-reports');
  // Keep both marker colors in the gallery even when capture finishes
  // before the first frame after the click. Wait for the decoded preview.
  await page.screenshot({path:info.outputPath('marked-match.png')});
  const image=page.getByRole('img',{name:'Screenshot captured before opening this report'});
  await bug.click()
    .then(()=>expect(page.getByRole('textbox',{name:'Bug or feature request'})).toBeVisible())
    .then(()=>expect(image).toBeVisible())
    .then(()=>image.evaluate(node=>(node as HTMLImageElement).decode()));
  await page.screenshot({path:info.outputPath('marked-match-preview.png')});
  const uri=await image.getAttribute('src');expect(uri).toMatch(/^data:image\/jpeg;base64,/);expect(uri!.length).toBeLessThanOrEqual(500000);
  const pixels=await image.evaluate(async node=>{const image=node as HTMLImageElement;await image.decode();const canvas=document.createElement('canvas');canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;const c=canvas.getContext('2d')!;c.drawImage(image,0,0);const data=c.getImageData(0,0,canvas.width,canvas.height).data;const colors=new Set<string>();for(let i=0;i<data.length;i+=400)colors.add(`${data[i]},${data[i+1]},${data[i+2]}`);return {width:canvas.width,height:canvas.height,colors:colors.size,sample:Array.from(c.getImageData(90,130,1,1).data)};});
  expect(pixels.width).toBeGreaterThan(300);expect(pixels.height).toBeGreaterThan(200);expect(pixels.colors).toBeGreaterThan(10);expect(pixels.sample[0]).toBeGreaterThan(235);expect(pixels.sample[1]).toBeLessThan(20);expect(pixels.sample[2]).toBeGreaterThan(235);
  const toolbarColor=await image.evaluate((node,point)=>{
    const shot=node as HTMLImageElement;
    const canvas=document.createElement('canvas');
    canvas.width=shot.naturalWidth;canvas.height=shot.naturalHeight;
    const context=canvas.getContext('2d')!;
    context.drawImage(shot,0,0);
    const scale=canvas.width/window.innerWidth;
    return Array.from(context.getImageData(Math.floor(point.x*scale),Math.floor(point.y*scale),1,1).data);
  },menuSample);
  expect(toolbarColor[0]).toBeLessThan(30);
  expect(toolbarColor[1]).toBeGreaterThan(220);
  expect(toolbarColor[2]).toBeGreaterThan(220);
  await page.evaluate(()=>document.getElementById('scroll-screenshot-proof')?.remove());
  await page.getByRole('textbox',{name:'Bug or feature request'}).fill('The game board needs a clearer turn marker.');
  const allow=await openReportConsent(page);
  await allow.click()
    .then(()=>expect(page.getByText('Thanks! Your report was sent.')).toBeVisible());
  const submitted=(await capture).postDataJSON();expect(submitted.screenshot).toBe(uri);expect(submitted.diagnostics.context.matchId).toBeTruthy();expect(submitted.diagnostics.pages.some((row:any)=>row.page.matchMenuOpen)).toBe(true);expect(submitted.diagnostics.apiCalls.length).toBeGreaterThan(0);
  const reportLayout=submitted.diagnostics.events.find((row:any)=>row.name==='bug_form_laid_out');
  expect(reportLayout.metadata.capture_ms).toBeGreaterThanOrEqual(0);
  expect(reportLayout.metadata.total_ms).toBeGreaterThanOrEqual(reportLayout.metadata.capture_ms);
  expect(submitted.diagnostics.apiCalls.some((row:any)=>row.fetchMs>=0 && row.readMs>=0 && /^app;dur=/.test(row.serverTiming))).toBe(true);
  expect(submitted.diagnostics.context.webAssets.some((asset:string)=>asset.startsWith('/static/app/_expo/static/js/web/index-'))).toBe(true);
  expect(JSON.stringify(submitted.diagnostics)).toContain('Visible diagnostic marker');expect(JSON.stringify(submitted.diagnostics)).not.toContain('do-not-copy');
  const listed=await request.get('/admin/bug-reports?status=open',{headers:E2E_ADMIN_HEADERS});expect(listed.ok()).toBe(true);const rows=await listed.json();const reports=rows.items||rows.reports||rows.bug_reports;expect(reports.some((row:any)=>row.text===submitted.text)).toBe(true);
});

test('header stays behind browser dialogs and unrelated fullscreen content without Array.at',async({page,request,isMobile})=>{
  await loginAs(page,await createUser(request,uniqueName('Report player')));
  await page.addInitScript(()=>{Reflect.deleteProperty(Array.prototype,'at');});
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await expect(page.getByTestId('match-menu-button')).toBeVisible();
  const bug=page.getByRole('button',{name:label,exact:true});await expect(bug).toBeVisible();
  // Give each cover a readable, distinct surface so its capture can be
  // distinguished from a blank frame even when the header is fully hidden.
  const coverStyle='position:fixed;inset:0;box-sizing:border-box;width:100%;height:100%;max-width:none;max-height:none;margin:0;display:grid;place-items:center;color:white;font:600 20px sans-serif;';
  await page.evaluate(style=>{
    const dialog=document.createElement('dialog');
    dialog.id='blocking-dialog';
    dialog.style.cssText=style+'background:linear-gradient(#172554,#334155);';
    dialog.textContent='Blocking native browser dialog';
    document.body.appendChild(dialog);
    dialog.showModal();
  },coverStyle);
  const hitTest=()=>page.getByTestId('bug-report-button').evaluate(node=>{
    const r=node.getBoundingClientRect();
    return node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
  });
  await expect.poll(hitTest).toBe(false);
  await expect(page.locator('#blocking-dialog')).toBeInViewport({ratio:1});
  await page.evaluate(()=>{const dialog=document.getElementById('blocking-dialog') as HTMLDialogElement;dialog.close();dialog.remove();});
  await expect.poll(hitTest).toBe(true);
  if(!isMobile){
    await page.evaluate(async style=>{
      const full=document.createElement('div');
      full.id='fullscreen-cover';
      full.style.cssText=style+'background:linear-gradient(#064e3b,#134e4a);';
      full.textContent='Fullscreen content';
      document.body.appendChild(full);
      await full.requestFullscreen();
    },coverStyle);
    await expect.poll(hitTest).toBe(false);
    await expect(page.locator('#fullscreen-cover')).toBeInViewport({ratio:1});
    await page.evaluate(()=>document.exitFullscreen());
    await page.evaluate(()=>document.getElementById('fullscreen-cover')?.remove());
  }
  await bug.click().then(()=>expect(page.getByRole('textbox',{name:'Bug or feature request'})).toBeVisible());
});

test('capture failure still allows a report, and reconnect retries a lost upload with the same evidence',async({page,request,context},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Report player')));
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));await page.evaluate(()=>{HTMLCanvasElement.prototype.toDataURL=()=>{throw new Error('Screenshot test failure');};});
  await page.getByRole('button',{name:label,exact:true}).click()
    .then(()=>expect(page.getByText(/Screenshot unavailable:/)).toBeVisible());
  const dialog=page.getByRole('dialog',{name:'Report a bug or feature request',exact:true});
  const heading=await dialog.getByText('Report a bug or feature request',{exact:true}).boundingBox();
  const close=dialog.getByRole('button',{name:'Close dialog',exact:true});
  await expect(close).toBeInViewport({ratio:1});
  expect((await close.boundingBox())!.y).toBeLessThan(heading!.y+heading!.height);
  const text='Keep this report when the connection fails.';
  const attempts:{id:string;body:any}[]=[];
  await page.route('**/bug-reports',route=>{
    const body=route.request().postDataJSON();
    if(body.text!==text)return route.continue();
    attempts.push({id:route.request().headers()['idempotency-key'],body});
    return attempts.length===1?route.abort('internetdisconnected'):route.fulfill({status:201,json:{id:'retried-report',status:'open'}});
  });
  await page.getByRole('textbox',{name:'Bug or feature request'}).fill(text);
  const allow=await openReportConsent(page);
  await page.screenshot({path:info.outputPath('retry-report-consent.png')});
  // Wait for the receipt before the click checkpoint can record the outgoing form.
  await allow.click().then(()=>expect(dialog.getByText(
    'Report saved on this device. It will send when you reconnect.',{exact:true}
  )).toBeVisible());
  await expect(dialog.getByRole('button',{name:'View conversation',exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByRole('button',{name:'Close',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('retry-report-saved.png')});
  expect(attempts).toHaveLength(1);
  await context.setOffline(true);
  await expect(page.getByText(/^Offline ·/)).toBeVisible();
  await context.setOffline(false);
  await expect.poll(()=>attempts.length).toBe(2);
  expect(attempts[0].id).toBeTruthy();
  expect(attempts[1]).toEqual(attempts[0]);
});
