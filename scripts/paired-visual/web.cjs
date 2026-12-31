const {webkit,expect}=require('@playwright/test');
const fs=require('node:fs');
const keys=Object.values(require('./cases.json')).flatMap(x=>Object.keys(x));

// On a 3x phone WebKit reports an intersection ratio of 0.9997895 for
// Next even with a wide margin on every side. Check actual CSS edges
// against the visual viewport and each clipping ancestor, without rounding.
async function expectFullyVisible(locator){
  await expect(locator).toBeVisible();
  await expect.poll(()=>locator.evaluate(node=>{
    const box=node.getBoundingClientRect();
    const view=window.visualViewport;
    const left=view.offsetLeft,top=view.offsetTop;
    if(box.left<left||box.top<top||box.right>left+view.width||box.bottom>top+view.height)
      return 'outside visual viewport';
    for(let parent=node.parentElement;parent;parent=parent.parentElement){
      const style=getComputedStyle(parent);
      const bounds=parent.getBoundingClientRect();
      if(style.overflowX!=='visible'&&(box.left<bounds.left+parseFloat(style.borderLeftWidth)||
          box.right>bounds.right-parseFloat(style.borderRightWidth)))return 'clipped horizontally';
      if(style.overflowY!=='visible'&&(box.top<bounds.top+parseFloat(style.borderTopWidth)||
          box.bottom>bounds.bottom-parseFloat(style.borderBottomWidth)))return 'clipped vertically';
    }
    return node.contains(document.elementFromPoint(box.x+box.width/2,box.y+box.height/2))
      ?'fully visible':'covered';
  })).toBe('fully visible');
}

