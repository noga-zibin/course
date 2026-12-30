import {expect,test} from '@playwright/test';
import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {showFully,checkDrawer,createUser,loginAs,selectDrawerItem,uniqueName} from './helpers';

test('trusted analytics starts with live users and expands all series in the table',async({page,request},info)=>{
  const user=await createUser(request,uniqueName('Analytics'));
  await loginAs(page,user);
  await stubAccountCatalog(page.context());
  await page.clock.setFixedTime(new Date('2026-12-19T12:00:00Z'));
  let trusted=false;
  await page.route('**/users/me/attention',route=>route.fulfill({json:{matches:0,feedback:0,...(trusted?{approvals:0}:{})}}));
  const queries:URLSearchParams[]=[];
  await page.route('**/users/me/analytics?*',route=>{
    const params=new URL(route.request().url()).searchParams;
    queries.push(params);
    const start=Number(params.get('start')),end=Number(params.get('end'));
    const names=params.get('dimension')==='country'?['US','CA','FR','ES','IT','GB','DE','AU','NZ','CN','JP']:
      params.get('dimension')==='page'?['games','matches']:['all'];
    // Identical country paths hide nine colors and make isolation look like a recolor.
    const series=names.map((label,index)=>{
      const points=params.get('dimension')==='country'?[21-index*2,24-index*2,22-index*2]:[1,4,2];
      return {label,total:111-index,unique:25-index,...(index<10?{points}:{})};
    });
    const acquisition=end-start===59?
      {total:0,sources:{direct:0,chat:0,match:0},logins:{none:0}}:
      {total:8,sources:{direct:4,chat:3,match:1},logins:{google:5,apple:2,email:1,none:2}};
    return route.fulfill({json:{start,end,step:Math.floor((end-start+1)/3),samples:3,series,acquisition}});
  });
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const attention=page.waitForResponse('**/users/me/attention');
  await checkDrawer(page,async()=>{
    await attention;
    await expect(page.getByTestId('header-analytics')).toHaveCount(0);
    await expect(page.getByTestId('trusted-drawer-items')).toHaveCount(0);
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
  // The shared heading pushes the bottom of the initial graph below the fold.
  await showFully(page.getByTestId('analytics-plot'));
  const total=page.getByTestId('analytics-new-users');
  const acquisition=page.getByTestId('analytics-acquisition');
  const logins=page.getByTestId('analytics-logins');
  await showFully(acquisition);
  await expect(total).toHaveText('8');
  await expect(page.getByTestId('analytics-acquisition-chat')).toContainText('37.5%');
  await showFully(logins);
  await expect(page.getByTestId('analytics-acquisition-google')).toContainText('62.5%');
  await expect(page.getByTestId('analytics-acquisition-apple')).toContainText('Apple');
  await expect(page.getByTestId('analytics-acquisition-none')).toContainText('No verified login');
  expect(queries[0].get('metric')).toBe('live');
  expect(Number(queries[0].get('end'))-Number(queries[0].get('start'))).toBe(10079);
  await page.getByRole('button',{name:/Break down by/}).click();
  await page.getByRole('button',{name:'Country',exact:true}).click();
  await expect(chart.locator('svg path')).toHaveCount(10);
  await showFully(chart);
  const canada=page.getByTestId('analytics-series-CA');
  await canada.click();
  await expect(chart.locator('svg path')).toHaveCount(1);
  await showFully(chart);
  const china=page.getByTestId('analytics-series-CN');
  await showFully(china);
  await expect(china).toBeInViewport({ratio:1});
  await canada.click();
  await expect(chart.locator('svg path')).toHaveCount(10);
  await page.getByRole('button',{name:'1 hour',exact:true}).click();
  await expect.poll(()=>Number(queries.at(-1)?.get('end'))-Number(queries.at(-1)?.get('start'))).toBe(59);
  await showFully(chart);
  const table=page.getByTestId('analytics-table');
  const firstCountry=table.getByText('United States',{exact:true});
  const viewAll=page.getByRole('button',{name:/View all 11/});
  await showFully(viewAll);
  await expect(viewAll).toBeInViewport({ratio:1});
  await viewAll.click()
    .then(()=>firstCountry.scrollIntoViewIfNeeded());
  await expect(firstCountry).toBeInViewport({ratio:1});
  const lastCountry=table.getByText('Japan',{exact:true});
  await lastCountry.scrollIntoViewIfNeeded();
  await expect(lastCountry).toBeInViewport({ratio:1});
  await expect(table.getByText('101',{exact:true})).toBeVisible();
  await expect(table.getByText('15',{exact:true})).toBeVisible();
  await showFully(acquisition);
  await expect(total).toHaveText('0');
  await showFully(logins);
  await expect(page.getByTestId('analytics-acquisition-none')).toContainText('—');
  await page.getByRole('button',{name:'Time range'}).click();
  await page.getByRole('button',{name:'Apply',exact:true}).click();
  await page.getByRole('button',{name:/Metric ·/}).click();
  const picker=page.getByRole('dialog',{name:'Metric',exact:true});
  await expect(picker.getByRole('button',{name:'New website visitor funnel',exact:true})).toBeInViewport();
  const challenge=picker.getByRole('button',{name:'Daily Challenge',exact:true});
  const challengeFinish=picker.getByRole('button',{name:'Daily Challenge · Verified challenge finishes',exact:true});
  await expect(challenge).toHaveAttribute('aria-expanded','false');
  await expect(challengeFinish).toHaveCount(0);
  await showFully(challenge);
  await page.screenshot({path:info.outputPath('analytics-metric-groups-collapsed.png')});
  await challenge.click();
  await showFully(challengeFinish);
  await page.screenshot({path:info.outputPath('analytics-daily-challenge-metrics.png')});
  await challenge.click();
  const pageViews=picker.getByRole('button',{name:'Page views',exact:true});
  await pageViews.click();
  await expect(pageViews).toHaveAttribute('aria-expanded','true');
  const calls=picker.getByRole('button',{name:'Page views · Calls',exact:true});
  await showFully(calls);
  await page.screenshot({path:info.outputPath('analytics-page-view-metrics.png')});
  await calls.click();
  await expect.poll(()=>queries.at(-1)?.get('metric')).toBe('page/calls');
  await showFully(page.getByTestId('analytics-plot').getByText('Page views · Calls',{exact:true}));
  await expect(firstCountry).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('analytics-calls-table.png')});
  await page.getByRole('button',{name:/Metric ·/}).click();
  await expect(pageViews).toHaveAttribute('aria-expanded','true');
  await expect(calls).toHaveAttribute('aria-pressed','true');
  await picker.getByRole('button',{name:'Page views · Total',exact:true}).click();
  await expect.poll(()=>queries.at(-1)?.get('dimension')).toBe('page');
  await showFully(table);
  await expect(table.getByText('Games',{exact:true})).toBeInViewport({ratio:1});
  await expect(table.getByText('Matches',{exact:true})).toBeInViewport({ratio:1});
});

