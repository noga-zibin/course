import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {test,expect} from '@playwright/test';
import {createUser,loginAs,uniqueName} from './helpers';

const label='Report a bug or request a feature';
const fixture=(extra='')=>`<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><script src="/static/shared/device-storage.js?v=1"></script><script src="/static/shared/bug-report-outbox.js?v=17"></script><link rel="stylesheet" href="/static/site-bug-report.css"><script src="/static/site-bug-report.js"></script>${extra}</head><body style="margin:0;background:#10141f;color:white;font:16px sans-serif"><main style="padding:28px"><header class="topbar" style="display:flex;align-items:center"><h1>Standalone page</h1></header><p>Page diagnostics and reporting fixture</p><div style="height:160px;background:rgb(255,0,255)"></div><input type="password" value="private-input-secret" aria-label="Fixture password"></main></body></html>`;

test.beforeEach(async({page,baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Requires a disposable loopback server.');
  await page.route('**/site-bug-fixture',route=>route.fulfill({contentType:'text/html',body:fixture()}));
});

test('standalone bug icon captures a real screenshot and sends redacted diagnostics with no stale portal identity',async({page,isMobile},testInfo)=>{
  const sent:any[]=[];
  await page.route('**/bug-reports',route=>{sent.push({body:route.request().postDataJSON(),headers:route.request().headers()});return route.fulfill({status:201,json:{id:'standalone-manual'}});});
  await page.addInitScript(()=>{
    localStorage.setItem('game-platform.accounts.v1',JSON.stringify([{id:'old-portal-account',password:'private-old-account-password'}]));
    localStorage.setItem('game-platform.current-account.v1','signed-out');
  });
  await page.goto('/site-bug-fixture');
  await page.evaluate(async()=>{
    (window as any).SiteBugReporter.rememberSecrets(['private-google-token']);
    console.info('Site recorder marker password=private-log-password private-input-secret private-google-token private-old-account-password');
    await fetch('/health?token=private-query-token');
  });
  const bug=page.getByRole('button',{name:label,exact:true});
  await expect(bug).toBeVisible();
  await expect(bug.locator('svg rect')).toHaveAttribute('stroke','#c6f432');
  if(isMobile)await bug.tap();else await bug.click();
  const input=page.getByRole('textbox',{name:'Bug or feature request',exact:true});
  await expect(input).toBeVisible();
  const image=page.getByRole('img',{name:'Screenshot captured before opening this report',exact:true});
  const screenshot=await image.getAttribute('src');
  expect(screenshot).toMatch(/^data:image\/jpeg;base64,/);expect(screenshot!.length).toBeLessThanOrEqual(500000);
  const pixels=await image.evaluate(async node=>{const image=node as HTMLImageElement;await image.decode();const canvas=document.createElement('canvas');canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;const ctx=canvas.getContext('2d')!;ctx.drawImage(image,0,0);return [...ctx.getImageData(50,180,1,1).data];});
  expect(pixels[0]).toBeGreaterThan(230);expect(pixels[1]).toBeLessThan(25);expect(pixels[2]).toBeGreaterThan(230);
  await page.screenshot({path:testInfo.outputPath('site-bug-manual.png')});
  await input.fill('The standalone page needs a clearer navigation label.');
  await page.getByRole('button',{name:'Send report',exact:true}).click();
  await page.getByRole('button',{name:'Allow and send',exact:true}).click();
  await expect(page.getByText('Thanks! Your report was sent.',{exact:true})).toBeVisible();
  const report=sent.find(row=>!row.body.automatic);
  expect(report.headers['x-user-id']).toBeUndefined();expect(report.headers['x-user-password']).toBeUndefined();
  expect(report.body.screenshot).toBe(screenshot);expect(report.body.automatic).toBe(false);
  expect(report.body.diagnostics.apiCalls.some((call:any)=>call.path==='/health'&&call.status===200)).toBe(true);
  const diagnostics=JSON.stringify(report.body.diagnostics);
  expect(diagnostics).toContain('Site recorder marker');
  for(const secret of ['private-input-secret','private-google-token','private-old-account-password','private-query-token','private-log-password'])expect(diagnostics).not.toContain(secret);
});

for(const scenario of ['standalone tab','Portal tab','permission denied','different tab','private content']){
  test(`browser screenshot handles ${scenario}`,async({page,isMobile,request})=>{
    await page.addInitScript(mode=>{
      let handle:string;
      let track:MediaStreamTrack|undefined;
      const requests:unknown[]=[];
      Object.assign(window,{reportCaptureState:()=>({requests,trackState:track?.readyState})});
      Object.defineProperties(navigator.mediaDevices,{
        setCaptureHandleConfig:{value:(config:{handle:string})=>{handle=config.handle;}},
        getDisplayMedia:{value:async(options:DisplayMediaStreamOptions)=>{
          requests.push({options,activated:navigator.userActivation.isActive});
          if(mode==='permission denied')throw new DOMException('Permission denied','NotAllowedError');
          const canvas=document.createElement('canvas');
          canvas.width=200;canvas.height=200;
          const ctx=canvas.getContext('2d')!;
          const stream=canvas.captureStream(30);
          [track]=stream.getVideoTracks();
          Object.assign(track,{getCaptureHandle:()=>({handle:mode==='different tab'?'another-tab':handle})});
          const paint=()=>{
            if(track?.readyState!=='live')return;
            ctx.fillStyle='rgb(0,255,0)';ctx.fillRect(0,0,200,200);
            requestAnimationFrame(paint);
          };
          paint();
          return stream;
        }},
      });
    },scenario);
    const portal=scenario==='Portal tab';
    if(portal)await stubAccountCatalog(page.context());
    if(portal)await loginAs(page,await createUser(request,uniqueName('Portal tab reporter')));
    if(portal)await page.goto('/portal#games').then(()=>waitForAccountCatalog(page));
    else await page.goto('/site-bug-fixture');
    if(portal)await expect(page.locator('#site-bug-button')).toHaveCount(0);
    if(!portal&&scenario!=='private content')await page.locator('input[type=password]').evaluate(node=>node.remove());
    const bug=page.getByRole('button',{name:label,exact:true});
    // Conditional navigation is outside the visual instrumenter's block
    // checkpoints. Record the actual source page before opening the report.
    await expect(bug).toBeInViewport({ratio:1});
    if(isMobile)await bug.tap();else await bug.click();
    const image=page.getByRole('img',{name:'Screenshot captured before opening this report',exact:true});
    await expect(image).toBeVisible();
    if(portal)await expect(image).toBeInViewport({ratio:1});
    const pixel=await image.evaluate(async node=>{
      const image=node as HTMLImageElement;
      await image.decode();
      const canvas=document.createElement('canvas');
      canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
      const ctx=canvas.getContext('2d')!;
      ctx.drawImage(image,0,0);
      return [...ctx.getImageData(50,180,1,1).data];
    });
    const {requests,trackState}=await page.evaluate(()=>(window as any).reportCaptureState());
    if(scenario==='private content')expect(requests).toEqual([]);
    else expect(requests).toEqual([{activated:true,options:expect.objectContaining({audio:false,preferCurrentTab:true})}]);
    const usedTab=portal||scenario==='standalone tab';
    if(usedTab) {
      expect(pixel[0]).toBeLessThan(25);
      expect(pixel[1]).toBeGreaterThan(230);
      expect(pixel[2]).toBeLessThan(25);
    } else {
      expect(pixel[0]).toBeGreaterThan(230);
      expect(pixel[1]).toBeLessThan(25);
      expect(pixel[2]).toBeGreaterThan(230);
    }
    if(usedTab||scenario==='different tab')expect(trackState).toBe('ended');
  });
}

test('unexpected errors require consent before bounded automatic reports with no screenshot or reporting recursion',async({page})=>{
  const sent:any[]=[],telemetry:any[]=[];
  await page.route('**/bug-reports',route=>{sent.push(route.request().postDataJSON());return route.fulfill({status:503,json:{detail:'Unavailable'}});});
  await page.route('**/client-errors',route=>{telemetry.push(route.request().postDataJSON());return route.fulfill({json:{}});});
  await page.route('**/transient-*',route=>route.fulfill({status:504}));
  // Exercise the early web recorder before Portal claims the page. Both
  // requests must return the refusal to their callers without asking for consent.
  await page.route('**/fixture-busy',route=>route.fulfill({
    status:429,headers:{'X-BuildPlay-Busy':'1','Retry-After':'1'},json:{detail:'Server busy. Please retry'},
  }));
  await page.goto('/site-bug-fixture');
  const refused=await page.evaluate(async()=>{
    const response=await fetch('/fixture-busy');
    const xhrStatus=await new Promise<number>((resolve,reject)=>{
      const xhr=new XMLHttpRequest();
      xhr.open('GET','/fixture-busy');
      xhr.onload=()=>resolve(xhr.status);
      xhr.onerror=()=>reject(new Error('Missing admission response'));
      xhr.send();
    });
    return [response.status,xhrStatus];
  });
  expect(refused).toEqual([429,429]);
  await page.evaluate(async()=>{
    window.dispatchEvent(new ErrorEvent('error',{message:'Script error.'}));
    for(let i=0;i<6;i++)await fetch('/transient-'+i);
  });
  await expect(page.getByRole('button',{name:'Allow automatic reports',exact:true})).toHaveCount(0);
  await page.evaluate(()=>{
    (window as any).__captureCount=0;
    (window as any).SiteBugReporter.registerCapture(()=>{(window as any).__captureCount++;return Promise.reject(new Error('Must not capture automatically'));});
    const emit=(message:string)=>window.dispatchEvent(new ErrorEvent('error',{message,error:new Error(message),filename:'https://example.test/page.js?token=private-resource-token'}));
    emit('Automatic marker password=private-auto-password');emit('Automatic marker password=private-auto-password');
  });
  await page.evaluate(()=>{void Promise.reject(new Error('Rejected promise automatic marker'));});
  const allow=page.getByRole('button',{name:'Allow automatic reports',exact:true});
  await expect(allow).toBeVisible();
  expect(telemetry).toHaveLength(0);
  expect(sent).toHaveLength(0);
  await allow.click();
  await expect.poll(()=>sent.length).toBe(2);
  await page.evaluate(()=>{for(let i=0;i<8;i++)window.dispatchEvent(new ErrorEvent('error',{message:`Distinct automatic marker ${i}`,lineno:10+i,colno:4}));});
  await expect.poll(()=>sent.length).toBe(5);await expect.poll(()=>telemetry.length).toBe(5);
  expect(sent.every(row=>row.automatic===true&&row.screenshot===null)).toBe(true);
  expect(sent.some(row=>row.text.includes('Automatic marker'))).toBe(false);
  expect(sent[0].diagnostics.automatic_error.kind).toBe('script_error');
  expect(sent.some(row=>row.diagnostics.automatic_error.kind==='unhandled_rejection')).toBe(true);
  expect(JSON.stringify(sent)).not.toContain('private-auto-password');expect(JSON.stringify(sent)).not.toContain('private-resource-token');
  expect(await page.evaluate(()=>(window as any).__captureCount)).toBe(0);
  await expect(page.getByRole('dialog')).toHaveCount(0);await expect(page.locator('#page-error')).toHaveCount(0);
  // Failed automatic uploads must not produce further reports or visible errors.
  await page.waitForTimeout(200);expect(sent).toHaveLength(5);
});

test('automatic read throttles report only an allowlisted operation after consent', async ({page}) => {
  const sent:any[]=[];
  await page.route('**/bug-reports',route=>{
    sent.push(route.request().postDataJSON());
    return route.fulfill({status:201,json:{id:'throttle-report'}});
  });
  await page.route('**/client-errors',route=>route.fulfill({json:{}}));
  await page.route(/\/(?:v2\/games\/carousels|other-read)\//,route=>route.fulfill({
    status:429,headers:{'X-Response-Marker':'fixture-response-header'},body:'fixture-response-body',
  }));
  await page.goto('/site-bug-fixture');
  const throttle=()=>page.evaluate(async path=>(await fetch(path,{headers:{'X-Request-Marker':'fixture-request-header'}})).status,
    '/v2/games/carousels/fixture-category-id?cursor=fixture-cursor');
  expect(await throttle()).toBe(429);
  expect(await throttle()).toBe(429);
  const allow=page.getByRole('button',{name:'Allow automatic reports',exact:true});
  await expect(allow).toBeVisible();
  expect(sent).toHaveLength(0);
  await allow.click();
  await expect.poll(()=>sent.length).toBe(1);

  expect(await page.evaluate(async()=> (await fetch('/other-read/fixture-unknown-id')).status)).toBe(429);
  await expect.poll(()=>sent.length).toBe(2);
  expect(sent.map(row=>row.diagnostics.automatic_error)).toEqual([
    {kind:'http_error',message:'HTTP 429 GET',stack:'',method:'GET',status:429,operation:'game_catalog'},
    {kind:'http_error',message:'HTTP 429 GET',stack:'',method:'GET',status:429,operation:'unknown'},
  ]);
  const payload=JSON.stringify(sent);
  for(const privateValue of ['/v2/games/carousels','/other-read','fixture-category-id','fixture-unknown-id',
    'fixture-cursor','fixture-request-header','fixture-response-header','fixture-response-body']){
    expect(payload).not.toContain(privateValue);
  }
});

