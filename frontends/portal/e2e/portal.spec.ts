import {stubDailyChallenge} from './daily-challenge';
import {stubAccountCatalog,stubCatalogRows,waitForAccountCatalog} from './account-catalog';
import {capturePassAndPlaySetup,confirmPassAndPlay,expectCompactPuzzle,expectTurnName,expectPaintedMarks,showFully,selectDrawerItem,checkDrawer,currentMatchId,ensureMatchMenuOpen,matchDetailsDialog,ensureMatchDetailsOpen,ensureMatchDetailsClosed,createGame,submitGameFixture,createUser,createUserWithFixedAvatar,loginAs,E2E_ADMIN_HEADERS,uniqueName,chooseComputerDifficulty} from './helpers';
import {test,expect,Page,APIRequestContext,type Locator} from '@playwright/test';
import {readFileSync} from 'node:fs';
import path from 'node:path';
import sharedCopy from '../src/platform/ui-copy.json';
import messages from '../src/platform/ui-messages.json';

test.use({serviceWorkers:'allow'});

const fixture=JSON.parse(readFileSync(path.resolve(__dirname,'../../../games/declarative/tictactoe.json'),'utf8'));
test.beforeEach(async({baseURL,page,request},info)=>{if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Portal acceptance tests require a disposable loopback server.');if(/^(?:host controls|empty fitted|browser Back from a local|full localized|a delayed browser Back|bundled public-state|a genuinely finished)/.test(info.title))await loginAs(page,await account(request,'Player 1'));});
async function account(request:APIRequestContext,name:string){const response=await request.post('/users',{data:{display_name:name}});expect(response.ok()).toBeTruthy();return response.json();}
async function game(request:APIRequestContext,name:string){const id=await createGame(request,name);const response=await request.get(`/games/${id}`);expect(response.ok(),await response.text()).toBeTruthy();return response.json();}

async function startBundledPassAndPlay(page:Page,setupPath?:string){
  const start=page.getByRole('button',{name:'Pass and play',exact:true});
  // The gallery captures after navigation, which can finish on the loading screen.
  await page.goto('/portal#local').then(()=>expect(start).toBeInViewport({ratio:1}));
  await start.click();
  if(setupPath){
    await capturePassAndPlaySetup(page,setupPath);
  }
  await confirmPassAndPlay(page);
}

test('Pass and play names can be edited before starting and survive a reload',async({page,request},info)=>{
  const owner=await account(request,'Alex');
  await loginAs(page,owner);
  const pass=page.getByTestId('start-bundled-pass-and-play');
  await page.goto('/portal#local').then(()=>expect(pass).toBeInViewport({ratio:1}));
  const setup=page.getByRole('dialog',{name:'Pass and play',exact:true});
  const first=setup.getByRole('textbox',{name:'Player 1',exact:true});
  const second=setup.getByRole('textbox',{name:'Player 2',exact:true});
  const selection=(field:Locator)=>field.evaluate((input:HTMLInputElement)=>
    input.value.slice(input.selectionStart??0,input.selectionEnd??0));
  await pass.click();
  await expect(first).toHaveValue(owner.display_name);
  await expect(second).toHaveValue('Player 2');
  await expect(second).toBeFocused();
  await expect.poll(()=>selection(second)).toBe('Player 2');
  await page.keyboard.type('Discarded');
  await expect(second).toHaveValue('Discarded');
  await setup.getByRole('button',{name:'Cancel',exact:true}).click();
  await expect(setup).toHaveCount(0);
  await expect(page).toHaveURL(/#local$/);
  await expect(page.getByTestId('pass-local-matches')).toHaveCount(0);

  await pass.click();
  await expect(second).toBeFocused();
  await expect.poll(()=>selection(second)).toBe('Player 2');
  await page.keyboard.type('  Sam  ');
  await first.click();
  await expect(first).toBeFocused();
  await expect.poll(()=>selection(first)).toBe(owner.display_name);
  await page.keyboard.type('  Lex  ');
  await expect(first).toBeInViewport({ratio:1});
  await expect(second).toBeInViewport({ratio:1});
  await expect(setup.getByRole('button',{name:'Start match',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('local-match-edited-names.png')});
  await confirmPassAndPlay(page);
  await expectTurnName(page,'Lex');
  await page.getByRole('button',{name:'Cell 1',exact:true}).click()
    .then(()=>expectPaintedMarks(page,1))
    .then(()=>expectTurnName(page,'Sam'))
    .then(()=>expect(page.getByTestId('board-input-pending')).toHaveCount(0));
  await ensureMatchDetailsOpen(page);
  await expect(page.getByText('Saved in the cloud',{exact:true})).toBeVisible();
  await ensureMatchDetailsClosed(page);
  await page.reload();
  await expectPaintedMarks(page,1);
  await expectTurnName(page,'Sam');
  await page.screenshot({path:info.outputPath('local-match-names-after-reload.png')});
});

test('Fun theme restores its party and rainbow logo from the account and switches off cleanly',async({page,request},info)=>{
  await stubAccountCatalog(page.context());
  await loginAs(page,await account(request,'Theme player'));
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const party=page.getByTestId('fun-party');
  const preview=page.getByTestId('fun-preview');
  const mark=page.getByTestId('toolbar-brand').locator('svg');
  const decodeStickers=async(container:Locator)=>{
    const stickers=container.locator('img');
    await stickers.nth(2).waitFor({state:'attached'});
    await stickers.evaluateAll(images=>Promise.all(images.map(image=>(image as HTMLImageElement).decode())));
    await expect(stickers).toHaveCount(3);
  };
  const choose=async(label:'Fun'|'Game Night')=>{
    await selectDrawerItem(page,'account');
    const option=page.getByRole('button',{name:'Theme: '+label,exact:true});
    await option.click().then(async()=>{
      await expect(option).toHaveAttribute('aria-pressed','true');
      if(label==='Fun')await decodeStickers(preview);
      else await preview.waitFor({state:'detached'});
    });
    if(label==='Fun'){
      await expect(preview).toBeVisible();
      await expect(preview).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('fun-theme-preview.png')});
    }else{
      await expect(preview).toHaveCount(0);
      await page.screenshot({path:info.outputPath('game-night-selected.png')});
    }
    await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  };
  await choose('Fun');
  await expect(party).toBeInViewport({ratio:1});
  await expect(mark).toBeVisible();
  // loginAs restores the original login on reload, so the server must supply the theme.
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.reload().then(async()=>{
    await waitForAccountCatalog(page);
    await decodeStickers(party);
  });
  await expect(party).toBeVisible();
  await expect(mark).toBeVisible();
  await page.screenshot({path:info.outputPath('fun-theme.png')});
  await choose('Game Night');
  await expect(page.getByTestId('toolbar-brand')).toBeVisible();
  await expect(party).toHaveCount(0);
  await expect(mark).toHaveCount(0);
  // The ordinary catalog has the same controls as the initial default theme.
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('game-night-catalog.png')});
});

test('host controls and the offline starter game retain all eight languages without changing saves',async({page,request},info)=>{
  test.setTimeout(120000);
  const copy=(source:string,locale:string)=>locale==='en'?source:(sharedCopy as Record<string,Record<string,string>>)[source][locale];
  const locales=(await (await request.get('/i18n/locales')).json()).locales;
  await startBundledPassAndPlay(page,info.outputPath('starter-language-pass-and-play-setup.png'));
  const firstCell=page.getByRole('button',{name:'Cell 1',exact:true});
  await expect(firstCell).toHaveAttribute('aria-disabled','false');
  await expect(page.getByTestId('board-input-pending')).toHaveCount(0);
  await expect(firstCell).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Cell 9',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('starter-language-opening.png')});
  await ensureMatchDetailsOpen(page);await expect(page.getByText('Saved in the cloud',{exact:true})).toBeVisible();await ensureMatchDetailsClosed(page);
  // Constructed roster fixtures exercise the API's valid 200-codepoint names;
  // they are local layout evidence, not a claim of multiplayer browser play.
  const names=['مرحباالعالم世界🙂Ω'.repeat(20), 'Alice العربية 中文 👩🏽‍🚀🦊'.repeat(20)].map(name=>Array.from(name).slice(0,200).join(''));
  await page.evaluate(names=>{for(const key of Object.keys(localStorage).filter(key=>key.startsWith('buildplay.shared.v1.'))){const data=JSON.parse(localStorage.getItem(key)!);for(const match of Object.values(data.local||{}) as any[])match.players.forEach((player:any,index:number)=>{player.name=names[index%names.length];});localStorage.setItem(key,JSON.stringify(data));}},names);
  await page.reload();await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  const saves=()=>page.evaluate(()=>Object.fromEntries(Object.keys(localStorage).filter(key=>key.startsWith('buildplay.shared.v1.')).map(key=>[key,JSON.parse(localStorage.getItem(key)!).local])));
  const original=await saves();
  const initialViewport=page.viewportSize()!;
  const board=await page.getByTestId('game-stage').locator('svg').first().elementHandle();
  for(const locale of ['es','fr','de','pt','zh','hi','ar','en']){
    await selectDrawerItem(page,'account');
    const entry=locales.find((item:any)=>item.code===locale),endonym=entry.native_name||entry.name||locale;
    await page.getByTestId('login-language').click();
    const language=page.getByRole('dialog').getByRole('button',{name:endonym});
    // The translated labels can appear while the language button is still busy.
    await language.click().then(async()=>{
      await expect(page.locator('html')).toHaveAttribute('lang',locale);
      await expect(page.locator('html')).toHaveAttribute('dir',locale==='ar'?'rtl':'ltr');
      await expect(page.getByTestId('login-language')).toHaveAttribute('aria-expanded','false');
      await expect(page.getByTestId('login-language')).toBeEnabled();
    });
    // The menu sweep ends at 1180x820. Preserve that view and also check
    // each translation at the original phone width, including after Spanish.
    const accountViewport=page.viewportSize()!;
    const captureAccount=async(suffix:string)=>{
      for(const option of ['Default','Game Night','Fun']){
        const name=`${copy('Theme',locale)}: ${copy(option,locale)}`;
        const button=page.getByRole('button',{name,exact:true});
        await expect(button).toHaveText(copy(option,locale));
        await expect(button).toBeInViewport({ratio:1});
      }
      await page.screenshot({path:info.outputPath(`account-language-${locale}${suffix}.png`)});
      // Longer notification descriptions can push the preview row below the fold.
      const previews=copy('Show message previews',locale);
      await showFully(page.getByRole('switch',{name:previews,exact:true}));
      await expect(page.getByText(previews,{exact:true})).toBeInViewport({ratio:1});
      const pushLabel=copy('Account push notifications',locale);
      await expect(page.getByRole('switch',{name:pushLabel,exact:true})).toBeInViewport({ratio:1});
      await expect(page.getByText(pushLabel,{exact:true})).toBeInViewport({ratio:1});
      await expect(page.getByRole('button',{name:copy('Enable on this device',locale),exact:true})).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath(`account-previews-${locale}${suffix}.png`)});
      if(locale==='en'){
        const accountMenu=page.getByRole('dialog');
        const rules=accountMenu.getByRole('button',{name:'Community rules',exact:true});
        await showFully(rules);
        await expect(accountMenu.getByRole('button',{name:'Privacy',exact:true})).toBeInViewport({ratio:1});
        await expect(accountMenu.getByRole('button',{name:'Support',exact:true})).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath(`account-resources${suffix}.png`)});
      }
    };
    await captureAccount('');
    if(initialViewport.width<accountViewport.width){
      await page.setViewportSize(initialViewport);
      await showFully(page.getByTestId('login-language'));
      await captureAccount('-phone');
      await page.setViewportSize(accountViewport);
    }
    await page.getByRole('button',{name:copy('Close dialog',locale),exact:true}).click();
    await expect(page.getByRole('button',{name:copy('Suggest a move',locale),exact:true})).toBeVisible();
    if(page.viewportSize()!.width>=1160){
      const brand=page.getByTestId('toolbar-brand');
      const label=brand.getByTestId('toolbar-return-label');
      await expect(label).toHaveText(copy('Back to games',locale));
      await expect.poll(()=>label.evaluate(node=>node.scrollWidth<=node.clientWidth)).toBe(true);
      const wordmark=(await brand.getByText('BuildPlay',{exact:true}).boundingBox())!;
      expect(wordmark.x+wordmark.width).toBeLessThanOrEqual((await label.boundingBox())!.x);
    }
    const cell=locale==='en'?'Cell {n}':fixture.translations[locale].client_strings.cell;
    await expect(page.getByRole('button',{name:cell.replace('{n}','1'),exact:true})).toBeVisible();
    await page.screenshot({path:info.outputPath(`board-language-${locale}.png`)});
    expect(await board!.evaluate(node=>node===document.querySelector('[data-testid="game-stage"] svg'))).toBe(true);
    await ensureMatchDetailsOpen(page);
    for(const size of [{width:320,height:480},{width:480,height:320},{width:820,height:1180},{width:1180,height:820}]){
      await page.setViewportSize(size);
      for(const name of names){const label=page.getByText(name,{exact:true});await expect(label).toHaveText(name);await expect.poll(async()=>{const box=(await label.boundingBox())!;return box.x>=-1&&box.x+box.width<=size.width+1;}).toBe(true);}
      await expect(matchDetailsDialog(page)).toHaveAccessibleName(copy('Match details',locale));
      await page.screenshot({path:info.outputPath(`menu-${locale}-${size.width}x${size.height}.png`)});
      if(size.width===320&&(locale==='ar'||locale==='en')){
        // The long roster pushes the sound control below the opening view.
        // Retain both labels and the explanation together in each direction.
        const sound=page.getByTestId('match-sound-toggle');
        const soundRow=sound.locator('..');
        const explanation=sound.locator('xpath=following-sibling::*[1]');
        const preference=()=>page.evaluate(()=>localStorage.getItem('buildplay:game-sounds:v1'));
        await showFully(soundRow);
        await expect(explanation).toHaveText(/\S/);
        await expect(explanation).toHaveText(copy('Sound effects are quiet and only play for new moves.',locale));
        await expect(explanation).toBeInViewport({ratio:1});
        await expect(sound).toBeEnabled();
        await expect(sound).toHaveAttribute('aria-pressed','false');
        const muted=await sound.innerText();
        await expect(sound).toContainText(copy('Sound off',locale));
        expect(muted.trim()).not.toBe('');
        await page.screenshot({path:info.outputPath(`sound-off-${locale}.png`)});
        await sound.click();
        await expect(sound).toHaveAttribute('aria-pressed','true');
        await expect(sound).toHaveText(/\S/);
        await expect(sound).not.toHaveText(muted);
        await expect(sound).toContainText(copy('Sound on',locale));
        await expect.poll(preference).toBe('on');
        await expect(soundRow).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath(`sound-on-${locale}.png`)});
        await sound.click();
        await expect(sound).toHaveAttribute('aria-pressed','false');
        await expect(sound).toHaveText(muted);
        await expect.poll(preference).toBe('off');
        for(const [index,name] of names.entries()){
          const label=page.getByText(name,{exact:true});
          await showFully(label);
          await page.screenshot({path:info.outputPath(`roster-${locale}-${index}.png`)});
        }
      }
      await expect(page.getByTestId('match-code')).toHaveCount(0);
      if(size.height===320&&(locale==='ar'||locale==='en')){
        const share=page.getByRole('button',{name:copy('Share match',locale),exact:true});
        await showFully(share);
        await expect(share).toBeEnabled();
        await page.screenshot({path:info.outputPath(`share-match-${locale}-landscape.png`)});
      }
    }
    await matchDetailsDialog(page).getByRole('button',{name:copy('Close dialog',locale),exact:true}).click();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  }
  // Switching back to English must retain the starter's instructions.
  await ensureMatchDetailsOpen(page);
  const help=page.getByRole('button',{name:'How to play',exact:true});
  await showFully(help);
  await help.click();
  const instructions=page.getByTestId('game-instructions');
  await expect(instructions).toContainText(fixture.rules);
  await expect(instructions).toContainText(fixture.ui_instructions);
  await expect(instructions).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('starter-english-instructions.png')});
  expect(await saves()).toEqual(original);
});

