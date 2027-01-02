import {test,expect} from '@playwright/test';
import {showFully} from './helpers';

test.beforeEach(({page})=>{
  page.setDefaultTimeout(8000);
  page.on('pageerror',error=>console.warn('Visual component page error',error.stack||error.message));
});
for(const [state,text] of Object.entries({
  guest:'Log in to see your streak',loading:'Loading…',error:'Daily progress unavailable',
  offline:'Offline',ready:'Streak milestones',claimed:'Streak milestones',
  boundary:'Reload the screen',graphics:'remaining',
})){
  test('component states · '+state,async({page,baseURL},info)=>{
    if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
    await page.goto('/portal?visual-case='+state);
    await expect(page.getByTestId('visual-case')).toContainText(text);
    if(state==='offline'){
      await expect(page.getByTestId('page-title')).toHaveText('Challenges');
      await expect(page.getByTestId('page-title')).toBeInViewport({ratio:1});
      await expect(page.getByTestId('daily-panel').getByText('Offline',{exact:true})).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('challenges-offline.png')});
    }
    if(state==='ready')await expect(page.getByText('Allow and send',{exact:true})).toHaveCount(0);
    if(state==='ready'||state==='claimed'){
      await expect(page.getByText('Streak milestones',{exact:true})).toBeVisible();
      const reward=state==='ready'?page.getByRole('button',{name:'Claim',exact:true}):page.getByText('Claimed',{exact:true});
      await reward.scrollIntoViewIfNeeded();
      await expect(reward).toBeInViewport({ratio:1});
      const play=page.getByTestId('daily-seed-play');
      // The tablet can fit the button exactly while cropping the card border.
      await showFully(page.getByTestId('daily-seed-card'));
      await expect(play).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('challenge-card-'+state+'.png')});
    }
    if(state==='error'){
      await expect(page.getByText('Streak milestones unavailable',{exact:true})).toBeVisible();
      await expect(page.getByText('Challenge unavailable',{exact:true})).toBeVisible();
    }
    await expect(page.getByTestId('visual-case')).not.toContainText(/is not a function|is undefined|TypeError:/);
    if(state==='graphics')await expect(page.locator('svg').first()).toBeVisible();
  });
}

for(const state of ['boards','invalid','visitors','ranked','unranked']){
  test('shared rendering · '+state,async({page,baseURL},info)=>{
    if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
    const panel=page.getByTestId('visual-case');
    if(state==='boards'){
      // The spinner can disappear between collecting controls and taking
      // their screenshot. Keep it mounted until both have been recorded.
      let release!:()=>void;
      let held=false;
      const ready=new Promise<void>(resolve=>{release=resolve;});
      await page.exposeFunction('__bpHoldFirstScene',()=>{held=true;return ready;});
      const loading=panel.getByRole('progressbar',{name:'Loading game board',exact:true});
      try{
        await page.goto('/portal?visual-case=boards').then(()=>expect.poll(()=>held).toBe(true));
        await expect(loading).toBeVisible();
        await expect(loading).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath('board-loading.png')});
      }finally{release();}
      await expect(loading).toHaveCount(0);
    }else{
      await page.goto('/portal?visual-case='+state);
    }
    if(state==='invalid'){
      await expect(panel.getByRole('alert')).toBeVisible();
    }else if(state==='boards'){
      await expect(panel.locator('svg polyline').first()).toBeVisible();
      await expect(panel.locator('svg polygon').first()).toBeVisible();
      const destination=panel.getByText('Next',{exact:true});
      await expect(destination).toBeVisible();
      await expect(destination).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('board-ready.png')});
      // On short desktop viewports, hovering the canvas scrolls the clock
      // into view. Keep that view as well as the controls above the board.
      await panel.locator('svg').first().hover();
      await expect(destination).toBeVisible();
      await expect(panel.locator('svg image').first()).toBeVisible();
      const clock=panel.locator('svg text').filter({hasText:/^\d+:\d{2}$/});
      await expect(clock).toBeVisible();
      await expect(clock).toBeInViewport({ratio:1});
      expect(await panel.evaluate(node=>node.scrollHeight-node.clientHeight)).toBe(0);
      if(await page.evaluate(()=>navigator.maxTouchPoints>0)){
        const box=await destination.boundingBox();
        await page.touchscreen.tap(box!.x+box!.width/2,box!.y+box!.height/2);
        await expect(panel.getByText('P',{exact:true})).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath('board-preview.png')});
      }else{
        await page.screenshot({path:info.outputPath('board-clock.png')});
      }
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
    const leaderboard=['loading','failed'].includes(variant)
      ? page.getByRole('dialog',{name:'Daily Challenge leaderboard',exact:true}) : null;
    // The modal can paint its children before it exposes the dialog role.
    const result=(leaderboard??page).getByText(message).first();
    await page.goto('/portal?visual-case=seed-'+variant).then(()=>expect(result).toBeVisible());
    if(leaderboard){
      const title=leaderboard.getByRole('heading',{name:'Daily Challenge leaderboard'});
      const close=leaderboard.getByRole('button',{name:'Close dialog',exact:true});
      await expect(result).toBeInViewport({ratio:1});
      await expect(title).toBeInViewport({ratio:1});
      await expect(close).toBeInViewport({ratio:1});
      const [heading,button]=await Promise.all([title.boundingBox(),close.boundingBox()]);
      expect(button!.x).toBeGreaterThanOrEqual(heading!.x+heading!.width);
      expect(Math.abs(button!.y+button!.height/2-heading!.y-heading!.height/2)).toBeLessThan(2);
    }
    if(['ranked','rejected'].includes(variant)){
      await expect(page.getByText('This Daily Challenge has ended.')).toBeVisible();
      await expect(page.getByTestId('daily-seed-banner')).toHaveCount(4);
    }
  });
}

