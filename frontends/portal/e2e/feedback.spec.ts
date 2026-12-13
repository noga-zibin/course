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
});
