import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {confirmPassAndPlay,createUser,loginAs,uniqueName} from './helpers';
import {test,expect,type Page,type Locator} from '@playwright/test';

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Bug drag checks require a disposable loopback server.');
});
const label='Report a bug or request a feature';

async function drag(page:Page,control:Locator,x:number,y:number,touch:boolean) {
  await expect.poll(()=>control.evaluate(node=>{const r=node.getBoundingClientRect();return node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));})).toBe(true);
  const box=(await control.boundingBox())!,start={x:box.x+box.width/2,y:box.y+box.height/2};
  if(touch){
    const client=await page.context().newCDPSession(page);
    await client.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{...start,id:1}]});
    for(let step=1;step<=8;step++)await client.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:start.x+(x-start.x)*step/8,y:start.y+(y-start.y)*step/8,id:1}]});
    await client.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await client.detach();
  }else{
    await page.mouse.move(start.x,start.y);await page.mouse.down();await page.mouse.move(x,y,{steps:8});await page.mouse.up();
  }
}

test('the bug control stays beside the bell and never appears in the menu or account dialog',async({page,request,isMobile})=>{
  await loginAs(page,await createUser(request,'Bug drag player with a long display name'));
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const control=page.getByRole('button',{name:label,exact:true});await expect(control).toBeVisible();
  const initial=(await control.boundingBox())!,bell=(await page.getByTestId('toolbar-notifications').boundingBox())!;
  expect(Math.abs(initial.y-bell.y)).toBeLessThan(1);
  expect(Math.abs(initial.x+initial.width-bell.x)).toBeLessThan(1);
  await expect(page.getByTestId('match-focus-button')).toHaveCount(0);
  await page.getByTestId('match-menu-button').click();
  const drawer=page.getByTestId('portal-drawer');
  await expect(drawer).toBeVisible();
  await expect(page.getByTestId('bug-report-button')).toHaveCount(0);
  await drawer.getByRole('button',{name:'Close dialog',exact:true}).click();
  await page.getByTestId('toolbar-account').click();
  const account=page.getByRole('dialog',{name:'Account menu',exact:true});
  await expect(account).toBeVisible();
  await expect(page.getByTestId('bug-report-button')).toHaveCount(0);
  const deletion=page.getByRole('button',{name:'Request account deletion',exact:true});
  await deletion.scrollIntoViewIfNeeded();
  await expect(deletion).toBeInViewport({ratio:1});
  await account.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(control).toBeVisible();
  await expect(page.getByTestId('bug-report-button')).toHaveCount(1);
  if(isMobile)await control.tap();else await control.click();
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toBeVisible();
  await expect(page.getByRole('img',{name:'Screenshot captured before opening this report',exact:true})).toBeVisible();
});

test('the header bug control retains keyboard activation on a small screen',async({page,request})=>{
  await loginAs(page,await createUser(request,uniqueName('Bug keyboard player')));
  await page.setViewportSize({width:320,height:480});
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const control=page.getByRole('button',{name:label,exact:true});
  await control.focus();
  await expect(control).toBeFocused();
  await control.press('Enter');
  await expect(page.getByRole('img',{name:'Screenshot captured before opening this report'})).toBeInViewport({ratio:1});
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toBeVisible();
});

test('the web preview uses the page offset at the time capture begins',async({page,request},info)=>{
  await loginAs(page,await createUser(request,uniqueName('Bug drag player')));
  await stubAccountCatalog(page.context());
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const control=page.getByRole('button',{name:label,exact:true});
  await expect(control).toBeVisible();
  const {height,snapOffset}=await page.evaluate(()=>{
    const height=window.innerHeight;
    document.documentElement.style.overflow='auto';
    document.documentElement.style.overflowAnchor='none';
    document.body.style.overflow='visible';
    document.body.style.minHeight=`${2*height}px`;
    const bands=document.createElement('div');
    bands.style.cssText='position:absolute;inset:0 0 auto;z-index:2147483645;pointer-events:none';
    for(const color of ['red','blue']){
      const band=document.createElement('div');
      band.style.cssText=`height:${height}px;background:${color}`;
      bands.append(band);
    }
    document.body.append(bands);
    const scroller=document.createElement('div');
    scroller.style.cssText='position:absolute;width:4px;height:4px;overflow:auto;pointer-events:none';
    const content=document.createElement('div');
    content.style.height='100px';
    scroller.append(content);document.body.append(scroller);scroller.scrollTop=10;
    const observer=new MutationObserver(()=>{
      observer.disconnect();
      window.scrollTo(0,0);
    });
    observer.observe(scroller,{attributes:true,attributeFilter:['data-bug-scroll-id']});
    window.scrollTo(0,height);
    return {height,snapOffset:window.scrollY};
  });
  expect(snapOffset).toBe(height);
  // The observer restores the red band before the blue preview is ready.
  // Keep the click and preview load together for the visual checkpoint.
  const button=(await control.boundingBox())!;
  const preview=page.getByRole('img',{name:'Screenshot captured before opening this report',exact:true});
  await page.mouse.click(button.x+button.width/2,button.y+button.height/2)
    .then(()=>expect(preview).toBeVisible())
    .then(()=>preview.evaluate(node=>(node as HTMLImageElement).decode()));
  await expect(preview).toBeInViewport({ratio:1});
  expect(await page.evaluate(()=>window.scrollY)).toBe(0);
  const samples=await preview.evaluate(node=>{
    const image=node as HTMLImageElement;
    const canvas=document.createElement('canvas');canvas.width=canvas.height=1;
    const context=canvas.getContext('2d')!;
    return [0.25,0.5,0.75].map(y=>{
      context.drawImage(image,Math.floor(image.naturalWidth/2),Math.floor(image.naturalHeight*y),1,1,0,0,1,1);
      return Array.from(context.getImageData(0,0,1,1).data);
    });
  });
  for(const [red,,blue] of samples){
    expect(blue).toBeGreaterThan(180);
    expect(red).toBeLessThan(70);
  }
  await page.screenshot({path:info.outputPath('report-original-scroll-offset.png')});
});