test('short screens refit the complete board after rotation and resizing without page scrolling',async({page,request},info)=>{
  await loginAs(page,await createUserWithFixedAvatar(request,'Player 1'));
  await page.setViewportSize({width:390,height:844});
  const start=page.getByRole('button',{name:'Pass and play',exact:true});
  await page.goto('/portal#local').then(()=>expect(start).toBeInViewport({ratio:1}));
  await start.click();
  await capturePassAndPlaySetup(page,info.outputPath('fitted-match-setup.png'));
  await confirmPassAndPlay(page);
  const board=page.getByLabel('Game board. Use pieces and highlighted destinations.');
  const canvas=board.locator('svg').first();await expect(page.getByRole('button',{name:'Cell 9',exact:true})).toBeAttached();
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  const lastCell=page.getByRole('button',{name:'Cell 9',exact:true});
  const pending=page.getByTestId('board-input-pending');
  await expect(pending).toHaveCount(0);
  await expect(lastCell).toHaveAttribute('aria-disabled','false');
  await expect(lastCell).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('fitted-opening-board.png')});
  const route=page.url(),id=await currentMatchId(page);
  const savedMoves=()=>page.evaluate(id=>{for(const key of Object.keys(localStorage).filter(key=>key.startsWith('buildplay.shared.v1.'))){const match=JSON.parse(localStorage.getItem(key)!).local?.[id];if(match)return match.move_count;}return null;},id);
  for(const [index,viewport] of [{width:320,height:480},{width:480,height:320},{width:844,height:390},{width:390,height:844},{width:1024,height:600},{width:600,height:1024}].entries()){
    const original=await canvas.elementHandle(),cell=page.getByRole('button',{name:`Cell ${9-index}`,exact:true});
    await expect(cell).toHaveAttribute('aria-disabled','false');
    await board.focus();await page.keyboard.press('+');await page.keyboard.press('ArrowRight');
    await expect(canvas).not.toHaveAttribute('viewBox','0 0 600 560');
    await page.setViewportSize(viewport);
    await expect(canvas).toHaveAttribute('viewBox','0 0 600 560');
    await expect.poll(async()=>{const box=(await board.boundingBox())!;return box.x>=-1&&box.y>=-1&&box.x+box.width<=viewport.width+1&&box.y+box.height<=viewport.height+1;}).toBe(true);
    const geometry=(await board.boundingBox())!;expect(geometry.width).toBeCloseTo(viewport.width,0);
    await expect.poll(()=>cell.evaluate(node=>{const r=node.getBoundingClientRect();return r.x>=0&&r.y>=0&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1&&node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));})).toBe(true);
    expect(await board.evaluate(node=>{for(let p:HTMLElement|null=node as HTMLElement;p;p=p.parentElement)if(p.scrollHeight>p.clientHeight+1||p.scrollWidth>p.clientWidth+1)return false;return true;})).toBe(true);
    expect(await original!.evaluate(node=>node.isConnected)).toBe(true);expect(page.url()).toBe(route);
    if(viewport.width>=844){
      const wordmark=page.getByTestId('toolbar-brand').getByText('BuildPlay',{exact:true});
      await expect(wordmark).toBeInViewport({ratio:1});
      expect(await wordmark.evaluate(node=>node.scrollWidth<=node.clientWidth)).toBe(true);
    }
    await expect(pending).toHaveCount(0);
    await expect(cell).toHaveAttribute('aria-disabled','false');
    await page.screenshot({path:info.outputPath(`fitted-board-${viewport.width}x${viewport.height}.png`)});
    // The very first physical pointer gesture after resize and keyboard zoom
    // must play the intended square in this same saved match.
    await expectTurnName(page,`Player ${index%2+1}`);
    await cell.click().then(()=>expectPaintedMarks(page,index+1));
    await expect(cell).toHaveCount(0);await expect.poll(savedMoves).toBe(index+1);
    await expect(page.getByRole('button',{name:'I’m ready'})).toHaveCount(0);
    // On short screens a single mark can merge with the pre-tap layout.
    await page.screenshot({path:info.outputPath(`fitted-move-${viewport.width}x${viewport.height}.png`)});
  }
  // Force the modal to overflow independently of the fitted board.
  await page.setViewportSize({width:390,height:480});
  await ensureMatchDetailsOpen(page);
  await expect(matchDetailsDialog(page)).toBeVisible();
  const port=await page.getByTestId('match-details').evaluateHandle(node=>{for(let p=node.parentElement;p;p=p.parentElement)if(/auto|scroll/.test(getComputedStyle(p).overflowY))return p;throw new Error('Missing details scroll view');});
  const modalCenter=await port.evaluate(node=>{const box=node.getBoundingClientRect();return {x:box.x+box.width/2,y:box.y+box.height/2};});
  await page.mouse.move(modalCenter.x,modalCenter.y);await page.mouse.wheel(0,1800);
  await expect.poll(()=>port.evaluate(node=>node.scrollTop)).toBeGreaterThan(0);
  await showFully(page.getByRole('button',{name:'Share match',exact:true}));
  await expect(page.getByTestId('match-code')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('scrolled-match-details.png')});
  const saved=matchDetailsDialog(page).getByText('Saved in the cloud',{exact:true});
  await showFully(saved);
  await expect(page.getByTestId('match-details').getByText(/^6 moves/)).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('resized-match-save.png')});
  await ensureMatchDetailsClosed(page);
  await expect(page.getByTestId('match-details')).toHaveCount(0);
  await expect(canvas).toHaveAttribute('viewBox','0 0 600 560');
  await expect.poll(async()=>{const box=(await board.boundingBox())!;return box.y>=-1&&box.y+box.height<=481;}).toBe(true);
  await page.getByRole('button',{name:'Cell 2',exact:true}).click().then(()=>expectPaintedMarks(page,7));
  await expect.poll(savedMoves).toBe(7);expect(page.url()).toBe(route);
  await expect(pending).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Cell 3',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('fitted-board-after-details.png')});
});

test('empty fitted board space does not scroll or pan and retains real piece taps',async({page,isMobile},info)=>{
  test.skip(!isMobile,'Uses the mobile project’s native touch input');
  await page.setViewportSize({width:480,height:180});
  const start=page.getByRole('button',{name:'Pass and play',exact:true});
  await page.goto('/portal#local').then(()=>start.waitFor());
  await start.scrollIntoViewIfNeeded();
  await expect(start).toBeInViewport({ratio:1});
  const setup=page.getByRole('dialog',{name:'Pass and play',exact:true});
  await start.click().then(async()=>{
    await expect(setup.getByRole('textbox',{name:'Player 2',exact:true})).toBeFocused();
    await expect(setup.getByText('Player 2',{exact:true})).toBeInViewport({ratio:1});
  });
  for(const player of ['Player 1','Player 2']){
    const name=setup.getByRole('textbox',{name:player,exact:true});
    // Center the whole field. Centering just the input crops its caption
    // in the 180px landscape dialog.
    await showFully(name.locator('..'));
    await expect(setup.getByText(player,{exact:true})).toBeInViewport({ratio:1});
    await expect(name).toBeInViewport({ratio:1});
    await expect(name).toBeEditable();
    await page.screenshot({path:info.outputPath(`short-landscape-${player.toLowerCase().replace(' ','-')}.png`)});
  }
  await capturePassAndPlaySetup(page,info.outputPath('short-landscape-start-action.png'));
  await confirmPassAndPlay(page);
  const board=page.getByLabel('Game board. Use pieces and highlighted destinations.');
  const cell=page.getByRole('button',{name:'Cell 9',exact:true});await expect(cell).toBeInViewport();
  const before=await board.evaluate(node=>{const values=[];for(let p:HTMLElement|null=node as HTMLElement;p;p=p.parentElement)values.push(p.scrollTop);return values;});
  const remote=page.getByTestId('match-floating-controls');
  await expect.poll(async()=>{
    const [boardBox,remoteBox]=await Promise.all([board.boundingBox(),remote.boundingBox()]);
    return Boolean(boardBox&&remoteBox&&remoteBox.y+remoteBox.height<=boardBox.y+1);
  }).toBe(true);
  const bounds=(await board.boundingBox())!;
  const startY=Math.floor(bounds.y+bounds.height-5);
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:5,y:startY,id:1}]});
  for(let step=1;step<=8;step++){await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:5,y:startY-(startY-bounds.y-5)*step/8,id:1}]});await page.waitForTimeout(16);}
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  expect(await board.evaluate(node=>{const values=[];for(let p:HTMLElement|null=node as HTMLElement;p;p=p.parentElement)values.push(p.scrollTop);return values;})).toEqual(before);
  await expect(board.locator('svg').first()).toHaveAttribute('viewBox','0 0 600 560');await expect(cell).toBeVisible();
  await expect(cell).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('fitted-after-swipe.png')});
  await cell.tap().then(()=>expectPaintedMarks(page,1));await expect(cell).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeAttached();await expect(page.getByRole('button',{name:'I’m ready'})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('fitted-after-tap.png')});
});

test('the computer card explains the mark assignment before starting Tic-Tac-Toe',async({page,request},info)=>{
  const hint='You are randomly assigned X or O. X goes first.';
  const name=uniqueName('Tic-Tac-Toe');
  const id=await createGame(request,name,{matchDisplay:{computer_setup_hint:{en:hint}}});
  await loginAs(page,await account(request,'Computer player'));
  await page.setViewportSize({width:390,height:844});
  const cover=page.getByRole('img',{name,exact:true});
  await page.goto(`/portal#game=${id}`).then(()=>
    cover.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode()));
  const card=page.getByTestId('play-computer');
  await expect(card.getByText(hint,{exact:true})).toBeInViewport({ratio:1});
  await expect(card.getByText(/seat is chosen randomly/)).toHaveCount(0);
  const play=card.getByRole('button',{name:'Play against the computer',exact:true});
  await expect(play).toBeEnabled();
  await expect(play).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('computer-game-mark-assignment.png')});
  await showFully(card);
  await expect(play).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('computer-setup-full-card.png')});
});

test('the address bar shares a multiplayer lobby and keeps the same link after play starts',async({page,request,browser,baseURL},info)=>{
  const user=await account(request,'Reload player'),created=await game(request,uniqueName('Reload game'));
  await loginAs(page,user);
  const invite=page.getByTestId('play-online').getByRole('button',{name:'Invite your friends to play',exact:true});
  await page.goto(`/portal#game=${created.id}`).then(()=>expect(invite).toBeEnabled());
  await expect(page.getByText('Computer opponents',{exact:true})).toHaveCount(0);
  await expect(page.getByText('Who can join?',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Find an open match',exact:true})).toHaveCount(0);
  await expect(page.getByTestId('play-computer').getByRole('button',{name:'Play against the computer',exact:true})).toBeVisible();
  const leaderboard=page.getByTestId('game-leaderboard');
  await showFully(leaderboard);
  await page.screenshot({path:info.outputPath('shared-lobby-leaderboard.png')});
  await showFully(page.getByTestId('play-online'));
  await expect(invite).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('shared-lobby-invite-choice.png')});
  await invite.click();
  const setup=page.getByRole('dialog',{name:'Multiplayer',exact:true});
  const options=setup.getByRole('button',{name:'Match options',exact:true});
  const createInvite=setup.getByRole('button',{name:'Create invite',exact:true});
  await options.click();
  const threeMinutes=setup.getByRole('button',{name:'Time per move: 3 min',exact:true});
  await threeMinutes.click();
  await expect(threeMinutes).toHaveAttribute('aria-pressed','true');
  await expect(threeMinutes).toBeInViewport({ratio:1});
  await expect(createInvite).toBeInViewport({ratio:1});
  // The phone overview ends partway through the clock fields. Keep both
  // scroll positions in the CI report as well as the website audit gallery.
  await expect(setup.getByRole('textbox',{name:'Ready window in seconds',exact:true})).toHaveValue('300');
  const overview='shared-lobby-timed-options.png';
  await info.attach(overview,{body:await page.screenshot({path:info.outputPath(overview)}),contentType:'image/png'});
  const timeBank=setup.getByRole('textbox',{name:'Time bank per player in seconds',exact:true});
  await showFully(timeBank);
  await expect(timeBank).toBeEditable();
  await expect(timeBank).toHaveValue('600');
  await expect(createInvite).toBeInViewport({ratio:1});
  const bankView='shared-lobby-time-bank.png';
  await info.attach(bankView,{body:await page.screenshot({path:info.outputPath(bankView)}),contentType:'image/png'});
  await setup.getByRole('button',{name:'Time per move: No clock',exact:true}).click();
  await options.click();
  const share=page.getByRole('button',{name:'Share link',exact:true});
  // The pending save has its own held-request journey in network-feedback.
  const creation=page.waitForRequest(request=>request.method()==='POST'&&new URL(request.url()).pathname==='/matches');
  await createInvite.click().then(()=>showFully(share));
  const submitted=await creation,body=submitted.postDataJSON();
  expect(body).toEqual({game_id:created.id,bet_per_player:0,turn_seconds:null,match_kind:'multiplayer',target_player_count:2,num_computer_opponents:0,client_match_id:expect.any(String)});
  expect(body.client_match_id).toBeTruthy();expect(submitted.headers()['idempotency-key']).toBe(body.client_match_id);
  await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeVisible();
  await expect(page.getByText(/^(?:Public match|Invite only)$/)).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Add a computer',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Remove a computer',exact:true})).toHaveCount(0);
  const selected=body.client_match_id;
  const state=await (await request.get(`/matches/${selected}`)).json();
  expect(state.id).toBe(body.client_match_id);expect(state.match_kind).toBe('multiplayer');
  expect(state.players).toHaveLength(1);expect(state.players[0].kind).toBe('human');
  expect(state).not.toHaveProperty('private');
  expect(state.invite_code).toMatch(/^[a-z]{4}$/);
  await expect(page).toHaveURL(new RegExp(`/match/${state.invite_code}$`));
  const resumed=page.waitForResponse(response=>new URL(response.url()).pathname===`/invites/${state.invite_code}`);
  // A cached invitation can appear before the restored game details.
  // Center Share after the player requirement has taken its final space.
  await page.reload().then(()=>resumed)
    .then(()=>page.getByText('1 of 2 seats filled. The match starts automatically when all seats are filled.',{exact:true}).waitFor())
    .then(()=>showFully(share));
  await page.screenshot({path:info.outputPath('restored-lobby.png')});
  await expect(page.getByRole('button',{name:'Share link',exact:true})).toBeVisible();
  await page.getByTestId('match-code').scrollIntoViewIfNeeded();
  await expect(page.getByTestId('match-code')).toHaveText(state.invite_code);
  await expect(page.getByRole('button',{name:'Copy code',exact:true})).toBeInViewport({ratio:1});
  const inviteUrl=page.url();
  await expect(page).toHaveURL(new RegExp(`/match/${state.invite_code}$`));
  expect(await page.evaluate(id=>Object.keys(localStorage).filter(key=>key.startsWith('buildplay.shared.v1.')).some(key=>{const data=JSON.parse(localStorage.getItem(key)!);return data.selectedId===id&&data.responses?.[`/matches/${id}`]?.id===id;}),body.client_match_id)).toBe(true);
  const opened:string[]=[];page.on('request',request=>opened.push(new URL(request.url()).pathname));
  const waiting=page.getByTestId(`match-card-${selected}`);
  // Establish the host's unread baseline before the guest joins. Otherwise
  // the join can be treated as an old notification on a slow initial read.
  const initialInbox=page.waitForResponse(response=>response.url().includes('/users/me/notifications?'));
  await page.goto('/portal#matches').then(()=>waiting.waitFor());
  await initialInbox;
  await waiting.scrollIntoViewIfNeeded();
  await expect(waiting.getByRole('button',{name:'Open match',exact:true})).toBeInViewport({ratio:1});
  await expect(waiting.getByRole('button',{name:'Leave',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByText('Open matches you can join',{exact:true})).toHaveCount(0);
  expect(opened).not.toContain('/matches/open');expect(opened).not.toContain('/v2/matches/open');
  const guest=await account(request,'Copied link guest');
  const guestContext=await browser.newContext({baseURL,viewport:page.viewportSize()!});
  try {
    const joined=await guestContext.newPage();
    await loginAs(joined,guest);
    const playable=()=>expect(joined.getByRole('button',{name:'Cell 1',exact:true})).toBeEnabled();
    // A join can reach the host's inbox before the updated player profile.
    // The gallery records both tabs as soon as this navigation completes.
    const alert=page.getByTestId('foreground-notification');
    const opponentTitle=waiting.getByRole('heading');
    await joined.goto(inviteUrl).then(()=>Promise.all([
      playable(),
      expect(alert).toContainText(guest.display_name,{timeout:15000}),
      expect(opponentTitle).toContainText(guest.display_name,{timeout:15000}),
    ]));
    await expect(joined.getByTestId('game-stage')).toBeVisible();
    await expect(joined.getByRole('button',{name:'Cell 1',exact:true})).toBeInViewport({ratio:1});
    await expect(joined).toHaveURL(inviteUrl);
    // Record the host alert deliberately instead of racing the last capture.
    await expect(alert).toContainText('Copied link guest',{timeout:15000});
    await expect(alert).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('shared-lobby-guest-joined-alert.png')});
    await alert.getByRole('button',{name:'Dismiss',exact:true}).click();
    await expect(alert).toHaveCount(0);
    await expect(opponentTitle).toContainText(guest.display_name,{timeout:15000});
    await showFully(opponentTitle);
    await page.screenshot({path:info.outputPath('shared-lobby-joined-opponent.png')});
    await joined.reload().then(playable);
    await expect(joined.getByTestId('game-stage')).toBeVisible();
    await expect(joined.getByRole('button',{name:'Cell 1',exact:true})).toBeInViewport({ratio:1});
    await expect(joined).toHaveURL(inviteUrl);
    await joined.screenshot({path:info.outputPath('restored-guest-board.png')});
    const {visibleTurnReady}=await import('../../../audit/blind-play-observation.mjs');
    const ready=()=>joined.evaluate(visibleTurnReady,guest.display_name);
    await expect.poll(ready).toBe(true);
    // Hold the real modal at zero opacity to exercise the start of its fade.
    const transparency=await joined.addStyleTag({content:'[aria-modal="true"] { opacity: 0 !important; }'});
    await joined.getByTestId('toolbar-notifications').click();
    const modal=joined.locator('[aria-modal="true"]').filter({has:joined.getByRole('button',{name:'Close dialog',exact:true})});
    await expect(modal).toBeAttached();
    expect(await modal.evaluate(node=>node.checkVisibility({opacityProperty:true}))).toBe(false);
    expect(await modal.evaluate(node=>node.contains(document.elementFromPoint(innerWidth/2,innerHeight/2)))).toBe(true);
    expect(await ready()).toBe(false);
    await transparency.evaluate(node=>node.remove());
    await expect.poll(()=>modal.evaluate(node=>node.checkVisibility({opacityProperty:true}))).toBe(true);
    await joined.screenshot({path:info.outputPath('restored-guest-notifications.png')});
    await modal.getByRole('button',{name:'Close dialog',exact:true}).click();
    await expect.poll(ready).toBe(true);
  } finally { await guestContext.close(); }
});

