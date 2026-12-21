import {expect, test} from '@playwright/test';
import {createUser, loginAs, selectDrawerItem, uniqueName} from './helpers';

test('query-mode startup combines authenticated reads over the real batch endpoint',async({page,request})=>{
  const user=await createUser(request,uniqueName('Paced'));
  await loginAs(page,user);
  // The local server uses JSON storage. Advertise the query API transport
  // while keeping actual batch dispatch, credentials and responses intact.
  await page.route('**/storage/capabilities',async route=>{
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),paced_requests:true}});
  });
  const batch=page.waitForResponse(response=>{
    const url=new URL(response.url());
    if(url.pathname!=='/batch'||response.request().headers()['x-user-id']!==user.id)return false;
    const paths=JSON.parse(url.searchParams.get('requests')||'[]') as string[];
    return paths.length>=2 && paths.some(path=>path.startsWith('/users/'));
  });
  // Keep the startup requests real. The shared catalog can still be
  // loading when the first batch returns, so show this user's own list.
  await page.goto('/portal').then(async()=>{
    await batch;
    await selectDrawerItem(page,'matches');
    await expect(page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true})).toBeInViewport();
  });
  const response=await batch;
  expect(response.status()).toBe(200);
  const rows=await response.json();
  const paths=JSON.parse(new URL(response.url()).searchParams.get('requests')!) as string[];
  expect(rows).toHaveLength(paths.length);
  expect(rows[paths.findIndex(path=>path.startsWith('/users/'))].status).toBe(200);
  await page.screenshot({path:test.info().outputPath('paced-account-matches.png')});
});