test('standalone GET conflicts keep the correlation ID without putting the path in the error', async ({page},info) => {
  const sent:any[]=[];
  await page.route('**/bug-reports',route=>{
    sent.push(route.request().postDataJSON());
    return route.fulfill({status:201,json:{id:'conflict-report'}});
  });
  await page.route('**/client-errors',route=>route.fulfill({json:{}}));
  await page.route(/\/v2\/match-rows\?/,route=>route.fulfill({
    status:409,headers:{'X-BuildPlay-Conflict-Id':'0123456789abcdef'},body:'fixture-response-body',
  }));
  await page.goto('/site-bug-fixture');
  const observed=await page.evaluate(async()=>{
    const response=await fetch('/v2/match-rows?cursor=fixture-cursor');
    const logs:{level:string;message:string}[]=(window as any).SiteBugReporter.snapshot().logs;
    const errors=logs.filter(log=>log.level==='error').map(log=>log.message.trim());
    return {status:response.status,errors};
  });
  expect(observed).toEqual({status:409,errors:['HTTP 409 GET']});
  expect(sent).toHaveLength(0);
  const consent=page.getByRole('dialog',{name:'Send automatic error reports?',exact:true});
  const allow=consent.getByRole('button',{name:'Allow automatic reports',exact:true});
  await expect(consent.getByRole('button',{name:'Don’t send',exact:true})).toBeInViewport({ratio:1});
  await expect(allow).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('conflict-report-consent.png')});
  await allow.click();
  await expect(consent).toHaveCount(0);
  await expect.poll(()=>sent.length).toBe(1);
  expect(sent[0].diagnostics.automatic_error).toEqual({
    kind:'http_error',message:'HTTP 409 GET',stack:'',method:'GET',status:409,operation:'matches',requestId:'0123456789abcdef',
  });
  expect(JSON.stringify(sent)).not.toMatch(/match-rows|fixture-cursor|fixture-response-body/);
});