test('spectators can watch existing matches after the game leaves the catalog',async({page,request},info)=>{
  await loginAs(page,await account(request,'Archived match spectator'));
  const host=await account(request,'Archived match host'),opponent=await account(request,'Archived match opponent'),created=await game(request,uniqueName('Archived public match'));
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const response=await request.post('/matches',{headers,data:{game_id:created.id}});expect(response.ok()).toBeTruthy();const match=await response.json();
  const joined=await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password}});expect(joined.ok()).toBeTruthy();
  const moved=await request.post(`/matches/${match.id}/moves`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password},data:{move:{cell:0},expected_move_count:0}});expect(moved.ok()).toBeTruthy();
  const withdrawal=await request.post(`/games/${created.id}/unpublish`,{headers:E2E_ADMIN_HEADERS});expect(withdrawal.ok(),await withdrawal.text()).toBeTruthy();
  expect((await request.get(`/games/${created.id}/versions/${created.version}`)).status()).toBe(404);
  const packageResponse=page.waitForResponse(response=>new URL(response.url()).pathname===`/matches/${match.id}/game`);
  const board=page.getByTestId('game-stage');
  // The spectator SVG mounts before the archived package paints its move.
  const painted=async()=>{
    await expectPaintedMarks(page,1,board);
    await expect(board.getByRole('img',{name:'X',exact:true})).toBeInViewport({ratio:1});
  };
  await page.goto(`/portal#match=${match.id}`).then(painted);
  expect((await packageResponse).ok()).toBeTruthy();
  const details=page.getByTestId('match-details');
  const title=details.getByRole('heading',{name:created.name,exact:true});
  const status=details.getByText('Game in progress',{exact:true});
  for(const reload of [false,true]){
    if(reload){await page.reload().then(painted);}
    await expect(board.locator('svg').first()).toBeInViewport({ratio:1});
    await expect(board.locator('[role="button"][aria-disabled="false"]')).toHaveCount(0);
    if(reload){
      await page.screenshot({path:info.outputPath('archived-spectator-reload.png')});
    }
    await ensureMatchDetailsOpen(page);
    await expect(title).toHaveText(created.name);
    await status.scrollIntoViewIfNeeded();
    await expect(title).toBeInViewport({ratio:1});
    await expect(status).toBeInViewport({ratio:1});
    if(reload){
      await page.screenshot({path:info.outputPath('archived-spectator-title.png')});
    }
    await expect(details.getByRole('button',{name:'Back to matches',exact:true})).toHaveCount(0);
    await showFully(details.getByText('Current turn',{exact:true}));
    await expect(details.getByRole('button',{name:'Leave match',exact:true})).toHaveCount(0);
    if(reload){
      await page.screenshot({path:info.outputPath('archived-spectator-turn.png')});
    }
    await expect(page.getByText(/^(?:Public match|Invite only)$/)).toHaveCount(0);
  }
});

test('a failed direct game load offers a return to the catalog',async({page,request},info)=>{
  await stubAccountCatalog(page.context());
  const visitor=await account(request,'Direct game visitor');
  await loginAs(page,visitor);
  // Startup and live reconciliation can both read the new account while
  // the game fails. Keep unrelated reads from exhausting request admission
  // and opening an automatic report over the recovery action.
  await page.route('**/users/me/attention',route=>route.fulfill({json:{
    streak:0,chats:0,calls:0,matches:0,build:0,feedback:0,
  }}));
  await page.route('**/users/me/notifications?*',route=>route.fulfill({json:{
    items:[],next_cursor:null,unread_count:0,
  }}));
  await page.route('**/matches',route=>route.request().method()==='GET'?route.fulfill({json:[]}):route.fallback());
  const id='00000000-0000-4000-8000-00000000b710';
  await page.context().route('**/games/'+id,route=>route.fulfill({status:503,json:{detail:'Fixture temporarily unavailable'}}));
  const back=page.getByRole('button',{name:'Back to games',exact:true});
  await page.goto('/portal#game='+id).then(async()=>{
    await back.waitFor();
    const images=['toolbar-brand'];
    if(visitor.picture_url)images.push('toolbar-account');
    await Promise.all(images.map(testId=>page.getByTestId(testId).locator('img')
      .evaluate((image:HTMLImageElement)=>image.decode())));
  });
  await expect(back).toBeVisible();
  await expect(page.getByText(/^Offline · pending saves:/)).toHaveCount(0);
  await expect(page.getByText('Loading game…',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Don’t send',exact:true})).toHaveCount(0);
  const failure=page.getByText('Fixture temporarily unavailable',{exact:true});
  await expect(failure).toBeInViewport({ratio:1});
  await expect(back).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('direct-game-unavailable.png')});
  await back.click().then(()=>waitForAccountCatalog(page));
  await expect(failure).toHaveCount(0);
  await expect(back).toHaveCount(0);
  await expect(page.getByRole('combobox',{name:'Search games',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Don’t send',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('direct-game-catalog-restored.png')});
});

test('a visible catalog row and cover recover from gateway timeouts without reopening the catalog',async({page,request},info)=>{
  await stubDailyChallenge(page.context(),'not_played');
  await loginAs(page,await account(request,'Catalog recovery viewer'));
  const rules=await game(request,uniqueName('Catalog row recovery'));
  const coverPath=`/games/${rules.id}/versions/${rules.version}/cover`;
  const card={id:rules.id,version:rules.version,name:rules.name,description:rules.description,cover_url:coverPath,
    allowed_player_counts:rules.allowed_player_counts,renderer_type:rules.renderer_type};
  await page.setViewportSize({width:1100,height:1000});
  // Keep the loading view in place until its controls and pixels are captured.
  // The third manifest response can otherwise paint the row between the two.
  let manifests=0,releaseManifest!:()=>void;
  const pendingManifest=new Promise<void>(resolve=>{releaseManifest=resolve;});
  await page.context().route('**/v2/games/carousels',async route=>{
    if (++manifests<=2) return route.fulfill({status:504,json:{detail:'Gateway timeout'}});
    await pendingManifest;
    return route.fulfill({json:[{id:'miscellaneous',title:'Miscellaneous'}]});
  });
  let reads=0;
  await page.context().route('**/v2/games/carousels/miscellaneous?*',route=>{
    if (++reads===1) return route.fulfill({status:504,json:{detail:'Gateway timeout'}});
    return route.fulfill({json:{items:[card],next_cursor:null}});
  });
  let covers=0,releaseCover!:()=>void;
  const waiting=new Promise<void>(resolve=>{releaseCover=resolve;});
  await page.context().route('**'+coverPath,async route=>{
    if (++covers<=2) return route.fulfill({status:504});
    await waiting;
    return route.fulfill({contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" fill="blue"/></svg>'});
  });
  const row=page.getByTestId('category-miscellaneous');
  try{
    try{
      await page.goto('/portal').then(()=>page.getByTestId('daily-seed-play').waitFor());
      await expect(page.getByTestId('catalog-loading')).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('catalog-manifest-pending.png')});
    }finally{releaseManifest();}
    const detail=row.getByRole('link',{name:card.name,exact:true});
    await expect(detail).toBeVisible();
    await showFully(detail);
    await expect(row.getByRole('button',{name:/^Game details: /})).toBeInViewport({ratio:1});
    expect(manifests).toBe(3);
    await expect(page.getByText('Gateway timeout',{exact:true})).toHaveCount(0);
    expect(reads).toBe(2);
    await expect(row.getByText('◇',{exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('catalog-cover-pending.png')});
  }finally{releaseCover();}
  const art=page.getByRole('img',{name:card.name,exact:true});
  await expect(art).toBeVisible({timeout:15000});
  await art.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode());
  await expect(art).toBeInViewport({ratio:1});
  await expect(row.getByText('◇',{exact:true})).toHaveCount(0);
  await expect(row.getByRole('button',{name:/^Game details: /})).toBeInViewport({ratio:1});
  expect(covers).toBe(3);
  // Only the small cover changes. Preserve the decoded result separately
  // from the placeholder even when the rest of the catalog is identical.
  await page.screenshot({path:info.outputPath('catalog-cover-recovered.png')});
});

test('the first play-mode tap works while an uncached game is downloading',async({page,request},info)=>{
  const rules=await game(request,uniqueName('First match'));
  const card={id:rules.id,version:rules.version,name:rules.name,description:rules.description,
    allowed_player_counts:rules.allowed_player_counts,renderer_type:rules.renderer_type};
  await loginAs(page,await account(request,'First game guest'));
  await stubDailyChallenge(page.context(),'not_played');
  await page.context().route('**/v2/games/carousels',route=>route.fulfill({json:[{id:'miscellaneous',title:'Miscellaneous'}]}));
  await page.context().route('**/v2/games/carousels/miscellaneous?*',route=>route.fulfill({json:{items:[card],next_cursor:null}}));
  let release!:()=>void,downloads=0;
  const downloading=new Promise<void>(resolve=>{release=resolve;});
  await page.context().route(url=>url.pathname==='/games/'+rules.id,async route=>{
    downloads++;await downloading;await route.continue();
  });
  try {
    const row=page.getByTestId('category-miscellaneous');
    const details=row.getByRole('button',{name:`Game details: ${card.name}`,exact:true});
    await page.goto('/portal').then(()=>showFully(row.getByRole('link',{name:card.name,exact:true})));
    await expect(details).toHaveText('Game details');
    await page.screenshot({path:info.outputPath('first-download-catalog-card.png')});
    await details.click();
    await expect(page.getByRole('heading',{name:'How would you like to play?',exact:true})).toBeVisible();
    const pass=page.getByRole('button',{name:'Pass and play',exact:true});
    await showFully(page.getByTestId('game-leaderboard'));
    await page.screenshot({path:info.outputPath('first-download-game-leaderboard.png')});
    // Keep the first tap in the same position regardless of browser auto-scroll.
    await showFully(pass);
    await expect(pass).toBeEnabled();
    await page.screenshot({path:info.outputPath('first-download-play-actions.png')});
    await pass.click();
    await capturePassAndPlaySetup(page,info.outputPath('first-download-pass-setup.png'));
    const confirm=page.getByRole('dialog',{name:'Pass and play',exact:true}).getByRole('button',{name:'Start match',exact:true});
    await confirmPassAndPlay(page);
    await expect.poll(()=>downloads).toBe(1);
    await expect(confirm).toBeDisabled();
    await expect(confirm.getByTestId('loading-spinner')).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('first-download-in-progress.png')});
    release();
    await expect(page).toHaveURL(/\/match\/[a-z]+$/);
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeEnabled();
    await expect(page.getByTestId('game-stage')).toBeVisible();
    await page.screenshot({path:info.outputPath('first-download-ready-board.png')});
    expect(downloads).toBe(1);
  } finally {release();}
});

test('Read rules opens from a catalog summary while the game package is downloading',async({page,request},info)=>{
  await loginAs(page,await account(request,'Instructions viewer'));
  const description='Get three of your marks in a row on a 3×3 grid.';
  const id=await submitGameFixture(request,{...fixture,name:uniqueName('Downloading instructions'),description});
  const response=await request.get(`/games/${id}`);
  expect(response.ok()).toBeTruthy();
  const created=await response.json();
  const card={id:created.id,version:created.version,name:created.name,description:created.description,
    allowed_player_counts:created.allowed_player_counts,renderer_type:created.renderer_type};
  await page.setViewportSize({width:390,height:844});
  await stubDailyChallenge(page.context(),'not_played');
  await page.context().route('**/v2/games/carousels',route=>route.fulfill({json:[{id:'miscellaneous',title:'Miscellaneous'}]}));
  await page.context().route('**/v2/games/carousels/miscellaneous?*',route=>route.fulfill({json:{items:[card],next_cursor:null}}));
  let release!:()=>void;
  const downloading=new Promise<void>(resolve=>{release=resolve;});
  // The same context handler receives both the initial package and the
  // fresh practice read. Keep the latter pending through the opening capture.
  const message='This game is unavailable for practice.';
  let practice:Promise<void>|undefined;
  await page.context().route(url=>url.pathname==='/games/'+created.id,async route=>{
    if(practice){
      await practice;
      await route.fulfill({status:400,json:{detail:message}});
      return;
    }
    await downloading;
    const response=await route.fetch();
    await route.fulfill({response,json:{...await response.json(),tutorial_text:description}});
  });
  try {
    const play=page.getByRole('link',{name:card.name,exact:true}).first();
    await page.goto('/portal').then(()=>showFully(play));
    await play.click();
    const detailRules=page.getByTestId('game-detail-rules');
    const soloComputer=page.getByRole('button',{name:'Single player · Play against the computer',exact:true});
    await expect(page.getByTestId('game-detail-walkthrough')).toHaveAccessibleName('Walkthrough');
    await expect(page.getByTestId('game-detail-tutorial')).toHaveAccessibleName('Start tutorial');
    await expect(detailRules).toHaveAccessibleName('Read rules');
    await expect(detailRules).toHaveAttribute('aria-expanded','false');
    await expect(soloComputer).toHaveText('Single player · Play against the computer');
    await expect(soloComputer).toBeInViewport({ratio:1});
    await detailRules.click();
    await expect(detailRules).toHaveAccessibleName('Hide rules');
    await expect(detailRules).toHaveAttribute('aria-expanded','true');
    await expect(page.getByText('Loading…',{exact:true})).toBeVisible();
    await expect(page.getByText('Loading…',{exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('how-to-play-downloading.png')});
    release();
    const instructions=page.getByTestId('game-instructions');
    await expect(instructions).toContainText(created.game_logic_rules);
    await expect(instructions).toContainText(created.game_ui_rules);
    await expect(instructions).not.toContainText(card.description);
    await expect(page.getByText(card.description,{exact:true}).filter({visible:true})).toHaveCount(1);
    await expect(instructions).toBeInViewport({ratio:1});
    await expect(detailRules).toHaveAttribute('aria-expanded','true');
    await expect(soloComputer).toHaveText('Single player · Play against the computer');
    await expect(soloComputer).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('how-to-play-loaded.png')});
    await detailRules.click();
    await expect(detailRules).toHaveAccessibleName('Read rules');
    await expect(detailRules).toHaveAttribute('aria-expanded','false');
    await expect(page.getByTestId('game-instructions')).toBeHidden();
    await soloComputer.click();
    const difficulty=page.getByRole('dialog',{name:'Computer difficulty',exact:true});
    await expect(difficulty.getByRole('button',{name:'Easy',exact:true})).toBeVisible();
    let respond!:()=>void;
    practice=new Promise<void>(resolve=>{respond=resolve;});
    const opening=difficulty.getByRole('status');
    try {
      await difficulty.getByRole('button',{name:'Medium',exact:true}).click()
        .then(()=>expect(opening).toHaveText('Medium · Opening match…'));
      await expect(opening).toBeInViewport({ratio:1});
      await expect(opening.getByTestId('loading-spinner')).toBeInViewport({ratio:1});
      await expect(difficulty.getByRole('button')).toHaveCount(0);
      await page.screenshot({path:info.outputPath('computer-practice-opening.png')});
    } finally {respond();}
    // The failed package read opens report consent over the difficulty picker.
    // Check the inline error only once the picker is accessible again.
    const consent=page.getByRole('dialog',{name:'Send automatic error reports?',exact:true});
    const decline=consent.getByRole('button',{name:'Don’t send',exact:true});
    await expect(decline).toBeInViewport({ratio:1});
    await expect(consent.getByRole('button',{name:'Allow automatic reports',exact:true})).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('computer-practice-report-consent.png')});
    await decline.click().then(()=>expect(consent).toBeHidden());
    const error=difficulty.getByRole('alert');
    await expect(error).toHaveText(message);
    await expect(error).toBeInViewport({ratio:1});
    await expect(opening).toHaveCount(0);
    for(const name of ['Easy','Medium','Hard','Close dialog']){
      const button=difficulty.getByRole('button',{name,exact:true});
      await expect(button).toBeEnabled();
      await expect(button).toBeInViewport({ratio:1});
    }
    await page.screenshot({path:info.outputPath('computer-practice-error.png')});
  } finally {release();}
});

