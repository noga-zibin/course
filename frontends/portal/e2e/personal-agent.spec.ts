import {test,expect} from '@playwright/test';
import {createUser,loginAs,uniqueName} from './helpers';

test('personal agent asks first, opens from Games and closes over the same board',async({page,request})=>{
  await loginAs(page,await createUser(request,uniqueName('Agent player')));
  await page.route('**/storage/capabilities*',async route=>{
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),personal_agent:true}});
  });
  let sends=0,board:any;
  await page.route('**/personal-agent',async route=>{
    if(route.request().method()==='POST'){
      expect(route.request().postDataJSON().consent).toBe(true);
      board=JSON.parse(route.request().postDataJSON().context).board;
      sends++;
    }
    await route.fulfill({json:{history:sends?[{role:'assistant',text:'Try a short game.'}]:[],busy:false,action:null}});
  });
  await page.goto('/portal');
  await page.getByTestId('agent-teaser').click();
  await expect(page.getByText(/Allow BuildPlay to share your requests/)).toBeVisible();
  expect(sends).toBe(0);
  await page.getByRole('button',{name:'Allow and continue'}).click();
  await expect(page.getByText(/Want help finding a game/)).toBeVisible();
  await page.getByPlaceholder('Ask me anything…').fill('What should I play?');
  await page.getByRole('button',{name:'Send',exact:true}).click();
  await expect(page.getByText('Try a short game.')).toBeVisible();
  await page.getByRole('button',{name:'Close dialog'}).click();
  await page.goto('/portal#local');
  await page.getByRole('button',{name:'Pass and play',exact:true}).click();
  const cell=page.getByRole('button',{name:'Cell 1',exact:true});
  await expect(cell).toBeVisible();
  // Saving replaces the temporary local route with the permanent cloud address.
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  const url=page.url();
  await expect(page.getByTestId('match-floating-controls').getByRole('button')).toHaveCount(14);
  await page.getByTestId('toolbar-agent').click();
  await expect(page.getByText('Try a short game.')).toBeVisible();
  await page.getByPlaceholder('Ask me anything…').fill('Which move should I make?');
  await page.getByRole('button',{name:'Send',exact:true}).click();
  await expect.poll(()=>board?.move_count).toBe(0);
  expect(board).not.toHaveProperty('logicState');
  expect(board).not.toHaveProperty('single_player_state');
  await page.getByRole('button',{name:'Close dialog'}).click();
  await expect(cell).toBeVisible();
  expect(page.url()).toBe(url);
  expect(sends).toBe(2);
});
