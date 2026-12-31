import {expect, test} from '@playwright/test';
import {checkDrawer, createUser, loginAs, selectDrawerItem} from './helpers';
import {expectRestoredProfile} from './auth-fixtures';
import {stubAccountCatalog, waitForAccountCatalog} from './account-catalog';

test.use({serviceWorkers: 'block'});

test('a saved session opens the catalog directly from the public homepage', async ({page,request,context})=>{
  const player=await createUser(request,'Returning player');
  await loginAs(page,player);
  await stubAccountCatalog(context);
  await page.goto('/').then(()=>waitForAccountCatalog(page));
  await expect(page.locator('#buildplay-home')).toBeHidden();
  await expect(page.getByRole('dialog',{name:'Log in'})).toHaveCount(0);
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(player.display_name));
});

test('the homepage works without JavaScript or an account', {tag:'@public-home'}, async ({browser,baseURL})=>{
  const page=await browser.newPage({baseURL,javaScriptEnabled:false});
  try {
    await page.goto('/');
    await expect(page.getByRole('heading',{name:'BuildPlay',exact:true})).toBeVisible();
    await expect(page.getByText(/BuildPlay is an online multiplayer gaming platform/)).toBeVisible();
    await expect(page.getByRole('heading',{name:'How we use your data'})).toBeVisible();
    const privacy=page.getByRole('link',{name:'Privacy Policy'});
    await privacy.scrollIntoViewIfNeeded();
    await expect(privacy).toBeInViewport({ratio:1});
    await privacy.click();
    await expect(page).toHaveURL(/\/privacy$/);
  } finally {await page.close();}
});