test('browser Back from a local match restores its game detail screen and play controls',async({page,request},info)=>{
  await stubAccountCatalog(page.context());
  const recent=page.getByTestId('recentGames');
  const showRecent=async()=>{
    // Centering the bottom game details button alone clips the cover above the toolbar.
    const detail=recent.getByRole('link',{name:created.name,exact:true});
    await showFully(detail);
    const cover=detail.getByRole('img');
    await cover.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode());
    await expect(cover).toBeInViewport({ratio:1});
    await expect(recent.getByRole('button',{name:/^Game details: /})).toBeInViewport({ratio:1});
  };
  const created=await game(request,uniqueName('History game'));
  const start=page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true});
  const first=page.getByRole('button',{name:'Cell 1',exact:true});
  await page.goto(`/game/${created.id}`).then(()=>expect(start).toBeEnabled());
  await expect(page).toHaveURL(new RegExp(`/game/${created.game_code}$`));
  const cover=page.getByRole('img',{name:created.name,exact:true});
  await expect(cover).toBeInViewport({ratio:1});
  await cover.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode());
  await start.click();
  await capturePassAndPlaySetup(page,info.outputPath('history-pass-and-play-setup.png'));
  await confirmPassAndPlay(page).then(()=>expect(first).toBeInViewport({ratio:1}));
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);const matchUrl=page.url();
  await page.screenshot({path:info.outputPath('opening-history-board.png')});
  await page.goBack().then(()=>page.getByRole('heading',{name:created.name,exact:true}).waitFor());
  await expect(page).toHaveURL(new RegExp(`/game/${created.game_code}$`));await expect(page.getByRole('heading',{name:created.name,exact:true})).toBeVisible();
  await expect(page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true})).toBeVisible();
  await showFully(start);
  await expect(start).toBeEnabled();
  await page.screenshot({path:info.outputPath('history-restored-pass-and-play.png')});
  const invite=page.getByRole('button',{name:'Invite your friends to play',exact:true});
  await showFully(invite);
  await expect(invite).toBeEnabled();
  await page.screenshot({path:info.outputPath('history-restored-multiplayer.png')});
  await showFully(page.getByTestId('game-leaderboard'));
  await page.screenshot({path:info.outputPath('history-restored-game-leaderboard.png')});
  await page.goto('/portal').then(showRecent);
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
  await page.goto(matchUrl).then(()=>first.waitFor());
  await expect(first).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('reloaded-history-board.png')});
  await page.goBack().then(showRecent);
  await expect(page).toHaveURL(/\/portal$/);
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('history-restored-recently-played.png')});
});

test('tutorial retries a real move and resumes independently of the walkthrough', async({page,request},info)=>{
  await loginAs(page,await account(request,'Learner'));
  const id=await submitGameFixture(request,{...fixture,name:uniqueName('Practice'),
    interactive_tutorial:{examples:[1,3]}});
  const openWalk=page.getByTestId('game-detail-walkthrough');
  const openLesson=page.getByTestId('game-detail-tutorial');
  const overview=()=>expect(openLesson).toBeEnabled().then(()=>expectCompactPuzzle(page,'→','overview'));
  await page.goto(`/portal#game=${id}`).then(overview);
  const stage=page.getByTestId('tutorial-stage');
  const feedback=page.getByTestId('tutorial-feedback');
  const success=page.getByTestId('tutorial-success');
  const next=page.getByTestId('tutorial-next');
  const opening=()=>expect(next).toBeEnabled()
    .then(()=>stage.locator('svg').first().waitFor())
    .then(()=>expect(stage.getByLabel('Loading game board')).toHaveCount(0))
    .then(()=>expectPaintedMarks(page,0,stage));
  await openWalk.click().then(()=>expect(page.getByTestId('walkthrough-next')).toBeEnabled());
  await page.getByTestId('walkthrough-next').click();
  const caption=page.getByTestId('walkthrough-text');
  await expect(caption).toContainText('X takes the center');
  await page.getByTestId('walkthrough-exit').click().then(overview);
  await openLesson.click().then(opening);
  await next.click().then(()=>expectPaintedMarks(page,1,stage));
  await expect(page.getByTestId('tutorial-text')).toContainText('X takes the center');
  await page.screenshot({path:info.outputPath('tutorial-demonstration.png')});
  await next.click().then(()=>expect(feedback).toContainText('Tap inside the blue ring.'));
  await expect(feedback).not.toContainText('Cell 5');
  await expect(stage.getByTestId('tutorial-guide')).toBeVisible();
  await expect(next).toBeDisabled();
  await expect(stage.getByRole('button')).toHaveCount(9);
  await page.screenshot({path:info.outputPath('tutorial-practice.png')});
  await stage.getByRole('button',{name:'Cell 1',exact:true}).click();
  await expect(feedback).toContainText('That’s not the move for this step.');
  await expect(feedback).toBeInViewport({ratio:1});
  const retry=page.getByTestId('tutorial-retry');
  await expect(retry).toBeInViewport({ratio:1});
  await expect(stage.getByTestId('tutorial-guide')).toHaveCount(0);
  await expect(stage).toHaveCSS('pointer-events','none');
  await page.screenshot({path:info.outputPath('tutorial-retry.png')});
  await retry.click().then(()=>expect(stage.getByTestId('tutorial-guide')).toBeVisible());
  await expect(next).toBeDisabled();
  await expect(stage.getByRole('button',{name:'Cell 5',exact:true})).toBeEnabled();
  await page.getByTestId('tutorial-exit').click().then(overview);
  await openWalk.click().then(()=>expect(caption).toContainText('X takes the center'));
  await page.screenshot({path:info.outputPath('walkthrough-resumed-caption.png')});
  await page.getByTestId('walkthrough-start').click().then(()=>expect(page.getByTestId('walkthrough-next')).toBeEnabled());
  await expect(page.getByTestId('walkthrough-back')).toBeDisabled();
  await page.getByTestId('walkthrough-exit').click().then(overview);
  await openLesson.click().then(()=>expect(feedback).toContainText('Tap inside the blue ring.'));
  await stage.getByRole('button',{name:'Cell 5',exact:true}).click()
    .then(()=>expectPaintedMarks(page,1,stage));
  await expect(success).toBeVisible();
  await page.getByTestId('tutorial-exit').click().then(overview);
  await openLesson.click().then(()=>expect(success).toBeVisible())
    .then(()=>expectPaintedMarks(page,1,stage));
  await expect(success).toBeInViewport({ratio:1});
  await expect(next).toBeEnabled();
  await page.screenshot({path:info.outputPath('tutorial-resumed-success.png')});
  await next.click().then(()=>expectPaintedMarks(page,3,stage));
  await expect(page.getByTestId('tutorial-position')).toHaveText('Step 4 of 5');
  await page.screenshot({path:info.outputPath('tutorial-next-example.png')});
  await page.getByTestId('tutorial-start').click().then(opening);
  await expect(page.getByTestId('tutorial-position')).toHaveText('Step 1 of 5');
  await page.screenshot({path:info.outputPath('tutorial-restarted.png')});
});

test('a game can teach with independent positions and its own feedback', async({page,request},info)=>{
  await loginAs(page,await account(request,'Learner'));
  const lesson={
    declarative_ui: {
      format:'buildplay-ui',version:1,viewport:{width:300,height:140},
      boards:[{id:'row',kind:'zone',x:0,y:0,width:300,height:140}],
      piece_types:{cell:{shape:'rect',width:72,height:72}},
      ui_code:`const gameUI={reduce(m){
        const s=m.state_changed||m;
        const pieces=s.view.row.map((text,i)=>({id:'cell'+i,board:'row',type:'cell',
          position:{x:60+i*90,y:70},text:s.tutorial.solved?'X':text,aria_label:'Square '+(i+1),
          actions:s.acting_for_player_index===0?['tap']:[]}));
        return {scene:{pieces},...(m.event?{make_move:{cell:m.event.id}}:{})};
      }};`,
    },
    steps:[
      {text:'Three marks form a line.',view:{row:['X','X','X']}},
      {text:'Find the gap.',view:{row:['X','?','X']},answer:{cell:'cell1'},events:[{type:'tap',id:'cell1'}],
        hint:'Look between the marks.',success:'You completed the row.'},
    ],
  };
  const id=await submitGameFixture(request,{...fixture,name:uniqueName('One row'),interactive_tutorial:lesson});
  const open=page.getByTestId('game-detail-tutorial');
  await page.goto(`/portal#game=${id}`).then(()=>expect(open).toBeEnabled())
    .then(()=>expectCompactPuzzle(page,'→','overview'));
  const squares=page.getByTestId('tutorial-stage').locator('g[aria-label^="Square "] text');
  await open.click().then(()=>expect(squares).toHaveText(['X','X','X']));
  await expect(page.getByTestId('tutorial-text')).toHaveText('Three marks form a line.');
  await page.screenshot({path:info.outputPath('authored-tutorial-example.png')});
  await page.getByTestId('tutorial-next').click().then(()=>expect(squares).toHaveText(['X','?','X']));
  await expect(page.getByTestId('tutorial-text')).toHaveText('Find the gap.');
  await page.screenshot({path:info.outputPath('authored-tutorial-gap.png')});
  await page.getByRole('button',{name:/^Square 1/}).click();
  await expect(page.getByTestId('tutorial-feedback')).toContainText('Look between the marks.');
  await expect(squares).toHaveText(['X','?','X']);
  await page.screenshot({path:info.outputPath('authored-tutorial-hint.png')});
  await expect(page.getByTestId('tutorial-feedback')).toContainText('That’s not the move for this step.');
  await page.getByTestId('tutorial-retry').click();
  await expect(page.getByTestId('tutorial-feedback')).toHaveText('Your turn');
  await page.getByRole('button',{name:/^Square 2/}).click().then(()=>expect(squares).toHaveText(['X','X','X']));
  await expect(page.getByTestId('tutorial-success')).toContainText('You completed the row.');
  await expect(page.getByTestId('tutorial-finish')).toBeEnabled();
  await expect(page.getByTestId('tutorial-finish')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('authored-tutorial-complete.png')});
});

