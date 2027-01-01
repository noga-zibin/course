import {expectDialogActionReady,showFully,selectDrawerItem,checkDrawer,createUser,createUserWithFixedAvatar} from './helpers';
import {expectPickerPictures,stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {createHash, randomBytes} from 'node:crypto';
import {test,expect,type Page} from '@playwright/test';
import {expectRestoredProfile,seedAccounts,verifiedSignInFixtures} from './auth-fixtures';

test.use({locale:'en-US'});

const googleButtonFont = 'https://fonts.gstatic.com/s/googlesans/**';

test.beforeEach(async({baseURL,context})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Authentication acceptance uses only a disposable loopback server.');
  await stubAccountCatalog(context);
});

test('login initially focuses the heading and leaves the bug icon unhighlighted', async ({page, browserName}, info) => {
  await verifiedSignInFixtures(page, []);
  await page.setViewportSize({width: 390, height: 700});
  const login = page.getByRole('dialog', {name: 'Log in', exact: true});
  const heading = login.getByRole('heading', {name: 'Log in', exact: true});
  const bug = login.getByTestId('bug-report-button');
  await page.goto('/portal').then(async () => {
    await expect(heading).toBeFocused();
    await expect(login.getByRole('button', {name: 'Test Google sign-in'})).toBeInViewport({ratio: 1});
  });
  await expect(heading).toBeFocused();
  await expect(bug).not.toBeFocused();
  await expect(bug).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
  await expect(bug).toHaveCSS('border-top-width', '0px');
  await expect(bug).toHaveCSS('outline-width', '0px');
  await info.attach('Login before interaction', {body: await page.screenshot(), contentType: 'image/png'});
  if (browserName === 'chromium') {
    await page.keyboard.press('Tab');
    await expect(bug).toBeFocused();
    await expect(bug).toHaveCSS('outline-width', '0px');
    await page.screenshot({path: info.outputPath('login-bug-keyboard-focus.png')});
  }
});

test('the mobile login dialog can send a bug report while signed out', async ({page}) => {
  await verifiedSignInFixtures(page, []);
  await page.setViewportSize({width: 390, height: 700});
  await page.route('**/bug-reports', route => route.fulfill({status: 201, json: {id: 'login-report', status: 'open'}}));
  const login = page.getByRole('dialog', {name: 'Log in', exact: true});
  const bug = login.getByRole('button', {name: 'Report a bug or request a feature', exact: true});
  const google = login.getByRole('button', {name: 'Test Google sign-in', exact: true});
  await page.goto('/portal').then(() => expect(google).toBeInViewport({ratio: 1}));
  await expect(bug).toBeInViewport({ratio: 1});
  await expect(page.getByTestId('bug-report-button')).toHaveCount(1);
  await bug.click();
  const report = page.getByRole('dialog', {name: 'Report a bug or feature request', exact: true});
  const instructions = report.getByText('Describe what happened, what you expected, or the feature you would like.', {exact: true});
  await expect(instructions).toBeInViewport({ratio: 1});
  await expect(report.getByRole('img', {name: 'Screenshot captured before opening this report'})).toBeInViewport({ratio: 1});
  await expect(report.getByRole('button', {name: 'Remove screenshot'})).toBeInViewport({ratio: 1});
  await expect(report.getByRole('button', {name: 'Send report', exact: true})).toBeInViewport({ratio: 1});
  const description = 'Google sent me back to the login dialog.';
  await report.getByRole('textbox', {name: 'Bug or feature request'}).fill(description);
  const submitted = page.waitForRequest(request => request.method() === 'POST' && new URL(request.url()).pathname === '/bug-reports');
  await report.getByRole('button', {name: 'Send report', exact: true}).click();
  await expect(report.getByText(/Allow BuildPlay to share this report/)).toBeVisible();
  await report.getByRole('button',{name:'Cancel',exact:true}).click();
  await expect(report.getByRole('textbox',{name:'Bug or feature request'})).toHaveValue(description);
  await expect(instructions).toBeInViewport({ratio: 1});
  await report.getByRole('button', {name: 'Send report', exact: true}).click();
  await page.getByRole('button',{name:'Allow and send',exact:true}).click();
  const request = await submitted;
  expect(request.headers()['x-user-id']).toBeUndefined();
  expect(request.postDataJSON()).toMatchObject({text: description, diagnostics: {context: {screen: 'login', user: null}}});
  await expect(report.getByText('Thanks! Your report was sent.')).toBeVisible();
  await report.getByRole('button', {name: 'Close', exact: true}).click();
  await expect(bug).toBeVisible();
});

test('Google sign-in can recover when its script initially fails to load', async ({page}, info) => {
  await page.route('**/auth/config', route => route.fulfill({json: {google_client_id: 'fixture-client'}}));
  let loads = 0;
  await page.route('https://accounts.google.com/gsi/client**', route => ++loads === 1 ? route.abort() : route.fulfill({
    contentType: 'application/javascript',
    body: `window.google = {accounts: {id: {initialize() {}, renderButton(holder) {
      const button = document.createElement('button');
      button.textContent = 'Test Google sign-in';
      holder.appendChild(button);
    }}}};`,
  }));
  const login = page.getByRole('dialog', {name: 'Log in', exact: true});
  const retry = login.getByRole('button', {name: 'Retry', exact: true});
  await page.goto('/portal').then(() => retry.waitFor());
  await expect(login.getByText('Could not load Google sign-in. Check your connection.')).toBeInViewport({ratio:1});
  await expect(retry).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('google-script-error-and-retry.png')});
  await retry.click();
  await expect(login.getByRole('button', {name: 'Test Google sign-in', exact: true})).toBeInViewport({ratio:1});
  await expect(login.getByRole('alert')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('google-script-recovered.png')});
  expect(loads).toBe(2);
});

test('login providers keep a common icon column and centered labels when resized', async ({page}) => {
  await verifiedSignInFixtures(page, []);
  await page.route('**/auth/config', route => route.fulfill({json: {
    google_client_id: 'fixture-google-client', oauth_providers: ['discord', 'apple', 'github'],
  }}));
  const login = page.getByRole('dialog', {name: 'Log in', exact: true});
  const google = login.getByRole('button', {name: 'Test Google sign-in'});
  const apple = login.getByRole('button', {name: 'Continue with Apple'});
  await page.goto('/portal').then(() => Promise.all([
    expect(google).toBeInViewport({ratio: 1}),
    apple.locator('img').evaluate((image: HTMLImageElement) => image.decode()),
  ]));
  await expect(google).toHaveAttribute('data-text', 'continue_with');
  await expect(google).toHaveAttribute('data-logo-alignment', 'left');
  await page.getByRole('button',{name:'More options',exact:true}).click();
  for (const width of [390, 820]) {
    await page.setViewportSize({width, height: 800});
    await expect(apple).toBeVisible();
    const row = (await apple.boundingBox())!;
    expect(row.width).toBeLessThanOrEqual(Math.min(width, 400));
    if (width === 820) expect(row.width).toBe(400);
    await expect.poll(async () => (await google.boundingBox())?.width).toBe(row.width);
    const first = (await google.boundingBox())!;
    let bottom = first.y + first.height;
    for (const provider of ['Apple', 'GitHub', 'Discord']) {
      const label = 'Continue with ' + provider;
      const button = login.getByRole('button', {name: label});
      const box = (await button.boundingBox())!;
      expect(box).toMatchObject({x: first.x, width: first.width, height: first.height});
      if(provider==='GitHub')expect(box.y-bottom).toBeGreaterThan(10);
      else expect(box.y - bottom).toBe(10);
      bottom = box.y + box.height;
      const layout = await button.getByText(label, {exact: true}).evaluate(text => {
        const icon = text.previousElementSibling!.firstElementChild!.getBoundingClientRect();
        const range = document.createRange();
        range.selectNodeContents(text);
        const caption = range.getBoundingClientRect();
        return {iconCenter: icon.x + icon.width / 2, captionCenter: caption.x + caption.width / 2,
          iconTop: icon.top, iconBottom: icon.bottom};
      });
      expect(layout.iconCenter).toBeCloseTo(first.x + 20, 0);
      expect(layout.captionCenter).toBeCloseTo(first.x + first.width / 2 + 19, 0);
      expect(layout.iconTop).toBeGreaterThanOrEqual(box.y + 1);
      expect(layout.iconBottom).toBeLessThanOrEqual(bottom - 1);
    }
    if (width === 390) {
      await test.info().attach('Apple login border', {body: await apple.screenshot(), contentType: 'image/png'});
    }
  }
});

test('choosing a login method on a phone brings its fields and actions into view',async({page},info)=>{
  await page.setViewportSize({width:375,height:740});
  await verifiedSignInFixtures(page,[]);
  await page.route('**/auth/config',route=>route.fulfill({
    json:{google_client_id:'fixture-google-client',oauth_providers:['apple','github','discord'],email_login_enabled:true,phone_login_enabled:true},
  }));
  let releaseSite!:()=>void;
  const siteReady=new Promise<void>(resolve=>{releaseSite=resolve;});
  await page.route(/\/static\/app\/_expo\/static\/js\/web\/portalSite-[a-f0-9]+\.js$/,async route=>{
    await siteReady;
    await route.continue();
  });
  try {
    await page.goto('/portal',{waitUntil:'commit'});
    const login=page.getByRole('dialog',{name:'Log in',exact:true});
    await expect(login.getByRole('button',{name:'Test Google sign-in'})).toBeVisible();
    await expect(login.getByRole('button',{name:'Continue with: Email',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('phone-login-ready.png')});
    const alternatives=login.getByRole('button',{name:'Try a different login method',exact:true});
    const choices=login.getByRole('button',{name:/^(Test Google sign-in|Continue with (Apple|GitHub|Discord)|Continue with: (Email|Phone number)|Play as guest|More options)$/});
    for(const [method,action,checkpoint] of [
      ['Email','Email me a sign-in link','email'],
      ['Phone number','Send code','phone'],
      ['Guest','Continue as guest','guest'],
    ]){
      await login.getByRole('button',{name:method==='Guest'?'Play as guest':'Continue with: '+method,exact:true}).click();
      await expect(choices).toHaveCount(0);
      await expect(alternatives).toBeInViewport({ratio:1});
      if(method==='Phone number'){
        await expect(login.getByRole('textbox',{name:'Phone number'})).toBeVisible();
        const country=login.getByRole('button',{name:'Choose phone country or region'});
        await expect(country).toHaveCount(0);
        await expect(login.getByRole('textbox',{name:'Phone number'})).toBeInViewport({ratio:1});
        await expect(login.getByRole('button',{name:'Send code',exact:true})).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath('phone-login-before-country-picker.png')});
        releaseSite();
        await expect(country).toBeVisible();
        await expect(country).toBeInViewport({ratio:1});
      }
      await expect(login.getByRole('button',{name:action,exact:true})).toBeInViewport({ratio:1});
      await expect(login.getByRole('textbox')).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(`phone-login-${checkpoint}-form.png`)});
      await alternatives.click();
      await expect(login.getByRole('textbox')).toHaveCount(0);
      await expect(choices).toHaveCount(8);
      await expect(login.getByRole('button',{name:'Community rules',exact:true})).toBeInViewport({ratio:1});
    }
  } finally {
    releaseSite();
  }
});

test('a wrong code shows the correction beside the phone-sized login form',async({page},info)=>{
  await page.setViewportSize({width:375,height:740});
  await verifiedSignInFixtures(page,[]);
  await page.route('**/auth/email/start',route=>route.fulfill({json:{verification_id:'fixture-code'}}));
  await page.route('**/auth/email/verify',route=>route.fulfill({status:400,json:{code:'wrong_code',detail:'wrong code'}}));
  const emailOption=page.getByRole('button',{name:'Continue with: Email',exact:true});
  await page.goto('/portal').then(()=>expect(emailOption).toBeInViewport({ratio:1}));
  await expect(page.getByRole('button',{name:'Test Google sign-in',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('wrong-code-login-options.png')});
  await emailOption.click();
  await page.getByRole('textbox',{name:'Email',exact:true}).fill('player@example.test');
  await page.getByRole('button',{name:'Send code',exact:true}).click();
  const code=page.getByRole('textbox',{name:'Verification code',exact:true});
  await expect(code).toBeInViewport({ratio:1});
  await code.fill('111111');
  await page.getByRole('button',{name:'Verify',exact:true}).click();
  const error=page.getByText('wrong code',{exact:true});
  await expect(error).toBeInViewport({ratio:1});
  await expect(code).toBeInViewport({ratio:1});
  await expect(page.getByRole('dialog',{name:'Send automatic error reports?'})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('wrong-code-inline.png')});
  await code.fill('222222');
  await expect(error).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Verify',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Community rules',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('wrong-code-corrected.png')});
  await expect(emailOption).toHaveCount(0);
  await page.getByRole('button',{name:'Try a different login method',exact:true}).click();
  await expect(code).toHaveCount(0);
  await emailOption.click();
  await expect(page.getByRole('textbox',{name:'Email',exact:true})).toHaveValue('');
  await expect(code).toHaveCount(0);
});

