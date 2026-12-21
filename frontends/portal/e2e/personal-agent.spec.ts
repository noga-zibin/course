import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {test,expect} from '@playwright/test';
import {expectTurnName,createUser,loginAs,uniqueName} from './helpers';

test('personal agent asks first, opens from Games and closes over the same board',async({page,request},info)=>{
  const player=await createUser(request,uniqueName('Agent player'));
  await loginAs(page,player);
  await page.route('**/storage/capabilities*',async route=>{
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),personal_agent:true}});
  });
  let sends=0,board:any;
  const releases:Array<()=>void>=[];
  const replies=[1,2].map(()=>new Promise<void>(resolve=>{releases.push(resolve);}));
  const history:{role:string;text:string}[]=[];
  await page.route('**/personal-agent',async route=>{
    if(route.request().method()==='POST'){
      expect(route.request().postDataJSON().consent).toBe(true);
      board=JSON.parse(route.request().postDataJSON().context).board;
      sends++;
      history.push({role:'user',text:route.request().postDataJSON().message});
      return route.fulfill({json:{history,busy:true,version:String(sends),action:null}});
    }
    if(history.at(-1)?.role==='user'){
      await replies[sends-1];
      history.push({role:'assistant',text:sends===1?'Try a short game.':'Try the center.'});
    }
    await route.fulfill({json:{history,busy:false,version:sends?String(sends):null,action:null}});
  });
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await page.getByTestId('agent-teaser').click();
  await expect(page.getByText(/Allow BuildPlay to share your requests/)).toBeVisible();
  expect(sends).toBe(0);
  await page.getByRole('button',{name:'Allow and continue'}).click();
  await expect(page.getByText(/Want help finding a game/)).toBeVisible();
  await page.getByPlaceholder('Ask me anything…').fill('What should I play?');
  await page.getByRole('button',{name:'Send',exact:true}).click();
  await expect(page.getByText('What should I play?',{exact:true})).toBeInViewport({ratio:1});
  try{
    await expect(page.getByText('Thinking…',{exact:true})).toBeInViewport({ratio:1});
  }finally{releases[0]();}
  await expect(page.getByText('Try a short game.')).toBeVisible();
  await page.getByRole('button',{name:'Close dialog'}).click();
  await page.goto('/portal#local');
  await page.getByRole('button',{name:'Pass and play',exact:true}).click();
  const cell=page.getByRole('button',{name:'Cell 1',exact:true});
  await expect(cell).toBeVisible();
  // Saving replaces the temporary local route with the permanent cloud address.
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  const url=page.url();
  // Pass and play has no remote player to chat with.
  const toolbar=page.getByTestId('match-floating-controls');
  await expect(toolbar.getByTestId('toolbar-match-chat')).toHaveCount(0);
  await expect(toolbar.getByTestId('toolbar-agent')).toBeInViewport({ratio:1});
  await page.getByTestId('toolbar-agent').click();
  await expect(page.getByText('Try a short game.')).toBeVisible();
  await page.getByPlaceholder('Ask me anything…').fill('Which move should I make?');
  await page.getByRole('button',{name:'Send',exact:true}).click();
  await expect(page.getByText('Which move should I make?',{exact:true})).toBeInViewport({ratio:1});
  try{
    await expect(page.getByText('Thinking…',{exact:true})).toBeInViewport({ratio:1});
  }finally{releases[1]();}
  await expect(page.getByText('Try the center.',{exact:true})).toBeInViewport({ratio:1});
  await expect.poll(()=>board?.move_count).toBe(0);
  expect(board).not.toHaveProperty('logicState');
  expect(board).not.toHaveProperty('single_player_state');
  await page.getByRole('button',{name:'Close dialog'}).click();
  await expect(cell).toBeVisible();
  await expectTurnName(page,player.display_name);
  await expect(cell).toBeInViewport({ratio:1});
  expect(page.url()).toBe(url);
  expect(sends).toBe(2);
  await page.screenshot({path:info.outputPath('agent-closed-board.png')});
});