test('walkthrough remote autoplays silent moves and waits before the winning move',async({page,request},info)=>{
  // This journey finishes three times with real pulses, a pause and replay.
  // Keep the shorter per-action timeouts for detecting stuck transitions.
  test.setTimeout(75000);
  await loginAs(page,await account(request,'Walkthrough viewer'));
  await page.setViewportSize({width:390,height:667});
  const created=await game(request,uniqueName('Walkthrough playback'));
  // Three silent replies separate the opening from the winning move.
  const moves=[4,0,2,6,3,7,5];
  const captions=['Take the center.','Claim a corner.','Threaten the diagonal.',null,null,null,'Complete the middle row to win.'];
  created.walkthrough={steps:[{text:'Make a line of three.'},...moves.map((cell,index)=>({move:{cell},text:captions[index]}))]};
  await page.route(url=>url.pathname===`/games/${created.id}`||url.pathname===`/games/${created.id}/versions/${created.version}`,route=>route.fulfill({json:created}));
  const walkthrough=page.getByTestId('game-detail-walkthrough');
  const cover=page.getByRole('img',{name:created.name,exact:true});
  const decodeCover=()=>cover.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode());
  await page.goto(`/portal#game=${created.id}`).then(decodeCover);
  await expect(walkthrough).toBeInViewport({ratio:1});
  const stage=page.getByTestId('walkthrough-stage');
  const painted=(count:number)=>expectPaintedMarks(page,count,stage);
  const openingStatus=await page.evaluateHandle(()=>{
    const opening={text:''};
    const observer=new MutationObserver(()=>{
      const status=document.querySelector('[data-testid="walkthrough-loading"]');
      if(!status?.textContent?.trim())return;
      opening.text=status.textContent;
      observer.disconnect();
    });
    observer.observe(document.body,{childList:true,subtree:true});
    return opening;
  });
  const next=page.getByTestId('walkthrough-next'),caption=page.getByTestId('walkthrough-text');
  const body=page.getByTestId('walkthrough-body-scroll'),footer=page.getByTestId('walkthrough-navigation');
  // The spinner also contains an SVG. Wait for the painted position's
  // caption before the gallery records the controls and opening board.
  await walkthrough.click()
    .then(()=>expect(stage.locator('svg').first()).toBeVisible())
    .then(()=>expect(caption).toHaveText('Make a line of three.'));
  await expect(caption).toBeInViewport({ratio:1});
  const openingBounds=await caption.boundingBox(),stageBounds=await stage.boundingBox();
  expect(openingBounds!.y+openingBounds!.height).toBeLessThanOrEqual(stageBounds!.y);
  await expect(page.getByTestId('walkthrough-position')).toHaveText('Step 1 of 6');
  const guidance=page.getByTestId('walkthrough-guidance');
  await expect(guidance).toHaveText('This demo plays the moves for you. Select “Next →” to continue.');
  await expect(guidance).toBeInViewport({ratio:1});
  await expect(next).toHaveAccessibleName('Next →');
  await expect(next).toBeEnabled();
  expect((await openingStatus.jsonValue()).text).toMatch(/\S/);
  await expect(page.getByTestId('walkthrough-loading')).toHaveCount(0);
  await expect(next).toBeInViewport({ratio:1});
  await expect(body).toBeVisible();
  const bodyBounds=await body.boundingBox(),footerBounds=await footer.boundingBox();
  expect(bodyBounds!.y+bodyBounds!.height).toBeLessThanOrEqual(footerBounds!.y);
  expect(footerBounds!.y+footerBounds!.height).toBeGreaterThan(627);
  await page.screenshot({path:info.outputPath('walkthrough-opening-goal.png')});
  await info.attach('walkthrough-opening-goal.png',{path:info.outputPath('walkthrough-opening-goal.png'),contentType:'image/png'});

  const remotePlay=page.getByTestId('history-play');
  const progress=page.getByTestId('walkthrough-move-progress');
  const skip=page.getByTestId('walkthrough-skip-explanation');
  const skipAhead=page.getByTestId('walkthrough-skip-ahead');
  // Enter autoplay at half speed to leave time to pause on the third mark.
  const speeds=[2,0.5,1];
  await expect(caption).toHaveText('Make a line of three.');
  await next.click().then(()=>painted(0));
  await expect(page.getByTestId('walkthrough-position')).toHaveText('Step 2 of 6');
  await expect(guidance).toHaveCount(0);
  for(const [index,text] of captions.slice(0,3).entries()){
    // Read the caption on the pre-move position before playing its move.
    await expect(caption).toHaveText(text!);
    await expect(next).toHaveAccessibleName('Show move');
    await expect(caption).toBeInViewport({ratio:1});
    await expect.poll(()=>body.evaluate(node=>node.scrollHeight-node.clientHeight)).toBeLessThanOrEqual(1);
    if(index===2){
      await expect(skipAhead).toHaveAccessibleName('Skip to next explanation');
      await expect(skipAhead).toBeInViewport({ratio:1});
      await expect(next).toBeInViewport({ratio:1});
      await expect(page.getByTestId('walkthrough-position')).toHaveText('Step 4 of 6');
    }else await expect(skipAhead).toHaveCount(0);
    await page.screenshot({path:info.outputPath(`walkthrough-caption-${index+1}.png`)});
    if(index===2)await info.attach('walkthrough-skip-ahead.png',{path:info.outputPath('walkthrough-caption-3.png'),contentType:'image/png'});
    if(index===2){
      // Pause before the gallery captures the click. Otherwise the next
      // automatic move can start while the third mark is being recorded.
      await next.click().then(()=>expect(remotePlay).toHaveAccessibleName('Pause history'))
        .then(()=>remotePlay.click()).then(()=>painted(3));
      await expect(remotePlay).toHaveAccessibleName('Play history');
    }else{
      await next.click().then(()=>painted(index+1));
    }
    await expect(progress).toHaveText(`Move ${index+1} of 7`);
    const choices=page.getByTestId(/^walkthrough-speed-/);
    await expect(choices).toHaveCount(3);
    for(const choice of await choices.all())await expect(choice).toBeInViewport({ratio:1});
    const tops=await choices.evaluateAll(nodes=>nodes.map(node=>node.getBoundingClientRect().top));
    expect(Math.max(...tops)-Math.min(...tops)).toBeLessThanOrEqual(1);
    await expect(skip).toBeVisible();
    await expect(skip).toBeInViewport({ratio:1});
    const speed=page.getByTestId(`walkthrough-speed-${speeds[index]}`);
    await speed.click();
    await expect(speed).toHaveAttribute('aria-pressed','true');
    await expect(progress).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`walkthrough-move-${index+1}.png`)});
    if(index<2)await next.click().then(()=>painted(index+1));
  }
  await remotePlay.click().then(()=>expect(remotePlay).toHaveAccessibleName('Pause history'));
  // The last silent board still shows Pause during its playback hold.
  await expect(progress).toHaveText('Move 6 of 7',{timeout:30000})
    .then(()=>painted(6)).then(()=>expect(remotePlay).toHaveCount(0));
  await expect(next).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('walkthrough-silent-end.png')});
  await next.click();await expect(caption).toHaveText(captions[6]!);
  await expect(next).toHaveAccessibleName('Show move');
  await expect(caption).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('walkthrough-winning-caption.png')});
  await next.click().then(()=>painted(7));await expect(caption).toHaveText('Match finished');
  const replay=page.getByTestId('walkthrough-replay');
  for(const action of [page.getByTestId('walkthrough-begin-play'),page.getByTestId('walkthrough-exit-end'),replay]){
    await expect(action).toBeVisible();
    await expect(action).toBeInViewport({ratio:1});
  }
  await expect(page.getByTestId('walkthrough-position')).toHaveText('Step 6 of 6');
  await page.screenshot({path:info.outputPath('walkthrough-end.png')});
  await info.attach('walkthrough-end.png',{path:info.outputPath('walkthrough-end.png'),contentType:'image/png'});
  await page.getByTestId('walkthrough-back').click().then(()=>painted(6));await expect(caption).toHaveText(captions[6]!);
  await page.getByTestId('walkthrough-back').click().then(()=>painted(6));
  await page.getByTestId('history-start').click().then(()=>painted(2));await expect(caption).toHaveText(captions[2]!);
  // Watch the transition itself: waiting for the final board and caption
  // independently would miss a caption that was visible over the old board.
  const skipTransition=await page.getByTestId('walkthrough').evaluateHandle((root,finalCaption)=>{
    const early: {caption:boolean; progress:boolean; move:number; marks:number}[]=[];
    const observer=new MutationObserver(()=>{
      const caption=root.querySelector('[data-testid="walkthrough-text"]')?.textContent===finalCaption;
      const progress=root.querySelector('[data-testid="walkthrough-position"]')?.textContent==='Step 5 of 6';
      const marks=root.querySelectorAll('[data-testid="walkthrough-stage"] g[aria-label="X"],[data-testid="walkthrough-stage"] g[aria-label="O"]').length;
      // Fast navigation can request the next move before it appears on the board.
      const counter=root.querySelector('[data-testid="walkthrough-move-progress"]')?.textContent;
      const move=Number(counter?.match(/^Move (\d+) of 7$/)?.[1]??0);
      if(move>marks||((caption||progress)&&marks!==6))early.push({caption,progress,move,marks});
    });
    observer.observe(root,{subtree:true,childList:true,characterData:true,attributes:true});
    return {finish:()=>{observer.disconnect();return early;}};
  },captions[6]!);
  await next.click();
  await expect(progress).toHaveText('Move 4 of 7');
  await skip.click().then(()=>painted(6));
  await expect(caption).toHaveText(captions[6]!);
  await expect(page.getByTestId('walkthrough-position')).toHaveText('Step 5 of 6');
  expect(await skipTransition.evaluate(probe=>probe.finish())).toEqual([]);
  await skipTransition.dispose();
  await page.setViewportSize({width:900,height:600});
  await expect(body).toHaveCount(0);
  await footer.scrollIntoViewIfNeeded();
  await expect(next).toBeInViewport({ratio:1});
  await page.setViewportSize({width:1376,height:1032});
  await expect(body).toBeVisible();
  await expect(caption).toBeInViewport({ratio:1});
  await expect(next).toBeInViewport({ratio:1});
  await painted(6);
  await page.screenshot({path:info.outputPath('walkthrough-resized-winning-caption.png')});
  await next.click().then(()=>painted(7));
  await expect(caption).toHaveText('Match finished');
  await expect(caption).toBeInViewport({ratio:1});
  await replay.click().then(()=>painted(0));
  await expect(caption).toHaveText('Make a line of three.');
  await expect(guidance).toBeInViewport({ratio:1});
  await expect(page.getByTestId('walkthrough-back')).toBeDisabled();
  await page.screenshot({path:info.outputPath('walkthrough-restarted.png')});
  // Follow the chapter skips on replay, including the silent replies.
  await next.click().then(()=>painted(0));
  for(const [index,text] of captions.slice(0,3).entries()){
    await expect(caption).toHaveText(text!);
    if(index===2){
      // Jump directly from the two-mark caption. All four moves must still
      // be applied before the winning explanation can be read.
      await skipAhead.click().then(()=>painted(6));
      await expect(page.getByTestId('walkthrough-position')).toHaveText('Step 5 of 6');
      await expect(skipAhead).toHaveCount(0);
    }else await next.click().then(()=>skip.click()).then(()=>painted(index+1));
  }
  await expect(caption).toHaveText(captions[6]!);
  await next.click().then(()=>painted(7));
  await expect(caption).toHaveText('Match finished');
  await page.getByTestId('walkthrough-begin-play').click().then(decodeCover);
  await expect(page.getByTestId('play-mode-section')).toBeInViewport({ratio:1});
  for(const mode of ['computer','online','pass','random']){
    const card=page.getByTestId('play-'+mode);
    await expect(card).toBeVisible();
    await expect(card.getByRole('button')).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('walkthrough-begin-play.png')});
});

// After leaving playback the board can shrink to the right DOM bounds but
// leave painted cells behind the caption. Check the saved pixels for a solid
// strip wider than a glyph, ignoring the caption's own background.
async function expectClearCaption(page:Page,screenshot:string){
  const result=await page.getByTestId('walkthrough-caption-panel').evaluate(async(panel,png)=>{
    const image=new Image();
    image.src='data:image/png;base64,'+png;
    await image.decode();
    // The painted panel includes the gap where the old SVG could peek through.
    const box=panel.getBoundingClientRect();
    // Pixel 7 has a fractional device scale. Resampling the entire viewport
    // into CSS pixels can blend an adjacent row into the caption. Read the
    // original PNG pixels inside its bounds and measure runs in CSS units.
    const sx=image.naturalWidth/innerWidth,sy=image.naturalHeight/innerHeight;
    const x=Math.ceil(box.left*sx),y=Math.ceil(box.top*sy);
    const canvas=document.createElement('canvas');
    canvas.width=Math.floor(box.right*sx)-x;
    canvas.height=Math.floor(box.bottom*sy)-y;
    if(!canvas.width||!canvas.height||x<0||y<0||x+canvas.width>image.naturalWidth||y+canvas.height>image.naturalHeight)
      throw Error('Caption is outside the captured viewport');
    const ctx=canvas.getContext('2d')!;
    ctx.fillStyle=getComputedStyle(panel).backgroundColor;
    ctx.fillRect(0,0,1,1);
    const background=new Uint32Array(ctx.getImageData(0,0,1,1).data.buffer)[0];
    ctx.drawImage(image,-x,-y);
    const pixels=new Uint32Array(ctx.getImageData(0,0,canvas.width,canvas.height).data.buffer);
    let run=0,max=0,end=0;
    for(let i=0;i<pixels.length;i++){
      if(i%canvas.width===0||pixels[i]!==pixels[i-1])run=0;
      if(pixels[i]!==background&&++run>max){max=run;end=i;}
    }
    return {longest:max/sx,background,paint:pixels[end],row:Math.floor(end/canvas.width),x,y,sx,sy};
  },readFileSync(screenshot).toString('base64'));
  if(result.longest>=40)await test.info().attach('walkthrough-caption',{path:screenshot,contentType:'image/png'});
  expect(result.longest,'Solid board paint behind walkthrough text '+JSON.stringify(result)).toBeLessThan(40);
}

