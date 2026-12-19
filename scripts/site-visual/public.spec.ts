import {test,expect} from '@playwright/test';
for(const route of ['/','/support','/terms','/child-safety','/game-index','/privacy','/delete-account','/missing-page-for-audit']){
  test('public page '+route,async({page})=>{
    await page.goto(route);
    await expect(page.locator('body')).toBeVisible();
    await page.waitForLoadState('load');
    for(let y=0;y<await page.evaluate(()=>document.documentElement.scrollHeight);y+=page.viewportSize()!.height-80){
      await page.evaluate(offset=>window.scrollTo(0,offset),y);
      await expect(page.locator('body')).toBeVisible();
    }
  });
}