test('a sign-in link confirmation belongs only to the address that requested it',async({page},info)=>{
  await verifiedSignInFixtures(page,[]);
  const recipients:string[]=[];
  let finish:()=>void;
  const delayed=new Promise<void>(resolve=>{finish=resolve;});
  await page.route('**/auth/email/magic/start',async route=>{
    recipients.push(route.request().postDataJSON().email);
    if(recipients.length===1)await delayed;
    await route.fulfill({json:{expires_in_seconds:900}});
  });
  const emailOption=page.getByRole('button',{name:'Continue with: Email',exact:true});
  await page.goto('/portal').then(()=>expect(emailOption).toBeInViewport({ratio:1}));
  await expect(page.getByRole('button',{name:'Test Google sign-in',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('link-login-options.png')});
  await emailOption.click();
  const email=page.getByRole('textbox',{name:'Email',exact:true});
  const send=page.getByRole('button',{name:'Email me a sign-in link',exact:true});
  const sent=page.getByText(/Check your email for your sign-in link/);
  await email.fill('first@example.test');
  await send.click();
  await expect.poll(()=>recipients.length).toBe(1);
  await email.fill('corrected@example.test');
  finish!();
  await expect(send).toBeEnabled();
  await expect(sent).toHaveCount(0);
  await send.click();
  // The confirmation and the restored action occupy nearly the same space.
  await expect(sent).toBeVisible();
  await expect(sent).toBeInViewport({ratio:1});
  await expect(email).toHaveValue('corrected@example.test');
  await page.screenshot({path:info.outputPath('link-confirmed.png')});
  expect(recipients).toEqual(['first@example.test','corrected@example.test']);
  await email.fill('another@example.test');
  await expect(sent).toHaveCount(0);
  await expect(send).toBeEnabled();
  await expect(send).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('link-address-changed.png')});
});

test('the public homepage leads to login with language before providers and guest signup',{tag:'@public-home'},async({page,request},info)=>{
  await verifiedSignInFixtures(page,[]);
  await page.route('**/auth/config',route=>route.fulfill({
    json:{google_client_id:'fixture-google-client',oauth_providers:['discord','github'],email_login_enabled:true,phone_login_enabled:true},
  }));
  const login=page.getByRole('dialog');
  const google=login.getByRole('button',{name:'Test Google sign-in',exact:true});
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'BuildPlay',exact:true})).toBeVisible();
  await expect(page.getByRole('link',{name:'Privacy Policy'})).toHaveAttribute('href','/privacy');
  await expect(page.getByRole('link',{name:'Terms of Service'})).toHaveAttribute('href','/terms');
  await expect(login).toHaveCount(0);
  await page.getByRole('link',{name:'Open BuildPlay'}).click();
  await expect(google).toBeInViewport({ratio:1});
  await expect(login).toBeVisible();
  await expect(login.getByRole('button',{name:'Continue with: Email',exact:true})).toBeInViewport({ratio:1});
  if(info.project.name!=='mobile')await expect(login.getByRole('button',{name:'Community rules',exact:true})).toBeInViewport({ratio:1});
  await expect(login.getByTestId('login-language').locator('svg')).toBeVisible();
  await expect(login.getByRole('button',{name:/^(Language: English|Test Google sign-in|Continue with: Email|Play as guest|More options)$/}))
    .toHaveText(['Language · English','Test Google sign-in','Email','Play as guest','More options']);
  await expect(login.getByRole('button',{name:'More options',exact:true}).locator('svg')).toBeVisible();
  await expect(login.getByRole('button',{name:'Close dialog',exact:true})).toHaveCount(0);
  await expect(page.getByTestId('match-menu-button')).toHaveCount(0);
  await expect(page.getByRole('combobox',{name:'Search games',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('homepage-login-ready.png')});
  await page.keyboard.press('Escape');
  await page.mouse.click(1,1);
  await expect(login).toBeVisible();
  await expect(google).toHaveAttribute('data-locale','en');
  await login.getByTestId('login-language').click();
  const hindi=login.getByRole('button',{name:/Language: Hindi · /});
  await expect(hindi).toBeVisible();
  if((page.viewportSize()?.width ?? Infinity)<600)await expect(hindi).toHaveText('Hindi');
  await expect(login.getByRole('button',{name:/Language: Arabic · /})).toBeVisible();
  // The provider replaces its button before React removes the loading indicator.
  const expectLocalizedGoogle=async(locale:string)=>{
    await expect(google).toHaveAttribute('data-locale',locale);
    await expect(login.getByTestId('loading-spinner')).toHaveCount(0);
  };
  await login.getByRole('button',{name:/Language: Chinese · .*中文/}).click()
    .then(()=>expectLocalizedGoogle('zh_CN'));
  await expect(page.locator('html')).toHaveAttribute('lang','zh');
  await expect(google).toHaveCount(1);
  await page.screenshot({path:info.outputPath('login-zh_CN.png')});
  // The shorter login initially hides the secondary providers. Retain their
  // translated labels and layout as well as the collapsed landing screen.
  const captureOptions=async(locale:string,more:string,labels:string[])=>{
    const toggle=login.getByRole('button',{name:more,exact:true});
    await toggle.click();
    await expect(toggle).toHaveAttribute('aria-expanded','true');
    for(const name of labels)await expect(login.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`login-options-${locale}.png`)});
    await toggle.click();
    await expect(toggle).toHaveAttribute('aria-expanded','false');
  };
  await captureOptions('zh','更多选项',['使用 GitHub 继续','使用 Discord 继续','继续方式: 电子邮件','继续方式: 手机号码']);
  await login.getByTestId('login-language').click();
  await login.getByRole('button',{name:/Français/}).click()
    .then(()=>expectLocalizedGoogle('fr'));
  await expect(page.locator('html')).toHaveAttribute('lang','fr');
  await page.screenshot({path:info.outputPath('login-fr.png')});
  await captureOptions('fr','Plus d’options',['Continuer avec GitHub','Continuer avec Discord','Continuer avec: E-mail','Continuer avec: Numéro de téléphone']);
  await expect(login).toBeVisible();
  await login.getByTestId('login-language').click();
  await login.getByRole('button',{name:/English/}).click()
    .then(()=>expectLocalizedGoogle('en'));
  await expect(page.locator('html')).toHaveAttribute('lang','en');
  await expect(login.getByRole('button',{name:'Continue with GitHub'})).toHaveCount(0);
  await login.getByRole('button',{name:'More options'}).click();
  const methods=login.getByRole('button',{name:/^(Test Google sign-in|Continue with (GitHub|Discord)|Continue with: (Email|Phone number)|Play as guest)$/});
  await expect(methods).toHaveText(['Test Google sign-in','Email','Play as guest','Continue with GitHub','Continue with Discord','Phone number']);
  const guest=login.getByRole('button',{name:'Play as guest',exact:true});
  await guest.click();
  const confirmation=login.getByTestId('confirm-guest-login');
  await expect(confirmation).toContainText('Guests get no free tokens');
  await expect(confirmation).not.toContainText('100 free tokens total');
  const cancelGuest=login.getByRole('button',{name:'Try a different login method',exact:true});
  const continueGuest=confirmation.getByRole('button',{name:'Continue as guest',exact:true});
  await cancelGuest.scrollIntoViewIfNeeded();
  await expect(continueGuest).toBeInViewport({ratio:1});
  await expect(cancelGuest).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('guest-confirmation.png')});
  await cancelGuest.click();
  await expect(confirmation).toHaveCount(0);
  await expect(login).toBeVisible();
  await guest.click();
  await page.getByRole('textbox',{name:/Your name|Display name/}).fill('Auth Guest fixture');
  const created=page.waitForResponse(response=>response.request().method()==='POST'&&new URL(response.url()).pathname==='/users');
  await continueGuest.scrollIntoViewIfNeeded();
  await expect(continueGuest).toBeEnabled();
  await expect(continueGuest).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('guest-ready.png')});
  await continueGuest.click().then(()=>waitForAccountCatalog(page));
  const user=await(await created).json();
  await expect(page.getByRole('combobox',{name:'Search games',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Loading games…',{exact:true})).toHaveCount(0);
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription('Auth Guest fixture'));
  const profile=await request.get(`/users/${user.id}`,{headers:{'X-User-Id':user.id,'X-User-Password':user.password}});expect((await profile.json()).token_balance).toBe(0);
  await selectDrawerItem(page,'account');
  await expect(page.getByRole('button',{name:'Play as guest',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Account to use: Use another account',exact:true})).toHaveCount(0);
});

async function expandLogins(page:Page){
  const toggle=page.getByTestId('account-profile-card').getByTestId('account-logins-toggle');
  await expect(toggle).toBeVisible();
  if(await toggle.getAttribute('aria-expanded')==='false')await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded','true');
  return page.getByTestId('account-profile-card').getByTestId('account-logins');
}

async function openLinkConfirmation(page:Page){
  await expandLogins(page);
  return clickLinkLogin(page);
}

async function clickLinkLogin(page:Page){
  const confirmation=page.getByTestId('confirm-login-link');
  const link=page.getByRole('button',{name:'Link a verified login',exact:true});
  await showFully(link);
  await link.click().then(()=>showFully(confirmation.getByRole('button',{name:'Confirm link',exact:true})));
  await expect(confirmation.getByRole('button',{name:'Cancel',exact:true})).toBeInViewport({ratio:1});
  return confirmation;
}

async function showLinkMethod(page:Page,label:'Email'|'Phone number'){
  const field=page.getByRole('textbox',{name:label,exact:true});
  const send=page.getByRole('button',{name:'Send code',exact:true});
  if(label==='Phone number')await page.getByRole('button',{name:'More options',exact:true}).click();
  await page.getByRole('button',{name:`Continue with: ${label}`,exact:true}).click()
    .then(()=>showFully(field));
  await expect(send).toBeInViewport({ratio:1});
}

for(const method of ['email','phone'] as const)test(`linking ${method} confirms first, stays on the same account, and shows the verified balance`,async({page,request},info)=>{
  const user=await createUserWithFixedAvatar(request,`Auth ${method} fixture`);
  await seedAccounts(page,[user]);await verifiedSignInFixtures(page,[user]);
  const identifier=method==='email'?'player@example.test':'+12025550123';
  let balance=0;const authCalls:{path:string;caller:string|undefined}[]=[];
  page.on('request',request=>{if(/^\/auth\/(email|phone)\/(start|verify)$/.test(new URL(request.url()).pathname))authCalls.push({path:new URL(request.url()).pathname,caller:request.headers()['x-user-id']});});
  const profile=await request.get(`/users/${user.id}`,{headers:{
    'X-User-Id':user.id,'X-User-Password':user.password,'X-BuildPlay-Version':'0',
  }});
  expect(profile.ok()).toBeTruthy();
  const profileFixture=await profile.json();
  await page.route(`**/users/${user.id}`,route=>route.fulfill({json:{
    ...profileFixture,token_balance:balance,is_verified:balance>0,free_tokens_granted:balance>0?10:0,
    last_token_grant_day:balance>0?new Date().toISOString().slice(0,10):null,
  }}));
  await page.route(`**/auth/${method}/start`,route=>route.fulfill({json:{verification_id:'fixture-verification'}}));
  await page.route(`**/auth/${method}/verify`,route=>{balance=10;user.linked=[{kind:method,identifier}];return route.fulfill({json:{...user,user_id:user.id,token_balance:balance,is_verified:true,free_tokens_granted:10,last_token_grant_day:new Date().toISOString().slice(0,10),linked_accounts:user.linked}});});
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));await selectDrawerItem(page,'account');
  await expect(page.getByRole('button',{name:'Play as guest',exact:true})).toHaveCount(0);
  const confirmation=await openLinkConfirmation(page);
  await expect(confirmation).toContainText('same BuildPlay account');
  await page.getByRole('button',{name:'Cancel',exact:true}).click();expect(authCalls).toEqual([]);
  expect(await page.evaluate(()=>(window as any).__testGoogle.callbacks.length)).toBe(0);
  for(let attempt=0;attempt<2;attempt++){
    await openLinkConfirmation(page);
    await confirmation.getByRole('button',{name:'Confirm link',exact:true}).click();
    await expect(page.getByRole('button',{name:'Play as guest',exact:true})).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Continue as guest',exact:true})).toHaveCount(0);
    const label=method==='email'?'Email':'Phone number';
    await showLinkMethod(page,label);
    const send=page.getByRole('button',{name:'Send code',exact:true});
    if(method==='phone'&&attempt===0){
      const number=page.getByRole('textbox',{name:label,exact:true});
      const search=page.getByRole('textbox',{name:'Search countries or regions',exact:true});
      const country=page.getByRole('button',{name:'United States (+1)',exact:true});
      await page.getByRole('button',{name:'Choose phone country or region',exact:true}).click().then(()=>showFully(search));
      await search.fill('United States').then(()=>showFully(country));
      await country.click().then(()=>showFully(number));
      await expect(page.getByText('Local numbers use +1. For another country, include + and the country code.')).toBeVisible();
      await number.fill('123');
      const error=page.getByTestId('verification-request-error');
      await send.click().then(async()=>{
        await error.waitFor({state:'visible'});
        await showFully(send);
      });
      await expect(error).toBeInViewport({ratio:1});
      await expect(error).toHaveText('Enter a valid phone number. For another country, include + and the country code.');
      expect(await error.evaluate(node=>node.previousElementSibling?.querySelector('input')?.getAttribute('aria-label'))).toBe(label);
      expect(authCalls).toEqual([]);
      await number.fill('(202) 555-0123');
      await expect(error).toHaveCount(0);
    }else{
      const field=page.getByRole('textbox',{name:label,exact:true});
      if(method==='email')await expect(send).toBeDisabled();
      await field.fill(identifier).then(()=>expect(send).toBeEnabled());
      if(method==='email'){
        // The filled form can otherwise share a gallery sample with the empty field.
        await expect(field).toHaveValue(identifier);
        await expect(send).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath(`link-email-ready-${attempt}.png`)});
      }
    }
    const started=page.waitForRequest(req=>new URL(req.url()).pathname===`/auth/${method}/start`);
    const resend=page.getByRole('button',{name:method==='phone'?'Phone number · Change':'Use another address or resend',exact:true});
    await send.click().then(()=>showFully(resend));
    expect((await started).postDataJSON()).toEqual(method==='phone'?{phone_number:identifier,delivery_method:'sms'}:{email:identifier});
    const code=page.getByRole('textbox',{name:'Verification code',exact:true});
    await expect(code).toHaveJSProperty('type','text');
    await expect(code).toHaveAttribute('autocomplete','one-time-code');
    await code.fill('a012-345');
    await expect(code).toHaveValue('012345');
    await expect(page.getByRole('button',{name:'Verify',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`link-${method}-code-ready-${attempt}.png`)});
    const verified=page.waitForRequest(req=>new URL(req.url()).pathname===`/auth/${method}/verify`);
    // The gallery checkpoint after this action should show the finished link.
    await page.getByRole('button',{name:'Verify',exact:true}).click()
      .then(()=>expect(page.getByRole('alert')).toContainText(`${label} verified and linked: ${identifier}`));
    expect((await verified).postDataJSON().code).toBe('012345');
    await showFully(page.getByRole('alert'));
    await page.screenshot({path:info.outputPath(`link-${method}-success-${attempt}.png`)});
    await expect(page.getByRole('button',{name:'Confirm link',exact:true})).toHaveCount(0);
    await expect(page.getByText(`${label} (1)`,{exact:true})).toBeVisible();
    await page.getByRole('button',{name:'Close dialog',exact:true}).click();
    await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(user.display_name));
    expect(authCalls.filter(call=>call.path.endsWith('/verify')).at(-1)?.caller).toBe(user.id);
    await selectDrawerItem(page,'account');
    const verifiedBalance=page.getByTestId('account-logins-toggle').getByText('10 tokens',{exact:true});
    await expect(verifiedBalance).toBeInViewport({ratio:1});
    await expect(page.getByRole('heading',{name:user.display_name,exact:true})).toBeInViewport({ratio:1});
    if(attempt===1){
      await page.screenshot({path:info.outputPath(`linked-${method}-verified-balance.png`)});
    }
    await expect(page.getByTestId('account-logins-toggle')).toHaveAttribute('aria-expanded','false');
    const linkedIdentity=(await expandLogins(page)).getByText(identifier,{exact:true});
    await linkedIdentity.scrollIntoViewIfNeeded();
    await expect(linkedIdentity).toBeVisible();
    await expect(linkedIdentity).toBeInViewport({ratio:1});
    await expect(page.getByRole('heading',{name:user.display_name,exact:true})).toBeVisible();
  }
  await page.screenshot({path:info.outputPath(`linked-${method}-same-account.png`)});
  await page.unrouteAll({behavior:'wait'});
});