test('the early web observer distinguishes a forbidden POST from missing responses', async ({page}) => {
  const sent:any[]=[];
  await page.route('**/bug-reports',route=>{
    sent.push(route.request().postDataJSON());
    return route.fulfill({status:201,json:{id:'forbidden-report'}});
  });
  await page.route('**/client-errors',route=>route.fulfill({json:{}}));
  await page.route('**/no-response',route=>route.abort());
  await page.route(/\/auth\/app-sessions\/fixture-session\/(?:complete|exchange|unknown)\?/,route=>route.fulfill({
    status:403,headers:{'X-Response-Marker':'fixture-response-header',
      ...(new URL(route.request().url()).pathname.endsWith('/complete')?{'X-Request-Id':'0123456789abcdef'}:{})},
    body:'fixture-response-body',
  }));
  await page.route(/\/me\/feedback\/fixture-thread\/messages\?/,route=>route.fulfill({status:403}));
  await page.route('**/site-bug-fixture',route=>route.fulfill({contentType:'text/html',body:fixture(`<script>
    window.startupStatus = fetch('/no-response').catch(() => fetch('/auth/app-sessions/fixture-session/complete?token=fixture-token', {
      method:'POST',headers:{'X-Request-Marker':'fixture-request-header','X-User-Id':'fixture-account-id',
        'X-User-Password':'fixture-credential'},body:'fixture-request-body',
    })).then(response => response.status);
  </script>`)}));
  const allow=page.getByRole('button',{name:'Allow automatic reports',exact:true});
  await page.goto('/site-bug-fixture').then(()=>allow.waitFor());
  expect(await page.evaluate(()=>(window as any).startupStatus)).toBe(403);
  expect(sent).toHaveLength(0);
  await allow.click();
  await expect.poll(()=>sent.length).toBe(1);
  expect(sent[0].diagnostics.automatic_error).toEqual({
    kind:'http_error',message:'HTTP 403 POST',stack:'',method:'POST',status:403,operation:'sign_in',
    signInStep:'app_session_complete',requestId:'0123456789abcdef',
  });
  expect(sent[0].diagnostics.apiCalls.map((call:{status:number|null})=>call.status)).toEqual([null,403]);
  const xhrStatus=await page.evaluate(()=>new Promise<number>((resolve,reject)=>{
    const xhr=new XMLHttpRequest();
    xhr.open('POST','/auth/app-sessions/fixture-session/exchange?token=fixture-token');
    xhr.onload=()=>resolve(xhr.status);
    xhr.onerror=()=>reject(new Error('Missing HTTP response'));
    xhr.send();
  }));
  expect(xhrStatus).toBe(403);
  await expect.poll(()=>sent.length).toBe(2);
  expect(sent[1].diagnostics.automatic_error).toEqual({
    kind:'http_error',message:'HTTP 403 POST',stack:'',method:'POST',status:403,operation:'sign_in',
    signInStep:'app_session_exchange',
  });
  expect(await page.evaluate(async () => (await fetch('/auth/app-sessions/fixture-session/unknown?token=fixture-token', {method:'POST'})).status)).toBe(403);
  await expect.poll(()=>sent.length).toBe(3);
  expect(sent[2].diagnostics.automatic_error).toEqual({
    kind:'http_error',message:'HTTP 403 POST',stack:'',method:'POST',status:403,operation:'unknown',
  });
  expect(await page.evaluate(async () => (await fetch('/me/feedback/fixture-thread/messages?token=fixture-token', {method:'POST'})).status)).toBe(403);
  await expect.poll(()=>sent.length).toBe(4);
  expect(sent[3].diagnostics.automatic_error).toEqual({
    kind:'http_error',message:'HTTP 403 POST',stack:'',method:'POST',status:403,operation:'feedback',
  });
  for(const value of ['/auth/app-sessions','/me/feedback','fixture-session','fixture-thread','fixture-token','fixture-request-header','fixture-response-header',
    'fixture-request-body','fixture-response-body','fixture-account-id','fixture-credential'])expect(JSON.stringify(sent)).not.toContain(value);
});

