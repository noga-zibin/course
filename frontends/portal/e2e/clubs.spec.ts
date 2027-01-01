import {test,expect} from '@playwright/test';
import {createGame,uniqueName} from './helpers';

test('standalone club and invitation use no Portal assets', async ({page,browser,baseURL,request},info) => {
  const assets:string[]=[];
  page.on('request',request=>assets.push(request.url()));
  const name=info.config.metadata.visualClubs
    ? `Visual Table ${info.project.name} ${info.repeatEachIndex}-${info.retry}` : uniqueName('Table');
  await page.goto('/clubs').then(()=>expect(page.getByRole('button',{name:'Create a club'})).toBeVisible());
  await page.getByRole('button',{name:'Create a club'}).click();
  await page.getByLabel('Display name').fill('Club host');
  await page.getByText('Continue as guest').click().then(()=>expect(page.getByLabel('Club name')).toBeVisible());
  await page.getByLabel('Club name').fill(name);
  await page.getByRole('button',{name:'Create club',exact:true}).click()
    .then(()=>expect(page.getByText('1 member',{exact:true})).toBeVisible());
  await page.getByRole('button',{name:'Invite members'}).click()
    .then(()=>expect(page.locator('#qr canvas')).toBeVisible());
  await expect(page.locator('#qr canvas')).toBeInViewport({ratio:1});
  const link=await page.getByLabel('Share link').inputValue();
  expect(link).toContain('#invite=');
  expect(assets.some(url=>url.includes('/static/app/'))).toBe(false);
  await page.getByLabel('Close',{exact:true}).click();
  const guest=await browser.newPage({baseURL});
  try {
    await guest.goto(link).then(()=>expect(guest.getByLabel('Display name')).toBeVisible());
    await guest.getByLabel('Display name').fill('Club guest');
    await guest.getByText('Continue as guest').click().then(()=>expect(guest.getByRole('button',{name:'Join club'})).toBeVisible());
    await guest.getByRole('button',{name:'Join club'}).click()
      .then(()=>expect(guest.getByRole('button',{name:'Play',exact:true})).toBeVisible());
    await page.reload().then(()=>expect(page.getByText('2 members',{exact:true})).toBeVisible());
    await page.getByRole('button',{name:'Members',exact:true}).click();
    await expect(page.getByText('Club guest',{exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    const title=uniqueName('Club fixture');
    const game=await createGame(request,title);
    await page.getByRole('button',{name:'Manage',exact:true}).click();
    await page.getByRole('button',{name:'Add game'}).click();
    await page.getByLabel('Find a game').fill(title);
    await expect(page.getByLabel('Choose a game')).toHaveValue(game);
    await page.getByRole('button',{name:'Save game'}).click();
    await expect(page.getByRole('main').getByText(title,{exact:true})).toBeVisible();
    for(const member of [page,guest]){
      await member.reload();
      await member.getByRole('button',{name:'Play',exact:true}).click();
      await member.getByRole('button',{name:'Find opponent'}).click();
      await expect(member.getByRole('button',{name:'Refresh',exact:true})).toBeVisible();
    }
    await page.reload();
    const board=page.getByRole('link',{name:'Open game'});
    await expect(board).toHaveAttribute('href',/^\/portal#match=/);
    await expect(guest.getByRole('link',{name:'Open game'})).toHaveAttribute('href',(await board.getAttribute('href'))!);
    expect(assets.some(url=>url.includes('/static/app/'))).toBe(false);
  } finally {await guest.close();}
});
