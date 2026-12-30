import {expect,test} from '@playwright/test';
import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {createUserWithFixedAvatar,loginAs,selectDrawerItem,showFully} from './helpers';
import {fakeWebPush} from './web-push-fixture';

// Headless Shell has no platform notification service, so its getter always reports denied.
test.use({channel:'chromium'});

test('Account offers device enrollment after a browser notification block is cleared',async({page,request,baseURL},info)=>{
  if (!baseURL || !['127.0.0.1','localhost'].includes(new URL(baseURL).hostname)) throw new Error('Notification acceptance uses only a disposable loopback server.');
  await stubAccountCatalog(page.context());
  await fakeWebPush(page,{stubPermission:false});
  const user=await createUserWithFixedAvatar(request,'Blocked notifications');
  const session=await page.context().newCDPSession(page);
  const {targetInfo:{browserContextId}}=await session.send('Target.getTargetInfo');
  expect(browserContextId).toBeTruthy();
  const permission={permission:{name:'notifications'},origin:new URL(baseURL).origin,browserContextId};
  await session.send('Browser.setPermission',{...permission,setting:'denied'});
  await loginAs(page,user);
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await selectDrawerItem(page,'account');
  const accountPush=page.getByRole('switch',{name:'Account push notifications',exact:true});
  const blocked=page.getByText('Push notifications are blocked in this browser. Allow them in site settings.',{exact:true});
  const enable=page.getByRole('button',{name:'Enable on this device',exact:true});
  await expect.poll(()=>page.evaluate(()=>Notification.permission)).toBe('denied');
  await expect(accountPush).toBeChecked();
  await showFully(blocked);
  await expect(blocked).toBeInViewport({ratio:1});
  await expect(enable).toHaveCount(0);
  const blockedScreenshot=info.outputPath('browser-notifications-blocked.png');
  await page.screenshot({path:blockedScreenshot,animations:'disabled'});
  await info.attach('Browser notifications blocked',{path:blockedScreenshot,contentType:'image/png'});

  await session.send('Browser.resetPermissions',{browserContextId});
  await expect.poll(()=>page.evaluate(()=>Notification.permission)).toBe('default');
  await expect(blocked).toHaveCount(0);
  await showFully(enable);
  await expect(enable).toBeInViewport({ratio:1});
  await expect(enable).toBeEnabled();
  const recoveredScreenshot=info.outputPath('browser-notifications-enrollment-available.png');
  await page.screenshot({path:recoveredScreenshot,animations:'disabled'});
  await info.attach('Browser notification enrollment available',{path:recoveredScreenshot,contentType:'image/png'});
});