for(const [mode,text] of Object.entries({
  'guest-store':'Log in to spend your tokens.',
  'guest-build':'Log in to start a conversation and see your previous requests.',
  'guest-matches':'Log in to see your matches',deleting:'Deleting… 3 of 5',failed:'2 could not be deleted',more:'Load more matches',
  partial:'Deleted 1 match. 1 match could not be deleted and is still in your list.',
  'one-failure':'Deleted 2 matches. 1 match could not be deleted and is still in your list.',
  'one-success':'Deleted 1 match. 2 could not be deleted and are still in your list.',
  declined:'Rematch declined.',handoff:'Turn complete',history:'Could not load move history.',
  sending:'Loading the match’s saved game version…',picker:'Laugh',reactions:'You',
})){
  test('platform messages · '+mode,async({page})=>{
    await page.goto('/portal?visual-case=platform-'+mode);
    const message=page.getByText(text).first();
    await expect(message).toBeVisible({timeout:5000});
    if(mode==='more'){
      const more=page.getByRole('button',{name:'Load more matches',exact:true});
      await expect(more).toBeInViewport({ratio:1});
      await expect(page.getByText('No multiplayer matches yet.',{exact:true})).toHaveCount(0);
      const card=page.getByTestId('match-card-sample');
      await more.click().then(()=>card.scrollIntoViewIfNeeded());
      await expect(card).toBeInViewport({ratio:1});
      await expect(card).toContainText('3 moves');
      await expect(more).toHaveCount(0);
    }
    if(['deleting','failed','partial','one-failure','one-success'].includes(mode)){
      const cards=page.getByTestId(/^match-card-remaining-/);
      const count=mode==='partial'||mode==='one-failure'?1:2;
      await expect(cards).toHaveCount(count);
      await expect(message).toBeInViewport({ratio:1});
      const all=page.getByRole('button',{name:'Select',exact:true});
      if(mode==='deleting')await expect(all).toBeDisabled();
      else await expect(all).toBeEnabled();
      for(let i=0;i<count;i++){
        const card=cards.nth(i);
        await card.scrollIntoViewIfNeeded();
        await expect(card).toBeInViewport({ratio:1});
      }
    }
    if(mode==='sending'){
      const indicator=page.getByTestId('sending-move');
      await expect(indicator).toBeVisible();
      const [label,spinner]=await Promise.all([message.boundingBox(),indicator.boundingBox()]);
      expect(spinner!.y).toBeGreaterThanOrEqual(label!.y+label!.height-1);
    }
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

test('missed calls appear beside the inbox shortcut',async({page},info)=>{
  await page.goto('/portal?visual-case=platform-chat-missed');
  await expect(page.getByTestId('chat-calls')).toBeInViewport({ratio:1});
  await expect(page.getByText('2 · Missed',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Tic-tac-toe').first()).toBeVisible();
  await page.screenshot({path:info.outputPath('inbox-missed-calls.png')});
});

test('restricted group keeps match reactions available and shows individual consent',async({page},info)=>{
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  const message=page.getByRole('textbox',{name:'Message',exact:true});
  await page.clock.setFixedTime(new Date('2026-12-19T12:00:00Z'));
  await page.goto('/portal?visual-case=platform-chat-restricted-group');
  const transcript=page.getByTestId('chat-transcript');
  await expect(transcript.getByRole('button',{name:/Open match/})).toBeInViewport({ratio:1});
  await expect(button('Participants')).toBeInViewport({ratio:1});
  await expect(button('Emoji')).toBeInViewport({ratio:1});
  await expect(message).toHaveCount(0);
  await expect(button('Audio call')).toHaveCount(0);
  await expect(button('Video call')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('group-awaiting-consent.png')});
  await button('Emoji').click();
  await expect(button('🐶')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('group-match-reactions.png')});
  await button('🐶').click();
  await expect(button('🐶')).toHaveCount(0);
  const sent=transcript.getByText('🐶',{exact:true});
  await expect(sent).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('group-reaction-sent.png')});
  await button('Participants').click();
  await expect(button('Allow chat')).toBeInViewport({ratio:1});
  await expect(button('Turn off chat')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('group-chat-permissions.png')});
  await button('Allow chat').click();
  await expect(button('Turn off chat')).toHaveCount(2);
  // Both preferences are on, but the other players haven't all agreed.
  await expect(message).toHaveCount(0);
  await page.screenshot({path:info.outputPath('group-consent-requested.png')});
  // A modal can hide the composer from role queries even if it was mounted.
  await button('Close dialog').click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(button('Participants')).toBeInViewport({ratio:1});
  await expect(button('Emoji')).toBeEnabled();
  await expect(sent).toBeInViewport({ratio:1});
  await expect(message).toHaveCount(0);
  await expect(button('Audio call')).toHaveCount(0);
  await expect(button('Video call')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('group-still-restricted.png')});
});

for(const [mode,text] of Object.entries({
  'guest-approvals':'Log in','chat-guest':'Continue to chats','chat-guest-match':'Continue to chats',
  'chat-draft':'Attachment is no longer available.','chat-games':'Game suggestions unavailable',
  'chat-roster':'Loading…','chat-inbox':'Tic-tac-toe','chat-calls-error':'Call history unavailable',
})){
  test('chat and access states · '+mode,async({page},info)=>{
    if(mode==='chat-games'||mode==='chat-draft')await page.clock.setFixedTime(new Date('2026-12-19T12:00:00Z'));
    if(mode==='chat-games'){
      let release!:()=>void;
      const gate=new Promise<void>(resolve=>{release=resolve;});
      await page.exposeFunction('releaseVisualSuggestions',()=>gate);
      try{
        await page.goto('/portal?visual-case=platform-'+mode);
        await expect(page.getByLabel('Find a game',{exact:true})).toBeInViewport({ratio:1});
        await expect(page.getByRole('button',{name:/Share Tic-tac-toe match/})).toBeInViewport({ratio:1});
        await expect(page.getByText(text)).toBeHidden();
      }finally{release();}
    }else{
      await page.goto('/portal?visual-case=platform-'+mode);
    }
    await expect(page.getByText(text).first()).toBeVisible({timeout:6000});
    if(mode==='chat-draft'){
      await expect(page.getByRole('button',{name:/Open match/})).toBeInViewport();
      const remove=page.getByRole('button',{name:'Remove',exact:true});
      await expect(remove).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('unavailable-attachment.png')});
      await remove.click();
      await expect(remove).toBeHidden();
      await expect(page.getByText(text)).toBeHidden();
      await page.screenshot({path:info.outputPath('removed-unavailable-attachment.png')});
    }
    if(mode==='chat-games'){
      await expect(page.getByText('Waiting for others to join…')).toBeVisible();
      await expect(page.getByRole('button',{name:/Share Tic-tac-toe match/})).toBeVisible();
      await page.getByRole('button',{name:'Done',exact:true}).click();
      await expect(page.getByRole('textbox',{name:'Message',exact:true})).toBeVisible();
    }
  });
}

for(const fault of ['read','save']){
  test('guest automatic report preference · failed '+fault,async({page},info)=>{
    const error=page.getByText('Could not access AI preferences. Please try again.',{exact:true});
    const disable=page.getByRole('button',{name:'Turn off automatic reports',exact:true});
    const enable=page.getByRole('button',{name:'Allow automatic reports',exact:true});
    const saved=()=>page.evaluate(()=>(window as any).BuildPlayStorage.getItem(
      'buildplay.automatic-consent.v1.'+JSON.stringify([location.origin,null])));
    await page.goto('/portal?visual-case=platform-edge-guest-reports&fault='+fault)
      .then(()=>(fault==='read'?error:disable).waitFor());
    if(fault==='read'){
      await expect(error).toBeInViewport({ratio:1});
      await expect(disable.or(enable)).toHaveCount(0);
      const retry=page.getByRole('button',{name:'Try again',exact:true});
      await expect(retry).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('guest-reports-read-error.png')});
      await retry.click();
      await expect(enable).toBeInViewport({ratio:1});
      await expect(error.or(retry)).toHaveCount(0);
      expect(await saved()).toBe('deny');
      await page.screenshot({path:info.outputPath('guest-reports-read-recovered.png')});
      return;
    }
    await disable.click();
    await expect(error).toBeInViewport({ratio:1});
    await expect(disable).toBeEnabled();
    expect(await saved()).toBe('allow:visual');
    await page.screenshot({path:info.outputPath('guest-reports-save-error.png')});
    await disable.click();
    await expect(enable).toBeInViewport({ratio:1});
    await expect(error).toHaveCount(0);
    expect(await saved()).toBe('deny');
    await page.screenshot({path:info.outputPath('guest-reports-recovered.png')});
  });
}