test('trusted drawer keeps Analytics visible when capabilities are stale and the menu scrolls',async({page,request,isMobile,browserName})=>{
  const user=await createUser(request,uniqueName('Menu'));
  await loginAs(page,user);
  await page.route('**/storage/capabilities',async route=>{
    const response=await route.fetch(),settings=await response.json();
    delete settings.portal_analytics;
    await route.fulfill({response,json:settings});
  });
  await page.route('**/users/me/attention',route=>route.fulfill({json:{matches:0,feedback:0,approvals:0}}));
  await page.route('**/me/feedback-approvals',route=>route.fulfill({json:{items:[]}}));
  await page.setViewportSize({width:390,height:844});
  const empty=page.getByText('No feedback awaiting approval.',{exact:true});
  await page.goto('/portal#approvals').then(()=>empty.waitFor());
  await expect(empty).toBeInViewport({ratio:1});
  await page.screenshot({path:test.info().outputPath('trusted-drawer-empty-approvals.png')});
  await checkDrawer(page,async()=>{
    const analytics=page.getByTestId('header-analytics');
    const approvals=page.getByTestId('header-approvals');
    await expect(approvals).toHaveAttribute('aria-current','page');
    await expect(analytics).toBeInViewport({ratio:1});
    const drawer=page.getByTestId('portal-drawer');
    const close=drawer.getByRole('button',{name:'Close dialog',exact:true});
    const top=(await drawer.boundingBox())!.y;
    expect((await close.boundingBox())!.y-top).toBeLessThan(25);
    const scroll=page.getByTestId('portal-dialog-scroll');
    const trusted=page.getByTestId('trusted-drawer-items');
    await expect(trusted.getByRole('button')).toHaveText(['Approvals','Analytics']);
    await expect(scroll.getByTestId('header-approvals')).toHaveCount(0);
    await expect(scroll.getByTestId('header-analytics')).toHaveCount(0);
    async function checkFooter(){
      await expect(approvals).toBeInViewport({ratio:1});
      await expect(analytics).toBeInViewport({ratio:1});
      const [menu,list,first,last]=await Promise.all([drawer,scroll,approvals,analytics].map(row=>row.boundingBox()));
      expect(first!.y-list!.y-list!.height).toBeGreaterThan(5);
      expect(last!.y-first!.y-first!.height).toBeCloseTo(5,0);
      expect(menu!.y+menu!.height-last!.y-last!.height).toBeLessThan(25);
      return [first!.y,last!.y];
    }
    await checkFooter();
    await test.info().attach('Trusted menu',{body:await drawer.screenshot(),contentType:'image/png'});
    // The consolidated drawer has fewer rows. Keep a full swipe's worth
    // of overflow above the fixed approvals and analytics controls.
    await page.setViewportSize({width:390,height:480});
    await expect.poll(()=>scroll.evaluate(node=>node.scrollHeight-node.clientHeight)).toBeGreaterThan(100);
    const thumb=page.getByTestId('drawer-scroll-position');
    if(isMobile)await expect(thumb).toBeVisible();
    const start=await checkFooter();
    await test.info().attach('Short trusted menu',{body:await drawer.screenshot(),contentType:'image/png'});
    if(isMobile&&browserName==='chromium'){
      const session=await page.context().newCDPSession(page);
      const box=(await scroll.boundingBox())!;
      const finger=(fraction:number)=>[{x:box.x+100,y:box.y+box.height*fraction,id:1}];
      await session.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:finger(0.95)});
      for(let step=1;step<=9;step++){
        await session.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:finger(0.95-step/10)});
        await page.waitForTimeout(16);
      }
      await session.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
      await session.detach();
    }else await scroll.evaluate(node=>{node.scrollTop=node.scrollHeight;});
    await expect(page.getByTestId('header-account')).toBeInViewport({ratio:1});
    expect(await checkFooter()).toEqual(start);
    if(isMobile)await expect.poll(()=>thumb.evaluate(node=>node.offsetTop)).toBeGreaterThan(10);
  });
});