test('full localized instructions remain available between public turns, at game end and read-only replay',async({page,request},info)=>{
  const created=await game(request,uniqueName('Instruction game'));
  const detailRules=page.getByTestId('game-detail-rules');
  const detailInstructions=page.getByTestId('game-instructions');
  const details=page.getByTestId('game-detail-scroll');
  await page.goto(`/portal#game=${created.id}`).then(()=>detailRules.waitFor());
  await expect(detailRules).toHaveAttribute('aria-expanded','false');
  await expect(page.getByTestId('game-instructions')).toHaveCount(0);
  await detailRules.click();
  await expect(detailRules).toHaveAttribute('aria-expanded','true');
  await detailRules.click();
  await expect(detailInstructions).toHaveCount(0);
  await detailRules.click();
  await expect(detailInstructions).toContainText(created.game_logic_rules);
  await expect(details.getByText(created.game_logic_rules,{exact:true})).toHaveCount(1);
  await expect(detailInstructions).toContainText(created.game_ui_rules);
  await showFully(detailInstructions);
  await expectCompactPuzzle(page,'→','scrolled');
  await page.screenshot({path:info.outputPath('instructions-detail-english.png')});
  await selectDrawerItem(page,'account');
  await page.getByTestId('login-language').click();
  await page.getByRole('dialog').getByRole('button',{name:/Arabic · العربية$/}).click();
  await expect(page.locator('html')).toHaveAttribute('lang','ar');await page.getByRole('button',{name:sharedCopy['Close dialog'].ar,exact:true}).click();
  await expect(detailInstructions).toContainText(created.translations.ar.game_logic_rules);
  await expect(details.getByText(created.translations.ar.game_logic_rules,{exact:true})).toHaveCount(1);
  await expect(detailInstructions).toContainText(created.translations.ar.game_ui_rules);
  await showFully(detailInstructions);
  await expectCompactPuzzle(page,'←','scrolled');
  await page.screenshot({path:info.outputPath('instructions-detail-arabic.png')});
  const caption=page.getByTestId('walkthrough-text');
  const steps=created.walkthrough.steps;
  const walkthrough=page.getByTestId('walkthrough-stage');
  await page.getByTestId('game-detail-walkthrough').click()
    .then(()=>expect(walkthrough.locator('svg').first()).toBeVisible())
    .then(()=>expect(caption).toHaveText(created.translations.ar.tutorial_strings[steps[0].text]));
  await expect(caption).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('arabic-walkthrough-goal.png')});
  await page.getByTestId('walkthrough-next').click()
    .then(()=>expectPaintedMarks(page,0,walkthrough));
  await expect(caption).toHaveText(created.translations.ar.tutorial_strings[steps[1].text]);
  await showFully(caption);
  await expect(caption).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('arabic-first-move-caption.png')});
  await page.getByTestId('walkthrough-next').click()
    .then(()=>expectPaintedMarks(page,1,walkthrough));
  await expect(caption).toHaveCount(0);
  await showFully(walkthrough.getByRole('img',{name:'X',exact:true}));
  const progress=page.getByTestId('walkthrough-move-progress');
  const moveCount=steps.filter((step:{move?:unknown})=>step.move!=null).length;
  await expect(progress).toHaveText(sharedCopy['Move {v0} of {v1}'].ar
    .replace('{v0}','1').replace('{v1}',String(moveCount)));
  await expect(progress).toBeInViewport({ratio:1});
  const skip=page.getByTestId('walkthrough-skip-explanation');
  await expect(skip).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('arabic-first-move.png')});
  await expect(page.getByTestId('walkthrough-stage')).toBeVisible();
  // Follow the remaining explanations in RTL. The winning caption belongs
  // to the six-mark board, before the final move replaces the remote.
  const next=page.getByTestId('walkthrough-next');
  await skip.click();
  for(const index of [2,3]){
    await expect(caption).toHaveText(created.translations.ar.tutorial_strings[steps[index].text]);
    await expect(caption).toBeInViewport({ratio:1});
    // A short caption and a single new mark can share a layout with the
    // previous explanation. Keep both pre-move boards in the inventory.
    await expectPaintedMarks(page,index-1,walkthrough);
    await expect(next).toBeInViewport({ratio:1});
    const screenshot=info.outputPath(`arabic-move-${index}-caption.png`);
    await page.screenshot({path:screenshot});
    await expectClearCaption(page,screenshot);
    await next.click().then(()=>skip.click())
      .then(()=>expectPaintedMarks(page,index===2?2:moveCount-1,walkthrough));
  }
  await expect(caption).toHaveText(created.translations.ar.tutorial_strings[steps.at(-1).text]);
  await expect(caption).toBeInViewport({ratio:1});
  await expect(next).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('arabic-winning-caption.png')});
  await next.click().then(()=>expectPaintedMarks(page,moveCount,walkthrough));
  await expect(caption).toHaveText(messages.ar['ui.match.finished']);
  await expect(caption).toBeInViewport({ratio:1});
  await expect(page.getByTestId('walkthrough-exit-end')).toHaveText(messages.ar['ui.walkthrough.exit']);
  for(const id of ['walkthrough-replay','walkthrough-exit-end','walkthrough-begin-play']){
    const action=page.getByTestId(id);
    await expect(action).toBeEnabled();
    await expect(action).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('arabic-walkthrough-end.png')});
  // The drawer can replace the return view before the gallery sees the rules.
  await page.getByTestId('walkthrough-exit').click()
    .then(()=>expect(walkthrough).toBeHidden())
    .then(()=>expect(detailInstructions).toBeVisible());
  await expect(detailRules).toHaveAttribute('aria-expanded','true');
  await expect(detailInstructions).toContainText(created.translations.ar.game_logic_rules);
  await expect(detailInstructions).toContainText(created.translations.ar.game_ui_rules);
  await expect(detailInstructions).toBeInViewport({ratio:1});
  await expectCompactPuzzle(page,'←','scrolled');
  await page.screenshot({path:info.outputPath('arabic-walkthrough-return.png')});
  await selectDrawerItem(page,'account');
  await page.getByTestId('login-language').click();
  await page.getByRole('button').filter({hasText:'English'}).last().click();
  await expect(page.locator('html')).toHaveAttribute('lang','en');await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByTestId('game-instructions')).toContainText(created.game_logic_rules);
  await expect(page.getByTestId('game-instructions')).not.toContainText(created.translations.ar.game_logic_rules);
  await expectCompactPuzzle(page,'→','scrolled');
  const pass=page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true});
  await showFully(page.getByTestId('game-leaderboard'));
  await page.screenshot({path:info.outputPath('instructions-game-leaderboard.png')});
  await showFully(pass);
  await pass.click();
  await capturePassAndPlaySetup(page,info.outputPath('instructions-pass-and-play-setup.png'));
  await confirmPassAndPlay(page).then(()=>expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeEnabled());
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Cell 9',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('instructions-opening-board.png')});
  const boardBounds=await page.getByTestId('game-stage').boundingBox();await ensureMatchDetailsOpen(page);
  const savedStatus=page.getByText('Saved in the cloud',{exact:true});
  await showFully(savedStatus);
  const helpButton=page.getByRole('button',{name:'How to play',exact:true});
  await showFully(helpButton);
  await expect(page.getByRole('dialog',{name:'Match details',exact:true})).toBeVisible();
  expect(await page.getByTestId('game-stage').boundingBox()).toEqual(boardBounds);
  for(const [index,cell] of [1,4,2,5,3].entries()){
    if(index){
      await expect(page.getByTestId('game-stage')).toBeVisible();await expect(page.getByRole('button',{name:'I’m ready'})).toHaveCount(0);
      await ensureMatchDetailsOpen(page);
      await page.getByRole('button',{name:'How to play',exact:true}).click();
      const instructions=page.getByTestId('game-instructions');
      await expect(instructions).toContainText(created.game_logic_rules);
      if(index===1){
        await expect(instructions).toContainText(created.game_ui_rules);
        await expect(instructions).toBeInViewport({ratio:1});
        await page.screenshot({path:info.outputPath('instructions-during-play.png')});
      }
      await page.getByRole('button',{name:'Close dialog',exact:true}).click();
    }
    await ensureMatchDetailsClosed(page);
    const target=page.getByRole('button',{name:`Cell ${cell}`,exact:true});await target.click().then(()=>expectPaintedMarks(page,index+1));
    await expect(target).toHaveCount(0);
    // A single changed cell can fall within the gallery's layout similarity limit.
    await page.screenshot({path:info.outputPath(`instructions-turn-${index+1}.png`)});
  }
  await ensureMatchDetailsOpen(page);
  const outcome=page.getByTestId('match-outcome');
  await expect(outcome).toHaveText('Player 1 won');
  await outcome.scrollIntoViewIfNeeded();
  await expect(outcome).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('instructions-finished-result.png')});
  const svg=await page.getByTestId('game-stage').locator('svg').first().elementHandle();
  await page.getByRole('button',{name:'How to play',exact:true}).click();await expect(page.getByTestId('game-instructions')).toContainText(created.game_ui_rules);
  await page.screenshot({path:info.outputPath('instructions-finished-help.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();expect(await svg!.evaluate(node=>node===document.querySelector('[data-testid="game-stage"] svg'))).toBe(true);
  await ensureMatchDetailsClosed(page);await page.getByRole('button',{name:'Previous move',exact:true}).click().then(()=>expectPaintedMarks(page,4));await expect(page.getByTestId('history-status')).toHaveText('Move 4 of 5');
  // The replay differs from the finished board by one mark and the history bar.
  await expect(page.getByTestId('game-stage').locator('[role="button"][aria-disabled="false"]')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('instructions-read-only-replay.png')});
  await ensureMatchDetailsOpen(page);
  await page.getByRole('button',{name:'How to play',exact:true}).click();await expect(page.getByTestId('game-instructions')).toContainText(created.game_logic_rules);
  await expect(page.getByTestId('game-stage').locator('[role="button"][aria-disabled="false"]')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('instructions-replay-help.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(outcome).toHaveText('Player 1 won');
  await showFully(outcome);
  await page.screenshot({path:info.outputPath('instructions-replay-result.png')});
});

test('a delayed browser Back response cannot replace newer Matches navigation',async({page,request},info)=>{
  const created=await game(request,uniqueName('Delayed history game'));
  const pass=page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true});
  // The leaderboard loads separately and gives the desktop page room to scroll.
  const leaderboard=page.getByTestId('game-leaderboard');
  await page.goto(`/portal#game=${created.id}`)
    .then(()=>leaderboard.waitFor({state:'visible'}))
    .then(()=>expect(pass).toBeEnabled());
  await showFully(leaderboard);
  await page.screenshot({path:info.outputPath('delayed-back-game-leaderboard.png')});
  await showFully(pass);
  await pass.click();
  await capturePassAndPlaySetup(page,info.outputPath('delayed-back-pass-and-play-setup.png'));
  await confirmPassAndPlay(page);
  const stage=page.getByTestId('game-stage');
  await expect(stage.getByRole('button',{name:'Cell 1',exact:true})).toBeEnabled();
  await expect(stage.getByRole('button',{name:'Cell 9',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('delayed-back-opening-board.png')});
  await expect(page).toHaveURL(/\/match\/[a-z]+$/);
  const savedId=await currentMatchId(page);
  let release!:()=>void,started!:()=>void;
  const held=new Promise<void>(resolve=>{release=resolve;}),requested=new Promise<void>(resolve=>{started=resolve;});
  const gameRequest=`/games/by-code/${created.game_code}`;
  await page.context().route(`**${gameRequest}`,async route=>{started();await held;await route.continue();});
  // Back can display the cached game summary or its loading label. Wait
  // for that destination while the response is still held.
  await page.goBack().then(async()=>{
    await requested;
    await expect(page.getByTestId('game-detail-rules').or(page.getByText('Loading game…',{exact:true}))).toBeVisible();
  });
  await selectDrawerItem(page,'matches');await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  const response=page.waitForResponse(response=>new URL(response.url()).pathname===gameRequest);
  release();await (await response).finished();
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  await expect(page).toHaveURL(/#matches$/);await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  const saved=page.getByTestId(`match-card-${savedId}`);
  await saved.scrollIntoViewIfNeeded();
  await expect(saved).toBeInViewport({ratio:1});
  await expect(saved.getByRole('button',{name:'Open match',exact:true})).toBeEnabled();
  await page.screenshot({path:info.outputPath('delayed-back-stays-on-matches.png')});
});

test('campaign arrival persists before login and attributes the guest signup',async({page,request},info)=>{
  await stubAccountCatalog(page.context());
  const name=uniqueName('Arrival campaign');
  const key=uniqueName('arrival-campaign').toLowerCase().replace(/[^a-z0-9]+/g,'-').slice(0,50);
  const created=await request.post('/admin/experiments/campaign-links',{headers:E2E_ADMIN_HEADERS,data:{name,key}});
  expect(created.status()).toBe(201);
  const campaign=await created.json();
  try{
    const playAsGuest=page.getByRole('button',{name:'Play as guest',exact:true});
    await page.goto(`/c/${key}`).then(()=>playAsGuest.waitFor({state:'visible'}));
    await expect(page).toHaveURL(new RegExp(`/portal\\?campaign=${key}$`));
    await expect.poll(()=>page.evaluate(()=>localStorage.getItem('game-platform.experiment-campaign.v1'))).toBe(key);
    // Drop the query before logging in: attribution must survive navigation.
    await page.screenshot({path:info.outputPath('campaign-arrival.png')});
    await page.goto('/portal').then(()=>playAsGuest.waitFor({state:'visible'}));
    await expect(playAsGuest).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath('campaign-login-ready.png')});
    await playAsGuest.click();
    const guestName='Campaign guest';
    const guest=page.getByRole('textbox',{name:/Your name|Display name/});
    await guest.fill(guestName);
    await expect(guest).toHaveValue(guestName);
    await expect(page.getByRole('button',{name:'Continue as guest',exact:true})).toBeEnabled();
    await page.screenshot({path:info.outputPath('campaign-guest-ready.png')});
    const signupRequest=page.waitForRequest(request=>request.method()==='POST'&&new URL(request.url()).pathname==='/users');
    await page.getByRole('button',{name:'Continue as guest',exact:true}).click().then(()=>waitForAccountCatalog(page));
    const signup=await signupRequest;
    expect(signup.headers()['x-campaign-code']).toBe(key);
    expect(signup.headers()['authorization']).toBeUndefined();
    await expect(page.getByRole('combobox',{name:'Search games',exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByText('Loading games…',{exact:true})).toHaveCount(0);
    await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu'})).toHaveAccessibleDescription(guestName));
    await page.reload().then(()=>waitForAccountCatalog(page));
    await expect(page.getByRole('combobox',{name:'Search games',exact:true})).toBeInViewport({ratio:1});
    await expect(page.getByText('Loading games…',{exact:true})).toHaveCount(0);
    await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu'})).toHaveAccessibleDescription(guestName));
    expect(await page.evaluate(()=>localStorage.getItem('game-platform.experiment-campaign.v1'))).toBe(key);
    await page.screenshot({path:info.outputPath('campaign-reload.png')});
    const stats=await request.get('/admin/experiments',{headers:E2E_ADMIN_HEADERS});
    expect(stats.ok()).toBeTruthy();
    const variant=(await stats.json()).campaign_experiment.variants.find((item:{key:string})=>item.key===key);
    expect(variant).toMatchObject({clicks:1,signups:1});
  }finally{
    await request.delete(`/admin/experiments/ad-campaigns/variants/${campaign.variant_id}`,{headers:E2E_ADMIN_HEADERS});
  }
});

for(const savedLayout of ['hamburger','left'])test(`navigation stays directly accessible with the saved ${savedLayout} layout`,async({page,request})=>{
  await stubAccountCatalog(page.context());
  await loginAs(page,await account(request,'Navigation layout viewer'));
  await page.addInitScript(layout=>localStorage.setItem('buildplay.navigation.v2',layout),savedLayout);
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await expect(page.getByRole('button',{name:'Navigation menu',exact:true})).toHaveCount(0);
  await expect(page.getByText('☰',{exact:true})).toHaveCount(0);
  await checkDrawer(page,async()=>{
    for(const name of ['Games','Matches']){
      const destination=page.getByRole('button',{name,exact:true});
      await expect(destination).toHaveCount(1);
      await expect(destination).toBeInViewport({ratio:1});
    }
  });
  await expect(page.getByRole('button',{name:'On this device',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Invites',exact:true})).toHaveCount(0);
  await selectDrawerItem(page,'matches');
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await selectDrawerItem(page,'account');
  await expect(page.getByRole('button',{name:'Close dialog',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByRole('button',{name:'Preferences',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Privacy',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Navigation layout: Menu',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Navigation layout: Top navigation',exact:true})).toHaveCount(0);
  for(const width of [1200,900,390]){
    await page.setViewportSize({width,height:850});
    await ensureMatchMenuOpen(page);
    await expect(page.getByTestId('header-matches')).toBeInViewport({ratio:1});
    await selectDrawerItem(page,'matches');
    await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
    await selectDrawerItem(page,'matches');
    await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
    await expect(page.getByRole('button',{name:'Navigation menu',exact:true})).toHaveCount(0);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  }
});

test('a full legacy browser cache is evicted while saved games can still be played offline',async({page,request,context},info)=>{
  const created=await game(request,uniqueName('Quota recovery game'));
  await page.addInitScript(()=>{
    const write=Storage.prototype.setItem;
    const pending={requestId:'preserved-legacy-request',body:{move:{cell:2},expected_move_count:4},baseState:{original:true},baseTurn:[1]};
    if(!sessionStorage.getItem('quota-test-seeded')){
      const legacy={responses:{'/old-unused-download':'x'.repeat(350000),'/matches/pending':{id:'pending',game_id:'preserved',game_version:7},'/games/preserved/versions/7':{server_code:'exact saved rules'}},cacheAccess:{'/old-unused-download':1},queues:{pending:[pending]},conflicts:{},local:{},archives:[{source:'original recovery'}],archivedMatches:[],selectedId:null,unknownRecovery:{keep:true}};
      write.call(localStorage,'game-platform.portal.v1.visitor',JSON.stringify(legacy));
      write.call(localStorage,'game-platform.i18n-bundle.v1:unused',JSON.stringify({data:'y'.repeat(100000)}));
      write.call(localStorage,'game-platform.i18n-recency.v1',JSON.stringify({clock:Date.now(),entries:[{key:'game-platform.i18n-bundle.v1:unused',at:Date.now()}]}));
      write.call(localStorage,'game-platform.accounts.v1','[]');
      write.call(localStorage,'game-platform.current-account.v1','visitor');
      write.call(localStorage,'buildplay.shared.v1.other-account','protected other account bytes');
      sessionStorage.setItem('quota-test-seeded','1');
    }
    const size=()=>Object.keys(localStorage).reduce((n,key)=>n+new TextEncoder().encode(key+localStorage.getItem(key)).length,0);
    const limit=Number(sessionStorage.getItem('quota-test-limit'))||size()+1024;sessionStorage.setItem('quota-test-limit',String(limit));
    Storage.prototype.setItem=function(key:string,value:string){
      const replaced=new TextEncoder().encode(key+(this.getItem(key)||'')).length;
      if(this===localStorage&&size()-replaced+new TextEncoder().encode(key+value).length>limit)throw new DOMException('The quota has been exceeded.','QuotaExceededError');
      write.call(this,key,value);
    };
  });
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  const storageWarning=page.getByText(/Could not save downloaded data|Saved data needs attention/);
  await page.goto(`/portal#game=${created.id}`);
  await expect(login).toBeVisible();
  await expect(storageWarning).toHaveCount(0);
  await expect.poll(()=>page.evaluate(()=>{
    const legacy=localStorage.getItem('game-platform.portal.v1.visitor');
    return legacy!==null&&!Object.hasOwn(JSON.parse(legacy).responses,'/old-unused-download');
  })).toBe(true);
  const preserved=await page.evaluate(()=>{
    const legacy=JSON.parse(localStorage.getItem('game-platform.portal.v1.visitor')!);
    const current=Object.keys(localStorage).find(key=>key.startsWith('buildplay.shared.v1.')&&key.endsWith('.visitor'))!;
    return {legacy,saved:JSON.parse(localStorage.getItem(current)!),credentials:localStorage.getItem('game-platform.accounts.v1'),selection:localStorage.getItem('game-platform.current-account.v1'),other:localStorage.getItem('buildplay.shared.v1.other-account')};
  });
  expect(preserved.legacy.responses['/old-unused-download']).toBeUndefined();
  expect(preserved.saved.responses['/old-unused-download']).toBeUndefined();
  expect(preserved.legacy.queues.pending[0].requestId).toBe('preserved-legacy-request');
  expect(preserved.saved.queues).toEqual({});
  expect(preserved.saved.archives).toEqual([]);
  expect(preserved.legacy.unknownRecovery).toEqual({keep:true});
  expect(preserved.saved.responses['/games/preserved/versions/7']).toBeUndefined();
  expect(preserved.credentials).toBe('[]');expect(preserved.selection).toBe('visitor');expect(preserved.other).toBe('protected other account bytes');
  // Login can paint before eviction finishes. Capture the recovered document
  // explicitly so the reload cannot discard its cache recovery coverage.
  await expect(login.getByRole('button',{name:'Play as guest',exact:true})).toBeInViewport({ratio:1});
  await expect(storageWarning).toHaveCount(0);
  await page.screenshot({path:info.outputPath('legacy-quota-recovered-login.png')});
  const owner=await createUser(request,'Player 1');await loginAs(page,owner);
  const title=page.getByRole('heading',{name:created.name,exact:true});
  await page.reload().then(async()=>{
    await expect(title).toBeVisible();
    const cover=page.getByRole('img',{name:created.name,exact:true});
    await cover.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode());
  });
  const computer=page.getByTestId('play-computer');
  await showFully(computer);
  await expect(computer.getByRole('button')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('legacy-quota-computer-card.png')});
  await checkDrawer(page,()=>expect(page.getByTestId('header-account')).toHaveAccessibleName('Account menu'));
  await expect(title).toBeVisible();
  await page.evaluate(async()=>{if('serviceWorker'in navigator)await navigator.serviceWorker.ready;});await context.setOffline(true);
  const pass=page.getByTestId('play-pass').getByRole('button',{name:'Pass and play',exact:true});
  // Scrolling straight to Pass and play hides the offline notice on phones.
  await showFully(page.getByText(/Offline · pending saves: 0\./));
  await page.screenshot({path:info.outputPath('legacy-quota-recovered-offline.png')});
  await showFully(page.getByTestId('game-leaderboard'));
  await page.screenshot({path:info.outputPath('legacy-quota-game-leaderboard.png')});
  await pass.scrollIntoViewIfNeeded();
  await expect(pass).toBeInViewport({ratio:1});
  const first=page.getByRole('button',{name:'Cell 1',exact:true});
  const next=page.getByRole('button',{name:'Cell 2',exact:true});
  const mark=page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true});
  await pass.click();
  await capturePassAndPlaySetup(page,info.outputPath('legacy-quota-pass-setup.png'));
  await confirmPassAndPlay(page);
  const setup=page.getByRole('dialog',{name:'Pass and play',exact:true});
  await expect(setup.getByText('Connect to the internet to start a new match.',{exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('legacy-quota-start-requires-connection.png')});
  await context.setOffline(false);
  await expect.poll(()=>page.evaluate(()=>navigator.onLine)).toBe(true);
  await confirmPassAndPlay(page).then(()=>expect(first).toBeEnabled());
  await context.setOffline(true);
  await expect(first).toBeInViewport({ratio:1});
  await first.click().then(()=>expectPaintedMarks(page,1));
  await expect(first).toHaveCount(0);
  await expect(next).toBeVisible();
  await expect(mark).toBeInViewport({ratio:1});
  await page.reload().then(()=>expectPaintedMarks(page,1));
  await expect(next).toBeVisible();
  await expect(first).toHaveCount(0);
  await expect(mark).toBeInViewport({ratio:1});
  await expect(next).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'I’m ready',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('legacy-quota-offline-move-restored.png')});
  await expect(page.getByText(/Could not save downloaded data|Saved data needs attention/)).toHaveCount(0);
});

test('guest identity survives reload, shared navigation stays responsive, and bug reporting works',async({page},info)=>{
  const errors:string[]=[];page.on('pageerror',error=>errors.push(error.message));
  await stubAccountCatalog(page.context());
  const guest=page.getByRole('button',{name:'Play as guest',exact:true});
  await page.goto('/portal').then(()=>expect(guest).toBeInViewport({ratio:1}));
  await page.screenshot({path:info.outputPath('guest-shared-login-ready.png')});
  await guest.click();
  const guestName=page.getByRole('textbox',{name:/Your name|Display name/});
  const continueGuest=page.getByRole('button',{name:/Continue as guest/});
  await expect(continueGuest).toBeDisabled();
  await guestName.fill('Shared guest');
  await expect(guestName).toHaveValue('Shared guest');
  await expect(guestName).toBeFocused();
  await expect(continueGuest).toBeEnabled();
  await expect(continueGuest).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('guest-shared-name-ready.png')});
  await continueGuest.click().then(()=>waitForAccountCatalog(page));
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu'})).toHaveAccessibleDescription('Shared guest'));
  await page.reload().then(()=>waitForAccountCatalog(page));await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu'})).toHaveAccessibleDescription('Shared guest'));
  await showFully(page.getByTestId('daily-seed-play'));
  await showFully(page.getByTestId('category-new').getByRole('button',{name:/^Game details: /}));
  // Opening the report captures the catalog asynchronously. Wait for the
  // preview before the gallery records the empty form.
  const preview=page.getByRole('img',{name:'Screenshot captured before opening this report'});
  const request=page.getByRole('textbox',{name:'Bug or feature request'});
  const send=page.getByRole('button',{name:'Send report',exact:true});
  await page.getByRole('button',{name:'Report a bug or request a feature',exact:true}).click()
    .then(()=>expect(preview).toBeInViewport({ratio:1}));
  await expect(page.getByRole('button',{name:'Remove screenshot'})).toBeInViewport({ratio:1});
  await expect(request).toHaveValue('');
  await expect(send).toBeDisabled();
  await page.screenshot({path:info.outputPath('guest-empty-report.png')});
  await request.fill('The shared portal feedback acceptance check.');
  await expect(send).toBeEnabled();
  await send.click();
  const allow=page.getByRole('button',{name:'Allow and send',exact:true});
  await expect(allow).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('guest-report-consent.png')});
  await allow.click().then(()=>expect(page.getByText('Thanks! Your report was sent.')).toBeInViewport({ratio:1}));
  await page.screenshot({path:info.outputPath('guest-report-sent.png')});
  await page.getByRole('button',{name:'Close',exact:true}).click();
  await selectDrawerItem(page,'matches');
  await expect(page.getByRole('heading',{name:'Matches',exact:true})).toBeVisible();
  await expect(page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true})).toBeInViewport({ratio:1});
  await selectDrawerItem(page,'account');
  // The profile can paint before the account modal acquires its dialog role.
  const profile=page.getByRole('dialog',{name:'Account menu',exact:true}).getByTestId('account-profile-card');
  await showFully(profile);
  await expect(profile.getByRole('heading',{name:'Shared guest',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('guest-restored-profile.png')});
  const privacy=page.getByRole('button',{name:'Privacy',exact:true});
  await showFully(privacy);
  await expect(privacy).toBeInViewport({ratio:1});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBeTruthy();
  expect(errors).toEqual([]);
});