test('phone login uses the selected country without looking up the network country',async({page},info)=>{
  await verifiedSignInFixtures(page,[]);
  const regionRequests:string[]=[];
  page.on('request',request=>{if(new URL(request.url()).pathname==='/auth/phone/region')regionRequests.push(request.url());});
  await page.route('**/auth/phone/start',route=>route.fulfill({json:{verification_id:'fixture-verification'}}));
  const more=page.getByRole('button',{name:'More options',exact:true});
  await page.goto('/portal').then(()=>expect(more).toBeInViewport({ratio:1}));
  await more.click();
  await page.getByRole('button',{name:'Continue with: Phone number',exact:true}).click();
  await expect(page.getByText('Choose a country or enter + and the country code.')).toBeVisible();
  await expect(page.getByRole('link',{name:/IP Geolocation/})).toHaveCount(0);
  const picker=page.getByRole('button',{name:'Choose phone country or region',exact:true});
  const search=page.getByRole('textbox',{name:'Search countries or regions',exact:true});
  const expand=page.getByRole('button',{name:'Show more',exact:true});
  await picker.click();
  await expand.click();
  await expect(page.getByRole('button',{name:'Australia (+61)',exact:true})).toBeVisible();
  // Several regions share +1. The US falls outside the first twelve matches.
  const us=page.getByRole('button',{name:'United States (+1)',exact:true});
  await search.fill('+1');
  await showFully(expand);
  await expect(us).toHaveCount(0);
  await expand.click();
  await showFully(us);
  await expect(expand).toHaveCount(0);
  await info.attach('Expanded +1 regions',{body:await page.screenshot(),contentType:'image/png'});
  await us.click();
  await expect(picker).toHaveText('United States (+1)');
  await picker.click();
  await expect(search).toHaveValue('');
  await expect(expand).toBeEnabled();
  await expect(us).toHaveCount(0);
  await search.fill('United Kingdom');
  await expect(expand).toHaveCount(0);
  const country=page.getByRole('button',{name:'United Kingdom (+44)',exact:true});
  await showFully(country);
  await page.screenshot({path:info.outputPath('phone-country-result.png')});
  await country.click();
  await expect(page.getByText('Local numbers use +44. For another country, include + and the country code.')).toBeVisible();
  await page.getByRole('textbox',{name:'Phone number',exact:true}).fill('020 7946 0958');
  const started=page.waitForRequest(req=>new URL(req.url()).pathname==='/auth/phone/start');
  await page.getByRole('button',{name:'Send code',exact:true}).click();
  expect((await started).postDataJSON()).toEqual({phone_number:'+442079460958',delivery_method:'sms'});
  const verification=page.getByRole('textbox',{name:'Verification code',exact:true});
  await expect(verification).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('phone-code.png')});
  expect(regionRequests).toEqual([]);
});

test('verified-account Google linking requires confirmation, ignores closed callbacks, and links the current account',async({page,request},info)=>{
  const user=await createUser(request,'Verified auth fixture');user.linked=[{kind:'email'}];await seedAccounts(page,[user]);await verifiedSignInFixtures(page,[user]);
  await page.route('**/auth/config',route=>route.fulfill({json:{
    google_client_id:'fixture-google-client',oauth_providers:['discord','apple','github'],email_login_enabled:true,phone_login_enabled:true,
  }}));
  const requests:{caller:string|undefined;body:any}[]=[];page.on('request',request=>{if(new URL(request.url()).pathname==='/auth/google')requests.push({caller:request.headers()['x-user-id'],body:request.postDataJSON()});});
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));await selectDrawerItem(page,'account');
  const confirmation=await openLinkConfirmation(page);
  await confirmation.getByRole('button',{name:'Cancel',exact:true}).click();expect(requests).toHaveLength(0);
  expect(await page.evaluate(()=>(window as any).__testGoogle.callbacks.length)).toBe(0);
  await openLinkConfirmation(page);
  await confirmation.getByRole('button',{name:'Confirm link',exact:true}).click();
  await expect(page.getByRole('button',{name:'Play as guest',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Continue as guest',exact:true})).toHaveCount(0);
  const panel=page.getByTestId('login-method-panel');
  await expect(panel.getByRole('button')).toHaveText(['Test Google sign-in','Continue with Apple','Email','More options']);
  await panel.getByRole('button',{name:'More options'}).click();
  await expect(panel.getByRole('button')).toHaveText([
    'Test Google sign-in','Continue with Apple','Email','More options','Continue with GitHub','Continue with Discord','Phone number',
  ]);
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.evaluate(id=>(window as any).__testGoogle.callbacks[0]({credential:id}),user.id);
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));expect(requests).toHaveLength(0);
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(user.display_name));
  await selectDrawerItem(page,'account');
  await expect(page.getByRole('button',{name:'Test Google sign-in',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Link a verified login',exact:true})).toHaveCount(0);
  await openLinkConfirmation(page);
  await confirmation.getByRole('button',{name:'Confirm link',exact:true}).click();
  await expect(panel.getByRole('button',{name:'Test Google sign-in'})).toBeVisible();
  await page.getByTestId('account-logins-toggle').click();
  await expect(panel).toHaveCount(0);
  await expandLogins(page);
  await expect(panel).toHaveCount(0);
  await page.evaluate(id=>(window as any).__testGoogle.callbacks.at(-1)({credential:id}),user.id);
  await openLinkConfirmation(page);
  await confirmation.getByRole('button',{name:'Confirm link',exact:true}).click();
  await page.evaluate(id=>{(window as any).__testGoogle.token=id;},user.id);
  await showLinkMethod(page,'Phone number');
  const back=page.getByRole('button',{name:'Try a different login method',exact:true});
  await back.click();
  await showLinkMethod(page,'Email');
  await back.click();
  await expect(page.getByRole('button',{name:'Continue with: Google',exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Test Google sign-in',exact:true}).click()
    .then(()=>expect(page.getByText('Google login verified and linked.')).toBeVisible());
  await expect(page.getByRole('button',{name:'Test Google sign-in',exact:true})).toHaveCount(0);
  expect(requests).toEqual([{caller:user.id,body:{id_token:user.id}}]);
  await expect(page.getByText('Google (1)',{exact:true})).toBeVisible();
  await expect(page.getByText('Email (1)',{exact:true})).toBeVisible();
  await showFully(page.getByText('player@google.example',{exact:true}));
  await expect(page.getByText('Google login verified and linked.',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('google-login-linked.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(user.display_name));
  await selectDrawerItem(page,'account');
  await expect(page.getByRole('heading',{name:user.display_name,exact:true})).toBeVisible();
});

test('linked logins omit unused providers and unlink only the selected identity',async({page,request},info)=>{
  const user=await createUser(request,'OAuth linked logins fixture');
  user.linked=[{kind:'google',identifier:'one',google_email:'one@example.test'},{kind:'google',identifier:'two',google_email:'two@example.test'},{kind:'github',identifier:'github-fixture'},{kind:'microsoft',identifier:'microsoft-fixture'}];
  const removed:any[]=[];
  await page.route('**/auth/unlink',route=>{
    const body=route.request().postDataJSON();
    removed.push(body);
    user.linked=user.linked.filter((login:any)=>login.identifier!==body.identifier);
    return route.fulfill({json:{...user,user_id:user.id,linked_accounts:user.linked,is_verified:true}});
  });
  await seedAccounts(page,[user]);
  await verifiedSignInFixtures(page,[user]);
  await page.route('**/auth/config',route=>route.fulfill({json:{oauth_providers:['github','discord']}}));
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  const toggle=page.getByTestId('account-profile-card').getByRole('button',{name:/^Verified account .*Linked logins$/});
  await expect(toggle).toHaveAttribute('aria-expanded','false');
  const add=page.getByRole('button',{name:'Link a verified login',exact:true});
  await expect(add).toHaveCount(0);
  await expect(page.getByText('one@example.test',{exact:true})).toHaveCount(0);
  const drawer=await expandLogins(page);
  await expect(drawer.getByRole('heading',{name:'Linked logins',exact:true})).toBeVisible();
  await expect(drawer.getByRole('button').last()).toHaveAccessibleName('Link a verified login');
  await expect(add).toHaveCount(1);
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded','false');
  await expect(drawer).toHaveCount(0);
  await expect(add).toHaveCount(0);
  await expandLogins(page);
  await expect(page.getByText(/^(Email|Phone number|Discord) \(0\)$/)).toHaveCount(0);
  for(const label of ['Google (2)','GitHub (1)','Microsoft (1)']){
    await expect(page.getByText(label,{exact:true})).toBeVisible();
  }
  await expect(page.getByText('github-fixture',{exact:true})).toBeVisible();
  await expect(page.getByText('microsoft-fixture',{exact:true})).toBeVisible();
  const remove=page.getByRole('button',{name:'Unlink Google · two@example.test'});
  await remove.evaluate(node=>node.scrollIntoView({block:'center'}));
  await expect(remove).toBeInViewport({ratio:1});
  await remove.click();
  await expect(page.getByRole('dialog')).toContainText('create a new account');
  await expect(page.getByRole('dialog')).toContainText('Link a verified login');
  const relinkHelp=page.getByText('To link it back, choose “Link a verified login” below and verify it again.',{exact:true});
  await expect(relinkHelp).toHaveCount(0);
  const confirm=page.getByRole('button',{name:'Unlink login',exact:true});
  await page.getByRole('button',{name:'Cancel',exact:true}).click().then(async()=>{
    // The closing dialog restores focus and can undo an earlier scroll.
    await confirm.waitFor({state:'detached'});
    await showFully(remove);
  });
  await expect(page.getByText('Google (2)',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('microsoft-fixture',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('unlink-cancelled.png')});
  expect(removed).toEqual([]);
  // Adding a replacement must leave the selected login attached and ask before linking.
  await remove.click();
  await expect(confirm).toBeVisible();
  const linkConfirmation=await clickLinkLogin(page);
  await expect(confirm).toHaveCount(0);
  await linkConfirmation.getByRole('button',{name:'Cancel',exact:true}).click()
    .then(()=>linkConfirmation.waitFor({state:'detached'}));
  // Keep the return to the link action distinct from the later unlink success.
  await expect(add).toBeInViewport({ratio:1});
  await expect(page.getByText('microsoft-fixture',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('replacement-link-cancelled.png')});
  await showFully(remove);
  expect(removed).toEqual([]);
  await remove.click().then(()=>showFully(confirm));
  await expect(page.getByRole('dialog')).toContainText('two@example.test');
  await page.screenshot({path:info.outputPath('unlink-after-cancel.png')});
  await confirm.click().then(async()=>{
    const success=page.getByText('Login unlinked.',{exact:true});
    await success.waitFor();
    await showFully(success);
  });
  await expect(page.getByText('Google (1)',{exact:true})).toBeVisible();
  await expect(relinkHelp).toBeVisible();
  await expect(page.getByRole('button',{name:'Link a verified login',exact:true})).toBeEnabled();
  expect(removed).toEqual([{kind:'google',identifier:'two'}]);
  const remaining=page.getByText('one@example.test',{exact:true});
  await remaining.scrollIntoViewIfNeeded();
  await expect(remaining).toBeVisible();
  await expect(remaining).toBeInViewport({ratio:1});
  await expect(remove).toHaveCount(0);
  // The success message can leave the last provider below the scroll fold.
  await page.screenshot({path:info.outputPath('unlink-success.png')});
  await showFully(page.getByText('microsoft-fixture',{exact:true}));
  await expect(page.getByText('github-fixture',{exact:true})).toBeInViewport({ratio:1});
  await expect(remaining).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('unlink-remaining-logins.png')});
});

test('verified link asks before merging and lets the player stay or switch without merging',async({page,request},info)=>{
  const alice=await createUser(request,'Current account fixture'),bob=await createUser(request,'Second account fixture');
  alice.linked=[{kind:'email',identifier:'current@example.test'}];
  bob.linked=[{kind:'google',identifier:'other'}];
  // The switch should show the balance offered in the merge dialog.
  // This fixture already collected all daily login grants.
  bob.token_balance=17;
  bob.free_tokens_granted=100;
  const profile=await (await request.get(`/users/${bob.id}`)).json();
  await page.route(`**/users/${bob.id}`,route=>route.fulfill({json:{
    ...profile,token_balance:bob.token_balance,free_tokens_granted:bob.free_tokens_granted,is_verified:true,
  }}));
  await seedAccounts(page,[alice]);await verifiedSignInFixtures(page,[alice,bob]);
  const actions:string[]=[];
  await page.route('**/auth/google',route=>route.fulfill({json:{merge_ticket:'decision',display_name:bob.display_name,token_balance:bob.token_balance}}));
  await page.route('**/auth/link/resolve',route=>{
    const {action}=route.request().postDataJSON();
    actions.push(action);
    return route.fulfill({contentType:'application/json',body:JSON.stringify(action==='keep'?null:{...bob,user_id:bob.id,linked_accounts:bob.linked})});
  });
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await page.evaluate(()=>(window as any).__testGoogle.token='other');
  const accountDialog=page.getByRole('dialog',{name:'Account menu',exact:true});
  for(const [index,label] of ['Stay on current account','Sign out and switch accounts'].entries()){
    await selectDrawerItem(page,'account');
    const confirmation=await openLinkConfirmation(page);
    await confirmation.getByRole('button',{name:'Confirm link',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'Merge these accounts?'});
    await page.getByRole('button',{name:'Test Google sign-in',exact:true}).click()
      .then(()=>expect(dialog.getByRole('button',{name:label})).toBeInViewport({ratio:1}));
    await expect(dialog).toContainText('cannot be undone');
    await expect(dialog).toContainText(bob.display_name);
    await expect(dialog.getByText('17 tokens',{exact:true})).toBeInViewport({ratio:1});
    await expect(dialog.getByRole('button',{name:'Merge accounts permanently'})).toBeVisible();
    expect(actions).toHaveLength(index);
    expect(await page.evaluate(()=>localStorage.getItem('game-platform.current-account.v1'))).toBe(alice.id);
    await dialog.getByRole('button',{name:label}).click().then(async()=>{
      if(label==='Sign out and switch accounts'){
        // saveLogin publishes the account before the menu closes and Games reloads.
        // Capture the switched account only after its catalog has painted.
        await expect(accountDialog).toBeHidden()
          .then(()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(bob.display_name))
          .then(()=>expect(page.getByTestId('daily-seed-card')).toBeVisible())
          .then(()=>waitForAccountCatalog(page));
      }
    });
    await expect(dialog).toHaveCount(0);
    await expect.poll(()=>actions.length).toBe(index+1);
  }
  expect(actions).toEqual(['keep','switch']);
  await expect.poll(()=>page.evaluate(()=>localStorage.getItem('game-platform.current-account.v1'))).toBe(bob.id);
  await selectDrawerItem(page,'account');
  const switched=accountDialog.getByRole('heading',{name:bob.display_name,exact:true});
  await showFully(switched);
  await expect(accountDialog.getByRole('button',{name:/^Verified account · 17 tokens ·/})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('switched-account-balance.png')});
  await expect(page.getByRole('heading',{name:alice.display_name,exact:true})).toHaveCount(0);
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('game-platform.accounts.v1')!).map((user:any)=>user.id))).toEqual([bob.id]);
});

test('the phone-width Account menu shows native language names and lets players select them',async({page,request},info)=>{
  await page.setViewportSize({width:390,height:844});
  const user=await createUser(request,'Language picker fixture');
  await seedAccounts(page,[user]);
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  const dialog=page.getByRole('dialog',{name:'Account menu',exact:true});
  const selector=dialog.getByTestId('login-language');
  await expect(selector).toHaveAttribute('aria-expanded','false');
  await expect(selector).toHaveAccessibleName('Language: English');
  await selector.click();
  for(const [name,script] of [['Chinese','中文'],['Hindi','हिन्दी'],['Arabic','العربية']]){
    const option=dialog.getByRole('button',{name:new RegExp(`^Language: ${name} · ${script}`)});
    await expect(option).toContainText(script);
    await expect(option).toBeInViewport({ratio:1});
  }
  // The dialog name is translated before the language preference finishes saving.
  const translated=page.getByRole('dialog').getByTestId('login-language');
  await dialog.getByRole('button',{name:/^Language: Chinese · 中文/}).click()
    .then(()=>expect(page.locator('html')).toHaveAttribute('lang','zh'))
    .then(()=>expect(translated).toBeEnabled());
  await expect(translated).toHaveAttribute('aria-expanded','false');
  await expect(translated).toContainText('中文');
  await expect(translated.getByTestId('loading-spinner')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('account-language-zh.png')});
});

test('switching saved accounts requires logout and explicit signed-out state survives reload',async({page,request},info)=>{
  const alice=await createUser(request,'Logout Alice fixture'),bob=await createUser(request,'Saved Bob fixture');
  await seedAccounts(page,[alice,bob]);await verifiedSignInFixtures(page,[alice,bob]);await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  await expect(page.getByRole('button',{name:`Sign in as ${bob.display_name}`,exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Log out',exact:true}).click();
  await expect(page.getByRole('dialog',{name:'Log in',exact:true})).toBeVisible();
  await page.reload();await expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:`Sign in as ${bob.display_name}`,exact:true})).toBeVisible();
  expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('game-platform.accounts.v1')!).map((item:any)=>item.id))).toEqual([bob.id]);
  expect(await page.evaluate(()=>localStorage.getItem('game-platform.current-account.v1'))).toBe('visitor');
  await page.screenshot({path:info.outputPath('signed-out-after-reload.png')});
  await page.getByRole('button',{name:`Sign in as ${bob.display_name}`,exact:true}).click().then(()=>waitForAccountCatalog(page));
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(bob.display_name));
  await selectDrawerItem(page,'account');await expect(page.getByRole('heading',{name:bob.display_name,exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:`Sign in as ${alice.display_name}`,exact:true})).toHaveCount(0);
});