for (const scenario of ['updated', 'still stale', 'current bundle failed'] as const) {
  test(`Portal startup recovery when the document is ${scenario}`, async ({page, request}) => {
    const manifestResponse = await request.get('/portal-entry.json');
    expect(manifestResponse.ok()).toBe(true);
    expect(manifestResponse.headers()['cache-control']).toBe('no-store');
    const {scripts} = await manifestResponse.json();
    const current = scripts[0];
    const stale = '/static/app/_expo/static/js/web/index-0000000000000000.js';
    const failed = scenario === 'current bundle failed' ? current : stale;
    const shell = await (await request.get('/portal')).text();
    const staleShell = shell.replace(current, failed);
    let documents = 0;
    let checks = 0;
    let failures = 0;
    let serveUpdatedDocument = false;
    if (scenario !== 'current bundle failed') {
      // Authorize delivery so the stale cases prove there is no report to send.
      await page.addInitScript(() => {
        localStorage.setItem('buildplay.automatic-consent.v1.' + JSON.stringify([location.origin, null]), 'allow:test');
      });
    }
    const sent: string[] = [];
    await page.route(/\/(bug-reports|client-errors)$/, route => {
      sent.push(new URL(route.request().url()).pathname);
      return route.fulfill({status: 201, json: {id: 'fixture'}});
    });
    await page.route(url => url.pathname === '/portal', route => {
      documents++;
      return route.fulfill({
        contentType: 'text/html',
        body: serveUpdatedDocument || (scenario === 'updated' && documents > 1) ? shell : staleShell,
      });
    });
    await page.route(url => url.pathname === '/portal-entry.json', route => {
      checks++;
      return route.continue();
    });
    await page.route(url => url.pathname === failed, route => {
      failures++;
      return route.fulfill({status: 404, body: ''});
    });
    const checked = page.waitForResponse(url => new URL(url.url()).pathname === '/portal-entry.json');
    // The saved reporting choice loads after the login dialog first mounts.
    const restoredChoice = page.getByRole('button', {name: 'Turn off automatic reports', exact: true});
    const waitForLogin = () => expect(restoredChoice).toBeInViewport({ratio: 1});
    await page.goto('/portal?source=startup-test#browse', {waitUntil: 'commit'})
      .then(() => scenario === 'updated' ? waitForLogin() : undefined);
    await checked;
    if (scenario === 'updated') {
      await expect(page.locator('#root > *').first()).toBeVisible();
      expect(documents).toBe(2);
      expect(failures).toBe(1);
    } else if (scenario === 'still stale') {
      await expect.poll(() => failures).toBe(2);
      await expect.poll(() => checks).toBe(2);
      await page.waitForLoadState();
      expect(documents).toBe(2);
      expect(await page.evaluate(() => sessionStorage.getItem('buildplay.portal-startup-retried'))).toBe('1');
    } else {
      await page.waitForLoadState();
      const consent = page.getByRole('dialog', {name: 'Send automatic error reports?'});
      const allow = consent.getByRole('button', {name: 'Allow automatic reports', exact: true});
      await expect(allow).toBeInViewport({ratio: 1});
      await expect(consent.getByRole('button', {name: 'Don’t send', exact: true})).toBeInViewport({ratio: 1});
      expect(sent).toEqual([]);
      await allow.click();
      await expect(consent).toHaveCount(0);
      await expect.poll(() => sent.slice().sort()).toEqual(['/bug-reports', '/client-errors']);
      expect(documents).toBe(1);
      expect(failures).toBe(1);
    }
    if (scenario !== 'current bundle failed') {
      expect(sent).toEqual([]);
      expect(await page.evaluate(() => Object.keys(localStorage)
        .filter(key => key.startsWith('buildplay.bug-report.v1.auto.')))).toEqual([]);
    }
    expect(checks).toBe(scenario === 'still stale' ? 2 : 1);
    await expect(page).toHaveURL(/\/portal\?source=startup-test#browse$/);
    if (scenario === 'still stale') {
      const recovery = page.locator('#portal-startup-recovery');
      await expect(recovery.getByRole('heading', {name: 'BuildPlay could not load'})).toBeInViewport({ratio: 1});
      const reload = recovery.getByRole('button', {name: 'Reload page'});
      await expect(reload).toBeInViewport({ratio: 1});
      serveUpdatedDocument = true;
      await reload.click().then(waitForLogin);
      await expect(page.locator('#root > *').first()).toBeVisible();
      await expect(recovery).toHaveCount(0);
      await expect(page).toHaveURL(/\/portal\?source=startup-test#browse$/);
      expect(documents).toBe(3);
      expect(failures).toBe(2);
      expect(checks).toBe(2);
      expect(sent).toEqual([]);
    }
  });
}

for(const route of ['/portal', '/match/abcdef', '/user/abcdef']){
  test('login stays interactive while the site downloads on '+route, async ({page},info)=>{
    let release!:()=>void;
    const paused=new Promise<void>(resolve=>{release=resolve;});
    const site=/\/static\/app\/_expo\/static\/js\/web\/portalSite-[a-f0-9]+\.js$/;
    await page.route('**/auth/config',request=>request.fulfill({json:{email_login_enabled:true}}));
    await page.route(site,async request=>{await paused;await request.continue();});
    const downloaded=page.waitForResponse(site);
    const requested=page.waitForRequest(site);
    try{
      await page.goto(route,{waitUntil:'commit'});
      await requested;
      const login=page.getByRole('dialog',{name:'Log in',exact:true});
      await expect(login).toBeVisible();
      await login.getByRole('button',{name:'Continue with: Email',exact:true}).click();
      const field=login.getByRole('textbox',{name:'Email',exact:true});
      await field.fill('still-typing@example.test');
      release();
      expect((await downloaded).ok()).toBe(true);
      await page.waitForFunction(()=>performance.getEntriesByType('resource').some(r=>r.name.includes('/portalSite-')));
      await expect(field).toHaveValue('still-typing@example.test');
      await expect(field).toBeFocused();
      // The typed address and enabled Send code button can look like the empty form at gallery scale.
      await page.screenshot({path:info.outputPath('login-email-after-download.png')});
      const timing=await page.evaluate(()=>({
        ready:performance.getEntriesByName('buildplay-login-ready')[0]?.startTime,
        downloads:performance.getEntriesByType('resource').filter(r=>r.name.includes('/portalSite-')).map(r=>r.startTime),
      }));
      expect(timing.downloads).toHaveLength(1);
      expect(timing.downloads[0]).toBeGreaterThanOrEqual(timing.ready);
    }finally{release();}
  });
}

test.describe('Installed Portal recovery', () => {
  test.use({serviceWorkers: 'allow'});

  test('a returning player can load both bundles offline without a sign-in flash',async({page,request,context},info)=>{
    const user=await createUser(request,'Cached visitor');
    // A distinct install URL makes /portal#games load a new document offline.
    await page.goto('/portal?install').then(()=>expect(page.getByRole('dialog',{name:'Log in'})).toBeVisible());
    await expect.poll(()=>page.evaluate(()=>!!navigator.serviceWorker.controller)).toBe(true);
    await page.evaluate(async account=>{
      const storage=(window as any).BuildPlayStorage;
      await storage.setItem('game-platform.accounts.v1',JSON.stringify([account]));
      await storage.setItem('game-platform.current-account.v1',account.id);
    },user);
    const bundles:string[]=[];
    page.on('response',response=>{
      if(response.fromServiceWorker()&&response.ok()&&response.url().includes('/_expo/static/js/web/')){
        bundles.push(new URL(response.url()).pathname.split('/').pop()!.split('-')[0]);
      }
    });
    await context.setOffline(true);
    try{
      await page.goto('/portal#games').then(()=>expect(page.getByRole('combobox',{name:'Search games'})).toBeVisible());
      expect(bundles.sort()).toEqual(['index','portalSite']);
      expect(await page.evaluate(()=>performance.getEntriesByName('buildplay-login-ready').length)).toBe(0);
      await expect(page.getByText(/^Offline · pending saves/)).toBeVisible();
      await page.screenshot({path:info.outputPath('installed-offline-games.png')});
      // Interception changes browser caching. Install the reconnect fixture
      // only after verifying both service worker responses while offline.
      // The worker forwards API fetches, so intercept at context scope.
      await stubAccountCatalog(context);
    }finally{await context.setOffline(false);}
    await expect(page.getByTestId('daily-seed-card')).toContainText('Tic-tac-toe')
      .then(()=>waitForAccountCatalog(page));
    await expect(page.getByTestId('daily-seed-play')).toBeVisible();
  });

  test('an online launch bypasses a stale installed page and keeps the route and saved login', async ({page, request, context}, info) => {
    const user = await createUser(request, 'Installed player');
    await page.goto('/portal?install').then(() => page.getByRole('dialog', {name: 'Log in', exact: true}).waitFor());
    await page.screenshot({path: info.outputPath('installed-login.png')});
    // Seed the previous release once. Neither navigation can recreate it.
    await page.evaluate(account => {
      localStorage.setItem('game-platform.accounts.v1', JSON.stringify([account]));
      localStorage.setItem('game-platform.current-account.v1', account.id);
    }, user);
    await expect.poll(() => page.evaluate(() => !!navigator.serviceWorker.controller)).toBe(true);
    const stale = '/static/app/_expo/static/js/web/index-0000000000000000.js';
    await page.evaluate(async missing => {
      const name = (await caches.keys()).find(key => key.startsWith('buildplay-shared-'));
      if (!name) throw new Error('Missing installed Portal cache');
      const cache = await caches.open(name);
      const path = '/static/app/index.html';
      const html = await (await cache.match(path))!.text();
      const {scripts} = await (await fetch('/portal-entry.json')).json();
      await cache.put(path, new Response(html.replace(scripts[0], missing), {
        headers: {'Content-Type': 'text/html', Date: new Date().toUTCString()},
      }));
    }, stale);
    const requestedPaths: string[] = [];
    page.on('request', request => {
      requestedPaths.push(new URL(request.url()).pathname);
    });
    // Exercise a normal navigation with the installed worker in control.
    const shell = await page.goto('/portal#browse', {waitUntil: 'commit'});
    expect(shell?.fromServiceWorker()).toBe(true);
    await stubAccountCatalog(context);
    await waitForAccountCatalog(page);
    await expect(page.locator('#root > *').first()).toBeVisible();
    await expect(page).toHaveURL(/\/portal#browse$/);
    await page.screenshot({path: info.outputPath('installed-recovered-catalog.png')});
    await checkDrawer(page, () => expect(page.getByRole('button', {name: 'Account menu', exact: true})).toHaveAccessibleDescription(user.display_name));
    expect(requestedPaths.filter(path => path === '/portal')).toHaveLength(1);
    expect(requestedPaths).not.toContain(stale);
    await selectDrawerItem(page, 'account');
    await expectRestoredProfile(page, user.display_name, /^Guest account ·/);
    await page.screenshot({path: info.outputPath('installed-restored-profile.png')});
  });
});