test('bundled public-state game is playable offline without handoffs, persists, and replays',async({page,context},info)=>{
  await startBundledPassAndPlay(page);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('bundled-offline-opening-board.png')});
  // Account preferences stay reachable through the match menu.
  await selectDrawerItem(page,'account');await expect(page.getByRole('button',{name:/Language:.*English/})).toBeVisible();await page.getByRole('button',{name:'Close dialog'}).click();await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  // Install/cache the universal shell before taking the device offline.
  await page.evaluate(async()=>{if('serviceWorker'in navigator)await navigator.serviceWorker.ready;});
  await context.setOffline(true);
  await page.getByRole('button',{name:'Cell 1',exact:true}).click().then(()=>expectPaintedMarks(page,1));await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();await expect(page.getByRole('button',{name:'I’m ready'})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Play history',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Previous move',exact:true})).toBeEnabled();
  await page.reload().then(()=>expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeEnabled());
  await expect(page.getByRole('button',{name:'Cell 2',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveCount(0);await expect(page.getByRole('button',{name:'I’m ready'})).toHaveCount(0);
  const remaining=[4,2,5,3];
  for(const [index,cell] of remaining.entries()){
    const target=page.getByRole('button',{name:`Cell ${cell}`,exact:true});
    await target.click().then(async()=>{
      await expectPaintedMarks(page,index+2);
      const next=remaining[index+1];
      if(next)await expect(page.getByRole('button',{name:`Cell ${next}`,exact:true})).toBeEnabled();
      else {
        await expect(page.getByTestId('game-stage').getByRole('img',{name:'X',exact:true})).toHaveCount(3);
        const actions=page.getByTestId('finished-board-actions');
        const winner=actions.getByTestId('finished-board-outcome');
        await expect(winner).toContainText('Winner: Player 1');
        await expect(winner).toBeInViewport({ratio:1});
        await expect(actions.getByRole('button',{name:'Play again',exact:true})).toBeInViewport({ratio:1});
        await expect(actions.getByRole('button',{name:'Share match',exact:true})).toBeInViewport({ratio:1});
      }
    });
    await expect(target).toHaveCount(0);
    await page.screenshot({path:info.outputPath(`offline-move-${index+2}.png`)});
  }
  await ensureMatchDetailsOpen(page);
  const outcome=page.getByTestId('match-outcome');
  await expect(outcome).toHaveText('Player 1 won');
  await outcome.scrollIntoViewIfNeeded();
  await expect(outcome).toBeInViewport({ratio:1});
  await ensureMatchDetailsClosed(page);await page.getByRole('button',{name:'Previous move',exact:true}).click().then(()=>expectPaintedMarks(page,4));await expect(page.getByTestId('history-status')).toHaveText('Move 4 of 5');
  await expect(page.getByTestId('history-status')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('bundled-offline-previous-move.png')});
  await page.getByRole('button',{name:'Play history',exact:true}).click().then(()=>expectPaintedMarks(page,5));await expect(page.getByTestId('history-status')).toHaveCount(0);await ensureMatchDetailsOpen(page);await expect(outcome).toHaveText('Player 1 won');await ensureMatchDetailsClosed(page);await expect(page.getByRole('button',{name:'Play history',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Go to end',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('bundled-offline-finished-replay.png')});
  await context.setOffline(false);
  const saved=page.getByTestId('pass-local-matches');
  await page.goto('/portal#local').then(()=>expect(saved.getByText('Saved in the cloud',{exact:true})).toBeVisible());
  await expect(saved.getByTestId('match-outcome')).toHaveText('Player 1 won');
  await expect(saved.getByText('Saved in the cloud',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('bundled-offline-synced-match.png')});
});

test('a genuinely finished local draw stays translated offline in detail and match list',async({page,context},info)=>{
  const start=page.getByRole('button',{name:'Pass and play',exact:true});
  await page.goto('/portal#local').then(()=>expect(start).toBeEnabled());
  await start.click();
  await capturePassAndPlaySetup(page,info.outputPath('draw-pass-and-play-setup.png'));
  await confirmPassAndPlay(page);
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toHaveAttribute('aria-disabled','false');
  await expect(page.getByTestId('board-input-pending')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('draw-opening-board.png')});
  const moves=[1,2,3,5,4,6,8,7,9];
  for(const [index,cell] of moves.entries()){
    const target=page.getByRole('button',{name:`Cell ${cell}`,exact:true});
    await target.click().then(async()=>{
      await expectPaintedMarks(page,index+1);
      const next=moves[index+1];
      if(next)await expect(page.getByRole('button',{name:`Cell ${next}`,exact:true})).toBeEnabled();
      else await expect(page.getByRole('button',{name:'Play again',exact:true})).toBeVisible();
    });
    await expect(target).toHaveCount(0);
    await page.screenshot({path:info.outputPath(`draw-move-${index+1}.png`)});
  }
  await ensureMatchDetailsOpen(page);
  await expect(page.getByTestId('match-outcome')).toHaveText('Draw');
  await showFully(page.getByTestId('match-outcome'));
  await ensureMatchDetailsClosed(page);
  await expect(page.getByTestId('finished-board-outcome')).toHaveText('Draw');
  // Spanish has never been downloaded in this fresh browser context.
  let localeWrites=0;
  page.on('request',request=>{
    if(request.method()==='PATCH'&&/^\/users\/[^/]+$/.test(new URL(request.url()).pathname)&&request.postDataJSON()?.locale)localeWrites++;
  });
  await context.setOffline(true);
  await selectDrawerItem(page,'account');
  await page.getByTestId('login-language').click();
  await page.getByRole('button',{name:/Language:.*Español/}).click();
  await expect(page.locator('html')).toHaveAttribute('lang','es');
  await expect.poll(()=>page.evaluate(()=>{
    const id=localStorage.getItem('game-platform.current-account.v1');
    return JSON.parse(localStorage.getItem('game-platform.accounts.v1')||'[]').find((item:any)=>item.id===id)?.locale;
  })).toBe('es');
  expect(localeWrites).toBe(0);
  await expect(page.getByText('Failed to fetch',{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'Cerrar diálogo',exact:true}).click();
  // The same nine marks can hide the change of language in layout samples.
  for(const name of [sharedCopy['Play again'].es,sharedCopy['Share match'].es]){
    await expect(page.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
  }
  await expect(page.getByTestId('finished-board-outcome')).toHaveText('Empate');
  await expect(page.getByTestId('finished-board-outcome')).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('offline-spanish-finish.png')});
  await ensureMatchDetailsOpen(page);
  const outcome=page.getByTestId('match-outcome');
  await expect(outcome).toHaveText('Empate');
  await outcome.scrollIntoViewIfNeeded();
  await expect(outcome).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('offline-spanish-draw.png')});
  const details=matchDetailsDialog(page);
  const share=details.getByRole('button',{name:sharedCopy['Share match'].es,exact:true});
  await showFully(share);
  await expect(share).toBeEnabled();
  await expect(page.getByTestId('match-code')).toHaveCount(0);
  await showFully(details.getByRole('button',{name:sharedCopy['How to play'].es,exact:true}));
  await page.screenshot({path:info.outputPath('offline-spanish-match-actions.png')});
  await page.goto('/portal#local');
  const matches=page.getByTestId('pass-local-matches');
  await expect(matches.getByTestId('match-outcome')).toHaveText('Empate');
  const remove=matches.getByRole('button',{name:'Eliminar',exact:true});
  await remove.scrollIntoViewIfNeeded();
  await expect(remove).toBeInViewport({ratio:1});
  await expect(remove).toBeDisabled();
  await page.screenshot({path:info.outputPath('offline-spanish-draw-match-list.png')});
});

test('short invitation starts the match after guest sign-in and lets the guest move first',async({page,request},info)=>{
  test.setTimeout(120000);
  const owner=await account(request,'Invite host'),created=await game(request,`Shared invite ${Date.now()}`),headers={'X-User-Id':owner.id,'X-User-Password':owner.password};
  const response=await request.post('/matches',{headers,data:{game_id:created.id}});expect(response.ok()).toBeTruthy();const match=await response.json();
  expect(match.invite_code).toMatch(/^[a-z]{4}$/);
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  const guest=login.getByRole('button',{name:'Play as guest',exact:true});
  await page.goto(`/match/${match.invite_code}`).then(async()=>{
    await expect(login).toBeVisible();
    await expect(guest).toBeInViewport({ratio:1});
  });
  await expect(page.getByRole('textbox',{name:/Invite link|Player code or ID|Open a match or invite link/})).toHaveCount(0);
  await guest.click();
  await page.getByRole('textbox',{name:/Your name|Display name/}).fill('Invited guest');
  let release!:()=>void;
  const acceptance=new Promise<void>(resolve=>{release=resolve;});
  await page.route(`**/invites/${match.invite_code}/accept`,async route=>{
    await acceptance;
    await route.continue();
  });
  try{
    await page.getByRole('button',{name:'Continue as guest',exact:true}).click();
    await expect(page.getByText('Loading match invitation…',{exact:true})).toBeInViewport({ratio:1});
  }finally{release();}
  const openingCell=page.getByRole('button',{name:'Cell 1',exact:true});
  await expect(openingCell).toBeEnabled();
  await expect(openingCell).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Close dialog'})).toHaveCount(0);
  await expect(page).toHaveURL(new RegExp(`/match/${match.invite_code}$`));
  await expect(page.getByRole('button',{name:'Join match',exact:true})).toHaveCount(0);
  await expect(page.getByLabel('Match invite QR code')).toHaveCount(0);
  await openingCell.click().then(()=>expectPaintedMarks(page,1));
  await expect.poll(async()=>(await(await request.get(`/matches/${match.id}`,{headers})).json()).move_count).toBe(1);
  const detail=await(await request.get(`/matches/${match.id}`,{headers})).json();
  expect(detail.players.map((player:any)=>player.user_id)).toEqual([expect.any(String),owner.id]);
  expect(detail.last_move_player_index).toBe(0);
  const hostTurn=page.getByText('Waiting for Invite host',{exact:true});
  await expect(hostTurn).toBeInViewport({ratio:1});
  await page.reload().then(()=>expectPaintedMarks(page,1));
  await expect(page.getByTestId('game-stage')).toBeVisible();
  await expect(hostTurn).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('restored-opening-move.png')});
});

test('retrying a match invitation clears the admission error',async({page,request},info)=>{
  const host=await account(request,'Invite retry host'), guest=await account(request,'Invite retry guest');
  const created=await game(request,uniqueName('Invite retry'));
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const response=await request.post('/matches',{headers,data:{game_id:created.id}});
  expect(response.ok()).toBeTruthy();
  const match=await response.json();
  await loginAs(page,guest);
  // An invitation is the first destination, even if admission falls back
  // to the lobby. A transient catalog and account socket compete with it.
  const catalogRequests:string[]=[],subscriptions:(string|undefined)[]=[];
  page.on('request',request=>{
    const path=new URL(request.url()).pathname;
    if(path==='/daily-puzzles/today'||path==='/daily-seed/today'||path==='/games/ratings')catalogRequests.push(path);
    if(path==='/v2/live-ticket')subscriptions.push(request.postDataJSON()?.match_id);
  });
  const notice=page.getByText('Something went wrong',{exact:true});
  await page.route(`**/invites/${match.invite_code}/accept`,route=>route.fulfill({
    status:409,json:{code:'unknown',detail:'concurrent update; reload and retry'},
  }),{times:1});
  const consent=page.getByRole('dialog',{name:'Send automatic error reports?',exact:true});
  await page.goto(`/match/${match.invite_code}`)
    .then(()=>expect(notice).toBeVisible())
    .then(()=>expect(page.getByText(host.display_name,{exact:true})).toBeVisible())
    .then(()=>expect(consent).toBeVisible());
  await expect.poll(()=>subscriptions[0]).toBe(match.id);
  expect(catalogRequests).toEqual([]);
  await page.screenshot({path:info.outputPath('invite-admission-report-consent.png')});
  await consent.getByRole('button',{name:'Don’t send',exact:true}).click();
  await expect(consent).toBeHidden();
  const join=page.getByRole('button',{name:'Join match',exact:true});
  await expect(notice).toBeInViewport({ratio:1});
  await expect(join).toBeInViewport({ratio:1});
  await expect(join).toBeEnabled();
  await page.screenshot({path:info.outputPath('invite-admission-error-and-retry.png')});
  const cell=page.getByRole('button',{name:'Cell 1',exact:true});
  // The error clears while Join is still busy. Capture the retry once the board is playable.
  await join.click()
    .then(()=>expect(cell).toBeEnabled())
    .then(()=>expect(page.getByTestId('game-stage').getByLabel('Loading game board')).toHaveCount(0))
    .then(()=>expect(cell).toBeInViewport({ratio:1}))
    .then(()=>expect(notice).toHaveCount(0))
    .then(()=>expect(join).toHaveCount(0));
  await page.screenshot({path:info.outputPath('invite-admission-recovered.png')});
});

test('a signed-in player opening a started match watches without taking a seat',async({page,request},info)=>{
  const host=await account(request,'Full invite host'),opponent=await account(request,'Full invite opponent'),viewer=await account(request,'Full invite spectator'),created=await game(request,uniqueName('Full invite'));
  const headers={'X-User-Id':host.id,'X-User-Password':host.password};
  const response=await request.post('/matches',{headers,data:{game_id:created.id}});expect(response.ok()).toBeTruthy();const match=await response.json();
  expect((await request.post(`/matches/${match.id}/join`,{headers:{'X-User-Id':opponent.id,'X-User-Password':opponent.password}})).ok()).toBeTruthy();
  expect((await request.get(`/invites/${match.invite_code}`)).ok()).toBeTruthy();
  await loginAs(page,viewer);
  const board=page.getByTestId('game-stage');
  // The first SVG can be sized for the loading indicator above the board.
  const spectatorReady=async()=>{
    await expectTurnName(page,'Waiting for Full invite opponent');
    await expect(board.locator('svg').first()).toBeInViewport({ratio:1});
    await expect(board.getByLabel('Loading game board')).toHaveCount(0);
  };
  await page.goto(`/match/${match.invite_code}`).then(spectatorReady);
  await expect(page).toHaveURL(new RegExp(`/match/${match.invite_code}$`));await expect(board).toBeVisible();
  await expect(board.locator('[role="button"][aria-disabled="false"]')).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Join match',exact:true})).toHaveCount(0);
  await page.screenshot({path:info.outputPath('started-match-spectator.png')});
  const detail=await(await request.get(`/matches/${match.id}`,{headers})).json();expect(detail.players).toHaveLength(2);expect(detail.players.some((player:any)=>player.user_id===viewer.id)).toBe(false);
});