test('app login confirms the selected account and leaves a direct return link', async ({page, request}, info) => {
  const verifier = randomBytes(32).toString('hex');
  const challenge = createHash('sha256').update(verifier).digest('hex');
  const started = await request.post('/auth/app-sessions?browser_only=1', {data: {challenge}});
  expect(started.status()).toBe(201);
  const {session_id: session, login_url: loginUrl} = await started.json();
  expect(new URL(loginUrl).pathname).toBe('/auth/app-login');
  const user = await createUser(request, 'App login fixture');
  await verifiedSignInFixtures(page, [user]);
  let confirmations = 0;
  page.on('request', req => {
    if (new URL(req.url()).pathname === `/auth/app-sessions/${session}/complete`) confirmations++;
  });

  const login = new URL(loginUrl);
  login.hash += '&invite=app-login-match-invite';
  const google = page.getByRole('button', {name: 'Test Google sign-in', exact: true});
  await page.goto(login.pathname + login.hash).then(() => expect(google).toBeInViewport({ratio:1}));
  await page.screenshot({path:info.outputPath('app-login-options.png')});
  await page.evaluate(id => { (window as any).__testGoogle.token = id; }, user.id);
  const signup = page.waitForRequest(req => req.method()==='POST' && new URL(req.url()).pathname==='/auth/google');
  await google.click().then(()=>waitForAccountCatalog(page));
  expect((await signup).postDataJSON().invite_token).toBe('app-login-match-invite');
  const confirm = page.getByRole('button', {name: `Continue as ${user.display_name}`, exact: true});
  await expect(confirm).toBeVisible();
  await expect(confirm).toBeInViewport({ratio:1});
  await expect(page.getByTestId('daily-seed-play')).toBeVisible();
  await expect(page.getByText('Loading games…',{exact:true})).toHaveCount(0);
  expect(confirmations).toBe(0);
  await page.screenshot({path:info.outputPath('app-login-confirm-account.png')});

  const link = page.getByRole('link', {name: 'Open BuildPlay', exact: true});
  // Finish the confirmation before the gallery records the click.
  await confirm.click().then(() => expect(link).toBeVisible());
  await expect(confirm).toHaveCount(0);
  await expect(link).toBeInViewport({ratio:1});
  await expect(link).not.toHaveAttribute('target', '_blank');
  expect(confirmations).toBe(1);
  await page.screenshot({path:info.outputPath('app-login-return-link.png')});
  const callback = new URL((await link.getAttribute('href'))!);
  expect(callback.protocol).toBe('buildplay:');
  expect(callback.hostname).toBe('auth');
  expect(callback.searchParams.get('session')).toBe(session);
  const exchanged = await request.post(`/auth/app-sessions/${session}/exchange`, {
    data: {verifier, code: callback.searchParams.get('code')},
  });
  expect(exchanged.ok()).toBe(true);
  expect((await exchanged.json()).user_id).toBe(user.id);
});

test('app login keeps the selected account available after a failed return link',async({page,request},info)=>{
  const user=await createUserWithFixedAvatar(request,'Camille Martin');
  await seedAccounts(page,[user]);
  await verifiedSignInFixtures(page,[user]);
  const session='s'.repeat(48);
  const callback=`buildplay://auth?session=${session}&code=${'c'.repeat(48)}`;
  let attempts=0;
  await page.route(`**/auth/app-sessions/${session}/complete`,route=>
    route.fulfill({json:{callback_url:++attempts===1?'':callback}}));
  await page.goto(`/auth/app-login#app-login=${session}`).then(()=>waitForAccountCatalog(page));
  const confirm=page.getByRole('button',{name:`Continue as ${user.display_name}`,exact:true});
  const link=page.getByRole('link',{name:'Open BuildPlay',exact:true});
  const error=page.getByText('The sign-in service returned an invalid URL.',{exact:true});
  await confirm.click().then(()=>expect(error).toBeVisible());
  await expect(link).toHaveCount(0);
  await expect(confirm).toBeEnabled();
  await expect(error).toBeInViewport({ratio:1});
  await expect(confirm).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('app-return-link-error.png')});
  await confirm.click().then(()=>expect(link).toHaveAttribute('href',callback));
  await expect(link).toBeInViewport({ratio:1});
  await expect(error).toHaveCount(0);
  await expect(confirm).toHaveCount(0);
  expect(attempts).toBe(2);
  await page.screenshot({path:info.outputPath('app-return-link-restored.png')});
});

test('linking Google survives reload when translation downloads fill browser storage',async({page,request},info)=>{
  const guest=await createUser(request,'Browser quota guest');
  await seedAccounts(page,[guest]);
  await verifiedSignInFixtures(page,[guest]);
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  const confirmation=await openLinkConfirmation(page);
  await confirmation.getByRole('button',{name:'Confirm link',exact:true}).click();
  await page.evaluate(id=>{
    const cache='game-platform.i18n-bundle.v1:de';
    localStorage.setItem(cache,JSON.stringify({download:'x'.repeat(4096)}));
    const write=Storage.prototype.setItem;
    Storage.prototype.setItem=function(key,value){
      if(this===localStorage&&key==='game-platform.accounts.v1'&&localStorage.getItem(cache)&&value.length>(this.getItem(key)?.length??0)){
        throw new DOMException('Storage quota exceeded','QuotaExceededError');
      }
      write.call(this,key,value);
    };
    (window as any).__testGoogle.token=id;
  },guest.id);
  await page.getByRole('button',{name:'Test Google sign-in',exact:true}).click()
    .then(()=>expect(page.getByText('Google login verified and linked.')).toBeVisible());
  await expect.poll(()=>page.evaluate(()=>{
    const accounts=JSON.parse(localStorage.getItem('game-platform.accounts.v1')!);
    return accounts.some((account:any)=>account.linked?.some((login:any)=>login.kind==='google'));
  })).toBe(true);
  await page.reload().then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  await expect(page.getByTestId('account-logins-toggle').getByText('Verified account',{exact:true})).toBeVisible();
  await expandLogins(page);
  await showFully(page.getByText('player@google.example',{exact:true}));
  await page.screenshot({path:info.outputPath('google-link-restored-after-quota-recovery.png')});
});

