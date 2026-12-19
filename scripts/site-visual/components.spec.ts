import {test,expect} from '@playwright/test';
for(const [state,text] of Object.entries({
  guest:'Log in to see your streak',loading:'Loading…',error:'Daily progress unavailable',
  offline:'Offline',ready:'Daily grant ready',claimed:'is not available right now',
  boundary:'Reload the screen',graphics:'remaining',
})){
  test('component states · '+state,async({page,baseURL})=>{
    if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
    await page.goto('/portal?visual-case='+state);
    await expect(page.getByTestId('visual-case')).toContainText(text);
    if(state==='ready'){
      const card=page.getByTestId('join-code-share');
      for(const text of [/^ABC123YZ$/,/^Expires /]){
        const label=card.getByText(text);
        await expect(label).toBeInViewport({ratio:1});
        const box=(await card.boundingBox())!,line=(await label.boundingBox())!;
        expect(line.y+line.height).toBeLessThanOrEqual(box.y+box.height);
      }
    }
    if(state==='graphics')await expect(page.locator('svg').first()).toBeVisible();
  });
}

for(const state of ['boards','invalid','visitors','ranked','unranked']){
  test('shared rendering · '+state,async({page,baseURL})=>{
    if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
    await page.goto('/portal?visual-case='+state);
    const panel=page.getByTestId('visual-case');
    if(state==='invalid'){
      await expect(panel.getByRole('alert')).toBeVisible();
    }else if(state==='boards'){
      await expect(panel.locator('svg polyline').first()).toBeVisible();
      await expect(panel.locator('svg polygon').first()).toBeVisible();
      await panel.locator('svg').first().hover();
      await expect(panel.getByText('Next',{exact:true})).toBeVisible();
    }else if(state==='visitors'){
      await expect(panel.getByText('Continue to chats')).toBeVisible();
    }else if(state==='ranked'){
      await expect(panel.getByText('Player 12',{exact:true})).toBeVisible();
      await expect(panel.getByText('Player 11',{exact:true})).toHaveCount(0);
      await panel.getByRole('button',{name:'Show more'}).click({timeout:5000});
      await expect(panel.getByText('Player 11',{exact:true})).toBeVisible();
      await panel.getByRole('button',{name:'Show less'}).click({timeout:5000});
      await expect(panel.getByTestId('leaderboard-standing')).toContainText('#12');
    }else{
      await expect(panel.getByText('No ranked players yet.')).toBeVisible();
    }
  });
}

for(const [variant,message] of Object.entries({
  error:'Challenge unavailable',loading:'Loading…',failed:'Daily rankings unavailable',
  rejected:'Your ranked result could not be verified.',ranked:'Rank #2',
})){
  test('daily seed result · '+variant,async({page,baseURL})=>{
    if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
    await page.goto('/portal?visual-case=seed-'+variant);
    await expect(page.getByText(message).first()).toBeVisible();
    if(['ranked','rejected'].includes(variant)){
      await expect(page.getByText('This Daily Seed has ended.')).toBeVisible();
      await expect(page.getByTestId('daily-seed-banner')).toHaveCount(4);
    }
  });
}

for(const [mode,text] of Object.entries({
  'guest-store':'Log in to spend your tokens.',
  'guest-build':'Log in to start a conversation and see your previous requests.',
  'guest-matches':'Log in to see your matches',deleting:'Deleting… 3 of 5',failed:'2 could not be deleted',more:'Load more matches',
  declined:'Rematch declined.',handoff:'Turn complete',history:'Could not load move history.',
  sending:'Loading the match’s saved game version…',picker:'Laugh',reactions:'You',
})){
  test('platform messages · '+mode,async({page})=>{
    await page.goto('/portal?visual-case=platform-'+mode);
    const message=page.getByText(text).first();
    await expect(message).toBeVisible({timeout:5000});
    if(mode==='handoff'){
      await page.getByRole('button',{name:'Pass the device'}).click();
      await expect(page.getByRole('button',{name:'I’m ready'})).toBeVisible();
    }
    if(mode==='picker'){
      await page.getByTestId('reaction-pick-laugh').click();
      await expect(page.getByTestId('match-reactions')).toContainText('Ada');
    }
    if(mode==='reactions')await expect(page.getByTestId('match-reactions')).toContainText('Ada');
  });
}

for(const [mode,text] of Object.entries({
  'guest-approvals':'Log in','chat-guest':'Continue to chats','chat-guest-match':'Continue to chats',
  'chat-draft':'Attachment is no longer available.','chat-games':'Game suggestions unavailable',
  'chat-roster':'Loading…','chat-inbox':'Tic-tac-toe','chat-calls-error':'Call history unavailable',
})){
  test('chat and access states · '+mode,async({page})=>{
    await page.goto('/portal?visual-case=platform-'+mode);
    await expect(page.getByText(text).first()).toBeVisible({timeout:6000});
    if(mode==='chat-draft'){
      await expect(page.getByRole('button',{name:/Open match/})).toBeInViewport();
      await page.getByRole('button',{name:'Remove',exact:true}).click();
      await expect(page.getByText(text)).toBeHidden();
    }
    if(mode==='chat-games'){
      await expect(page.getByText('Waiting for others to join…')).toBeVisible();
      await expect(page.getByRole('button',{name:/Share Tic-tac-toe match/})).toBeVisible();
      await page.getByRole('button',{name:'Done',exact:true}).click();
      await expect(page.getByRole('textbox',{name:'Message',exact:true})).toBeVisible();
    }
  });
}