(async()=>{
  const browser=await webkit.launch();
  try{
    for(const [size,width,height] of [['phone',393,852],['tablet',820,1180],['laptop',1376,1032]]){
      if(process.env.SIZE!==size)continue;
      const context=await browser.newContext({viewport:{width,height},deviceScaleFactor:size==='phone'?3:2,
        isMobile:size!=='laptop',reducedMotion:'reduce',hasTouch:size!=='laptop'});
      // Show the real web contact import control without loading a remote SDK.
      // The contact chooser scenarios supply in-memory names directly.
      await context.addInitScript(()=>{window.google={accounts:{oauth2:{}}};});
      const page=await context.newPage();
      const origin='http://127.0.0.1:8734';
      const errors=[];
      let current='startup';
      // A fallback can look exactly like its reference when a fixture asset
      // goes missing. Preserve every later screen and record the failure.
      function report(failure){
        console.warn(current,failure);
        errors.push({key:current,failure});
      }
      page.on('pageerror',error=>report(error.message||error.name));
      page.on('response',response=>{
        if(response.status()<400)return;
        const url=new URL(response.url());
        if(url.origin===origin)report('HTTP '+response.status()+' '+url.pathname);
      });
      await page.goto(origin+'/static/app/');
      await page.waitForFunction(()=>typeof globalThis.pairedShow==='function');
      await page.addStyleTag({content:`
        [role="progressbar"], [role="progressbar"] *, [data-testid="loading-spinner"] * {
          animation-play-state: paused !important;
        }
      `});
      fs.mkdirSync('shots',{recursive:true});
      for(const [index,key] of keys.entries()){
        current=key;
        if(key.startsWith('reader-')){
          const reader=await context.newPage();
          await reader.route('**/*',route=>route.abort());
          await reader.setContent(require('../../bundle/reader.json')[key.slice(7)]);
          await reader.screenshot({path:'shots/'+String(index).padStart(3,'0')+'.png'});
          await reader.close();
          continue;
        }
        const errorsBefore=errors.length;
        const result=await page.evaluate(i=>globalThis.pairedShow(i),index);
        if(result.key!==key||result.failure)errors.push(result);
        try{
          if(key==='catalog'){
            // Recently played and Popular repeat the same game below the fold.
            // Only the favorite should satisfy the initial viewport checks.
            const favorites=page.getByTestId('savedGames');
            const card=favorites.getByRole('link',{name:'Tic-tac-toe',exact:true});
            const details=favorites.getByRole('button',{name:'Game details: Tic-tac-toe',exact:true});
            await expect(details).toHaveText('Game details');
            for(const action of [card,details]){
              await expect(action).toBeEnabled();
              await expectFullyVisible(action);
            }
          }
          if(key==='platform-edge-download'||key==='platform-edge-stakes'){
            // Wrapping the tutorial onto a second row pushes Invite below the phone viewport.
            const lessons=page.getByTestId(/^game-detail-(rules|walkthrough|tutorial)$/);
            await expect(lessons).toHaveText(['Read rules','Walkthrough','Start tutorial']);
            for(const lesson of await lessons.all()){
              await expect(lesson).toBeEnabled();
              await expectFullyVisible(lesson);
            }
            const tops=await lessons.evaluateAll(nodes=>nodes.map(node=>node.getBoundingClientRect().top));
            expect(Math.max(...tops)-Math.min(...tops)).toBeLessThanOrEqual(1);
            for(const [id,label] of [
              ['game-detail-pass','2 players · Pass and play'],
              ['game-detail-solo-computer','Single player · Play against the computer'],
            ]){
              const shortcut=page.getByTestId(id);
              await expect(shortcut).toHaveRole('button');
              await expect(shortcut).toHaveAccessibleName(label);
              await expect(shortcut).toHaveText(label);
              await expect(shortcut).toBeEnabled();
              await expectFullyVisible(shortcut);
            }
            const computer=page.getByTestId('play-computer').getByRole('button',{name:'Play against the computer',exact:true});
            await expect(computer).toBeEnabled();
            await expectFullyVisible(computer);
            const invite=page.getByTestId('play-online').getByRole('button',{name:'Invite your friends to play',exact:true});
            await expect(invite).toBeEnabled();
            await expectFullyVisible(invite);
          }
          if(key.startsWith('platform-edge-stakes+Invite your friends to play')){
            const dialog=page.getByRole('dialog',{name:'Multiplayer',exact:true});
            const button=name=>dialog.getByRole('button',{name,exact:true});
            for(const name of ['Close dialog','Match options','Create invite']){
              await expect(button(name)).toBeEnabled();
              await expectFullyVisible(button(name));
            }
            const paid=key.includes('+5 ✦');
            const timed=key.endsWith('+3 min');
            await expect(button('Match options')).toHaveAttribute('aria-expanded',String(key.includes('+Match options')));
            const entry=paid?'5 tokens per person':'Free match';
            const clock=timed?'180 seconds per turn':'No clock';
            await expectFullyVisible(dialog.getByText(entry+' · '+clock,{exact:true}));
            if(timed){
              // The bank scrolls below the phone overview. The browser journey
              // scrolls it into view separately, leaving this capture at the top.
              const bank=dialog.getByRole('textbox',{name:'Time bank per player in seconds',exact:true});
              await expect(bank).toBeEditable();
              await expectFullyVisible(dialog.getByRole('textbox',{name:'Ready window in seconds',exact:true}));
              if(size!=='phone')await expectFullyVisible(bank);
            }
            if(key.endsWith('+Create invite')){
              await expectFullyVisible(dialog.getByText('Not enough tokens to create a match.',{exact:true}));
            }
          }
          if(key==='platform-edge-stakes'){
            const random=page.getByTestId('play-random');
            const hint=random.getByText('Find opponents rated 1500–1599 in this game.',{exact:true});
            const play=random.getByRole('button',{name:'Random opponent',exact:true});
            await expect(hint).toBeVisible();
            await expect(play).toBeEnabled();
            // The phone stacks the modes. Keep the initial scroll position.
            if(size!=='phone'){
              await expectFullyVisible(hint);
              await expectFullyVisible(play);
            }
          }
          if(key==='menu'||key==='trusted'){
            for(const [id,label] of [['streak','Challenges'],['leaderboard','Leaderboard'],['record','Achievements']]){
              const row=page.getByTestId('header-'+id);
              await expect(row).toHaveAccessibleName(label);
              await expect(row).toBeEnabled();
              await expectFullyVisible(row);
            }
          }
          if(['guest','loading','offline','error','ready','claimed'].includes(key)){
            const panel=page.getByTestId('daily-panel');
            // These destinations moved to the drawer. The daily challenge
            // still has its own Leaderboard action below the milestones.
            await expect(panel).toBeVisible();
            await expect(panel.getByRole('button',{name:/^(Achievements|Weekly leaderboard|Global · Leaderboard)$/})).toHaveCount(0);
            const messages={
              guest:['Log in to see your streak.'],
              loading:['Loading…','Loading today’s challenge…'],
              offline:['Offline'],
              error:['Daily progress unavailable','Streak milestones unavailable','Challenge unavailable'],
            };
            for(const message of messages[key]||[]){
              await expectFullyVisible(panel.getByText(message,{exact:true}));
            }
            if(key==='guest'||key==='error'){
              const action=panel.getByRole('button',{name:key==='guest'?'Log in':'Try again',exact:true});
              await expect(action).toBeEnabled();
              await expectFullyVisible(action);
            }
          }
          if(key==='ready'||key==='claimed'){
            const claim=page.getByRole('button',{name:'Claim',exact:true});
            if(key==='ready'){
              await expect(claim).toBeEnabled();
              await expectFullyVisible(claim);
            }else{
              await expect(claim).toHaveCount(0);
              await expectFullyVisible(page.getByText('Claimed',{exact:true}));
            }
            await expectFullyVisible(page.getByTestId('daily-seed-play'));
            await expectFullyVisible(page.getByTestId('daily-seed-card').getByRole('button',{name:'Leaderboard',exact:true}));
          }
          if(key==='record'||key==='record-failed'){
            await expect(page.getByTestId('page-title')).toHaveText('Achievements');
            const action=key==='record'?page.getByTestId('achievement-play'):page.getByRole('button',{name:'Try again',exact:true});
            await expect(action).toHaveAccessibleName(key==='record'?'Play':'Try again');
            await expect(action).toBeEnabled();
            await expectFullyVisible(action);
            if(key==='record-failed')await expectFullyVisible(page.getByText('Record unavailable',{exact:true}));
          }
          if(key.startsWith('leaders')||key==='platform-edge-visitor'||key==='platform-edge-records'){
            const board=page.getByTestId('page-content').last();
            await expect(board.getByTestId('page-title')).toHaveText('Leaderboard');
            await expect(board.getByText('Leaderboard',{exact:true})).toHaveCount(1);
          }
          if(key==='platform-edge-visitor'||key==='platform-edge-records'){
            const sections=page.getByTestId('page-content');
            await expect(sections.getByTestId('page-title')).toHaveText(['Achievements','Leaderboard']);
            const tokens=sections.last().getByRole('button',{name:'Leaderboard: Tokens',exact:true});
            await expect(tokens).toHaveAttribute('aria-pressed','true');
            await expectFullyVisible(tokens);
            if(key==='platform-edge-visitor'){
              await expectFullyVisible(sections.first().getByRole('button',{name:'Log in',exact:true}));
              await expectFullyVisible(sections.last().getByText('No tokens earned yet.',{exact:true}));
            }else{
              for(const section of [sections.first(),sections.last()]){
                await expectFullyVisible(section.getByText('Loading…',{exact:true}));
              }
            }
          }
          if(key.startsWith('leaders')){
            const selected=key==='leaders+Friends'?'Friends':'Global';
            const metric=key==='leaders+Wins'?'Wins':'Tokens';
            for(const value of ['All time','Monthly','Weekly','Friends','Global','Tokens','Wins']){
              const tab=page.getByRole('button',{name:'Leaderboard: '+value,exact:true});
              await expect(tab).toHaveAttribute('aria-pressed',String(['All time',selected,metric].includes(value)));
              await expectFullyVisible(tab);
            }
            await expect(page.getByRole('button',{name:'How the leaderboard works',exact:true})).toHaveCount(0);
            if(key==='leaders-empty'){
              await expectFullyVisible(page.getByText('No tokens earned yet.',{exact:true}));
            }else if(key!=='leaders-error'){
              const first=page.getByTestId('leaderboard-entry-0');
              await expect(first).toContainText(metric==='Wins'?'10 wins · 1 tie · 0 losses':'22 tokens');
              await expectFullyVisible(first);
            }
            if(key==='leaders-error'){
              await expectFullyVisible(page.getByText('Rankings unavailable',{exact:true}));
              const retry=page.getByRole('button',{name:'Try again',exact:true});
              await expect(retry).toBeEnabled();
              await expectFullyVisible(retry);
            }
          }
          if(key==='calls-answered+Call info for Ada+Profile'||key==='profile-updated+New chat+Ada'){
            const profile=page.getByRole('dialog',{name:'Profile',exact:true});
            await expect(profile.getByRole('heading',{name:'Ada',exact:true})).toBeVisible();
            await expect(profile.getByText('Online',{exact:true})).toBeVisible();
            for(const name of ['Block','Close dialog']){
              const action=profile.getByRole('button',{name,exact:true});
              await expect(action).toBeEnabled();
              await expectFullyVisible(action);
            }
          }
          if(key==='shop+More+Milestone rewards'){
            const ant=page.getByTestId('store-pass-ten-wins');
            await expect(ant).toContainText('Ant');
            const claim=ant.getByRole('button',{name:'Claim reward',exact:true});
            await expect(claim).toBeEnabled();
            await expectFullyVisible(claim);
            const bat=page.getByTestId('store-pass-three-day-streak');
            await expect(bat).toContainText('Bat');
            await expect(bat.getByText('Claimed',{exact:true})).toBeVisible();
            const bee=page.getByTestId('store-pass-seven-day-streak');
            await expect(bee.getByRole('button',{name:'Keep playing',exact:true})).toBeDisabled();
          }
          if(key==='shop+View details: Ant'){
            const details=page.getByTestId('store-item-details');
            await expectFullyVisible(details.getByText('Profile size',{exact:true}));
            for(const name of ['Try in my look','Save favorite','Milestone rewards']){
              const action=details.getByRole('button',{name,exact:true});
              await expect(action).toBeEnabled();
              await expectFullyVisible(action);
            }
          }
          if(key==='contacts-busy'){
            const dialog=page.getByRole('dialog',{name:'Choose contacts',exact:true});
            const save=dialog.getByRole('button',{name:'Import all (5)',exact:true});
            await expect(save).toBeDisabled();
            await expect(save).toHaveAttribute('aria-busy','true');
            await expect(save).toBeInViewport({ratio:1});
            await expect(save.getByTestId('loading-spinner')).toBeVisible();
            await expect(dialog.getByRole('checkbox',{checked:true})).toHaveCount(5);
            await expect(dialog.getByRole('button',{name:'Cancel',exact:true})).toBeDisabled();
          }
          if(key==='platform-edge-inbox'){
            const dialog=page.getByRole('dialog',{name:'Notifications',exact:true});
            const more=dialog.getByRole('button',{name:'Load more notifications',exact:true});
            await expect(more).toBeDisabled();
            await expect(more).toHaveAttribute('aria-busy','true');
            await expect(more).toBeInViewport({ratio:1});
            await expect(more.getByTestId('loading-spinner')).toBeVisible();
            await expect(dialog.getByText('No notifications yet.',{exact:true})).toHaveCount(0);
          }
          if(key==='platform-chat-inbox'){
            const contacts=page.getByRole('button',{name:'Import Google contacts',exact:true});
            await expect(contacts).toBeVisible();
            await expect(contacts).toBeEnabled();
          }
          if(key==='messages+New chat+Select'||key==='calls+New call+Select'){
            await expectFullyVisible(page.getByText('Selected · Bea',{exact:true}));
            await expectFullyVisible(page.getByTestId('recipient-bea'));
            const actions=key.startsWith('calls+')?['Audio call','Video call']:['Open conversation'];
            for(const name of actions){
              const button=page.getByRole('button',{name,exact:true});
              await expect(button).toBeEnabled();
              await expectFullyVisible(button);
            }
          }
          if(key==='messages+New chat+Search people=Ada'){
            await expectFullyVisible(page.getByRole('button',{name:'Select',exact:true}));
            await expect(page.getByRole('button',{name:'Invite',exact:true})).toHaveCount(0);
            await expect(page.getByText(/on BuildPlay · \d+ to invite/)).toHaveCount(0);
          }
          if(['thread','thread+Emoji','group','group+Weekend players+Play'].includes(key)){
            const latest=key.startsWith('group')?'Who wants to play?':'Good morning';
            await expectFullyVisible(page.getByTestId('chat-transcript').getByText(latest,{exact:true}));
          }
          if(['thread+Ada','group+Weekend players','group+Weekend players+Group name=Team'].includes(key)){
            const group=key.startsWith('group+');
            const dialog=page.getByRole('dialog',{name:group?'Weekend players':'Ada',exact:true});
            const participants=dialog.getByTestId('chat-participant');
            await expect(participants).toHaveCount(group?3:2);
            if(group){
              const field=dialog.getByRole('textbox',{name:'Group name',exact:true});
              const save=dialog.getByRole('button',{name:'Save group name',exact:true});
              const edited=key.endsWith('+Group name=Team');
              await expect(field).toHaveValue(edited?'Team':'Weekend players');
              await expectFullyVisible(field);
              if(edited)await expect(save).toBeEnabled();
              else await expect(save).toBeDisabled();
              await expect(save).toBeInViewport({ratio:1});
            }
            for(const player of (group?['Ada','Bea']:['Ada'])){
              const row=participants.filter({hasText:player});
              for(const name of ['Report abuse','Block']){
                const action=row.getByRole('button',{name,exact:true});
                await expect(action).toBeEnabled();
                await expectFullyVisible(action);
              }
            }
          }
          if(key==='group+Weekend players+Play'){
            await expectFullyVisible(page.getByRole('textbox',{name:'Find a game',exact:true}));
            for(const name of ['Done','Tic-tac-toe']){
              await expectFullyVisible(page.getByRole('button',{name,exact:true}));
            }
          }
          if(key==='platform-chat-games'){
            await page.getByText('Game suggestions unavailable',{exact:true}).waitFor({state:'visible'});
          }
          if(key==='platform-saved-payout'||key==='platform-saved-timer'){
            const details=page.getByTestId('match-details');
            await expect(details).toContainText(key==='platform-saved-payout'?'5 moves':'3 moves');
            const status=key==='platform-saved-payout'?/Your payout: 10 tokens/:/3:00 remaining/;
            await expect(details.getByText(status).first()).toBeInViewport({ratio:1});
            const action=key==='platform-saved-payout'?'Leave match':'Resign';
            await expect(details.getByRole('button',{name:action,exact:true})).toBeInViewport({ratio:1});
          }
          if(key==='build-error'){
            const notice=page.getByRole('alert');
            const retry=page.getByRole('button',{name:'Try again',exact:true});
            await expect(notice).toHaveText('History unavailable');
            await expect(notice).toBeVisible();
            await expect(retry).toBeEnabled();
            await expectFullyVisible(retry);
          }
          const step=result.walkthroughStep;
          if(step>1&&step<15){
            const restart=page.getByTestId('walkthrough-start');
            await expect(restart).toHaveAccessibleName('Replay walkthrough');
            await expectFullyVisible(restart);
          }
          if(step>0&&step<15){
            const forward=page.getByTestId('walkthrough-next');
            await expect(forward).toHaveAccessibleName(step%2===0?'Show move':'Next →');
            await expectFullyVisible(forward);
          }
          if(step>1&&step<15&&step%2===1){
            // A working callback can still belong to a clipped or split row.
            await expect(page.getByTestId('walkthrough-move-progress')).toHaveText(`Move ${(step-1)/2} of 7`);
            const speeds=page.getByTestId(/^walkthrough-speed-/);
            await expect(speeds).toHaveCount(3);
            for(const choice of await speeds.all())await expect(choice).toBeInViewport({ratio:1});
            const tops=await speeds.evaluateAll(nodes=>nodes.map(node=>node.getBoundingClientRect().top));
            expect(Math.max(...tops)-Math.min(...tops)).toBeLessThanOrEqual(1);
            const selected=key.split('+').find(part=>part.startsWith('walkthrough-speed-'))||'walkthrough-speed-1';
            await expect(page.getByTestId(selected)).toHaveAttribute('aria-pressed','true');
            for(const id of ['walkthrough-move-progress','walkthrough-skip-explanation']){
              await expect(page.getByTestId(id)).toBeInViewport({ratio:1});
            }
          }else if(step>0){
            // The navigation can become ready before the docked board shrinks
            // to make room for the caption inside the scroll view.
            const caption=page.getByTestId('walkthrough-text');
            await expect(caption).toHaveText(/\S/);
            await expectFullyVisible(caption);
            const position=page.getByTestId('walkthrough-position');
            await expect(position).toHaveText(`Step ${step} of 15`);
            await expectFullyVisible(position);
            if(step===1){
              const opening=await caption.boundingBox();
              const stage=await page.getByTestId('walkthrough-stage').boundingBox();
              expect(opening.y+opening.height).toBeLessThanOrEqual(stage.y);
            }
          }
          if(key==='login'||key==='platform-edge-edit'){
            const language=page.getByTestId('login-language');
            await expect(language).toHaveAttribute('aria-expanded','false');
            await expectFullyVisible(language);
          }
          if(key==='login'){
            const guest=page.getByRole('button',{name:'Play as guest',exact:true});
            await expect(guest).toBeEnabled();
            await expectFullyVisible(guest);
            const methods=page.getByTestId('login-method-panel');
            await expect(methods.getByTestId('loading-spinner')).toHaveCount(0);
            await expect(methods.getByRole('button')).toHaveCount(1);
          }
          if(key==='platform-edge-region+Choose phone country or region'){
            const more=page.getByRole('button',{name:'Show more',exact:true});
            await expect(more).toBeEnabled();
            await expectFullyVisible(more);
          }
          if(key.endsWith('+Search countries or regions=Canada')||key.endsWith('+Search countries or regions=No such place')){
            await expect(page.getByRole('button',{name:'Show more',exact:true})).toHaveCount(0);
            await expectFullyVisible(key.endsWith('=Canada')
              ?page.getByRole('button',{name:'Canada (+1)',exact:true})
              :page.getByText('No matching countries or regions.',{exact:true}));
          }
          if(key==='platform-edge-edit'){
            // WebKit can finish laying out the account panel before the
            // modal transfers focus. Observe both focus and its visible ring.
            const close=page.getByRole('button',{name:'Close dialog',exact:true});
            await expect(close).toBeFocused();
            await expect(close).toHaveCSS('outline-style','solid');
            await expect(close).toHaveCSS('outline-width','2px');
            await expect(page.getByRole('button',{name:'Link a verified login',exact:true})).toHaveCount(0);
            await expect(page.getByTestId('avatar-picker')).toHaveCount(0);
          }
          if(key==='platform-edge-switch'||key==='platform-edge-switch+Sign out and switch accounts'){
            const dialog=page.getByRole('dialog',{name:'Merge these accounts?',exact:true});
            for(const name of ['Sam','Morgan']){
              await expectFullyVisible(dialog.getByRole('heading',{name,exact:true}));
            }
            await expectFullyVisible(dialog.getByText('25 tokens',{exact:true}));
            await expectFullyVisible(dialog.getByText(/This cannot be undone/));
            await expectFullyVisible(dialog.getByText(/If you switch, you may lose access/));
            const error=dialog.getByText('Could not switch accounts.',{exact:true});
            if(key==='platform-edge-switch')await expect(error).toHaveCount(0);
            else await expectFullyVisible(error);
            for(const name of ['Merge accounts permanently','Stay on current account','Sign out and switch accounts']){
              const button=dialog.getByRole('button',{name,exact:true});
              await expect(button).toBeEnabled();
              await expectFullyVisible(button);
            }
          }
          if(key.startsWith('platform-edge-unlink+')){
            const dialog=page.getByRole('dialog',{name:'Unlink this login?',exact:true});
            await expectFullyVisible(dialog.getByRole('heading',{name:'Email · sam@example.test',exact:true}));
            await expectFullyVisible(dialog.getByText(/This is your last login/));
            if(key.endsWith('+Unlink login')){
              await expectFullyVisible(dialog.getByText('Could not unlink this login.',{exact:true}));
            }
            for(const name of ['Link a verified login','Unlink login','Cancel']){
              const button=dialog.getByRole('button',{name,exact:true});
              await expect(button).toBeEnabled();
              await expectFullyVisible(button);
            }
          }
          if(key.endsWith('+Request account deletion')){
            const card=page.getByTestId('account-profile-card');
            const panel=card.getByTestId('account-deletion-confirmation');
            await card.evaluate(node=>node.scrollIntoView({block:'start'}));
            await expect(card.getByRole('heading',{name:'Sam',exact:true})).toBeInViewport({ratio:1});
            await expect(panel).toBeInViewport({ratio:1});
            const confirm=panel.getByRole('button',{name:'Confirm account deletion',exact:true});
            if(key.startsWith('platform-edge-edit-disconnect+')){
              await expect(confirm).toBeDisabled();
              await expect(panel.getByText('Connect to the internet to update account deletion.',{exact:true})).toBeInViewport({ratio:1});
            }else await expect(confirm).toBeEnabled();
            await expect(panel.getByRole('button',{name:'Keep my account',exact:true})).toBeEnabled();
          }
          const editingProfile=key.startsWith('platform-edge-edit+Edit profile');
          if(key==='platform-edge-edit'||key==='platform-edge-edit-offline'||editingProfile){
            const card=page.getByTestId('account-profile-card');
            await expect(card.getByRole('heading',{name:'Sam',exact:true})).toBeInViewport({ratio:1});
            for(const id of ['account-avatar-button','account-logins-toggle']){
              const toggle=card.getByTestId(id);
              await expect(toggle).toBeEnabled();
              await expect(toggle).toHaveAttribute('aria-expanded','false');
              await expectFullyVisible(toggle);
            }
            const deletion=card.getByRole('button',{name:'Request account deletion',exact:true});
            if(key==='platform-edge-edit-offline')await expect(deletion).toBeDisabled();
            else await expect(deletion).toBeEnabled();
            await expect(deletion).toBeInViewport({ratio:1});
          }
          if(editingProfile){
            const card=page.getByTestId('account-profile-card');
            const picture=card.getByRole('button',{name:'Change profile picture',exact:true});
            await expect(picture).toHaveText('Change profile picture');
            await expect(picture).toHaveAttribute('aria-expanded','false');
            await expectFullyVisible(picture);
            const error=card.getByText('Could not update this profile.',{exact:true});
            if(key.endsWith('+Save'))await expect(error).toBeInViewport({ratio:1});
            else await expect(error).toHaveCount(0);
            const name=card.getByRole('textbox',{name:'Display name',exact:true});
            await expect(name).toHaveValue(key.includes('+Display name=Samantha')?'Samantha':'Sam');
            await expectFullyVisible(name);
            const save=card.getByRole('button',{name:'Save',exact:true});
            await expect(save).toBeEnabled();
            await expectFullyVisible(save);
          }
          if(key==='avatars'){
            const choices=page.getByTestId('avatar-picker').getByRole('button');
            await expect(choices).toHaveCount(2);
            for(const choice of await choices.all()){
              const picture=choice.locator('img');
              await expect(picture).toBeVisible();
              await expect(picture).toBeInViewport({ratio:1});
              await picture.evaluate(image=>image.decode());
              await expect(choice).toBeEnabled();
            }
          }
          if(key==='avatars-error'){
            const picker=page.getByTestId('avatar-picker');
            await expect(picker.getByText('Could not load profile pictures.',{exact:true})).toBeInViewport({ratio:1});
            await expect(picker.getByRole('button')).toHaveCount(0);
          }
        }catch(error){
          // Keep the failed checkpoint and the rest of the inventory.
          report(error.message);
        }
        await page.screenshot({animations:'disabled',caret:'hide',path:'shots/'+String(index).padStart(3,'0')+'.png',timeout:9000});
        // A successful pairedShow can still fail a browser assertion or asset request.
        console.log(index,key,errors.length===errorsBefore?'OK':result.failure||'FAILED');
      }
      fs.writeFileSync('shots/errors.json',JSON.stringify(errors));
      if(errors.length)process.exitCode=1;
    }
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
