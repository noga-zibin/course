import {confirmPassAndPlay,createGame,uniqueName} from './helpers';
import {test,expect} from '@playwright/test';

test('a game deep link requires login and resumes at the requested game',async({page,request,baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Account checks require a disposable loopback server.');
  const gameName=uniqueName('Account-required game');
  const game=await createGame(request,gameName);
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  // Keep the navigation checkpoint on the signed-out dialog once startup finishes.
  await page.goto(`/game/${game}`).then(()=>expect(login).toBeVisible());
  for(const mode of ['play-computer','play-online','play-pass']){
    await expect(page.getByTestId(mode)).toHaveCount(0);
  }
  await login.getByRole('button',{name:'Play as guest',exact:true}).click();
  await login.getByRole('textbox').fill('Guest player');
  // A transient catalog render can disappear before an ordinary locator check.
  await page.evaluate(()=>{
    const catalog='[data-testid="game-search"]';
    const watch=new MutationObserver(records=>{
      if(document.querySelector(catalog)||records.some(record=>Array.from(record.addedNodes).some(node=>
        node instanceof Element&&(node.matches(catalog)||node.querySelector(catalog))))){
        document.documentElement.dataset.catalogDuringGameLogin='true';
        watch.disconnect();
      }
    });
    watch.observe(document.body,{childList:true,subtree:true});
  });
  const destination=page.getByRole('heading',{name:gameName,exact:true});
  await login.getByRole('button',{name:'Continue as guest',exact:true}).click()
    .then(()=>expect(destination).toBeVisible());
  await expect(login).toBeHidden();
  await expect(page).toHaveURL(new RegExp(`/game/${game}$`));
  const pass=page.getByTestId('play-pass').getByRole('button');
  await pass.scrollIntoViewIfNeeded();
  await expect(pass).toBeInViewport({ratio:1});
  await pass.click();
  await confirmPassAndPlay(page).then(()=>expect(page.getByRole('button',{name:'Cell 1',exact:true})).toBeInViewport({ratio:1}));
  await expect(page.getByTestId('game-stage')).toBeVisible();
  await expect(page.locator('html')).not.toHaveAttribute('data-catalog-during-game-login','true');
});

test('a permanent community link resumes at the active match after guest login',async({page,request})=>{
  const gameId=await createGame(request,uniqueName('Community link'));
  const response=await request.get('/games/'+gameId);
  expect(response.ok()).toBeTruthy();
  const {game_code}=await response.json();
  expect(game_code).toMatch(/^community-link/);
  const path='/community/'+game_code;

  await page.goto(path);
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  await login.getByRole('button',{name:'Play as guest',exact:true}).click();
  await login.getByRole('textbox').fill('Community guest');
  const joined=page.waitForResponse(response=>response.request().method()==='POST'&&
    new URL(response.url()).pathname==='/matches'+path);
  await login.getByRole('button',{name:'Continue as guest',exact:true}).click();
  const first=await (await joined).json();
  expect(first.target_player_count).toBe(2);
  await expect(page.getByTestId('community-turn')).toContainText('Community match');
  await expect(page).toHaveURL(new RegExp(path+'$'));

  const rejoined=page.waitForResponse(response=>response.request().method()==='POST'&&
    new URL(response.url()).pathname==='/matches'+path);
  await page.reload();
  expect((await (await rejoined).json()).id).toBe(first.id);
  await expect(page.getByTestId('community-turn')).toBeVisible();
});

test('the legacy single-player route stays locked while signed out',async({page,baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Account checks require a disposable loopback server.');
  const login=page.getByRole('dialog',{name:'Log in',exact:true});
  await page.goto('/portal#local').then(()=>expect(login).toBeVisible());
  for(const mode of ['Pass and play','Practice with a computer']){
    await expect(page.getByRole('button',{name:mode,exact:true})).toHaveCount(0);
  }
  await expect(page).toHaveURL(/#local$/);
  await expect(page.getByTestId('game-stage')).toHaveCount(0);
});