for(const [mode,text] of Object.entries({
  switch:'If you switch, you may lose access',unlink:'Linked logins',edit:'Edit profile',
  unavailable:'Shop temporarily unavailable.',
  visitor:'Log in to see your achievements.',records:'Loading…',seed:'Loading today’s challenge…',
  counted:'Streak saved for today.',streak:'Complete any one mission',
  roster:'Remove',invites:'Invited',entry:'Match code or link',rating:'Did you enjoy Tic-tac-toe?',permissions:'notifications are blocked',
  inbox:'Load more notifications',sharing:'You allowed BuildPlay','sharing-error':'Could not access AI preferences',
  'undo-offline':'Connect to the internet to update account deletion.',
  'undo-expired':'The undo deadline has passed.',undo:'Undo account deletion',
  random:'Play another game',rematch:'Waiting for rematch confirmation',pending:'Your move is saved',
  'analytics-loading':'Loading…',analytics:'Peak live users',
})){
  test('additional account and sharing states · '+mode,async({page},info)=>{
    const changes:unknown[]=[];
    if(mode==='edit'||mode==='unlink'){
      // The isolated Sam account has no credentials on the loopback server.
      await page.route('**/me/consents',route=>route.fulfill({json:{}}));
    }
    if(mode.startsWith('sharing')){
      let unavailable=mode==='sharing-error';
      const choices={build:'allow:visual',agent:'allow:separate',automatic:'deny'};
      await page.route('**/me/consents',route=>{
        const request=route.request();
        if(request.method()==='PATCH'){
          const change=request.postDataJSON();
          changes.push(change);
          if(change.purpose!=='build'||change.allow!==false)return route.fulfill({status:400,json:{}});
          choices.build='deny';
        }else if(unavailable){
          unavailable=false;
          return route.abort('failed');
        }
        return route.fulfill({json:choices});
      });
    }
    if(['analytics','counted','streak'].includes(mode))await page.clock.setFixedTime(new Date('2026-12-19T12:00:00Z'));
    if(mode==='visitor'){
      let release!:()=>void;
      const gate=new Promise<void>(resolve=>{release=resolve;});
      await page.exposeFunction('releaseVisualRankings',()=>gate);
      try{
        await page.goto('/portal?visual-case=platform-edge-'+mode);
        await expect(page.getByText('Loading…',{exact:true})).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath('visitor-tokens-loading.png')});
      }finally{release();}
      await expect(page.getByText('No tokens earned yet.')).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('visitor-tokens-empty.png')});
    }else if(mode.startsWith('sharing')){
      await page.goto('/portal?visual-case=platform-edge-'+mode).then(()=>page.getByText(text).waitFor());
    }else if(mode==='switch'){
      // The warning can paint before the modal exposes its dialog role.
      await page.goto('/portal?visual-case=platform-edge-'+mode)
        .then(()=>page.getByRole('dialog',{name:'Merge these accounts?',exact:true}).waitFor());
    }else if(mode==='unlink'){
      // Expand the profile picture and finish decoding both choices before
      // checking the scroll position of Linked logins underneath it.
      await page.goto('/portal?visual-case=platform-edge-'+mode).then(async()=>{
        // The portrait can receive clicks before the modal has its dialog role.
        const account=page.getByRole('dialog',{name:'Account menu',exact:true});
        const picker=account.getByTestId('avatar-picker');
        const portrait=account.getByRole('button',{name:'Change profile picture',exact:true});
        await expect(portrait).toHaveAttribute('aria-expanded','false');
        await portrait.click();
        await expect(portrait).toHaveAttribute('aria-expanded','true');
        const images=picker.locator('img');
        await images.nth(1).waitFor({state:'attached'});
        await images.evaluateAll(nodes=>Promise.all(nodes.map(image=>(image as HTMLImageElement).decode())));
        await expect(images).toHaveCount(2);
        await expect(picker.getByRole('button')).toHaveCount(2);
        await showFully(picker);
        await expect(picker.getByRole('button',{name:'Current picture',exact:true})).toBeInViewport({ratio:1});
      });
      await page.screenshot({path:info.outputPath('linked-account-pictures.png')});
      const logins=page.getByTestId('account-logins-toggle');
      await expect(logins).toHaveAttribute('aria-expanded','false');
      await logins.click();
      await expect(logins).toHaveAttribute('aria-expanded','true');
    }else{
      await page.goto('/portal?visual-case=platform-edge-'+mode);
    }
    if(mode==='edit'||mode==='unlink'){
      await expect(page.getByTestId('login-language')).toHaveAccessibleName('Language: English');
    }
    const message=page.getByText(text).first();
    await expect(message).toBeVisible({timeout:6000});
    await message.scrollIntoViewIfNeeded();
    if(mode==='inbox'){
      await page.waitForFunction(()=>(window as any).visualNotificationsPending===true);
      const more=page.getByRole('button',{name:'Load more notifications',exact:true});
      await expect(more).toBeInViewport({ratio:1});
      await expect(more).toBeDisabled();
      await expect(more).toHaveAttribute('aria-busy','true');
      await expect(more.getByTestId('loading-spinner')).toBeVisible();
      await expect(page.getByText('No notifications yet.',{exact:true})).toHaveCount(0);
      await page.screenshot({path:info.outputPath('notification-page-pending.png')});
      await page.evaluate(()=>(window as any).finishVisualNotifications());
      await expect(more).toHaveCount(0);
      await expect(page.getByText('No notifications yet.',{exact:true})).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('notification-page-empty.png')});
    }
    if(mode==='counted'||mode==='streak'){
      await expect(page.getByTestId('daily-streak')).toContainText('My Streak · 6');
      await expect(page.getByRole('dialog')).toHaveCount(0);
      await expect(page.getByTestId('mission-moves')).toContainText(mode==='counted'?'5/5':'2/5');
      await expect(page.getByTestId('weekly-social')).toContainText(mode==='counted'?'You earned 30 tokens':'1/3');
      await expect(page.getByTestId('daily-bonus')).toContainText(mode==='counted'?'Bonus +4':'Finish every mission');
      const weekly=page.getByTestId('weekly-social');
      await weekly.scrollIntoViewIfNeeded();
      await expect(weekly).toBeInViewport({ratio:1});
      await expect(page.getByTestId('daily-streak-status')).toContainText('Best streak: 8');
      await showFully(page.getByTestId('daily-buy-freeze'));
      await expect(page.getByTestId('daily-buy-freeze')).toBeInViewport({ratio:1});
    }
    if(['random','pending','rematch'].includes(mode)){
      await expect(page.getByTestId('match-details')).toContainText('0 moves');
      if(mode==='pending'){
        await expect(page.getByRole('button',{name:'Leave match',exact:true})).toBeDisabled();
        await expect(page.getByText('Left',{exact:true})).toBeInViewport({ratio:1});
        await expect(page.getByRole('button',{name:'Remove',exact:true})).toHaveCount(0);
      }else{
        await expect(page.getByTestId('match-code')).toHaveCount(0);
      }
      if(mode==='rematch')await expect(page.getByText('5 tokens in the pot')).toBeInViewport({ratio:1});
    }
    if(mode==='switch'){
      await page.getByText('Sign out and switch accounts').click();
      await expect(page.getByText('Could not switch accounts.')).toBeVisible();
    }
    if(mode==='unlink'){
      const unlink=page.getByRole('button',{name:/Unlink .*sam@example/});
      await showFully(unlink);
      await expect(unlink).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('linked-account-login.png')});
      await unlink.click();
      const confirmation=page.getByRole('dialog',{name:'Unlink this login?'});
      const confirm=confirmation.getByRole('button',{name:'Unlink login',exact:true});
      const cancel=confirmation.getByRole('button',{name:'Cancel',exact:true});
      await expect(confirmation.getByText(/This is your last login/)).toBeInViewport({ratio:1});
      await expect(confirm).toBeInViewport({ratio:1});
      await expect(cancel).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('unlink-last-login-confirmation.png')});
      await confirm.click();
      await expect(confirmation.getByText('Could not unlink this login.')).toBeInViewport({ratio:1});
      await expect(confirm).toBeEnabled();
      await expect(confirm).toBeInViewport({ratio:1});
      await expect(cancel).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('unlink-last-login-failed.png')});
    }
    if(mode==='edit'){
      await expect(page.getByTestId('local-storage-usage')).toHaveText(/^Using .+ on this device$/);
      await expect(page.getByRole('button',{name:'Clear downloads',exact:true})).toBeEnabled();
      const field=page.getByRole('textbox',{name:'Display name',exact:true});
      const save=page.getByRole('button',{name:'Save',exact:true});
      await message.click().then(()=>showFully(field));
      await expect(save).toBeInViewport({ratio:1});
      await field.fill('Samantha');
      await expect(field).toHaveValue('Samantha');
      await expect(save).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('profile-save-draft.png')});
      await save.click().then(()=>showFully(field));
      const failure=page.getByText('Could not update this profile.',{exact:true});
      await expect(failure).toBeVisible();
      await expect(failure).toBeInViewport({ratio:1});
      await expect(field).toHaveValue('Samantha');
      await showFully(field);
      await expect(failure).toBeInViewport({ratio:1});
      await expect(page.getByRole('button',{name:'Save',exact:true})).toBeInViewport({ratio:1});
      await expect(page.getByText(/Could not access AI preferences/)).toHaveCount(0);
      await page.screenshot({path:info.outputPath('profile-save-failed.png')});
    }
    if(mode==='unavailable'){
      await expect(message).toBeInViewport();
      await expect(page.getByText('Loading…',{exact:true})).toBeHidden();
      const more=page.getByRole('button',{name:'More',exact:true});
      await expect(more).toBeHidden();
      const retry=page.getByRole('button',{name:'Try again',exact:true});
      await expect(retry).toBeInViewport({ratio:1});
      await page.evaluate(()=>{(window as any).visualShopRecovered=true;});
      await retry.click();
      await expect(page.getByTestId('store-token-balance').getByText('42',{exact:true})).toBeInViewport({ratio:1});
      await expect(message).toBeHidden();
      await expect(retry).toBeHidden();
      await expect(more).toBeEnabled();
    }
    if(mode==='visitor'){
      await page.getByText('Friends',{exact:true}).click();
      await expect(page.getByText('Sign in to see the friends leaderboard.')).toBeVisible();
      const logins=page.getByRole('button',{name:'Log in',exact:true});
      await expect(logins).toHaveCount(2);
      await logins.last().scrollIntoViewIfNeeded();
      await expect(logins.last()).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('visitor-friends-login.png')});
    }
    if(mode==='records')await expect(page.getByText('Loading…')).toHaveCount(2);
    if(mode==='sharing-error'){
      const retry=page.getByRole('button',{name:'Try again',exact:true});
      await expect(retry).toBeInViewport({ratio:1});
      await expect(page.getByText(/Could not access AI preferences/)).toHaveCount(1);
      await page.screenshot({path:info.outputPath('sharing-unavailable.png')});
      await retry.click();
      await expect(message).toBeHidden();
      await expect(page.getByText('You allowed BuildPlay to share Build conversations')).toBeInViewport({ratio:1});
      await expect(retry).toHaveCount(0);
      expect(changes).toEqual([]);
      await expect(page.getByRole('button',{name:'Allow automatic reports',exact:true})).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('sharing-recovered.png')});
    }
    if(mode==='sharing'){
      const revoke=page.getByRole('button',{name:'Ask again next time',exact:true});
      const agent=page.getByText(/You allowed your personal agent to share/);
      await expect(revoke).toHaveCount(2);
      await expect(revoke.last()).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('sharing-before-withdrawal.png')});
      await revoke.first().click();
      await expect(message).toBeHidden();
      expect(changes).toEqual([{purpose:'build',allow:false}]);
      await expect(agent).toBeInViewport({ratio:1});
      await expect(revoke).toHaveCount(1);
      await expect(revoke).toBeEnabled();
      await page.screenshot({path:info.outputPath('sharing-after-withdrawal.png')});
    }
    if(mode==='undo'){
      await message.click();
      await expect(page.getByText('Could not cancel account deletion.')).toBeVisible();
    }
    if(mode==='roster'){
      const remove=page.getByRole('button',{name:'Remove',exact:true});
      await expect(remove).toBeEnabled();
      await expect(remove).toBeInViewport({ratio:1});
      await expect(page.getByRole('button',{name:'Start match',exact:true})).toBeEnabled();
      const seats=page.getByText('You can start early when enough players have joined.');
      await seats.scrollIntoViewIfNeeded();
      await expect(seats).toBeInViewport({ratio:1});
      await expect(page.getByText(/2 of 3 seats filled/)).toBeInViewport({ratio:1});
    }
    if(mode==='invites'||mode==='pending'){
      await expect(page.getByTestId('match-details')).toContainText('0 moves · 1 player · Multiplayer');
      await expect(page.getByRole('button',{name:'Start match',exact:true})).toHaveCount(0);
      await expect(page.getByTestId('match-code')).toHaveText('abcd');
      await expect(page.getByText(/\/match\/abcd$/)).toBeVisible();
      const copy=page.getByRole('button',{name:'Copy code',exact:true});
      await copy.scrollIntoViewIfNeeded();
      await expect(copy).toBeInViewport({ratio:1});
      const invited=page.getByText('Invited',{exact:true});
      await invited.scrollIntoViewIfNeeded();
      await expect(invited).toBeInViewport({ratio:1});
      await page.getByText('Your lobby is ready').scrollIntoViewIfNeeded();
      await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeInViewport({ratio:1});
      await expect(page.getByText('Your lobby is ready')).toBeInViewport({ratio:1});
      await expect(page.getByText(/1 of 2 seats filled/)).toBeInViewport({ratio:1});
    }
    if(mode==='entry'){
      await expect(page.getByRole('button',{name:/^(Select|Delete all)$/})).toHaveCount(0);
      await page.getByLabel('Match code or link').fill('1234');
      await page.getByRole('button',{name:'Join match'}).click();
      await expect(page.getByText('Enter a valid match code or link.')).toBeVisible();
    }
    if(mode==='rating'){
      await page.getByTestId('game-vote-down').click();
      await page.getByTestId('game-vote-comment').fill('The instructions could use a diagram.');
      await page.getByRole('button',{name:'Send',exact:true}).click();
      await expect(page.getByText('Thanks for rating Tic-tac-toe!')).toBeVisible();
    }
    if(mode==='analytics'){
      await page.getByRole('button',{name:/Break down by/}).click();
      await page.getByRole('button',{name:'Country',exact:true}).click();
      const note=page.getByText('Country uses the device region.');
      await note.scrollIntoViewIfNeeded();
      await expect(note).toBeInViewport({ratio:1});
      await page.getByText(/Showing the top 10/).click();
      const india=page.getByTestId('analytics-table').getByText('India',{exact:true});
      await india.scrollIntoViewIfNeeded();
      await expect(india).toBeInViewport({ratio:1});
      await page.getByRole('button',{name:'Time range'}).click();
      await page.getByLabel('From',{exact:true}).fill('2000-01-01T00:00');
      await expect(page.getByRole('button',{name:'Apply',exact:true})).toBeEnabled();
      await page.getByLabel('To',{exact:true}).fill('1999-12-31T23:59');
      await expect(page.getByText(/start at or before the end/)).toBeInViewport({ratio:1});
    }
  });
}