test('two browser players share turns, a lost reply cannot duplicate a move, and offline actions sync',async({page,browser,request,baseURL,isMobile},info)=>{
  test.setTimeout(120000);
  const a=await account(request,'Shared Alice'),b=await account(request,'Shared Bob');
  const created=await game(request,`Shared cross-device ${Date.now()}`),headers={'X-User-Id':b.id,'X-User-Password':b.password};
  const response=await request.post('/matches',{headers,data:{game_id:created.id}});expect(response.ok()).toBeTruthy();const match=await response.json();
  await loginAs(page,a);
  const empty=page.getByText('Choose a game to start your first match, or enter an invite code above.',{exact:true});
  await page.goto('/portal#matches').then(()=>expect(empty).toBeInViewport({ratio:1}));
  const partner=await browser.newContext({baseURL,viewport:page.viewportSize(),isMobile,hasTouch:isMobile});
  const bob=await partner.newPage();await loginAs(bob,b);await bob.goto(`/portal#match=${match.id}`)
    .then(()=>expect(bob.getByTestId('match-code')).toHaveText(match.invite_code));
  await expect(bob.getByTestId('match-code')).toHaveText(match.invite_code);
  await showFully(bob.getByRole('button',{name:'Copy code',exact:true}));
  const input=page.getByLabel('Match code or link',{exact:true});
  await input.fill('1234');
  await page.getByRole('button',{name:'Join match',exact:true}).click();
  await expect(page.getByText('Enter a valid match code or link.')).toBeVisible();
  await input.fill(match.invite_code.toUpperCase());
  await page.getByRole('button',{name:'Join match',exact:true}).click().then(async()=>{
    await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeEnabled();
    await expect(bob.getByTestId('history-status')).toContainText('Shared Alice');
  });
  await expect(page).toHaveURL(new RegExp(`/match/${match.invite_code}$`));
  await expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeVisible();
  // Hold Alice's reconciliation only until the lost-reply notice and
  // Bob's next playable turn have both been observed.
  let lost=false,release!:()=>void;
  const held=new Promise<void>(resolve=>{release=resolve;});
  const warning=page.getByText('Action saved on this device. It will sync after reconnecting.',{exact:true});
  const reply=bob.getByRole('button',{name:'Cell 4',exact:true});
  await page.context().route(`**/matches/${match.id}`,async route=>{
    if(lost&&route.request().method()==='GET')await held;
    await route.continue();
  });
  await page.context().route(`**/matches/${match.id}/moves`,async route=>{
    if(route.request().method()==='POST'&&!lost){
      lost=true;
      const posted=await route.fetch();
      await route.abort('failed');
      expect(posted.ok()).toBeTruthy();
    }else await route.continue();
  });
  try{
    await page.getByRole('button',{name:'Cell 1',exact:true}).click().then(()=>Promise.all([
      expect(warning).toBeInViewport({ratio:1}),expect(reply).toBeEnabled({timeout:20000}),expectPaintedMarks(bob,1),
    ]));
    await expect(reply).toBeVisible();
    // A single new mark can fall within the gallery's layout similarity limit.
    // Keep the notice and each player's next playable turn as explicit checkpoints.
    await page.screenshot({path:info.outputPath('shared-match-lost-reply.png')});
    await bob.screenshot({path:info.outputPath('shared-match-one-mark.png')});
  }finally{release();}
  const second=page.getByRole('button',{name:'Cell 2',exact:true});
  await reply.click().then(async()=>{
    await expect(second).toBeEnabled({timeout:20000});
    await Promise.all([page,bob].map(player=>expectPaintedMarks(player,2)));
  });
  await expect(second).toBeVisible({timeout:20000});
  expect(lost).toBe(true);
  await expect(warning).toHaveCount(0);
  await page.screenshot({path:info.outputPath('shared-match-two-marks.png')});
  const state=await request.get(`/matches/${match.id}`,{headers});expect((await state.json()).move_count).toBe(2);
  await page.context().setOffline(true);
  await second.click().then(()=>expect(page.getByTestId('history-status')).toHaveText('Saved locally · waiting to sync'));
  await ensureMatchDetailsOpen(page);
  await expect(page.getByTestId('match-code')).toHaveCount(0);
  await showFully(matchDetailsDialog(page).getByRole('button',{name:'Share match',exact:true}));
  const queuedMove=page.getByText(/Your move is saved and waiting/);
  await queuedMove.scrollIntoViewIfNeeded();
  await expect(queuedMove).toBeInViewport({ratio:1});
  await ensureMatchDetailsClosed(page);
  await page.context().setOffline(false);
  const fourth=bob.getByRole('button',{name:'Cell 5',exact:true});
  const winning=page.getByRole('button',{name:'Cell 3',exact:true});
  await expect(fourth).toBeEnabled({timeout:20000}).then(()=>
    Promise.all([page,bob].map(player=>expectPaintedMarks(player,3))));
  await expect(fourth).toBeVisible();
  await bob.screenshot({path:info.outputPath('shared-match-three-marks.png')});
  await fourth.click().then(async()=>{
    await expect(winning).toBeEnabled({timeout:20000});
    await Promise.all([page,bob].map(player=>expectPaintedMarks(player,4)));
  });
  await expect(winning).toBeVisible();
  await page.screenshot({path:info.outputPath('shared-match-four-marks.png')});
  await winning.click().then(()=>Promise.all([page,bob].map(player=>
    expect(player.getByTestId('game-vote-card')).toBeInViewport({ratio:1,timeout:20000})
      .then(()=>expectPaintedMarks(player,5))
  )));
  await expect(page.getByTestId('finished-board-outcome')).toHaveText('You won');
  await expect(bob.getByTestId('finished-board-outcome')).toHaveText('You lost · Shared Alice won');
  // The gallery can otherwise merge the losing board with the winning board.
  for(const player of [page,bob]){
    const actions=player.getByTestId('finished-board-actions');
    await expect(actions.getByText('Share match',{exact:true})).toBeInViewport({ratio:1});
    await expect(actions.getByRole('button',{name:'Rematch',exact:true})).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('shared-match-winner-board.png')});
  await bob.screenshot({path:info.outputPath('shared-match-loser-board.png')});
  await ensureMatchDetailsOpen(page);await ensureMatchDetailsOpen(bob);
  const won=page.getByTestId('match-outcome'),lostOutcome=bob.getByTestId('match-outcome');
  await expect(won).toHaveText('You won');
  await expect(lostOutcome).toHaveText('You lost · Shared Alice won');
  await showFully(won);
  await showFully(lostOutcome);
  await expect(won).toBeInViewport({ratio:1});
  await expect(lostOutcome).toBeInViewport({ratio:1});
  // Keep both results in the gallery even when the dialog resembles the offline move.
  await page.screenshot({path:info.outputPath('shared-match-winner.png')});
  await bob.screenshot({path:info.outputPath('shared-match-loser.png')});
  // A wrapped outcome can leave only part of the sound control in view.
  for(const [player,result] of [[page,'winner'],[bob,'loser']] as const){
    const sound=player.getByTestId('match-sound-toggle');
    await showFully(sound.locator('..'));
    await expect(sound).toBeInViewport({ratio:1});
    await player.screenshot({path:info.outputPath(`shared-match-${result}-actions.png`)});
  }
  const final=await(await request.get(`/matches/${match.id}`,{headers})).json();
  expect(final.move_count).toBe(5);
  expect(final.outcome).toEqual({kind:'win',winner_indices:[0]});
  await partner.close();
});

test('Daily Challenge lets players learn and practice before reserving the ranked attempt',async({page,request},info)=>{
  // A timestamp in the heading alternated between two and three lines on
  // phones, moving the whole dialog, including the walkthrough controls.
  const created=await game(request,`Daily practice for the ranked challenge · ${info.project.name} ${info.repeatEachIndex}-${info.retry}`);
  await loginAs(page,await createUser(request,uniqueName('Learner')));
  await stubCatalogRows(page.context());
  const challenge={date:'2026-12-18',game_id:created.id,game_version:created.version,game_name:created.name,
    seed:42,status:'not_played',has_cover:false,streak:{current:0,best:0}};
  await page.context().route('**/daily-seed/today',route=>route.fulfill({json:challenge}));
  // The service worker controls requests after returning from practice.
  const reservations:string[]=[];
  await page.context().route(url=>url.pathname==='/daily-seed/start',route=>{
    reservations.push(new URL(route.request().url()).searchParams.get('expected_date')??'');
    return route.fulfill({json:{...challenge,match_id:crypto.randomUUID(),ranked:true}});
  });
  const button=(name:string)=>page.getByRole('button',{name,exact:true});
  // Capture the initial catalog and the return from practice with the cover painted.
  const decodeCover=async(row:string)=>{
    const art=page.getByTestId(row).getByRole('img',{name:row==='recentGames'?created.name:'Tic-tac-toe',exact:true});
    await art.locator('xpath=self::img | .//img').first().evaluate((img:HTMLImageElement)=>img.decode());
  };
  const openGames=async(row:string)=>{
    await page.goto('/portal#games').then(async()=>{
      await page.getByTestId('daily-seed-play').waitFor();
      await decodeCover(row);
    });
    await page.screenshot({path:info.outputPath(`daily-${row}.png`)});
    if(row==='recentGames'){
      // Practice adds a puzzle between Recently played and the challenge.
      // Center each action so neither disappears above the viewport.
      const details=page.getByTestId(row).getByRole('button',{name:'Game details: '+created.name,exact:true});
      await showFully(details);
      await page.screenshot({path:info.outputPath('daily-recent-details.png')});
      const puzzle=page.getByTestId('daily-puzzle-card');
      await showFully(puzzle);
      await expect(puzzle.getByTestId('play-puzzle')).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('daily-practice-puzzle.png')});
    }
    // Centering Play reveals New Games below the challenge on both visits.
    // Keep the distinct row above it even when the two samples look alike.
    await showFully(page.getByTestId('daily-seed-play')).then(()=>decodeCover('category-new'));
    await expect(page.getByTestId('daily-seed-card')).toBeInViewport({ratio:1});
    await expect(page.getByTestId('daily-seed-play')).toBeInViewport({ratio:1});
    if(row==='recentGames'){
      await expect(page.getByTestId('daily-puzzle-card')).toHaveCount(1);
    }
    await page.screenshot({path:info.outputPath(`daily-challenge-${row}.png`)});
  };
  await openGames('category-new');
  await page.getByTestId('daily-seed-play').click();
  await button('How to play').click();
  await expect(page.getByTestId('game-instructions')).toBeVisible();
  await button('← Back').click();
  const stage=page.getByTestId('walkthrough-stage');
  await button('Walkthrough').click()
    .then(()=>stage.locator('svg').first().waitFor())
    .then(()=>expect(page.getByTestId('walkthrough-text')).toBeVisible());
  await expect(stage).toBeVisible();
  await expect(page.getByTestId('walkthrough-text')).toBeInViewport({ratio:1});
  // The opening rule is above the board. Wide boards extend below the
  // dialog fold, so scroll down to the navigation after checking the rule.
  const next=page.getByTestId('walkthrough-next');
  await showFully(next);
  await expect(next).toBeEnabled();
  await next.click().then(()=>expectPaintedMarks(page,0,stage));
  // Caption first: the explanation is read on the pre-move position.
  await showFully(next);
  await expect(page.getByTestId('walkthrough-text')).toBeInViewport({ratio:1});
  await expect(page.getByTestId('walkthrough-position')).toContainText('Step 2 of');
  await page.screenshot({path:info.outputPath('daily-first-move-caption.png')});
  await next.click().then(()=>expectPaintedMarks(page,1,stage));
  // The first move ends its one-move segment. Playback is available
  // during the later silent replies, not at this stopping point.
  const progress=page.getByTestId('walkthrough-move-progress');
  if(info.project.name==='mobile'){
    // Check the unscrolled dialog before centering any controls.
    await expect(page.getByTestId('walkthrough-start')).toBeInViewport({ratio:1});
    await expect(page.getByTestId('walkthrough-exit')).toBeInViewport({ratio:1});
    await expect(next).toBeInViewport({ratio:1});
  }
  await showFully(progress);
  await expect(progress).toHaveText('Move 1 of 7');
  await expect(page.getByTestId('history-play')).toHaveCount(0);
  await showFully(next);
  await expect(next).toBeEnabled();
  // Centering the mark on desktop scrolls the entire remote out of view.
  // Keep both views even when the layout samples are close.
  await expect(progress).toBeInViewport({ratio:1});
  await expect(page.getByTestId('walkthrough-skip-explanation')).toBeInViewport({ratio:1});
  await expect(page.getByTestId('walkthrough-speed-1')).toHaveAttribute('aria-pressed','true');
  await page.screenshot({path:info.outputPath('daily-walkthrough-controls.png')});
  await showFully(stage.getByRole('img',{name:'X',exact:true}));
  await page.screenshot({path:info.outputPath('daily-walkthrough-first-move.png')});
  await showFully(page.getByTestId('walkthrough-exit'));
  await page.screenshot({path:info.outputPath('daily-walkthrough-exit.png')});
  await page.getByTestId('walkthrough-exit').click();
  // Recently played is read from the server after the navigation.
  const saved=page.waitForResponse(response=>response.request().method()==='POST'
    &&new URL(response.url()).pathname==='/matches/single-player-sync'&&response.ok());
  await button('Practice with a computer').click();
  const difficulty=page.getByRole('dialog',{name:'Computer difficulty',exact:true});
  for(const name of ['Easy','Medium','Hard']){
    await expect(difficulty.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('daily-practice-difficulty.png')});
  await chooseComputerDifficulty(page);
  await page.getByTestId('game-stage').locator('svg').first().waitFor();
  await (await saved).finished();
  await expect(page.getByTestId('history-hint')).toBeEnabled();
  await page.screenshot({path:info.outputPath('daily-practice.png')});
  await expect(page.getByTestId('game-stage')).toBeVisible();
  await openGames('recentGames');
  await page.getByTestId('daily-seed-play').click();
  await expect(page.getByTestId('daily-ranked-start')).toBeVisible();
  expect(reservations).toEqual([]);
  await page.getByTestId('daily-ranked-start').click().then(()=>page.getByTestId('game-stage').locator('svg').first().waitFor());
  await page.screenshot({path:info.outputPath('daily-ranked.png')});
  await expect(page.getByTestId('game-stage')).toBeVisible();
  await expect(page.getByTestId('history-hint')).toBeEnabled();
  expect(reservations).toEqual([challenge.date]);
  const finishedActions=page.getByTestId('finished-board-actions');
  const nextTurn=async()=>{
    const ready=await page.waitForFunction(()=>{
      if(document.querySelector('[data-testid="finished-board-actions"]'))return {finished:true};
      const cell=document.querySelector('[data-testid="game-stage"] [aria-label^="Cell "][role="button"]:not([aria-disabled="true"])');
      return cell?{label:cell.getAttribute('aria-label')}:null;
    });
    const state=await ready.jsonValue();
    await ready.dispose();
    return state.label;
  };
  let label=await nextTurn();
  for(let turn=0;turn<5 && label;turn++){
    const cell=page.getByRole('button',{name:label,exact:true});
    if(turn===1){
      await expectPaintedMarks(page,2);
      await expect(cell).toBeInViewport({ratio:1});
      await page.screenshot({path:info.outputPath('daily-ranked-first-exchange.png')});
    }
    // Capture each exchange after the computer has replied. The last
    // move can finish the match before a reply is needed.
    await cell.click().then(()=>expect(cell).toHaveCount(0)).then(async()=>{
      label=await nextTurn();
      const count=label ? (turn+1)*2 :
        await page.getByTestId('game-stage').locator('g[aria-label="X"],g[aria-label="O"]').count();
      expect(count).toBeGreaterThan(turn*2);
      await expectPaintedMarks(page,count);
    });
  }
  await expect(finishedActions.getByTestId('daily-seed-banner')).toHaveCount(1);
  await expect(finishedActions.getByTestId('finished-board-outcome')).toHaveCount(0);
  await expect(finishedActions.getByTestId('daily-seed-banner')).toBeInViewport({ratio:1});
  for(const name of ['Play again (practice)','Share match']){
    await expect(finishedActions.getByRole('button',{name,exact:true})).toBeInViewport({ratio:1});
  }
  await page.screenshot({path:info.outputPath('daily-ranked-finished.png')});
});
