import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {test,expect} from '@playwright/test';
import {confirmPassAndPlay,expectChatBubbles,expectTurnName,createUser,loginAs,uniqueName} from './helpers';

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
  const history:{role:string;text:string;stamp:number;report_ref?:string}[]=[];
  const stamps=await page.evaluate(()=>[1,0].map(daysAgo=>{
    const date=new Date();
    date.setDate(date.getDate()-daysAgo);
    return date.setHours(12,0,0,0);
  }));
  await page.route('**/personal-agent',async route=>{
    if(route.request().method()==='POST'){
      expect(route.request().postDataJSON().consent).toBe(true);
      board=JSON.parse(route.request().postDataJSON().context).board;
      sends++;
      history.push({role:'user',stamp:stamps[sends-1],text:route.request().postDataJSON().message});
      return route.fulfill({json:{history,busy:true,version:String(sends),action:null}});
    }
    if(history.at(-1)?.role==='user'){
      await replies[sends-1];
      history.push({role:'assistant',stamp:stamps[sends-1],report_ref:`private-reply-${sends}`,
        text:sends===1?'Try a short game.':'Try the center.'});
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
  await page.getByRole('button',{name:'Close dialog'}).click();
  // A failed lookup must not ask a returning player to grant consent again.
  let finishLookup!:()=>void;
  const pendingLookup=new Promise<void>(resolve=>{finishLookup=resolve;});
  await page.route('**/me/consents',async route=>{
    await pendingLookup;
    await route.fulfill({status:503,json:{detail:'Sharing preferences unavailable.'}});
  });
  const retry=page.getByRole('dialog').getByRole('button',{name:'Try again'});
  try{
    await page.getByTestId('agent-teaser').click();
    await expect(page.getByRole('dialog').getByText('Loading…',{exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByRole('button',{name:'Allow and continue'})).toHaveCount(0);
    await page.screenshot({path:info.outputPath('agent-consent-loading.png')});
  }finally{finishLookup();}
  await expect(retry).toBeVisible();
  await expect(page.getByRole('button',{name:'Allow and continue'})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('agent-consent-retry.png')});
  await page.unroute('**/me/consents');
  const message=page.getByPlaceholder('Ask me anything…');
  await retry.click().then(()=>message.waitFor());
  await message.fill('What should I play?');
  await page.getByRole('button',{name:'Send',exact:true}).click();
  await expect(page.getByText('What should I play?',{exact:true})).toBeInViewport({ratio:1});
  try{
    await expect(page.getByText('Thinking…',{exact:true})).toBeInViewport({ratio:1});
  }finally{releases[0]();}
  await expect(page.getByText('Try a short game.')).toBeVisible();
  await expect(page.getByTestId('agent-pinned-day')).toHaveText('Yesterday');
  await expectChatBubbles(page.getByText('What should I play?',{exact:true}),page.getByText('Try a short game.'));
  await page.getByRole('button',{name:'Close dialog'}).click();
  await page.goto('/portal#local');
  await page.getByRole('button',{name:'Pass and play',exact:true}).click();
  const setup=page.getByRole('dialog',{name:'Pass and play',exact:true});
  await expect(setup.getByRole('textbox',{name:'Player 1',exact:true})).toHaveValue(player.display_name);
  await expect(setup.getByRole('textbox',{name:'Player 2',exact:true})).toBeFocused();
  await expect(setup.getByRole('button',{name:'Start match',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('agent-pass-and-play-setup.png')});
  await confirmPassAndPlay(page);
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
  await expect(page.getByTestId('agent-history').getByRole('heading')).toHaveText(['Today']);
  await info.attach('Personal agent conversation',{body:await page.screenshot(),contentType:'image/png'});
  const reportButton=page.getByRole('button',{name:'Report an agent reply',exact:true});
  await expect(reportButton).toHaveCount(1);
  await expect(reportButton).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Report this reply',exact:true})).toHaveCount(0);
  await page.route('**/bug-reports',route=>route.fulfill({status:201,json:{id:'agent-reply-report-fixture',status:'open'}}));
  await reportButton.click();
  const report=page.getByRole('dialog',{name:'Report an agent reply',exact:true});
  const concern=report.getByRole('textbox',{name:'Concern about the reply'});
  const sendReport=report.getByRole('button',{name:'Send report',exact:true});
  await expect(report.getByText(/Tell us which reply concerned you and why/)).toBeVisible();
  await expect(sendReport).toBeDisabled();
  await expect(report.getByRole('img')).toHaveCount(0);
  await concern.fill('The second suggestion did not explain how it chose the move.');
  await expect(concern).toBeFocused();
  await concern.press('Escape');
  await expect(page.getByText('Try the center.',{exact:true})).toBeVisible();
  await reportButton.click();
  await expect(concern).toHaveValue('The second suggestion did not explain how it chose the move.');
  const received=page.waitForRequest(request=>request.method()==='POST'&&new URL(request.url()).pathname==='/bug-reports');
  await sendReport.click();
  // Collect the gallery controls and pixels after the form switches to the receipt.
  await report.getByRole('button',{name:'Allow and send'}).click()
    .then(()=>expect(report.getByText('Thanks! Your report was sent.')).toBeVisible());
  const payload=(await received).postDataJSON();
  expect(payload).toMatchObject({
    text:'The second suggestion did not explain how it chose the move.',
    screenshot:null,
    diagnostics:{context:{reportSource:'personal-agent'}},
  });
  expect(JSON.stringify(payload)).not.toMatch(/private-reply-|Try the center\./);
  await expect(concern).toHaveCount(0);
  await expect(report.getByRole('button',{name:'View conversation',exact:true})).toBeInViewport({ratio:1});
  await info.attach('Personal agent report confirmation',{body:await page.screenshot(),contentType:'image/png'});
  await report.getByRole('button',{name:'Close',exact:true}).click();
  await expect(page.getByText('Try the center.',{exact:true})).toBeVisible();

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
