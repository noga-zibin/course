import {createUser,loginAs,uniqueName} from './helpers';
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

test('the bug control docks beside the bell and can be dragged over an account dialog',async({page,request,isMobile})=>{
  await loginAs(page,await createUser(request,uniqueName('Bug drag player')));
  await page.goto('/portal');
  const control=page.getByRole('button',{name:label,exact:true});await expect(control).toBeVisible();
  const initial=(await control.boundingBox())!,bell=(await page.getByTestId('toolbar-notifications').boundingBox())!;
  expect(Math.abs(initial.y-bell.y)).toBeLessThan(1);
  expect(Math.abs(initial.x+initial.width-bell.x)).toBeLessThan(1);
  await expect(page.getByTestId('match-focus-button')).toHaveCount(0);
  await page.getByTestId('toolbar-account').click();
  await expect(page.getByRole('dialog',{name:'Your account',exact:true})).toBeVisible();
  const floating=page.locator('[data-bug-overlay]').getByRole('button',{name:label,exact:true});
  await drag(page,floating,240,270,isMobile);
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toHaveCount(0);
  await expect.poll(async()=>{
    const box=await floating.boundingBox();
    return Boolean(box&&box.x>150&&box.y>180);
  }).toBe(true);

  await drag(page,floating,140,175,isMobile);
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toHaveCount(0);
  if(isMobile)await floating.tap();else await floating.click();
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toBeVisible();
  await expect(page.getByText('Your screenshot, recent app logs, errors, API timings, pages, device details, and account identity will be included. Passwords and API request bodies are excluded from diagnostics.',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('img',{name:'Screenshot captured before opening this report',exact:true})).toBeVisible();
});

test('moved bug control clamps after viewport changes and retains keyboard activation',async({page,request,isMobile})=>{
  await loginAs(page,await createUser(request,uniqueName('Bug drag player')));
  await page.setViewportSize({width:900,height:650});await page.goto('/portal');
  await page.getByTestId('toolbar-account').click();
  await expect(page.getByRole('dialog',{name:'Your account',exact:true})).toBeVisible();
  const control=page.locator('[data-bug-overlay]').getByRole('button',{name:label,exact:true});
  await drag(page,control,899,649,isMobile);
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toHaveCount(0);
  await expect.poll(async()=>(await control.boundingBox())!.x).toBeGreaterThan(800);
  await page.setViewportSize({width:320,height:480});
  await expect.poll(async()=>{const box=(await control.boundingBox())!;return box.x>=0&&box.y>=0&&box.x+box.width<=320&&box.y+box.height<=480;}).toBe(true);
  await control.focus();
  await expect(control).toBeFocused();
  await control.press('Enter');
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toBeVisible();
});

test('the web preview uses the page offset at the time capture begins',async({page,request})=>{
  await loginAs(page,await createUser(request,uniqueName('Bug drag player')));
  await page.goto('/portal');
  const control=page.getByRole('button',{name:label,exact:true});
  await expect(control).toBeVisible();
  const snapOffset=await page.evaluate(()=>{
    const height=window.innerHeight;
    document.documentElement.style.overflow='auto';
    document.body.style.overflow='visible';
    document.body.style.minHeight=`${2*height}px`;
    const bands=document.createElement('div');
    bands.style.cssText=`position:absolute;inset:0 0 auto;height:${2*height}px;z-index:2147483645;pointer-events:none;background:linear-gradient(red 50%, blue 50%)`;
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
    return window.scrollY;
  });
  expect(snapOffset).toBeGreaterThan(0);
  await control.click();
  const preview=page.getByRole('img',{name:'Screenshot captured before opening this report',exact:true});
  await expect(preview).toBeVisible();
  expect(await page.evaluate(()=>window.scrollY)).toBe(0);
  const [red,,blue]=await preview.evaluate(async node=>{
    const image=node as HTMLImageElement;await image.decode();
    const canvas=document.createElement('canvas');canvas.width=canvas.height=1;
    const context=canvas.getContext('2d')!;
    context.drawImage(image,Math.floor(image.naturalWidth/2),Math.floor(image.naturalHeight/2),1,1,0,0,1,1);
    return Array.from(context.getImageData(0,0,1,1).data);
  });
  expect(blue).toBeGreaterThan(180);
  expect(red).toBeLessThan(70);
});

test('dragged bug control remains above native browser modals and fullscreen content',async({page,request,isMobile})=>{
  await loginAs(page,await createUser(request,uniqueName('Bug drag player')));
  await page.goto('/portal');const control=page.getByRole('button',{name:label,exact:true});await expect(control).toBeVisible();
  await page.evaluate(()=>{const dialog=document.createElement('dialog');dialog.id='drag-blocker';dialog.style.cssText='position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;margin:0;background:black';document.body.appendChild(dialog);dialog.showModal();});
  await drag(page,control,200,220,isMobile);
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toHaveCount(0);
  await expect.poll(()=>control.evaluate(node=>{const r=node.getBoundingClientRect();return node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));})).toBe(true);
  await page.evaluate(()=>{(document.getElementById('drag-blocker') as HTMLDialogElement).close();});
  if(!isMobile){
    await page.evaluate(async()=>{const full=document.createElement('div');full.id='drag-fullscreen';full.style.cssText='position:fixed;inset:0;background:black';document.body.appendChild(full);await full.requestFullscreen();});
    await drag(page,control,350,280,false);
    await expect.poll(async()=>(await control.boundingBox())!.x).toBeGreaterThan(250);
    await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toHaveCount(0);
  }
  await control.focus();await page.keyboard.press('Space');
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toBeVisible();
});