test('analytics series selection isolates, combines and restores lines',async({page,request,isMobile},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Series')));
  await page.clock.setFixedTime(new Date('2026-12-19T12:00:00Z'));
  const ranges:number[]=[];
  await page.route('**/users/me/analytics?*',route=>{
    const params=new URL(route.request().url()).searchParams;
    const start=Number(params.get('start')),end=Number(params.get('end'));
    ranges.push(end-start+1);
    const series=params.get('dimension')==='platform'?[
      {label:'android',total:16,unique:8,points:[4,8,4]},
      {label:'web',total:6,unique:2,points:[2,2,2]},
      {label:'ios',total:1,unique:1,points:[null,null,1]},
    ]:[{label:'all',total:23,unique:11,points:[6,10,7]}];
    return route.fulfill({json:{start,end,step:Math.ceil((end-start+1)/3),samples:3,series}});
  });
  const chart=page.getByTestId('analytics-chart'),paths=chart.locator('svg path');
  await page.goto('/portal#analytics').then(()=>expect(paths).toHaveCount(1));
  await page.getByRole('button',{name:/Break down by/}).click();
  await page.getByRole('button',{name:'Platform',exact:true}).click();
  const web=page.getByTestId('analytics-series-web'),android=page.getByTestId('analytics-series-android');
  const plot=page.getByTestId('analytics-plot');
  await expect(paths).toHaveCount(3);
  const beforeSelection=ranges.length;
  const webColor=await paths.nth(1).getAttribute('stroke');
  const webRow={position:{x:110,y:158}};
  await plot.scrollIntoViewIfNeeded();
  await expect(chart).toBeInViewport({ratio:1});
  await expect(web).toBeInViewport({ratio:1});
  if(!isMobile){
    const box=(await chart.boundingBox())!;
    await page.mouse.move(box.x+110,box.y+158);
    await page.mouse.down();
    await page.mouse.move(box.x+220,box.y+158,{steps:5});
    await page.mouse.up();
    await expect(paths).toHaveCount(3);
  }
  // The horizontal Web line is at 2 on an axis from 0 to 8.
  if(isMobile)await chart.tap(webRow);else await chart.click(webRow);
  await expect(paths).toHaveCount(1);
  await expect(paths).toHaveAttribute('stroke',webColor!);
  await expect(web).toHaveAttribute('aria-pressed','true');
  await expect(android).toHaveAttribute('aria-pressed','false');
  await expect(chart.locator('svg text').filter({hasText:/^8$/})).toHaveCount(0);
  // A line and its selected legend chip can disappear in a layout thumbnail.
  await expect(plot).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('series-web.png')});
  await android.click();
  await expect(paths).toHaveCount(2);
  await expect(paths.nth(1)).toHaveAttribute('stroke',webColor!);
  await expect(android).toHaveAttribute('aria-pressed','true');
  await expect(web).toHaveAttribute('aria-pressed','true');
  await test.info().attach('Selected series',{body:await plot.screenshot(),contentType:'image/png'});
  await page.screenshot({path:info.outputPath('series-web-android.png')});
  if(isMobile)await web.tap();else await web.press('Enter');
  await expect(paths).toHaveCount(1);
  await expect(android).toHaveAttribute('aria-pressed','true');
  await expect(web).toHaveAttribute('aria-pressed','false');
  await page.screenshot({path:info.outputPath('series-android.png')});
  expect(ranges).toHaveLength(beforeSelection);
  // Wait for the new buckets before scrolling. Loading the shorter range
  // can reset the scroll offset and leave the legend below the phone fold.
  await page.getByRole('button',{name:'Zoom in',exact:true}).click()
    .then(()=>expect.poll(()=>ranges.at(-1)).toBe(5040))
    .then(()=>expect(plot).toContainText('Peak live users per 28 hours'))
    .then(()=>showFully(plot));
  await expect(android).toHaveAttribute('aria-pressed','true');
  await expect(paths).toHaveCount(1);
  await page.screenshot({path:info.outputPath('series-zoomed.png')});
  await page.getByRole('button',{name:'Table',exact:true}).click();
  const table=page.getByTestId('analytics-table');
  await table.scrollIntoViewIfNeeded();
  await expect(table).toBeInViewport({ratio:1});
  await expect(table.getByText('iOS',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('series-table.png')});
  await page.getByRole('button',{name:'Graph',exact:true}).click();
  await expect(paths).toHaveCount(1);
  await plot.scrollIntoViewIfNeeded();
  await expect(web).toBeInViewport({ratio:1});
  await android.click();
  await expect(paths).toHaveCount(3);
  await expect(android).toHaveAttribute('aria-pressed','false');
  await expect(plot).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('series-restored.png')});
});