test('standalone automatic diagnostics omit free-form logs and event payloads', async ({page}) => {
  await page.route('**/bug-reports', route => route.fulfill({status: 201, json: {id: 'bounded-report'}}));
  await page.goto('/site-bug-fixture');
  const posted = page.waitForRequest(request =>
    request.method() === 'POST' && new URL(request.url()).pathname === '/bug-reports');
  await page.evaluate(() => {
    const reporter = (window as any).SiteBugReporter;
    reporter.recordLog('warn', 'old marker');
    for (let i = 0; i < 70; i++) reporter.recordEvent('drag_performance', {i, marker: '\u0001'.repeat(700)});
    reporter.reportIssue('script_error', new Error('Latest automatic error'));
  });
  await page.getByRole('button',{name:'Allow automatic reports',exact:true}).click();
  const {diagnostics} = (await posted).postDataJSON();
  expect(Buffer.byteLength(JSON.stringify(diagnostics))).toBeLessThanOrEqual(100_000);
  expect(diagnostics.automatic_error.message).toBe('script_error');
  expect(diagnostics.logs.map((entry: {message: string}) => entry.message)).not.toContain('old marker');
  expect(diagnostics.events).toEqual([]);expect(diagnostics.eventCount).toBeGreaterThan(0);
});

test('same-origin embedded pages forward their errors and show one parent icon; a Portal handoff stops standalone reports',async({page})=>{
  const sent:any[]=[];
  await page.route('**/bug-reports',route=>{sent.push(route.request().postDataJSON());return route.fulfill({status:201,json:{id:'frame-automatic'}});});
  await page.route('**/site-bug-child',route=>route.fulfill({contentType:'text/html',body:fixture('<script>throw new Error("Embedded page exception marker")</script>')}));
  await page.goto('/site-bug-fixture');
  await page.evaluate(()=>{const frame=document.createElement('iframe');frame.src='/site-bug-child';document.body.append(frame);});
  await page.getByRole('button',{name:'Allow automatic reports',exact:true}).click();
  await expect.poll(()=>sent.length).toBe(1);
  expect(sent[0].automatic).toBe(true);expect(sent[0].diagnostics.context.embedded).toBe(true);
  expect(await page.frameLocator('iframe').getByTestId('bug-report-button').count()).toBe(0);
  await expect(page.getByTestId('bug-report-button')).toHaveCount(1);
  await page.evaluate(()=>{
    // A message from this window is not a trusted child-frame message.
    window.postMessage({type:'buildplay-site-client-error-v1',error:{kind:'script_error',message:'Spoofed frame message'}},location.origin);
    const frame=document.createElement('iframe');frame.setAttribute('sandbox','allow-scripts');
    frame.srcdoc='<script>parent.postMessage({type:"buildplay-site-client-error-v1",error:{kind:"script_error",message:"Untrusted origin message"}},"*")</script>';
    document.body.append(frame);
  });
  await page.waitForTimeout(200);expect(sent).toHaveLength(1);
  await page.evaluate(()=>{
    (window as any).SiteBugReporter.claimPortal();
    window.dispatchEvent(new ErrorEvent('error',{message:'Portal now owns this error'}));
  });
  await expect(page.getByTestId('bug-report-button')).toHaveCount(0);
  await page.waitForTimeout(200);expect(sent).toHaveLength(1);
});