test('the docked match remote frees the board in focus mode and its compact controls stay in view',async({page,request,isMobile})=>{
  const owner=await createUser(request,uniqueName('Grouped control owner'));
  await loginAs(page,owner);await page.goto('/portal#local');
  await page.getByRole('button',{name:'Pass and play',exact:true}).click();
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
  await expect(group.getByRole('button')).toHaveCount(12);
  await expect(group.getByTestId('toolbar-match-chat')).toHaveAccessibleName('Chats');
  await expect(group.getByTestId('toolbar-store')).toHaveCount(0);
  await expect(group.getByRole('button',{name:'Back to matches',exact:true})).toHaveCount(0);
  const initial=await assertPair();
  const bugBox=(await bug.boundingBox())!,bellBox=(await group.getByTestId('toolbar-notifications').boundingBox())!;
  expect(Math.abs(bugBox.y-bellBox.y)).toBeLessThan(1);
  expect(Math.abs(bugBox.x+bugBox.width-bellBox.x)).toBeLessThan(1);
  const initialBoard=(await board.boundingBox())!;
  expect(initial.y+initial.height).toBeLessThanOrEqual(initialBoard.y+1);
  await drag(page,bug,180,220,isMobile);
  await expect(group).toHaveAttribute('data-match-controls','focused');
  await expect(group.getByRole('button')).toHaveCount(2);
  await expect(menu).toHaveCount(0);
  await expect(group.getByTestId('match-back-button')).toHaveCount(0);
  await expect.poll(async()=>((await board.boundingBox())?.y??initialBoard.y)).toBeLessThan(initialBoard.y);
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toHaveCount(0);
  const moved=await assertPair();expect(Math.abs(moved.y-initial.y)).toBeGreaterThan(30);
  await drag(page,focus,page.viewportSize()!.width-1,page.viewportSize()!.height-1,isMobile);
  await expect(focus).toHaveAccessibleName('Exit full screen');await assertPair();
  for(const viewport of [{width:844,height:390},{width:320,height:480}]){
    await page.setViewportSize(viewport);
    await expect.poll(async()=>{const box=(await group.boundingBox())!;return box.x>=0&&box.y>=0&&box.x+box.width<=viewport.width&&box.y+box.height<=viewport.height;}).toBe(true);
    await assertPair();
    if(isMobile)await focus.tap();else await focus.click();
    await expect(group).toHaveAttribute('data-match-controls','docked');
    if(isMobile)await menu.tap();else await menu.click();
    const drawer=page.getByRole('dialog',{name:'Match menu',exact:true});
    await expect(group).toHaveCount(0);await expect(drawer).toBeVisible();await expect(page.getByTestId('drawer-items')).toBeVisible();
    const close=drawer.getByRole('button',{name:'Close dialog',exact:true});
    if(isMobile)await close.tap();else await close.click();
    await expect(menu).toHaveAttribute('aria-expanded','false');await expect(page.getByTestId('drawer-items')).toHaveCount(0);
    const dock=(await group.boundingBox())!;
    if(isMobile)await focus.tap();else await focus.click();
    await expect(group.getByRole('button')).toHaveCount(2);
    await expect.poll(async()=>{
      const floating=(await group.boundingBox())!;
      return Math.max(Math.abs(floating.x-dock.x),Math.abs(floating.y-dock.y));
    }).toBeLessThan(1);
  }
  if(isMobile)await bug.tap();else await bug.click();
  await expect(page.getByRole('textbox',{name:'Bug or feature request',exact:true})).toBeVisible();
  await expect(page.getByRole('img',{name:'Screenshot captured before opening this report',exact:true})).toBeVisible();
});