for(let group=0;group<5;group++){
  test('public equipped artwork group '+(group+1),async({page})=>{
    await page.emulateMedia({reducedMotion:'reduce'});
    // Settle all three layers before the first checkpoint.
    const response=await page.goto('/portal?visual-case=platform-looks-'+group);
    expect(response?.ok()).toBeTruthy();
    const looks=page.getByTestId('public-looks');
    const layers=looks.locator('[data-testid^="cosmetic-frame-art-"],[data-testid="profile-backdrop-image"],[data-testid="player-picture"]');
    await layers.nth(14).waitFor({state:'attached',timeout:8000});
    await looks.locator('img').evaluateAll(images=>Promise.all(images.map(image=>(image as HTMLImageElement).decode())));
    await expect(layers).toHaveCount(15);
    await expect(looks.locator('.bp-name')).toHaveCount(5);
    if(group===0){
      const gold=looks.locator('.effect-royal');
      await expect(gold).toHaveCSS('background-image',/linear-gradient/);
      // Short names may show just the first stop when motion is disabled.
      const stops=await gold.evaluate(el=>Array.from(getComputedStyle(el).backgroundImage
        .matchAll(/rgb\((\d+), (\d+), (\d+)\)/g),m=>m.slice(1).map(Number)));
      expect(stops.length).toBeGreaterThan(1);
      const luminance=(rgb:number[])=>rgb.reduce((l,v,i)=>{
        const c=v/255;
        return l+[.2126,.7152,.0722][i]*(c<=.04045?c/12.92:((c+.055)/1.055)**2.4);
      },0);
      // ProfileBackdrop's 68% dark shade over the lightest possible image.
      const background=luminance([10,17,30].map(v=>v*.68+255*.32));
      for(const rgb of stops)expect((luminance(rgb)+.05)/(background+.05)).toBeGreaterThanOrEqual(4.5);
    }
    await expect(looks).toBeInViewport({ratio:1});
    for(const layer of await layers.all())expect(await layer.isVisible()).toBeTruthy();
  });
}