test('only the two full-screen controls can be dragged, and they stay together in view',async({page,request,isMobile},info)=>{
  const owner=await createUser(request,uniqueName('Grouped control owner'));
  await loginAs(page,owner);
  const start=page.getByRole('button',{name:'Pass and play',exact:true});
  // The gallery captures after navigation, before the click can wait for the starter.
  await page.goto('/portal#local').then(()=>expect(start).toBeInViewport({ratio:1}));
  await start.click();
  await confirmPassAndPlay(page);
  const group=page.getByTestId('match-floating-controls'),bug=page.getByTestId('bug-report-button');
  const menu=page.getByTestId('match-menu-button'),focus=page.getByTestId('match-focus-button');
  await expect(group).toBeVisible();await expect(menu).toHaveAttribute('aria-expanded','false');
  async function assertPair(){
    const whole=(await group.boundingBox())!,left=(await focus.boundingBox())!,right=(await bug.boundingBox())!;
    expect(Math.abs(left.y-right.y)).toBeLessThan(1);
    expect(Math.abs(left.x+left.width-right.x)).toBeLessThan(1);
    expect(left.x).toBeGreaterThanOrEqual(whole.x);expect(right.x+right.width).toBeLessThanOrEqual(whole.x+whole.width);
    expect(whole.x).toBeGreaterThanOrEqual(0);expect(whole.y).toBeGreaterThanOrEqual(0);
    expect(whole.x+whole.width).toBeLessThanOrEqual(page.viewportSize()!.width);
    expect(whole.y+whole.height).toBeLessThanOrEqual(page.viewportSize()!.height);
    return whole;
  }
  const board=page.getByTestId('game-stage');
  await expect(group).toHaveAttribute('data-match-controls','docked');
  await expect(group.getByRole('button')).toHaveCount(9);
  await expect(group.getByTestId('toolbar-back')).toHaveAccessibleName('Back');
  await expect(group.getByTestId('toolbar-agent')).toHaveCount(0);
  await expect(group.getByTestId('toolbar-match-chat')).toHaveCount(0);
  await expect(group.getByTestId('toolbar-store')).toHaveCount(0);
  await expect(group.getByRole('button',{name:'Back to matches',exact:true})).toHaveCount(0);
  const initial=await assertPair();
  if(page.viewportSize()!.width>=1160){
    const back=(await group.getByTestId('toolbar-back').boundingBox())!;
    const brand=(await group.getByTestId('toolbar-brand').boundingBox())!;
    const status=(await group.getByTestId('history-status').boundingBox())!;
    expect(back.x+back.width).toBeLessThanOrEqual(Math.min(brand.x,status.x));
  }
  const bugBox=(await bug.boundingBox())!,bellBox=(await group.getByTestId('toolbar-notifications').boundingBox())!;
  expect(Math.abs(bugBox.y-bellBox.y)).toBeLessThan(1);
  expect(Math.abs(bugBox.x+bugBox.width-bellBox.x)).toBeLessThan(1);
  const initialBoard=(await board.boundingBox())!;
  expect(initial.y+initial.height).toBeLessThanOrEqual(initialBoard.y+1);
  if(!isMobile){
    const menuBox=(await menu.boundingBox())!;
    // Movement beyond the floating drag threshold can still end inside Menu.
    await drag(page,menu,menuBox.x+menuBox.width/2+7,menuBox.y+menuBox.height/2,false);
    const menuDialog=page.getByRole('dialog',{name:'Match menu',exact:true});
    await expect(menuDialog).toBeVisible();
    await menuDialog.getByRole('button',{name:'Close dialog',exact:true}).click();
  }
  expect(await group.evaluate(node=>Array.from(node.querySelectorAll('*')).some(child=>child instanceof HTMLElement&&child.draggable))).toBe(false);
  for(const control of [menu,group.getByTestId('history-hint'),group.getByTestId('history-status'),bug,focus]){
    await drag(page,control,180,220,isMobile);
    await expect(group).toHaveAttribute('data-match-controls','docked');
    expect(await group.boundingBox()).toEqual(initial);
    await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toHaveCount(0);
  }
  if(isMobile)await focus.tap();else await focus.click();
  await expect(group).toHaveAttribute('data-match-controls','focused');
  await expect(group.getByRole('button')).toHaveCount(2);
  await expect(menu).toHaveCount(0);
  await expect(group.getByTestId('match-back-button')).toHaveCount(0);
  await expect.poll(async()=>((await board.boundingBox())?.y??initialBoard.y)).toBeLessThan(initialBoard.y);
  const focusedBox=await assertPair();
  expect(focusedBox.x).toBeCloseTo(initial.x);
  expect(focusedBox.y).toBeCloseTo(initial.y);
  // The pair is small enough that very different positions can otherwise
  // share the same sampled board layout in the website gallery.
  await page.screenshot({path:info.outputPath('focused-pair.png')});
  for(const control of [focus,bug]){
    const before=await assertPair();
    const {width,height}=page.viewportSize()!;
    await drag(page,control,control===focus?width/2:width-1,control===focus?height/2:height-1,isMobile);
    await expect(focus).toHaveAccessibleName('Exit full screen');
    await expect.poll(async()=>{
      const after=await assertPair();
      return Math.min(after.x-before.x,after.y-before.y);
    }).toBeGreaterThan(40);
    await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toHaveCount(0);
    await page.screenshot({path:info.outputPath(control===focus?'pair-center.png':'pair-corner.png')});
  }
  for(const viewport of [{width:844,height:390},{width:320,height:480}]){
    await page.setViewportSize(viewport);
    await expect.poll(async()=>{const box=(await group.boundingBox())!;return box.x>=0&&box.y>=0&&box.x+box.width<=viewport.width&&box.y+box.height<=viewport.height;}).toBe(true);
    await assertPair();
    await page.screenshot({path:info.outputPath(`pair-resized-${viewport.width}.png`)});
    if(isMobile)await focus.tap();else await focus.click();
    await expect(group).toHaveAttribute('data-match-controls','docked');
    await expect(menu).toBeInViewport({ratio:1});
    await page.screenshot({path:info.outputPath(`header-restored-${viewport.width}.png`)});
    if(isMobile)await menu.tap();else await menu.click();
    const drawer=page.getByRole('dialog',{name:'Match menu',exact:true});
    await expect(group).toHaveCount(0);await expect(bug).toHaveCount(0);await expect(drawer).toBeVisible();await expect(page.getByTestId('drawer-items')).toBeVisible();
    const close=drawer.getByRole('button',{name:'Close dialog',exact:true});
    if(isMobile)await close.tap();else await close.click();
    await expect(menu).toHaveAttribute('aria-expanded','false');await expect(page.getByTestId('drawer-items')).toHaveCount(0);
    if(viewport.width===320){
      const status=group.getByTestId('history-status');
      await expect(status).toHaveText(owner.display_name);
      await expect(status).toHaveAttribute('title',`Current turn · ${owner.display_name}`);
      await expect(status).toBeInViewport({ratio:1});
    }
    const dock=(await group.boundingBox())!;
    if(isMobile)await focus.tap();else await focus.click();
    await expect(group.getByRole('button')).toHaveCount(2);
    await expect.poll(async()=>{
      const floating=(await group.boundingBox())!;
      return Math.max(Math.abs(floating.x-dock.x),Math.abs(floating.y-dock.y));
    }).toBeLessThan(1);
  }
  await expect(focus).toBeInViewport({ratio:1});
  if(isMobile)await bug.tap();else await bug.click();
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Remove screenshot',exact:true})).toBeInViewport({ratio:1});
  const preview=page.getByRole('img',{name:'Screenshot captured before opening this report',exact:true});
  await preview.evaluate(element=>(element as HTMLImageElement).decode());
  await preview.scrollIntoViewIfNeeded();
  await expect(preview).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Send report',exact:true})).toBeInViewport({ratio:1});
  const help=page.getByText('Describe what happened, what you expected, or the feature you would like.',{exact:true});
  await help.scrollIntoViewIfNeeded();
  await expect(help).toBeInViewport({ratio:1});
  await expect(preview).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Remove screenshot',exact:true})).toBeInViewport({ratio:1});
  await expect(page.getByRole('button',{name:'Send report',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('focused-report-with-preview.png')});
});