test('GitHub linking completes in a fresh tab with the original account',async({page,request,baseURL})=>{
  const user=await createUser(request,'GitHub link fixture');
  user.linked=[{kind:'google',identifier:'original'}];
  await seedAccounts(page,[user]);
  await verifiedSignInFixtures(page,[user]);
  await page.route('**/auth/config',route=>route.fulfill({json:{oauth_providers:['github']}}));
  await page.route('**/auth/oauth/github/link',async route=>{
    expect(route.request().headers()['x-user-id']).toBe(user.id);
    await route.fulfill({json:{url:new URL('/fixture-provider?state=fixture-state',baseURL).href}});
  });
  await page.route('**/fixture-provider?state=fixture-state',route=>route.fulfill({contentType:'text/html',body:'Provider approval'}));
  const callbackTab=await page.context().newPage();
  await verifiedSignInFixtures(callbackTab,[user]);
  await callbackTab.route('**/auth/oauth/github/link/complete',async route=>{
    expect(route.request().headers()['x-user-id']).toBe(user.id);
    expect(route.request().postDataJSON()).toEqual({ticket:'verified-proof'});
    user.linked.push({kind:'github',identifier:'fixture-github'});
    await route.fulfill({json:{...user,user_id:user.id,linked_accounts:user.linked}});
  });
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  const confirmation=await openLinkConfirmation(page);
  await confirmation.getByRole('button',{name:'Confirm link',exact:true}).click();
  await expect(page.getByText('Or continue with',{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'More options',exact:true}).click();
  await page.getByRole('button',{name:'Continue with GitHub',exact:true}).click();
  await expect(page).toHaveURL(/fixture-provider/);
  const challenge=callbackTab.getByTestId('daily-seed-card');
  await callbackTab.goto('/portal#link-oauth=github&ticket=verified-proof').then(async()=>{
    await callbackTab.getByRole('dialog',{name:'Account menu',exact:true}).waitFor();
    await challenge.locator('img').first().evaluate((image:HTMLImageElement)=>image.decode());
  });
  const picker=callbackTab.getByTestId('avatar-picker');
  await callbackTab.getByTestId('account-avatar-button').click().then(()=>expectPickerPictures(callbackTab));
  await expect(picker.getByRole('button').first()).toBeVisible();
  await expect(picker.getByText('Account changed',{exact:true})).toHaveCount(0);
  await expandLogins(callbackTab);
  const github=callbackTab.getByText('GitHub (1)',{exact:true});
  await github.scrollIntoViewIfNeeded();
  await expect(github).toBeInViewport({ratio:1});
  await expect(callbackTab.getByText('Google (1)',{exact:true})).toBeInViewport({ratio:1});
  await expect(callbackTab.getByRole('heading',{name:user.display_name,exact:true})).toBeVisible();
  await expect(callbackTab).toHaveURL(/\/portal$/);
  await expect(challenge.getByTestId('daily-seed-play')).toBeVisible();
  await expect(callbackTab.getByText('Account changed',{exact:true})).toHaveCount(0);
  await page.close();
  await showFully(picker);
  await callbackTab.screenshot({path:test.info().outputPath('github-linked-pictures.png')});
});

test('an emailed account link returns to the requesting player',async({page,request},info)=>{
  const user=await createUserWithFixedAvatar(request,'Email link fixture');
  user.linked=[{kind:'discord',identifier:'original'}];
  await seedAccounts(page,[user]);
  await verifiedSignInFixtures(page,[user]);
  await page.route('**/auth/email/magic/start',async route=>{
    expect(route.request().headers()['x-user-id']).toBe(user.id);
    await route.fulfill({json:{expires_in_seconds:900}});
  });
  await page.route('**/auth/email/magic/consume?link=true',async route=>{
    expect(route.request().headers()['x-user-id']).toBe(user.id);
    expect(route.request().postDataJSON()).toEqual({token:'email-proof'});
    user.linked.push({kind:'email',identifier:'linked@example.test'});
    await route.fulfill({json:{...user,user_id:user.id,linked_accounts:user.linked}});
  });
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  const confirmation=await openLinkConfirmation(page);
  await confirmation.getByRole('button',{name:'Confirm link',exact:true}).click();
  await showLinkMethod(page,'Email');
  const magic=page.getByRole('button',{name:'Email me a sign-in link',exact:true});
  await page.getByRole('textbox',{name:'Email',exact:true}).fill('linked@example.test').then(()=>showFully(magic));
  await magic.click().then(()=>showFully(page.getByText(/Check your email for your sign-in link/)));
  await page.goto('about:blank');
  const profile=page.getByTestId('account-profile-card');
  const email=page.getByText('linked@example.test',{exact:true});
  await page.goto('/portal#link-email=email-proof').then(async()=>{
    await expandLogins(page);
    await email.waitFor();
    await profile.evaluate(node=>node.scrollIntoView({block:'start',behavior:'instant'}));
  });
  await expect(email).toBeInViewport({ratio:1});
  await expect(page.getByText('Email (1)',{exact:true})).toBeVisible();
  await expect(page.getByText('Email (1)',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Discord (1)',{exact:true})).toBeVisible();
  await expect(page.getByText('Discord (1)',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByRole('heading',{name:user.display_name,exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('email-link-returned-account.png')});
});

async function expectNoGoogleLogin(page:Page) {
  await expect(page.getByRole('link',{name:/Google/})).toHaveCount(0);
  await expect(page.getByRole('button',{name:/Google/})).toHaveCount(0);
  await expect(page.locator('script[src*="accounts.google.com/gsi/"],iframe[src*="accounts.google.com"]')).toHaveCount(0);
}

for (const [host,agent] of [
  ['WKWebView','Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148'],
  ['Android','Mozilla/5.0 (Linux; Android 15; Pixel; wv) AppleWebKit/537.36 Version/4.0 Chrome/130 Mobile Safari/537.36'],
  ['Dot','Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1 Dot/1.0'],
]) {
  test('iOS webview and Android skip Google and keep alternate sign-in in '+host,async ({page},info)=>{
    await page.setViewportSize({width:390,height:700});
    await page.addInitScript(ua=>Object.defineProperty(navigator,'userAgent',{value:ua}),agent);
    let downloads=0;
    await page.route('https://accounts.google.com/gsi/client**',route=>{downloads++;return route.abort();});
    await page.route(googleButtonFont,route=>{downloads++;return route.abort();});
    await page.route('**/auth/config',route=>route.fulfill({json:{google_client_id:'fixture',email_login_enabled:true,
      phone_login_enabled:true,oauth_providers:['apple','github']}}));
    const apple=page.getByRole('button',{name:'Continue with Apple'});
    await page.goto('/portal').then(()=>apple.locator('img').evaluate((image:HTMLImageElement)=>image.decode()));
    const email=page.getByRole('button',{name:'Continue with: Email'});
    await expect(email).toBeInViewport({ratio:1});
    await expect(apple).toBeInViewport({ratio:1});
    await expect(page.getByRole('button',{name:'Play as guest'})).toBeVisible();
    await expectNoGoogleLogin(page);
    await expect(page.getByRole('link',{name:'Open in Safari'})).toHaveCount(host==='Android'?0:1);
    await expect(page.getByRole('button',{name:'Copy link'})).toHaveCount(host==='Android'?0:1);
    await info.attach('Embedded browser login '+host,{body:await page.screenshot(),contentType:'image/png'});
    await page.getByRole('button',{name:'More options'}).click();
    await expect(page.getByRole('button',{name:'Continue with: Phone number'})).toBeVisible();
    await expectNoGoogleLogin(page);
    await email.click();
    await expect(page.getByRole('textbox',{name:'Email',exact:true})).toBeVisible();
    expect(downloads).toBe(0);
  });
}

test('iOS webview with Safari identification keeps one Google control alongside Safari recovery with More options', async ({page}, info) => {
  await verifiedSignInFixtures(page, []);
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'userAgent', {value:'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1'});
  });
  const google = page.getByRole('button', {name:'Test Google sign-in'});
  await page.goto('/portal').then(()=>google.waitFor());
  await expect(google).toBeInViewport({ratio:1});
  const more=page.getByRole('button', {name:'More options'});
  const phone=page.getByRole('button',{name:'Continue with: Phone number',exact:true});
  await expect(more).toBeInViewport({ratio:1});
  await expect(phone).toHaveCount(0);
  await page.screenshot({path:info.outputPath('safari-exclusive-google.png')});
  await more.click();
  await expect(phone).toBeInViewport({ratio:1});
  await expect(google).toBeInViewport({ratio:1});
  await expect(google).toHaveCount(1);
  await expect(page.getByRole('link',{name:/Google/})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Copy link'})).toBeVisible();
  await page.screenshot({path:info.outputPath('safari-exclusive-google-expanded.png')});
});

test('iOS webview keeps Google hidden when login methods recover on refresh', async ({page},info) => {
  await verifiedSignInFixtures(page, []);
  await page.setViewportSize({width:375, height:580});
  await page.addInitScript(() => {
    Object.defineProperty(navigator,'userAgent',{value:'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1 Dot/1.0'});
  });
  let recovered = false;
  let release!:()=>void;
  const pending=new Promise<void>(resolve=>{release=resolve;});
  await page.route('**/auth/config',async route=>{
    if(recovered)return route.fallback();
    await pending;
    await route.fulfill({status:204});
  });
  const retry=page.getByRole('button',{name:'Retry',exact:true});
  // Record the pending provider list separately from the empty response.
  const loading=page.getByRole('dialog',{name:'Log in',exact:true}).getByTestId('loading-spinner');
  try{
    await page.goto('/portal#games').then(()=>expect(loading).toBeInViewport({ratio:1}));
    await page.screenshot({path:info.outputPath('login-methods-pending.png')});
  }finally{release();}
  await expect(retry).toBeVisible();
  await expect(retry).toBeInViewport({ratio:1});
  await expectNoGoogleLogin(page);
  await info.attach('No login config',{body:await page.screenshot(),contentType:'image/png'});
  recovered = true;
  await expect(page.getByRole('button',{name:'Continue with: Email'})).toBeVisible({timeout:12000});
  await expectNoGoogleLogin(page);
  expect(await page.evaluate(()=>(window as any).__testGoogle.callbacks.length)).toBe(0);
  await info.attach('Recovered login',{body:await page.screenshot(),contentType:'image/png'});
});

async function missingLoginMethods(page:Page,manual:boolean) {
  if (manual) await page.clock.install();
  let recovering = false;
  await page.route('**/auth/config', async route => {
    // A refresh can already be in flight when the clock stops. It must
    // still see the empty response until the actual Retry click.
    const ready = recovering && (!manual || await page.evaluate(()=>Boolean((window as any).__loginRetryClicked)));
    return ready ? route.fallback() : route.fulfill({status:204});
  });
  const retry = page.getByRole('button',{name:'Retry',exact:true});
  async function recover() {
    if (!manual) {
      recovering = true;
      return;
    }
    await page.clock.pauseAt(new Date(Date.now()+1000));
    await retry.evaluate(button=>button.addEventListener('click',()=>{
      (window as any).__loginRetryClicked = true;
    },{capture:true,once:true}));
    recovering = true;
    // Require a successful request before the next poll can run.
    await Promise.all([
      page.waitForResponse(response=>new URL(response.url()).pathname==='/auth/config' && response.status()===200),
      retry.click(),
    ]).finally(()=>page.clock.resume());
  }
  return {retry,recover};
}

test('an empty provider response allows an explicit retry without reloading the page', async ({page},info) => {
  await verifiedSignInFixtures(page, []);
  const {retry,recover} = await missingLoginMethods(page,true);
  await page.goto('/portal').then(()=>retry.waitFor({state:'visible'}));
  await expect(retry).toBeVisible();
  await page.screenshot({path:info.outputPath('login-methods-unavailable.png')});
  await recover();
  await expect(page.getByRole('button',{name:'Test Google sign-in'})).toBeVisible();
  await expect(retry).toHaveCount(0);
  await page.screenshot({path:info.outputPath('login-methods-recovered.png')});
});

test('iOS webview can copy a safe destination when Safari and clipboard access are blocked', async ({page},info) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator,'userAgent',{value:'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1 Dot/1.0'});
    Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{throw new Error('Clipboard blocked');}}});
    document.addEventListener('click',event=>{
      if ((event.target as HTMLElement).closest('a[href]')) event.preventDefault();
    });
  });
  await page.route('**/auth/config',route=>route.fulfill({status:204}));
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  const retry=login.getByRole('button',{name:'Retry',exact:true});
  await page.goto('/portal?return_to=https%3A%2F%2Fexample.test&account_token=fixture')
    .then(()=>expect(retry).toBeVisible());
  const destination=new URL('/portal',page.url()).href;
  const launch=login.getByRole('link',{name:'Open in Safari'});
  await expect(launch).toHaveAttribute('href',destination.startsWith('https:')?'x-safari-'+destination:destination);
  const copy=login.getByRole('button',{name:'Copy link'});
  await expect(launch).toBeInViewport({ratio:1});
  await expect(copy).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('safari-recovery-options.png')});
  await launch.click();
  const link=login.getByRole('textbox',{name:'Page link'});
  await copy.click().then(()=>expect(link).toHaveValue(destination));
  await expect(link).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('safari-manual-copy.png')});
});

for (const manual of [true,false]) test(`iOS webview with Safari identification recovers in place on ${manual?'retry':'background refresh'}`, async ({page},info) => {
  await verifiedSignInFixtures(page, []);
  await page.setViewportSize({width:375,height:550});
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'userAgent', {value:'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1'});
  });
  const {retry,recover} = await missingLoginMethods(page,manual);
  await page.goto('/portal').then(()=>retry.waitFor({state:'visible'}));
  await expect(retry).toBeInViewport({ratio:1});
  await expect(page.getByRole('link',{name:/Google/})).toHaveCount(0);
  await expect(page.getByTestId('portal-dialog-scroll').getByRole('button',{name:'Retry'})).toHaveCount(0);
  await expect(page.getByRole('link',{name:'Open in Safari'})).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Copy link'})).toBeInViewport({ratio:1});
  await info.attach('Missing methods retry', {body:await page.screenshot(),contentType:'image/png'});
  await recover();
  await expect(page.getByRole('button',{name:'Test Google sign-in'})).toBeVisible({timeout:12000});
  await expect(retry).toHaveCount(0);
  await page.screenshot({path:info.outputPath('login-methods-recovered.png')});
});

const promotionPath = '/tournament/tic-tac-toe?utm_source=facebook&utm_medium=social&utm_campaign=tournament_promotion&facebook_group=Board+Games';

