import {test,expect} from '@playwright/test';
import {E2E_ADMIN_HEADERS,loginAdmin,uniqueName} from './helpers';

test.beforeEach(async({baseURL,page})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Administrator acceptance tests require a disposable loopback server.');
  await page.setExtraHTTPHeaders(E2E_ADMIN_HEADERS);
  await loginAdmin(page);
});

test('retired admin pages stay unavailable after sign-in',async({page})=>{
  for(const path of ['/browse','/static/browse.html','/docs','/redoc','/static/bug-reports.html']){
    const response=await page.goto(path);
    expect(response?.status(),path).toBe(404);
  }
});

test('stats.html loads without JavaScript errors',async({page})=>{
  const errors:string[]=[];
  page.on('pageerror',error=>errors.push(error.message));
  const response=await page.goto('/static/stats.html');
  expect(response?.status()).toBe(200);
  await expect(page.locator('body')).toBeVisible();
  expect(errors).toEqual([]);
});

test('campaign dashboard explains creation and supports deleting campaign variants',async({page,request})=>{
  const name=uniqueName('Temporary campaign');
  const key=uniqueName('temporary-campaign').toLowerCase().replace(/[^a-z0-9]+/g,'-').slice(0,50);
  const created=await request.post('/admin/experiments/campaign-links',{headers:E2E_ADMIN_HEADERS,data:{name,key}});
  expect(created.status()).toBe(201);
  const campaign=await created.json();
  try{
    await page.goto('/static/stats.html');
    const panel=page.locator('.experiment-panel').filter({hasText:'Advertisement campaigns'});
    await expect(panel).toContainText(name);
    await expect(panel).not.toContainText(/actual spend|cost/i);
    await page.getByText('Step-by-step: create and use a campaign link').click();
    await expect(page.getByText(/Copy the generated link/)).toBeVisible();
    page.once('dialog',dialog=>dialog.accept());
    await panel.getByRole('button',{name:`Delete ${name}`}).click();
    await expect(panel.getByText(name)).toHaveCount(0);
  }finally{
    // Also clean up if a browser assertion fails before the UI deletion.
    await request.delete(`/admin/experiments/ad-campaigns/variants/${campaign.variant_id}`,{headers:E2E_ADMIN_HEADERS});
  }
});