test('profile phone region with no matches',async({page},info)=>{
  await page.goto('/portal?visual-case=platform-edge-region');
  const country=page.getByRole('button',{name:'Choose phone country or region',exact:true});
  await page.getByRole('button',{name:'More options',exact:true}).click();
  await page.getByRole('button',{name:'Continue with: Phone number',exact:true}).click()
    .then(()=>country.waitFor({state:'visible'}));
  await expect(country).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('phone-region-ready.png')});
  await country.click();
  const filter=page.getByRole('textbox',{name:'Search countries or regions'});
  await filter.fill('Not a country');
  const empty=page.getByText('No matching countries or regions.');
  await empty.scrollIntoViewIfNeeded();
  await expect(empty).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('phone-region-no-matches.png')});
  await filter.fill('United Kingdom');
  await expect(empty).toHaveCount(0);
  await expect(page.getByRole('button',{name:'United Kingdom (+44)',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('phone-region-search-recovered.png')});
});

test('Community match shows the assigned seat and whose turn it is',async({page},info)=>{
  for(const [state,player,status] of [
    ['turn',1,'Your turn'],
    ['waiting',2,'Waiting for another player'],
  ] as const){
    await page.goto(`/portal?visual-case=platform-saved-community-${state}`);
    const turn=page.getByTestId('community-turn');
    await expect(turn.getByText(`Community match · You play as Player ${player}`,{exact:true})).toBeInViewport({ratio:1});
    await expect(turn.getByText(status,{exact:true})).toBeInViewport({ratio:1});
    const stage=page.getByTestId('game-stage');
    await expect(stage.locator('svg').first()).toBeInViewport({ratio:1});
    await expect(page.getByTestId('board-input-pending')).toHaveCount(0);
    const cells=stage.getByRole('button',{name:/^Cell [1-9]$/});
    if(state==='turn'){
      await expect(cells).toHaveCount(9);
      for(const cell of await cells.all()){
        await expect(cell).toBeInViewport({ratio:1});
        await expect(cell).toHaveAttribute('aria-disabled','false');
      }
    }else{
      await expect(cells).toHaveCount(0);
    }
    await page.screenshot({path:info.outputPath(`community-seat-${state}.png`)});
  }
});

