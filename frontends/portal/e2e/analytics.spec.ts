import {expect,test} from '@playwright/test';
import {checkDrawer,createUser,loginAs,selectDrawerItem,uniqueName} from './helpers';

test('trusted analytics starts with live users and expands all series in the table',async({page,request})=>{
  const user=await createUser(request,uniqueName('Analytics'));
  await loginAs(page,user);
  let trusted=false;
  await page.route('**/users/me/attention',route=>route.fulfill({json:{matches:0,feedback:0,...(trusted?{approvals:0}:{})}}));
  const queries:URLSearchParams[]=[];
  await page.route('**/users/me/analytics?*',route=>{
    const params=new URL(route.request().url()).searchParams;
    queries.push(params);
    const start=Number(params.get('start')),end=Number(params.get('end'));
    const names=params.get('dimension')==='country'?['US','CA','FR','ES','IT','GB','DE','AU','NZ','CN','JP']:['all'];
    const series=names.map((label,index)=>({label,total:111-index,unique:25-index,...(index<10?{points:[1,4,2]}:{})}));
    const acquisition=end-start===59?
      {total:0,sources:{direct:0,chat:0,match:0},logins:{none:0}}:
      {total:8,sources:{direct:4,chat:3,match:1},logins:{google:5,apple:2,email:1,none:2}};
    return route.fulfill({json:{start,end,step:Math.floor((end-start+1)/3),samples:3,series,acquisition}});
  });
  await page.goto('/portal');
  const attention=page.waitForResponse('**/users/me/attention');
  await checkDrawer(page,async()=>{
    await attention;
    await expect(page.getByTestId('header-analytics')).toHaveCount(0);
  });
  trusted=true;
  const viewport=page.viewportSize();
  await page.setViewportSize({width:390,height:600});
  await checkDrawer(page,async()=>{
    const link=page.getByTestId('header-analytics');
    await expect(link).toBeInViewport({ratio:1});
    const scroll=page.getByTestId('portal-dialog-scroll');
    await expect(scroll.getByTestId('header-analytics')).toHaveCount(0);
    await scroll.evaluate(node=>{node.scrollTop=node.scrollHeight;});
    await expect(link).toBeInViewport({ratio:1});
  });
  if(viewport)await page.setViewportSize(viewport);
  await selectDrawerItem(page,'analytics');
  const chart=page.getByTestId('analytics-chart');
  await expect(chart.locator('svg path')).toHaveCount(1);
  const total=page.getByTestId('analytics-new-users');
  await expect(total).toHaveText('8');
  await expect(page.getByTestId('analytics-acquisition-chat')).toContainText('37.5%');
  await expect(page.getByTestId('analytics-acquisition-google')).toContainText('62.5%');
  await expect(page.getByTestId('analytics-acquisition-apple')).toContainText('Apple');
  await expect(page.getByTestId('analytics-acquisition-none')).toContainText('No verified login');
  expect(queries[0].get('metric')).toBe('live');
  expect(Number(queries[0].get('end'))-Number(queries[0].get('start'))).toBe(10079);
  await page.getByRole('button',{name:/Break down by/}).click();
  await page.getByRole('button',{name:'Country',exact:true}).click();
  await expect(chart.locator('svg path')).toHaveCount(10);
  await page.getByRole('button',{name:'1 hour',exact:true}).click();
  await expect.poll(()=>Number(queries.at(-1)?.get('end'))-Number(queries.at(-1)?.get('start'))).toBe(59);
  await page.getByRole('button',{name:/View all 11/}).click();
  const table=page.getByTestId('analytics-table');
  await expect(table.getByText('Japan',{exact:true})).toBeVisible();
  await expect(table.getByText('101',{exact:true})).toBeVisible();
  await expect(table.getByText('15',{exact:true})).toBeVisible();
  await expect(total).toHaveText('0');
  await expect(page.getByTestId('analytics-acquisition-none')).toContainText('—');
  await page.getByRole('button',{name:'Time range'}).click();
  await page.getByRole('button',{name:'Apply',exact:true}).click();
  await page.getByRole('button',{name:/Metric ·/}).click();
  await page.getByRole('button',{name:'Page views',exact:true}).click();
  await expect.poll(()=>queries.at(-1)?.get('dimension')).toBe('page');
});
