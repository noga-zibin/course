import fs from 'node:fs';
import path from 'node:path';
import {expect,type APIRequestContext,type Locator,type Page} from '@playwright/test';
// Public credentials for the disposable loopback server in e2e/start-server.py.
// Only administrator requests receive them; player contexts stay unprivileged.
export const E2E_ADMIN_CREDENTIALS={username:'e2e-admin',password:'e2e-test-master'};
export const E2E_ADMIN_HEADERS={Authorization:`Basic ${Buffer.from(`${E2E_ADMIN_CREDENTIALS.username}:${E2E_ADMIN_CREDENTIALS.password}`).toString('base64')}`};
export async function loginAdmin(page:Page){
  const health=await page.context().request.get('/health');
  const origin=new URL(health.url()).origin;
  if(!['127.0.0.1','localhost'].includes(new URL(origin).hostname))throw new Error('Admin provider fixture requires the disposable loopback server.');
  const response=await page.context().request.post(`${origin}/auth/admin-session`,{data:{id_token:'loopback-admin-google-fixture'}});
  expect(response.ok(),await response.text()).toBeTruthy();
  const cookie=(await page.context().cookies(origin)).find(item=>item.name==='__Host-buildplay-admin');
  expect(cookie,'The browser must receive the Secure Google admin session cookie.').toBeTruthy();
}
export const uniqueName=(prefix:string)=>`${prefix} ${Date.now()}-${Math.random().toString(16).slice(2)}`;

export async function expectReplyAboveKeyboard(page:Page,input:Locator,send:Locator) {
  const visibleHeight=320;
  const setViewport=async (top:number,event:'resize'|'scroll')=>{
    // The keyboard changes the visual viewport while the layout viewport stays full-height.
    await page.evaluate(({height,top,event})=>{
      const viewport=window.visualViewport!;
      Object.defineProperties(viewport,{
        height:{value:height,configurable:true},
        offsetTop:{value:top,configurable:true},
      });
      viewport.dispatchEvent(new Event(event));
    },{height:visibleHeight,top,event});
    await expect(input).toBeFocused();
    await expect.poll(async()=>{
      const [field,button]=await Promise.all([input.boundingBox(),send.boundingBox()]);
      return [field,button].every(rect=>rect&&rect.y>=top&&rect.y+rect.height<=top+visibleHeight);
    }).toBe(true);
  };
  await setViewport(0,'resize');
  await setViewport(200,'scroll');
}

export async function createUser(request:APIRequestContext,name:string){const response=await request.post('/users',{data:{display_name:name}});expect(response.ok()).toBeTruthy();return response.json();}
export async function createGame(request:APIRequestContext,name:string,openSeat=false){
  const payload=JSON.parse(fs.readFileSync(path.resolve(__dirname,`../../../games/declarative/tictactoe.json`),'utf8'));
  if(openSeat)payload.allowed_player_counts=[2,3];
  payload.name=name;payload.game_addition_request_id_and_secret=uniqueName('shared-game-secret');
  return submitGameFixture(request,payload);
}

export async function submitGameFixture(request:APIRequestContext,payload:object):Promise<string>{
  const data={category:'miscellaneous',popularity_score:50,...payload};
  let response=await request.post('/games/declarative',{data});
  for(let attempt=0;response.status()===429&&attempt<10;attempt++){
    await new Promise(resolve=>setTimeout(resolve,1000));
    response=await request.post('/games/declarative',{data});
  }
  expect(response.status(),await response.text()).toBe(201);
  return (await response.json()).id;
}
export async function loginAs(page:Page,user:any){await page.addInitScript(account=>{localStorage.setItem('game-platform.accounts.v1',JSON.stringify([account]));localStorage.setItem('game-platform.current-account.v1',account.id);},user);}

export async function ensureMatchMenuOpen(page:Page){
  const menu=page.getByTestId('match-menu-button');
  if(!await page.getByTestId('portal-drawer').isVisible())await menu.click();
  await expect(page.getByTestId('portal-drawer')).toBeVisible();
}

export async function ensureMatchMenuClosed(page:Page){
  const menu=page.getByTestId('match-menu-button');
  const drawer=page.getByTestId('portal-drawer');
  if(await drawer.isVisible())await drawer.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(menu).toHaveAttribute('aria-expanded','false');
}

export async function selectDrawerItem(page:Page,id:string){
  await ensureMatchMenuOpen(page);
  await page.getByTestId('header-'+id).click();
}

export async function checkDrawer(page:Page,check:()=>Promise<void>){
  await ensureMatchMenuOpen(page);
  await check();
  await ensureMatchMenuClosed(page);
}

export async function currentMatchId(page:Page):Promise<string>{
  const url=new URL(page.url());
  const pending=new URLSearchParams(url.hash.slice(1)).get('match');
  if(pending)return pending;
  expect(url.pathname).toMatch(/^\/match\/[a-z]+$/);
  const preview=await page.request.get('/invites/'+url.pathname.split('/')[2],{headers:{'X-Link-Open':'0'}});
  expect(preview.ok()).toBeTruthy();
  return (await preview.json()).match.id;
}

// The loopback server uses memory storage. Its query-only messenger inbox
// otherwise returns 503 when a fixture opens the chats panel.
export async function stubEmptyInbox(page:Page){
  await page.route('**/messenger/inbox*',route=>route.fulfill({json:{items:[],older:null}}));
}
