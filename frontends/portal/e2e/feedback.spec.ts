import {expect,test} from '@playwright/test';
import {createUser,E2E_ADMIN_HEADERS,loginAs,selectDrawerItem,uniqueName} from './helpers';

test('feedback conversation can be reopened from its notification',async({baseURL,page,request})=>{
  if(!baseURL||!['localhost','127.0.0.1'].includes(new URL(baseURL).hostname))throw new Error('Loopback fixture required.');
  const user=await createUser(request,uniqueName('Feedback'));
  await loginAs(page,user);
  await page.goto('/portal');
  await selectDrawerItem(page,'feedback');
  await page.getByRole('textbox',{name:'New feedback'}).fill('Please make the status easier to read.');
  const sent=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname==='/bug-reports');
  await page.getByRole('button',{name:'Submit feedback',exact:true}).click();
  const {id}=await (await sent).json();
  await expect(page.getByText('Please make the status easier to read.',{exact:true})).toBeVisible();
  await page.getByRole('textbox',{name:'Reply to this report'}).fill('This happens on the small screen.');
  const saved=page.waitForResponse(r=>r.request().method()==='POST'&&new URL(r.url()).pathname==='/me/feedback/'+id+'/messages');
  await page.getByRole('button',{name:'Send reply',exact:true}).click();
  expect((await saved).ok()).toBeTruthy();
  await expect(page.getByRole('textbox',{name:'Reply to this report'})).toHaveValue('');
  await expect(page.getByText('This happens on the small screen.',{exact:true})).toBeVisible();
  const path='/admin/bug-reports/'+id;
  const report=await (await request.get(path,{headers:E2E_ADMIN_HEADERS})).json();
  const update=await request.post(path+'/status',{headers:E2E_ADMIN_HEADERS,data:{
    status:'handling',resolution:'Private review',expected_status:report.status,expected_updated_at:report.updated_at,
    feedback:{run:crypto.randomUUID(),state:'pending',score:2,rationale:'Readability',message:'We reproduced the small-screen issue.'}
  }});
  expect(update.ok(),await update.text()).toBeTruthy();
  await page.goto('/portal');
  await page.getByTestId('toolbar-notifications').click();
  await page.getByRole('dialog').getByRole('button',{name:/Investigation update.*We reproduced the small-screen issue/}).click();
  await expect(page).toHaveURL(new RegExp('feedback='+id+'$'));
  await expect(page.getByText('We reproduced the small-screen issue.',{exact:true})).toBeVisible();
  await expect(page.getByText('Private review',{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Delete conversation',exact:true}).click();
  const dialog=page.getByRole('dialog');
  await dialog.getByRole('button',{name:'Cancel',exact:true}).click();
  await expect(page.getByRole('textbox',{name:'Reply to this report'})).toBeVisible();
  await page.getByRole('button',{name:'Delete conversation',exact:true}).click();
  await dialog.getByRole('button',{name:'Delete conversation',exact:true}).click();
  await expect(page.getByText('No feedback yet.',{exact:true})).toBeVisible();
  const archived=await (await request.get(path,{headers:E2E_ADMIN_HEADERS})).json();
  expect(archived.status).toBe('deleted');
});

test('feedback groups actionable conversations and keeps a long thread reply above the keyboard',async({page,request})=>{
  const user=await createUser(request,uniqueName('Feedback reader'));
  const rows=[
    {id:'1'.repeat(32),title:'Finished report',state:'verified',created_at:'2026-10-03T10:00:00Z'},
    {id:'2'.repeat(32),title:'Independent investigation',state:'pending_verification',created_at:'2026-10-02T10:00:00Z'},
    {id:'3'.repeat(32),title:'Waiting on my answer',state:'pending_user',created_at:'2026-10-01T10:00:00Z'},
  ];
  const selected=rows[2],path='/me/feedback/'+selected.id;
  const events=Array.from({length:12},(_,i)=>({id:String(i),role:'agent',at:'2026-10-01T11:00:00Z',
    state:'pending',text:'Investigation update '+i+' '+('Checked the reported behavior. '.repeat(10))}));
  await page.route('**/me/feedback',route=>route.fulfill({json:{trusted:false,owner:false,items:rows}}));
  await page.route('**'+path,route=>route.fulfill({json:{...selected,text:selected.title,milestones:[],screenshot:null}}));
  await page.route('**'+path+'/events?*',route=>route.fulfill({json:{items:events.slice(Number(new URL(route.request().url()).searchParams.get('after'))),total:events.length,state:selected.state}}));
  await page.route('**'+path+'/messages',route=>route.fulfill({json:{status:'accepted'}}));
  await loginAs(page,user);
  await page.setViewportSize({width:390,height:844});
  await page.goto('/portal#feedback');
  const attention=page.getByText('Needs your attention',{exact:true}),progress=page.getByText('In progress',{exact:true}),finished=page.getByText('Finished',{exact:true});
  await expect(attention).toBeVisible();
  expect((await attention.boundingBox())!.y).toBeLessThan((await progress.boundingBox())!.y);
  expect((await progress.boundingBox())!.y).toBeLessThan((await finished.boundingBox())!.y);
  await page.getByRole('button',{name:/Waiting on my answer/}).click();
  const input=page.getByRole('textbox',{name:'Reply to this report'}),send=page.getByRole('button',{name:'Send reply',exact:true});
  await input.fill('It worked.');
  // A mobile browser reduces the visible viewport when the software keyboard opens.
  await page.setViewportSize({width:390,height:405});
  await expect.poll(async()=>(await input.boundingBox())!.y).toBeLessThan(175);
  const rect=(await send.boundingBox())!;
  expect(rect.y+rect.height).toBeLessThanOrEqual(405);
  const saved=page.waitForRequest(r=>r.method()==='POST'&&new URL(r.url()).pathname===path+'/messages');
  await send.click();
  expect((await saved).postDataJSON().text).toBe('It worked.');
});
