import {test,expect} from '@playwright/test';
for(const route of ['/','/portal','/support','/terms','/child-safety','/game-index','/privacy','/delete-account','/missing-page-for-audit']){
  test('public page '+route,async({page})=>{
    if(route==='/game-index'){
      await page.goto('http://127.0.0.1:8129/game-index');
      await expect(page.getByRole('heading',{name:'Game directory',exact:true})).toBeVisible();
      await expect(page.locator('article')).toHaveCount(0);
      await expect(page.locator('nav')).toBeInViewport({ratio:1});
      await page.goto('http://127.0.0.1:8130/game-index');
      const links=page.locator('article h2 a');
      await expect(links).toHaveCount(72);
      expect(await links.evaluateAll(nodes=>nodes.map(node=>node.getAttribute('href')))).toEqual(
        Array.from({length:72},(_,i)=>'https://buildplay.fun/game/directory-example-'+String(i).padStart(2,'0')));
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    }else if(route==='/'){
      await page.goto(route);
      await expect(page.getByRole('heading',{name:'BuildPlay',exact:true})).toBeInViewport({ratio:1});
      await expect(page.getByRole('link',{name:'Open BuildPlay'})).toBeInViewport({ratio:1});
      const privacy=page.getByRole('link',{name:'Privacy Policy'});
      await privacy.scrollIntoViewIfNeeded();
      await expect(privacy).toBeInViewport({ratio:1});
      await expect(page.getByRole('link',{name:'Terms of Service'})).toBeInViewport({ratio:1});
    }else if(route==='/portal'){
      await page.goto(route).then(()=>expect(page.getByRole('button',{name:'Play as guest',exact:true})).toBeInViewport({ratio:1}));
    }else{
      await page.goto(route);
    }
    await expect(page.locator('body')).toBeVisible();
    await page.waitForLoadState('load');
    for(let y=0;y<await page.evaluate(()=>document.documentElement.scrollHeight);y+=page.viewportSize()!.height-80){
      await page.evaluate(offset=>window.scrollTo(0,offset),y);
      await expect(page.locator('body')).toBeVisible();
    }
    if(route==='/game-index'){
      await expect(page.locator('article').last()).toBeInViewport();
      await expect(page.locator('nav')).toBeInViewport({ratio:1});
    }
  });
}