test('manual report drafts survive capture and upload failures after closing a browser modal',async({page})=>{
  await page.addInitScript(()=>{Reflect.deleteProperty(Array.prototype,'at');});
  let requests=0;
  // Retryable server errors queue the report. A rejected report keeps the draft open.
  await page.route('**/bug-reports',route=>++requests===1?route.fulfill({status:422,json:{detail:'Report rejected'}}):route.fulfill({status:201,json:{id:'manual-retry'}}));
  await page.goto('/site-bug-fixture');
  await page.evaluate(()=>{
    (window as any).SiteBugReporter.registerCapture(()=>Promise.reject(new Error('Capture unavailable for this device')));
    const modal=document.createElement('dialog');modal.id='blocking-modal';modal.textContent='Another browser modal';document.body.append(modal);modal.showModal();
  });
  const bug=page.getByRole('button',{name:label,exact:true});
  await expect(page.locator('header.topbar #site-bug-button')).toHaveCount(1);
  await expect(page.locator('#blocking-modal #site-bug-button')).toHaveCount(0);
  await page.evaluate(()=>(document.getElementById('blocking-modal') as HTMLDialogElement).close());
  await bug.click();
  await expect(page.getByText('Screenshot unavailable. You can still send the report.',{exact:true})).toBeVisible();
  const input=page.getByRole('textbox',{name:'Bug or feature request',exact:true});
  await input.fill('Keep my standalone report while submission is unavailable.');
  await page.getByRole('button',{name:'Send report',exact:true}).click();
  await page.getByRole('button',{name:'Allow and send',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('Your text is saved here');
  await expect(input).toHaveValue('Keep my standalone report while submission is unavailable.');
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();await bug.click();
  await expect(input).toHaveValue('Keep my standalone report while submission is unavailable.');
  await page.getByRole('button',{name:'Send report',exact:true}).click();
  await page.getByRole('button',{name:'Allow and send',exact:true}).click();
  await expect(page.getByText('Thanks! Your report was sent.',{exact:true})).toBeVisible();
});

test('offline manual and automatic reports survive closing the page and send on the next visit',async({page,context})=>{
  const sent:any[]=[];
  await context.route('**/bug-reports',route=>{
    sent.push(route.request().postDataJSON());
    return route.fulfill({status:201,json:{id:'recovered-report',status:'open'}});
  });
  // Keep the fixture available to both pages in the same browser context.
  await context.route('**/site-bug-fixture',route=>route.fulfill({contentType:'text/html',body:fixture()}));
  await page.goto('/site-bug-fixture');
  await page.getByRole('button',{name:label,exact:true}).click();
  const text='This report was submitted without an internet connection.';
  const automatic='Automatic error while offline before closing';
  await page.getByRole('textbox',{name:'Bug or feature request',exact:true}).fill(text);
  await context.setOffline(true);
  await page.evaluate(message=>(window as any).SiteBugReporter.reportIssue('script_error',new Error(message)),automatic);
  await page.getByRole('button',{name:'Allow automatic reports',exact:true}).click();
  await page.getByRole('button',{name:'Send report',exact:true}).click();
  await page.getByRole('button',{name:'Allow and send',exact:true}).click();
  await expect(page.getByText('Report saved on this device. It will send when you reconnect.')).toBeVisible();
  expect(sent).toHaveLength(0);
  await page.close();
  await context.setOffline(false);
  const next=await context.newPage();
  await next.goto('/site-bug-fixture');
  await expect.poll(()=>sent.some(report=>report.text===text && report.screenshot?.startsWith('data:image/jpeg;base64,'))).toBe(true);
  await expect.poll(()=>sent.some(report=>report.automatic && report.screenshot===null && report.diagnostics.automatic_error.kind==='script_error')).toBe(true);
});

test('pages without a header have no floating bug button',async({page})=>{
  await page.route('**/no-header',route=>route.fulfill({contentType:'text/html',body:fixture().replace('class="topbar"','')}));
  await page.goto('/no-header');
  await expect(page.getByTestId('bug-report-button')).toHaveCount(0);
  await expect(page.locator('#site-bug-overlay')).toHaveCount(0);
});