test('iOS webview shows promoted login on a narrow screen through storage quota and matched 204s', async ({page,request},info) => {
  const shell = await request.get('/portal');
  await page.route(url => url.pathname === '/tournament/tic-tac-toe',route => route.fulfill({response:shell}));
  await page.setViewportSize({width:320,height:480});
  await verifiedSignInFixtures(page, []);
  await page.addInitScript(()=>{
    Object.defineProperty(navigator,'userAgent',{value:'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Version/18.1 Mobile/15E148 Safari/604.1'});
    const set=Storage.prototype.setItem;
    Storage.prototype.setItem=function(key,value){
      if(this===localStorage && key.startsWith('buildplay.shared.v1.')){
        (window as any).quotaHit=true;
        throw new DOMException('Storage quota exceeded','QuotaExceededError');
      }
      set.call(this,key,value);
    };
  });
  const version='c'.repeat(32);
  let matched=0;
  await page.route('**/auth/config',route=>{
    const headers={'X-BuildPlay-Version':version};
    if(route.request().headers()['x-buildplay-version']===version){
      matched++;
      return route.fulfill({status:204,headers});
    }
    return route.fulfill({headers,json:{google_client_id:'fixture',email_login_enabled:true,oauth_providers:['apple','github']}});
  });
  const check=page.waitForRequest(req=>new URL(req.url()).pathname==='/portal-entry.json');
  await page.goto(promotionPath).then(()=>page.getByRole('button',{name:'Test Google sign-in'}).waitFor({state:'visible'}));
  const received=await check;
  expect(new URL(received.url()).search).toMatch(/^\?loginBuild=[a-f0-9]{32}$/);
  expect(received.headers().referer).toBeUndefined();
  expect(received.headers().cookie).toBeUndefined();
  const login=page.getByTestId('web-login-page');
  const actions=login.getByTestId('login-actions');
  const google=actions.getByRole('button',{name:'Test Google sign-in'});
  const email=actions.getByRole('button',{name:'Continue with: Email'});
  await expect(login.getByRole('heading',{name:'Log in'})).toBeInViewport({ratio:1});
  await expect(login.getByTestId('bug-report-button')).toBeInViewport({ratio:1});
  await expect(google).toBeInViewport({ratio:1});
  await expect(email).toBeInViewport({ratio:1});
  await expect(actions.getByRole('button',{name:'Continue with Apple'})).toBeInViewport({ratio:1});
  await expect(actions.getByRole('button').first()).toHaveAccessibleName('Language: English');
  await expect(page.getByTestId('portal-dialog-scroll')).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Play as guest'})).toHaveCount(0);
  await expect.poll(()=>page.evaluate(()=>Boolean((window as any).quotaHit))).toBe(true);
  await expect.poll(()=>matched,{timeout:18000}).toBeGreaterThan(0);
  await expect(google).toBeInViewport({ratio:1});
  await expect(login.getByRole('link',{name:/Google/})).toHaveCount(0);
  await info.attach('Narrow promotion login',{body:await page.screenshot(),contentType:'image/png'});
  const rules=login.getByRole('button',{name:'Community rules',exact:true});
  await showFully(rules);
  await expect(rules).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('narrow-promotion-policies.png')});
  await showFully(email);
  await email.click();
  await expect(page.getByRole('textbox',{name:'Email',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Try a different login method'}).click();
  await expect(google).toBeInViewport({ratio:1});
});

test('iOS webview promoted login always has a recovery action with unavailable methods',async ({page,request},info)=>{
  const shell=await request.get('/portal');
  await page.route(url=>url.pathname==='/tournament/tic-tac-toe',route=>route.fulfill({response:shell}));
  await page.setViewportSize({width:320,height:480});
  await page.addInitScript(()=>{
    Object.defineProperty(navigator,'userAgent',{value:'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Version/18.1 Mobile/15E148 Safari/604.1'});
  });
  let state:'empty'|'disabled'|'blocked'='empty';
  await page.route('**/auth/config',route=>state==='empty'?route.fulfill({status:204}):route.fulfill({json:state==='disabled'
    ?{google_client_id:'',email_login_enabled:false,oauth_providers:[]}
    :{google_client_id:'fixture',email_login_enabled:true}}));
  await page.route('https://accounts.google.com/gsi/client**',route=>route.abort());
  const actions=page.getByTestId('login-actions');
  const retry=actions.getByRole('button',{name:'Retry',exact:true});
  await page.goto(promotionPath+'#signin=google').then(()=>expectDialogActionReady(retry));
  await expect(retry).toBeInViewport({ratio:1});
  await info.attach('Promoted login retry',{body:await page.screenshot(),contentType:'image/png'});
  state='disabled';
  const disabled=page.waitForResponse(res=>new URL(res.url()).pathname==='/auth/config' && res.status()===200);
  await retry.click();
  await disabled;
  await expect(retry).toBeEnabled();
  state='blocked';
  await retry.click();
  await expect(actions.getByText('Could not load Google sign-in. Check your connection.')).toBeInViewport({ratio:1});
  await expect(retry).toBeInViewport({ratio:1});
  await expect(actions.getByRole('button',{name:'Continue with: Email'})).toBeInViewport({ratio:1});
  await expect(actions.getByRole('link',{name:/Google/})).toHaveCount(0);
  await info.attach('Promoted login blocked script',{body:await page.screenshot(),contentType:'image/png'});
  await showFully(page.getByRole('button',{name:'Community rules',exact:true}));
  await expect(actions.getByRole('button',{name:'Continue with: Email'})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('blocked-promotion-policies.png')});
});

for (const promoted of [false, true]) test('iOS webview tournament offers email and Safari offers one Google control on the same bracket'
  + (promoted ? ' with a Facebook promotion' : ''), async ({page,request,baseURL},info) => {
  const user = promoted ? await createUser(request, 'Promotion fixture') : null;
  await verifiedSignInFixtures(page, user ? [user] : []);
  await page.setViewportSize({width:390,height:700});
  const path = promoted
    ? promotionPath
    : '/tournament/tic-tac-toe?tier=regular';
  const edition = 'a'.repeat(32);
  const shell = await request.get('/portal');
  await page.route(url => url.pathname === '/tournament/tic-tac-toe', route => route.fulfill({response:shell}));
  await page.route('**/tournaments/tic-tac-toe/facebook-visit', route => route.fulfill({json:{edition}}));
  await page.route(url => url.pathname === '/tournaments/tic-tac-toe', route => route.fulfill({json:{
    id:edition,code:'tic-tac-toe',name:'Test tournament',tier:promoted?'gift_card':'regular',status:'registration',
    registered_account:promoted,facebook_waiver_available:promoted&&new URL(route.request().url()).searchParams.get('edition')===edition,
    entrant_count:1,minimum:10,entry_tokens:0,rounds:[],
  }}));
  await page.route(url => url.pathname === '/tournaments/tic-tac-toe/history', route => route.fulfill({json:{items:[],next_cursor:null}}));
  await page.addInitScript(() => {
    const ua = 'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1';
    Object.defineProperty(navigator,'userAgent',{value:location.hash ? ua : ua+' Dot/1.0'});
  });
  const signIn=page.getByRole('button',{name:'Sign in to enter'});
  const email=page.getByRole('button',{name:'Continue with: Email'});
  await page.goto(path).then(()=>(promoted?email:signIn).waitFor({state:'visible'}));
  if (!promoted) await signIn.click();
  const google=page.getByRole('button',{name:'Test Google sign-in'});
  await expectDialogActionReady(email);
  await expectNoGoogleLogin(page);
  if(promoted)await expect(page.getByRole('button',{name:'Play as guest'})).toHaveCount(0);
  await info.attach('Tournament in webview',{body:await page.screenshot(),contentType:'image/png'});
  // Previously shared tournament URLs still open in a normal browser.
  await page.goto('about:blank');
  await page.goto(path+'#signin=google');
  if(!promoted)await expect(page.getByText('Test tournament',{exact:true}).first()).toBeVisible();
  await expectDialogActionReady(google);
  await expect(page).toHaveURL(new URL(path,baseURL).href);
  await expect(page.getByRole('link',{name:/Google/})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Copy link'})).toBeVisible();
  await info.attach('Tournament in Safari', {body:await page.screenshot(), contentType:'image/png'});
  if (user) {
    await expect(page.getByRole('button',{name:'Play as guest'})).toHaveCount(0);
    await page.evaluate(id => { (window as any).__testGoogle.token = id; }, user.id);
    const [visit] = await Promise.all([
      page.waitForRequest('**/tournaments/tic-tac-toe/facebook-visit'),
      google.click(),
    ]);
    expect(visit.postDataJSON()).toEqual({facebook_group:'Board Games'});
    await expect(page.getByRole('button',{name:'Register for free'})).toBeVisible();
    await expect(page.getByTestId('account-profile-card')).toHaveCount(0);
  }
});

test('iOS webview Safari starts Google before the login bundle and uses one download',async ({page},info)=>{
  await page.addInitScript(()=>{
    Object.defineProperty(navigator,'userAgent',{value:'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Version/18.1 Mobile/15E148 Safari/604.1'});
  });
  await page.route('**/auth/config',route=>route.fulfill({json:{google_client_id:'fixture'}}));
  let release!:()=>void, downloads=0;
  const paused=new Promise<void>(resolve=>{release=resolve;});
  let releaseFont!:()=>void, fontDownloads=0;
  const fontPaused=new Promise<void>(resolve=>{releaseFont=resolve;});
  await page.route(googleButtonFont,async route=>{
    fontDownloads++;
    await fontPaused;
    await route.abort();
  });
  const entry=/\/static\/app\/_expo\/static\/js\/web\/index-[a-f0-9]+\.js$/;
  await page.route(entry,async route=>{await paused;await route.continue();});
  await page.route('https://accounts.google.com/gsi/client**',route=>{
    downloads++;
    return route.fulfill({contentType:'application/javascript',body:`
      performance.mark('fixture-google-loaded');
      window.google={accounts:{id:{initialize(){},renderButton(holder){
        const button=document.createElement('button');
        button.textContent='Test Google sign-in';
        holder.appendChild(button);
        performance.mark('fixture-google-rendered');
      }}}};
    `});
  });
  const button=page.getByRole('button',{name:'Test Google sign-in',exact:true});
  try{
    await page.goto('/portal',{waitUntil:'commit'});
    // WebKit can pause animation frames while the entry bundle is held.
    // Check script execution independently of the first paint.
    await page.waitForFunction(()=>performance.getEntriesByName('fixture-google-loaded').length===1,
      undefined,{polling:50,timeout:5000});
    await expect.poll(()=>fontDownloads).toBe(1);
    expect(await page.getByRole('dialog').count()).toBe(0);
    release();
    // The hosted control must be usable even while its optional font stalls.
    await expect(button).toBeInViewport({ratio:1});
    await button.click({trial:true});
  }finally{release();releaseFont();}
  expect(fontDownloads).toBe(1);
  expect(downloads).toBe(1);
  const timing=await page.evaluate(()=>({
    loaded:performance.getEntriesByName('fixture-google-loaded')[0].startTime,
    rendered:performance.getEntriesByName('fixture-google-rendered')[0].startTime,
    actionable:performance.now(),
  }));
  await info.attach('Google startup (fixture, ms)',{body:JSON.stringify(timing),contentType:'application/json'});
});

test('iOS webview offers recovery when the only configured provider is unsupported',async({page,request})=>{
  const shell=await request.get('/portal');
  await page.route(url=>url.pathname==='/tournament/tic-tac-toe',route=>route.fulfill({response:shell}));
  await page.addInitScript(()=>{
    Object.defineProperty(navigator,'userAgent',{value:'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148'});
  });
  let email=false;
  await page.route('**/auth/config',route=>route.fulfill({json:{google_client_id:'fixture',email_login_enabled:email}}));
  const retry=page.getByRole('button',{name:'Retry',exact:true});
  await page.goto(promotionPath+'#signin=google').then(()=>retry.waitFor());
  await expect(retry).toBeInViewport({ratio:1});
  await expectNoGoogleLogin(page);
  email=true;
  const emailButton=page.getByRole('button',{name:'Continue with: Email'});
  await retry.click().then(()=>emailButton.waitFor());
  await expect(emailButton).toBeInViewport({ratio:1});
  await expect(retry).toHaveCount(0);
  await expectNoGoogleLogin(page);
});

test('iOS webview shows the actual script hash only for a build check', async ({page},info) => {
  await verifiedSignInFixtures(page, []);
  const checks:string[] = [];
  page.on('request', request => {
    const url = new URL(request.url());
    if(url.pathname==='/portal-entry.json') checks.push(url.search);
  });
  const google = page.getByRole('button',{name:'Test Google sign-in',exact:true});
  await page.goto('/portal').then(()=>google.waitFor());
  await expect(google).toBeVisible();
  await expect(page.getByTestId('login-build')).toHaveCount(0);
  expect(checks).toEqual([]);
  const check = page.getByTestId('login-build');
  await page.goto('/portal?checkBuild=1&next=secret').then(()=>Promise.all([check.waitFor(),google.waitFor()]));
  const src = await page.locator('script[data-portal-entry]').getAttribute('src');
  const hash = /index-([a-f0-9]{32})\.js$/.exec(src!)![1];
  await expect(check).toHaveText('BuildPlay · '+hash.slice(0,8)+' ✓');
  expect(checks).toEqual(['?loginBuild='+hash]);
  await info.attach('Verified login build', {body:await page.screenshot(),contentType:'image/png'});
  await page.route('**/portal-entry.json?*',route=>route.fulfill({json:{scripts:['/static/app/different.js']}}));
  await page.reload().then(()=>Promise.all([check.waitFor(),google.waitFor()]));
  await expect(check).toHaveText('BuildPlay · '+hash.slice(0,8)+' ↻');
  await page.screenshot({path:info.outputPath('login-build-mismatch.png')});
});

test('iOS webview keeps one Google row while the hosted frame replaces the inline button',async({page},info)=>{
  await page.addInitScript(()=>{
    (window as any).google={accounts:{id:{initialize(){},renderButton(holder:HTMLElement){
      const inline=document.createElement('div');
      inline.setAttribute('role','button');
      inline.textContent='Continue with Google';
      inline.style.cssText='height:40px;background:white;color:black;text-align:center;font:14px/40px sans-serif';
      const frame=document.createElement('iframe');
      frame.title='Hosted Google button';
      frame.srcdoc='<body style="margin:0"><button style="width:100%;height:40px">Hosted Google sign-in</button></body>';
      frame.style.cssText='display:none;height:40px;width:100%;border:0';
      holder.append(inline,frame);
    }}}};
  });
  await page.route('**/auth/config',route=>route.fulfill({json:{google_client_id:'fixture',email_login_enabled:true}}));
  const inline=page.getByRole('button',{name:'Continue with Google',exact:true});
  const frame=page.locator('iframe[title="Hosted Google button"]');
  const email=page.getByRole('button',{name:'Continue with: Email',exact:true});
  // The navigation checkpoint should show the inline row before the iframe takes over.
  await page.goto('/portal').then(()=>inline.waitFor());
  await expect(inline).toBeInViewport({ratio:1});
  await expect(email).toBeVisible();
  const emailTop=()=>email.evaluate(el=>el.getBoundingClientRect().top);
  const top=await emailTop();
  await page.screenshot({path:info.outputPath('inline-google-row.png')});
  await frame.evaluate(el=>el.style.display='block');
  await expect(inline).toBeInViewport({ratio:1});
  await expect(frame).not.toBeInViewport({ratio:0.01});
  expect(await emailTop()).toBe(top);
  await inline.evaluate(el=>el.remove());
  await expect(frame).toBeInViewport({ratio:1});
  expect(await emailTop()).toBe(top);
  const hosted=page.frameLocator('iframe[title="Hosted Google button"]').getByRole('button',{name:'Hosted Google sign-in',exact:true});
  await expect(hosted).toBeInViewport({ratio:1});
  await hosted.click({trial:true});
  expect(await emailTop()).toBe(top);
  await page.screenshot({path:info.outputPath('hosted-google-row.png')});
});

test('iOS webview recovers when Google silently inserts a hidden frame', async ({page},info) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator,'userAgent',{value:'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1'});
    (window as any).google = {accounts:{id:{initialize(){},renderButton(holder:HTMLElement){
      const frame = document.createElement('iframe');
      frame.style.visibility='hidden';
      holder.appendChild(frame);
    }}}};
  });
  await page.route('**/auth/config',route=>route.fulfill({json:{google_client_id:'fixture'}}));
  const actions=page.getByTestId('login-actions');
  await page.goto('/portal').then(()=>actions.locator('iframe').waitFor({state:'attached'}));
  await expect(actions.getByTestId('loading-spinner')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('hidden-google-frame-pending.png')});
  await expect(page.getByRole('button',{name:'Retry',exact:true})).toBeInViewport({ratio:1,timeout:12000});
  await expect(page.getByRole('link',{name:/Google/})).toHaveCount(0);
  await expect(actions.getByTestId('loading-spinner')).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Copy link'})).toBeVisible();
  await info.attach('Hidden frame recovery', {body:await page.screenshot(),contentType:'image/png'});
});