test.describe('analytics date ranges',()=>{
  test.use({timezoneId:'America/New_York'});
  test('Apply accepts local dates, future ends, and ranges beyond a week',async({page,request})=>{
    await loginAs(page,await createUser(request,uniqueName('Range')));
    await page.clock.setFixedTime(new Date('2026-12-19T10:06:00-05:00'));
    const ranges:number[][]=[];
    await page.route('**/users/me/analytics?*',route=>{
      const params=new URL(route.request().url()).searchParams;
      const start=Number(params.get('start')),end=Number(params.get('end'));
      ranges.push([start,end]);
      const step=end-start>=15*1440?1440:60;
      const points=Array.from({length:Math.ceil((end-start+1)/step)},(_,i)=>i%7);
      const series=[{label:'all',total:937,unique:58,points}];
      const acquisition={total:points.length,sources:{direct:points.length},logins:{google:points.length}};
      return route.fulfill({json:{start,end,step,samples:points.length,series,acquisition,estimated_unique:true}});
    });
    await page.goto('/portal#analytics').then(()=>page.getByTestId('analytics-chart').locator('svg path').first().waitFor());
    const range=page.getByRole('button',{name:'Time range',exact:true});
    const start=page.getByLabel('From',{exact:true}),end=page.getByLabel('To',{exact:true});
    const apply=page.getByRole('button',{name:'Apply',exact:true});
    const minutes=(value:string)=>Date.parse(value)/60000;
    await range.click();
    await start.fill('2026-12-18T10:06');
    await end.fill('2026-12-19T22:05');
    await expect(apply).toBeEnabled();
    await apply.click();
    await expect.poll(()=>ranges.at(-1)).toEqual([minutes('2026-12-18T15:06Z'),minutes('2026-12-20T03:05Z')]);
    await range.click();
    await end.fill('2025-08-31T23:59');
    await expect(apply).toBeDisabled();
    await expect(apply).toBeInViewport({ratio:1});
    await start.fill('2025-08-01T00:00');
    await apply.click();
    await expect.poll(()=>ranges.at(-1)).toEqual([minutes('2025-08-01T04:00Z'),minutes('2025-09-01T03:59Z')]);
    await expect(range).toContainText('2025');
    const plot=page.getByTestId('analytics-plot');
    await expect(plot).toContainText('Peak live users per 1 day');
    await expect(page.getByTestId('analytics-new-users')).toHaveText('31');
    await expect(page.getByTestId('analytics-acquisition-google')).toContainText('31');
    await plot.scrollIntoViewIfNeeded();
    await expect(plot).toBeInViewport({ratio:1});
    await test.info().attach('Monthly graph',{body:await plot.screenshot(),contentType:'image/png'});
    await page.getByRole('button',{name:'Table',exact:true}).click();
    const table=page.getByTestId('analytics-table');
    await table.scrollIntoViewIfNeeded();
    await expect(table.getByText('937',{exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByText('Unique user counts are estimates.')).toBeInViewport({ratio:1});
    const google=page.getByTestId('analytics-acquisition-google');
    await google.scrollIntoViewIfNeeded();
    await expect(google).toBeInViewport({ratio:1});
    await page.getByRole('button',{name:'Graph',exact:true}).click();
    await page.getByRole('button',{name:'Zoom out',exact:true}).click();
    await expect.poll(()=>ranges.at(-1)![1]-ranges.at(-1)![0]+1).toBe(62*1440);
    await showFully(plot);
    await expect(page.getByTestId('analytics-chart')).toBeInViewport({ratio:1});
  });
});
