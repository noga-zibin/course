// Cold public-origin measurements. Open forms only, never create an account.
import {chromium} from '@playwright/test';

const browser = await chromium.launch();
try {
  for (let sample = 1; sample <= 3; sample++) {
    const context = await browser.newContext({
      viewport: {width: 390, height: 844}, deviceScaleFactor: 2,
      hasTouch: true, isMobile: true, locale: 'en-US',
    });
    const page = await context.newPage();
    const session = await context.newCDPSession(page);
    await session.send('Emulation.setCPUThrottlingRate', {rate: 4});
    await session.send('Network.enable');
    await session.send('Network.emulateNetworkConditions', {
      offline: false, latency: 100, downloadThroughput: 10e6 / 8, uploadThroughput: 2e6 / 8,
    });
    await page.goto('https://buildplay.fun/portal', {waitUntil: 'commit'});
    // Trial click includes stability and hit testing, including overlays.
    await page.getByRole('button', {name: 'Play as guest', exact: true}).click({trial: true});
    const timing = await page.evaluate(() => ({
      guestUsableMs: Math.round(performance.now()),
      firstByteMs: Math.round(performance.getEntriesByType('navigation')[0].responseStart),
      scripts: performance.getEntriesByType('resource')
        .filter(r => new URL(r.name).origin === location.origin && new URL(r.name).pathname.endsWith('.js'))
        .map(r => [new URL(r.name).pathname, r.encodedBodySize, Math.round(r.responseEnd)]),
    }));
    console.log({sample, ...timing});
    const email = page.getByRole('button', {name: 'Continue with: Email', exact: true});
    const more = page.getByRole('button', {name: 'More options', exact: true});
    await email.or(more).first().waitFor();
    const extraStep = !await email.isVisible();
    if (extraStep) await more.click();
    await email.click();
    await page.getByRole('textbox', {name: 'Email', exact: true}).click({trial: true});
    console.log({sample, extraStep, emailFieldUsableMs: await page.evaluate(() => Math.round(performance.now()))});
    await page.waitForFunction(()=>performance.getEntriesByName('buildplay-site-ready').length>0 && navigator.serviceWorker.controller!==null);
    const stages=()=>page.evaluate(()=>({
      loginPaintMs:Math.round(performance.getEntriesByName('buildplay-login-ready')[0]?.startTime),
      siteReadyMs:Math.round(performance.getEntriesByName('buildplay-site-ready')[0]?.startTime),
      bundles:performance.getEntriesByType('resource')
        .filter(r=>new URL(r.name).pathname.includes('/_expo/static/js/web/'))
        .map(r=>({file:new URL(r.name).pathname.split('/').pop(),startMs:Math.round(r.startTime),
          endMs:Math.round(r.responseEnd),encodedBytes:r.encodedBodySize,transferBytes:r.transferSize})),
    }));
    console.log(JSON.stringify({sample,cold:await stages()}));
    const cached=[];
    page.on('response',response=>{
      if(response.fromServiceWorker()&&response.url().includes('/_expo/static/js/web/'))cached.push(new URL(response.url()).pathname);
    });
    await page.goto('https://buildplay.fun/portal',{waitUntil:'commit'});
    await page.getByRole('button',{name:'Play as guest',exact:true}).click({trial:true});
    const guestUsableMs=await page.evaluate(()=>Math.round(performance.now()));
    await page.waitForFunction(()=>performance.getEntriesByName('buildplay-site-ready').length>0);
    console.log(JSON.stringify({sample,warm:{guestUsableMs,cached,...await stages()}}));
    await context.close();
  }
} finally {
  await browser.close();
}