test('iOS webview Safari arrival retries a blocked Google script without another handoff', async ({page,request,baseURL},info) => {
  const shell = await request.get('/portal');
  await page.route(url=>url.pathname==='/tournament/tic-tac-toe',route=>route.fulfill({response:shell}));
  await page.route(url=>url.pathname==='/tournaments/tic-tac-toe',route=>route.fulfill({json:{
    id:'a'.repeat(32),code:'tic-tac-toe',name:'Test tournament',tier:'regular',status:'registration',
    entrant_count:1,minimum:10,entry_tokens:0,rounds:[],
  }}));
  await page.route(url=>url.pathname==='/tournaments/tic-tac-toe/history',route=>route.fulfill({json:{items:[],next_cursor:null}}));
  await page.route('**/auth/config',route=>route.fulfill({json:{google_client_id:'fixture',google_redirect_origins:[new URL(baseURL!).origin]}}));
  await page.addInitScript(() => {
    Object.defineProperty(navigator,'userAgent',{value:'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1'});
    const set=Storage.prototype.setItem;
    Storage.prototype.setItem=function(key,value){
      if(key==='buildplay.google-redirect-intent')throw new DOMException('quota exceeded','QuotaExceededError');
      set.call(this,key,value);
    };
  });
  let loads=0;
  await page.route('https://accounts.google.com/gsi/client**',route=>++loads===1?route.abort():route.fulfill({
    contentType:'application/javascript',
    body:`window.google={accounts:{id:{
      initialize(options){if(!options.callback)throw new Error('Cannot redirect without tab storage');},
      renderButton(holder){const button=document.createElement('button');button.textContent='Test Google sign-in';holder.appendChild(button);}
    }}};`,
  }));
  const retry=page.getByRole('button',{name:'Retry',exact:true});
  await page.goto('/tournament/tic-tac-toe?tier=regular#signin=google')
    .then(()=>retry.waitFor({state:'visible'}))
    .then(()=>page.getByText('Test tournament',{exact:true}).first().waitFor({state:'visible'}));
  await expectDialogActionReady(retry);
  await expect(page.getByRole('link',{name:/Google/})).toHaveCount(0);
  await info.attach('Blocked script retry', {body:await page.screenshot(),contentType:'image/png'});
  await retry.click();
  await expect(page.getByRole('button',{name:'Test Google sign-in'})).toBeInViewport({ratio:1});
  await expect(retry).toHaveCount(0);
  expect(loads).toBe(2);
});

test('iPhone Google sign-in returns to the same Portal URL and exchanges the tab proof', async ({page, request, baseURL}, info) => {
  const user = await createUser(request, 'iPhone Google fixture');
  const origin = new URL(baseURL!).origin;
  const ticket = 't'.repeat(43);
  await page.route('**/auth/config', route => route.fulfill({json: {
    google_client_id: 'fixture-client',
    google_redirect_origins: [origin],
  }}));
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'userAgent', {value: 'Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 Safari/604.1'});
    let config: {login_uri: string; ux_mode: string; nonce: string};
    (window as any).google = {accounts: {id: {
      initialize(options: typeof config) { config = options; },
      renderButton(holder: HTMLElement, options: {click_listener: () => void}) {
        const button = document.createElement('button');
        button.textContent = 'Test Google redirect';
        button.dataset.mode = config.ux_mode;
        button.onclick = () => {
          options.click_listener();
          const form = document.createElement('form');
          form.method = 'POST';
          form.action = config.login_uri;
          const proof = document.createElement('input');
          proof.name = 'fixture-nonce';
          proof.value = config.nonce;
          form.appendChild(proof);
          document.body.appendChild(form);
          form.submit();
        };
        holder.appendChild(button);
      },
    }}};
  });
  let nonce: string | null = null;
  let callbacks = 0;
  await page.route('**/auth/google/redirect', async route => {
    expect(route.request().isNavigationRequest()).toBe(true);
    expect(route.request().method()).toBe('POST');
    nonce = new URLSearchParams(route.request().postData() ?? '').get('fixture-nonce');
    const response = await route.fetch();
    const html = await response.text();
    expect(html).toContain('ticket: null');
    if (++callbacks === 1) return route.fulfill({response});
    const headers = response.headers();
    delete headers['content-length'];
    await route.fulfill({response, headers, body: html.replace('ticket: null', `ticket: "${ticket}"`)});
  });
  await page.route('**/auth/google/redirect/exchange', route => {
    expect(nonce).toMatch(/^[a-f0-9]{32}$/);
    expect(route.request().postDataJSON()).toMatchObject({ticket, nonce});
    expect(route.request().headers()['x-user-id']).toBeUndefined();
    return route.fulfill({json: {
      ...user, user_id: user.id, linked_accounts: [{kind: 'google', identifier: 'fixture-subject'}],
    }});
  });
  const button = page.getByRole('button', {name: 'Test Google redirect'});
  const ready = async () => {
    await button.waitFor({state:'visible'});
    await page.getByTestId('login-actions').getByTestId('loading-spinner').waitFor({state:'hidden'});
  };
  await page.goto('/portal?fixture=redirect').then(ready);
  await expect(button).toHaveAttribute('data-mode', 'redirect');
  const failed=page.getByText('Google sign-in could not be completed. Try again.');
  await button.click().then(()=>failed.waitFor({state:'visible'})).then(ready);
  await expect(failed).toBeVisible();
  await expect(page).toHaveURL(origin + '/portal?fixture=redirect');
  // The inline failure can otherwise be grouped with the initial login panel.
  await expect(failed).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('google-redirect-failed.png')});
  await button.click().then(()=>waitForAccountCatalog(page));
  await expect(page).toHaveURL(origin + '/portal?fixture=redirect');
  await checkDrawer(page, async () => {
    const account=page.getByRole('button', {name: 'Account menu', exact: true});
    await expect(account).toHaveAccessibleDescription(user.display_name);
    await showFully(account);
    await expect(account).toBeInViewport({ratio:1});
  });
  expect(await page.evaluate(() => sessionStorage.getItem('buildplay.google-redirect-result'))).toBeNull();
});

test('relay delivery guidance appears only for an active Apple relay code request', async ({page}, info) => {
  await verifiedSignInFixtures(page, []);
  await page.route('**/auth/email/start', route => route.fulfill({json: {verification_id: 'fixture-verification'}}));
  const login = page.getByRole('dialog', {name: 'Log in', exact: true});
  const emailOption = login.getByRole('button', {name: 'Continue with: Email', exact: true});
  const google = login.getByRole('button',{name:'Test Google sign-in',exact:true});
  await page.goto('/portal').then(()=>google.waitFor());
  await expect(emailOption).toBeInViewport({ratio:1});
  await expect(google).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('relay-login-options.png')});
  await emailOption.click();
  const email = login.getByRole('textbox', {name: 'Email', exact: true});
  const send = login.getByRole('button', {name: 'Send code', exact: true});
  const hint = login.getByText(/inbox and spam folder where Apple forwards/);
  await email.fill('fixture@privaterelay.appleid.com');
  await expect(hint).toHaveCount(0);
  await send.click();
  await expect(hint).toBeVisible();
  await showFully(hint);
  await page.screenshot({path:info.outputPath('relay-guidance.png')});
  await login.getByRole('button', {name: 'Use another address or resend'}).click();
  await expect(hint).toHaveCount(0);
  await email.fill('player@example.test');
  await send.click();
  await expect(login.getByRole('button', {name: 'Use another address or resend'})).toBeVisible();
  await expect(hint).toHaveCount(0);
  await expect(login.getByRole('textbox',{name:'Verification code',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('ordinary-email-code.png')});
});

