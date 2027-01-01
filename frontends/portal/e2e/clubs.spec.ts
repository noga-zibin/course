import {test,expect} from '@playwright/test';

test('standalone club and invitation use no Portal assets', async ({page,browser,baseURL}) => {
  const assets:string[]=[];
  page.on('request',request=>assets.push(request.url()));
  const name='Table '+Date.now()+'-'+Math.floor(Math.random()*100000);
  await page.goto('/clubs');
  await page.getByRole('button',{name:'Create a club'}).click();
  await page.getByLabel('Display name').fill('Club host');
  await page.getByText('Continue as guest').click();
  await page.getByLabel('Club name').fill(name);
  await page.getByRole('button',{name:'Create club',exact:true}).click();
  await page.getByRole('button',{name:'Invite members'}).click();
  await expect(page.locator('#qr canvas')).toBeVisible();
  const link=await page.getByLabel('Share link').inputValue();
  expect(link).toContain('#invite=');
  expect(assets.some(url=>url.includes('/static/app/'))).toBe(false);
  await page.getByLabel('Close',{exact:true}).click();
  const guest=await browser.newPage({baseURL});
  try {
    await guest.goto(link);
    await guest.getByLabel('Display name').fill('Club guest');
    await guest.getByText('Continue as guest').click();
    await guest.getByRole('button',{name:'Join club'}).click();
    await expect(guest.getByRole('button',{name:'Play',exact:true})).toBeVisible();
    await page.reload();
    await page.getByRole('button',{name:'Members',exact:true}).click();
    await expect(page.getByText('Club guest',{exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  } finally {await guest.close();}
});