test('offline game setup and missing walkthrough package',async({page},info)=>{
  await page.goto('/portal?visual-case=platform-edge-download');
  for(const id of ['play-computer','play-pass']){
    const card=page.getByTestId(id);
    await card.scrollIntoViewIfNeeded();
    await expect(card).toBeInViewport({ratio:1});
    await expect(card.getByText('Connect once to download')).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(id+'-offline-download.png')});
  }
  const community=page.getByTestId('play-community');
  await community.scrollIntoViewIfNeeded();
  await expect(community.getByRole('button',{name:'Community match',exact:true})).toBeDisabled();
  await expect(community).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('community-match-offline.png')});
  await page.getByTestId('game-detail-walkthrough').click();
  await expect(page.getByText('Download the latest version')).toBeVisible();
  const exit=page.getByRole('button',{name:'Exit walkthrough'});
  await expect(exit).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Retry'})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('walkthrough-download-required.png')});
  await exit.click();
  await expect(page.getByTestId('game-detail-walkthrough')).toBeVisible();
});

test('paid match creation with insufficient funds',async({page},info)=>{
  await page.goto('/portal?visual-case=platform-edge-stakes');
  await page.getByTestId('play-online').getByRole('button').click();
  const setup=page.getByRole('dialog');
  await setup.getByRole('button',{name:'Match options'}).click();
  await setup.getByRole('button',{name:/^(?:Entry per player|Tokens per person): 5 ✦/}).click();
  await expect(setup.getByText('Each player contributes tokens when they join.')).toBeVisible();
  const create=setup.getByRole('button',{name:'Create invite'});
  await expect(create).toBeInViewport({ratio:1});
  await create.click();
  await expect(setup.getByText('Not enough tokens to create a match.')).toBeInViewport({ratio:1});
  await expect(create).toBeEnabled();
  await expect(create).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('paid-invite-insufficient-funds.png')});
});

test('approvals recover from a failed poll and keep a rejected decision visible',async({page},info)=>{
  const at='2026-12-18T15:00:00Z';
  await page.clock.install({time:new Date('2026-12-19T15:00:00Z')});
  const common={state:'pending_owner',created_at:at,updated_at:at,requested_at:at};
  const items=[
    {...common,id:'a'.repeat(32),title:'Sign-in help',proposal:'Explain how to link a phone.',
      requester:{id:'sample',display_name:'Ada',created_at:at,user_code:'ABC123',locale:'en',
        logins:[{kind:'phone',phone:'+12025550123'}],email:'ada@example.test'}},
    {...common,id:'b'.repeat(32),title:'Menu labels',proposal:'Clarify the menu labels.',requester:null},
  ];
  let polls=0;
  await page.route('**/me/feedback-approvals',route=>++polls===1
    ?route.fulfill({status:400,json:{detail:'Review temporarily unavailable.'}})
    :route.fulfill({json:{items}}));
  const revised='Explain how to verify a phone.';
  await page.route('**/me/feedback-approvals/'+items[0].id,route=>{
    items[0].proposal=revised;
    return route.fulfill({status:409,json:{detail:'This proposal has changed.'}});
  });
  await page.goto('/portal?visual-case=platform-edge-approvals-list');
  const dismiss=page.getByRole('button',{name:/^Don.t send$/});
  await dismiss.click();
  const outage=page.getByText('Review temporarily unavailable.',{exact:true});
  await expect(outage).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('approvals-outage.png')});
  await page.clock.fastForward(16000);
  const phone=page.getByRole('link',{name:'+12025550123',exact:true});
  await expect(phone).toBeInViewport();
  await expect(phone).toHaveAttribute('href','tel:+12025550123');
  await expect(outage).toHaveCount(0);
  await expect(page.getByText('Account email',{exact:true})).toBeInViewport();
  await expect(page.getByRole('link',{name:'ada@example.test'})).toHaveAttribute('href','mailto:ada@example.test');
  await page.screenshot({path:info.outputPath('approvals-recovered.png')});
  const unavailable=page.getByText('Requester unavailable',{exact:true});
  await unavailable.scrollIntoViewIfNeeded();
  // The requester label fits on phones before the rest of the card does.
  const reports=page.getByRole('link',{name:'View report',exact:true});
  await expect(reports).toHaveCount(2);
  await reports.last().evaluate(node=>node.scrollIntoView({block:'center',behavior:'instant'}));
  await expect(reports.last()).toBeInViewport({ratio:1});
  await expect(unavailable).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('approvals-missing-requester.png')});
  const refreshed=page.waitForResponse('**/me/feedback-approvals');
  await page.getByRole('button',{name:'Approve',exact:true}).first().click()
    .then(()=>refreshed)
    .then(()=>expect(page.getByText(revised,{exact:true})).toBeVisible());
  const conflict=page.getByText('This proposal has changed.',{exact:true});
  // The reviewer must see the conflict before any screenshot positioning.
  await expect(conflict).toBeInViewport({ratio:1});
  await conflict.evaluate(node=>node.scrollIntoView({block:'center',behavior:'instant'}));
  await expect(conflict).toBeInViewport({ratio:1});
  await expect(page.getByText(revised,{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('approvals-conflict-after-refresh.png')});
  // Another reviewer can resolve the proposal before the next poll.
  items.shift();
  await page.clock.fastForward(16000);
  await expect(page.getByText(revised,{exact:true})).toHaveCount(0);
  await expect(conflict).toBeInViewport({ratio:1});
  await expect(reports).toHaveCount(1);
  await expect(reports.first()).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('approvals-conflict-after-removal.png')});
});

for(const state of ['list','request']){
  test('review queue pending and unavailable · '+state,async({page},info)=>{
    let release!:()=>void;
    const gate=new Promise<void>(resolve=>{release=resolve;});
    await page.route('**/me/feedback-approvals**',async route=>{
      await gate;
      await route.fulfill({status:400,json:{detail:'Review temporarily unavailable.'}});
    });
    try{
      await page.goto('/portal?visual-case=platform-edge-approvals-'+state);
      const loading=page.getByText('Loading…').first();
      await expect(loading).toBeVisible();
      await expect(loading).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(`approvals-${state}-loading.png`)});
    }finally{release();}
    const notice=page.getByText('Review temporarily unavailable.').first();
    await expect(notice).toBeVisible();
    // Capture both the real diagnostic consent and the underlying failure.
    const decline=page.getByRole('button',{name:/^Don.t send$/});
    await expect(decline).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`approvals-${state}-diagnostics.png`)});
    await decline.click();
    await expect(decline).toBeHidden();
    await expect(notice).toBeInViewport({ratio:1});
    // At wide sizes the short inline error can compare close to Loading.
    await page.screenshot({path:info.outputPath(`approvals-${state}-unavailable.png`)});
  });
}

for(const [tab,problem] of [
  ['Collections','Could not load collection rewards.'],
  ['Milestone rewards','Could not load rewards.'],
]){
  test(`Store ${tab} shows a retry after the wallet loads`,async({page})=>{
    await page.goto('/portal?visual-case=platform-edge-store-rewards-unavailable');
    const balance=page.getByTestId('store-token-balance');
    await expect(balance.getByText('42',{exact:true})).toBeInViewport();
    await page.getByRole('button',{name:'More',exact:true}).click();
    await page.getByRole('button',{name:tab,exact:true}).click();
    const notice=page.getByText(problem);
    await notice.scrollIntoViewIfNeeded();
    await expect(notice).toBeInViewport({ratio:1});
    const retry=page.getByRole('button',{name:'Try again',exact:true});
    await expect(retry).toBeInViewport({ratio:1});
    await expect(retry).toBeEnabled();
  });
}