test('a dedicated review address signs in directly without a code or personal linking',async({page,request},info)=>{
  const user=await createUser(request,'Review fixture');
  user.linked=[{kind:'review',identifier:'appstore'}];
  await verifiedSignInFixtures(page,[user]);
  let codeRequests=0;
  page.on('request',req=>{if(new URL(req.url()).pathname==='/auth/email/verify')codeRequests++;});
  await page.route('**/auth/email/start',route=>route.fulfill({json:{
    ...user,user_id:user.id,linked_accounts:user.linked,is_verified:true,free_tokens_granted:1000,
  }}));
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  const email=login.getByRole('button',{name:'Continue with: Email',exact:true});
  await page.goto('/portal').then(()=>expect(email).toBeInViewport({ratio:1}));
  await email.click();
  await login.getByRole('textbox',{name:'Email',exact:true}).fill('fixture@review.buildplay.fun');
  const direct=login.getByRole('button',{name:'Log in',exact:true});
  await expect(direct).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('direct-review-login.png')});
  await direct.click().then(()=>waitForAccountCatalog(page));
  await expect(login).toHaveCount(0);
  await selectDrawerItem(page,'account');
  const profile=page.getByTestId('account-profile-card');
  await showFully(profile);
  await expect(profile.getByTestId('account-logins-toggle')).toHaveCount(0);
  await expect(profile.getByText('Shared review account. Use test data only.',{exact:true})).toBeInViewport({ratio:1});
  await expect(profile.getByRole('button',{name:'Log out',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Link a verified login',exact:true})).toHaveCount(0);
  expect(codeRequests).toBe(0);
  await page.screenshot({path:info.outputPath('direct-review-account.png')});
});

test('a Muse link selects its tester with another account already signed in', async ({page, request}, info) => {
  const previous = await createUser(request, 'Previous player');
  const tester = await createUser(request, 'Shared test fixture');
  tester.linked = [{kind: 'review', identifier: 'muse1'}];
  await seedAccounts(page, [previous]);
  await verifiedSignInFixtures(page, [previous, tester]);
  await page.route('**/auth/review/muse', async route => {
    const request = route.request();
    if (request.method() === 'GET') return route.continue();
    expect(request.method()).toBe('POST');
    expect(request.postDataJSON()).toEqual({email: 'fixture@review.buildplay.fun'});
    await route.fulfill({json: {...tester, user_id: tester.id, linked_accounts: tester.linked}});
  });
  // The challenge can render before New Games. Finish decoding both covers
  // before the first visibility assertion records the redirected catalog.
  const challenge=page.getByTestId('daily-seed-card');
  await page.goto('/auth/review/muse#key=fixture%40review.buildplay.fun').then(async()=>{
    await page.waitForURL(/\/portal$/);
    await challenge.waitFor({state:'visible',timeout:15000});
    await waitForAccountCatalog(page);
  });
  await expect(challenge).toBeVisible();
  await expect(page).toHaveURL(/\/portal$/);
  await checkDrawer(page, () => expect(page.getByRole('button', {name: 'Account menu', exact: true}))
    .toHaveAccessibleDescription(tester.display_name));
  expect(await page.evaluate(() => sessionStorage.getItem('buildplay.muse-review-result'))).toBeNull();
  expect(await page.evaluate(() => JSON.parse(localStorage.getItem('game-platform.accounts.v1')!)
    .map((account: {id: string}) => account.id))).toEqual(expect.arrayContaining([previous.id, tester.id]));
  await page.screenshot({path: info.outputPath('muse-selected-games.png')});
  await selectDrawerItem(page, 'account');
  const profile = page.getByTestId('account-profile-card');
  await showFully(profile);
  await expect(profile.getByRole('heading', {name: tester.display_name, exact: true})).toBeInViewport({ratio: 1});
  await expect(profile.getByTestId('account-logins-toggle')).toHaveCount(0);
  await expect(profile.getByText('Shared review account. Use test data only.', {exact: true})).toBeInViewport({ratio: 1});
  await expect(profile.getByRole('button', {name: 'Log out', exact: true})).toBeInViewport({ratio: 1});
  await page.screenshot({path: info.outputPath('muse-selected-account.png')});
  const previews=page.getByText('Show message previews',{exact:true});
  await showFully(previews);
  await expect(page.getByRole('heading',{name:'Account push notifications',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('muse-selected-notification-preferences.png')});
});

test('saved Google login survives quota pressure and an empty first document on restart', async ({page, request, context}, info) => {
  const user = await createUser(request, 'Returning Google player');
  await verifiedSignInFixtures(page, [user]);
  const button = page.getByRole('button', {name: 'Test Google sign-in', exact: true});
  await page.goto('/portal').then(() => expectDialogActionReady(button));
  await expect(button).toBeVisible();
  const snapshotKey = 'buildplay.shared.v1.previous-player';
  const snapshot = JSON.stringify({version: 1, responses: {}, local: {}, queues: {pending: [{body: 'x'.repeat(350000)}]}});
  await page.evaluate(({snapshotKey, snapshot, id}) => {
    localStorage.setItem(snapshotKey, snapshot);
    const write = Storage.prototype.setItem;
    Storage.prototype.setItem = function(key, value) {
      if (this === localStorage && key === 'game-platform.current-account.v1' && this.getItem(snapshotKey) === snapshot) {
        throw new DOMException('Storage quota exceeded', 'QuotaExceededError');
      }
      write.call(this, key, value);
    };
    (window as any).__testGoogle.token = id;
  }, {snapshotKey, snapshot, id: user.id});
  await button.click().then(() => waitForAccountCatalog(page));
  await page.screenshot({path: info.outputPath('google-before-restart.png')});
  expect(await page.evaluate(key => JSON.parse(localStorage.getItem(key)!).accountStorage, snapshotKey)).toBe('indexeddb');
  expect(await page.evaluate(() => localStorage.getItem('game-platform.current-account.v1'))).toBe(user.id);
  await page.close();

  // A fresh tab has no login fixture and no session storage from the original.
  const restarted = await context.newPage();
  // The Google fixture linked this identity only in memory. Let the loopback
  // server authenticate the restored session before supplying its provider.
  expect(user.linked).toEqual([expect.objectContaining({kind: 'google'})]);
  await restarted.route('**/auth/me', async route => {
    const response = await route.fetch();
    if (!response.ok()) return route.fulfill({response});
    const account = await response.json();
    if (account.user_id !== user.id) return route.fulfill({response});
    await route.fulfill({response, json: {...account, linked_accounts: user.linked, is_verified: true}});
  });
  await restarted.addInitScript(() => {
    if (window !== window.top) return;
    const launch = Number(sessionStorage.getItem('fixture-launch') || 0) + 1;
    sessionStorage.setItem('fixture-launch', String(launch));
    if (launch !== 1) return;
    const read = Storage.prototype.getItem;
    Storage.prototype.getItem = function(key) {
      if (this === localStorage && ['game-platform.accounts.v1', 'game-platform.current-account.v1'].includes(key)) return null;
      return read.call(this, key);
    };
  });
  const logins: string[] = [];
  restarted.on('request', request => {
    if (new URL(request.url()).pathname.startsWith('/auth/google')) logins.push(request.method());
  });
  await restarted.goto('/portal?release=new#browse', {waitUntil: 'commit'})
    .then(() => waitForAccountCatalog(restarted));
  await expect(restarted.getByTestId('category-new')).toBeVisible();
  await restarted.screenshot({path: info.outputPath('google-after-restart.png')});
  await expect(restarted).toHaveURL(/\/portal\?release=new#browse$/);
  await checkDrawer(restarted, () => expect(restarted.getByRole('button', {name: 'Account menu', exact: true})).toHaveAccessibleDescription(user.display_name));
  expect(await restarted.evaluate(() => sessionStorage.getItem('fixture-launch'))).toBe('2');
  expect(logins).toEqual([]);
  expect(await restarted.evaluate(async key => {
    const db = await new Promise<IDBDatabase>((resolve, reject) => {
      const request = indexedDB.open('buildplay-account-overflow');
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    try {
      return await new Promise<string>((resolve, reject) => {
        const request = db.transaction('accounts').objectStore('accounts').get(key);
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    } finally { db.close(); }
  }, snapshotKey)).toBe(snapshot);
  const identity = restarted.waitForResponse(response => new URL(response.url()).pathname === '/auth/me');
  await selectDrawerItem(restarted, 'account');
  const refreshed = await identity;
  expect(refreshed.ok()).toBeTruthy();
  expect((await refreshed.json()).user_id).toBe(user.id);
  await expectRestoredProfile(restarted, user.display_name, /^Verified account ·/);
  expect(logins).toEqual([]);
  await restarted.screenshot({path: info.outputPath('google-restored-profile.png')});
});

test('browser recovery failure stays silent after a successful guest sign-in', async ({page},info) => {
  await verifiedSignInFixtures(page, []);
  await page.route('**/auth/browser-session/save', route => route.fulfill({status:403}));
  const consent = page.getByRole('dialog', {name:'Send automatic error reports?', exact:true});
  const login = page.getByRole('dialog', {name:'Log in', exact:true});
  const guest = login.getByRole('button', {name:'Play as guest', exact:true});
  const google = login.getByRole('button', {name:'Test Google sign-in', exact:true});
  await page.goto('/portal').then(() => google.waitFor());
  await expect(guest).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('guest-browser-recovery-login.png')});
  await guest.click();
  const name = login.getByRole('textbox', {name:/Your name|Display name/});
  const submit = login.getByRole('button', {name:'Continue as guest', exact:true});
  await name.fill('Recovery notice fixture');
  await expect(name).toBeInViewport({ratio:1});
  await expect(submit).toBeInViewport({ratio:1});
  await expect(submit).toBeEnabled();
  await page.screenshot({path:info.outputPath('guest-browser-recovery-setup.png')});
  const backup = page.waitForResponse('**/auth/browser-session/save');
  // The failed backup can finish before either catalog cover is ready.
  await submit.click().then(async()=>{
    expect((await backup).status()).toBe(403);
    await page.getByTestId('daily-seed-card').waitFor({state:'visible'});
    await waitForAccountCatalog(page);
  });
  await expect(login).toHaveCount(0);
  const notice = page.getByText('You’re signed in. Browser recovery could not be saved.');
  await checkDrawer(page, () => expect(page.getByRole('button', {name:'Account menu', exact:true})).toHaveAccessibleDescription('Recovery notice fixture'));
  await waitForAccountCatalog(page);
  await expect(consent).toHaveCount(0);
  await expect(notice).toHaveCount(0);
  await page.screenshot({path:info.outputPath('guest-browser-recovery-silent.png')});
  await selectDrawerItem(page, 'account');
  await page.getByRole('button', {name:'Log out', exact:true}).click().then(() => google.waitFor());
  await expect(login).toBeVisible();
  await expect(notice).toHaveCount(0);
  await expect(login.getByRole('button',{name:'Play as guest',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('guest-logout-after-recovery-failure.png')});
});

test('Account menu shows a scroll cue to download cleanup when browser scrollbars are hidden',async({page,request})=>{
  const user=await createUser(request,'Account overflow player');
  await seedAccounts(page,[user]);
  await page.setViewportSize({width:820,height:1024});
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await page.addStyleTag({content:`
    [data-testid="portal-dialog-scroll"] { scrollbar-width: none; }
    [data-testid="portal-dialog-scroll"]::-webkit-scrollbar { display: none; }
  `});
  await selectDrawerItem(page,'account');
  const dialog=page.getByRole('dialog',{name:'Account menu',exact:true});
  const scroll=dialog.getByTestId('portal-dialog-scroll');
  const cue=dialog.getByTestId('dialog-scroll-cue');
  const description=dialog.getByText(/^Clear downloaded copies for all accounts/);
  const clear=dialog.getByRole('button',{name:'Clear downloads',exact:true});
  await expect(clear).toBeEnabled();
  await expect(clear).not.toBeInViewport();
  await expect(cue).toBeVisible();
  expect(await scroll.evaluate(node=>node.scrollTop)).toBe(0);
  await scroll.evaluate(node=>{node.scrollTop=node.scrollHeight;});
  await expect(description).toBeInViewport({ratio:1});
  await expect(clear).toBeInViewport({ratio:1});
  await expect(cue).toHaveCount(0);
  await scroll.evaluate(node=>{node.scrollTop=0;});
  await expect(cue).toBeVisible();
  await page.setViewportSize({width:820,height:2000});
  await expect(cue).toHaveCount(0);
  await expect(clear).toBeInViewport({ratio:1});
});

test('profile storage cleanup keeps login and cookie recovery survives local storage loss until logout',async({page,request,context},info)=>{
  const user=await createUser(request,'Storage recovery player');
  await seedAccounts(page,[user]);
  const backup=page.waitForResponse('**/auth/browser-session/save');
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  expect((await backup).ok()).toBeTruthy();
  const key='game-platform.i18n-bundle.v1:de';
  await page.evaluate(key=>localStorage.setItem(key,'x'.repeat(150000)),key);
  await selectDrawerItem(page,'account');
  const usage=page.getByTestId('local-storage-usage');
  await expect(usage).toContainText('Using');
  const clear=page.getByRole('button',{name:'Clear downloads',exact:true});
  await showFully(clear);
  await expect(usage).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('profile-storage-before.png')});
  await clear.click().then(()=>showFully(page.getByText(/^Freed /)));
  await expect(usage).toBeInViewport({ratio:1});
  await expect(page.getByText(/^Freed /)).toBeVisible();
  expect(await page.evaluate(key=>localStorage.getItem(key),key)).toBeNull();
  expect(await page.evaluate(()=>localStorage.getItem('game-platform.current-account.v1'))).toBe(user.id);
  await page.screenshot({path:info.outputPath('profile-storage.png')});
  // Close the Portal before simulating storage loss so its background cache
  // writes cannot recreate the localStorage snapshot before recovery starts.
  await page.close();
  const storagePage=await context.newPage();
  await storagePage.route('**/fixture-account-storage',route=>route.fulfill({contentType:'text/html',body:'<!doctype html>'}));
  await storagePage.goto('/fixture-account-storage');
  const snapshot=await storagePage.evaluate(async id=>{
    const key='buildplay.shared.v1.'+encodeURIComponent(location.origin)+'.'+id;
    const data=JSON.parse(localStorage.getItem(key)!) ?? {version:1, responses:{},local:{},queues:{},conflicts:{},archives:[],archivedMatches:[],selectedId:null};
    data.chatDrafts=[{id:'offline',stamp:1,room:'chat',text:'unsent',error:'review'}];
    const db=await new Promise<IDBDatabase>((resolve,reject)=>{
      const open=indexedDB.open('buildplay-account-overflow');
      open.onsuccess=()=>resolve(open.result);
      open.onerror=()=>reject(open.error);
    });
    try {
      await new Promise<void>((resolve,reject)=>{
        const tx=db.transaction('accounts','readwrite');
        tx.objectStore('accounts').put(JSON.stringify(data),key);
        tx.oncomplete=()=>resolve();
        tx.onabort=()=>reject(tx.error);
      });
    } finally { db.close(); }
    localStorage.clear();
    return key;
  },user.id);
  await storagePage.close();
  const restarted=await context.newPage();
  const restored=restarted.waitForResponse('**/auth/browser-session/restore');
  await restarted.goto('/portal?release=new',{waitUntil:'commit'});
  expect((await restored).ok()).toBeTruthy();
  await waitForAccountCatalog(restarted);
  expect(await restarted.evaluate(()=>localStorage.getItem('game-platform.current-account.v1'))).toBe(user.id);
  expect(await restarted.evaluate(key=>JSON.parse(localStorage.getItem(key)!).accountStorage,snapshot)).toBe('indexeddb');
  await selectDrawerItem(restarted,'account');
  await expectRestoredProfile(restarted,user.display_name,/Guest account · 0 tokens/);
  await restarted.screenshot({path:info.outputPath('profile-cookie-recovery.png')});
  const forgotten=restarted.waitForResponse('**/auth/browser-session/forget');
  await restarted.getByRole('button',{name:'Log out',exact:true}).click();
  await expect(restarted.getByRole('dialog',{name:'Log in',exact:true})).toBeVisible();
  expect((await forgotten).ok()).toBeTruthy();
  await restarted.evaluate(()=>localStorage.clear());
  await restarted.reload({waitUntil:'commit'});
  await expect(restarted.getByRole('dialog',{name:'Log in',exact:true})).toBeVisible();
});