test('bulk confirmation distinguishes closing a hosted lobby from leaving a guest seat',async({page},info)=>{
  await page.goto('/portal?visual-case=platform-saved-lobbies');
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  await button('Select').click();
  await expect(button('Select all')).toHaveCount(1);
  await button('Select all').click();
  // On phones the second lobby starts outside the horizontal carousel.
  for(const id of ['hosted','joined']){
    const row=page.getByTestId('match-card-'+id);
    const selected=row.getByRole('checkbox',{name:'Select match',exact:true});
    await showFully(row);
    await expect(row.getByText(id==='hosted'?'Tic-tac-toe':'Sample multiplayer game against Ada',{exact:true})).toBeInViewport({ratio:1});
    await expect(row).toContainText(id==='hosted'?'Multiplayer · 1 player · 0 moves':'Multiplayer · 2 players · 0 moves');
    await expect(selected).toBeChecked();
    await expect(selected).toBeInViewport({ratio:1});
    await expect(row.getByRole('button',{name:'Leave',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`selected-${id}-lobby.png`)});
  }
  const dialog=page.getByRole('dialog',{name:'Delete matches?',exact:true});
  const categoryDelete=button('Delete all in category');
  await showFully(categoryDelete);
  await categoryDelete.click().then(()=>dialog.waitFor());
  await expect(dialog.getByText('Delete all matches in this category, including matches you haven’t loaded? This cannot be undone.',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText('Waiting lobbies you own close for everyone and refund any tokens.',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText('Your seats in other waiting lobbies will become available to other players.',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('waiting-category-confirmation.png')});
  await dialog.getByRole('button',{name:'Close dialog'}).click();
  await button('Clear').click();
  for(const id of ['hosted','joined']){
    const checkbox=page.getByTestId('match-card-'+id).getByRole('checkbox',{name:'Select match',exact:true});
    await checkbox.click();
    await expect(checkbox).toBeChecked();
  }
  await button('Delete selected (2)').click().then(()=>dialog.waitFor());
  await expect(dialog.getByText('Waiting lobbies you own close for everyone and refund any tokens.',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText('Your seats in other waiting lobbies will become available to other players.',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText(/ongoing multiplayer match/)).toHaveCount(0);
  await expect(button('Delete 2 matches')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('waiting-lobbies-confirmation.png')});
  await button('Close dialog').click();
  await expect(dialog).toHaveCount(0);
  await expect(button('Delete selected (2)')).toBeEnabled();
  await expect(page.getByTestId('match-card-hosted')).toBeVisible();
  await expect(page.getByTestId('match-card-joined')).toBeVisible();
});

test('mixed match history distinguishes section selection from all matches',async({page},info)=>{
  await page.goto('/portal?visual-case=platform-saved-mixed');
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  await button('Select').click();
  const all=button('Select all');
  await expect(all).toHaveCount(2);
  const computer=page.getByTestId('computer-local-matches');
  const section=computer.getByRole('button',{name:'Select all'});
  const localCheck=computer.getByRole('checkbox',{name:'Select match',exact:true});
  const multiplayerCheck=page.getByTestId('match-card-sample').getByRole('checkbox',{name:'Select match',exact:true});
  // The section heading wraps on the narrow phone. Keep the count above
  // and also capture both rows without cutting off the bottom checkbox.
  async function showSelections(count:number){
    await showFully(localCheck);
    await expect(localCheck).toBeChecked();
    await expect(multiplayerCheck).toBeChecked({checked:count===2});
    await expect(multiplayerCheck).toBeInViewport({ratio:1});
    await expect(computer.getByRole('button',{name:'Delete',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`selected-rows-${count}.png`)});
  }
  await showFully(section);
  await section.click();
  await showFully(button('Delete all in category'));
  await expect(button('Delete all in category')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('computer-section-selected.png')});
  await showSelections(1);
  await multiplayerCheck.click();
  await showFully(button('Delete selected (2)'));
  await expect(button('Delete selected (2)')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('all-sections-selected.png')});
  await showSelections(2);
  await button('Delete selected (2)').click();
  await expect(page.getByText('Single-player matches are deleted from your account and this device.',{exact:true})).toBeInViewport();
  await expect(page.getByText('You’ll give up your seat in each ongoing multiplayer match.',{exact:true})).toBeInViewport();
  await page.screenshot({path:info.outputPath('mixed-confirmation.png')});
  await page.context().setOffline(true);
  try{
    await expect(button('Delete 2 matches')).toBeDisabled();
    await expect(page.getByText('Offline',{exact:true})).toBeInViewport();
    await page.screenshot({path:info.outputPath('mixed-confirmation-offline.png')});
  }finally{await page.context().setOffline(false);}
  await expect(button('Delete 2 matches')).toBeEnabled();
});

for(const mode of ['welcome','result','result-pending','bulk','remove','free','random-lobby','leave','record','local-loading']){
  test('guest catalog and saved matches · '+mode,async({page},info)=>{
    await page.goto('/portal?visual-case=platform-saved-'+mode);
    const button=(name:string)=>page.getByRole('button',{name,exact:true});
    if(mode==='record'){
      // This legacy record deliberately omits both badges and pass.
      await expect(page.getByText('Win rate',{exact:true})).toBeVisible();
      await expect(page.getByTestId('record-pass')).toHaveCount(0);
      const more=button('Load more matches');
      await more.scrollIntoViewIfNeeded();
      await page.waitForFunction(()=>(window as any).visualRecordPending===true);
      await expect(more).toBeInViewport({ratio:1});
      await expect(page.getByText('100%',{exact:true})).toBeVisible();
      await expect(page.getByText(/^No finished (multiplayer )?matches yet/)).toHaveCount(0);
      const match=page.getByTestId('record-match-sample');
      await expect(match).toHaveCount(0);
      await more.click().then(()=>match.scrollIntoViewIfNeeded());
      await expect(match.getByRole('button',{name:'Open match',exact:true})).toBeInViewport({ratio:1});
      await expect(match.getByRole('button',{name:'Play again',exact:true})).toBeInViewport({ratio:1});
      await expect(match).toContainText('You won');
      await expect(page.getByText('Recent form',{exact:true})).toBeVisible();
      await expect(more).toBeHidden();
      await page.screenshot({path:info.outputPath('loaded-match-history.png')});
      return;
    }
    if(mode==='welcome'){
      await expect(page.getByText('Make yourself at home')).toBeInViewport();
      await expect(button('Log in / continue as guest')).toBeInViewport();
      await button('Build a game').scrollIntoViewIfNeeded();
      return;
    }
    async function confirmSingleSelection(){
      await button('Select').click();
      await expect(button('Select all')).toHaveCount(1);
      const checkbox=page.getByRole('checkbox',{name:'Select match',exact:true});
      await expect(checkbox).not.toBeChecked();
      await button('Select all').click();
      await expect(checkbox).toBeChecked();
      await expect(checkbox).toBeInViewport({ratio:1});
      await expect(button('Delete all in category')).toBeEnabled();
      await button('Clear').click();
      await expect(checkbox).not.toBeChecked();
      await checkbox.click();
      await expect(checkbox).toBeChecked();
      const remove=button('Delete selected (1)');
      await expect(remove).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('one-match-selected.png')});
      await remove.click();
    }
    if(mode==='random-lobby'){
      const waiting=page.getByTestId('match-card-sample');
      await expect(waiting).toContainText('Multiplayer · 1 player · 0 moves');
      await expect(waiting).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('waiting-for-random-opponent.png')});
      await button('Leave').click();
      await expect(page.getByText('Your seat will become available to another player.',{exact:true})).toBeInViewport();
      await expect(page.getByText(/Leaving closes this lobby/)).toHaveCount(0);
      await expect(button('Preview leaving')).toHaveCount(0);
      await expect(button('Confirm leaving')).toBeEnabled();
      await page.screenshot({path:info.outputPath('leave-random-lobby.png')});
      return;
    }
    if(mode==='free'){
      await confirmSingleSelection();
      await expect(page.getByText('Leave this match?',{exact:true})).toBeInViewport();
      await expect(button('Confirm leaving')).toBeInViewport();
      await page.screenshot({path:info.outputPath('selection-confirm-leave.png')});
      await button('Close dialog').click();
      await button('Cancel').click();
      return;
    }
    if(mode==='leave'){
      await expect(button('Leave')).toBeEnabled();
      await expect(button('Select')).toHaveCount(0);
      await button('Leave').click();
      await button('Preview leaving').click();
      await expect(page.getByText(/Your payout:.*3/)).toBeInViewport();
      await page.screenshot({path:info.outputPath('preview-payout.png')});
      await page.context().setOffline(true);
      try{
        await expect(button('Confirm leaving')).toBeDisabled();
        await expect(page.getByText('Offline',{exact:true})).toBeInViewport();
        await page.screenshot({path:info.outputPath('preview-payout-offline.png')});
      }finally{await page.context().setOffline(false);}
      await expect(button('Confirm leaving')).toBeEnabled();
      await button('Confirm leaving').click();
      await expect(page.getByText('Unable to leave this match.')).toBeInViewport();
      await page.screenshot({path:info.outputPath('leave-failure.png')});
      return;
    }
    const banner=page.getByTestId('daily-seed-banner');
    await banner.scrollIntoViewIfNeeded();
    await expect(banner).toContainText('practice attempt');
    if(mode==='result'||mode==='result-pending'){
      await expect(button('Back to games')).toBeInViewport({ratio:1});
    }else{
      await expect(button('Back to games')).toHaveCount(0);
    }
    if(mode==='local-loading'){
      const saved=page.getByTestId('match-card-local');
      const open=saved.getByRole('button',{name:'Open match',exact:true});
      await expect(page.getByText('Loading…',{exact:true})).toBeVisible();
      await open.scrollIntoViewIfNeeded();
      await expect(open).toBeInViewport({ratio:1});
      await expect(open).toBeEnabled();
    }else if(mode==='result'||mode==='result-pending'){
      await expect(page.getByTestId('game-stage').locator('svg').first()).toBeVisible();
      await expect(page.getByText('Finished',{exact:true}).first()).toBeVisible();
      await expect(page.getByText('Finished',{exact:true}).first()).toBeInViewport({ratio:1});
      await expect(button('Play again (practice)')).toBeInViewport({ratio:1});
      const share=button('Share match');
      await expect(share).toBeInViewport({ratio:1});
      if(mode==='result')await expect(share).toBeEnabled();
      else await expect(share).toBeDisabled();
    }else if(mode==='remove'){
      const remove=button('Remove saved copy…');
      await remove.scrollIntoViewIfNeeded();
      await expect(remove).toBeInViewport({ratio:1});
      await remove.click();
      const confirm=button('Remove saved copy');
      await expect(confirm).toBeInViewport({ratio:1});
      await confirm.click();
      await expect(page.getByText('Unable to remove this copy.')).toBeInViewport({ratio:1});
      await expect(confirm).toBeEnabled();
      await expect(confirm).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('remove-failure.png')});
    }else{
      await confirmSingleSelection();
      await expect(page.getByText('This deletes your match from your account and this device.')).toBeInViewport();
      await expect(page.getByText('Only the matches loaded on this screen are included.')).toHaveCount(0);
      await expect(page.getByText('Delete this match?',{exact:true})).toBeInViewport();
      await expect(page.getByText('This cannot be undone.',{exact:true})).toBeInViewport();
      await page.screenshot({path:info.outputPath('bulk-delete-warning.png')});
      await button('Delete 1 match').click();
      await expect(page.getByText('Deleted 1 match.',{exact:true})).toBeInViewport();
      await page.screenshot({path:info.outputPath('bulk-delete-complete.png')});
      await expect(button('Select')).toHaveCount(0);
      await expect(button('Delete all')).toHaveCount(0);
    }
  });
}

test('daily challenge preparation recovers and friends retain global ranks',async({page,baseURL},info)=>{
  if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
  await page.goto('/portal?visual-case=ready');
  await page.getByTestId('daily-seed-play').click();
  const dialog=page.getByRole('dialog');
  const button=(name:string)=>dialog.getByRole('button',{name,exact:true});
  await expect(dialog.getByText('Loading…',{exact:true})).toBeInViewport({ratio:1});
  await page.waitForFunction(()=>typeof (window as any).failChallenge==='function');
  await page.evaluate(()=>(window as any).failChallenge());
  await expect(dialog.getByText('Practice board unavailable')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('daily-preparation-error.png')});
  await button('Try again').click();
  await expect(button('Practice with a computer')).toBeInViewport({ratio:1});
  await expect(button('Start ranked match')).toBeInViewport({ratio:1});
  await button('Close dialog').click();
  const challenge=page.getByTestId('daily-seed-card');
  await showFully(challenge);
  await page.screenshot({path:info.outputPath('daily-preparation-return.png')});
  await challenge.getByRole('button',{name:'Leaderboard',exact:true}).click();
  await expect(dialog.getByText('Leo',{exact:true})).toBeVisible();
  await page.screenshot({path:info.outputPath('daily-everyone.png')});
  await button('Players: Friends').click();
  await expect(dialog.getByText('You and your friends, with global ranks.')).toBeInViewport({ratio:1});
  await expect(dialog.getByText('Leo',{exact:true})).toHaveCount(0);
  await expect(dialog.getByText('#2',{exact:true})).toBeInViewport({ratio:1});
  await expect(dialog.getByText('Ada',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('daily-friends.png')});
});
